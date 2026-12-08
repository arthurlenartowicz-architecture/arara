// Paletas de cores da malha colorida e da legenda (4f3b; modificador de cor).
// - Padrão: Ladybug Colorset.original (10 cores iguais, interpolação em double, arredondamento par),
//   conferido contra o ColorRange do Ladybug Tools;
// - Catálogo: as 294 paletas do jifto 1.5.1 (paletas.json, recurso embutido), interpoladas como o
//   GradientPresets.GetInterpolatedColor do jifto (float32, corta as casas: conferido nas amostras de
//   testes/referencias/jifto). Paletas "em degraus": uma faixa entre cada duas paradas, na cor da de
//   baixo; a última parada só fecha a faixa anterior (como a legenda do jifto).
// - Modificadores: inverter, n faixas (degraus) ou contínua, cores do usuário.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;

namespace Arara.Cliente
{
    public sealed class Paleta
    {
        public string Nome { get; private set; } = "";
        public string Grupo { get; private set; } = "";
        /// <summary>true = faixas de cor chapada entre as paradas; false = gradiente contínuo.</summary>
        public bool Degraus { get; private set; }
        public float[] Posicoes { get; private set; } = Array.Empty<float>();
        public int[][] Cores { get; private set; } = Array.Empty<int[]>();
        bool estiloLadybug;

        public string Id => Grupo + " / " + Nome;
        /// <summary>Muda quando muda qualquer cor, posição ou o modo (para refazer a malha).</summary>
        public string Assinatura => Id + "|" + Degraus + "|" + string.Join(",", Posicoes) + "|" +
                                    string.Join(",", Cores.Select(c => c[0] + ":" + c[1] + ":" + c[2]));
        public override string ToString() => Id + (Degraus ? $" ({Cores.Length - 1} faixas)" : "");

        public static readonly int[][] Ladybug =
        {
            new[] { 75, 107, 169 }, new[] { 115, 147, 202 }, new[] { 170, 200, 247 }, new[] { 193, 213, 208 },
            new[] { 245, 239, 103 }, new[] { 252, 230, 74 }, new[] { 239, 156, 21 }, new[] { 234, 123, 0 },
            new[] { 234, 74, 0 }, new[] { 234, 38, 0 },
        };

        /// <summary>Cor sem valor (NaN).</summary>
        public static readonly int[] Sem = { 160, 160, 160 };

        public static readonly Paleta Padrao = new Paleta
        {
            Nome = "Ladybug", Grupo = "Arara", Degraus = false, estiloLadybug = true, Cores = Ladybug,
            Posicoes = Enumerable.Range(0, Ladybug.Length).Select(i => (float)i / (Ladybug.Length - 1)).ToArray(),
        };

        // ------------------------------------------------------------------ cor de um valor
        public int[] Cor(double v, double min, double max)
        {
            if (double.IsNaN(v)) return Sem;
            if (max <= min) return CorT(0);
            return CorT((v - min) / (max - min));
        }

        /// <summary>Cor na posição t (0 = mínimo, 1 = máximo; fora disso, as pontas).</summary>
        public int[] CorT(double t)
        {
            int n = Cores.Length;
            if (n == 1) return Cores[0];
            if (Degraus) return Cores[IndiceFaixa(t)];
            if (estiloLadybug)
            {
                // Ladybug ColorRange: cores igualmente espaçadas, double, round par
                if (t <= 0) return Cores[0];
                if (t >= 1) return Cores[^1];
                double x = t * (n - 1);
                int i = Math.Min((int)Math.Floor(x), n - 2);
                double f = x - i;
                var a = Cores[i]; var b = Cores[i + 1];
                return new[] { 0, 1, 2 }.Select(k => (int)Math.Round(a[k] + (b[k] - a[k]) * f)).ToArray();
            }
            // jifto GetInterpolatedColor: float32, (int)(a + (b − a)·f)
            float tf = (float)t;
            if (tf <= Posicoes[0]) return Cores[0];
            if (tf >= Posicoes[^1]) return Cores[^1];
            int j = 0;
            while (j < n - 2 && Posicoes[j + 1] <= tf) j++;
            float fr = (tf - Posicoes[j]) / (Posicoes[j + 1] - Posicoes[j]);
            var c0 = Cores[j]; var c1 = Cores[j + 1];
            return new[] { 0, 1, 2 }.Select(k => (int)((float)c0[k] + (float)(c1[k] - c0[k]) * fr)).ToArray();
        }

