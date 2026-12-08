// Componente "Otimizar" (C#): o mesmo do otimizar_gh.py, com as mesmas entradas e saídas.
// O Grasshopper gera a geometria de cada variante; o servidor Python avalia na GPU.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json.Nodes;
using GH_IO.Serialization;
using Grasshopper.GUI;
using Grasshopper.GUI.Canvas;
using Grasshopper.Kernel;
using Grasshopper.Kernel.Attributes;
using Grasshopper.Kernel.Types;
using Arara.Cliente;
using Arara.Plugin;
using Arara.UI;
using Rhino;

namespace Arara.GH
{
    public class OtimizarComponent : GH_Component, IHospedeiroPainel
    {
        const string RaizPadrao = @"C:\Users\PC\Documents\plugin-otimizacao";
        const string ChaveConfig = "arara.janela";
        static readonly string[] Outras = { "barras", "apoios", "cargas", "secao" };
        static List<string>? metricas;     // cache de GET /metricas
        LacoGH? laco;
        // janela de Otimização (4f2): a configuração dela é salva no .gh (Write/Read)
        Configuracao config = new Configuracao();
        JanelaOtimizacao? janela;
        bool pedidoIniciar;
        List<string> problemaPainel = new List<string>();
        Opcoes opcoesPainel = Opcoes.De(null);
        string raizVista = RaizPadrao;

        public OtimizarComponent()
            : base("Otimizar", "Otimizar",
                   "O Grasshopper gera a geometria; o motor em Python avalia na GPU e otimiza (protocolo v1).\n" +
                   "Ligue em genoma os sliders e Value Lists; a geometria nas entradas por rótulo; " +
                   "escreva o problema e aperte iniciar. Esc ou parar interrompem.\n" +
                   "Duplo clique abre a janela de Otimização (objetivos, restrições e gráficos ao vivo).",
                   "Arara", "Otimização")
        { }

        public override Guid ComponentGuid => new Guid("c3a1f6d2-8b4e-4a0f-9e57-2d6b1f0a7c93");
        public override GH_Exposure Exposure => GH_Exposure.primary;

        protected override void RegisterInputParams(GH_InputParamManager p)
        {
            void Lista(string nome, string desc) => p[p.AddGenericParameter(nome, nome, desc, GH_ParamAccess.list)].Optional = true;
            void Textos(string nome, string desc) => p[p.AddTextParameter(nome, nome, desc, GH_ParamAccess.list)].Optional = true;
            void Botao(string nome) => p[p.AddBooleanParameter(nome, nome, "botão", GH_ParamAccess.item)].Optional = true;
            Lista("genoma", "sliders (contínuo/inteiro) e Value Lists (categórico) que o otimizador mexe; nome = NickName");
            foreach (var r in Geometria.Projeto) Lista(r, "geometria do projeto: " + r + " (Brep, Mesh, Surface, Extrusion)");
            foreach (var r in Geometria.Fixos) Lista(r, "geometria fixa (mandada uma vez só): " + r);
            Lista("barras", "linhas/curvas das barras (estrutura)");
            Lista("apoios", "pontos de apoio");
            Lista("cargas", "pontos com carga (força em opcoes: forca = 0,0,-10)");
            Textos("secao", "seção do catálogo TUBOS (ex. RO114.3/4): uma ou uma por barra");
            Textos("problema", "uma linha por objetivo/restrição: max sol_luz.da, sol_luz.ase, sol_luz.udi >= 50 " +
                               "(se ligado, manda no problema; desligado, vale o da janela)");
            Textos("opcoes", "chave = valor (populacao, geracoes, nivel, caso, malha, lote, modo, porta…)");
            Botao("iniciar");
            Botao("parar");
            Botao("avaliar");
            // no fim, para os .gh salvos antes continuarem abrindo com as entradas no lugar
            Textos("programa", "saída dos componentes Lote e/ou Programa (módulo programa: CA, taxa de ocupação, " +
                               "recuos, áreas por uso, adjacências); ou 'necessidades = arquivo.json' em opcoes");
            // 4f3 (também no fim): cena (Edifício/Entorno), clima e genes
            Lista("cena", "saídas dos componentes Edifício e Entorno (somam-se às entradas por rótulo)");
            p[p.AddGenericParameter("clima", "clima", "componente Clima (manda no 'epw =' do painel opcoes)",
                                    GH_ParamAccess.item)].Optional = true;
            p[p.AddGenericParameter("genes", "genes", "componente Genes (no lugar de 'genoma'; use um ou outro)",
                                    GH_ParamAccess.item)].Optional = true;
        }

