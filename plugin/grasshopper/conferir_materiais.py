# -*- coding: utf-8 -*-
"""Conferência da 4g6 no Rhino: aba Materiais do painel (construção do edifício todo e por objeto,
acabamento do chão), só com os comandos que os botões da aba chamam.

Pré-requisitos: Arara.Rhino.rhp e Arara.gha novos (plugin/LEIAME.md). Abra um ARQUIVO NOVO
(metros) e digite:

    _-RunPythonScript "C:\\Users\\PC\\Documents\\Arara\\arara\\plugin\\grasshopper\\conferir_materiais.py"

O script cria só geometria dele (layer "Arara materiais": sala 6 x 8 x 3 m com janelas N e S, paredes
L e O separadas, chão de entorno em duas partes) e:
  1. guarda o hash de todos os objetos (vértices, CRC e atributos, sem o UserText);
  2. marca os rótulos e escolhe, como na aba Materiais:
     - edifício todo: cobertura de telha de fibrocimento com laje e chão do entorno de grama
       ("Usar em todo o edifício"/"Usar em todo o entorno" = -_AraraAjuste materiais ...);
     - por objeto: parede L em drywall com lã, parede O em concreto 10 cm (-_AraraConstrucao) e a
       parte oeste do chão em asfalto (-_AraraAcabamento) ("Aplicar à seleção");
  3. grava a cena (-_AraraCena) e calcula o Térmico e o Carbono pelo painel (-_AraraCalcular);
  4. tira a construção da parede L ("Tirar da seleção") e grava a cena de novo;
  5. confere o hash (só o UserText pode mudar).
Depois, no terminal:
    .venv\\Scripts\\python.exe ferramentas\\conferir_materiais.py
precisa dizer TUDO CERTO. Por fim, abra o painel (comando Arara), aba Materiais, e confira à mão a
lista, a miniatura, "Aplicar à seleção" e o Ctrl+Z.
"""
import io
import json
import os

import Rhino
import Rhino.Geometry as rg
import rhinoscriptsyntax as rs
import scriptcontext as sc
import System

RAIZ_PADRAO = os.environ.get("ARARA_RAIZ") or r"C:\Users\PC\Documents\Arara\arara"
try:
    _pasta = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _pasta = os.path.join(RAIZ_PADRAO, "plugin", "grasshopper")
_raiz = os.path.abspath(os.path.join(_pasta, "..", ".."))
if not os.path.isdir(os.path.join(_raiz, "motor", "arara")):
    _raiz = RAIZ_PADRAO
CASO = "materiais"
PASTA = os.path.join(_raiz, "resultados", CASO)
ESCOLHAS = {"cobertura": "cobertura_telha_fibrocimento_laje", "entorno": "grama",
            "parede_L": "parede_drywall_la", "parede_O": "parede_concreto_10", "chao_O": "asfalto_envelhecido"}
MET = ["termico.u_parede", "termico.alfa_parede", "termico.u_cobertura", "termico.ct_parede",
       "termico.utci_conforto"]
doc = sc.doc
K = 1.0 / Rhino.RhinoMath.UnitScale(doc.ModelUnitSystem, Rhino.UnitSystem.Meters)   # metro → modelo
TOL = doc.ModelAbsoluteTolerance


def P(x, y, z):
    return rg.Point3d(x * K, y * K, z * K)


def plano(pts, furos=(), normal=None):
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


def adicionar(g):
    nome = "Arara materiais"
    if not rs.IsLayer(nome):
        rs.AddLayer(nome, System.Drawing.Color.Sienna)
    attr = Rhino.DocObjects.ObjectAttributes()
    attr.LayerIndex = doc.Layers.FindByFullPath(nome, -1)
    return doc.Objects.AddBrep(g, attr)


def criar():
    W, D, H = 6.0, 8.0, 3.0
    jn = [(1, D, 0.9), (5, D, 0.9), (5, D, 2.4), (1, D, 2.4)]          # janela N 4 x 1,5
    js = [(4, 0, 1.0), (2, 0, 1.0), (2, 0, 2.0), (4, 0, 2.0)]          # janela S 2 x 1
    i = {}
    i["N"] = adicionar(plano([(0, D, 0), (W, D, 0), (W, D, H), (0, D, H)], [jn], (0, 1, 0)))
    i["S"] = adicionar(plano([(W, 0, 0), (0, 0, 0), (0, 0, H), (W, 0, H)], [js], (0, -1, 0)))
    i["L"] = adicionar(plano([(W, 0, 0), (W, D, 0), (W, D, H), (W, 0, H)], (), (1, 0, 0)))
    i["O"] = adicionar(plano([(0, D, 0), (0, 0, 0), (0, 0, H), (0, D, H)], (), (-1, 0, 0)))
    i["vidros"] = [adicionar(plano(jn, (), (0, 1, 0))), adicionar(plano(js, (), (0, -1, 0)))]
    i["cobertura"] = adicionar(plano([(0, 0, H), (W, 0, H), (W, D, H), (0, D, H)], (), (0, 0, 1)))
    i["piso"] = adicionar(plano([(0, 0, 0), (W, 0, 0), (W, D, 0), (0, D, 0)], (), (0, 0, -1)))
    # chão: leste (com o furo da sala) e oeste, para o acabamento por objeto
    i["chao_L"] = adicionar(plano([(-5, -10, 0), (20, -10, 0), (20, 20, 0), (-5, 20, 0)],
                                  [[(0, 0, 0), (W, 0, 0), (W, D, 0), (0, D, 0)]], (0, 0, 1)))
    i["chao_O"] = adicionar(plano([(-20, -10, 0), (-5, -10, 0), (-5, 20, 0), (-20, 20, 0)], (), (0, 0, 1)))
    doc.Views.Redraw()
    return i


