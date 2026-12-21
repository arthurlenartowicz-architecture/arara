// Cálculo de um módulo pelo painel (4f4): a cena lida pelas etiquetas + a configuração da aba →
// o mesmo /avaliar dos componentes de análise da 4f3 (ConfigPainel.Pedido) → valores, campo colorido e,
// no programa, as áreas por uso e os pares de adjacência (para o diagrama).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json.Nodes;
using Arara.Cliente;
using Rhino;
using Rhino.Geometry;

namespace Arara.Plugin
{
    public sealed class ResultadoModulo
    {
        public string Modulo = "";
        public JsonObject? Pedido, Resposta;
        public string? Erro, Caso;
        public string Nivel = "rapido";
        public double Tempo;
        public CampoVariante? Campo;
        public Mesh? Malha;
        public double Min, Max;
        public Paleta Paleta = Paleta.Padrao;

        /// <summary>O que a página do painel mostra (valores, legenda, detalhes do programa).</summary>
        public JsonObject ParaPagina()
        {
            if (Erro != null) return new JsonObject { ["erro"] = Erro };
            var vals = new JsonObject();
            if (Resposta?["valores"] is JsonObject vs)
                foreach (var kv in vs.OrderBy(kv => kv.Key, StringComparer.Ordinal))
                {
                    double x = J.Num((kv.Value as JsonArray)?[0]);
                    vals[kv.Key] = double.IsNaN(x) ? null : x;
                }
            var d = new JsonObject { ["valores"] = vals, ["tempo"] = Tempo, ["nivel"] = Nivel, ["caso"] = Caso };
            if (Campo != null)
                d["legenda"] = new JsonObject
                {
                    ["nome"] = Campo.Nome.Split('.').Last(), ["unidade"] = Campo.Unidade, ["min"] = Min, ["max"] = Max,
                    ["degraus"] = Paleta.Degraus,
                    ["cores"] = new JsonArray(Paleta.Posicoes.Select((p, i) => (JsonNode)new JsonArray(
                        (double)p, "#" + string.Concat(Paleta.Cores[i].Select(c => c.ToString("X2"))))).ToArray()),
                };
            if (Resposta?["detalhes"]?["vento"] is JsonObject rosa) d["rosa"] = rosa.DeepClone();   // 5a5
            if (Resposta?["detalhes"]?["programa"] is JsonArray dp && dp.Count > 0 && dp[0] is JsonObject p0)
            {
                d["areas"] = p0["areas"]?.DeepClone();
                var pares = new JsonObject();
                if (p0["pares"] is JsonArray ps)
                    foreach (var x in ps.OfType<JsonObject>())
                        pares[(J.Texto(x["a"]) ?? "") + "|" + (J.Texto(x["b"]) ?? "")] = x["atendido"]?.GetValue<bool>() ?? false;
                d["pares"] = pares;
            }
            return d;
        }

        /// <summary>Refaz as cores (paleta, mínimo ou máximo mudaram) sem recalcular.</summary>
        public void Colorir(ConfigPainel cfg)
        {
            if (Campo == null) return;
            Paleta = cfg.Paleta(Modulo);
            (Min, Max) = Paleta.Faixa(Campo.Valores, cfg.Min(Modulo), cfg.Max(Modulo));
            Malha = Desenho.MalhaColorida(Campo, Min, Max, Paleta);
        }
    }

    public static class Calculo
    {
        static JsonObject? catalogo;
        public static JsonObject? CatalogoEmCache => catalogo;

        public static JsonObject Catalogo(ClienteProtocolo cli) => catalogo ??= cli.Metricas();

        public static string Raiz(RhinoDoc? doc, Opcoes op) =>
            Servidor.Raiz(new[] { typeof(Calculo).Assembly.Location, doc?.Path }, op);

        /// <summary>Campo padrão como nos componentes: radiação no sol_luz; UTCI no térmico se houver entorno.</summary>
        public static string? CampoPadrao(string modulo, CenaLida cena) => modulo switch
        {
            "sol_luz" => "radiacao",
            "termico" => cena.Entradas.TryGetValue("entorno", out var l) && l.Count > 0 ? "utci_conforto" : null,
            "vento" => "velocidade_pedestre",
            "vistas" => "ceu_visivel",
            _ => null,
        };

