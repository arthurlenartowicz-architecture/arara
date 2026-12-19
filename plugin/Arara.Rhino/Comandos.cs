// Comandos do painel (4f4). Os botões da página chamam os de rótulo e ambiente (assim o Ctrl+Z desfaz
// a marcação como qualquer comando); os outros servem para os scripts de conferência.
// Todos só mudam UserText (rótulos) ou a configuração do painel: nunca a geometria.
using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json.Nodes;
using Arara.Cliente;
using Rhino;
using Rhino.Commands;
using Rhino.DocObjects;
using Rhino.Input;
using Rhino.Input.Custom;

namespace Arara.Plugin
{
    [System.Runtime.InteropServices.Guid("2f9b6d14-8a3e-4c71-b5d0-6e1f9a2c7b84")]
    public class ComandoArara : Command
    {
        public override string EnglishName => "Arara";
        protected override Result RunCommand(RhinoDoc doc, RunMode mode)
        {
            Rhino.UI.Panels.OpenPanel(PainelArara.Id);
            return Result.Success;
        }
    }

    static class Pegar
    {
        /// <summary>Texto do 1º prompt (aceita vazio); null se cancelou.</summary>
        public static string? Texto(string prompt, string padrao = "")
        {
            var g = new GetString();
            g.SetCommandPrompt(prompt);
            g.AcceptNothing(true);
            if (padrao != "") g.SetDefaultString(padrao);
            var r = g.Get();
            if (r == GetResult.Nothing) return padrao;
            return r == GetResult.String ? g.StringResult().Trim().Trim('"') : null;
        }

        public static RhinoObject[]? Objetos(string prompt)
        {
            var go = new GetObject();
            go.SetCommandPrompt(prompt);
            go.EnablePreSelect(true, true);
            go.GroupSelect = true;
            go.SubObjectSelect = false;
            go.DeselectAllBeforePostSelect = false;
            if (go.GetMultiple(1, 0) != GetResult.Object) return null;
            return go.Objects().Select(o => o.Object()).Where(o => o != null).ToArray();
        }
    }

    [System.Runtime.InteropServices.Guid("b81c3f57-2e6a-4d09-8f43-1a7d5c9e0b26")]
    public class ComandoRotulo : Command
    {
        public override string EnglishName => "AraraRotulo";
        protected override Result RunCommand(RhinoDoc doc, RunMode mode)
        {
            var rot = Pegar.Texto("Rótulo (" + string.Join(", ", Etiquetas.Todos) + "; nenhum = tirar)", "fachada");
            if (rot == null) return Result.Cancel;
            rot = rot.ToLowerInvariant().Replace("automático", "automatico");
            if (rot != "nenhum" && !Etiquetas.Valido(rot))
            {
                RhinoApp.WriteLine("Arara: rótulo desconhecido '{0}'.", rot);
                return Result.Failure;
            }
            var objs = Pegar.Objetos(rot == "nenhum" ? "Objetos para tirar o rótulo" : "Objetos para marcar como " + rot);
            if (objs == null) return Result.Cancel;
            var aceitos = rot == "nenhum" ? objs : objs.Where(o => LeitorCena.Aceita(o, rot)).ToArray();
            int recusados = objs.Length - aceitos.Length;
            int n = LeitorCena.Etiquetar(doc, aceitos, Etiquetas.Rotulo, rot == "nenhum" ? null : rot);
            RhinoApp.WriteLine("Arara: {0} objeto(s) {1}{2}. A geometria não foi alterada.", n,
                               rot == "nenhum" ? "sem rótulo" : "marcado(s) como " + rot,
                               recusados > 0 ? $" ({recusados} recusado(s): '{rot}' pede {Etiquetas.Tipo(rot)})" : "");
            EstadoPainel.Atual?.LerCena();
            return Result.Success;
        }
    }

