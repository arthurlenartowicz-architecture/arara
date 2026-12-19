// Estado do painel (4f4) para o documento ativo: configuração (salva no .3dm), cena lida pelas etiquetas,
// resultados por módulo, desenho na vista e a ponte com a página (painel.html). A página manda ações
// (Receber) e recebe o estado (Enviar). Nunca altera a geometria: as únicas escritas no documento são o
// UserText das etiquetas (por comandos, com desfazer) e a configuração em doc.Strings.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using Eto.Forms;
using Arara.Cliente;
using Rhino;
using Rhino.DocObjects;
using Rhino.UI;
using OpenFileDialog = Eto.Forms.OpenFileDialog;
using SaveFileDialog = Eto.Forms.SaveFileDialog;

namespace Arara.Plugin
{
    public sealed class EstadoPainel
    {
        const string Secao = "arara", Chave = "painel";
        static readonly string[] CoresUso = { "#2E5EAA", "#E0782F", "#3E8E5E", "#F0B400", "#6D5F8A", "#C8553D", "#5BA3B5", "#8C8A85", "#B5179E", "#7A9A3A" };
        static EstadoPainel? atual;
        static readonly ConduitArara conduit = new ConduitArara();

        public static EstadoPainel? Atual
        {
            get
            {
                var doc = RhinoDoc.ActiveDoc;
                if (doc == null) return null;
                if (atual == null || atual.Doc.RuntimeSerialNumber != doc.RuntimeSerialNumber) atual = new EstadoPainel(doc);
                return atual;
            }
        }

        public readonly RhinoDoc Doc;
        public ConfigPainel Config;
        public CenaLida Cena;
        public readonly Dictionary<string, ResultadoModulo> Resultados = new Dictionary<string, ResultadoModulo>();
        readonly HashSet<string> calculando = new HashSet<string>(), pendentes = new HashSet<string>();
        public string Pagina = "cena";
        string? otimizar;                         // id do componente Otimizar escolhido
        HospedeiroNativo? nativo;                 // 4f5: modo nativo (o servidor gera; sem GH)
        public HospedeiroNativo Nativo => nativo ??= new HospedeiroNativo(this);
        public bool ModoNativo => J.Texto(Config.Secao("otimizacao")["modo_painel"]) == "nativo";
        /// <summary>Quem gera os projetos: o hospedeiro nativo ou o componente Otimizar escolhido.</summary>
        public IHospedeiroPainel? Host() => ModoNativo ? Nativo : Hospedeiros.Achar(otimizar);
        List<(Rhino.Geometry.GeometryBase g, string rotulo)>? solucao;   // solução nativa desenhada
        string solucaoNome = "";
        bool cenaSuja, servidorOk;
        DateTime ultimaMudanca, proximaConsulta;
        bool consultando;
        bool catalogoNaPagina;      // a página já recebeu o catálogo (o Calcular também o busca: ver Consultar)
        string ultimoProgresso = "";
        public static event Action<string>? Saida;   // texto JSON para a(s) página(s)

        EstadoPainel(RhinoDoc doc)
        {
            Doc = doc;
            Config = ConfigPainel.DeJson(doc.Strings.GetValue(Secao, Chave));
            Cena = LeitorCena.Ler(doc);
            AtualizarConduit();
        }

        // ------------------------------------------------------------ ciclo (chamado pelo plugin)
        public static void Ligar()
        {
            conduit.Enabled = true;
            RhinoDoc.AddRhinoObject += (s, e) => Sujar(e.TheObject.Document);
            RhinoDoc.DeleteRhinoObject += (s, e) => Sujar(e.TheObject.Document);
            RhinoDoc.UndeleteRhinoObject += (s, e) => Sujar(e.TheObject.Document);
            RhinoDoc.ReplaceRhinoObject += (s, e) => Sujar(e.Document);
            RhinoDoc.ModifyObjectAttributes += (s, e) => Sujar(e.Document);
            RhinoDoc.SelectObjects += (s, e) => Selecao(e.Document);
            RhinoDoc.DeselectObjects += (s, e) => Selecao(e.Document);
            RhinoDoc.DeselectAllObjects += (s, e) => Selecao(e.Document);
            RhinoDoc.EndOpenDocument += (s, e) => { atual = null; Atual?.EnviarTudo(); };
            RhinoDoc.NewDocument += (s, e) => { atual = null; Atual?.EnviarTudo(); };
            RhinoApp.Idle += (s, e) => Atual?.Ocioso();
            Hospedeiros.Mudou += () => RhinoApp.InvokeOnUiThread((Action)(() => Atual?.EnviarOtimizacao()));
        }

