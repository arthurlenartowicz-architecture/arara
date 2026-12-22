// Painel no Rhino (4f4), sem Rhino: a configuração que a página do painel edita (salva no .3dm)
// e a conversão dela para o MESMO pedido que os componentes de análise do Grasshopper montam
// (Opcoes "chave = valor", paleta do Cores, programa do Lote/Programa). Testado no Arara.Testes.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json.Nodes;

namespace Arara.Cliente
{
    public sealed class ConfigPainel
    {
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
        public static readonly string[] Modulos = { "sol_luz", "termico", "vento", "vistas", "carbono_custo", "programa", "estrutura" };

        /// <summary>{"cena": {epw, mostrar}, "geral": {porta, malha, caso, raiz}, "sol_luz": {...}, ...}</summary>
        public JsonObject Raiz { get; private set; } = new JsonObject();

        public static ConfigPainel DeJson(string? texto)
        {
            var c = new ConfigPainel();
            if (string.IsNullOrWhiteSpace(texto)) return c;
            try { if (JsonNode.Parse(texto!) is JsonObject o) c.Raiz = o; }
            catch (Exception) { }
            return c;
        }

        public string ParaJson() => Raiz.ToJsonString(ClienteProtocolo.Json);

        public JsonObject Secao(string nome)
        {
            if (Raiz[nome] is JsonObject o) return o;
            var n = new JsonObject();
            Raiz[nome] = n;
            return n;
        }

        public void Mudar(string secao, string chave, JsonNode? valor)
        {
            if (valor == null) Secao(secao).Remove(chave);
            else Secao(secao)[chave] = valor.DeepClone();
        }

        JsonNode? Valor(string secao, string chave) => (Raiz[secao] as JsonObject)?[chave];
        string? Texto(string secao, string chave)
        {
            var v = Valor(secao, chave);
            if (v == null) return null;
            if (v is JsonValue jv && jv.TryGetValue<string>(out var s)) return s;
            return v.ToJsonString();
        }
        double? Num(string secao, string chave)
        {
            var v = Valor(secao, chave);
            if (v is JsonValue jv && jv.TryGetValue<string>(out var s))
                return double.TryParse(s.Replace(',', '.'), NumberStyles.Float, Inv, out var x) ? x : (double?)null;
            double d = J.Num(v);
            return double.IsNaN(d) ? (double?)null : d;
        }
        bool? Sim(string secao, string chave) => Valor(secao, chave) is JsonValue jv && jv.TryGetValue<bool>(out var b) ? b : (bool?)null;
        static string F(double x) => x.ToString("R", Inv);

        // ------------------------------------------------------------ 4g6: aba Materiais
        /// <summary>Seção "materiais": {"construcoes": {elemento: id}, "acabamentos": {rótulo: id}} → linhas
        /// "construcao_parede = id" e "acabamento_entorno = id" (as mesmas do painel opcoes; vale para todo o
        /// edifício; o que estiver marcado em cada objeto, na etiqueta, manda sobre isto).</summary>
        public List<string> LinhasMateriais()
        {
            var l = new List<string>();
            if (Valor("materiais", "construcoes") is JsonObject c)
                foreach (var kv in c.OrderBy(kv => kv.Key, StringComparer.Ordinal))
                    if (Biblioteca.Elementos.Contains(kv.Key) && J.Texto(kv.Value) is string id && id.Trim() != "")
                        l.Add(Biblioteca.Linha(kv.Key, id));
            if (Valor("materiais", "acabamentos") is JsonObject a)
                foreach (var kv in a.OrderBy(kv => kv.Key, StringComparer.Ordinal))
                    if (Etiquetas.Valido(kv.Key) && J.Texto(kv.Value) is string id && id.Trim() != "")
                        l.Add(Biblioteca.LinhaAcabamento(kv.Key, id));
            return l;
        }