        /// <summary>Faixa (0 … n−2) de t numa paleta em degraus.</summary>
        public int IndiceFaixa(double t)
        {
            int n = Posicoes.Length;
            float tf = (float)t;                 // em float, como as posições (0,1f ≤ 0,1)
            int i = 0;
            while (i < n - 2 && Posicoes[i + 1] <= tf) i++;
            return i;
        }

        // ------------------------------------------------------------------ legenda
        /// <summary>Itens da legenda de baixo para cima: (valor, texto, cor). Contínua: 11 valores
        /// iguais, como o Ladybug. Em degraus: uma caixa por faixa com o limite de baixo e, no topo,
        /// só o texto do máximo (cor null).</summary>
        public List<(double valor, string texto, int[]? cor)> Legenda(double min, double max, int n = 11)
        {
            string fmt = Formato(min, max);
            string T(double v) => v.ToString(fmt, CultureInfo.InvariantCulture);
            var r = new List<(double, string, int[]?)>();
            if (!Degraus)
            {
                double passo = (max - min) / Math.Max(n - 1, 1);
                for (int i = 0; i < n; i++) { double v = min + passo * i; r.Add((v, T(v), Cor(v, min, max))); }
                return r;
            }
            for (int i = 0; i < Cores.Length - 1; i++)
            {
                double v = min + (max - min) * Posicoes[i];
                r.Add((v, T(v), Cores[i]));
            }
            r.Add((max, T(max), null));
            return r;
        }

        static string Formato(double min, double max)
        {
            double mag = Math.Abs(max - min);
            return mag >= 100 ? "0" : mag >= 10 ? "0.0" : mag >= 1 ? "0.00" : "0.000";
        }

        /// <summary>Textos da legenda (n divisões, de baixo para cima), como os 11 do Ladybug.</summary>
        public static List<string> Rotulos(double min, double max, int n = 11)
        {
            double passo = (max - min) / Math.Max(n - 1, 1);
            string fmt = Formato(min, max);
            return Enumerable.Range(0, n).Select(i => (min + passo * i).ToString(fmt, CultureInfo.InvariantCulture)).ToList();
        }

        /// <summary>Faixa da legenda: min/max dados (NaN = automático pelos valores finitos).</summary>
        public static (double min, double max) Faixa(IEnumerable<float> valores, double min = double.NaN, double max = double.NaN)
        {
            var fin = valores.Where(x => !float.IsNaN(x) && !float.IsInfinity(x)).Select(x => (double)x).ToList();
            double lo = double.IsNaN(min) ? (fin.Count > 0 ? fin.Min() : 0) : min;
            double hi = double.IsNaN(max) ? (fin.Count > 0 ? fin.Max() : 1) : max;
            return (lo, hi);
        }

        // ------------------------------------------------------------------ modificadores
        Paleta Copia(string sufixo) => new Paleta
        {
            Nome = Nome + sufixo, Grupo = Grupo, Degraus = Degraus, estiloLadybug = estiloLadybug,
            Posicoes = (float[])Posicoes.Clone(), Cores = Cores.Select(c => (int[])c.Clone()).ToArray(),
        };

        /// <summary>Do máximo para o mínimo. Em degraus, as faixas trocam de ordem (a parada que
        /// fecha continua sendo a última).</summary>
        public Paleta Invertida()
        {
            var p = Copia(" (invertida)");
            int n = Cores.Length;
            p.Posicoes = Posicoes.Reverse().Select(x => 1f - x).ToArray();
            if (!Degraus) { p.Cores = p.Cores.Reverse().ToArray(); return p; }
            var faixas = Cores.Take(n - 1).Reverse().ToList();
            faixas.Add(faixas[^1]);
            p.Cores = faixas.ToArray();
            return p;
        }