def hashes():
    s = Rhino.DocObjects.ObjectEnumeratorSettings()
    s.HiddenObjects = True
    s.LockedObjects = True
    d = {}
    for o in doc.Objects.GetObjectList(s):
        a = o.Attributes
        pts = ";".join("%.9g,%.9g,%.9g" % (v.Location.X, v.Location.Y, v.Location.Z) for v in o.Geometry.Vertices) \
            if isinstance(o.Geometry, rg.Brep) else ""
        d[str(o.Id)] = "%s#%d#%s|%s|%s" % (pts, o.Geometry.DataCRC(0), a.LayerIndex, a.Name, a.ObjectColor.ToArgb())
    return d


def comando(txt):
    if not rs.Command(txt, False):
        raise RuntimeError("o comando falhou: " + txt + " (o Arara.Rhino.rhp novo está instalado?)")


def com_selecao(ids, txt):
    rs.UnselectAllObjects()
    rs.SelectObjects(ids if isinstance(ids, list) else [ids])
    comando(txt)
    rs.UnselectAllObjects()


def epw_padrao():
    p = os.path.join(_raiz, "dados", "epw")
    return os.path.join(p, sorted(f for f in os.listdir(p) if f.lower().endswith(".epw"))[0])


def main():
    i = criar()
    h0 = hashes()
    for k in ("N", "S", "L", "O"):
        com_selecao(i[k], "-_AraraRotulo fachada")
    com_selecao(i["vidros"], "-_AraraRotulo vidro")
    com_selecao(i["cobertura"], "-_AraraRotulo cobertura")
    com_selecao(i["piso"], "-_AraraRotulo piso")
    com_selecao([i["chao_L"], i["chao_O"]], "-_AraraRotulo entorno")
    comando('-_AraraAjuste cena epw "%s"' % epw_padrao())
    comando('-_AraraAjuste geral caso "%s"' % CASO)
    comando("-_AraraAjuste termico nivel rapido")
    comando("-_AraraAjuste termico metricas " + ",".join(MET))
    comando("-_AraraAjuste termico campo nenhum")
    comando("-_AraraAjuste carbono_custo metricas carbono_custo.carbono_incorporado")
    # aba Materiais: edifício todo
    comando("-_AraraAjuste materiais construcoes.cobertura " + ESCOLHAS["cobertura"])
    comando("-_AraraAjuste materiais acabamentos.entorno " + ESCOLHAS["entorno"])
    # aba Materiais: por objeto ("Aplicar à seleção")
    com_selecao(i["L"], '-_AraraConstrucao parede "%s"' % ESCOLHAS["parede_L"])
    com_selecao(i["O"], '-_AraraConstrucao parede "%s"' % ESCOLHAS["parede_O"])
    com_selecao(i["chao_O"], '-_AraraAcabamento "%s"' % ESCOLHAS["chao_O"])
    comando("-_AraraCena %s cena_materiais" % CASO)
    for m in ("termico", "carbono_custo"):
        comando("-_AraraCalcular " + m)
    # "Tirar da seleção"
    com_selecao(i["L"], "-_AraraConstrucao parede nenhum")
    comando("-_AraraCena %s cena_tirada" % CASO)
    h1 = hashes()
    rel = {"hash_igual": all(h1.get(k) == v for k, v in h0.items()), "n_objetos": len(h0),
           "ids": {k: (str(v) if not isinstance(v, list) else [str(x) for x in v]) for k, v in i.items()},
           "escolhas": ESCOLHAS,
           "etiquetas_L": rs.GetUserText(i["L"], "arara.construcao.parede"),
           "etiquetas_O": rs.GetUserText(i["O"], "arara.construcao.parede"),
           "etiqueta_chao_O": rs.GetUserText(i["chao_O"], "arara.acabamento")}
    if not os.path.isdir(PASTA):
        os.makedirs(PASTA)
    with io.open(os.path.join(PASTA, "conferir_materiais_rhino.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(rel, ensure_ascii=False, indent=1))
    print("Pronto. Agora: .venv\\Scripts\\python.exe ferramentas\\conferir_materiais.py")


main()
