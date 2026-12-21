// Painel "chave = valor" do componente (mesmas regras do opcoes_de do otimizar_gh.py).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json.Nodes;

namespace Arara.Cliente
{
    public sealed class Opcoes
    {
        readonly Dictionary<string, string> d = new Dictionary<string, string>();

        public static Opcoes De(IEnumerable<string?>? linhas)
        {
            var o = new Opcoes();
            foreach (var item in linhas ?? Enumerable.Empty<string?>())
            {
                if (item == null) continue;
                foreach (var linha0 in item.Replace("\r", "").Split('\n'))
                {
                    var linha = linha0.Split('#')[0];
                    int i = linha.IndexOf('=');
                    if (i < 0) continue;
                    o.d[linha.Substring(0, i).Trim().ToLowerInvariant()] = linha.Substring(i + 1).Trim();
                }
            }
            return o;
        }

        public IEnumerable<KeyValuePair<string, string>> Itens => d;
        public bool Tem(string k) => d.ContainsKey(k);

        public string Texto(string k, string padrao) =>
            d.TryGetValue(k, out var v) && v != "" ? v : padrao;

        public double Num(string k, double padrao) =>
            d.TryGetValue(k, out var v) && double.TryParse(v, NumberStyles.Float, CultureInfo.InvariantCulture, out var x)
                ? x : padrao;

        public int Int(string k, int padrao) =>
            d.TryGetValue(k, out var v) && int.TryParse(v, NumberStyles.Integer, CultureInfo.InvariantCulture, out var x)
                ? x : padrao;

        public bool Sim(string k, bool padrao = false)
        {
            if (!d.TryGetValue(k, out var v)) return padrao;
            return new[] { "sim", "s", "true", "1", "yes", "verdadeiro" }.Contains(v.Trim().ToLowerInvariant());
        }

        /// <summary>rho_&lt;rótulo&gt; e tau_vidro → {"fachada": {"rho": 0.5}, "vidro": {"tau": 0.64}}.
        /// 4g6: construcao_&lt;elemento&gt; = id → {"construcoes": {"parede": id}} (parede, cobertura, piso_solo,
        /// piso_interno, vidro) e acabamento_&lt;rótulo&gt; = id → {"entorno": {"acabamento": id}}. O servidor valida os ids.</summary>
        public JsonObject Materiais()
        {
            var mat = new JsonObject();
            JsonObject De(string r)
            {
                if (mat[r] is JsonObject o) return o;
                var n = new JsonObject();
                mat[r] = n;
                return n;
            }
            foreach (var kv in d)
            {
                if (kv.Key.StartsWith("rho_"))
                    De(kv.Key.Substring(4))["rho"] = double.Parse(kv.Value, CultureInfo.InvariantCulture);
            }
            if (d.TryGetValue("tau_vidro", out var t))
                De("vidro")["tau"] = double.Parse(t, CultureInfo.InvariantCulture);
            foreach (var kv in d.OrderBy(kv => kv.Key, StringComparer.Ordinal))
            {
                if (kv.Value.Trim() == "") continue;
                if (kv.Key.StartsWith("construcao_") && Biblioteca.Elementos.Contains(kv.Key.Substring(11)))
                    De("construcoes")[kv.Key.Substring(11)] = kv.Value.Trim();
                else if (kv.Key.StartsWith("acabamento_") && kv.Key.Length > 11)
                    De(kv.Key.Substring(11))["acabamento"] = kv.Value.Trim();
            }
            return mat;
        }

        /// <summary>fatores = caminho.json (cópia editada do fatores.json do carbono_custo)
        /// → {"arquivo": caminho}; null sem a chave.</summary>
        public JsonObject? CarbonoCusto() =>
            Tem("fatores") && Texto("fatores", "") != ""
                ? new JsonObject { ["arquivo"] = Texto("fatores", "") } : null;

        /// <summary>terreno = campo|suburbio|cidade, setores = n, fracao_operavel = 0.5 → o campo "vento" do
        /// pedido (5a5); null sem nenhuma das chaves. O servidor valida os valores.</summary>
        public JsonObject? Vento()
        {
            var v = new JsonObject();
            if (Tem("terreno") && Texto("terreno", "") != "") v["terreno"] = Texto("terreno", "").ToLowerInvariant();
            if (Tem("setores") && Texto("setores", "") != "")
                v["setores"] = int.TryParse(Texto("setores", ""), NumberStyles.Integer, CultureInfo.InvariantCulture, out var n)
                    ? (JsonNode)n : Texto("setores", "");
            if (Tem("fracao_operavel") && Texto("fracao_operavel", "") != "")
            {
                var t = Texto("fracao_operavel", "").Replace(',', '.');
                v["fracao_operavel"] = double.TryParse(t, NumberStyles.Float, CultureInfo.InvariantCulture, out var f)
                    ? (JsonNode)f : t;
            }
            foreach (var k in new[] { "visual_direcao", "corte_z", "linhas_espessura" })       // 5a6: visualização
                if (Tem(k) && Texto(k, "") != "")
                {
                    var t = Texto(k, "").Replace(',', '.');
                    v[k] = double.TryParse(t, NumberStyles.Float, CultureInfo.InvariantCulture, out var x) ? (JsonNode)x : t;
                }
            if (Tem("instantaneo") && Texto("instantaneo", "") != "")
            {
                var t = Texto("instantaneo", "").Trim().ToLowerInvariant();
                v["instantaneo"] = t is "sim" or "true" or "1" ? true : t is "nao" or "não" or "false" or "0" ? false : (JsonNode)t;
            }
            return v.Count > 0 ? v : null;
        }

