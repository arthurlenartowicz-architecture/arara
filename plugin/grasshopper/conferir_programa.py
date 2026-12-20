# -*- coding: utf-8 -*-
"""Conferência da 4e no Rhino: módulo programa com os componentes Lote, Programa e Ambiente.

No Rhino 8, com o Arara.gha novo carregado (plugin/LEIAME.md), digite:

    _-RunPythonScript "C:\\Users\\PC\\Documents\\Arara\\arara\\plugin\\grasshopper\\conferir_programa.py"

O script fecha o servidor aberto (o próximo sobe com o código novo), monta uma definição nova
e salva em resultados/programa_gh/conferir_programa.gh (fora do git). Nada no seu modelo do
Rhino é criado nem alterado. A definição:
  - "Casa programa" (GhPython, casa_programa.py): casa com sala, cozinha, quarto, banheiro e
    corredor, num lote de 24 × 30 m; sliders largura, divisao, x0, rotacao (= genoma);
  - Ambiente: dá o nome de cada piso (os pisos e os nomes saem da casa, um para um);
  - Lote: a curva do lote (para usar uma curva sua: botão direito em 'curva' → Set one Curve);
  - Programa: usos, áreas-meta e adjacências em painéis, mais o lote;
  - Otimizar: pisos com nome + corredor em 'piso', programa em 'programa', e um problema com
    2 objetivos (atendimento do programa × taxa de ocupação) e recuo ≥ 3 m.

Roteiro:
  1. Aperte 'avaliar' (a 1ª vez sobe o servidor; aperte de novo em ~20 s). Em 'valores'
     aparecem as 10 métricas do programa. Depois, no terminal da pasta do projeto:
        .venv\\Scripts\\python.exe ferramentas\\conferir_programa.py
     confere tudo contra a conta à mão (precisa dizer TUDO CERTO). Mude os sliders,
     aperte 'avaliar' e rode de novo (vale girar a casa: a taxa de ocupação vai pela grade).
  2. Aperte 'iniciar' (ou abra a janela com duplo clique): NSGA-II 32 × 15. No fim, os
     projetos com recuo < 3 m ficam fora da frente; 'Aplicar' leva uma solução aos sliders.
"""
import io
import os
import time

RAIZ_PADRAO = os.environ.get("ARARA_RAIZ") or r"C:\Users\PC\Documents\Arara\arara"
try:
    _pasta = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _pasta = os.path.join(RAIZ_PADRAO, "plugin", "grasshopper")
_raiz = os.path.abspath(os.path.join(_pasta, "..", ".."))
if not os.path.isdir(os.path.join(_raiz, "motor", "arara")):
    _raiz = RAIZ_PADRAO
CASO = "programa_gh"
SAIDA = os.path.join(_raiz, "resultados", CASO, "conferir_programa.gh")
GUID = {"lote": "8d2e4b71-3c5a-4f19-a6e0-91b7c2d45f38", "programa": "4f7a9c20-6e1b-4d83-b5c2-0a3e8f61d7b9",
        "ambiente": "b6c13e58-90d4-4a27-8f6b-2e5d7a0c9143"}
# painéis de lista: uma linha = um item (\r\n como o próprio Grasshopper grava)
USOS = "\r\n".join(["sala", "cozinha", "quarto", "banheiro"])
AREAS = "\r\n".join(["30", "12", "14", "5"])
ADJACENCIAS = "\r\n".join(["sala-cozinha:2", "quarto-banheiro", "sala-quarto"])
PROBLEMA = ("max programa.atendimento_programa\n"
            "min programa.taxa_ocupacao\n"
            "programa.recuo_min >= 3\n"
            "# as linhas abaixo são sempre verdadeiras: só para as métricas aparecerem no 'avaliar'\n"
            "programa.area_construida >= 0\nprograma.ca >= 0\nprograma.altura >= 0\n"
            "programa.desvio_programa >= 0\nprograma.eficiencia_planta >= 0\n"
            "programa.adjacencia >= 0\nprograma.distancia_ponderada >= 0")
OPCOES = "caso = %s\npopulacao = 32\ngeracoes = 15\nnivel = padrao\nmalha = minima" % CASO


def fechar_servidor(porta=8765):
    url = "http://127.0.0.1:%d/encerrar" % porta
    try:
        try:
            from urllib.request import Request, urlopen      # Python 3 (Rhino 8)
        except ImportError:
            from urllib2 import Request, urlopen             # IronPython
        urlopen(Request(url, data=b"{}", headers={"Content-Type": "application/json"}),
                timeout=3).read()
        print("Servidor antigo fechado.")
        time.sleep(1.0)
    except Exception:
        print("Nenhum servidor aberto (ok).")


