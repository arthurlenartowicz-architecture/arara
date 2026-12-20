# -*- coding: utf-8 -*-
"""Conferência da 4f3 no Rhino: componentes Clima, Edifício, Entorno, Genes e de análise
(Sol e luz, Térmico) com o campo colorido (4f3b).

No Rhino 8, com o Arara.gha novo carregado (plugin/LEIAME.md), digite:

    _-RunPythonScript "C:\\Users\\PC\\Documents\\Arara\\arara\\plugin\\grasshopper\\conferir_cena.py"

O script fecha o servidor aberto (o próximo sobe com o código novo), monta uma definição nova
e salva em resultados/cena_gh/conferir_cena.gh (fora do git). Nada no seu modelo do Rhino é
criado nem alterado. A definição:
  - "Sala exemplo" (a mesma do otimizar.gh, sala_exemplo.py) + "Praça" (praca_exemplo.py);
    5 sliders (janelas N/L/S/O e rotação);
  - Clima (EPW de dados/epw), Edifício (fachada, vidro, cobertura, piso da sala), Entorno
    (torre = contexto, praça = entorno) e Genes (os 5 sliders);
  - "Sol e luz" (campo radiação) e "Térmico" (campo UTCI na praça), ao vivo, nível rápido;
  - DOIS Otimizar com o mesmo problema: "Otimizar cena" (cena + clima + genes, o jeito novo)
    e "Otimizar rotulos" (entradas por rótulo + genoma + 'epw =' no painel, o jeito antigo).

Roteiro:
  1. Espere as duas análises calcularem (a 1ª vez sobe o servidor, ~20 s): as cores aparecem
     sobre a sala e a praça, com a legenda à esquerda da vista.
  2. Aperte 'avaliar' nos DOIS Otimizar. Depois, no terminal da pasta do projeto:
        .venv\\Scripts\\python.exe ferramentas\\conferir_cena.py
     precisa dizer TUDO CERTO (mesmo genoma e geometria nos dois Otimizar; a sala dos
     componentes = protótipo em Python no nível validação; Σ campo × área = métrica).
  3. Mexa num slider: as métricas e as cores das análises mudam na hora.
  4. (opcional) 'iniciar' no "Otimizar cena": as análises ficam pausadas durante a otimização.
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
CASO = "cena_gh"
SAIDA = os.path.join(_raiz, "resultados", CASO, "conferir_cena.gh")
GUID = {"clima": "cab0fe3f-d865-404d-9f06-863727f31211", "edificio": "23fd1480-a8f4-4354-ba33-e93a19287100",
        "entorno": "e897c79b-8cdd-4ed8-b977-949732f5a115", "genes": "260186e4-696c-4587-8786-dbcb91b8c2b6",
        "sol_luz": "d8fca1db-12d3-492f-bf35-8911d4d95a20", "termico": "8475df9e-873b-4997-b799-f9fcae7abead"}
PROBLEMA = ("max sol_luz.da\nmin sol_luz.ase\n"
            "# sempre verdadeiras: só para as métricas aparecerem no 'avaliar'\n"
            "sol_luz.radiacao_fachada >= 0\nsol_luz.radiacao_cobertura >= 0\nsol_luz.udi >= 0\n"
            "sol_luz.sda >= 0\ntermico.utci_conforto >= 0")
OPCOES = "caso = %s\npopulacao = 24\ngeracoes = 5\nnivel = rapido\nmalha = minima"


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


def epw_padrao():
    pasta = os.path.join(_raiz, "dados", "epw")
    epws = sorted(f for f in os.listdir(pasta) if f.lower().endswith(".epw"))
    if not epws:
        raise RuntimeError("nenhum .epw em dados/epw")
    return os.path.join(pasta, epws[0])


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

    def ent(c):
        return dict((p.NickName, p) for p in c.Params.Input)

    def sai(c):
        return dict((p.NickName, p) for p in c.Params.Output)

    doc = gh.Kernel.GH_Document()
    gh.Instances.DocumentServer.AddDocument(doc)
    gh.Instances.ActiveCanvas.Document = doc
    epw = epw_padrao()

    sala = ghpython(gh, doc, "sala_exemplo.py", "Sala exemplo", f["SALA_IN"], f["SALA_OUT"], 330, 100)
    praca = ghpython(gh, doc, "praca_exemplo.py", "Praça", [], ["entorno"], 330, 300)
    clima = comp_cs(GUID["clima"], "Clima", 620, 20)
    edif = comp_cs(GUID["edificio"], "Edifício", 620, 120)
    ento = comp_cs(GUID["entorno"], "Entorno", 620, 300)
    genes = comp_cs(GUID["genes"], "Genes", 330, 420)
    sol = comp_cs(GUID["sol_luz"], "Sol e luz", 900, 40)
    ter = comp_cs(GUID["termico"], "Térmico", 900, 330)
    o_cena = f["componente_cs"](gh, doc, 1450, 60)
    o_cena.NickName = "Otimizar cena"
    o_rot = f["componente_cs"](gh, doc, 1450, 560)
    o_rot.NickName = "Otimizar rotulos"
    s_in, s_out = ent(sala), sai(sala)

    valores = {"janela_N": 0.4, "janela_L": 0.0, "janela_S": 0.3, "janela_O": 0.0}
    sliders = []
    for k, nome in enumerate(["janela_N", "janela_L", "janela_S", "janela_O"]):
        sliders.append(slider(gh, doc, nome, 0.0, 0.8, 2, valores[nome], 60, 60 + 30 * k))
    sliders.append(slider(gh, doc, "rotacao_graus", -45, 45, 0, 15, 60, 180))
    for s in sliders:
        s_in[s.NickName].AddSource(s)
        ent(genes)["genoma"].AddSource(s)
        ent(o_rot)["genoma"].AddSource(s)

    ent(clima)["epw"].AddSource(painel(gh, doc, epw, "epw", 420, 20, 180, 20))
    for r in ("fachada", "vidro", "cobertura", "piso"):
        ent(edif)[r].AddSource(s_out[r])
    ent(ento)["contexto"].AddSource(s_out["contexto"])
    ent(ento)["entorno"].AddSource(sai(praca)["entorno"])
    painel(gh, doc, "", "local", 620, 450, 260, 40, True).AddSource(sai(clima)["local"])
    painel(gh, doc, "", "parametros", 60, 480, 250, 120, True).AddSource(sai(genes)["parametros"])

    # análises ao vivo (rápido); gravam resultados/cena_gh/analise_<módulo>.json
    for c, metr, y in ((sol, "", 40), (ter, "utci_conforto\ncompacidade\nwwr", 330)):
        e = ent(c)
        for parte in (edif, ento):
            e["cena"].AddSource(sai(parte)["cena"])
        e["clima"].AddSource(sai(clima)["clima"])
        if metr:
            e["metricas"].AddSource(painel(gh, doc, metr, "metricas", 780, y + 200, 100, 60, True))
        e["opcoes"].AddSource(painel(gh, doc, "caso = " + CASO, "opcoes", 780, y + 160, 100, 20))
        painel(gh, doc, "", "valores", 1120, y, 300, 140, True).AddSource(sai(c)["valores"])
        painel(gh, doc, "", "log", 1120, y + 150, 300, 40, True).AddSource(sai(c)["log"])

    # Otimizar novo: cena + clima + genes
    e = ent(o_cena)
    for parte in (edif, ento):
        e["cena"].AddSource(sai(parte)["cena"])
    e["clima"].AddSource(sai(clima)["clima"])
    e["genes"].AddSource(sai(genes)["genes"])
    # Otimizar antigo: entradas por rótulo + genoma + epw no painel
    e2 = ent(o_rot)
    for r in ("fachada", "vidro", "cobertura", "piso", "contexto"):
        e2[r].AddSource(s_out[r])
    e2["entorno"].AddSource(sai(praca)["entorno"])
    for o, caso, extra, y in ((o_cena, CASO, "", 60), (o_rot, "cena_rotulos_gh", "\nepw = " + epw, 560)):
        e = ent(o)
        e["problema"].AddSource(painel(gh, doc, PROBLEMA, "problema", 1250, y, 180, 140, True))
        e["opcoes"].AddSource(painel(gh, doc, (OPCOES % caso) + extra, "opcoes", 1250, y + 150, 180, 90, True))
        for k, nome in enumerate(["iniciar", "parar", "avaliar"]):
            e[nome].AddSource(botao(gh, doc, nome, 1320, y + 260 + 30 * k))
        painel(gh, doc, "", "log", 1700, y, 420, 140, True).AddSource(sai(o)["log"])
        painel(gh, doc, "", "valores", 1700, y + 150, 360, 150, True).AddSource(sai(o)["valores"])
    painel(gh, doc,
           "1) Espere as cores das análises (1a vez ~20 s). 2) 'avaliar' nos DOIS Otimizar e rode "
           "ferramentas\\conferir_cena.py: precisa dar TUDO CERTO. 3) Mexa num slider: valores e cores "
           "mudam na hora. 4) 'iniciar' no Otimizar cena: as análises pausam.",
           "LEIA", 60, 230, 250, 110, True)
    gh.Instances.ActiveCanvas.Refresh()
    if not os.path.isdir(os.path.dirname(SAIDA)):
        os.makedirs(os.path.dirname(SAIDA))
    gh.Kernel.GH_DocumentIO(doc).SaveQuiet(SAIDA)
    print("Definição montada e salva em " + SAIDA)
    print("Espere as análises calcularem e aperte 'avaliar' nos dois Otimizar.")


fechar_servidor()
montar()
