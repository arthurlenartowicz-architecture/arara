// Componentes de análise (4f3): um por módulo, uma variante (a do canvas), resultado na hora.
// O /avaliar roda numa tarefa em segundo plano (o Grasshopper não trava): enquanto calcula, o
// componente mostra o último resultado; ao terminar, se recalcula. Mexeu de novo no meio do
// cálculo? Vale só o último pedido. Durante a otimização (laço capturando variantes) não pede nada.
// 4f3b: campo por sensor → malha colorida e legenda na tela; cores do Ladybug ou da entrada 'paleta'
// (componente Cores, ou nome de uma paleta).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using Grasshopper.Kernel;
using Grasshopper.Kernel.Types;
using Arara.Cliente;
using Arara.Plugin;
using Rhino;
using Rhino.Display;
using Rhino.Geometry;

namespace Arara.GH
{
    /// <summary>Pasta do projeto a partir do componente (o .gha e o .gh); o resto do Servidor está no .rhp.</summary>
    static class ServidorGH
    {
        public static string Raiz(IGH_DocumentObject comp, Opcoes op)
        {
            var candidatos = new List<string?>();
            try { candidatos.Add(Grasshopper.Instances.ComponentServer.FindAssemblyByObject(comp)?.Location); } catch { }
            candidatos.Add(comp.OnPingDocument()?.FilePath);
            return Servidor.Raiz(candidatos, op);
        }
    }

    public abstract class AnaliseComponent : GH_Component
    {
        protected AnaliseComponent(string nome, string apelido, string desc)
            : base(nome, apelido, desc, "Arara", "Análise") { }

        protected abstract string Modulo { get; }
        protected virtual bool UsaCena => true;
        protected virtual bool UsaClima => true;
        protected virtual bool TemCampos => false;
        /// <summary>ao_vivo quando a entrada está vazia (o vento leva minutos: começa desligado).</summary>
        protected virtual bool AoVivoPadrao => true;
        /// <summary>Campo padrão (sem nada em 'campo'); null = nenhum.</summary>
        protected virtual string? CampoPadrao(IDictionary<string, List<object?>> entradas) => null;
        protected virtual void EntradasExtras(GH_InputParamManager p) { }
        /// <summary>Geometria da variante no protocolo ({"malhas": …} ou {"estrutura": …}).</summary>
        protected virtual JsonObject GeometriaDe(IGH_DataAccess DA, IDictionary<string, List<object?>> e, Opcoes op) =>
            Geometria.Atual(e, op);
        protected virtual void Completar(JsonObject pedido, IGH_DataAccess DA, Opcoes op) { }

        static JsonObject? catalogo;                       // GET /metricas (um por sessão do Rhino)
        readonly object trava = new object();
        Pedido? emCurso, proximo;
        string? chaveFeita;
        JsonObject? resposta;
        string? erro;
        string log = "";
        // malha colorida (refeita quando muda a resposta ou a faixa)
        Mesh? malhaCor;
        string? chaveMalha;
        CampoVariante? campoAtual;
        double legMin, legMax;
        Paleta paleta = Paleta.Padrao;

        sealed class Pedido
        {
            public string Chave = "";
            public JsonObject Base = new JsonObject();
            public List<string> Metricas = new List<string>();
            public string? Campo;
            public int Porta;
            public string Raiz = "";
            public string? Caso;
        }