        static void Sujar(RhinoDoc? doc)
        {
            var a = atual;
            if (a == null || doc == null || a.Doc.RuntimeSerialNumber != doc.RuntimeSerialNumber) return;
            a.cenaSuja = true;
            a.ultimaMudanca = DateTime.Now;
        }

        static void Selecao(RhinoDoc? doc)
        {
            if (atual != null && doc != null && atual.Doc.RuntimeSerialNumber == doc.RuntimeSerialNumber) atual.selecaoSuja = true;
        }
        bool selecaoSuja;

        void Ocioso()
        {
            if (cenaSuja && (DateTime.Now - ultimaMudanca).TotalSeconds > 0.4)
            {
                cenaSuja = false;
                LerCena();
                foreach (var m in ConfigPainel.Modulos.Where(m => Config.AoVivo(m))) Calcular(m);
            }
            else if (selecaoSuja)
            {
                selecaoSuja = false;
                Enviar(new JsonObject { ["tipo"] = "cena", ["cena"] = CenaParaPagina() });
            }
            if (DateTime.Now >= proximaConsulta && !consultando) Consultar();
        }

        public void LerCena()
        {
            Cena = LeitorCena.Ler(Doc);
            AtualizarConduit();
            Enviar(new JsonObject { ["tipo"] = "cena", ["cena"] = CenaParaPagina() });
        }

        void AtualizarConduit()
        {
            conduit.Cena = Cena;
            conduit.MostrarRotulos = J.Texto(Config.Secao("cena")["mostrar"]) != "false";
            conduit.MostrarAmbientes = J.Texto(Config.Secao("programa")["mostrar_ambientes"]) != "false";
            conduit.CorUso.Clear();
            if (Config.Secao("programa")["usos"] is JsonArray us)
                foreach (var u in us.OfType<JsonObject>())
                    try { var c = Paleta.Hex(J.Texto(u["cor"]) ?? "#8C8A85"); conduit.CorUso[J.Texto(u["nome"]) ?? ""] = System.Drawing.Color.FromArgb(c[0], c[1], c[2]); }
                    catch { }
            Doc.Views.Redraw();
        }

        void Salvar() => Doc.Strings.SetString(Secao, Chave, Config.ParaJson());

        // ------------------------------------------------------------ página → Rhino
        public void Receber(string texto)
        {
            JsonObject? m;
            try { m = JsonNode.Parse(texto) as JsonObject; } catch { return; }
            if (m == null) return;
            try { Acao(m); }
            catch (Exception ex) { Enviar(new JsonObject { ["tipo"] = "erro", ["texto"] = ex.Message }); }
        }

