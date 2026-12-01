# -*- coding: utf-8 -*-
"""Conferência da 4f4 no Rhino: o painel Otimiza (.rhp) com a cena por etiquetas.

Pré-requisitos (rhino/plugin/LEIAME.md, seção 4f4): Otimiza.Rhino.rhp instalado (arraste o .rhp para
o Rhino uma vez) e o Otimiza.gha novo. Abra um ARQUIVO NOVO (metros) e digite:

    _-RunPythonScript "C:\\Users\\PC\\Documents\\plugin-otimizacao\\rhino\\grasshopper\\conferir_painel.py"

O script só cria geometria de teste dele (layer "Otimiza conferencia": sala 6 x 8 x 3 m com janelas
N e S, torre de contexto, praça de entorno e uma caixa para o rótulo automático) e faz, com os
comandos do painel:
  1. hash de TODOS os objetos do documento (vértices, CRC da geometria e atributos, fora o UserText);
  2. marca os rótulos (-_OtimizaRotulo) e confere o hash (só o UserText pode mudar);
  3. remarca o piso como 'interno' e volta para 'piso' (o Ctrl+Z não dá para testar aqui: comandos
     chamados dentro de um script entram no desfazer do próprio script; confira à mão no painel);
  4. grava a cena (-_OtimizaCena), esconde a layer do contexto, tranca a da sala, esconde um
     objeto e desliga a layer do entorno, grava de novo, e restaura tudo (as duas cenas devem ser
     iguais; o hash também);
  5. rótulo automático numa caixa fechada (fachada/cobertura/piso pela normal), grava, tira o rótulo;
  6. calcula Sol e luz e Térmico pelo painel (-_OtimizaCalcular; grava resultados/painel/painel_*.json),
     limpa a vista (-_OtimizaLimpar) e confere o hash;
  7. monta uma definição do Grasshopper com Clima, Edifício e Entorno REFERENCIANDO os mesmos objetos
     e as análises Sol e luz e Térmico da 4f3 (gravam resultados/painel/analise_*.json).

Depois que as duas análises do Grasshopper calcularem (as cores aparecem), no terminal:
    .venv\\Scripts\\python.exe scripts\\conferir_painel.py
precisa dizer TUDO CERTO. Por fim, abra o painel (comando Otimiza) e confira à mão: marcar, Ctrl+Z,
esconder layers, Calcular e a legenda.
"""
import io
import json
import os
import time

import Rhino
import Rhino.Geometry as rg
import rhinoscriptsyntax as rs
import scriptcontext as sc
import System

RAIZ_PADRAO = r"C:\Users\PC\Documents\plugin-otimizacao"
try:
    _pasta = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _pasta = os.path.join(RAIZ_PADRAO, "rhino", "grasshopper")
_raiz = os.path.abspath(os.path.join(_pasta, "..", ".."))
if not os.path.isfile(os.path.join(_raiz, "CLAUDE.md")):
    _raiz = RAIZ_PADRAO
CASO = "painel"
PASTA = os.path.join(_raiz, "resultados", CASO)
GUID = {"clima": "cab0fe3f-d865-404d-9f06-863727f31211", "edificio": "23fd1480-a8f4-4354-ba33-e93a19287100",
        "entorno": "e897c79b-8cdd-4ed8-b977-949732f5a115",
        "sol_luz": "d8fca1db-12d3-492f-bf35-8911d4d95a20", "termico": "8475df9e-873b-4997-b799-f9fcae7abead"}
MET_TERMICO = ["termico.utci_conforto", "termico.compacidade", "termico.wwr"]
CAIXA_AUTO = (20.0, 0.0, 0.0, 5.0, 4.0, 6.0)     # x0, y0, z0, largura, profundidade, altura (m)
doc = sc.doc
K = 1.0 / Rhino.RhinoMath.UnitScale(doc.ModelUnitSystem, Rhino.UnitSystem.Meters)   # metro → modelo
TOL = doc.ModelAbsoluteTolerance


def fechar_servidor(porta=8765):
    try:
        try:
            from urllib.request import Request, urlopen
        except ImportError:
            from urllib2 import Request, urlopen
        urlopen(Request("http://127.0.0.1:%d/encerrar" % porta, data=b"{}",
                        headers={"Content-Type": "application/json"}), timeout=3).read()
        print("Servidor antigo fechado.")
        time.sleep(1.0)
    except Exception:
        print("Nenhum servidor aberto (ok).")