        protected override void RegisterInputParams(GH_InputParamManager p)
        {
            if (UsaCena)
                p[p.AddGenericParameter("cena", "cena", "saídas dos componentes Edifício e Entorno", GH_ParamAccess.list)].Optional = true;
            if (UsaClima)
                p[p.AddGenericParameter("clima", "clima", "componente Clima (sem ele: 'epw =' em opcoes ou o 1º EPW de dados/epw)",
                                        GH_ParamAccess.item)].Optional = true;
            EntradasExtras(p);
            p[p.AddTextParameter("metricas", "metricas", "métricas (ex.: da, udi); vazio = todas do módulo, menos as lentas",
                                 GH_ParamAccess.list)].Optional = true;
            if (TemCampos)
            {
                p[p.AddTextParameter("campo", "campo", "campo colorido sobre o modelo (ex.: radiacao, da, horas_sol, " +
                                     "utci_conforto); 'nenhum' desliga", GH_ParamAccess.item)].Optional = true;
                p[p.AddNumberParameter("min", "min", "mínimo da legenda (vazio = automático)", GH_ParamAccess.item)].Optional = true;
                p[p.AddNumberParameter("max", "max", "máximo da legenda (vazio = automático)", GH_ParamAccess.item)].Optional = true;
            }
            p[p.AddTextParameter("nivel", "nivel", "rapido, padrao ou validacao (padrão: rapido)", GH_ParamAccess.item)].Optional = true;
            p[p.AddTextParameter("opcoes", "opcoes", "chave = valor (materiais rho_*/tau_vidro, fatores, necessidades, " +
                                 "porta, caso = nome grava resultados/<caso>/analise_<módulo>.json; sol_luz: periodo, horas, ceu, hora_luz, ceu_luz, " +
                                 "e_horiz; termico: utci_hora = dd/mm hh; vistas: alvos, distancia)", GH_ParamAccess.list)].Optional = true;
            p[p.AddBooleanParameter("ao_vivo", "ao_vivo", "recalcula a cada mudança (padrão: " + (AoVivoPadrao ? "sim" : "não") + ")",
                                    GH_ParamAccess.item, AoVivoPadrao)].Optional = true;
            if (TemCampos)        // no fim: .gh salvos antes do modificador de cor mantêm as ligações
                p[p.AddGenericParameter("paleta", "paleta", "componente Cores ou nome de uma paleta (vazio = Ladybug)",
                                        GH_ParamAccess.item)].Optional = true;
        }

        protected override void RegisterOutputParams(GH_OutputParamManager p)
        {
            p.AddTextParameter("valores", "valores", "métrica = valor unidade", GH_ParamAccess.list);
            p.AddTextParameter("log", "log", "mensagens", GH_ParamAccess.item);
            if (TemCampos)
            {
                p.AddMeshParameter("malha", "malha", "malha colorida do campo (cores da paleta)", GH_ParamAccess.item);
                p.AddNumberParameter("campo", "campo", "valor de cada sensor (na ordem das faces da malha)", GH_ParamAccess.list);
                p.AddTextParameter("legenda", "legenda", "título e valores da legenda (de baixo para cima)", GH_ParamAccess.list);
            }
        }

        static T? Ler<T>(IGH_DataAccess DA, string nome, T? padrao = default)
        {
            T v = default!;
            try { return DA.GetData(nome, ref v) ? v : padrao; } catch { return padrao; }
        }

        static List<string> Textos(IGH_DataAccess DA, string nome)
        {
            var l = new List<string>();
            try { DA.GetDataList(nome, l); } catch { }
            return l.Where(s => s != null).ToList();
        }

        protected static List<object?> Objetos(IGH_DataAccess DA, string nome)
        {
            var l = new List<IGH_Goo>();
            DA.GetDataList(nome, l);
            return l.Select(g => g?.ScriptVariable()).ToList();
        }

        protected override void SolveInstance(IGH_DataAccess DA)
        {
            var op = Opcoes.De(Textos(DA, "opcoes"));
            int porta = op.Int("porta", 8765);
            bool aoVivo = Ler(DA, "ao_vivo", AoVivoPadrao);
            Pedido? novo = null;
            if (LacoGH.EmCaptura)
                log = "pausado: o Otimizar está gerando variantes";
            else if (aoVivo)
            {
                try { novo = Montar(DA, op, porta); }
                catch (Exception ex) { erro = ex.Message; chaveFeita = null; resposta = null; }
            }
            if (novo != null) Enfileirar(novo);
            Mostrar(DA);
        }