        // ------------------------------------------------------------ como o painel opcoes do GH
        /// <summary>Linhas "chave = valor" equivalentes ao painel opcoes de um componente de análise:
        /// gerais (porta, malha, caso, raiz), as do módulo e, por último, o texto livre (que manda).</summary>
        public List<string> LinhasOpcoes(string modulo)
        {
            var l = new List<string>();
            void Add(string k, string? v) { if (!string.IsNullOrWhiteSpace(v)) l.Add(k + " = " + v!.Trim()); }
            var porta = Num("geral", "porta");
            if (porta != null) Add("porta", ((int)porta.Value).ToString(Inv));
            Add("malha", Texto("geral", "malha"));
            Add("caso", Texto("geral", "caso"));
            Add("raiz", Texto("geral", "raiz"));
            if (Valor(modulo, "materiais") is JsonObject mat)
                foreach (var kv in mat.OrderBy(kv => kv.Key, StringComparer.Ordinal))
                    if ((kv.Key.StartsWith("rho_") || kv.Key == "tau_vidro") && kv.Value is JsonValue v && v.TryGetValue<double>(out var x))
                        Add(kv.Key, F(x));
            if (modulo != "estrutura" && modulo != "programa") l.AddRange(LinhasMateriais());   // 4g6: aba Materiais
            switch (modulo)
            {
                case "sol_luz":   // 6a: período, horas, céu da radiação, hora e céu da iluminância
                    foreach (var k in new[] { "periodo", "horas", "ceu", "hora_luz", "ceu_luz" }) Add(k, Texto(modulo, k));
                    break;
                case "termico":
                    Add("utci_hora", Texto(modulo, "utci_hora"));
                    break;
                case "vistas":   // 6b: alvos da linha de visada e alcance da vista
                    Add("alvos", Texto(modulo, "alvos"));
                    if (Num(modulo, "distancia") is double di) Add("distancia", F(di));
                    break;
                case "carbono_custo":
                    Add("fatores", Texto(modulo, "fatores"));
                    break;
                case "vento":
                    Add("terreno", Texto(modulo, "terreno"));
                    if (Num(modulo, "setores") is double ns) Add("setores", ((int)ns).ToString(Inv));
                    if (Num(modulo, "fracao_operavel") is double fo) Add("fracao_operavel", F(fo));
                    if (Num(modulo, "visual_direcao") is double vd) Add("visual_direcao", F(vd));
                    if (Num(modulo, "corte_z") is double cz) Add("corte_z", F(cz));
                    if (Sim(modulo, "instantaneo") == true) Add("instantaneo", "sim");
                    if (Num(modulo, "linhas_espessura") is double le) Add("linhas_espessura", F(le));
                    break;
                case "programa":
                    Add("necessidades", Texto(modulo, "necessidades"));
                    break;
                case "estrutura":
                    Add("secao", Texto(modulo, "secao"));
                    if (Sim(modulo, "trelica") is bool t) Add("trelica", t ? "sim" : "nao");
                    if (Num(modulo, "gravidade") is double g) Add("gravidade", F(g));
                    if (Valor(modulo, "forca") is JsonArray fa && fa.Count == 3)
                        Add("forca", string.Join(",", fa.Select(n => F(J.Num(n, 0)))));
                    Add("apoio", Texto(modulo, "apoio"));
                    break;
            }
            foreach (var linha in (Texto(modulo, "opcoes") ?? "").Replace("\r", "").Split('\n'))
                if (linha.Trim() != "") l.Add(linha.Trim());
            return l;
        }

        public Opcoes Opcoes(string modulo) => Cliente.Opcoes.De(LinhasOpcoes(modulo));

        /// <summary>Métricas marcadas (com "modulo."), ou null = o padrão do componente (todas menos as lentas).</summary>
        public List<string>? Metricas(string modulo) =>
            Valor(modulo, "metricas") is JsonArray a ? a.Select(x => J.Texto(x) ?? "").Where(s => s != "").ToList() : null;

        public string Nivel(string modulo, Opcoes op) => Texto(modulo, "nivel") ?? op.Texto("nivel", "rapido");

        /// <summary>Campo pedido: o escolhido, o padrão do módulo, ou null ("nenhum").</summary>
        public string? Campo(string modulo, string? padrao)
        {
            var c = Texto(modulo, "campo");
            if (string.IsNullOrWhiteSpace(c)) return padrao;
            return c!.Trim().ToLowerInvariant() == "nenhum" ? null : c.Trim();
        }

        public double Min(string modulo) => Num(modulo, "min") ?? double.NaN;
        public double Max(string modulo) => Num(modulo, "max") ?? double.NaN;
        public bool AoVivo(string modulo) => Sim(modulo, "ao_vivo") ?? false;

        /// <summary>Paleta com os modificadores do componente Cores (cores próprias, faixas, inverter),
        /// na mesma ordem dele.</summary>
        public Paleta Paleta(string modulo)
        {
            var pc = Valor(modulo, "paleta") as JsonObject;
            if (pc == null) return Cliente.Paleta.Padrao;
            var cores = (pc["cores"] as JsonArray)?.Select(x => J.Texto(x) ?? "").Where(s => s.Length >= 7).ToList()
                        ?? new List<string>();
            var pal = cores.Count > 0 ? Cliente.Paleta.Personalizada(cores.Select(Cliente.Paleta.Hex).ToList())
                                      : Cliente.Paleta.Achar(J.Texto(pc["nome"]));
            int faixas = J.Int(pc["faixas"], -1);
            if (pc["faixas"] is JsonValue && faixas >= 0) pal = pal.ComFaixas(faixas);   // vazio = como a paleta
            if (pc["inverter"] is JsonValue iv && iv.TryGetValue<bool>(out var inv) && inv) pal = pal.Invertida();
            return pal;
        }