def epw_padrao():
    pasta = os.path.join(_raiz, "data", "epw")
    return os.path.join(pasta, sorted(f for f in os.listdir(pasta) if f.lower().endswith(".epw"))[0])


# ------------------------------------------------------------------ geometria de teste
def P(x, y, z):
    return rg.Point3d(x * K, y * K, z * K)


def plano(pts, furos=(), normal=None):
    """Face plana (com furos) com a normal apontando para `normal` (para fora)."""
    curvas = [rg.PolylineCurve([P(*p) for p in list(c) + [c[0]]]) for c in [pts] + list(furos)]
    b = rg.Brep.CreatePlanarBreps(curvas, TOL)[0]
    if normal is not None:
        f = b.Faces[0]
        n = f.NormalAt(f.Domain(0).Mid, f.Domain(1).Mid)
        if f.OrientationIsReversed:
            n = -n
        if n * rg.Vector3d(*normal) < 0:
            b.Flip()
    return b


def layer(nome, cor):
    pai = "Otimiza conferencia"
    if not rs.IsLayer(pai):
        rs.AddLayer(pai)
    caminho = pai + "::" + nome
    if not rs.IsLayer(caminho):
        rs.AddLayer(nome, cor, parent=pai)
    return caminho


def adicionar(g, lay):
    attr = Rhino.DocObjects.ObjectAttributes()
    attr.LayerIndex = doc.Layers.FindByFullPath(lay, -1)
    return doc.Objects.AddBrep(g, attr)


def criar():
    W, D, H = 6.0, 8.0, 3.0
    jn = [(1, D, 0.9), (5, D, 0.9), (5, D, 2.4), (1, D, 2.4)]          # janela N (y = D)
    js = [(4, 0, 1.0), (2, 0, 1.0), (2, 0, 2.0), (4, 0, 2.0)]          # janela S (y = 0)
    ls, lc, le = layer("sala", System.Drawing.Color.Tan), layer("contexto", System.Drawing.Color.Gray), \
        layer("entorno", System.Drawing.Color.DarkSeaGreen)
    la = layer("automatico", System.Drawing.Color.Wheat)
    ids = {"fachada": [], "vidro": [], "cobertura": [], "piso": [], "contexto": [], "entorno": [], "automatico": []}
    ids["fachada"].append(adicionar(plano([(0, D, 0), (W, D, 0), (W, D, H), (0, D, H)], [jn], (0, 1, 0)), ls))
    ids["fachada"].append(adicionar(plano([(W, 0, 0), (0, 0, 0), (0, 0, H), (W, 0, H)], [js], (0, -1, 0)), ls))
    ids["fachada"].append(adicionar(plano([(W, 0, 0), (W, D, 0), (W, D, H), (W, 0, H)], (), (1, 0, 0)), ls))
    ids["fachada"].append(adicionar(plano([(0, D, 0), (0, 0, 0), (0, 0, H), (0, D, H)], (), (-1, 0, 0)), ls))
    ids["vidro"].append(adicionar(plano(jn, (), (0, 1, 0)), ls))
    ids["vidro"].append(adicionar(plano(js, (), (0, -1, 0)), ls))
    ids["cobertura"].append(adicionar(plano([(0, 0, H), (W, 0, H), (W, D, H), (0, D, H)], (), (0, 0, 1)), ls))
    ids["piso"].append(adicionar(plano([(0, 0, 0), (W, 0, 0), (W, D, 0), (0, D, 0)], (), (0, 0, -1)), ls))
    torre = rg.Box(rg.Plane.WorldXY, rg.Interval(10 * K, 14 * K), rg.Interval(10 * K, 14 * K),
                   rg.Interval(0, 15 * K)).ToBrep()
    ids["contexto"].append(adicionar(torre, lc))
    ids["entorno"].append(adicionar(plano([(-15, -15, 0), (30, -15, 0), (30, 30, 0), (-15, 30, 0)],
                                          [[(0, 0, 0), (W, 0, 0), (W, D, 0), (0, D, 0)]], (0, 0, 1)), le))
    x0, y0, z0, a, b, c = CAIXA_AUTO
    caixa = rg.Box(rg.Plane.WorldXY, rg.Interval(x0 * K, (x0 + a) * K), rg.Interval(y0 * K, (y0 + b) * K),
                   rg.Interval(z0 * K, (z0 + c) * K)).ToBrep()
    ids["automatico"].append(adicionar(caixa, la))
    doc.Views.Redraw()
    return ids