        Pedido Montar(IGH_DataAccess DA, Opcoes op, int porta)
        {
            var e = Servidor.Vazias();
            if (UsaCena) ParteCena.Juntar(Objetos(DA, "cena"), e);
            string? epw = op.Tem("epw") ? op.Texto("epw", "") : null;
            if (UsaClima && Ler<IGH_Goo>(DA, "clima")?.ScriptVariable() is ClimaEpw c) epw = c.Caminho;
            var geo = GeometriaDe(DA, e, op);
            var fixas = UsaCena ? Geometria.Malhas(e, Geometria.Fixos, Geometria.Parametros(op.Texto("malha", "minima"))) : null;
            string nivel = Ler<string>(DA, "nivel") ?? op.Texto("nivel", "rapido");
            string? campo = null;
            if (TemCampos)
            {
                campo = Ler<string>(DA, "campo")?.Trim();
                if (string.IsNullOrEmpty(campo)) campo = CampoPadrao(e);
                else if (campo!.ToLowerInvariant() == "nenhum") campo = null;
            }
            var pedido = Analise.Pedido(geo, Array.Empty<string>(), nivel, Unidades.ParaMetro(), UsaClima ? epw : null,
                                        fixas, campo, Modulo);
            pedido["materiais"] = op.Materiais();
            Completar(pedido, DA, op);
            Analise.CompletarJifto(pedido, op, Modulo);   // 6a/6b: período, céu, hora do UTCI, alvos
            var metricas = Textos(DA, "metricas");
            var p = new Pedido
            {
                Base = pedido, Metricas = metricas, Campo = campo, Porta = porta,
                Raiz = ServidorGH.Raiz(this, op), Caso = op.Tem("caso") ? op.Texto("caso", "") : null,
            };
            p.Chave = pedido.ToJsonString() + "|" + string.Join("\n", metricas) + "|" + p.Caso;
            return p;
        }

        void Enfileirar(Pedido p)
        {
            lock (trava)
            {
                if (p.Chave == chaveFeita || p.Chave == emCurso?.Chave) { proximo = null; return; }
                if (emCurso != null) { proximo = p; return; }     // vale só o último
                emCurso = p;
            }
            Task.Run(() => Rodar(p));
        }

        void Rodar(Pedido p)
        {
            JsonObject? r = null;
            string? err = null;
            var sw = Stopwatch.StartNew();
            try
            {
                using var cli = new ClienteProtocolo(p.Porta);
                if (!cli.Vivo())
                {
                    Servidor.Subir(p.Raiz, p.Porta);
                    var prazo = DateTime.Now.AddSeconds(120);
                    while (!cli.Vivo())
                    {
                        if (DateTime.Now > prazo) throw new ErroServidor("o servidor não subiu em 120 s");
                        System.Threading.Thread.Sleep(500);
                    }
                }
                var cat = catalogo ??= cli.Metricas();
                var pedido = (JsonObject)p.Base.DeepClone();
                pedido["metricas"] = new JsonArray(Analise.Metricas(Modulo, cat, p.Metricas).Select(m => (JsonNode)m).ToArray());
                r = cli.Avaliar(pedido);
                if (!string.IsNullOrEmpty(p.Caso)) Gravar(p, pedido, r);
            }
            catch (Exception ex)
            {
                err = ex.Message;
            }
            Pedido? seguinte;
            lock (trava)
            {
                chaveFeita = p.Chave;
                resposta = r;
                erro = err;
                log = err == null ? string.Format(System.Globalization.CultureInfo.InvariantCulture,
                                                  "calculado em {0:0.00} s (servidor {1:0.00} s)",
                                                  sw.Elapsed.TotalSeconds, J.Num(r?["tempo_s"], 0)) : "";
                seguinte = proximo;
                proximo = null;
                emCurso = seguinte;
            }
            if (seguinte != null) Task.Run(() => Rodar(seguinte));
            RhinoApp.InvokeOnUiThread((Action)(() =>
            {
                if (OnPingDocument() != null) ExpireSolution(true);     // não se foi apagado do canvas
            }));
        }

