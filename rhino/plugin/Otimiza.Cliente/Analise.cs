// Componentes de cena e análise (4f3): lógica sem Rhino, testada no Otimiza.Testes.
// - CabecalhoEpw: local do EPW (linha LOCATION), para o componente Clima;
// - Analise: métricas padrão por módulo, pedido do /avaliar e texto dos valores;
// - CampoVariante: campo por sensor (4f3b) decodificado do /avaliar;
// - Paleta: cores do Ladybug (Colorset.original) e a legenda.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json.Nodes;

namespace Otimiza.Cliente
{
    /// <summary>Linha LOCATION do EPW: cidade, estado, país, fonte, WMO, lat, lon, fuso, altitude.</summary>
    public sealed class CabecalhoEpw
    {
        public string Cidade = "", Estado = "", Pais = "", Fonte = "", Wmo = "";
        public double Latitude, Longitude, Fuso, Altitude;

        public static CabecalhoEpw Ler(string caminho)
        {
            if (!File.Exists(caminho)) throw new ArgumentException("EPW não encontrado: " + caminho);
            string linha;
            using (var r = new StreamReader(caminho, Encoding.Latin1))
                linha = r.ReadLine() ?? "";
            return DeLinha(linha);
        }

        public static CabecalhoEpw DeLinha(string linha)
        {
            var p = linha.Split(',');
            if (p.Length < 10 || p[0].Trim().ToUpperInvariant() != "LOCATION")
                throw new ArgumentException("não é um EPW (a 1ª linha deve começar com LOCATION)");
            double N(string s) => double.Parse(s.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture);
            return new CabecalhoEpw
            {
                Cidade = p[1].Trim(), Estado = p[2].Trim(), Pais = p[3].Trim(), Fonte = p[4].Trim(), Wmo = p[5].Trim(),
                Latitude = N(p[6]), Longitude = N(p[7]), Fuso = N(p[8]), Altitude = N(p[9]),
            };
        }

        public override string ToString() => string.Format(CultureInfo.InvariantCulture,
            "{0}, {1} ({2}) · lat {3:0.###}, lon {4:0.###} · UTC{5:+0.#;-0.#;+0} · {6:0} m",
            Cidade, Estado, Pais, Latitude, Longitude, Fuso, Altitude);
    }

    public static class Analise
    {
        /// <summary>Métricas que não entram por padrão no componente de análise (lentas para "ao vivo").</summary>
        public static readonly string[] Lentas = { "sol_luz.ga", "sol_luz.medi_horas" };

        /// <summary>Métricas do componente: as escritas (com ou sem "modulo.") ou, sem nada, todas do
        /// módulo no catálogo do /metricas menos as lentas. Erro se alguma não existir.</summary>
        public static List<string> Metricas(string modulo, JsonObject respostaMetricas, IEnumerable<string>? pedidas)
        {
            var doModulo = (respostaMetricas["metricas"]?[modulo] as JsonObject)?.Select(kv => modulo + "." + kv.Key)
                               .OrderBy(k => k, StringComparer.Ordinal).ToList()
                           ?? throw new ArgumentException("o servidor não tem o módulo '" + modulo + "'");
            var lista = new List<string>();
            foreach (var item in pedidas ?? Enumerable.Empty<string>())
                foreach (var t0 in (item ?? "").Replace("\r", "").Split('\n', ','))
                {
                    var t = t0.Split('#')[0].Trim();
                    if (t == "") continue;
                    var k = t.Contains('.') ? t : modulo + "." + t;
                    if (!doModulo.Contains(k))
                        throw new ArgumentException("'" + t + "' não é métrica de " + modulo + " (há: " +
                                                    string.Join(", ", doModulo.Select(x => x.Substring(modulo.Length + 1))) + ")");
                    if (!lista.Contains(k)) lista.Add(k);
                }
            return lista.Count > 0 ? lista : doModulo.Where(k => !Lentas.Contains(k)).ToList();
        }

        /// <summary>Campos do módulo no /metricas (campo "campos"); vazio se não houver.</summary>
        public static List<string> Campos(string modulo, JsonObject respostaMetricas) =>
            (respostaMetricas["campos"]?[modulo] as JsonObject)?.Select(kv => kv.Key).ToList() ?? new List<string>();

        /// <summary>Pedido do /avaliar para UMA variante (a do canvas).</summary>
        public static JsonObject Pedido(JsonObject geometria, IEnumerable<string> metricas, string nivel, double escala,
                                        string? epw, JsonObject? fixas, string? campo, string modulo)
        {
            var d = new JsonObject
            {
                ["versao"] = ClienteProtocolo.Versao, ["nivel"] = nivel, ["escala"] = escala,
                ["metricas"] = new JsonArray(metricas.Select(m => (JsonNode)m).ToArray()),
                ["geometrias"] = new JsonArray(geometria),
            };
            if (!string.IsNullOrEmpty(epw)) d["epw"] = epw;
            if (fixas != null && fixas.Count > 0) d["fixas"] = new JsonObject { ["malhas"] = fixas };
            if (!string.IsNullOrEmpty(campo))
                d["campos"] = new JsonArray((JsonNode)(campo!.Contains('.') ? campo : modulo + "." + campo));
            return d;
        }