        void Acao(JsonObject m)
        {
            string tipo = J.Texto(m["tipo"]) ?? "";
            string? mod = J.Texto(m["modulo"]);
            switch (tipo)
            {
                case "pronto": EnviarTudo(); break;
                case "pagina":
                    Pagina = J.Texto(m["pagina"]) ?? "cena";
                    if (Resultados.TryGetValue(Pagina, out var r) && r.Malha != null) { conduit.Ativo = r; Doc.Views.Redraw(); }
                    ultimoProgresso = "";
                    break;
                case "config": MudarConfig(mod ?? "", J.Texto(m["chave"]) ?? "", m["valor"]); break;
                case "escolher_epw":
                    var epw = Abrir("Arquivo climático (EPW)", "EPW", ".epw");
                    if (epw != null) { Config.Mudar("cena", "epw", epw); Salvar(); LerCena(); }
                    break;
                case "rotular": Comando("-_AraraRotulo " + (J.Texto(m["rotulo"]) ?? "")); break;
                case "limpar_rotulo": Comando("-_AraraRotulo nenhum"); break;
                case "nomear_ambiente":
                    var uso = J.Texto(m["uso"]);
                    Comando("-_AraraAmbiente " + (string.IsNullOrEmpty(uso) ? "nenhum" : "\"" + uso + "\""));
                    break;
                case "selecionar":
                    Doc.Objects.UnselectAll();
                    foreach (var (id, rot) in Cena.Objetos) if (rot == J.Texto(m["rotulo"])) Doc.Objects.Select(id);
                    Doc.Views.Redraw();
                    break;
                case "mostrar_rotulos":
                    Config.Mudar("cena", "mostrar", m["sim"]?.GetValue<bool>() ?? true); Salvar(); AtualizarConduit();
                    Enviar(new JsonObject { ["tipo"] = "cena", ["cena"] = CenaParaPagina() });
                    break;
                case "calcular": if (mod != null) Calcular(mod); break;
                case "limpar_resultado":
                    if (mod != null && Resultados.Remove(mod, out var velho) && conduit.Ativo == velho) conduit.Ativo = null;
                    Doc.Views.Redraw();
                    Enviar(new JsonObject { ["tipo"] = "resultado", ["modulo"] = mod, ["resultado"] = null });
                    break;
                case "renomear_uso": RenomearUso(J.Texto(m["de"]) ?? "", J.Texto(m["para"]) ?? ""); break;
                case "importar_programa":
                    var arq = Abrir("Programa de necessidades", "JSON", ".json");
                    if (arq == null) break;
                    Config.ImportarPrograma(JsonNode.Parse(File.ReadAllText(arq)) as JsonObject ?? new JsonObject(), CoresUso);
                    Salvar(); AtualizarConduit(); EnviarConfig("programa");
                    break;
                case "exportar_programa":
                    var dest = SalvarComo("programa.json", "JSON", ".json");
                    if (dest != null) File.WriteAllText(dest, Config.Programa(Cena.LoteJson(), null).ToJsonString(ClienteProtocolo.Json));
                    break;
                case "escolher_arquivo":
                    var a = Abrir("Arquivo", "JSON", ".json");
                    if (a != null && mod != null) { Config.Mudar(mod, J.Texto(m["chave"]) ?? "arquivo", a); Salvar(); EnviarConfig(mod); }
                    break;
                case "copiar_fatores":
                    var raiz = Calculo.Raiz(Doc, Config.Opcoes("carbono_custo"));
                    var orig = Path.Combine(raiz, "motor", "arara", "modulos", "carbono_custo", "fatores.json");
                    var copia = SalvarComo("fatores.json", "JSON", ".json");
                    if (copia != null) { File.Copy(orig, copia, true); Config.Mudar("carbono_custo", "fatores", copia); Salvar(); EnviarConfig("carbono_custo"); }
                    break;
                // ---------------- otimização
                case "escolher_otimizar": otimizar = J.Texto(m["id"]); EnviarOtimizacao(); break;
                case "gene":
                    Host()?.MudarGene(m);
                    EnviarOtimizacao();
                    break;
                case "iniciar":
                    var h = Host() ?? throw new InvalidOperationException("abra no Grasshopper uma definição com o componente Otimizar (ou use o modo Nativo)");
                    var erros = h.ProblemaDoPainel.Count > 0 ? new List<string>() : h.Config.Validar();
                    if (erros.Count > 0) throw new InvalidOperationException(string.Join("; ", erros));
                    if (h is HospedeiroNativo) LimparSolucao();
                    h.Iniciar();
                    ultimoProgresso = "";
                    EnviarOtimizacao();
                    break;
                case "parar": Host()?.Parar(); break;
                case "aplicar":                       // GH: leva aos sliders; nativo: desenha a solução
                case "mostrar":
                    var hh = Host();
                    if (hh != null && ultimaFrente?[J.Int(m["indice"], -1)] is JsonObject sol && sol["parametros"] is JsonObject par)
                    {
                        solucaoNome = "solução " + (J.Int(m["indice"]) + 1);
                        hh.Aplicar((JsonObject)par.DeepClone());
                    }
                    break;
                case "criar":                         // 4f5: só no modo nativo e só quando o usuário pede
                    if (ultimaFrente?[J.Int(m["indice"], -1)] is JsonObject sc && sc["parametros"] is JsonObject pc)
                        CriarSolucao((JsonObject)pc.DeepClone(), J.Int(m["indice"]) + 1);
                    break;
                case "limpar_solucao": LimparSolucao(); break;
                // ---------------- 4g6: aba Materiais
                case "materiais_catalogo": BuscarMateriais(); break;
                case "atribuir_construcao":
                    var elx = J.Texto(m["elemento"]) ?? "";
                    if (!Biblioteca.PorObjeto.Contains(elx)) throw new ArgumentException("por objeto só parede e cobertura");
                    Comando("-_AraraConstrucao " + elx + " " + Aspas(J.Texto(m["id"])));
                    break;
                case "atribuir_acabamento": Comando("-_AraraAcabamento " + Aspas(J.Texto(m["id"]))); break;
                case "selecionar_pele":
                    {
                        var partes = (J.Texto(m["chave"]) ?? "").Split(new[] { ':' }, 2);
                        if (partes.Length != 2) break;
                        var etq = partes[0] == "acabamento" ? Etiquetas.Acabamento : Etiquetas.Construcao(partes[0]);
                        Doc.Objects.UnselectAll();
                        foreach (var o in LeitorCena.Etiquetados(Doc))
                            if (LeitorCena.Ler(o.Attributes, etq) == partes[1]) Doc.Objects.Select(o.Id);
                        Doc.Views.Redraw();
                        break;
                    }
                case "ligar_servidor": (Host() ?? Nativo).LigarServidor(); break;
            }
        }