        protected override void RegisterOutputParams(GH_OutputParamManager p)
        {
            p.AddTextParameter("log", "log", "mensagens", GH_ParamAccess.item);
            p.AddTextParameter("progresso", "progresso", "geração e lote", GH_ParamAccess.item);
            p.AddTextParameter("metricas", "metricas", "todas as métricas do servidor", GH_ParamAccess.list);
            p.AddTextParameter("valores", "valores", "métricas da variante atual (botão avaliar)", GH_ParamAccess.list);
        }

        // ------------------------------------------------------------ entradas
        static List<object?> Objetos(IGH_DataAccess DA, string nome)
        {
            var l = new List<IGH_Goo>();
            DA.GetDataList(nome, l);
            return l.Select(g => g?.ScriptVariable()).ToList();
        }

        static List<string> Textos(IGH_DataAccess DA, string nome)
        {
            var l = new List<string>();
            DA.GetDataList(nome, l);
            return l.Where(s => s != null).ToList();
        }

        static bool Botao(IGH_DataAccess DA, string nome)
        {
            bool b = false;
            DA.GetData(nome, ref b);
            return b;
        }

        static Dictionary<string, List<object?>> Entradas(IGH_DataAccess DA)
        {
            var d = new Dictionary<string, List<object?>>();
            foreach (var r in Geometria.Projeto.Concat(Geometria.Fixos).Concat(Outras))
                d[r] = r == "secao" ? Textos(DA, r).Cast<object?>().ToList() : Objetos(DA, r);
            List<object?> cena;
            try { cena = Objetos(DA, "cena"); } catch { cena = new List<object?>(); }   // .gh sem a entrada
            ParteCena.Juntar(cena, d);
            return d;
        }

        /// <summary>Componente Genes ligado em 'genes' (null = usar a entrada 'genoma').</summary>
        Guid? genesFonte;

        static Guid? GenesDe(IGH_DataAccess DA)
        {
            IGH_Goo? g = null;
            try { DA.GetData("genes", ref g); } catch { return null; }
            return g?.ScriptVariable() is GenesRef r ? r.Componente : (Guid?)null;
        }

        /// <summary>Genoma: do componente Genes, se ligado; senão os sliders da entrada 'genoma'
        /// (menos os que a aba Otimização do painel tirou).</summary>
        List<Gene> Genes() => Genoma.De(FonteGenoma(), config.GenesFora);

        /// <summary>Componente cujos sliders formam o genoma: o Genes ligado em 'genes' ou este.</summary>
        GH_Component FonteGenoma()
        {
            if (genesFonte == null) return this;
            if (Params.Input.First(p => p.NickName == "genoma").SourceCount > 0)
                throw new InvalidOperationException("ligue os sliders em 'genoma' OU o componente Genes em 'genes', não os dois");
            return OnPingDocument()?.FindObject(genesFonte.Value, true) as GH_Component
                   ?? throw new InvalidOperationException("o componente Genes ligado em 'genes' não está no documento");
        }

        static string? EpwDoClima(IGH_DataAccess DA)
        {
            IGH_Goo? g = null;
            try { DA.GetData("clima", ref g); } catch { return null; }
            return (g?.ScriptVariable() as ClimaEpw)?.Caminho;
        }