        /// <summary>"modulo.metrica = valor unidade" (com a unidade do catálogo), uma linha por métrica.</summary>
        public static List<string> Valores(JsonObject resposta, JsonObject? respostaMetricas)
        {
            var saida = new List<string>();
            if (!(resposta["valores"] is JsonObject vs)) return saida;
            foreach (var kv in vs.OrderBy(kv => kv.Key, StringComparer.Ordinal))
            {
                double x = J.Num((kv.Value as JsonArray)?[0]);
                var partes = kv.Key.Split('.');
                string un = partes.Length == 2 ? J.Texto(respostaMetricas?["metricas"]?[partes[0]]?[partes[1]]?["unidade"]) ?? "" : "";
                saida.Add(kv.Key + " = " + (double.IsNaN(x) ? "—" : x.ToString("0.####", CultureInfo.InvariantCulture))
                          + (un != "" ? " " + un : ""));
            }
            return saida;
        }
    }

    /// <summary>Campo por sensor de uma variante (4f3b): sub-triângulos nas unidades do modelo,
    /// valor, área (m²) e rótulo de cada sensor.</summary>
    public sealed class CampoVariante
    {
        public string Nome = "", Unidade = "";
        public int N;
        public float[] Triangulos = Array.Empty<float>();   // 9 por sensor (3 cantos x y z)
        public float[] Valores = Array.Empty<float>();
        public float[] Areas = Array.Empty<float>();
        public int[] Rotulos = Array.Empty<int>();
        public string[] NomesRotulos = Array.Empty<string>();

        public static CampoVariante? De(JsonObject resposta, string nome, int variante = 0)
        {
            if (!(resposta["campos"]?[nome] is JsonObject c)) return null;
            var v = (c["variantes"] as JsonArray)?[variante] as JsonObject
                    ?? throw new ArgumentException("campo sem a variante " + variante);
            var cv = new CampoVariante
            {
                Nome = nome, Unidade = J.Texto(c["unidade"]) ?? "", N = J.Int(v["n"]),
                Triangulos = Codificacao.Floats(J.Texto(v["triangulos"]) ?? ""),
                Valores = Codificacao.Floats(J.Texto(v["valores"]) ?? ""),
                Areas = Codificacao.Floats(J.Texto(v["areas"]) ?? ""),
                Rotulos = Codificacao.Ints(J.Texto(v["rotulos"]) ?? ""),
                NomesRotulos = (c["nomes_rotulos"] as JsonArray)?.Select(x => J.Texto(x) ?? "").ToArray() ?? Array.Empty<string>(),
            };
            if (cv.Triangulos.Length != 9 * cv.N || cv.Valores.Length != cv.N || cv.Areas.Length != cv.N || cv.Rotulos.Length != cv.N)
                throw new ArgumentException("campo '" + nome + "' com tamanhos incoerentes");
            return cv;
        }

        /// <summary>Σ valor × área ÷ Σ área (só os rótulos dados, ou todos); NaN sem sensores.</summary>
        public double Media(params string[] rotulos)
        {
            double s = 0, a = 0;
            for (int i = 0; i < N; i++)
            {
                if (rotulos.Length > 0 && !rotulos.Contains(NomesRotulos[Rotulos[i]])) continue;
                if (float.IsNaN(Valores[i])) continue;
                s += (double)Valores[i] * Areas[i];
                a += Areas[i];
            }
            return a > 0 ? s / a : double.NaN;
        }
    }

    /// <summary>Cores do Ladybug (Colorset.original, ColorRange): interpolação linear entre as 10
    /// cores igualmente espaçadas, arredondamento par (como o round do Python).</summary>
    public static class Paleta
    {
        public static readonly int[][] Ladybug =
        {
            new[] { 75, 107, 169 }, new[] { 115, 147, 202 }, new[] { 170, 200, 247 }, new[] { 193, 213, 208 },
            new[] { 245, 239, 103 }, new[] { 252, 230, 74 }, new[] { 239, 156, 21 }, new[] { 234, 123, 0 },
            new[] { 234, 74, 0 }, new[] { 234, 38, 0 },
        };

        /// <summary>Cor sem valor (NaN).</summary>
        public static readonly int[] Sem = { 160, 160, 160 };

        public static int[] Cor(double v, double min, double max)
        {
            if (double.IsNaN(v)) return Sem;
            if (v <= min || max <= min) return Ladybug[0];
            if (v >= max) return Ladybug[^1];
            double t = (v - min) / (max - min) * (Ladybug.Length - 1);
            int i = Math.Min((int)Math.Floor(t), Ladybug.Length - 2);
            double f = t - i;
            var a = Ladybug[i]; var b = Ladybug[i + 1];
            return new[] { 0, 1, 2 }.Select(k => (int)Math.Round(a[k] + (b[k] - a[k]) * f)).ToArray();
        }

        /// <summary>Faixa da legenda: min/max dados (NaN = automático pelos valores finitos).</summary>
        public static (double min, double max) Faixa(IEnumerable<float> valores, double min = double.NaN, double max = double.NaN)
        {
            var fin = valores.Where(x => !float.IsNaN(x) && !float.IsInfinity(x)).Select(x => (double)x).ToList();
            double lo = double.IsNaN(min) ? (fin.Count > 0 ? fin.Min() : 0) : min;
            double hi = double.IsNaN(max) ? (fin.Count > 0 ? fin.Max() : 1) : max;
            return (lo, hi);
        }

        /// <summary>Textos da legenda (n divisões, de baixo para cima), como os 11 do Ladybug.</summary>
        public static List<string> Rotulos(double min, double max, int n = 11)
        {
            double passo = (max - min) / Math.Max(n - 1, 1);
            double mag = Math.Abs(max - min);
            string fmt = mag >= 100 ? "0" : mag >= 10 ? "0.0" : mag >= 1 ? "0.00" : "0.000";
            return Enumerable.Range(0, n).Select(i => (min + passo * i).ToString(fmt, CultureInfo.InvariantCulture)).ToList();
        }
    }
}