        /// <summary>n faixas iguais (n ≥ 2); a faixa k leva a cor da paleta em k/(n−1). Paleta em
        /// degraus: a cor da parada de baixo (= GenerateSteppedColors do jifto); contínua: o gradiente
        /// (o jifto também pegaria a parada de baixo e repetiria cores com poucas paradas).
        /// n = 0 ou 1: contínua com as mesmas paradas.</summary>
        public Paleta ComFaixas(int n)
        {
            if (n <= 1)
            {
                var c = Copia(Degraus ? " (contínua)" : "");
                c.Degraus = false;
                return c;
            }
            var p = Copia($" ({n} faixas)");
            p.Degraus = true;
            p.Posicoes = Enumerable.Range(0, n + 1).Select(k => (float)k / n).ToArray();
            var cores = Enumerable.Range(0, n).Select(k => CorT((float)k / (n - 1))).ToList();
            cores.Add(cores[^1]);
            p.Cores = cores.ToArray();
            return p;
        }

        /// <summary>Paleta com as cores do usuário (RGB 0–255), igualmente espaçadas; em degraus,
        /// uma faixa por cor.</summary>
        public static Paleta Personalizada(IList<int[]> cores, bool degraus = false)
        {
            if (cores.Count == 0) throw new ArgumentException("paleta personalizada sem cores");
            var cs = cores.Select(c => new[] { c[0], c[1], c[2] }).ToList();
            if (degraus) cs.Add(cs[^1]);
            int n = cs.Count;
            return new Paleta
            {
                Nome = "personalizada", Grupo = "Usuário", Degraus = degraus && n > 1,
                Posicoes = Enumerable.Range(0, n).Select(i => n == 1 ? 0f : (float)i / (n - 1)).ToArray(),
                Cores = cs.ToArray(),
            };
        }

        // ------------------------------------------------------------------ catálogo
        static List<Paleta>? todas;
        static readonly object trava = new object();

        /// <summary>O padrão (Ladybug) e as paletas do jifto, na ordem do arquivo.</summary>
        public static IReadOnlyList<Paleta> Todas
        {
            get
            {
                lock (trava)
                {
                    if (todas != null) return todas;
                    var l = new List<Paleta> { Padrao };
                    using var s = typeof(Paleta).Assembly.GetManifestResourceStream("Arara.paletas.json")
                                  ?? throw new InvalidOperationException("paletas.json não está embutido no assembly");
                    l.AddRange(DeJson(new StreamReader(s).ReadToEnd()));
                    return todas = l;
                }
            }
        }

        public static List<Paleta> DeJson(string texto)
        {
            var r = new List<Paleta>();
            var doc = JsonNode.Parse(texto)!.AsObject();
            foreach (var g in doc["grupos"]!.AsArray())
            {
                string grupo = g!["grupo"]!.GetValue<string>();
                foreach (var p in g["paletas"]!.AsArray())
                {
                    var cores = p!["cores"]!.AsArray();
                    r.Add(new Paleta
                    {
                        Nome = p["nome"]!.GetValue<string>(), Grupo = grupo, Degraus = p["degraus"]!.GetValue<bool>(),
                        Posicoes = cores.Select(c => (float)c![0]!.GetValue<double>()).ToArray(),
                        Cores = cores.Select(c => Hex(c![1]!.GetValue<string>())).ToArray(),
                    });
                }
            }
            return r;
        }

        public static int[] Hex(string h)
        {
            h = h.TrimStart('#');
            return new[] { 0, 2, 4 }.Select(i => int.Parse(h.Substring(i, 2), NumberStyles.HexNumber)).ToArray();
        }

        /// <summary>Por "grupo / nome" ou só pelo nome (o 1º com esse nome); maiúsculas não importam.
        /// Vazio = padrão.</summary>
        public static Paleta Achar(string? texto)
        {
            var t = (texto ?? "").Trim();
            if (t.Length == 0) return Padrao;
            if (t.StartsWith("Otimiza / ", StringComparison.OrdinalIgnoreCase)) t = "Arara / " + t.Substring(10);   // nome antigo do grupo
            var achou = Todas.FirstOrDefault(p => string.Equals(p.Id, t, StringComparison.OrdinalIgnoreCase))
                        ?? Todas.FirstOrDefault(p => string.Equals(p.Nome, t, StringComparison.OrdinalIgnoreCase));
            if (achou != null) return achou;
            var parecidas = Todas.Where(p => p.Nome.IndexOf(t, StringComparison.OrdinalIgnoreCase) >= 0).Take(5)
                                 .Select(p => p.Id).ToList();
            throw new ArgumentException($"paleta desconhecida '{t}'" +
                (parecidas.Count > 0 ? " (parecidas: " + string.Join("; ", parecidas) + ")" : " (veja o menu do componente Cores)"));
        }
    }
}