# ------------------------------------------------------------------ hash (sem o UserText)
def _pts_hash(o):
    g = o.Geometry
    if isinstance(g, rg.Brep):
        pts = [v.Location for v in g.Vertices]
    elif isinstance(g, rg.Extrusion):
        pts = [v.Location for v in g.ToBrep().Vertices]
    elif isinstance(g, rg.Mesh):
        pts = [rg.Point3d(v) for v in g.Vertices]
    elif isinstance(g, rg.Curve):
        nc = g.ToNurbsCurve()
        pts = [p.Location for p in nc.Points] if nc else []
    elif isinstance(g, rg.Point):
        pts = [g.Location]
    else:
        pts = []
    return ";".join("%.9g,%.9g,%.9g" % (p.X, p.Y, p.Z) for p in pts)


def hashes():
    """id → texto com vértices, CRC da geometria e os atributos (sem UserText). Inclui objetos
    escondidos e trancados."""
    s = Rhino.DocObjects.ObjectEnumeratorSettings()
    s.HiddenObjects = True
    s.LockedObjects = True
    s.DeletedObjects = False
    d = {}
    for o in doc.Objects.GetObjectList(s):
        a = o.Attributes
        attr = "|".join(str(x) for x in (a.LayerIndex, a.Name, a.ObjectColor.ToArgb(), a.ColorSource, a.Mode,
                                         a.Visible, a.MaterialIndex, a.MaterialSource, a.LinetypeIndex,
                                         a.PlotWeight, a.DisplayOrder, a.WireDensity, list(a.GetGroupList() or [])))
        try:
            crc = o.Geometry.DataCRC(0)
        except Exception:
            crc = 0
        d[str(o.Id)] = "%s#%d#%s" % (_pts_hash(o), crc, attr)
    return d


def comando(txt):
    ok = rs.Command(txt, False)
    if not ok:
        raise RuntimeError("o comando falhou: " + txt + " (o Otimiza.Rhino.rhp está instalado?)")


def rotular(ids, rotulo):
    rs.UnselectAllObjects()
    rs.SelectObjects(ids)
    comando("-_OtimizaRotulo " + rotulo)
    rs.UnselectAllObjects()


def ajuste_texto(secao, chave, valor):
    comando('-_OtimizaAjuste %s %s "%s"' % (secao, chave, valor))


def ler(nome):
    with io.open(os.path.join(PASTA, nome + ".json"), encoding="utf-8") as f:
        return json.load(f)