        static void Comando(string script) => RhinoApp.RunScript(script, false);
        static string Aspas(string? id) => string.IsNullOrWhiteSpace(id) ? "nenhum" : "\"" + id!.Trim() + "\"";

        // ------------------------------------------------------------ 4g6: biblioteca de materiais
        static JsonObject? materiais;          // GET /materiais (não muda enquanto o servidor roda)
        bool buscandoMateriais;

        /// <summary>Busca o catálogo da biblioteca (liga o servidor se preciso, sem travar o Rhino) e manda à página.</summary>
        void BuscarMateriais()
        {
            if (materiais != null) { Enviar(new JsonObject { ["tipo"] = "materiais", ["materiais"] = materiais.DeepClone() }); return; }
            if (buscandoMateriais) return;
            buscandoMateriais = true;
            int porta = Porta;
            string raiz = Calculo.Raiz(Doc, Config.Opcoes("sol_luz"));
            Task.Run(() =>
            {
                using var cli = new ClienteProtocolo(porta);
                Servidor.Garantir(cli, raiz, porta);
                return cli.Materiais();
            }).ContinueWith(t => RhinoApp.InvokeOnUiThread((Action)(() =>
            {
                buscandoMateriais = false;
                if (t.IsFaulted) { AvisarErro("biblioteca de materiais: " + (t.Exception?.GetBaseException().Message ?? "?")); return; }
                materiais = t.Result;
                Enviar(new JsonObject { ["tipo"] = "materiais", ["materiais"] = materiais.DeepClone() });
            })));
        }

        static string? Abrir(string titulo, string nome, string ext)
        {
            var d = new OpenFileDialog { Title = titulo };
            d.Filters.Add(new FileFilter(nome, ext));
            return d.ShowDialog(RhinoEtoApp.MainWindow) == DialogResult.Ok ? d.FileName : null;
        }

        static string? SalvarComo(string nomePadrao, string nome, string ext)
        {
            var d = new SaveFileDialog { Title = "Salvar", FileName = nomePadrao };
            d.Filters.Add(new FileFilter(nome, ext));
            return d.ShowDialog(RhinoEtoApp.MainWindow) == DialogResult.Ok ? d.FileName : null;
        }

        void MudarConfig(string mod, string chave, JsonNode? valor)
        {
            if (mod == "otimizacao") { MudarOtimizacao(chave, valor); return; }
            Config.Mudar(mod, chave, valor);
            Salvar();
            if (mod == "programa" && (chave == "usos" || chave == "mostrar_ambientes")) AtualizarConduit();
            if ((chave == "paleta" || chave == "min" || chave == "max") && Resultados.TryGetValue(mod, out var r) && r.Campo != null)
            {
                r.Colorir(Config);
                Doc.Views.Redraw();
                Enviar(new JsonObject { ["tipo"] = "resultado", ["modulo"] = mod, ["resultado"] = r.ParaPagina() });
            }
        }

        void RenomearUso(string de, string para)
        {
            if (de == "" || para == "" || de == para) return;
            var objs = LeitorCena.Etiquetados(Doc).Where(o => LeitorCena.Ler(o.Attributes, Etiquetas.Ambiente) == de).ToList();
            if (objs.Count == 0) return;
            uint u = Doc.BeginUndoRecord("Arara: renomear uso");
            try { LeitorCena.Etiquetar(Doc, objs, Etiquetas.Ambiente, para); }
            finally { Doc.EndUndoRecord(u); }
        }

        // ------------------------------------------------------------ cálculo
        public void Calcular(string modulo)
        {
            if (calculando.Contains(modulo)) { pendentes.Add(modulo); return; }
            JsonObject pedido;
            string raiz;
            try
            {
                pedido = Calculo.Pedido(Doc, Config, modulo, Cena);
                raiz = Calculo.Raiz(Doc, Config.Opcoes(modulo));
            }
            catch (Exception ex)
            {
                Concluir(new ResultadoModulo { Modulo = modulo, Erro = ex.Message });
                return;
            }
            calculando.Add(modulo);
            Enviar(new JsonObject { ["tipo"] = "calculando", ["modulo"] = modulo });
            var cfg = ConfigPainel.DeJson(Config.ParaJson());       // cópia: a página pode mudar algo enquanto calcula
            Task.Run(() => Calculo.Rodar(modulo, pedido, cfg, raiz))
                .ContinueWith(t => RhinoApp.InvokeOnUiThread((Action)(() =>
                {
                    calculando.Remove(modulo);
                    Concluir(t.Result);
                    if (pendentes.Remove(modulo)) Calcular(modulo);
                })));
        }