        void Gravar(Pedido p, JsonObject pedido, JsonObject r)
        {
            string pasta = Path.Combine(p.Raiz, "resultados", p.Caso!);
            Directory.CreateDirectory(pasta);
            var d = new JsonObject { ["pedido"] = pedido.DeepClone(), ["resposta"] = r.DeepClone(), ["modulo"] = Modulo,
                                     ["componente"] = "Arara.gha " + new AraraInfo().Version };
            File.WriteAllText(Path.Combine(pasta, "analise_" + Modulo + ".json"), d.ToJsonString(), new UTF8Encoding(false));
        }

        void Mostrar(IGH_DataAccess DA)
        {
            JsonObject? r; string? err; bool calculando;
            lock (trava) { r = resposta; err = erro; calculando = emCurso != null; }
            if (err != null) AddRuntimeMessage(GH_RuntimeMessageLevel.Error, err);
            Message = calculando ? "calculando…" : "";
            DA.SetData("log", calculando ? "calculando… (mostrando o último resultado)\n" + log : log);
            if (r == null) { malhaCor = null; campoAtual = null; return; }
            DA.SetDataList("valores", Analise.Valores(r, catalogo));
            if (!TemCampos) return;
            var nome = (r["campos"] as JsonObject)?.Select(kv => kv.Key).FirstOrDefault();
            if (nome == null) { malhaCor = null; campoAtual = null; return; }
            double mn = Ler(DA, "min", double.NaN), mx = Ler(DA, "max", double.NaN);
            var pal = PaletaDe(DA);
            string chave = chaveFeita + "|" + mn + "|" + mx + "|" + pal.Assinatura;
            if (chave != chaveMalha)
            {
                campoAtual = CampoVariante.De(r, nome);
                (legMin, legMax) = Paleta.Faixa(campoAtual!.Valores, mn, mx);
                paleta = pal;
                malhaCor = Desenho.MalhaColorida(campoAtual, legMin, legMax, pal);
                chaveMalha = chave;
            }
            DA.SetData("malha", malhaCor);
            DA.SetDataList("campo", campoAtual!.Valores.Select(v => (double)v));
            var leg = new List<string> { campoAtual.Nome + " [" + campoAtual.Unidade + "]" };
            leg.AddRange(paleta.Legenda(legMin, legMax).Select(x => x.texto));
            DA.SetDataList("legenda", leg);
        }

        Paleta PaletaDe(IGH_DataAccess DA)
        {
            try
            {
                return Ler<IGH_Goo>(DA, "paleta")?.ScriptVariable() switch
                {
                    Paleta p => p,
                    string s => Paleta.Achar(s),
                    null => Paleta.Padrao,
                    var o => throw new ArgumentException("'paleta' espera o componente Cores ou um nome (veio " + o.GetType().Name + ")"),
                };
            }
            catch (Exception ex)
            {
                AddRuntimeMessage(GH_RuntimeMessageLevel.Warning, ex.Message + "; usando Ladybug");
                return Paleta.Padrao;
            }
        }

        // ---------------------------------------------------------------- desenho (malha + legenda)
        public override BoundingBox ClippingBox => malhaCor?.GetBoundingBox(false) ?? BoundingBox.Empty;

        public override void DrawViewportMeshes(IGH_PreviewArgs args)
        {
            if (malhaCor != null && !Locked) args.Display.DrawMeshFalseColors(malhaCor);
        }

        public override void DrawViewportWires(IGH_PreviewArgs args)
        {
            if (malhaCor == null || campoAtual == null || Locked) return;
            Desenho.LegendaSimples(args.Display, args.Viewport.Bounds, paleta, legMin, legMax,
                                   campoAtual.Nome + " [" + campoAtual.Unidade + "]");
        }
    }