    [System.Runtime.InteropServices.Guid("4d6a8e20-73b1-4f5c-9e82-c0a5b3f1d697")]
    public class ComandoAmbiente : Command
    {
        public override string EnglishName => "AraraAmbiente";
        protected override Result RunCommand(RhinoDoc doc, RunMode mode)
        {
            var uso = Pegar.Texto("Uso do piso (sala, cozinha…; nenhum = tirar)");
            if (uso == null) return Result.Cancel;
            bool tirar = uso == "" || uso.ToLowerInvariant() == "nenhum";
            var objs = Pegar.Objetos(tirar ? "Pisos para tirar o uso" : "Pisos do uso " + uso);
            if (objs == null) return Result.Cancel;
            var aceitos = objs.Where(o => LeitorCena.Aceita(o, "piso")).ToArray();
            int n = LeitorCena.Etiquetar(doc, aceitos, Etiquetas.Ambiente, tirar ? null : uso);
            RhinoApp.WriteLine("Arara: {0} piso(s) {1}.", n, tirar ? "sem uso" : "com o uso " + uso);
            EstadoPainel.Atual?.LerCena();
            return Result.Success;
        }
    }

    /// <summary>4g6: construção da biblioteca só nos objetos escolhidos (fachada ou cobertura; objeto "automático" =
    /// nas faces daquele tipo). Só a etiqueta muda; Ctrl+Z desfaz. O servidor confere o id e o tipo ao calcular.</summary>
    [System.Runtime.InteropServices.Guid("5c2e7a91-8d43-4b6f-a1e0-3f9b6d2c8e57")]
    public class ComandoConstrucao : Command
    {
        public override string EnglishName => "AraraConstrucao";
        protected override Result RunCommand(RhinoDoc doc, RunMode mode)
        {
            var el = Pegar.Texto("Elemento (" + string.Join(", ", Biblioteca.PorObjeto) + ")", "parede");
            if (el == null) return Result.Cancel;
            el = el.ToLowerInvariant();
            if (!Biblioteca.PorObjeto.Contains(el))
            {
                RhinoApp.WriteLine("Arara: por objeto só {0} (pisos e vidro: na aba Materiais, para o edifício todo).",
                                   string.Join(" e ", Biblioteca.PorObjeto));
                return Result.Failure;
            }
            var id = Pegar.Texto("Construção (id da biblioteca; nenhum = tirar)");
            if (id == null) return Result.Cancel;
            bool tirar = id == "" || id.ToLowerInvariant() == "nenhum";
            var objs = Pegar.Objetos(tirar ? "Objetos para tirar a construção" : "Objetos com a construção " + id);
            if (objs == null) return Result.Cancel;
            var aceitos = objs.Where(o => LeitorCena.Aceita(o, "fachada")).ToArray();
            int n = LeitorCena.Etiquetar(doc, aceitos, Etiquetas.Construcao(el), tirar ? null : id);
            var rot = Biblioteca.RotuloDe(el);
            int fora = aceitos.Count(o => { var r = LeitorCena.Ler(o.Attributes, Etiquetas.Rotulo); return r != rot && r != "automatico"; });
            RhinoApp.WriteLine("Arara: {0} objeto(s) {1}.{2} A geometria não foi alterada.", n,
                               tirar ? "sem construção de " + el : "com " + id,
                               !tirar && fora > 0 ? $" {fora} não é(são) '{rot}' nem 'automatico': a construção só vale nas faces de {rot}." : "");
            EstadoPainel.Atual?.LerCena();
            return Result.Success;
        }
    }

    /// <summary>4g6: acabamento (pele) nos objetos escolhidos. Hoje só o chão do entorno usa (UTCI, 4g4).</summary>
    [System.Runtime.InteropServices.Guid("a7d4f2c8-1e65-4b93-9c0a-6e8b3d5f1a24")]
    public class ComandoAcabamento : Command
    {
        public override string EnglishName => "AraraAcabamento";
        protected override Result RunCommand(RhinoDoc doc, RunMode mode)
        {
            var id = Pegar.Texto("Acabamento (id da biblioteca: grama, asfalto_envelhecido…; nenhum = tirar)");
            if (id == null) return Result.Cancel;
            bool tirar = id == "" || id.ToLowerInvariant() == "nenhum";
            var objs = Pegar.Objetos(tirar ? "Objetos para tirar o acabamento" : "Objetos com o acabamento " + id);
            if (objs == null) return Result.Cancel;
            var aceitos = objs.Where(o => LeitorCena.Aceita(o, "entorno")).ToArray();
            int n = LeitorCena.Etiquetar(doc, aceitos, Etiquetas.Acabamento, tirar ? null : id);
            RhinoApp.WriteLine("Arara: {0} objeto(s) {1}. A geometria não foi alterada.", n, tirar ? "sem acabamento" : "com " + id);
            EstadoPainel.Atual?.LerCena();
            return Result.Success;
        }
    }