        // ------------------------------------------------------------ programa (aba Programa)
        /// <summary>Usos (nome, área-meta, cor, posição no diagrama) na ordem da tabela.</summary>
        public List<(string nome, double area)> Usos() =>
            (Valor("programa", "usos") as JsonArray)?.OfType<JsonObject>()
                .Select(u => ((J.Texto(u["nome"]) ?? "").Trim(), J.Num(u["area"], 0))).ToList()
            ?? new List<(string, double)>();

        /// <summary>Adjacências no texto do componente Programa ("a, b, peso").</summary>
        public List<string> Adjacencias() =>
            (Valor("programa", "adjacencias") as JsonArray)?.OfType<JsonObject>()
                .Select(a => (J.Texto(a["a"]) ?? "") + ", " + (J.Texto(a["b"]) ?? "") + ", " + F(J.Num(a["peso"], 1))).ToList()
            ?? new List<string>();

        /// <summary>O programa como os componentes Lote → Programa → entrada 'programa' do Otimizar:
        /// necessidades (arquivo) ← lote ← áreas e adjacências da aba ← limites. Vazio = sem programa.</summary>
        public JsonObject Programa(JsonObject? lote, string? necessidades)
        {
            var usos = Usos();
            var prog = ProgramaJson.Montar(null, usos.Select(u => u.nome).ToList(), usos.Select(u => u.area).ToList(),
                                           Adjacencias());
            var lim = new JsonObject();
            if (Num("programa", "parede_max") is double pm) lim["parede_max"] = pm;
            if (Num("programa", "comprimento_min") is double cm) lim["comprimento_min"] = cm;
            if (lim.Count > 0) prog["adjacencia"] = lim;
            var textos = new List<string>();
            if (lote != null) textos.Add(lote.ToJsonString());
            if (prog.Count > 0) textos.Add(prog.ToJsonString());
            return ProgramaJson.Juntar(textos, necessidades);
        }

        /// <summary>Lê um programa.json (áreas, adjacências, limites) para a aba; o lote fica no Rhino.</summary>
        public void ImportarPrograma(JsonObject p, IList<string> paletaUsos)
        {
            var velhos = (Valor("programa", "usos") as JsonArray)?.OfType<JsonObject>().ToList() ?? new List<JsonObject>();
            var usos = new JsonArray();
            int i = 0;
            if (p["areas"] is JsonObject a)
                foreach (var kv in a)
                {
                    var antigo = velhos.FirstOrDefault(u => J.Texto(u["nome"]) == kv.Key);
                    var u = new JsonObject { ["nome"] = kv.Key, ["area"] = J.Num(kv.Value, 0),
                                             ["cor"] = J.Texto(antigo?["cor"]) ?? paletaUsos[i % paletaUsos.Count] };
                    if (antigo?["x"] != null) { u["x"] = antigo["x"]!.DeepClone(); u["y"] = antigo["y"]?.DeepClone(); }
                    usos.Add(u);
                    i++;
                }
            Mudar("programa", "usos", usos);
            var adj = new JsonArray();
            if (p["adjacencias"] is JsonArray l)
                foreach (var x in l)
                {
                    string a1, b1; double w = 1;
                    if (x is JsonArray par && par.Count >= 2) { a1 = J.Texto(par[0]) ?? ""; b1 = J.Texto(par[1]) ?? ""; if (par.Count > 2) w = J.Num(par[2], 1); }
                    else { var t = ProgramaJson.Adjacencia(J.Texto(x) ?? ""); a1 = t.a; b1 = t.b; w = t.peso; }
                    adj.Add(new JsonObject { ["a"] = a1, ["b"] = b1, ["peso"] = w });
                }
            else if (p["adjacencias"] is JsonValue tv && tv.TryGetValue<string>(out var txt))
                foreach (var linha in txt.Replace("\r", "").Split('\n', ';').Where(s => s.Trim() != ""))
                {
                    var t = ProgramaJson.Adjacencia(linha);
                    adj.Add(new JsonObject { ["a"] = t.a, ["b"] = t.b, ["peso"] = t.peso });
                }
            Mudar("programa", "adjacencias", adj);
            if (p["adjacencia"] is JsonObject lim)
            {
                if (lim["parede_max"] != null) Mudar("programa", "parede_max", J.Num(lim["parede_max"], 0.4));
                if (lim["comprimento_min"] != null) Mudar("programa", "comprimento_min", J.Num(lim["comprimento_min"], 0.8));
            }
        }