def conferir_rhino():
    rel = {"etapas": {}}
    ids = criar()
    h0 = hashes()
    # 2) rótulos
    for r in ("fachada", "vidro", "cobertura", "piso", "contexto", "entorno"):
        rotular(ids[r], r)
    ajuste_texto("cena", "epw", epw_padrao())
    ajuste_texto("geral", "caso", CASO)
    ajuste_texto("sol_luz", "nivel", "rapido")
    ajuste_texto("termico", "nivel", "rapido")
    comando("-_OtimizaAjuste termico metricas " + ",".join(MET_TERMICO))
    rel["etapas"]["marcar"] = hashes() == h0
    rel["rotulos"] = dict((r, [rs.GetUserText(i, "otimiza.rotulo") for i in l]) for r, l in ids.items())
    # 3) remarcar (o _Undo dentro do script não desfaz comandos chamados pelo script: Ctrl+Z é à mão)
    rotular(ids["piso"], "interno")
    marcado = rs.GetUserText(ids["piso"][0], "otimiza.rotulo")
    rotular(ids["piso"], "piso")
    rel["remarcar"] = {"interno": marcado, "de_volta": rs.GetUserText(ids["piso"][0], "otimiza.rotulo")}
    rel["etapas"]["remarcar"] = hashes() == h0
    # 4) cena com tudo visível × layers escondidas/trancadas/desligadas e objeto escondido
    comando("-_OtimizaCena %s cena_base" % CASO)
    lc, ls, le = [doc.Layers.FindByFullPath("Otimiza conferencia::" + n, -1) for n in ("contexto", "sala", "entorno")]
    estado = [(i, doc.Layers[i].IsVisible, doc.Layers[i].IsLocked) for i in (lc, ls, le)]
    rs.HideObject(ids["vidro"][0])
    rs.LayerVisible("Otimiza conferencia::contexto", False)
    rs.LayerLocked("Otimiza conferencia::sala", True)
    lay = doc.Layers[le]
    lay.IsVisible = False
    doc.Layers.Modify(lay, le, True)
    comando("-_OtimizaCena %s cena_escondida" % CASO)
    rs.LayerVisible("Otimiza conferencia::contexto", True)
    rs.LayerLocked("Otimiza conferencia::sala", False)
    rs.ShowObject(ids["vidro"][0])
    lay = doc.Layers[le]
    lay.IsVisible = True
    doc.Layers.Modify(lay, le, True)
    rel["etapas"]["esconder"] = hashes() == h0
    rel["layers_restauradas"] = [(doc.Layers[i].IsVisible, doc.Layers[i].IsLocked) == (v, t) for i, v, t in estado]
    # 5) automático numa caixa fechada
    rotular(ids["automatico"], "automatico")
    comando("-_OtimizaCena %s cena_auto" % CASO)
    rotular(ids["automatico"], "nenhum")
    rel["auto_sem_rotulo"] = rs.GetUserText(ids["automatico"][0], "otimiza.rotulo") is None
    rel["etapas"]["automatico"] = hashes() == h0
    # 6) calcular pelo painel e limpar
    for m in ("sol_luz", "termico"):
        comando("-_OtimizaCalcular " + m)
    rel["etapas"]["calcular"] = hashes() == h0
    comando("-_OtimizaLimpar")
    rel["etapas"]["limpar"] = hashes() == h0
    diferentes = [k for k in h0 if hashes().get(k) != h0[k]]
    rel["diferentes"] = diferentes
    rel["ids"] = dict((r, [str(i) for i in l]) for r, l in ids.items())
    rel["caixa_auto"] = CAIXA_AUTO
    rel["escala"] = 1.0 / K
    if not os.path.isdir(PASTA):
        os.makedirs(PASTA)
    with io.open(os.path.join(PASTA, "conferir_painel_rhino.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(rel, ensure_ascii=True, indent=1))
    print("Rhino: " + json.dumps(rel["etapas"]))
    return ids


# ------------------------------------------------------------------ definição do Grasshopper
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

    def comp_cs(guid, apelido, x, y):
        c = gh.Instances.ComponentServer.EmitObject(System.Guid(guid))
        if c is None:
            raise RuntimeError("Componente %s não encontrado: carregue o Otimiza.gha novo." % apelido)
        f["colocar"](gdoc, c, x, y)
        c.NickName = apelido
        return c

    def ent(c):
        return dict((p.NickName, p) for p in c.Params.Input)

    def sai(c):
        return dict((p.NickName, p) for p in c.Params.Output)

    # mesma ordem em que o painel lê os objetos (a ordem dos triângulos muda a semente dos raios)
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

    clima = comp_cs(GUID["clima"], "Clima", 420, 20)
    edif = comp_cs(GUID["edificio"], "Edifício", 420, 140)
    ento = comp_cs(GUID["entorno"], "Entorno", 420, 360)
    ent(clima)["epw"].AddSource(painel(gh, gdoc, epw_padrao(), "epw", 200, 20, 180, 20))
    for k, r in enumerate(("fachada", "vidro", "cobertura", "piso")):
        ent(edif)[r].AddSource(referencias(r, ids[r], 200, 140 + 45 * k))
    for k, r in enumerate(("contexto", "entorno")):
        ent(ento)[r].AddSource(referencias(r, ids[r], 200, 360 + 45 * k))
    for c, metr, y in ((comp_cs(GUID["sol_luz"], "Sol e luz", 700, 40), "", 40),
                       (comp_cs(GUID["termico"], "Térmico", 700, 330),
                        "\n".join(m.split(".")[1] for m in MET_TERMICO), 330)):
        e = ent(c)
        for parte in (edif, ento):
            e["cena"].AddSource(sai(parte)["cena"])
        e["clima"].AddSource(sai(clima)["clima"])
        if metr:
            e["metricas"].AddSource(painel(gh, gdoc, metr, "metricas", 560, y + 200, 100, 60, True))
        e["opcoes"].AddSource(painel(gh, gdoc, "caso = " + CASO, "opcoes", 560, y + 160, 100, 20))
        painel(gh, gdoc, "", "valores", 920, y, 300, 140, True).AddSource(sai(c)["valores"])
    painel(gh, gdoc, "Espere as cores das duas análises e rode scripts\\conferir_painel.py (TUDO CERTO).",
           "LEIA", 20, 240, 160, 90, True)
    gh.Instances.ActiveCanvas.Refresh()
    saida = os.path.join(PASTA, "conferir_painel.gh")
    gh.Kernel.GH_DocumentIO(gdoc).SaveQuiet(saida)
    print("Definição salva em " + saida + ". Espere as análises e rode scripts\\conferir_painel.py.")


fechar_servidor()
_ids = conferir_rhino()
montar_gh(_ids)