        /// <summary>Calcula já, esperando (comando AraraCalcular).</summary>
        public ResultadoModulo CalcularAgora(string modulo)
        {
            LerCena();
            ResultadoModulo r;
            try
            {
                var pedido = Calculo.Pedido(Doc, Config, modulo, Cena);
                r = Calculo.Rodar(modulo, pedido, Config, Calculo.Raiz(Doc, Config.Opcoes(modulo)));
            }
            catch (Exception ex) { r = new ResultadoModulo { Modulo = modulo, Erro = ex.Message }; }
            Concluir(r);
            return r;
        }

        void Concluir(ResultadoModulo r)
        {
            if (r.Erro == null)
            {
                if (conduit.Ativo != null && conduit.Ativo.Modulo == r.Modulo) conduit.Ativo = null;
                Resultados[r.Modulo] = r;
                if (r.Malha != null && (Pagina == r.Modulo || conduit.Ativo == null)) conduit.Ativo = r;
                if (r.Malha != null) conduit.CorTema = ConduitArara.Tema(r.Modulo);
            }
            Doc.Views.Redraw();
            Enviar(new JsonObject { ["tipo"] = "resultado", ["modulo"] = r.Modulo, ["resultado"] = r.ParaPagina() });
        }

        public void Limpar()
        {
            Resultados.Clear();
            conduit.Ativo = null;
            conduit.Solucao = null;
            solucao = null;
            Doc.Views.Redraw();
            EnviarTudo();
        }

        // ------------------------------------------------------------ Rhino → página
        static void Enviar(JsonObject msg) => Saida?.Invoke(msg.ToJsonString(ClienteProtocolo.Json));

        void EnviarConfig(string mod) =>
            Enviar(new JsonObject { ["tipo"] = "config", ["modulo"] = mod, ["config"] = Config.Secao(mod).DeepClone() });

        string? epwLido;
        JsonObject? localLido;

        static string Unidade(Rhino.UnitSystem u) => u switch
        {
            Rhino.UnitSystem.Meters => "m", Rhino.UnitSystem.Millimeters => "mm", Rhino.UnitSystem.Centimeters => "cm",
            Rhino.UnitSystem.Inches => "pol", Rhino.UnitSystem.Feet => "pés", _ => u.ToString().ToLowerInvariant(),
        };

        public JsonObject CenaParaPagina()
        {
            var c = Config.Secao("cena");
            string? epw = J.Texto(c["epw"]);
            JsonObject? local = epw == epwLido ? (JsonObject?)localLido?.DeepClone() : null;
            if (!string.IsNullOrEmpty(epw) && epw != epwLido)
                try
                {
                    var l = CabecalhoEpw.Ler(epw!);
                    local = new JsonObject { ["cidade"] = l.Cidade, ["estado"] = l.Estado, ["pais"] = l.Pais, ["lat"] = l.Latitude,
                                             ["lon"] = l.Longitude, ["fuso"] = l.Fuso, ["alt"] = l.Altitude };
                    epwLido = epw;
                    localLido = (JsonObject)local.DeepClone();
                }
                catch (Exception) { }
            var rot = new JsonObject();
            foreach (var kv in Cena.Resumo) rot[kv.Key] = new JsonObject { ["n"] = kv.Value.n, ["area"] = kv.Value.area };
            JsonObject? lote = null;
            if (Cena.Lote != null)
                lote = new JsonObject { ["area"] = ProgramaJson.Area(Cena.Lote), ["descricao"] = Cena.Lote.Count + " vértices" };
            else if (Cena.ErroLote != null)
                lote = new JsonObject { ["area"] = 0, ["descricao"] = "erro: " + Cena.ErroLote };
            return new JsonObject
            {
                ["epw"] = epw ?? "", ["local"] = local, ["unidades"] = Unidade(Doc.ModelUnitSystem),
                ["rotulos"] = rot, ["mostrar"] = J.Texto(c["mostrar"]) != "false", ["lote"] = lote,
                ["selecionados"] = Doc.Objects.GetSelectedObjects(false, false).Count(),
                ["avisos"] = new JsonArray(Cena.Avisos.Select(x => (JsonNode)x).ToArray()),
                ["peles"] = new JsonObject(Cena.Peles.Select(kv => new KeyValuePair<string, JsonNode?>(kv.Key, kv.Value))),   // 4g6
            };
        }

