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
using Otimiza.Cliente;
using Rhino;
using Rhino.Display;
using Rhino.Geometry;

namespace Otimiza.GH
{
    /// <summary>Pasta do projeto e subida do servidor (comum ao Otimizar e às análises).</summary>
    static class Servidor
    {
        public const string RaizPadrao = @"C:\Users\PC\Documents\plugin-otimizacao";

        public static string Raiz(IGH_DocumentObject comp, Opcoes op)
        {
            if (op.Tem("raiz")) return op.Texto("raiz", RaizPadrao);
            var candidatos = new List<string?>();
            try { candidatos.Add(Grasshopper.Instances.ComponentServer.FindAssemblyByObject(comp)?.Location); } catch { }
            candidatos.Add(comp.OnPingDocument()?.FilePath);
            foreach (var c in candidatos)
            {
                if (string.IsNullOrEmpty(c)) continue;
                for (var dir = Path.GetDirectoryName(c); !string.IsNullOrEmpty(dir); dir = Path.GetDirectoryName(dir))
                    if (File.Exists(Path.Combine(dir, "CLAUDE.md")) && Directory.Exists(Path.Combine(dir, "src", "otimiza")))
                        return dir;
            }
            return RaizPadrao;
        }

        public static void Subir(string raiz, int porta)
        {
            var info = new ProcessStartInfo(Path.Combine(raiz, ".venv", "Scripts", "python.exe"),
                                            "-m otimiza.servidor --porta " + porta)
            {
                WorkingDirectory = raiz, UseShellExecute = false, CreateNoWindow = false,
            };
            info.Environment["PYTHONPATH"] = Path.Combine(raiz, "src");
            info.Environment["PYTHONIOENCODING"] = "utf-8";
            Process.Start(info);
        }

        /// <summary>Entradas por rótulo (todas as chaves que a Geometria espera, vazias).</summary>
        public static Dictionary<string, List<object?>> Vazias()
        {
            var d = new Dictionary<string, List<object?>>();
            foreach (var r in Geometria.Projeto.Concat(Geometria.Fixos).Concat(new[] { "barras", "apoios", "cargas", "secao" }))
                d[r] = new List<object?>();
            return d;
        }
    }

    public abstract class AnaliseComponent : GH_Component
    {
        protected AnaliseComponent(string nome, string apelido, string desc)
            : base(nome, apelido, desc, "Otimiza", "Análise") { }

        protected abstract string Modulo { get; }
        protected virtual bool UsaCena => true;
        protected virtual bool UsaClima => true;
        protected virtual bool TemCampos => false;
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
                p[p.AddGenericParameter("clima", "clima", "componente Clima (sem ele: 'epw =' em opcoes ou o 1º EPW de data/epw)",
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
                                 "porta, caso = nome grava resultados/<caso>/analise_<módulo>.json)", GH_ParamAccess.list)].Optional = true;
            p[p.AddBooleanParameter("ao_vivo", "ao_vivo", "recalcula a cada mudança (padrão: sim)", GH_ParamAccess.item, true)].Optional = true;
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
            bool aoVivo = Ler(DA, "ao_vivo", true);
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
            var metricas = Textos(DA, "metricas");
            var p = new Pedido
            {
                Base = pedido, Metricas = metricas, Campo = campo, Porta = porta,
                Raiz = Servidor.Raiz(this, op), Caso = op.Tem("caso") ? op.Texto("caso", "") : null,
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
                                     ["componente"] = "Otimiza.gha " + new OtimizaInfo().Version };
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
                malhaCor = MalhaColorida(campoAtual, legMin, legMax, pal);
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

        static Mesh MalhaColorida(CampoVariante c, double min, double max, Paleta pal)
        {
            var m = new Mesh();
            var t = c.Triangulos;
            for (int i = 0; i < c.N; i++)
            {
                var cor = pal.Cor(c.Valores[i], min, max);
                var col = Color.FromArgb(cor[0], cor[1], cor[2]);
                for (int k = 0; k < 3; k++)
                {
                    m.Vertices.Add(t[9 * i + 3 * k], t[9 * i + 3 * k + 1], t[9 * i + 3 * k + 2]);
                    m.VertexColors.Add(col);
                }
                m.Faces.AddFace(3 * i, 3 * i + 1, 3 * i + 2);
            }
            m.Normals.ComputeNormals();
            return m;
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
            // legenda à esquerda, de baixo para cima (contínua: 11 valores, como o Ladybug; em degraus: uma
            // caixa por faixa com o limite de baixo, e o máximo no topo só em texto)
            var rot = paleta.Legenda(legMin, legMax);
            int h = args.Viewport.Bounds.Height, x = 20, lado = 16, y0 = h - 40;
            for (int k = 0; k < rot.Count; k++)
            {
                var (_, texto, cor) = rot[k];
                int y = y0 - (lado + 2) * k;
                if (cor != null)
                    args.Display.Draw2dRectangle(new Rectangle(x, y, lado, lado), Color.Black, 1, Color.FromArgb(cor[0], cor[1], cor[2]));
                args.Display.Draw2dText(texto, Color.Black, new Point2d(x + lado + 6, cor != null ? y + 2 : y + lado - 6), false, 12);
            }
            args.Display.Draw2dText(campoAtual.Nome + " [" + campoAtual.Unidade + "]", Color.Black,
                                    new Point2d(x, y0 - (lado + 2) * rot.Count - 4), false, 13);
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
                   "Campo colorido: utci_conforto (padrão, se houver 'entorno'), utci_calor, utci_frio.")
        { }

        public override Guid ComponentGuid => new Guid("8475df9e-873b-4997-b799-f9fcae7abead");
        protected override string Modulo => "termico";
        protected override bool TemCampos => true;
        protected override string? CampoPadrao(IDictionary<string, List<object?>> e) =>
            e.TryGetValue("entorno", out var l) && l.Count > 0 ? "utci_conforto" : null;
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