    [System.Runtime.InteropServices.Guid("9e3f1c75-b46d-4a28-8c19-5f0e7a2d6b43")]
    public class ComandoCalcular : Command
    {
        public override string EnglishName => "AraraCalcular";
        protected override Result RunCommand(RhinoDoc doc, RunMode mode)
        {
            var mod = Pegar.Texto("Módulo (" + string.Join(", ", ConfigPainel.Modulos) + ")", "sol_luz");
            if (mod == null) return Result.Cancel;
            if (!ConfigPainel.Modulos.Contains(mod)) { RhinoApp.WriteLine("Arara: módulo desconhecido '{0}'.", mod); return Result.Failure; }
            var est = EstadoPainel.Atual;
            if (est == null) return Result.Failure;
            var r = est.CalcularAgora(mod);
            if (r.Erro != null) { RhinoApp.WriteLine("Arara: erro em {0}: {1}", mod, r.Erro); return Result.Failure; }
            foreach (var l in Analise.Valores(r.Resposta!, Calculo.CatalogoEmCache)) RhinoApp.WriteLine("  " + l);
            RhinoApp.WriteLine("Arara: {0} calculado em {1:0.00} s{2}.", mod, r.Tempo, r.Caso != null ? " (gravado em resultados/" + r.Caso + ")" : "");
            return Result.Success;
        }
    }

    [System.Runtime.InteropServices.Guid("c5a07b38-1f92-4e6d-a3b4-8d2e6f0c9a15")]
    public class ComandoAjuste : Command
    {
        public override string EnglishName => "AraraAjuste";
        protected override Result RunCommand(RhinoDoc doc, RunMode mode)
        {
            var secao = Pegar.Texto("Seção (cena, geral, materiais, sol_luz, termico, vento, carbono_custo, programa, estrutura)");
            var chave = secao == null ? null : Pegar.Texto("Chave");
            var valor = chave == null ? null : Pegar.Texto("Valor (JSON ou texto; vazio = apagar)");
            if (secao == null || chave == null || valor == null || secao == "" || chave == "") return Result.Cancel;
            var est = EstadoPainel.Atual;
            if (est == null) return Result.Failure;
            JsonNode? v = null;
            // lista sem espaços na linha de comando: "a,b,c" → ["a", "b", "c"]
            if (valor.Contains(',') && !valor.StartsWith("[") && !valor.StartsWith("{"))
                v = new JsonArray(valor.Split(',').Select(x => (JsonNode)x.Trim()).ToArray());
            else if (valor != "") { try { v = JsonNode.Parse(valor); } catch { v = JsonValue.Create(valor); } }
            // 4g6: "construcoes.parede" = uma chave dentro de um objeto da seção (ex.: materiais construcoes.parede <id>)
            if (chave.Contains('.'))
            {
                var k = chave.Split(new[] { '.' }, 2);
                var obj = est.Config.Secao(secao)[k[0]] is JsonObject o0 ? (JsonObject)o0.DeepClone() : new JsonObject();
                if (v == null) obj.Remove(k[1]); else obj[k[1]] = v;
                chave = k[0];
                v = obj;
            }
            est.Receber(new JsonObject { ["tipo"] = "config", ["modulo"] = secao, ["chave"] = chave, ["valor"] = v }.ToJsonString());
            est.LerCena();
            est.EnviarTudo();
            RhinoApp.WriteLine("Arara: {0}.{1} = {2}", secao, chave, v?.ToJsonString() ?? "(apagado)");
            return Result.Success;
        }
    }