        // ------------------------------------------------------------ servidor e pasta do projeto
        string Raiz(Opcoes op) => ServidorGH.Raiz(this, op);

        static void SubirServidor(string raiz, int porta) => Servidor.Subir(raiz, porta);

        static JsonArray Arr(IEnumerable<string> s) => new JsonArray(s.Select(x => (JsonNode)x).ToArray());

        /// <summary>Programa (lote + necessidades): painel opcoes `necessidades =` e entrada programa.</summary>
        static JsonObject? ProgramaDe(IGH_DataAccess DA, Opcoes op)
        {
            var p = ProgramaJson.Juntar(Textos(DA, "programa"), op.Necessidades());
            return p.Count > 0 ? p : null;
        }

        static JsonObject PedidoBase(Opcoes op, IEnumerable<string> problema, JsonObject? programa)
        {
            var d = new JsonObject
            {
                ["versao"] = ClienteProtocolo.Versao, ["problema"] = Arr(problema),
                ["nivel"] = op.Texto("nivel", "rapido"),
                ["escala"] = RhinoMath.UnitScale(RhinoDoc.ActiveDoc.ModelUnitSystem, UnitSystem.Meters),
                ["materiais"] = op.Materiais(),
            };
            if (op.Tem("epw")) d["epw"] = op.Texto("epw", "");
            var cc = op.CarbonoCusto();
            if (cc != null) d["carbono_custo"] = cc;
            var vento = op.Vento();
            if (vento != null) d["vento"] = vento;
            if (programa != null) d["programa"] = programa;
            return d;
        }

        static string Junto(IEnumerable<string> log) => string.Join("\n", log);

        // ------------------------------------------------------------ SolveInstance
        protected override void SolveInstance(IGH_DataAccess DA)
        {
            // 1) chamado pelo próprio laço: só captura a geometria desta variante
            if (laco != null && laco.Capturando)
            {
                try { laco.Captura = new Gerado(Geometria.Atual(Entradas(DA), laco.Op)); }
                catch (Exception ex) { laco.Captura = new Gerado(null, ex.Message); }
                DA.SetData("log", Junto(laco.Ciclo.Log));
                DA.SetData("progresso", laco.Ciclo.Progresso());
                return;
            }
            string? log = null;
            try
            {
                log = Resolver(DA);
            }
            catch (Exception ex)
            {
                AddRuntimeMessage(GH_RuntimeMessageLevel.Error, ex.Message);
                log = "ERRO:\n" + ex;
            }
            if (log == null)
                log = laco != null ? Junto(laco.Ciclo.Log)
                    : "Ligue os sliders em 'genoma', a geometria nas entradas por rótulo, escreva o problema e aperte 'iniciar'.";
            DA.SetData("log", log);
            if (laco != null) DA.SetData("progresso", laco.Ciclo.Ativo ? laco.Ciclo.Progresso() : laco.Ciclo.Estado);
        }

        /// <summary>Problema: o painel 'problema' se estiver ligado; senão o da janela.</summary>
        List<string> Problema(IGH_DataAccess DA)
        {
            var p = Textos(DA, "problema");
            problemaPainel = p;
            if (p.Count > 0) return p;
            if (config.Objetivos.Count == 0)
                throw new InvalidOperationException("sem problema: dê duplo clique no componente para abrir a janela " +
                                                    "de Otimização, ou ligue um Panel em 'problema'");
            return config.Problema();
        }

