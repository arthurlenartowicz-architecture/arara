// 4f5 · Parâmetros nativos no painel: o servidor gera e avalia (sem o Grasshopper) e o Rhino só mostra.
// HospedeiroNativo faz, para a aba Otimização, o papel que o componente Otimizar faz no modo GH: genes
// (aqui, a tabela de parâmetros do gerador), configuração (salva no .3dm), iniciar, parar e "aplicar"
// (aqui, desenhar a solução no DisplayConduit). Contexto e entorno vêm das etiquetas da aba Cena. Nada
// entra no documento, a não ser pelo "Criar no Rhino" (layer nova, só objetos novos, com desfazer).
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using Arara.Cliente;
using Rhino;
using Rhino.DocObjects;
using Rhino.Geometry;

namespace Arara.Plugin
{
    public sealed class HospedeiroNativo : IHospedeiroPainel
    {
        const string Secao = "arara", Chave = "nativo";
        public const string Caso = "nativo";
        /// <summary>GET /geradores (lido uma vez por sessão do Rhino).</summary>
        public static JsonObject? Catalogo;

        readonly EstadoPainel estado;
        public Configuracao Config { get; }
        int? rodada;                 // rodada do /iniciar deste painel (o /progresso diz se ainda é ela)
        bool iniciando;
        public JsonObject? UltimoPedido { get; private set; }   // gerador/fixos/escala da última otimização
        public string? Erro;

        public HospedeiroNativo(EstadoPainel estado)
        {
            this.estado = estado;
            Config = Configuracao.DeJson(Ler(estado.Doc));
            if (!Arara.Cliente.Nativo.Ativo(Config.Gerador)) Config.Gerador = "predio";
        }

        static JsonNode? Ler(RhinoDoc doc)
        {
            try { return JsonNode.Parse(doc.Strings.GetValue(Secao, Chave) ?? ""); } catch { return null; }
        }

        // ------------------------------------------------------------ IHospedeiroPainel / IAnfitriao
        public string Id => "nativo";
        public bool Vivo => true;
        public string Titulo => "Nativo · " + (J.Texto(CatalogoDoGerador?["titulo"]) ?? Config.Gerador);
        public int Porta => estado.Porta;
        public IList<string> ProblemaDoPainel => Array.Empty<string>();
        public IEnumerable<string> OpcoesDoPainel => Array.Empty<string>();
        public bool Rodando => iniciando || rodada != null && ativo;
        bool ativo;
        public string? ArquivoResultado => Path.Combine(Raiz, "resultados", Caso, "resultado.json");
        string Raiz => Calculo.Raiz(estado.Doc, estado.Config.Opcoes("sol_luz"));

        public JsonObject? CatalogoDoGerador => Catalogo?["geradores"]?[Config.Gerador] as JsonObject;

        public void ConfigMudou() => estado.Doc.Strings.SetString(Secao, Chave, Config.ParaJson().ToJsonString(ClienteProtocolo.Json));

        public JsonArray Genes() => Arara.Cliente.Nativo.Genes(CatalogoDoGerador, Config.Nativo);

        public void MudarGene(JsonObject gene)
        {
            Config.Nativo = Arara.Cliente.Nativo.Mudar(Config.Nativo, gene);
            ConfigMudou();
        }

        /// <summary>/progresso visto pelo painel: a otimização ainda é a deste painel e está andando?</summary>
        public void Viu(JsonObject? progresso)
        {
            if (progresso == null || iniciando) return;
            ativo = J.Int(progresso["rodada"], -1) == rodada
                    && (J.Texto(progresso["estado"]) == "gerando" || J.Texto(progresso["estado"]) == "avaliando");
            if (!ativo) rodada = null;
        }