        /// <summary>Pedido do /avaliar de um módulo a partir da cena lida pelas etiquetas.</summary>
        public static JsonObject Pedido(RhinoDoc doc, ConfigPainel cfg, string modulo, CenaLida cena)
        {
            var op = cfg.Opcoes(modulo);
            var e = cena.Entradas.ToDictionary(kv => kv.Key, kv => kv.Value.ToList());
            JsonObject geo;
            if (modulo == "estrutura")
            {
                var est = Geometria.Estrutura(e, op)
                          ?? throw new ArgumentException("marque as barras (aba Estrutura → Barra)");
                geo = new JsonObject { ["estrutura"] = est };
            }
            else
            {
                foreach (var k in new[] { "barras", "apoios", "cargas" }) e[k].Clear();   // como as análises da 4f3
                geo = Geometria.Atual(e, op);
            }
            var fixas = modulo != "estrutura" ? Geometria.Malhas(e, Geometria.Fixos, Geometria.Parametros(op.Texto("malha", "minima"))) : null;
            string? epw = J.Texto(cfg.Secao("cena")["epw"]);
            JsonObject? lote = null;
            if (modulo == "programa")
            {
                if (cena.ErroLote != null) throw new ArgumentException("lote: " + cena.ErroLote);
                lote = cena.LoteJson();
            }
            return cfg.Pedido(modulo, geo, fixas, epw, Unidades.ParaMetro(doc), CampoPadrao(modulo, cena), lote);
        }

        /// <summary>Roda o /avaliar (sobe o servidor se preciso). Pode rodar fora da thread da interface.</summary>
        public static ResultadoModulo Rodar(string modulo, JsonObject pedido, ConfigPainel cfg, string raiz)
        {
            var res = new ResultadoModulo { Modulo = modulo, Nivel = J.Texto(pedido["nivel"]) ?? "rapido" };
            var op = cfg.Opcoes(modulo);
            int porta = op.Int("porta", 8765);
            res.Caso = op.Tem("caso") && op.Texto("caso", "") != "" ? op.Texto("caso", "") : null;
            var sw = Stopwatch.StartNew();
            try
            {
                using var cli = new ClienteProtocolo(porta);
                Servidor.Garantir(cli, raiz, porta);
                var cat = Catalogo(cli);
                var p = (JsonObject)pedido.DeepClone();
                p["metricas"] = new JsonArray(Analise.Metricas(modulo, cat, cfg.Metricas(modulo)).Select(m => (JsonNode)m).ToArray());
                res.Pedido = p;
                res.Resposta = cli.Avaliar(p);
                res.Tempo = sw.Elapsed.TotalSeconds;
                var nome = (res.Resposta["campos"] as JsonObject)?.Select(kv => kv.Key).FirstOrDefault();
                if (nome != null)
                {
                    res.Campo = CampoVariante.De(res.Resposta, nome);
                    res.Colorir(cfg);
                }
                if (res.Caso != null) Gravar(raiz, res);
            }
            catch (Exception ex)
            {
                res.Erro = ex.Message;
            }
            return res;
        }

        /// <summary>resultados/&lt;caso&gt;/painel_&lt;módulo&gt;.json (pedido + resposta), como o analise_&lt;módulo&gt;.json
        /// dos componentes da 4f3, para a conferência.</summary>
        static void Gravar(string raiz, ResultadoModulo r)
        {
            string pasta = Path.Combine(raiz, "resultados", r.Caso!);
            Directory.CreateDirectory(pasta);
            var d = new JsonObject
            {
                ["pedido"] = r.Pedido!.DeepClone(), ["resposta"] = r.Resposta!.DeepClone(), ["modulo"] = r.Modulo,
                ["componente"] = "Arara.Rhino " + typeof(Calculo).Assembly.GetName().Version,
            };
            File.WriteAllText(Path.Combine(pasta, "painel_" + r.Modulo + ".json"), d.ToJsonString(), new UTF8Encoding(false));
        }
    }
}