        static JsonArray Paletas()
        {
            var g = new JsonArray();
            foreach (var grupo in Paleta.Todas.GroupBy(p => p.Grupo))
                g.Add(new JsonObject
                {
                    ["grupo"] = grupo.Key,
                    ["paletas"] = new JsonArray(grupo.Select(p => (JsonNode)new JsonObject
                    {
                        ["nome"] = p.Nome, ["degraus"] = p.Degraus,
                        ["cores"] = new JsonArray(p.Posicoes.Select((x, i) => (JsonNode)new JsonArray((double)x,
                            "#" + string.Concat(p.Cores[i].Select(c => c.ToString("X2"))))).ToArray()),
                    }).ToArray()),
                });
            return g;
        }

        public void EnviarTudo()
        {
            var config = (JsonObject)Config.Raiz.DeepClone();
            config["otimizacao"] = ConfigOtimizacao();
            var res = new JsonObject();
            foreach (var kv in Resultados) res[kv.Key] = kv.Value.ParaPagina();
            var cat = Calculo.CatalogoEmCache;
            catalogoNaPagina = cat != null;
            Enviar(new JsonObject
            {
                ["tipo"] = "estado",
                ["estado"] = new JsonObject
                {
                    ["pagina"] = Pagina,
                    ["servidor"] = ServidorParaPagina(),
                    ["catalogo"] = cat != null ? new JsonObject { ["metricas"] = cat["metricas"]?.DeepClone(), ["campos"] = cat["campos"]?.DeepClone() }
                                               : new JsonObject { ["metricas"] = new JsonObject(), ["campos"] = new JsonObject() },
                    ["paletas"] = Paletas(),
                    ["cena"] = CenaParaPagina(),
                    ["config"] = config,
                    ["resultados"] = res,
                    ["otimizacao"] = OtimizacaoParaPagina(),
                    ["materiais"] = materiais?.DeepClone(),        // 4g6 (null até a aba Materiais pedir)
                },
            });
        }

        JsonObject ServidorParaPagina() => new JsonObject
        {
            ["ok"] = servidorOk,
            ["texto"] = servidorOk ? "servidor 127.0.0.1:" + Porta + " · conectado" : "servidor desligado · liga sozinho ao calcular",
        };

        public int Porta => Config.Opcoes("sol_luz").Int("porta", 8765);

        public void AvisarErro(string texto) => Enviar(new JsonObject { ["tipo"] = "erro", ["texto"] = texto });

        // ------------------------------------------------------------ 4f5: solução nativa na vista
        /// <summary>Pede ao servidor a geometria da solução (POST /gerar) e desenha no DisplayConduit.</summary>
        public void MostrarSolucao(JsonObject parametros)
        {
            var pedido = Nativo.PedidoGerar(parametros);
            int porta = Porta;
            string raiz = Calculo.Raiz(Doc, Config.Opcoes("sol_luz"));
            Task.Run(() =>
            {
                using var cli = new ClienteProtocolo(porta);
                Servidor.Garantir(cli, raiz, porta);
                return cli.Gerar(pedido);
            }).ContinueWith(t => RhinoApp.InvokeOnUiThread((Action)(() =>
            {
                if (t.IsFaulted) { AvisarErro("Mostrar solução: " + t.Exception?.GetBaseException().Message); return; }
                Desenhar(t.Result, parametros);
            })));
        }

        /// <summary>O mesmo, esperando (comando -AraraNativo e "Criar no Rhino").</summary>
        public void MostrarSolucaoAgora(JsonObject parametros)
        {
            using var cli = new ClienteProtocolo(Porta);
            Servidor.Garantir(cli, Calculo.Raiz(Doc, Config.Opcoes("sol_luz")), Porta);
            Desenhar(cli.Gerar(Nativo.PedidoGerar(parametros)), parametros);
        }

        void Desenhar(JsonObject resposta, JsonObject parametros)
        {
            var geo = (resposta["geometrias"] as JsonArray)?.FirstOrDefault() as JsonObject
                      ?? throw new InvalidOperationException("o servidor não devolveu a geometria");
            solucao = GeometriaNativa.De(geo);
            conduit.Solucao = solucao;
            Doc.Views.Redraw();
            Enviar(new JsonObject
            {
                ["tipo"] = "solucao_nativa", ["nome"] = solucaoNome, ["n"] = solucao.Count,
                ["parametros"] = parametros.DeepClone(),
            });
        }

