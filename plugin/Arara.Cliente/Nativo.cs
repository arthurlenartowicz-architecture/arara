// 4f5 · Parâmetros nativos: o servidor gera a geometria (POST /iniciar com "gerador"), sem o
// Grasshopper. Aqui, sem Rhino (o console de testes usa o mesmo código): o modo do componente
// Otimizar (painel opcoes "gerador = predio" e "fixo.<nome> = valor"), a tabela de parâmetros do
// painel do Rhino (catálogo do GET /geradores + escolhas salvas) e o pedido que sai dela.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json.Nodes;

namespace Arara.Cliente
{
    public static class Nativo
    {
        /// <summary>"gh" = o Grasshopper gera (como antes); os outros = o servidor gera.</summary>
        public static readonly string[] Geradores = { "gh", "predio", "trelica" };

        public static bool Ativo(string? gerador) => gerador == "predio" || gerador == "trelica";

        /// <summary>Linhas "fixo.&lt;nome&gt; = valor" → {"nome": valor} (número se der, senão texto).</summary>
        public static JsonObject Fixos(Opcoes op)
        {
            var f = new JsonObject();
            foreach (var kv in op.Itens.Where(kv => kv.Key.StartsWith("fixo.") && kv.Key.Length > 5))
                f[kv.Key.Substring(5)] = double.TryParse(kv.Value, NumberStyles.Float, CultureInfo.InvariantCulture, out var x)
                    ? JsonValue.Create(x) : JsonValue.Create(kv.Value);
            return f;
        }

        /// <summary>Componente Otimizar: no modo nativo acrescenta "gerador" e "fixos" ao pedido do /iniciar
        /// (o genoma continua sendo os sliders: os nomes deles são os parâmetros do gerador).</summary>
        public static void NoPedido(JsonObject pedido, Opcoes op)
        {
            var g = op.Texto("gerador", "gh").Trim().ToLowerInvariant();
            if (g == "gh") return;
            if (!Ativo(g)) throw new ArgumentException("gerador = " + g + "? use gh, predio ou trelica");
            pedido["gerador"] = g;
            var f = Fixos(op);
            if (f.Count > 0) pedido["fixos"] = f;
        }

        // ------------------------------------------------------------ painel do Rhino
        /// <summary>Linhas da tabela: [{id, nome, tipo, min, max, casas, valor, usar, opcoes?, todas?, descricao}].
        /// Sem nada salvo: genoma = `genoma_padrao` do catálogo, faixas e valores = os do catálogo.</summary>
        public static JsonArray Genes(JsonObject? catalogoGerador, JsonArray? salvos)
        {
            var l = new JsonArray();
            if (catalogoGerador?["parametros"] is not JsonArray ps) return l;
            var padrao = (catalogoGerador["genoma_padrao"] as JsonArray ?? new JsonArray()).Select(J.Texto).ToHashSet();
            var guardados = (salvos ?? new JsonArray()).OfType<JsonObject>()
                .GroupBy(s => J.Texto(s["nome"]) ?? "").ToDictionary(g => g.Key, g => g.Last());
            foreach (var p in ps.OfType<JsonObject>())
            {
                string nome = J.Texto(p["nome"]) ?? "", tipo = J.Texto(p["tipo"]) ?? "continuo";
                guardados.TryGetValue(nome, out var s);
                var g = new JsonObject
                {
                    ["id"] = nome, ["nome"] = nome, ["tipo"] = tipo, ["descricao"] = p["descricao"]?.DeepClone(),
                    ["usar"] = s?["usar"] is JsonNode u ? u.GetValue<bool>() : padrao.Contains(nome),
                    ["valor"] = (s?["valor"] ?? p["padrao"])?.DeepClone(),
                };
                if (tipo == "categorico")
                {
                    // 4g6: o otimizador pode usar só parte das opções (ex.: 3 paredes da biblioteca); "todas" = as do catálogo
                    var todas = (p["opcoes"] as JsonArray ?? new JsonArray()).Select(J.Texto).Where(x => x != null).ToList();
                    var escolhidas = (s?["opcoes"] as JsonArray)?.Select(J.Texto).Where(x => x != null && todas.Contains(x)).ToHashSet();
                    g["todas"] = new JsonArray(todas.Select(x => (JsonNode)JsonValue.Create(x)!).ToArray());
                    g["opcoes"] = new JsonArray(todas.Where(x => escolhidas == null || escolhidas.Count == 0 || escolhidas.Contains(x))
                                                     .Select(x => (JsonNode)JsonValue.Create(x)!).ToArray());
                }
                else
                {
                    g["min"] = J.Num(s?["min"], J.Num(p["minimo"]));
                    g["max"] = J.Num(s?["max"], J.Num(p["maximo"]));
                    g["casas"] = p["casas"]?.DeepClone();
                }
                l.Add(g);
            }
            return l;
        }

        /// <summary>Muda uma linha da tabela (usar, mín., máx., valor) nas escolhas salvas.</summary>
        public static JsonArray Mudar(JsonArray? salvos, JsonObject gene)
        {
            var nome = J.Texto(gene["nome"]) ?? throw new ArgumentException("gene sem nome");
            var l = new JsonArray((salvos ?? new JsonArray()).OfType<JsonObject>()
                .Where(s => J.Texto(s["nome"]) != nome).Select(s => s.DeepClone()).ToArray());
            var n = new JsonObject { ["nome"] = nome };
            foreach (var k in new[] { "usar", "min", "max", "valor", "opcoes" })
                if (gene[k] != null) n[k] = gene[k]!.DeepClone();
            l.Add(n);
            return l;
        }

        /// <summary>Tabela → "parametros" do /iniciar (os marcados, com a faixa) e "fixos" (os outros, no valor).</summary>
        public static (JsonArray parametros, JsonObject fixos) Pedido(JsonArray genes)
        {
            var par = new JsonArray();
            var fix = new JsonObject();
            foreach (var g in genes.OfType<JsonObject>())
            {
                string nome = J.Texto(g["nome"]) ?? "", tipo = J.Texto(g["tipo"]) ?? "continuo";
                bool usar = g["usar"] is JsonNode u && u.GetValue<bool>();
                if (!usar)
                {
                    if (g["valor"] != null) fix[nome] = g["valor"]!.DeepClone();
                    continue;
                }
                if (tipo == "categorico")
                {
                    if ((g["opcoes"] as JsonArray)?.Count < 2)
                        throw new ArgumentException(nome + ": escolha pelo menos 2 opções (ou desmarque e deixe um valor fixo)");
                    par.Add(new JsonObject { ["nome"] = nome, ["tipo"] = tipo, ["opcoes"] = g["opcoes"]?.DeepClone() });
                    continue;
                }
                double mn = J.Num(g["min"]), mx = J.Num(g["max"]);
                if (!(mx > mn)) throw new ArgumentException(nome + ": o máximo precisa ser maior que o mínimo");
                var p = new JsonObject { ["nome"] = nome, ["tipo"] = tipo };
                if (tipo == "inteiro") { p["minimo"] = (int)Math.Round(mn); p["maximo"] = (int)Math.Round(mx); }
                else
                {
                    p["minimo"] = mn; p["maximo"] = mx;
                    if (g["casas"] != null) p["casas"] = g["casas"]!.DeepClone();
                }
                par.Add(p);
            }
            if (par.Count == 0) throw new ArgumentException("marque pelo menos um parâmetro para o otimizador mexer");
            return (par, fix);
        }
    }
}