        // ------------------------------------------------------------ pedido do /avaliar
        /// <summary>Pedido do /avaliar de um módulo, igual ao do componente de análise da 4f3 com as
        /// mesmas entradas. `geometria` = {"malhas": …} ou {"estrutura": …}; `fixas` = contexto/entorno.</summary>
        public JsonObject Pedido(string modulo, JsonObject geometria, JsonObject? fixas, string? epw, double escala,
                                 string? campoPadrao, JsonObject? lote)
        {
            var op = Opcoes(modulo);
            bool usaCena = modulo != "estrutura", usaClima = modulo != "estrutura" && modulo != "programa";
            if (op.Tem("epw") && string.IsNullOrEmpty(epw)) epw = op.Texto("epw", "");
            bool temCampos = modulo == "sol_luz" || modulo == "termico" || modulo == "vento" || modulo == "vistas";
            var campo = temCampos ? Campo(modulo, campoPadrao) : null;
            var pedido = Analise.Pedido(geometria, Array.Empty<string>(), Nivel(modulo, op), escala, usaClima ? epw : null,
                                        usaCena ? fixas : null, campo, modulo);
            pedido["materiais"] = op.Materiais();
            if (modulo == "carbono_custo")
            {
                var cc = op.CarbonoCusto();
                if (cc != null) pedido["carbono_custo"] = cc;
            }
            if (modulo == "vento") Analise.CompletarVento(pedido, op);
            // 5a4: o UTCI local usa o terreno e as direções da aba Vento
            if (modulo == "termico" && ((campo?.EndsWith("_local") ?? false) ||
                                        (Metricas("termico")?.Any(m => m.EndsWith("_local")) ?? false)))
            {
                var v = Opcoes("vento").Vento();
                if (v != null) pedido["vento"] = v;
            }
            Analise.CompletarJifto(pedido, op, modulo);   // 6a/6b
            if (modulo == "programa")
            {
                var prog = Programa(lote, op.Necessidades());
                if (prog.Count > 0) pedido["programa"] = prog;
                if (Usos().Count > 0 || Adjacencias().Count > 0) pedido["detalhes"] = new JsonArray("programa");
            }
            return pedido;
        }
    }

    /// <summary>Classificação das faces do rótulo "automático" pela normal (como o Honeybee: parede entre
    /// 60° e 130° do zênite; acima, cobertura; abaixo, piso).</summary>
    public static class Classificacao
    {
        public const double Cobertura = 60, Piso = 130;

        public static string PorNormal(double nx, double ny, double nz)
        {
            double n = Math.Sqrt(nx * nx + ny * ny + nz * nz);
            if (!(n > 0)) return "fachada";
            double ang = Math.Acos(Math.Max(-1, Math.Min(1, nz / n))) * 180 / Math.PI;
            return ang < Cobertura ? "cobertura" : ang > Piso ? "piso" : "fachada";
        }
    }

    /// <summary>Etiquetas (UserText) que o painel põe nos objetos do Rhino. Só etiquetas: a geometria nunca muda.</summary>
    public static class Etiquetas
    {
        public const string Rotulo = "arara.rotulo";
        public const string Ambiente = "arara.ambiente";
        /// <summary>4g6: construção da biblioteca só deste objeto, uma chave por elemento ("arara.construcao.parede"
        /// vale nas faces de fachada, "arara.construcao.cobertura" nas de cobertura; um objeto "automático" pode ter
        /// as duas), e o acabamento (pele) do objeto.</summary>
        public static string Construcao(string elemento) => "arara.construcao." + elemento;
        public const string Acabamento = "arara.acabamento";
        /// <summary>Chave antiga (antes do nome Arara: "otimiza.rotulo", "otimiza.ambiente"), ainda lida.</summary>
        public static string Antiga(string chave) => chave.StartsWith("arara.") ? "otimiza." + chave.Substring(6) : chave;
        public static readonly string[] Edificio = { "automatico", "fachada", "vidro", "cobertura", "piso", "interno" };
        public static readonly string[] Arredores = { "entorno", "contexto" };
        public static readonly string[] Estrutura = { "barra", "apoio", "carga" };
        public static readonly string[] Todos = Edificio.Concat(Arredores).Concat(new[] { "lote" }).Concat(Estrutura).ToArray();

        /// <summary>Tipo de geometria aceito por rótulo: "superficie" (Brep, Extrusion, Surface, Mesh, bloco),
        /// "curva" ou "ponto".</summary>
        public static string Tipo(string rotulo) =>
            rotulo == "lote" || rotulo == "barra" ? "curva" : rotulo == "apoio" || rotulo == "carga" ? "ponto" : "superficie";

        public static bool Valido(string? r) => r != null && Todos.Contains(r);
    }
}