        string? Resolver(IGH_DataAccess DA)
        {
            var linhasOp = Textos(DA, "opcoes");
            opcoesPainel = Opcoes.De(linhasOp);
            problemaPainel = Textos(DA, "problema");
            // a janela dá os padrões (nivel, populacao, geracoes, algoritmo); o painel opcoes manda
            // componente Clima ligado: o EPW dele manda (entra por último no painel opcoes)
            var epwClima = EpwDoClima(DA);
            var climaEpw = epwClima != null ? new[] { "epw = " + epwClima } : Array.Empty<string>();
            genesFonte = GenesDe(DA);
            var op = Opcoes.De(config.ComoOpcoes().Concat(linhasOp).Concat(climaEpw));
            raizVista = Raiz(op);
            bool pediu = pedidoIniciar;
            pedidoIniciar = false;
            int porta = op.Int("porta", 8765);
            bool rodando = laco != null && laco.Ciclo.Ativo;
            string? log = null;
            if (Botao(DA, "parar") && rodando)
            {
                laco!.Parar("botão parar");
                return Junto(laco.Ciclo.Log);
            }
            bool iniciar = (Botao(DA, "iniciar") || pediu) && !rodando;
            if (iniciar && op.Texto("modo", "").ToLowerInvariant() == "trabalhador")
            {
                laco = new LacoGH(this, op, null, Genes(), null);   // mesmos sliders do principal
            }
            else if (iniciar)
            {
                var genes = Genes();
                var problema = Problema(DA);
                string raiz = Raiz(op), caso = op.Texto("caso", "gh");
                var pedido = PedidoBase(op, problema, ProgramaDe(DA, op));
                pedido["parametros"] = new JsonArray(genes.Select(g => g.Protocolo.DeepClone()).ToArray());
                pedido["algoritmo"] = op.Texto("algoritmo", "auto");
                pedido["populacao"] = op.Int("populacao", 48);
                pedido["geracoes"] = op.Int("geracoes", 20);
                pedido["semente"] = op.Int("semente", 0);
                pedido["caso"] = caso;
                pedido["saida"] = Path.Combine(raiz, "resultados", caso);
                pedido["cliente"] = new JsonObject
                {
                    ["genoma"] = new JsonArray(genes.Select(g => (JsonNode)new JsonObject
                    {
                        ["nome"] = g.Nome, ["guid"] = g.Objeto.InstanceGuid.ToString(), ["tipo"] = g.Tipo,
                    }).ToArray()),
                    ["arquivo_gh"] = OnPingDocument()?.FilePath,
                    ["componente"] = "Arara.gha " + new AraraInfo().Version,
                };
                var fixas = Geometria.Malhas(Entradas(DA), Geometria.Fixos, Geometria.Parametros(op.Texto("malha", "minima")));
                if (fixas.Count > 0) pedido["fixas"] = new JsonObject { ["malhas"] = fixas };
                // 4f5: "gerador = predio|trelica" (janela ou painel opcoes) → o servidor gera a geometria com os
                // nomes dos sliders; o GH não recalcula nada durante a otimização (o laço só acompanha)
                Nativo.NoPedido(pedido, op);
                if (pedido["gerador"] != null && J.Texto(pedido["gerador"]) == "trelica") pedido.Remove("fixas");
                laco = new LacoGH(this, op, pedido, genes, () => SubirServidor(raiz, porta));
            }
            var valores = new List<string>();
            if (Botao(DA, "avaliar")) log = Avaliar(DA, op, porta, valores);
            if (valores.Count > 0) DA.SetDataList("valores", valores);

            using var cli = new ClienteProtocolo(porta);
            if (cli.Vivo())
            {
                if (metricas == null)
                {
                    metricas = new List<string>();
                    if (cli.Metricas()["metricas"] is JsonObject m)
                        foreach (var mod in m.OrderBy(kv => kv.Key, StringComparer.Ordinal))
                            foreach (var kv in ((JsonObject)mod.Value!).OrderBy(kv => kv.Key, StringComparer.Ordinal))
                                metricas.Add(mod.Key + "." + kv.Key + "  [" + J.Texto(kv.Value!["unidade"]) + ", "
                                             + J.Texto(kv.Value!["sentido"]) + "]  " + J.Texto(kv.Value!["descricao"]));
                }
                DA.SetDataList("metricas", metricas);
            }
            return log;
        }