        public void LimparSolucao()
        {
            solucao = null;
            conduit.Solucao = null;
            Doc.Views.Redraw();
            Enviar(new JsonObject { ["tipo"] = "solucao_nativa", ["nome"] = null });
        }

        /// <summary>"Criar no Rhino": a solução numa layer nova (só objetos novos; o resto do documento fica igual).</summary>
        public (string layer, int n) CriarSolucao(JsonObject parametros, int numero)
        {
            solucaoNome = "solução " + numero;
            MostrarSolucaoAgora(parametros);
            var r = GeometriaNativa.Criar(Doc, solucao!, "Arara nativo · solução " + numero);
            RhinoApp.WriteLine("Arara: " + r.n + " objetos na layer nova \"" + r.layer + "\".");
            Enviar(new JsonObject { ["tipo"] = "aviso", ["texto"] = r.n + " objetos criados na layer \"" + r.layer + "\"." });
            return r;
        }

        /// <summary>Frente de Pareto vista por último (do /progresso ou do resultado.json).</summary>
        public JsonArray? UltimaFrente => ultimaFrente;

        /// <summary>Servidor vivo? catálogo; e, na aba Otimização, o progresso (em segundo plano, sem travar).</summary>
        void Consultar()
        {
            consultando = true;
            int porta = Porta;
            bool querProgresso = Pagina == "otimizacao";
            var h = querProgresso ? Host() : null;
            bool querGeradores = HospedeiroNativo.Catalogo == null;
            string? arquivo = h?.ArquivoResultado;
            int geracoes = h?.Config.Geracoes ?? 0;
            Task.Run(() =>
            {
                bool ok; JsonObject? cat = null, prog = null, ger = null;
                using (var cli = new ClienteProtocolo(porta))
                {
                    try { prog = cli.Pedir("GET", "/progresso", null, 800); ok = true; }
                    catch (Exception) { ok = false; }
                    if (ok && Calculo.CatalogoEmCache == null) try { cat = Calculo.Catalogo(cli); } catch { }
                    if (ok && querGeradores) try { ger = cli.Geradores(); } catch { }
                }
                if (querProgresso && (!ok || J.Texto(prog?["estado"]) == "livre") && arquivo != null && File.Exists(arquivo))
                    try { prog = DadosGraficos.DeResultadoJson(arquivo); } catch { prog = null; }
                return (ok, cat, prog, ger);
            }).ContinueWith(t => RhinoApp.InvokeOnUiThread((Action)(() =>
            {
                consultando = false;
                proximaConsulta = DateTime.Now.AddSeconds(querProgresso ? 0.5 : 2);
                if (t.IsFaulted) return;
                var (ok, cat, prog, ger) = t.Result;
                if (h is HospedeiroNativo hn) hn.Viu(prog);
                if (ger != null) { HospedeiroNativo.Catalogo = ger; if (cat == null) EnviarOtimizacao(); }
                if (ok != servidorOk) { servidorOk = ok; Enviar(new JsonObject { ["tipo"] = "servidor", ["servidor"] = ServidorParaPagina() }); }
                // o 1º Calcular pode ter ligado o servidor e guardado o catálogo antes desta consulta: sem isto
                // a página ficava com o catálogo vazio (métricas "0 de 0", sem a seção de campo)
                if (cat != null || (Calculo.CatalogoEmCache != null && !catalogoNaPagina)) EnviarTudo();
                if (querProgresso && prog != null) EnviarProgresso(prog, geracoes);
            })));
        }

        // ------------------------------------------------------------ otimização
        JsonArray? ultimaFrente;

