# -*- coding: utf-8 -*-
"""Conferência da 5a5 no Rhino: o vento pelo painel (aba Vento) e pelo componente Vento do Grasshopper.

Pré-requisitos: Arara.Rhino.rhp e Arara.gha novos (compilados depois da 5a5). Abra um ARQUIVO NOVO
(metros) e digite:

    _-RunPythonScript "C:\\Users\\PC\\Documents\\Arara\\arara\\plugin\\grasshopper\\conferir_vento.py"

Usa a mesma geometria de teste da 4f4 (conferir_painel.py: sala 6 x 8 x 3 m com janelas N e S, torre de
contexto e praça de entorno) e:
  1. hash de TODOS os objetos (vértices, CRC e atributos, sem o UserText);
  2. marca os rótulos e ajusta a aba Vento: rápido, terreno campo, 4 direções;
  3. calcula o vento pelo painel (-_AraraCalcular vento; leva alguns minutos; grava
     resultados/vento/painel_vento.json), limpa a vista e confere o hash;
  4. monta uma definição do Grasshopper com Clima, Edifício e Entorno REFERENCIANDO os mesmos objetos e o
     componente Vento com as mesmas opções e ao_vivo ligado (grava resultados/vento/analise_vento.json).

Depois que o componente Vento terminar (as cores aparecem; alguns minutos), no terminal:
    .venv\\Scripts\\python.exe ferramentas\\conferir_vento.py
precisa dizer TUDO CERTO (se o Vento ficar cinza sem "calculando…", aperte F5 no Grasshopper). Ele também refaz o pedido do painel no Python, direto (mais alguns minutos).
"""
import io
import json
import os

import Rhino
import scriptcontext as sc
import System

RAIZ_PADRAO = os.environ.get("ARARA_RAIZ") or r"C:\Users\PC\Documents\Arara\arara"
try:
    _pasta = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _pasta = os.path.join(RAIZ_PADRAO, "plugin", "grasshopper")

# funções da conferência do painel (geometria, hash, comandos), sem rodar o roteiro dela
_arq = os.path.join(_pasta, "conferir_painel.py")
_fonte = io.open(_arq, encoding="utf-8").read().replace("# -*- coding: utf-8 -*-", "")
_fonte = _fonte[:_fonte.rindex("\nfechar_servidor()")]
C = {"__file__": _arq, "__name__": "conferir_painel_funcoes"}
exec(compile(_fonte, _arq, "exec"), C)
CASO = "vento"
PASTA = os.path.join(C["_raiz"], "resultados", CASO)
C["CASO"], C["PASTA"] = CASO, PASTA
GUID_VENTO = "5f0c2a8e-7b1d-4c39-9e64-2d8a1b7c3e50"
OPCOES = ["terreno = campo", "setores = 4"]
doc = sc.doc