        /// <summary>Avalia a variante do canvas (sem otimizar) e grava a referência da validação.</summary>
        string Avaliar(IGH_DataAccess DA, Opcoes op, int porta, List<string> valores)
        {
            string raiz = Raiz(op);
            using var cli = new ClienteProtocolo(porta);
            if (!cli.Vivo())
            {
                SubirServidor(raiz, porta);
                return "Subindo o servidor… aperte 'avaliar' de novo em ~20 s.";
            }
            var entradas = Entradas(DA);
            var sw = Stopwatch.StartNew();
            var geo = Geometria.Atual(entradas, op);
            double tGh = sw.Elapsed.TotalSeconds;
            var pedido = PedidoBase(op, Problema(DA), ProgramaDe(DA, op));
            pedido["geometrias"] = new JsonArray(geo);
            var fixas = Geometria.Malhas(entradas, Geometria.Fixos, Geometria.Parametros(op.Texto("malha", "minima")));
            if (fixas.Count > 0) pedido["fixas"] = new JsonObject { ["malhas"] = fixas };
            var r = cli.Avaliar(pedido);
            if (r["valores"] is JsonObject vs)
                foreach (var kv in vs.OrderBy(kv => kv.Key, StringComparer.Ordinal))
                    valores.Add(kv.Key + " = " + J.Texto((kv.Value as JsonArray)?[0]));
            var genoma = new JsonObject();
            var parametros = new JsonArray();
            try
            {
                foreach (var g in Genes())
                {
                    genoma[g.Nome] = g.Original.DeepClone();
                    parametros.Add(g.Protocolo.DeepClone());
                }
            }
            catch { }
            string pasta = Path.Combine(raiz, "testes", "referencias", "gh");
            Directory.CreateDirectory(pasta);
            string arq = Path.Combine(pasta, "variante_" + op.Texto("caso", "gh") + ".json");
            var refe = (JsonObject)pedido.DeepClone();
            refe["genoma"] = genoma;
            refe["parametros"] = parametros;
            refe["valores_gh"] = r["valores"]?.DeepClone();
            refe["tempo_gh_s"] = tGh;
            File.WriteAllText(arq, refe.ToJsonString(), new UTF8Encoding(false));   // escapa acentos: ASCII puro
            return string.Format(System.Globalization.CultureInfo.InvariantCulture,
                                 "Avaliado em {0:0.00} s (GH {1:0} ms para malhar e converter). Gravado {2}",
                                 J.Num(r["tempo_s"], 0), 1000 * tGh, arq);
        }

        // ------------------------------------------------------------ janela de Otimização (4f2)
        public void AbrirJanela()
        {
            if (janela != null && !janela.IsDisposed)
            {
                janela.BringToFront();
                return;
            }
            string pastaWeb = Path.Combine(Path.GetDirectoryName(
                Grasshopper.Instances.ComponentServer.FindAssemblyByObject(this)?.Location ?? "") ?? "", "web");
            janela = new JanelaOtimizacao(this, pastaWeb) { Owner = Rhino.UI.RhinoEtoApp.MainWindow };
            janela.Closed += (s, e) => janela = null;
            janela.Show();
        }

        public override void AppendAdditionalMenuItems(System.Windows.Forms.ToolStripDropDown menu)
        {
            base.AppendAdditionalMenuItems(menu);
            Menu_AppendItem(menu, "Abrir janela de Otimização…", (s, e) => AbrirJanela());
        }

        public override void CreateAttributes() => m_attributes = new AtributosOtimizar(this);

        public override void AddedToDocument(GH_Document document)
        {
            base.AddedToDocument(document);
            Hospedeiros.Registrar(this);          // aba Otimização do painel do Rhino (4f4)
        }

        public override void RemovedFromDocument(GH_Document document)
        {
            janela?.Close();
            Hospedeiros.Remover(this);
            base.RemovedFromDocument(document);
        }

        // IHospedeiroPainel (aba Otimização do painel, 4f4)
        string IHospedeiroPainel.Id => InstanceGuid.ToString();
        bool IHospedeiroPainel.Vivo
        {
            get
            {
                var d = OnPingDocument();
                return d != null && Grasshopper.Instances.DocumentServer.Any(x => x == d);
            }
        }

