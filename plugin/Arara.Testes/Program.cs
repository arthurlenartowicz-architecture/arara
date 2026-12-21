// Cliente C# contra o servidor Python real, sem Rhino. Uso:
//   Arara.Testes <url> <relatorio.json> <pasta de saída> <epw>
// Gera caixas paramétricas (em mm, base64 float32/int32, por rótulo), contexto em `fixas`,
// e roda: /metricas, /avaliar, e uma otimização com 1 principal + 2 trabalhadores
// (um para no meio e devolve tarefas; o outro espera a próxima no fim).
// O testes/test_cliente_cs.py confere tudo contra a conta analítica.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;
using Arara.Cliente;

static class Programa
{
    const double Mm = 1000.0;   // modelo em mm (escala 0,001)

    // Retângulo a-b-c-d (anti-horário visto de fora) → 2 triângulos.
    static void Quad(List<float> v, List<int> f, params double[][] p)
    {
        int i0 = v.Count / 3;
        foreach (var q in p) { v.Add((float)(q[0] * Mm)); v.Add((float)(q[1] * Mm)); v.Add((float)(q[2] * Mm)); }
        f.AddRange(new[] { i0, i0 + 1, i0 + 2, i0, i0 + 2, i0 + 3 });
    }

    static double[] P(double x, double y, double z) => new[] { x, y, z };

    /// <summary>Caixa W × D × H (m) sem base; com vidro_sul a fachada sul inteira é vidro.</summary>
    static JsonObject Caixa(double W, double D, double H, bool vidroSul, double x0 = 0)
    {
        var rot = new Dictionary<string, (List<float> v, List<int> f)>();
        (List<float>, List<int>) R(string r)
        {
            if (!rot.ContainsKey(r)) rot[r] = (new List<float>(), new List<int>());
            return rot[r];
        }
        double a = x0, b = x0 + W;
        var (vs, fs) = R(vidroSul ? "vidro" : "fachada");
        Quad(vs, fs, P(a, 0, 0), P(b, 0, 0), P(b, 0, H), P(a, 0, H));          // S (−y)
        var (vf, ff) = R("fachada");
        Quad(vf, ff, P(b, 0, 0), P(b, D, 0), P(b, D, H), P(b, 0, H));          // L (+x)
        Quad(vf, ff, P(b, D, 0), P(a, D, 0), P(a, D, H), P(b, D, H));          // N (+y)
        Quad(vf, ff, P(a, D, 0), P(a, 0, 0), P(a, 0, H), P(a, D, H));          // O (−x)
        var (vc, fc) = R("cobertura");
        Quad(vc, fc, P(a, 0, H), P(b, 0, H), P(b, D, H), P(a, D, H));          // topo (+z)
        var malhas = new JsonObject();
        foreach (var kv in rot) malhas[kv.Key] = Codificacao.Malha(kv.Value.v.ToArray(), kv.Value.f.ToArray());
        return malhas;
    }

    static JsonObject Geometria(JsonObject p) =>
        new JsonObject
        {
            ["malhas"] = Caixa(J.Num(p["largura"]), J.Num(p["profundidade"]), J.Num(p["altura"]),
                               J.Texto(p["vidro_sul"]) == "sim")
        };

    static JsonArray Lista(params string[] s) => new JsonArray(s.Select(x => (JsonNode)JsonValue.Create(x)!).ToArray());