        /// <summary>Funções do Jifto (6a/6b) por módulo, como objetos do pedido; vazio sem nenhuma chave.
        /// sol_luz: periodo = 12-21 (ou 12-21/03-19), horas = 8-18, ceu = epw|limpo|difuso, hora_luz = 21/03 12
        /// (ou 0–8759), ceu_luz = epw|cie_encoberto, e_horiz = 10000. termico: utci_hora = 15/01 15 (ou 0–8759).
        /// vistas: alvos = x,y,z; x,y,z (metros), distancia = 100. O servidor valida os valores (e recusa o que não entende).</summary>
        public JsonObject Jifto(string modulo)
        {
            var r = new JsonObject();
            string? T(string k) => Tem(k) && Texto(k, "") != "" ? Texto(k, "").Trim() : null;
            JsonNode NumOuTexto(string t) =>
                double.TryParse(t.Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out var x) ? (JsonNode)x : (JsonNode)t;
            if (modulo == "sol_luz")
            {
                var s = new JsonObject();
                if (T("periodo") is string per) s["periodo"] = per;
                if (T("horas") is string hs)
                {
                    var p = hs.Replace(';', '-').Split('-');
                    s["horas"] = p.Length == 2 ? new JsonArray(NumOuTexto(p[0].Trim()), NumOuTexto(p[1].Trim())) : (JsonNode)hs;
                }
                if (T("ceu") is string c) s["ceu"] = c.ToLowerInvariant();
                if (T("hora_luz") is string hl) s["hora"] = HoraDoAno(hl);
                if (T("ceu_luz") is string cl) s["ceu_luz"] = cl.ToLowerInvariant();
                if (T("e_horiz") is string e) s["e_horiz"] = NumOuTexto(e);
                if (s.Count > 0) r["sol_luz"] = s;
            }
            if (modulo == "termico" && T("utci_hora") is string hu)
                r["termico"] = new JsonObject { ["utci_hora"] = HoraDoAno(hu) };
            if (modulo == "vistas")
            {
                var v = new JsonObject();
                if (T("alvos") is string al)
                    v["alvos"] = new JsonArray(al.Split(';').Where(x => x.Trim() != "")
                        .Select(x => (JsonNode)new JsonArray(x.Split(',').Select(n => NumOuTexto(n.Trim())).ToArray())).ToArray());
                if (T("distancia") is string di) v["distancia"] = NumOuTexto(di);
                if (v.Count > 0) r["vistas"] = v;
            }
            return r;
        }

        /// <summary>"dd/mm hh" (hora local; hh = início da hora, ano de 365 dias) ou o número 0–8759 → hora do ano.
        /// Ex.: "09/12 12" → 8220 (das 12h às 13h de 9 de dezembro). Texto que não entende segue como está.</summary>
        public static JsonNode HoraDoAno(string t)
        {
            t = t.Trim();
            if (int.TryParse(t, NumberStyles.Integer, CultureInfo.InvariantCulture, out var n)) return (JsonNode)n;
            var p = t.Replace('h', ' ').Split(new[] { ' ', '/' }, StringSplitOptions.RemoveEmptyEntries);
            int[] dias = { 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 };
            if (p.Length == 3 && int.TryParse(p[0], out var dia) && int.TryParse(p[1], out var mes) &&
                int.TryParse(p[2], out var hora) && mes >= 1 && mes <= 12 && dia >= 1 && dia <= dias[mes - 1] &&
                hora >= 0 && hora <= 23)
                return (JsonNode)((dias.Take(mes - 1).Sum() + dia - 1) * 24 + hora);
            return t;
        }

        /// <summary>necessidades = caminho.json (programa de necessidades e lote, módulo programa) ou null.</summary>
        public string? Necessidades() =>
            Tem("necessidades") && Texto("necessidades", "") != "" ? Texto("necessidades", "") : null;

        /// <summary>"0,0,-10" ou "0;0;-10" → [0, 0, -10].</summary>
        public double[] Vetor(string k, string padrao) =>
            Texto(k, padrao).Replace(";", ",").Split(',')
                .Select(s => double.Parse(s.Trim(), CultureInfo.InvariantCulture)).ToArray();
    }
}
