// 4g6 · Biblioteca de materiais na interface, sem Rhino: o catálogo do GET /materiais (construções por
// elemento, vidros, acabamentos, já com U, CT e atraso calculados no servidor pela nucleo/materiais.py),
// as linhas "chave = valor" que levam a escolha ao pedido e o texto de resumo do componente Construção.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json.Nodes;

namespace Arara.Cliente
{
    public static class Biblioteca
    {
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

        /// <summary>Elementos com construção própria (as chaves de materiais.construcoes do protocolo).</summary>
        public static readonly string[] Elementos = { "parede", "cobertura", "piso_solo", "piso_interno", "vidro" };

        /// <summary>Elementos que podem mudar objeto a objeto (4g3: fachada opaca e cobertura).</summary>
        public static readonly string[] PorObjeto = { "parede", "cobertura" };

        public static string Nome(string elemento) => elemento switch
        {
            "parede" => "Parede", "cobertura" => "Cobertura", "piso_solo" => "Piso no solo",
            "piso_interno" => "Piso interno", "vidro" => "Vidro", "acabamento" => "Acabamento", _ => elemento,
        };

        /// <summary>Rótulo da cena onde a construção do elemento pode ir por objeto (parede → fachada).</summary>
        public static string? RotuloDe(string elemento) =>
            elemento == "parede" ? "fachada" : elemento == "cobertura" ? "cobertura" : null;

        public static string Linha(string elemento, string id)
        {
            if (!Elementos.Contains(elemento))
                throw new ArgumentException("elemento '" + elemento + "'? use " + string.Join(", ", Elementos));
            return "construcao_" + elemento + " = " + id.Trim();
        }

        public static string LinhaAcabamento(string rotulo, string id) => "acabamento_" + rotulo.Trim() + " = " + id.Trim();

        /// <summary>Item do catálogo (construção, vidro ou acabamento) pelo id; null se não houver.</summary>
        public static JsonObject? Achar(JsonObject catalogo, string elemento, string id)
        {
            var lista = elemento == "acabamento" ? catalogo["acabamentos"] as JsonArray
                                                 : catalogo["elementos"]?[elemento] as JsonArray;
            return lista?.OfType<JsonObject>().FirstOrDefault(x => J.Texto(x["id"]) == id);
        }

        /// <summary>id do padrão do elemento ("padrao" ou vazio também querem dizer isto).</summary>
        public static string? Padrao(JsonObject catalogo, string elemento) => J.Texto(catalogo["padroes"]?[elemento]);

        static string F(double x, int casas) => double.IsNaN(x) ? "—" : x.ToString("0." + new string('0', casas), Inv);

        /// <summary>Uma linha por propriedade (o que o componente Construção e a conferência mostram).</summary>
        public static List<string> Resumo(JsonObject item, string elemento)
        {
            var l = new List<string> { J.Texto(item["nome"]) ?? "", "id: " + J.Texto(item["id"]) };
            if (elemento == "vidro")
            {
                l.Add("U = " + F(J.Num(item["U"]), 2) + " W/m²K");
                l.Add("FS = " + F(J.Num(item["FS"]), 2) + " · τ visível = " + F(J.Num(item["tau_vis"]), 2));
            }
            else if (elemento == "acabamento")
            {
                l.Add("α = " + F(J.Num(item["alfa"]), 2) + " · ε = " + F(J.Num(item["epsilon"]), 2) +
                      " · ρ do chão = " + F(J.Num(item["rho_solo"]), 2));
            }
            else
            {
                l.Add("U = " + F(J.Num(item["U"]), 2) + " W/m²K · CT = " + F(J.Num(item["CT"]), 0) + " kJ/m²K · atraso = " +
                      F(J.Num(item["atraso"]), 1) + " h");
                double a = J.Num(item["alfa_ext"]);
                l.Add("α externo = " + F(a, 2) + " · espessura = " + F(100 * J.Num(item["espessura"]), 1) + " cm");
                if (item["camadas"] is JsonArray cs)
                    foreach (var c in cs.OfType<JsonObject>())
                        l.Add("  " + F(100 * J.Num(c["e"]), 1) + " cm  " + (J.Texto(c["nome"]) ?? ""));
            }
            var fonte = J.Texto(item["fonte"]);
            if (!string.IsNullOrEmpty(fonte)) l.Add("fonte: " + fonte);
            return l;
        }
    }
}