    // ---------------------------------------------------------------------------- um por módulo
    public class SolLuzAnalise : AnaliseComponent
    {
        public SolLuzAnalise()
            : base("Sol e luz", "SolLuz",
                   "Módulo sol_luz na variante do canvas: radiação, FV, DA, sDA, UDI, ASE, DF (GA e m-EDI só se pedidos: " +
                   "são lentos). Campo colorido: radiacao (padrão), horas_sol ou da.")
        { }

        public override Guid ComponentGuid => new Guid("d8fca1db-12d3-492f-bf35-8911d4d95a20");
        protected override string Modulo => "sol_luz";
        protected override bool TemCampos => true;
        protected override string? CampoPadrao(IDictionary<string, List<object?>> e) => "radiacao";
    }

    public class TermicoAnalise : AnaliseComponent
    {
        public TermicoAnalise()
            : base("Térmico", "Termico",
                   "Módulo termico na variante do canvas: compacidade, WWR, ganho solar, UTCI, cargas, EUI, conforto. " +
                   "Campo colorido: utci_conforto (padrão, se houver 'entorno'), utci_calor, utci_frio. Com vento local " +
                   "(LBM, minutos; só se pedidos): utci_*_local, com 'terreno/setores' em opcoes.")
        { }

        public override Guid ComponentGuid => new Guid("8475df9e-873b-4997-b799-f9fcae7abead");
        protected override string Modulo => "termico";
        protected override bool TemCampos => true;
        protected override string? CampoPadrao(IDictionary<string, List<object?>> e) =>
            e.TryGetValue("entorno", out var l) && l.Count > 0 ? "utci_conforto" : null;
        /// <summary>5a4: utci_*_local usa 'terreno/setores' de opcoes, como o componente Vento.</summary>
        protected override void Completar(JsonObject pedido, IGH_DataAccess DA, Opcoes op)
        {
            var v = op.Vento();
            if (v != null) pedido["vento"] = v;
        }
    }

    public class VistasAnalise : AnaliseComponent
    {
        public VistasAnalise()
            : base("Vistas", "Vistas",
                   "Módulo vistas (6b, funções do Jifto): céu visível (SVF) no entorno, vista para fora pelos vidros e " +
                   "linha de visada até 'alvos = x,y,z; x,y,z' (m) em opcoes. Campo colorido: ceu_visivel (padrão), " +
                   "exposicao_ceu, vista_externa ou alvo_visivel.")
        { }

        public override Guid ComponentGuid => new Guid("b01ea9bb-9d75-4283-9558-6cb9a6280825");
        protected override string Modulo => "vistas";
        protected override bool TemCampos => true;
        protected override string? CampoPadrao(IDictionary<string, List<object?>> e) => "ceu_visivel";
    }

    public class VentoAnalise : AnaliseComponent
    {
        public VentoAnalise()
            : base("Vento", "Vento",
                   "Módulo vento (LBM na GPU) na variante do canvas: velocidade de pedestre a 1,5 m, K, classes de Lawson, " +
                   "ΔCp das janelas e ventilação cruzada. Leva minutos: ao_vivo começa desligado. Campo colorido: " +
                   "velocidade_pedestre (padrão), razao_velocidade, lawson_*, cp; de UMA direção: setas, linhas_corrente, " +
                   "corte_horizontal, corte_vertical (uma simulação a mais). Opções: terreno = campo|suburbio|cidade, " +
                   "setores = 4, fracao_operavel = 0.5, visual_direcao = graus (padrão: a mais frequente), corte_z = 1.5, " +
                   "instantaneo = sim|nao, linhas_espessura = m (diâmetro dos tubos).")
        { }

        public override Guid ComponentGuid => new Guid("5f0c2a8e-7b1d-4c39-9e64-2d8a1b7c3e50");
        protected override string Modulo => "vento";
        protected override bool TemCampos => true;
        protected override bool AoVivoPadrao => false;
        protected override string? CampoPadrao(IDictionary<string, List<object?>> e) => "velocidade_pedestre";
        protected override void Completar(JsonObject pedido, IGH_DataAccess DA, Opcoes op) => Analise.CompletarVento(pedido, op);
    }