        void EnviarProgresso(JsonObject pg, int geracoes)
        {
            var frente = pg["frente"] as JsonArray ?? new JsonArray();
            ultimaFrente = (JsonArray)frente.DeepClone();
            var nomes = (pg["objetivos"] as JsonArray ?? new JsonArray()).Select(o => J.Texto(o?["nome"]) ?? "").ToList();
            var p = new JsonObject
            {
                ["historico"] = pg["historico"]?.DeepClone() ?? new JsonArray(),
                ["geracoes"] = geracoes,
                ["objetivos"] = new JsonArray(nomes.Select(n => (JsonNode)n).ToArray()),
                ["frente"] = new JsonObject
                {
                    ["F"] = new JsonArray(frente.OfType<JsonObject>().Select(s => s["objetivos"]?.DeepClone()).ToArray()),
                    ["clusters"] = new JsonArray(frente.OfType<JsonObject>().Select(s => (JsonNode)J.Int(s["cluster"])).ToArray()),
                    ["parametros"] = new JsonArray(frente.OfType<JsonObject>().Select(s => s["parametros"]?.DeepClone()).ToArray()),
                },
                ["origem"] = J.Texto(pg["estado"]) ?? "",
            };
            bool rodando = Host()?.Rodando ?? false;
            var txt = p.ToJsonString() + rodando;
            if (txt == ultimoProgresso) return;
            ultimoProgresso = txt;
            Enviar(new JsonObject { ["tipo"] = "progresso", ["progresso"] = p, ["rodando"] = rodando });
        }

        JsonObject OtimizacaoParaPagina()
        {
            var hs = Hospedeiros.Todos;
            var h = Host();
            JsonArray genes;
            try { genes = h?.Genes() ?? new JsonArray(); }
            catch (Exception ex) { genes = new JsonArray(); Enviar(new JsonObject { ["tipo"] = "erro", ["texto"] = ex.Message }); }
            return new JsonObject
            {
                ["hospedeiros"] = new JsonArray(hs.Select(x => (JsonNode)new JsonObject { ["id"] = x.Id, ["titulo"] = x.Titulo }).ToArray()),
                ["escolhido"] = h?.Id, ["genes"] = genes, ["rodando"] = h?.Rodando ?? false,
                ["problema_painel"] = h != null && h.ProblemaDoPainel.Count > 0,
                // 4f5
                ["modo"] = ModoNativo ? "nativo" : "gh",
                ["geradores"] = new JsonArray((HospedeiroNativo.Catalogo?["geradores"] as JsonObject ?? new JsonObject())
                    .Select(kv => (JsonNode)new JsonObject
                    {
                        ["id"] = kv.Key, ["titulo"] = kv.Value?["titulo"]?.DeepClone(), ["descricao"] = kv.Value?["descricao"]?.DeepClone(),
                    }).ToArray()),
                ["fixas"] = new JsonObject
                {
                    ["contexto"] = Cena.Objetos.Count(o => o.rotulo == "contexto"), ["entorno"] = Cena.Objetos.Count(o => o.rotulo == "entorno"),
                    ["edificio"] = Cena.Objetos.Count(o => Geometria.Projeto.Contains(o.rotulo) || o.rotulo == "automatico"),
                },
                ["erro_nativo"] = ModoNativo ? Nativo.Erro : null,
                ["solucao"] = solucao != null ? solucaoNome : null,
            };
        }

        public void EnviarOtimizacao()
        {
            Enviar(new JsonObject { ["tipo"] = "otimizacao", ["otimizacao"] = OtimizacaoParaPagina() });
            Enviar(new JsonObject { ["tipo"] = "config", ["modulo"] = "otimizacao", ["config"] = ConfigOtimizacao() });
        }

        JsonObject ConfigOtimizacao()
        {
            var c = Host()?.Config;
            var d = c?.ParaJson() ?? new JsonObject();
            d.Remove("versao");
            d.Remove("genes_fora");
            d.Remove("nativo");
            d["modo_painel"] = ModoNativo ? "nativo" : "gh";
            return d;
        }

        void MudarOtimizacao(string chave, JsonNode? valor)
        {
            if (chave == "modo_painel")       // 4f5: Modo GH | nativo (salvo no .3dm)
            {
                Config.Mudar("otimizacao", "modo_painel", J.Texto(valor) == "nativo" ? "nativo" : "gh");
                Salvar();
                ultimoProgresso = "";
                EnviarOtimizacao();
                return;
            }
            var h = Host();
            if (h == null) return;
            var d = h.Config.ParaJson();
            d[chave] = valor?.DeepClone();
            var nova = Configuracao.DeJson(d);
            var c = h.Config;
            c.Objetivos = nova.Objetivos; c.Restricoes = nova.Restricoes; c.Nivel = nova.Nivel; c.Populacao = nova.Populacao;
            c.Geracoes = nova.Geracoes; c.Algoritmo = nova.Algoritmo; c.Semente = nova.Semente; c.Modo = nova.Modo;
            c.Gerador = h is HospedeiroNativo && !Arara.Cliente.Nativo.Ativo(nova.Gerador) ? c.Gerador : nova.Gerador;
            h.ConfigMudou();
            if (chave == "gerador") EnviarOtimizacao();
        }
    }
}