        /// <summary>Pedido do /iniciar (na thread da interface: lê a cena).</summary>
        public JsonObject Pedido()
        {
            if (CatalogoDoGerador == null) throw new InvalidOperationException("servidor sem o catálogo de geradores (ligue o servidor)");
            var erros = Config.Validar();
            if (erros.Count > 0) throw new InvalidOperationException(string.Join("; ", erros));
            var (parametros, fixos) = Arara.Cliente.Nativo.Pedido(Genes());
            var cfg = estado.Config;
            var op = cfg.Opcoes("sol_luz");
            var pedido = new JsonObject
            {
                ["versao"] = ClienteProtocolo.Versao, ["gerador"] = Config.Gerador, ["fixos"] = fixos,
                ["parametros"] = parametros, ["problema"] = new JsonArray(Config.Problema().Select(l => (JsonNode)l).ToArray()),
                ["nivel"] = Config.Nivel, ["algoritmo"] = Config.Algoritmo, ["populacao"] = Config.Populacao,
                ["geracoes"] = Config.Geracoes, ["semente"] = Config.Semente,
                ["escala"] = Unidades.ParaMetro(estado.Doc), ["materiais"] = op.Materiais(),
                ["caso"] = Caso, ["saida"] = Path.Combine(Raiz, "resultados", Caso),
                ["cliente"] = new JsonObject
                {
                    ["painel"] = "nativo", ["arquivo_3dm"] = estado.Doc.Path,
                    ["componente"] = "Arara.Rhino " + typeof(HospedeiroNativo).Assembly.GetName().Version,
                },
            };
            string? epw = J.Texto(cfg.Secao("cena")["epw"]);
            if (!string.IsNullOrEmpty(epw)) pedido["epw"] = epw;
            var cc = cfg.Opcoes("carbono_custo").CarbonoCusto();
            if (cc != null) pedido["carbono_custo"] = cc;
            var vento = cfg.Opcoes("vento").Vento();
            if (vento != null) pedido["vento"] = vento;
            foreach (var m in new[] { "sol_luz", "termico", "vistas" })   // 6a/6b: período, céu, hora do UTCI, alvos
                Analise.CompletarJifto(pedido, cfg.Opcoes(m), m);
            if (Config.Gerador == "predio")      // contexto e entorno marcados na aba Cena (o edifício marcado não entra)
            {
                var e = estado.Cena.Entradas.ToDictionary(kv => kv.Key, kv => kv.Value.ToList());
                var fixas = Geometria.Malhas(e, Geometria.Fixos, Geometria.Parametros(op.Texto("malha", "minima")));
                if (fixas.Count > 0) pedido["fixas"] = new JsonObject { ["malhas"] = fixas };
            }
            return pedido;
        }

        public void Iniciar()
        {
            JsonObject pedido;
            try { pedido = Pedido(); }
            catch (Exception ex) { Erro = ex.Message; throw; }
            Erro = null;
            iniciando = true;
            UltimoPedido = new JsonObject
            {
                ["gerador"] = pedido["gerador"]!.DeepClone(), ["fixos"] = pedido["fixos"]!.DeepClone(),
                ["escala"] = pedido["escala"]!.DeepClone(), ["materiais"] = pedido["materiais"]!.DeepClone(),
            };
            string raiz = Raiz;
            int porta = Porta;
            Task.Run(() =>
            {
                using var cli = new ClienteProtocolo(porta);
                Servidor.Garantir(cli, raiz, porta);
                return cli.Iniciar(pedido);
            }).ContinueWith(t => RhinoApp.InvokeOnUiThread((Action)(() =>
            {
                iniciando = false;
                if (t.IsFaulted) { Erro = t.Exception?.GetBaseException().Message; estado.AvisarErro("Otimização nativa: " + Erro); }
                else { rodada = J.Int(t.Result["rodada"], -1); ativo = true; }
                estado.EnviarOtimizacao();
            })));
        }

        /// <summary>Inicia e espera o fim (comando -AraraNativo, para os scripts de conferência).</summary>
        public JsonObject IniciarAgora(Action<string>? log = null)
        {
            var pedido = Pedido();
            UltimoPedido = new JsonObject
            {
                ["gerador"] = pedido["gerador"]!.DeepClone(), ["fixos"] = pedido["fixos"]!.DeepClone(),
                ["escala"] = pedido["escala"]!.DeepClone(), ["materiais"] = pedido["materiais"]!.DeepClone(),
            };
            using var cli = new ClienteProtocolo(Porta);
            Servidor.Garantir(cli, Raiz, Porta);
            var r = cli.Iniciar(pedido);
            rodada = J.Int(r["rodada"], -1);
            ativo = true;
            string visto = "";
            while (J.Texto(r["estado"]) == "gerando" || J.Texto(r["estado"]) == "avaliando")
            {
                RhinoApp.Wait();
                System.Threading.Thread.Sleep(20);
                r = cli.Estado();
                var txt = "geração " + J.Int(r["geracao"]) + "/" + J.Int(r["geracoes"]);
                if (txt != visto) { visto = txt; log?.Invoke(txt); }
            }
            ativo = false;
            return r;
        }

        public void Parar()
        {
            int porta = Porta;
            Task.Run(() => { using var cli = new ClienteProtocolo(porta); cli.Parar(); });
        }