    public class CarbonoCustoAnalise : AnaliseComponent
    {
        public CarbonoCustoAnalise()
            : base("Carbono e custo", "Carbono",
                   "Módulo carbono_custo na variante do canvas. Tabela de fatores: 'fatores = arquivo.json' em opcoes.")
        { }

        public override Guid ComponentGuid => new Guid("b6c50d2b-db40-490f-9969-84b99f4fab3f");
        protected override string Modulo => "carbono_custo";

        protected override void Completar(JsonObject pedido, IGH_DataAccess DA, Opcoes op)
        {
            var cc = op.CarbonoCusto();
            if (cc != null) pedido["carbono_custo"] = cc;
        }
    }

    public class ProgramaAnalise : AnaliseComponent
    {
        public ProgramaAnalise()
            : base("Programa (análise)", "ProgAnalise",
                   "Módulo programa na variante do canvas: CA, taxa de ocupação, altura, recuo, áreas por uso e " +
                   "adjacências. Ligue os componentes Lote/Programa em 'programa' (ou 'necessidades =' em opcoes).")
        { }

        public override Guid ComponentGuid => new Guid("1c07f61d-a004-467c-a5ee-9a215dbc8c4e");
        protected override string Modulo => "programa";
        protected override bool UsaClima => false;

        protected override void EntradasExtras(GH_InputParamManager p)
        {
            p[p.AddTextParameter("programa", "programa", "saída dos componentes Lote e/ou Programa", GH_ParamAccess.list)].Optional = true;
        }

        protected override void Completar(JsonObject pedido, IGH_DataAccess DA, Opcoes op)
        {
            var l = new List<string>();
            DA.GetDataList("programa", l);
            var prog = ProgramaJson.Juntar(l.Where(s => s != null), op.Necessidades());
            if (prog.Count > 0) pedido["programa"] = prog;
        }
    }

    public class EstruturaAnalise : AnaliseComponent
    {
        public EstruturaAnalise()
            : base("Estrutura (análise)", "EstAnalise",
                   "Módulo estrutura (FEM de barras) na variante do canvas: deslocamento, utilização, massa, energia, " +
                   "flambagem. Opções: trelica = sim, gravidade, forca = 0,0,-10, apoio, secao.")
        { }

        public override Guid ComponentGuid => new Guid("a89bf08c-b0c7-4c72-ae56-785a58be2cce");
        protected override string Modulo => "estrutura";
        protected override bool UsaCena => false;
        protected override bool UsaClima => false;

        protected override void EntradasExtras(GH_InputParamManager p)
        {
            p[p.AddGenericParameter("barras", "barras", "linhas/curvas das barras", GH_ParamAccess.list)].Optional = true;
            p[p.AddGenericParameter("apoios", "apoios", "pontos de apoio", GH_ParamAccess.list)].Optional = true;
            p[p.AddGenericParameter("cargas", "cargas", "pontos com carga (forca em opcoes)", GH_ParamAccess.list)].Optional = true;
            p[p.AddTextParameter("secao", "secao", "seção do catálogo TUBOS (uma ou uma por barra)", GH_ParamAccess.list)].Optional = true;
        }

        protected override JsonObject GeometriaDe(IGH_DataAccess DA, IDictionary<string, List<object?>> e, Opcoes op)
        {
            foreach (var r in new[] { "barras", "apoios", "cargas" }) e[r] = Objetos(DA, r);
            var sec = new List<string>();
            DA.GetDataList("secao", sec);
            e["secao"] = sec.Cast<object?>().ToList();
            var est = Geometria.Estrutura(e, op) ?? throw new ArgumentException("ligue as barras");
            return new JsonObject { ["estrutura"] = est };
        }
    }
}