    /// <summary>Grava a cena lida pelas etiquetas (objetos, resumo e a geometria como vai ao servidor) em
    /// resultados/&lt;caso&gt;/&lt;arquivo&gt;.json, para conferir que esconder/trancar layers não muda nada.</summary>
    [System.Runtime.InteropServices.Guid("e2d84a61-9c57-4b3f-a06e-3b7f1d5c8e92")]
    public class ComandoCena : Command
    {
        public override string EnglishName => "AraraCena";
        protected override Result RunCommand(RhinoDoc doc, RunMode mode)
        {
            var caso = Pegar.Texto("Caso", "painel");
            var nome = caso == null ? null : Pegar.Texto("Arquivo", "cena_painel");
            if (caso == null || nome == null) return Result.Cancel;
            var est = EstadoPainel.Atual;
            if (est == null) return Result.Failure;
            var cena = LeitorCena.Ler(doc);
            var op = est.Config.Opcoes("sol_luz");
            var e = cena.Entradas.ToDictionary(kv => kv.Key, kv => kv.Value.ToList());
            var mp = Geometria.Parametros(op.Texto("malha", "minima"));
            var d = new JsonObject
            {
                ["objetos"] = new JsonArray(cena.Objetos.Select(x => (JsonNode)new JsonObject { ["id"] = x.id.ToString(), ["rotulo"] = x.rotulo }).ToArray()),
                ["resumo"] = new JsonObject(cena.Resumo.Select(kv => new System.Collections.Generic.KeyValuePair<string, JsonNode?>(
                    kv.Key, new JsonObject { ["n"] = kv.Value.n, ["area"] = kv.Value.area }))),
                ["projeto"] = Geometria.Malhas(e, Geometria.Projeto, mp),
                ["fixas"] = Geometria.Malhas(e, Geometria.Fixos, mp),
                ["lote"] = cena.LoteJson(),
                ["ambientes"] = new JsonArray(cena.Ambientes.Select(a => (JsonNode)a.Nome).ToArray()),
                ["escala"] = Unidades.ParaMetro(doc),
            };
            string pasta = Path.Combine(Calculo.Raiz(doc, op), "resultados", caso);
            Directory.CreateDirectory(pasta);
            string arq = Path.Combine(pasta, nome + ".json");
            File.WriteAllText(arq, d.ToJsonString(), new UTF8Encoding(false));
            RhinoApp.WriteLine("Arara: cena com {0} objeto(s) gravada em {1}", cena.Objetos.Count, arq);
            return Result.Success;
        }
    }