        /// <summary>"Aplicar" no modo nativo = desenhar a solução (nada vai para o documento).</summary>
        public void Aplicar(JsonObject parametros) => estado.MostrarSolucao(parametros);

        public void LigarServidor() => Servidor.Subir(Raiz, Porta);

        /// <summary>Pedido do POST /gerar: gerador e fixos da última otimização deste painel (ou da tabela atual).</summary>
        public JsonObject PedidoGerar(JsonObject parametros)
        {
            JsonObject b;
            if (UltimoPedido != null) b = (JsonObject)UltimoPedido.DeepClone();
            else
            {
                var fixos = new JsonObject();
                foreach (var g in Genes().OfType<JsonObject>())
                    if (g["valor"] != null) fixos[J.Texto(g["nome"]) ?? ""] = g["valor"]!.DeepClone();
                b = new JsonObject
                {
                    ["gerador"] = Config.Gerador, ["fixos"] = fixos, ["escala"] = Unidades.ParaMetro(estado.Doc),
                    ["materiais"] = estado.Config.Opcoes("sol_luz").Materiais(),
                };
            }
            b["versao"] = ClienteProtocolo.Versao;
            b["parametros"] = new JsonArray(parametros.DeepClone());
            return b;
        }
    }

    /// <summary>Geometria do protocolo (resposta do /gerar, unidades do modelo) → objetos do Rhino por rótulo.</summary>
    public static class GeometriaNativa
    {
        public static List<(GeometryBase g, string rotulo)> De(JsonObject geo)
        {
            var l = new List<(GeometryBase, string)>();
            if (geo["malhas"] is JsonObject ms)
                foreach (var kv in ms)
                {
                    var itens = kv.Value is JsonArray a ? a.OfType<JsonObject>() : new[] { kv.Value as JsonObject }.OfType<JsonObject>();
                    foreach (var m in itens) l.Add((Malha(m), kv.Key));
                }
            if (geo["estrutura"] is JsonObject est && est["barras"] is JsonArray bs)
                foreach (var b in bs.OfType<JsonArray>())
                {
                    var c = b.Select(x => J.Num(x)).ToArray();
                    l.Add((new LineCurve(new Point3d(c[0], c[1], c[2]), new Point3d(c[3], c[4], c[5])), "barra"));
                }
            return l;
        }

        static Mesh Malha(JsonObject m)
        {
            double[] v = m["vertices"] is JsonArray va ? va.Select(x => J.Num(x)).ToArray()
                : J.Texto(m["tipo_vertices"]) == "f8" ? Codificacao.Doubles(J.Texto(m["vertices"]) ?? "")
                : Codificacao.Floats(J.Texto(m["vertices"]) ?? "").Select(x => (double)x).ToArray();
            int[] f = m["faces"] is JsonArray fa ? fa.Select(x => J.Int(x)).ToArray() : Codificacao.Ints(J.Texto(m["faces"]) ?? "");
            var malha = new Mesh();
            for (int i = 0; i + 2 < v.Length; i += 3) malha.Vertices.Add(v[i], v[i + 1], v[i + 2]);
            for (int i = 0; i + 2 < f.Length; i += 3) malha.Faces.AddFace(f[i], f[i + 1], f[i + 2]);
            malha.Normals.ComputeNormals();
            malha.Compact();
            return malha;
        }

        /// <summary>"Criar no Rhino": a solução numa layer nova (nome único), cada objeto com a etiqueta do rótulo,
        /// para as outras abas poderem analisá-la. Só acrescenta objetos; um desfazer tira tudo.</summary>
        public static (string layer, int n) Criar(RhinoDoc doc, List<(GeometryBase g, string rotulo)> geo, string nomeBase)
        {
            uint u = doc.BeginUndoRecord("Arara: criar solução");
            try
            {
                string nome = nomeBase;
                for (int k = 2; doc.Layers.FindName(nome) != null; k++) nome = nomeBase + " (" + k + ")";
                int idx = doc.Layers.Add(new Layer { Name = nome, Color = Desenho.Vermelho });
                int n = 0;
                foreach (var (g, r) in geo)
                {
                    var at = new ObjectAttributes { LayerIndex = idx };
                    at.SetUserString(Etiquetas.Rotulo, r);
                    if (doc.Objects.Add(g.Duplicate(), at) != Guid.Empty) n++;
                }
                return (nome, n);
            }
            finally { doc.EndUndoRecord(u); doc.Views.Redraw(); }
        }
    }
}