        JsonArray IHospedeiroPainel.Genes() => Genoma.ParaPainel(FonteGenoma(), config.GenesFora);

        void IHospedeiroPainel.MudarGene(JsonObject g)
        {
            string id = J.Texto(g["id"]) ?? "";
            if (id == "") return;
            bool usar = !(g["usar"] is JsonValue u && u.TryGetValue<bool>(out var b) && !b);
            config.GenesFora.Remove(id);
            if (!usar) config.GenesFora.Add(id);
            double mn = J.Num(g["min"]), mx = J.Num(g["max"]);
            var fonte = FonteGenoma();
            if (!double.IsNaN(mn) || !double.IsNaN(mx))
                OnPingDocument()?.ScheduleSolution(5, d => Genoma.Faixa(fonte, id, double.IsNaN(mn) ? (double?)null : mn,
                                                                        double.IsNaN(mx) ? (double?)null : mx));
            OnPingDocument()?.Modified();
        }

        public override bool Write(GH_IWriter writer)
        {
            writer.SetString(ChaveConfig, config.ParaJson().ToJsonString());
            return base.Write(writer);
        }

        public override bool Read(GH_IReader reader)
        {
            string txt = "";
            if ((reader.TryGetString(ChaveConfig, ref txt) || reader.TryGetString("otimiza.janela", ref txt)) && !string.IsNullOrEmpty(txt))   // otimiza.*: antes do nome Arara
            {
                try { config = Configuracao.DeJson(JsonNode.Parse(txt)); }
                catch (Exception) { config = new Configuracao(); }
            }
            return base.Read(reader);
        }

        // IAnfitriao
        Configuracao IAnfitriao.Config => config;
        void IAnfitriao.ConfigMudou() => OnPingDocument()?.Modified();      // pede para salvar o .gh
        IList<string> IAnfitriao.ProblemaDoPainel => problemaPainel;
        IEnumerable<string> IAnfitriao.OpcoesDoPainel => opcoesPainel.Itens.Select(kv => kv.Key);
        int IAnfitriao.Porta => opcoesPainel.Int("porta", 8765);
        bool IAnfitriao.Rodando => laco != null && laco.Ciclo.Ativo;
        string? IAnfitriao.ArquivoResultado =>
            Path.Combine(raizVista, "resultados", opcoesPainel.Texto("caso", "gh"), "resultado.json");
        string IAnfitriao.Titulo => (OnPingDocument()?.DisplayName ?? "Grasshopper") + " · " + NickName;

        void IAnfitriao.Iniciar()
        {
            pedidoIniciar = true;
            ExpireSolution(true);                       // o SolveInstance lê as entradas e inicia
        }

        void IAnfitriao.Parar() => laco?.Parar("janela");

        void IAnfitriao.LigarServidor() => SubirServidor(raizVista, opcoesPainel.Int("porta", 8765));

        void IAnfitriao.Aplicar(JsonObject parametros)
        {
            if (laco != null && laco.Ciclo.Ativo) return;
            var genes = Genes();
            var doc = OnPingDocument();
            if (doc == null) return;
            // fora da solução em curso: põe os valores e recalcula (a geometria aparece no Rhino)
            doc.ScheduleSolution(5, d => Genoma.Aplicar(genes, parametros));
        }
    }

    /// <summary>Duplo clique no componente abre a janela de Otimização.</summary>
    sealed class AtributosOtimizar : GH_ComponentAttributes
    {
        public AtributosOtimizar(OtimizarComponent dono) : base(dono) { }

        public override GH_ObjectResponse RespondToMouseDoubleClick(GH_Canvas sender, GH_CanvasMouseEvent e)
        {
            ((OtimizarComponent)Owner).AbrirJanela();
            return GH_ObjectResponse.Handled;
        }
    }
}