def montar():
    import Rhino
    import System
    gh_plugin = Rhino.RhinoApp.GetPlugInObject("Grasshopper")
    if gh_plugin is None:
        raise RuntimeError("Grasshopper não encontrado.")
    gh_plugin.ShowEditor()
    import Grasshopper as gh

    # funções do montar_otimizar.py (painel, slider, botão, GhPython, Otimizar C#)
    arq = os.path.join(_pasta, "montar_otimizar.py")
    f = {"__file__": arq, "__name__": "montar_otimizar", "_SO_FUNCOES": True}
    exec(compile(io.open(arq, encoding="utf-8").read().replace("# -*- coding: utf-8 -*-", ""), arq, "exec"), f)
    painel, slider, botao, ghpython = f["painel"], f["slider"], f["botao"], f["ghpython"]

    def comp_cs(guid, apelido, x, y):
        c = gh.Instances.ComponentServer.EmitObject(System.Guid(guid))
        if c is None:
            raise RuntimeError("Componente %s não encontrado: recompile e carregue o Arara.gha novo "
                               "(plugin/LEIAME.md) e reinicie o Rhino." % apelido)
        f["colocar"](doc, c, x, y)
        c.NickName = apelido
        return c

    def lista(texto, apelido, x, y, altura):
        p = painel(gh, doc, texto, apelido, x, y, 140, altura, False)   # uma linha = um item
        return p

    doc = gh.Kernel.GH_Document()
    gh.Instances.DocumentServer.AddDocument(doc)
    gh.Instances.ActiveCanvas.Document = doc

    entradas = [(n, "item", n) for n in ("largura", "divisao", "x0", "rotacao")]
    saidas = ["fachada", "vidro", "cobertura", "pisos", "nomes", "circulacao", "lote"]
    casa = ghpython(gh, doc, "casa_programa.py", "Casa programa", entradas, saidas, 330, 100)
    amb = comp_cs(GUID["ambiente"], "Ambiente", 620, 60)
    lote = comp_cs(GUID["lote"], "Lote", 620, 300)
    prog = comp_cs(GUID["programa"], "Programa", 820, 330)
    otim = f["componente_cs"](gh, doc, 1100, 120)
    c_in = dict((p.NickName, p) for p in casa.Params.Input)
    c_out = dict((p.NickName, p) for p in casa.Params.Output)
    o_in = dict((p.NickName, p) for p in otim.Params.Input)
    o_out = dict((p.NickName, p) for p in otim.Params.Output)

    for k, (nome, a, b, casas, v) in enumerate([("largura", 8, 14, 1, 10), ("divisao", 0.3, 0.7, 2, 0.55),
                                                 ("x0", 1, 10, 1, 4), ("rotacao", -20, 20, 0, 0)]):
        s = slider(gh, doc, nome, a, b, casas, v, 60, 60 + 30 * k)
        c_in[nome].AddSource(s)
        o_in["genoma"].AddSource(s)
    for r in ("fachada", "vidro", "cobertura"):
        o_in[r].AddSource(c_out[r])
    amb.Params.Input[0].AddSource(c_out["pisos"])
    amb.Params.Input[1].AddSource(c_out["nomes"])
    o_in["piso"].AddSource(amb.Params.Output[0])
    o_in["piso"].AddSource(c_out["circulacao"])
    lote.Params.Input[0].AddSource(c_out["lote"])
    p_in = dict((p.NickName, p) for p in prog.Params.Input)
    p_in["lote"].AddSource(lote.Params.Output[0])
    p_in["usos"].AddSource(lista(USOS, "usos", 620, 420, 80))
    p_in["areas"].AddSource(lista(AREAS, "areas (m²)", 620, 510, 80))
    p_in["adjacencias"].AddSource(lista(ADJACENCIAS, "adjacencias", 620, 600, 60))
    o_in["programa"].AddSource(prog.Params.Output[0])
    painel(gh, doc, "", "resumo", 1000, 520, 300, 40, True).AddSource(prog.Params.Output[1])
    painel(gh, doc, "", "area do lote (m²)", 820, 260, 120, 20).AddSource(lote.Params.Output[1])

    o_in["problema"].AddSource(painel(gh, doc, PROBLEMA, "problema", 820, 40, 260, 200, True))
    o_in["opcoes"].AddSource(painel(gh, doc, OPCOES, "opcoes", 900, 620, 180, 80, True))
    for k, nome in enumerate(["iniciar", "parar", "avaliar"]):
        o_in[nome].AddSource(botao(gh, doc, nome, 960, 720 + 30 * k))
    painel(gh, doc, "", "log", 1400, 60, 460, 160, True).AddSource(o_out["log"])
    painel(gh, doc, "", "progresso", 1400, 230, 200, 20).AddSource(o_out["progresso"])
    painel(gh, doc, "", "valores", 1400, 260, 360, 200, True).AddSource(o_out["valores"])
    painel(gh, doc,
           "1) 'avaliar' (2x na 1a vez) e rode ferramentas\\conferir_programa.py: precisa dar TUDO CERTO. "
           "2) 'iniciar': atendimento x taxa de ocupacao, recuo >= 3 m. Duplo clique no Otimizar = "
           "graficos. Para usar uma curva sua no lote: botao direito em 'curva' do Lote -> Set one Curve.",
           "LEIA", 60, 220, 360, 90, True)
    gh.Instances.ActiveCanvas.Refresh()
    if not os.path.isdir(os.path.dirname(SAIDA)):
        os.makedirs(os.path.dirname(SAIDA))
    gh.Kernel.GH_DocumentIO(doc).SaveQuiet(SAIDA)
    print("Definição montada e salva em " + SAIDA)
    print("Agora aperte 'avaliar' no Otimizar (duas vezes na primeira: o servidor precisa subir).")


fechar_servidor()
montar()