    /// <summary>4f5, modo nativo do painel para scripts: modo, gerador, config (arquivo JSON), pedido (grava o
    /// /iniciar em resultados/nativo/pedido_painel.json), iniciar (espera o fim), mostrar/criar &lt;i&gt; (solução i,
    /// a partir de 0, do resultados/nativo/resultado.json) e limpar.</summary>
    [System.Runtime.InteropServices.Guid("8c3d5f19-6a2e-4b70-b1d4-e97a20c6f53b")]
    public class ComandoNativo : Command
    {
        public override string EnglishName => "AraraNativo";
        protected override Result RunCommand(RhinoDoc doc, RunMode mode)
        {
            var acao = Pegar.Texto("Ação (modo, gerador, config, pedido, iniciar, mostrar, criar, limpar)", "pedido");
            if (acao == null) return Result.Cancel;
            acao = acao.ToLowerInvariant();
            string? arg = acao is "modo" or "gerador" or "config" or "mostrar" or "criar" ? Pegar.Texto("Valor") : "";
            if (arg == null) return Result.Cancel;
            var est = EstadoPainel.Atual;
            if (est == null) return Result.Failure;
            var n = est.Nativo;
            string pasta = Path.Combine(Calculo.Raiz(doc, est.Config.Opcoes("sol_luz")), "resultados", HospedeiroNativo.Caso);
            try
            {
                switch (acao)
                {
                    case "modo":
                        est.Receber(new JsonObject { ["tipo"] = "config", ["modulo"] = "otimizacao", ["chave"] = "modo_painel", ["valor"] = arg }.ToJsonString());
                        break;
                    case "gerador":
                        if (!Arara.Cliente.Nativo.Ativo(arg)) throw new ArgumentException("gerador: predio ou trelica");
                        n.Config.Gerador = arg; n.ConfigMudou();
                        break;
                    case "config":      // JSON da Configuracao (objetivos, populacao…, "nativo": tabela); mescla
                        var novo = JsonNode.Parse(File.ReadAllText(arg)) as JsonObject ?? throw new ArgumentException("JSON inválido");
                        var d = n.Config.ParaJson();
                        foreach (var kv in novo) d[kv.Key] = kv.Value?.DeepClone();
                        var c = Configuracao.DeJson(d);
                        n.Config.Objetivos = c.Objetivos; n.Config.Restricoes = c.Restricoes; n.Config.Nivel = c.Nivel;
                        n.Config.Populacao = c.Populacao; n.Config.Geracoes = c.Geracoes; n.Config.Algoritmo = c.Algoritmo;
                        n.Config.Semente = c.Semente; n.Config.Nativo = c.Nativo;
                        if (Arara.Cliente.Nativo.Ativo(c.Gerador)) n.Config.Gerador = c.Gerador;
                        n.ConfigMudou();
                        break;
                    case "pedido":
                        est.LerCena();
                        if (HospedeiroNativo.Catalogo == null)
                        {
                            using var cli = new ClienteProtocolo(est.Porta);
                            Servidor.Garantir(cli, Calculo.Raiz(doc, est.Config.Opcoes("sol_luz")), est.Porta);
                            HospedeiroNativo.Catalogo = cli.Geradores();
                        }
                        Directory.CreateDirectory(pasta);
                        File.WriteAllText(Path.Combine(pasta, "pedido_painel.json"), n.Pedido().ToJsonString(), new UTF8Encoding(false));
                        RhinoApp.WriteLine("Arara: pedido do modo nativo gravado em " + Path.Combine(pasta, "pedido_painel.json"));
                        break;
                    case "iniciar":
                        est.LerCena();
                        est.LimparSolucao();
                        var sw = System.Diagnostics.Stopwatch.StartNew();
                        var r = n.IniciarAgora(t => RhinoApp.WriteLine("  " + t));
                        RhinoApp.WriteLine(string.Format("Arara: nativo {0} em {1:0.00} s no Rhino ({2} s no servidor, {3} avaliações).",
                                           J.Texto(r["estado"]), sw.Elapsed.TotalSeconds, J.Texto(r["tempo_total_s"]), J.Texto(r["avaliacoes"])));
                        Directory.CreateDirectory(pasta);
                        r["tempo_rhino_s"] = sw.Elapsed.TotalSeconds;
                        File.WriteAllText(Path.Combine(pasta, "estado_painel.json"), r.ToJsonString(), new UTF8Encoding(false));
                        if (J.Texto(r["estado"]) != "fim") return Result.Failure;
                        break;
                    case "mostrar":
                    case "criar":
                        int i = int.Parse(arg);
                        var res = JsonNode.Parse(File.ReadAllText(Path.Combine(pasta, "resultado.json")));
                        var par = res?["solucoes"]?[i]?["parametros"] as JsonObject ?? throw new ArgumentException("solução " + i + " não existe");
                        if (acao == "mostrar") est.MostrarSolucaoAgora((JsonObject)par.DeepClone());
                        else est.CriarSolucao((JsonObject)par.DeepClone(), i + 1);
                        break;
                    case "limpar": est.LimparSolucao(); break;
                    default: RhinoApp.WriteLine("Arara: ação desconhecida '{0}'.", acao); return Result.Failure;
                }
            }
            catch (Exception ex)
            {
                RhinoApp.WriteLine("Arara: erro em {0}: {1}", acao, ex.Message);
                return Result.Failure;
            }
            est.EnviarTudo();
            return Result.Success;
        }
    }

    [System.Runtime.InteropServices.Guid("6b1e9d42-0c8a-4f73-9d25-a4f3e7b0c168")]
    public class ComandoLimpar : Command
    {
        public override string EnglishName => "AraraLimpar";
        protected override Result RunCommand(RhinoDoc doc, RunMode mode)
        {
            EstadoPainel.Atual?.Limpar();
            return Result.Success;
        }
    }
}
