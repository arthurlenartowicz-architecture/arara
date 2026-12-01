// Genoma = sliders e Value Lists ligados na entrada `genoma` (como o genoma_de do otimizar_gh.py).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json.Nodes;
using Grasshopper.GUI.Base;
using Grasshopper.Kernel;
using Grasshopper.Kernel.Special;
using Otimiza.Cliente;

namespace Otimiza.GH
{
    sealed class Gene
    {
        public string Nome = "";
        public string Tipo = "";
        public JsonObject Protocolo = new JsonObject();   // como vai no /iniciar
        public IGH_DocumentObject Objeto = null!;
        public JsonNode Original = 0;                       // valor antes de otimizar
    }

    static class Genoma
    {
        /// <summary>Genes ligados em 'genoma' do componente; `fora` = InstanceGuid dos que o painel tirou (4f4).</summary>
        public static List<Gene> De(GH_Component comp, ICollection<string>? fora = null)
        {
            var entrada = comp.Params.Input.FirstOrDefault(p => p.NickName == "genoma")
                          ?? throw new InvalidOperationException("componente sem a entrada 'genoma'");
            var genes = new List<Gene>();
            var nomes = new HashSet<string>();
            foreach (var src in entrada.Sources)
            {
                if (fora != null && fora.Contains(src.InstanceGuid.ToString())) continue;
                string nome = string.IsNullOrWhiteSpace(src.NickName) ? "p" : src.NickName.Trim();
                string b = nome;
                for (int k = 2; nomes.Contains(nome); k++) nome = b + "_" + k;
                nomes.Add(nome);
                var g = new Gene { Nome = nome, Objeto = src };
                var d = new JsonObject { ["nome"] = nome };
                if (src is GH_NumberSlider ns)
                {
                    var s = ns.Slider;
                    double lo = (double)s.Minimum, hi = (double)s.Maximum;
                    if (s.Type == GH_SliderAccuracy.Integer)
                    {
                        g.Tipo = "inteiro";
                        d["tipo"] = "inteiro"; d["minimo"] = (int)Math.Round(lo); d["maximo"] = (int)Math.Round(hi);
                    }
                    else if (s.Type == GH_SliderAccuracy.Even || s.Type == GH_SliderAccuracy.Odd)
                    {
                        int resto = s.Type == GH_SliderAccuracy.Even ? 0 : 1;
                        var ops = new JsonArray();
                        for (int i = (int)Math.Ceiling(lo); i <= (int)Math.Floor(hi); i++)
                            if (((i % 2) + 2) % 2 == resto) ops.Add(i.ToString(CultureInfo.InvariantCulture));
                        g.Tipo = "categorico";
                        d["tipo"] = "categorico"; d["opcoes"] = ops;
                    }
                    else
                    {
                        g.Tipo = "continuo";
                        d["tipo"] = "continuo"; d["minimo"] = lo; d["maximo"] = hi; d["casas"] = s.DecimalPlaces;
                    }
                    g.Original = (double)ns.CurrentValue;
                }
                else if (src is GH_ValueList vl)
                {
                    var ops = vl.ListItems.Select(it => it.Name).ToList();
                    if (ops.Count == 0) throw new InvalidOperationException("Value List '" + nome + "' vazia");
                    g.Tipo = "categorico";
                    d["tipo"] = "categorico";
                    d["opcoes"] = new JsonArray(ops.Select(o => (JsonNode)o).ToArray());
                    g.Original = vl.FirstSelectedItem?.Name ?? ops[0];
                }
                else
                    throw new InvalidOperationException("'" + nome + "' ligado em genoma não é slider nem Value List");
                g.Protocolo = d;
                genes.Add(g);
            }
            if (genes.Count == 0)
                throw new InvalidOperationException(fora != null && fora.Count > 0 && entrada.SourceCount > 0
                    ? "todos os sliders estão fora do genoma (aba Otimização do painel)" : "ligue sliders ou Value Lists em 'genoma'");
            return genes;
        }

        /// <summary>Todos os sliders/Value Lists ligados, para a aba Otimização do painel (4f4).</summary>
        public static JsonArray ParaPainel(GH_Component comp, ICollection<string> fora)
        {
            var entrada = comp.Params.Input.FirstOrDefault(p => p.NickName == "genoma");
            var l = new JsonArray();
            if (entrada == null) return l;
            foreach (var src in entrada.Sources)
            {
                var d = new JsonObject
                {
                    ["id"] = src.InstanceGuid.ToString(),
                    ["nome"] = string.IsNullOrWhiteSpace(src.NickName) ? "p" : src.NickName.Trim(),
                    ["usar"] = !fora.Contains(src.InstanceGuid.ToString()),
                };
                if (src is GH_NumberSlider ns)
                {
                    var s = ns.Slider;
                    d["tipo"] = s.Type == GH_SliderAccuracy.Integer ? "inteiro"
                              : s.Type == GH_SliderAccuracy.Float ? "contínuo · " + s.DecimalPlaces + " casas" : "par/ímpar";
                    d["min"] = (double)s.Minimum; d["max"] = (double)s.Maximum; d["valor"] = (double)ns.CurrentValue;
                }
                else if (src is GH_ValueList vl)
                {
                    d["tipo"] = "Value List";
                    d["opcoes"] = new JsonArray(vl.ListItems.Select(it => (JsonNode)it.Name).ToArray());
                    d["valor"] = vl.FirstSelectedItem?.Name;
                }
                else d["tipo"] = src.GetType().Name + " (não é gene)";
                l.Add(d);
            }
            return l;
        }

        /// <summary>Mínimo e máximo de um slider (mudados pelo painel).</summary>
        public static void Faixa(GH_Component comp, string id, double? min, double? max)
        {
            var entrada = comp.Params.Input.FirstOrDefault(p => p.NickName == "genoma");
            if (!(entrada?.Sources.FirstOrDefault(s => s.InstanceGuid.ToString() == id) is GH_NumberSlider ns)) return;
            var lo = (decimal)(min ?? (double)ns.Slider.Minimum);
            var hi = (decimal)(max ?? (double)ns.Slider.Maximum);
            if (hi <= lo) throw new ArgumentException("máximo deve ser maior que o mínimo em '" + ns.NickName + "'");
            ns.Slider.Minimum = lo;
            ns.Slider.Maximum = hi;
            if (ns.Slider.Value < lo) ns.Slider.Value = lo;
            if (ns.Slider.Value > hi) ns.Slider.Value = hi;
            ns.ExpireSolution(false);
        }

        static void Por(Gene g, JsonNode? v)
        {
            if (g.Objeto is GH_NumberSlider ns)
            {
                double x = J.Num(v);
                if (double.IsNaN(x)) throw new ArgumentException("valor inválido para '" + g.Nome + "'");
                ns.Slider.RaiseEvents = false;
                ns.SetSliderValue((decimal)x);
                ns.Slider.RaiseEvents = true;
                ns.ExpireSolution(false);
            }
            else if (g.Objeto is GH_ValueList vl)
            {
                string nome = J.Texto(v) ?? "";
                foreach (var it in vl.ListItems) it.Selected = it.Name == nome;
                vl.ExpireSolution(false);
            }
        }

        /// <summary>Põe os valores nos sliders/listas sem disparar soluções (ExpireSolution(false)).</summary>
        public static void Aplicar(IEnumerable<Gene> genes, JsonObject valores)
        {
            foreach (var g in genes) Por(g, valores[g.Nome]);
        }

        public static void Restaurar(IEnumerable<Gene> genes)
        {
            foreach (var g in genes) Por(g, g.Original);
        }
    }
}