def conferir_rhino():
    rel = {"etapas": {}}
    ids = C["criar"]()
    h0 = C["hashes"]()
    for r in ("fachada", "vidro", "cobertura", "piso", "contexto", "entorno"):
        C["rotular"](ids[r], r)
    C["ajuste_texto"]("cena", "epw", C["epw_padrao"]())
    C["ajuste_texto"]("geral", "caso", CASO)
    C["ajuste_texto"]("vento", "nivel", "rapido")
    C["ajuste_texto"]("vento", "terreno", "campo")
    C["ajuste_texto"]("vento", "setores", "4")
    rel["etapas"]["marcar"] = C["hashes"]() == h0
    print("Calculando o vento pelo painel (alguns minutos)...")
    C["comando"]("-_AraraCalcular vento")
    rel["etapas"]["calcular"] = C["hashes"]() == h0
    C["comando"]("-_AraraLimpar")
    rel["etapas"]["limpar"] = C["hashes"]() == h0
    rel["diferentes"] = [k for k, v in C["hashes"]().items() if h0.get(k) != v]
    rel["ids"] = dict((r, [str(i) for i in l]) for r, l in ids.items())
    if not os.path.isdir(PASTA):
        os.makedirs(PASTA)
    with io.open(os.path.join(PASTA, "conferir_vento_rhino.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(rel, ensure_ascii=True, indent=1))
    print("Rhino: " + json.dumps(rel["etapas"]))
    return ids


def montar_gh(ids):
    gh_plugin = Rhino.RhinoApp.GetPlugInObject("Grasshopper")
    if gh_plugin is None:
        raise RuntimeError("Grasshopper não encontrado.")
    gh_plugin.ShowEditor()
    import Grasshopper as gh
    arq = os.path.join(_pasta, "montar_otimizar.py")
    f = {"__file__": arq, "__name__": "montar_otimizar", "_SO_FUNCOES": True}
    exec(compile(io.open(arq, encoding="utf-8").read().replace("# -*- coding: utf-8 -*-", ""), arq, "exec"), f)
    painel = f["painel"]
    gdoc = gh.Kernel.GH_Document()
    gh.Instances.DocumentServer.AddDocument(gdoc)
    gh.Instances.ActiveCanvas.Document = gdoc
    G = C["GUID"]

    def comp_cs(guid, apelido, x, y):
        c = gh.Instances.ComponentServer.EmitObject(System.Guid(guid))
        if c is None:
            raise RuntimeError("Componente %s não encontrado: carregue o Arara.gha novo." % apelido)
        f["colocar"](gdoc, c, x, y)
        c.NickName = apelido
        return c

    def ent(c):
        return dict((p.NickName, p) for p in c.Params.Input)

    def sai(c):
        return dict((p.NickName, p) for p in c.Params.Output)

    s = Rhino.DocObjects.ObjectEnumeratorSettings()
    s.HiddenObjects = True
    s.LockedObjects = True
    ordem = [str(o.Id) for o in doc.Objects.GetObjectList(s)]

    def referencias(nome, lista, x, y):
        p = gh.Kernel.Parameters.Param_Brep()
        p.NickName = nome
        for i in sorted(lista, key=lambda g: ordem.index(str(g))):
            goo = gh.Kernel.Types.GH_Brep(i)
            goo.LoadGeometry(doc)
            p.PersistentData.Append(goo)
        f["colocar"](gdoc, p, x, y)
        return p

    clima = comp_cs(G["clima"], "Clima", 420, 20)
    edif = comp_cs(G["edificio"], "Edifício", 420, 140)
    ento = comp_cs(G["entorno"], "Entorno", 420, 360)
    ent(clima)["epw"].AddSource(painel(gh, gdoc, C["epw_padrao"](), "epw", 200, 20, 180, 20))
    for k, r in enumerate(("fachada", "vidro", "cobertura", "piso")):
        ent(edif)[r].AddSource(referencias(r, ids[r], 200, 140 + 45 * k))
    for k, r in enumerate(("contexto", "entorno")):
        ent(ento)[r].AddSource(referencias(r, ids[r], 200, 360 + 45 * k))
    v = comp_cs(GUID_VENTO, "Vento", 700, 120)
    e = ent(v)
    for parte in (edif, ento):
        e["cena"].AddSource(sai(parte)["cena"])
    e["clima"].AddSource(sai(clima)["clima"])
    e["opcoes"].AddSource(painel(gh, gdoc, "\n".join(["caso = " + CASO] + OPCOES), "opcoes", 560, 300, 120, 50))
    e["ao_vivo"].PersistentData.Clear()
    e["ao_vivo"].PersistentData.Append(gh.Kernel.Types.GH_Boolean(True))
    painel(gh, gdoc, "", "valores", 920, 120, 300, 160, True).AddSource(sai(v)["valores"])
    painel(gh, gdoc, "Espere as cores do Vento (minutos) e rode ferramentas\\conferir_vento.py (TUDO CERTO).",
           "LEIA", 20, 240, 160, 90, True)
    # sem isto o Vento fica cinza e não pede nada: ao_vivo foi ligado por fora, depois de o componente
    # existir, e nada pede uma solução nova (na 1ª conferência foi preciso apertar F5)
    gdoc.NewSolution(True)
    gh.Instances.ActiveCanvas.Refresh()
    saida = os.path.join(PASTA, "conferir_vento.gh")
    gh.Kernel.GH_DocumentIO(gdoc).SaveQuiet(saida)
    print("Definição salva em " + saida + ". Espere o Vento e rode ferramentas\\conferir_vento.py.")


C["fechar_servidor"]()
_ids = conferir_rhino()
montar_gh(_ids)