    static int Main(string[] args)
    {
        string url = args[0], relatorio = args[1], saida = args[2], epw = args[3];
        var rel = new JsonObject();
        using var cli = new ClienteProtocolo(url);

        // codificação: o pytest decodifica e compara
        rel["b64_f4"] = Codificacao.Base64(new[] { 0f, 1.5f, -2.25f, 1e6f, 3.14159f });
        rel["b64_i4"] = Codificacao.Base64(new[] { 0, 1, 2, -1, int.MaxValue });

        var met = cli.Metricas()["metricas"] as JsonObject;
        rel["tem_compacidade"] = met?["termico"]?["compacidade"] != null;

        var fixas = new JsonObject { ["malhas"] = new JsonObject { ["contexto"] = Caixa(10, 10, 30, false, 60)["fachada"]!.DeepClone() } };
        var chaves = Lista("termico.compacidade", "termico.volume", "termico.area_envoltoria", "termico.wwr", "termico.wwr_S");

        // /avaliar: duas caixas
        var av = cli.Avaliar(new JsonObject
        {
            ["versao"] = 1, ["nivel"] = "rapido", ["escala"] = 1.0 / Mm, ["epw"] = epw,
            ["metricas"] = chaves.DeepClone(), ["fixas"] = fixas.DeepClone(),
            ["geometrias"] = new JsonArray(new JsonObject { ["malhas"] = Caixa(6, 8, 3, false) },
                                           new JsonObject { ["malhas"] = Caixa(10, 5, 4.5, true) }),
        });
        rel["avaliar"] = av["valores"]!.DeepClone();

        // programa (4e): o que os componentes Lote/Programa/Ambiente montam, e o /avaliar com isso
        var lote = ProgramaJson.Lote(new List<double[]> { P(-5, -10, 0), P(15, -10, 0), P(15, 20, 0), P(-5, 20, 0), P(-5, -10, 0) });
        var prog = ProgramaJson.Montar(ProgramaJson.Juntar(new[] { lote.ToJsonString() }), new[] { "sala", "quarto" },
                                       new[] { 20.0, 12.0 }, new[] { "sala-quarto:2", "sala, cozinha" });
        var juntos = ProgramaJson.Juntar(new[] { prog.ToJsonString(), "{\"adjacencia\": {\"parede_max\": 0.3}}",
                                                 "{\"adjacencia\": {\"comprimento_min\": 1}}" }, "C:/x/p.json");
        int errosProg = 0;
        foreach (var ruim in new Action[]
                 {
                     () => ProgramaJson.Lote(new List<double[]> { P(0, 0, 0), P(1, 1, 0), P(2, 2, 0) }),
                     () => ProgramaJson.Montar(null, new[] { "sala" }, new double[0], new string[0]),
                     () => ProgramaJson.Montar(null, new[] { "sala", "sala" }, new[] { 1.0, 2.0 }, new string[0]),
                     () => ProgramaJson.Montar(null, new[] { "sala" }, new[] { -1.0 }, new string[0]),
                     () => ProgramaJson.Adjacencia("sala"),
                     () => ProgramaJson.Adjacencia("sala-sala"),
                     () => ProgramaJson.Adjacencia("sala-quarto:x"),
                     () => ProgramaJson.Juntar(new[] { "sala = 20" }),
                 })
        {
            try { ruim(); } catch (ArgumentException) { errosProg++; }
        }
        var vp = new List<float>(); var fp = new List<int>();
        Quad(vp, fp, P(0, 0, 0), P(4, 0, 0), P(4, 5, 0), P(0, 5, 0));
        var vq = new List<float>(); var fq = new List<int>();
        Quad(vq, fq, P(0, 5.15, 0), P(4, 5.15, 0), P(4, 8, 0), P(0, 8, 0));
        var casa = Caixa(6, 8, 3, false);
        var sala = Codificacao.Malha(vp.ToArray(), fp.ToArray()); sala["ambiente"] = "sala";
        var quarto = Codificacao.Malha(vq.ToArray(), fq.ToArray()); quarto["ambiente"] = "quarto";
        casa["piso"] = new JsonArray(sala, quarto);
        var avp = cli.Avaliar(new JsonObject
        {
            ["versao"] = 1, ["nivel"] = "padrao", ["escala"] = 1.0 / Mm, ["programa"] = prog.DeepClone(),
            ["metricas"] = Lista("programa.ca", "programa.taxa_ocupacao", "programa.recuo_min", "programa.altura",
                                 "programa.atendimento_programa", "programa.adjacencia"),
            ["geometrias"] = new JsonArray(new JsonObject { ["malhas"] = casa }),
        });
        rel["programa"] = new JsonObject
        {
            ["lote"] = lote, ["prog"] = prog, ["juntos"] = juntos, ["resumo"] = ProgramaJson.Resumo(juntos),
            ["erros"] = errosProg, ["necessidades"] = Opcoes.De(new[] { "necessidades = C:/x/p.json" }).Necessidades(),
            ["sem_necessidades"] = Opcoes.De(new[] { "nivel = rapido" }).Necessidades() == null,
            ["valores"] = avp["valores"]!.DeepClone(),
        };

        // cena e análise (4f3): local do EPW, métricas do componente, pedido, campos (4f3b) e paleta
        var cab = CabecalhoEpw.Ler(epw);
        var catMet = cli.Metricas();
        int errosAn = 0;
        foreach (var ruim in new Action[]
                 {
                     () => CabecalhoEpw.DeLinha("DESIGN CONDITIONS,0"),
                     () => CabecalhoEpw.Ler("C:/nao/existe.epw"),
                     () => Analise.Metricas("sol_luz", catMet, new[] { "xyz" }),
                     () => Analise.Metricas("modulo_que_nao_ha", catMet, null),
                 })
        {
            try { ruim(); } catch (ArgumentException) { errosAn++; }
        }
        var vE = new List<float>(); var fE = new List<int>();
        Quad(vE, fE, P(-20, -20, 0), P(26, -20, 0), P(26, 28, 0), P(-20, 28, 0));
        var fixasAn = new JsonObject { ["entorno"] = Codificacao.Malha(vE.ToArray(), fE.ToArray()) };
        var geoAn = new JsonObject { ["malhas"] = Caixa(6, 8, 3, true) };
        var pedSol = Analise.Pedido((JsonObject)geoAn.DeepClone(),
                                    Analise.Metricas("sol_luz", catMet, new[] { "radiacao_fachada, radiacao_cobertura" }),
                                    "rapido", 1.0 / Mm, epw, (JsonObject)fixasAn.DeepClone(), "radiacao", "sol_luz");
        var rSol = cli.Avaliar(pedSol);
        var pedTer = Analise.Pedido((JsonObject)geoAn.DeepClone(), Analise.Metricas("termico", catMet, new[] { "utci_conforto" }),
                                    "rapido", 1.0 / Mm, epw, (JsonObject)fixasAn.DeepClone(), "termico.utci_conforto", "termico");
        var rTer = cli.Avaliar(pedTer);
        var cRad = CampoVariante.De(rSol, "sol_luz.radiacao")!;
        var cUtci = CampoVariante.De(rTer, "termico.utci_conforto")!;
        var dom = new[] { 5, 10, 12.5, 17.77, 20, 29.9, 30, 40 };
        rel["analise"] = new JsonObject
        {
            ["local"] = new JsonObject
            {
                ["cidade"] = cab.Cidade, ["estado"] = cab.Estado, ["pais"] = cab.Pais, ["lat"] = cab.Latitude,
                ["lon"] = cab.Longitude, ["fuso"] = cab.Fuso, ["altitude"] = cab.Altitude, ["texto"] = cab.ToString(),
            },
            ["erros"] = errosAn,
            ["padrao_sol_luz"] = Lista(Analise.Metricas("sol_luz", catMet, null).ToArray()),
            ["padrao_termico"] = Lista(Analise.Metricas("termico", catMet, null).ToArray()),
            ["padrao_vazio"] = Lista(Analise.Metricas("sol_luz", catMet, new[] { "", "# nada" }).ToArray()),
            ["curtas"] = Lista(Analise.Metricas("sol_luz", catMet, new[] { "da\nsol_luz.udi", "da" }).ToArray()),
            ["campos_sol_luz"] = Lista(Analise.Campos("sol_luz", catMet).ToArray()),
            ["campos_programa"] = Lista(Analise.Campos("programa", catMet).ToArray()),
            ["pedido_campos"] = pedTer["campos"]!.DeepClone(),
            ["valores_sol"] = rSol["valores"]!.DeepClone(),
            ["valores_ter"] = rTer["valores"]!.DeepClone(),
            ["texto_sol"] = Lista(Analise.Valores(rSol, catMet).ToArray()),
            ["rad"] = new JsonObject
            {
                ["n"] = cRad.N, ["unidade"] = cRad.Unidade, ["media_fachada"] = cRad.Media("fachada", "vidro"),
                ["media_cobertura"] = cRad.Media("cobertura"), ["z_max"] = Enumerable.Range(0, 3 * cRad.N).Max(i => cRad.Triangulos[3 * i + 2]),
            },
            ["utci"] = new JsonObject { ["n"] = cUtci.N, ["media"] = cUtci.Media(), ["media_entorno"] = cUtci.Media("entorno") },
            ["cores"] = new JsonArray(dom.Select(v => (JsonNode)new JsonArray(Paleta.Padrao.Cor(v, 10, 30).Select(x => (JsonNode)x).ToArray())).ToArray()),
            ["cor_nan"] = new JsonArray(Paleta.Padrao.Cor(double.NaN, 10, 30).Select(x => (JsonNode)x).ToArray()),
            ["faixa_auto"] = new JsonArray(Paleta.Faixa(new[] { 3f, float.NaN, -1f, 7f }).min, Paleta.Faixa(new[] { 3f, float.NaN, -1f, 7f }).max),
            ["faixa_dada"] = new JsonArray(Paleta.Faixa(new[] { 3f, 7f }, 0, 100).min, Paleta.Faixa(new[] { 3f, 7f }, 0, 100).max),
            ["rotulos"] = Lista(Paleta.Rotulos(0, 1500).ToArray()),
        };

        // modificador de cor: catálogo (Ladybug + jifto), interpolação = jifto, degraus, inverter, faixas
        {
            JsonArray Rgb(int[] c) => new JsonArray(c[0], c[1], c[2]);
            string Hx(int[] c) => $"#{c[0]:X2}{c[1]:X2}{c[2]:X2}";
            var todas = Paleta.Todas;
            var amostras = new JsonObject();
            foreach (var pl in todas.Where(x => x.Grupo is "Analíticas" or "Cromáticas" or "Naturais"))
                amostras[pl.Id] = Lista(Enumerable.Range(0, 41).Select(k => Hx(pl.ComFaixas(0).CorT((float)k / 40f))).ToArray());
            var faixas = new JsonObject();
            foreach (var pl in todas.Where(x => x.Grupo is "Analíticas" or "Cromáticas" or "Naturais"))
                faixas[pl.Id] = new JsonObject(new[] { 2, 4, 7, 11 }.Select(n => new KeyValuePair<string, JsonNode?>(
                    n.ToString(), Lista(pl.ComFaixas(n).Cores.Take(n).Select(Hx).ToArray()))));
            var sol = Paleta.Achar("Analíticas / Sunlight");
            var magma = Paleta.Achar("magma");
            var lb5 = Paleta.Padrao.ComFaixas(5);
            int errosPal = 0;
            foreach (var ruim in new[] { "nao existe", "Analíticas / Magma" })
                try { Paleta.Achar(ruim); } catch (ArgumentException) { errosPal++; }
            string msgPal = "";
            try { Paleta.Achar("Sunligh"); } catch (ArgumentException ex) { msgPal = ex.Message; }
            var tsInv = new[] { 0.0, 0.13, 0.5, 0.77, 1.0 };
            rel["paletas"] = new JsonObject
            {
                ["n"] = todas.Count,
                ["ids_unicos"] = todas.Select(x => x.Id).Distinct().Count(),
                ["primeira"] = todas[0].Id,
                ["vazio_padrao"] = ReferenceEquals(Paleta.Achar(" "), Paleta.Padrao),
                ["magma"] = magma.Id,
                ["por_id"] = Paleta.Achar("sol · vivas / electric light").Id,
                ["erros"] = errosPal,
                ["msg"] = msgPal,
                ["amostras"] = amostras,
                ["faixas"] = faixas,
                ["sol_degraus"] = sol.Degraus,
                ["sol"] = new JsonArray(new[] { 0.0, 0.05, sol.Posicoes[1], 0.5, 0.95, 1.0, 1.5 }.Select(t => (JsonNode)Hx(sol.CorT(t))).ToArray()),
                ["sol_inv"] = new JsonArray(new[] { 0.0, 0.05, 0.5, 0.95, 1.0 }.Select(t => (JsonNode)Hx(sol.Invertida().CorT(t))).ToArray()),
                ["magma_inv"] = new JsonArray(tsInv.Select(t => (JsonNode)new JsonArray(Rgb(magma.Invertida().CorT(t)), Rgb(magma.CorT(1 - t)))).ToArray()),
                ["sol_continua"] = new JsonObject { ["degraus"] = sol.ComFaixas(0).Degraus, ["meio"] = Hx(sol.ComFaixas(0).CorT(0.5)) },
                ["lb5_cores"] = new JsonArray(Enumerable.Range(0, 5).Select(k => (JsonNode)Rgb(lb5.CorT((k + 0.5) / 5))).ToArray()),
                ["lb5_esperado"] = new JsonArray(Enumerable.Range(0, 5).Select(k => (JsonNode)Rgb(Paleta.Padrao.CorT(k / 4.0))).ToArray()),
                ["lb5_legenda"] = Lista(lb5.Legenda(0, 100).Select(x => x.texto + (x.cor == null ? " (sem cor)" : "")).ToArray()),
                ["legenda_continua"] = Lista(Paleta.Padrao.Legenda(0, 1500).Select(x => x.texto).ToArray()),
                ["pessoal"] = Rgb(Paleta.Personalizada(new List<int[]> { new[] { 0, 0, 0 }, new[] { 255, 255, 255 } }).CorT(0.5)),
                ["pessoal_degraus"] = new JsonArray(new[] { 0.1, 0.6 }.Select(t => (JsonNode)Rgb(Paleta.Personalizada(
                    new List<int[]> { new[] { 255, 0, 0 }, new[] { 0, 0, 255 } }, true).CorT(t))).ToArray()),
                ["assinatura_muda"] = magma.Assinatura != magma.Invertida().Assinatura && magma.Assinatura != magma.ComFaixas(4).Assinatura,
                ["nan"] = Rgb(magma.Cor(double.NaN, 0, 1)),
            };
        }

        // painel do Rhino (4f4): a configuração da página vira o MESMO pedido dos componentes de análise
        {
            var cp = new ConfigPainel();
            cp.Mudar("geral", "porta", 8765);
            cp.Mudar("geral", "caso", "x");
            cp.Mudar("sol_luz", "materiais", new JsonObject { ["rho_fachada"] = 0.3, ["tau_vidro"] = 0.5 });
            cp.Mudar("sol_luz", "nivel", "padrao");
            cp.Mudar("sol_luz", "metricas", Lista("sol_luz.da", "sol_luz.udi"));
            cp.Mudar("sol_luz", "opcoes", "rho_piso = 0.25\nrho_fachada = 0.35");       // o texto livre manda
            cp.Mudar("sol_luz", "paleta", new JsonObject { ["nome"] = "magma", ["faixas"] = 4, ["inverter"] = true });
            cp.Mudar("termico", "paleta", new JsonObject { ["nome"] = "Analíticas / Sunlight" });   // sem faixas: como é
            cp.Mudar("termico", "campo", "nenhum");
            cp.Mudar("estrutura", "trelica", true);
            cp.Mudar("estrutura", "forca", new JsonArray(0, 0, -5));
            cp.Mudar("estrutura", "gravidade", 0);
            cp.Mudar("estrutura", "secao", "RO88.9/4");
            cp.Mudar("estrutura", "apoio", "engastado");
            cp.Mudar("carbono_custo", "fatores", "C:/x/f.json");
            cp.Mudar("vento", "terreno", "campo");
            cp.Mudar("vento", "setores", 8);
            cp.Mudar("vento", "fracao_operavel", 0.3);
            cp.Mudar("vento", "visual_direcao", 200);
            cp.Mudar("vento", "corte_z", 2.5);
            cp.Mudar("vento", "instantaneo", true);
            cp.Mudar("vento", "linhas_espessura", 0.4);
            cp.Mudar("programa", "usos", new JsonArray(
                new JsonObject { ["nome"] = "sala", ["area"] = 20, ["cor"] = "#2E5EAA", ["x"] = 100, ["y"] = 80 },
                new JsonObject { ["nome"] = "quarto", ["area"] = 12, ["cor"] = "#E0782F" }));
            cp.Mudar("programa", "adjacencias", new JsonArray(
                new JsonObject { ["a"] = "sala", ["b"] = "quarto", ["peso"] = 2 },
                new JsonObject { ["a"] = "sala", ["b"] = "cozinha", ["peso"] = 1 }));
            cp.Mudar("programa", "parede_max", 0.3);
            cp.Mudar("programa", "comprimento_min", 1);
            var volta = ConfigPainel.DeJson(cp.ParaJson());

            // o equivalente no Grasshopper: painel opcoes + componentes de análise, Cores, Lote e Programa
            var opGh = Opcoes.De(new[] { "porta = 8765", "caso = x", "rho_fachada = 0.3", "tau_vidro = 0.5",
                                         "rho_piso = 0.25", "rho_fachada = 0.35" });
            var pedGh = Analise.Pedido((JsonObject)geoAn.DeepClone(), Array.Empty<string>(), "padrao", 1.0 / Mm, epw,
                                       (JsonObject)fixasAn.DeepClone(), "radiacao", "sol_luz");
            pedGh["materiais"] = opGh.Materiais();
            var pedPainel = volta.Pedido("sol_luz", (JsonObject)geoAn.DeepClone(), (JsonObject)fixasAn.DeepClone(), epw,
                                         1.0 / Mm, "radiacao", null);
            var progGh = ProgramaJson.Montar(ProgramaJson.Juntar(new[] { lote.ToJsonString() }), new[] { "sala", "quarto" },
                                             new[] { 20.0, 12.0 }, new[] { "sala-quarto:2", "sala-cozinha" });
            progGh["adjacencia"] = new JsonObject { ["parede_max"] = 0.3, ["comprimento_min"] = 1.0 };
            var progGhOtimizar = ProgramaJson.Juntar(new[] { progGh.ToJsonString() });
            var opEst = volta.Opcoes("estrutura");
            // vento (5a5): aba Vento = componente Vento com 'terreno/setores/fracao_operavel' em opcoes
            var opGhV = Opcoes.De(new[] { "porta = 8765", "caso = x", "terreno = campo", "setores = 8", "fracao_operavel = 0.3",
                                          "visual_direcao = 200", "corte_z = 2,5", "instantaneo = sim",
                                          "linhas_espessura = 0,4" });
            var pedGhV = Analise.Pedido((JsonObject)geoAn.DeepClone(), Array.Empty<string>(), "rapido", 1.0 / Mm, epw,
                                        (JsonObject)fixasAn.DeepClone(), "velocidade_pedestre", "vento");
            pedGhV["materiais"] = opGhV.Materiais();
            Analise.CompletarVento(pedGhV, opGhV);
            var pedPainelV = volta.Pedido("vento", (JsonObject)geoAn.DeepClone(), (JsonObject)fixasAn.DeepClone(), epw,
                                          1.0 / Mm, "velocidade_pedestre", null);
            var pedProg = volta.Pedido("programa", new JsonObject { ["malhas"] = casa.DeepClone() }, null, epw, 1.0 / Mm, null, lote);
            pedProg["metricas"] = Lista(Analise.Metricas("programa", catMet, volta.Metricas("programa")).ToArray());
            var rProg = cli.Avaliar(pedProg);
            var pedCarb = volta.Pedido("carbono_custo", (JsonObject)geoAn.DeepClone(), null, epw, 1.0 / Mm, null, null);
            var pedTer2 = volta.Pedido("termico", (JsonObject)geoAn.DeepClone(), (JsonObject)fixasAn.DeepClone(), epw, 1.0 / Mm,
                                       "utci_conforto", null);
            var imp = new ConfigPainel();
            imp.ImportarPrograma(JsonNode.Parse("{\"areas\": {\"a\": 1, \"b\": 2}, \"adjacencias\": [[\"a\", \"b\", 3], \"b-c:2\"], " +
                                                "\"adjacencia\": {\"parede_max\": 0.5}}")!.AsObject(), new[] { "#111111", "#222222" });
            var cfgO = new Configuracao { Semente = 7, Modo = "trabalhador" };
            cfgO.GenesFora.Add("guid-1");
            var cfgO2 = Configuracao.DeJson(cfgO.ParaJson());
            double Ang(double graus) => graus * Math.PI / 180;
            rel["painel"] = new JsonObject
            {
                ["ida_volta"] = volta.ParaJson() == cp.ParaJson(),
                ["linhas_sol"] = Lista(volta.LinhasOpcoes("sol_luz").ToArray()),
                ["pedido_painel"] = pedPainel.ToJsonString(), ["pedido_gh"] = pedGh.ToJsonString(),
                ["metricas_sol"] = Lista(Analise.Metricas("sol_luz", catMet, volta.Metricas("sol_luz")).ToArray()),
                ["metricas_padrao"] = Lista(Analise.Metricas("termico", catMet, volta.Metricas("termico")).ToArray()),
                ["paleta"] = volta.Paleta("sol_luz").Assinatura == Paleta.Achar("magma").ComFaixas(4).Invertida().Assinatura,
                ["paleta_sem_faixas"] = volta.Paleta("termico").Assinatura == Paleta.Achar("Analíticas / Sunlight").Assinatura,
                ["paleta_padrao"] = ReferenceEquals(volta.Paleta("carbono_custo"), Paleta.Padrao),
                ["campo_nenhum"] = volta.Campo("termico", "utci_conforto") == null && pedTer2["campos"] == null,
                ["campo_padrao"] = volta.Campo("sol_luz", "radiacao"),
                ["estrutura"] = new JsonObject
                {
                    ["trelica"] = opEst.Sim("trelica"), ["forca"] = new JsonArray(opEst.Vetor("forca", "0,0,-10").Select(x => (JsonNode)x).ToArray()),
                    ["gravidade"] = opEst.Num("gravidade", 9.81), ["secao"] = opEst.Texto("secao", ""), ["apoio"] = opEst.Texto("apoio", ""),
                },
                ["programa_painel"] = volta.Programa(lote, null), ["programa_gh"] = progGhOtimizar,
                ["pedido_programa"] = pedProg.DeepClone(),
                ["valores_programa"] = rProg["valores"]!.DeepClone(), ["detalhes_programa"] = rProg["detalhes"]?.DeepClone(),
                ["carbono"] = pedCarb["carbono_custo"]?.DeepClone(), ["carbono_epw"] = pedCarb["epw"]?.DeepClone(),
                ["pedido_vento_painel"] = pedPainelV.ToJsonString(), ["pedido_vento_gh"] = pedGhV.ToJsonString(),
                ["linhas_vento"] = Lista(volta.LinhasOpcoes("vento").ToArray()),
                ["vento_texto"] = Opcoes.De(new[] { "fracao_operavel = 0,25", "setores = x", "terreno = Cidade", "instantaneo = talvez" }).Vento()?.DeepClone(),
                ["vento_vazio"] = Opcoes.De(new[] { "porta = 1" }).Vento() == null,
                // 6a/6b: opções das funções do Jifto (o teste em Python passa o resultado pelos validadores do servidor)
                ["jifto_sol"] = Opcoes.De(new[] { "periodo = 12-21/03-19", "horas = 8-18", "ceu = Limpo", "hora_luz = 21/03 12",
                                                  "ceu_luz = cie_encoberto", "e_horiz = 10000" }).Jifto("sol_luz").DeepClone(),
                ["jifto_termico"] = Opcoes.De(new[] { "utci_hora = 09/12 12" }).Jifto("termico").DeepClone(),
                ["jifto_vistas"] = Opcoes.De(new[] { "alvos = 0,30,5; 1,2,3", "distancia = 50" }).Jifto("vistas").DeepClone(),
                ["jifto_vazio"] = Opcoes.De(new[] { "porta = 1", "periodo = 12-21" }).Jifto("termico").Count == 0,
                ["hora_do_ano"] = new JsonArray(Opcoes.HoraDoAno("01/01 0"), Opcoes.HoraDoAno("09/12 12h"),
                                                Opcoes.HoraDoAno("31/12 23"), Opcoes.HoraDoAno("8220"), Opcoes.HoraDoAno("30/02 1")),
                ["importado"] = new JsonObject
                {
                    ["usos"] = Lista(imp.Usos().Select(u => u.nome + "=" + u.area).ToArray()),
                    ["adjacencias"] = Lista(imp.Adjacencias().ToArray()),
                    ["parede_max"] = imp.Secao("programa")["parede_max"]?.DeepClone(),
                },
                ["classificacao"] = Lista(new[] { 0.0, 59, 61, 90, 129, 131, 180 }
                    .Select(g => Classificacao.PorNormal(Math.Sin(Ang(g)), 0, Math.Cos(Ang(g)))).ToArray()),
                ["etiquetas"] = new JsonObject
                {
                    ["validos"] = Etiquetas.Valido("fachada") && Etiquetas.Valido("automatico") && Etiquetas.Valido("lote"),
                    ["invalido"] = Etiquetas.Valido("xyz") || Etiquetas.Valido(null),
                    ["tipos"] = Lista(Etiquetas.Tipo("lote"), Etiquetas.Tipo("barra"), Etiquetas.Tipo("apoio"), Etiquetas.Tipo("vidro")),
                },
                ["otimizacao"] = new JsonObject
                {
                    ["semente"] = cfgO2.Semente, ["modo"] = cfgO2.Modo, ["fora"] = Lista(cfgO2.GenesFora.ToArray()),
                    ["opcoes"] = Lista(cfgO2.ComoOpcoes().ToArray()),
                    ["opcoes_antigas"] = Lista(Configuracao.DeJson(JsonNode.Parse("{\"nivel\": \"padrao\"}")).ComoOpcoes().ToArray()),
                },
            };
        }

        // 4f5 · nativo: catálogo → tabela do painel → pedido; opcoes do Otimizar; o Ciclo sem gerar nada
        var ger = cli.Geradores();
        var catPredio = ger["geradores"]!["predio"] as JsonObject;
        var salvos = Nativo.Mudar(null, new JsonObject { ["nome"] = "profundidade", ["usar"] = false, ["valor"] = 11.0 });
        salvos = Nativo.Mudar(salvos, new JsonObject { ["nome"] = "largura", ["usar"] = true, ["min"] = 4.0, ["max"] = 9.0 });
        salvos = Nativo.Mudar(salvos, new JsonObject { ["nome"] = "janela_L", ["usar"] = false, ["valor"] = 0.25 });
        var genesN = Nativo.Genes(catPredio, salvos);
        var (parN, fixN) = Nativo.Pedido(genesN);
        int errosNat = 0;
        var nenhum = Nativo.Genes(catPredio, null);
        foreach (var g in nenhum.OfType<JsonObject>()) g["usar"] = false;
        var invertido = Nativo.Genes(catPredio, Nativo.Mudar(null, new JsonObject { ["nome"] = "janela_N", ["usar"] = true, ["min"] = 0.5, ["max"] = 0.2 }));
        foreach (var ruim in new Action[]
                 {
                     () => Nativo.Pedido(nenhum),
                     () => Nativo.Pedido(invertido),
                     () => Nativo.NoPedido(new JsonObject(), Opcoes.De(new[] { "gerador = casa" })),
                 })
        {
            try { ruim(); } catch (ArgumentException) { errosNat++; }
        }
        var pedSoGh = new JsonObject();
        Nativo.NoPedido(pedSoGh, Opcoes.De(new[] { "nivel = rapido" }));
        var pedN = new JsonObject
        {
            ["versao"] = 1, ["nivel"] = "padrao", ["populacao"] = 16, ["geracoes"] = 5, ["semente"] = 3,
            ["problema"] = Lista("estrutura.massa", "estrutura.deslocamento_max", "estrutura.utilizacao <= 100"),
            ["parametros"] = new JsonArray(
                new JsonObject { ["nome"] = "altura", ["tipo"] = "continuo", ["minimo"] = 0.6, ["maximo"] = 3.0, ["casas"] = 2 },
                new JsonObject { ["nome"] = "n_paineis", ["tipo"] = "inteiro", ["minimo"] = 4, ["maximo"] = 10 },
                new JsonObject { ["nome"] = "secao", ["tipo"] = "categorico", ["opcoes"] = Lista("RO48.3/3.2", "RO60.3/3.2", "RO76.1/3.2", "RO88.9/4", "RO114.3/4", "RO139.7/5", "RO168.3/6") }),
            ["caso"] = "cs_nativo", ["saida"] = saida + "_nativo",
        };
        // a janela grava "gerador = trelica" (Configuracao.ComoOpcoes) e o painel opcoes traz os fixos
        var cfgJanela = new Configuracao { Gerador = "trelica" };
        Nativo.NoPedido(pedN, Opcoes.De(cfgJanela.ComoOpcoes().Concat(new[] { "fixo.vao = 14", "fixo.carga = 8" })));
        int chamadas = 0;
        var cn = new Ciclo(cli, pedN, new[] { "altura", "n_paineis", "secao" }, t => { chamadas++; return new Gerado(null, "o servidor é quem gera"); });
        var prazoN = DateTime.Now.AddSeconds(120);
        while (cn.Ativo && DateTime.Now < prazoN) { cn.Passo(0.05); Thread.Sleep(1); }
        var idaVolta = Configuracao.DeJson(new Configuracao { Gerador = "predio", Nativo = salvos }.ParaJson());
        rel["nativo"] = new JsonObject
        {
            ["catalogo"] = ger.DeepClone(), ["genes"] = genesN, ["parametros"] = parN, ["fixos"] = fixN, ["erros"] = errosNat,
            ["gh_sem_gerador"] = pedSoGh["gerador"] == null, ["pedido_trelica"] = pedN.DeepClone(),
            ["ciclo"] = new JsonObject
            {
                ["estado"] = cn.Estado, ["gerados"] = cn.Gerados, ["chamadas"] = chamadas, ["ultimo"] = cn.Ultimo.DeepClone(),
                ["log"] = Lista(cn.Log.ToArray()),
            },
            ["ida_volta"] = new JsonObject { ["gerador"] = idaVolta.Gerador, ["nativo"] = idaVolta.Nativo.DeepClone() },
            ["antiga"] = Configuracao.DeJson(new JsonObject { ["versao"] = 1, ["nivel"] = "rapido" }).Gerador,
            ["trabalhador_nativo"] = Lista(new Configuracao { Gerador = "predio", Modo = "trabalhador", Objetivos = { new Objetivo { Chave = "sol_luz.da" } } }.Validar().ToArray()),
        };

        // 4g6 · biblioteca na interface: catálogo → escolha (aba Materiais / componente Construção) → pedido → servidor
        {
            var bib = cli.Materiais();
            var cpM = new ConfigPainel();
            cpM.Mudar("materiais", "construcoes", new JsonObject { ["parede"] = "parede_concreto_10", ["cobertura"] = "",
                                                                   ["xyz"] = "abc" });
            cpM.Mudar("materiais", "acabamentos", new JsonObject { ["entorno"] = "grama" });
            var pedM = cpM.Pedido("termico", new JsonObject { ["malhas"] = Caixa(6, 8, 3, false) }, null, epw, 1.0 / Mm, null, null);
            pedM["metricas"] = Lista("termico.u_parede", "termico.u_cobertura");
            var rM = cli.Avaliar(pedM);
            var opM = Opcoes.De(new[] { Biblioteca.Linha("parede", "parede_concreto_10"), Biblioteca.LinhaAcabamento("entorno", "grama"),
                                        "construcao_vidro = vidro_simples_incolor_6", "construcao_janela = x", "acabamento_entorno = grama" });
            var catPredioM = cli.Geradores()["geradores"]!["predio"] as JsonObject;
            var subM = Nativo.Mudar(null, new JsonObject { ["nome"] = "construcao_parede", ["usar"] = true,
                                                          ["opcoes"] = Lista("padrao", "parede_concreto_10", "nao_existe") });
            var genesM = Nativo.Genes(catPredioM, subM);
            var gp = genesM.OfType<JsonObject>().First(g => J.Texto(g["nome"]) == "construcao_parede");
            int errosM = 0;
            try { Nativo.Pedido(Nativo.Genes(catPredioM, Nativo.Mudar(null, new JsonObject { ["nome"] = "construcao_parede", ["usar"] = true, ["opcoes"] = Lista("padrao") }))); }
            catch (ArgumentException) { errosM++; }
            try { Biblioteca.Linha("janela", "x"); } catch (ArgumentException) { errosM++; }
            var item = Biblioteca.Achar(bib, "parede", "parede_concreto_10")!;
            rel["materiais"] = new JsonObject
            {
                ["padrao_parede"] = Biblioteca.Padrao(bib, "parede"),
                ["u_catalogo"] = J.Num(item["U"]),
                ["linhas"] = Lista(cpM.LinhasOpcoes("termico").ToArray()),
                ["linhas_estrutura"] = Lista(cpM.LinhasOpcoes("estrutura").ToArray()),
                ["pedido_materiais"] = pedM["materiais"]!.DeepClone(),
                ["valores"] = rM["valores"]!.DeepClone(),
                ["opcoes"] = opM.Materiais(),
                ["gene_opcoes"] = gp["opcoes"]!.DeepClone(), ["gene_todas"] = gp["todas"]!.AsArray().Count,
                ["gene_parametro"] = Nativo.Pedido(genesM).parametros.OfType<JsonObject>().First(x => J.Texto(x["nome"]) == "construcao_parede").DeepClone(),
                ["erros"] = errosM,
                ["resumo"] = Lista(Biblioteca.Resumo(item, "parede").ToArray()),
                ["achar_nada"] = Biblioteca.Achar(bib, "vidro", "parede_concreto_10") == null,
                ["acabamento"] = Biblioteca.Achar(bib, "acabamento", "grama")?["rho_solo"]?.DeepClone(),
            };
        }

        // otimização: 1 principal + 2 trabalhadores, cada um com o seu cliente e a sua thread
        var parametros = new JsonArray(
            new JsonObject { ["nome"] = "largura", ["tipo"] = "continuo", ["minimo"] = 4.0, ["maximo"] = 12.0, ["casas"] = 2 },
            new JsonObject { ["nome"] = "profundidade", ["tipo"] = "inteiro", ["minimo"] = 4, ["maximo"] = 10 },
            new JsonObject { ["nome"] = "altura", ["tipo"] = "continuo", ["minimo"] = 2.5, ["maximo"] = 6.0, ["casas"] = 1 },
            new JsonObject { ["nome"] = "vidro_sul", ["tipo"] = "categorico", ["opcoes"] = Lista("nao", "sim") });
        var nomes = new[] { "largura", "profundidade", "altura", "vidro_sul" };

        // modelo da janela de Otimização (4f2): o problema da otimização sai dele
        var catalogo = Catalogo.De(cli.Metricas());
        var cfg = new Configuracao { Populacao = 16, Geracoes = 4 };
        cfg.Objetivos.Add(new Objetivo { Chave = "termico.compacidade", Sentido = "min" });
        cfg.Objetivos.Add(new Objetivo { Chave = "termico.volume", Sentido = "max" });
        cfg.Restricoes.Add(new Restricao { Chave = "termico.wwr", Operador = "<=", Valor = 30 });
        var vazia = new Configuracao();
        var gaDois = Configuracao.DeJson(cfg.ParaJson());
        gaDois.Algoritmo = "ga";
        var deTexto = Configuracao.DeProblema(new[] { "sol_luz.da\nmin sol_luz.ase # comentário", "sol_luz.udi >= 50" }, catalogo);
        var opMisto = Opcoes.De(cfg.ComoOpcoes().Concat(new[] { "populacao = 99" }));
        rel["janela"] = new JsonObject
        {
            ["catalogo"] = new JsonArray(catalogo.Select(m => (JsonNode)new JsonObject
                { ["chave"] = m.Chave, ["unidade"] = m.Unidade, ["sentido"] = m.Sentido }).ToArray()),
            ["problema"] = Lista(cfg.Problema().ToArray()),
            ["ida_volta"] = Configuracao.DeJson(JsonNode.Parse(cfg.ParaJson().ToJsonString())).ParaJson().ToJsonString()
                            == cfg.ParaJson().ToJsonString(),
            ["de_texto"] = deTexto.ParaJson(),
            ["erros_vazia"] = Lista(vazia.Validar().ToArray()),
            ["erros_ga_dois"] = Lista(gaDois.Validar().ToArray()),
            ["auto"] = Lista(Configuracao.AlgoritmoAuto(1), Configuracao.AlgoritmoAuto(2), Configuracao.AlgoritmoAuto(3)),
            ["opcoes_populacao"] = opMisto.Int("populacao", 0), ["opcoes_nivel"] = opMisto.Texto("nivel", ""),
            // painel "fatores = ..." → campo carbono_custo do pedido (4d)
            ["fatores"] = Opcoes.De(new[] { "fatores = C:/x/meus.json" }).CarbonoCusto()?.ToJsonString(),
            ["sem_fatores"] = Opcoes.De(new[] { "nivel = rapido" }).CarbonoCusto() == null,
        };
        var genoma = new JsonArray(nomes.Select(n => (JsonNode)new JsonObject
        { ["nome"] = n, ["guid"] = "guid-" + n, ["tipo"] = "x" }).ToArray());
        var pedido = new JsonObject
        {
            ["versao"] = 1, ["parametros"] = parametros,
            ["problema"] = Lista(cfg.Problema().ToArray()),     // o mesmo texto da janela
            ["nivel"] = "rapido", ["algoritmo"] = "auto", ["populacao"] = 16, ["geracoes"] = 4, ["semente"] = 3,
            ["escala"] = 1.0 / Mm, ["materiais"] = new JsonObject(), ["epw"] = epw, ["caso"] = "teste_cs",
            ["saida"] = saida, ["fixas"] = fixas,
            ["cliente"] = new JsonObject { ["genoma"] = genoma, ["arquivo_gh"] = "teste" },
        };
        Gerado Gerar(Tarefa t)
        {
            if (J.Num(t.Parametros["largura"]) > 11.5)        // erro de propósito → inviável
                return new Gerado(null, "teste: largura > 11,5");
            return new Gerado(Geometria(t.Parametros));
        }
        Gerado GerarDevagar(Tarefa t) { Thread.Sleep(3); return Gerar(t); }
        // principal lento (50 ms, como um GH pesado): os trabalhadores consultam o servidor
        // a cada 1 s e precisam de tempo para entrar
        Gerado GerarPrincipal(Tarefa t) { Thread.Sleep(50); return Gerar(t); }
        bool acabou = false;

        // rodada 1 (antes da principal): trabalhador com genoma diferente recusa entrar
        var nova = (JsonObject)pedido.DeepClone();
        nova["geracoes"] = 1;
        nova["saida"] = saida + "_w3";
        cli.Iniciar(nova);
        using (var cliW3 = new ClienteProtocolo(url))
        {
            var w3 = new Ciclo(cliW3, null, new[] { "largura" }, Gerar);
            for (int k = 0; k < 50 && w3.Ativo; k++) { w3.Passo(0.01); Thread.Sleep(20); }
            rel["w3"] = new JsonObject { ["estado"] = w3.Estado, ["log"] = Lista(w3.Log.ToArray()) };
        }
        cli.Parar();

        using var cliW1 = new ClienteProtocolo(url);
        using var cliW2 = new ClienteProtocolo(url);
        var w1 = new Ciclo(cliW1, null, nomes, GerarDevagar) { Lote = 4 };
        var w2 = new Ciclo(cliW2, null, nomes, GerarDevagar) { Lote = 3 };
        bool w2Esperou = false;
        w2.AoEsperar += () => w2Esperou = true;
        string? terminou = null;
        Ciclo? principal = null;
        var prazo = DateTime.Now.AddSeconds(240);

        var tW1 = new Thread(() =>
        {
            while (w1.Ativo && !Volatile.Read(ref acabou) && DateTime.Now < prazo)
            {
                w1.Passo(0.004);
                if (w1.Gerados >= 6 && w1.Pendentes > 0) w1.Parar("teste");   // devolve o resto
                Thread.Sleep(1);
            }
        });
        var tW2 = new Thread(() =>
        {
            var limite = DateTime.MaxValue;   // depois do fim do principal, 5 s para notar o fim
            while (w2.Ativo && !w2Esperou && DateTime.Now < prazo && DateTime.Now < limite)
            {
                w2.Passo(0.004);
                if (limite == DateTime.MaxValue && Volatile.Read(ref acabou)) limite = DateTime.Now.AddSeconds(5);
                Thread.Sleep(1);
            }
            w2.Parar("teste");
        });
        tW1.Start();
        tW2.Start();
        Thread.Sleep(300);     // os trabalhadores já estão esperando quando o principal inicia
        principal = new Ciclo(cli, pedido, nomes, GerarPrincipal) { Lote = 4 };
        principal.AoTerminar += e => terminou = e;
        while (principal.Ativo && DateTime.Now < prazo) { principal.Passo(0.05); Thread.Sleep(1); }
        Volatile.Write(ref acabou, true);
        tW1.Join(30000);
        tW2.Join(30000);

        rel["principal"] = new JsonObject
        {
            ["estado"] = principal.Estado, ["terminou"] = terminou, ["gerados"] = principal.Gerados,
            ["rodada"] = principal.Rodada, ["ultimo"] = principal.Ultimo.DeepClone(),
            ["log"] = Lista(principal.Log.ToArray()),
        };
        rel["w1"] = new JsonObject { ["estado"] = w1.Estado, ["gerados"] = w1.Gerados, ["devolvidas"] = w1.Devolvidas,
                                     ["log"] = Lista(w1.Log.ToArray()) };
        rel["w2"] = new JsonObject { ["estado"] = w2.Estado, ["gerados"] = w2.Gerados, ["esperou"] = w2Esperou,
                                     ["log"] = Lista(w2.Log.ToArray()) };

        // gráficos: GET /progresso no fim e o resultado.json convertido para o mesmo formato
        var pg = cli.Pedir("GET", "/progresso");
        rel["progresso"] = pg.DeepClone();
        rel["arquivo"] = DadosGraficos.DeResultadoJson(Path.Combine(saida, "resultado.json"));

        File.WriteAllText(relatorio, rel.ToJsonString(ClienteProtocolo.Json));
        return 0;
    }
}
