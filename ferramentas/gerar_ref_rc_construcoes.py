"""Gabarito da etapa 4g2: a sala da 4b no EnergyPlus com construções da biblioteca.

Rodar com o Python do Ladybug Tools (como o gerar_ref_rc.py):
    "C:\\Program Files\\ladybug_tools\\python\\python.exe" ferramentas\\gerar_ref_rc_construcoes.py

Mesma sala, cargas, termostato e EPW do gerar_ref_rc.py; só as construções opacas mudam (o
vidro continua o Generic Double Pane, que é o padrão do RC sem vidro escolhido). As camadas
vêm de `Construcao.camadas_homogeneas()` da biblioteca (as mesmas que o RC recebe): câmara
de ar = EnergyMaterialNoMass com o R da NBR 15220-2; α externa e α interna dos acabamentos.

Conjuntos: "br" = o padrão (bloco cerâmico 9 cm + telha cerâmica com laje + pisos de laje)
e "leve" = drywall com lã + telha cerâmica com forro de gesso. Casos B (piso no solo) e A
(piso adiabático), climatizado e livre.
4g3: "misto" = padrão com a fachada leste em drywall e a oeste em concreto (3 paredes).
Saída: testes/referencias/rc/eplus_rc_construcoes.json.
"""
import dataclasses
import json
import os
import sys

from honeybee_energy.construction.opaque import OpaqueConstruction
from honeybee_energy.material.opaque import EnergyMaterial, EnergyMaterialNoMass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gerar_ref_rc as base  # noqa: E402

RAIZ = base.RAIZ
sys.path.insert(0, os.path.join(RAIZ, "motor"))
from arara.nucleo.materiais import Biblioteca  # noqa: E402  (só biblioteca padrão)

SAIDA = os.path.join(RAIZ, "testes", "referencias", "rc", "eplus_rc_construcoes.json")
CONJUNTOS = {
    "br": {},     # tudo padrão
    "leve": {"parede": "parede_drywall_la", "cobertura": "cobertura_telha_ceramica_forro_gesso"},
}
# 4g3: várias construções no mesmo prédio. Paredes N e S = a padrão (bloco cerâmico); a leste,
# drywall com lã (leve, isolada); a oeste, concreto 10 cm (pesada, sem isolante, α 0,725).
FACHADAS = {"misto": {"L": "parede_drywall_la", "O": "parede_concreto_10"}}
CONJUNTOS["misto"] = {}
ELEMENTOS = ("parede", "cobertura", "piso_solo", "piso_interno")


def construcao_hb(bib, cid, nome):
    con = bib.construcao(cid)
    camadas = con.camadas_homogeneas()
    if len(camadas) == 1 and not camadas[0].camara:
        # Camada única (ex.: concreto 10 cm): o E+ usa o α da camada de fora na face externa e o
        # da camada de dentro na interna; com uma camada só, o α interno sobrescrevia o externo
        # (0,5 no lugar de 0,725). Duas metades iguais = mesma condução e massa, cada face com o seu α.
        camadas = [dataclasses.replace(camadas[0], e=camadas[0].e / 2)] * 2
    mats = []
    for k, c in enumerate(camadas):
        ident = "%s_%d" % (nome, k)
        alfa = 0.7
        if k == 0 and con.alfa_ext is not None:
            alfa = con.alfa_ext
        if k == len(camadas) - 1 and con.alfa_int is not None:
            alfa = con.alfa_int
        eps = con.epsilon_ext if k == 0 and con.epsilon_ext else 0.9
        if c.camara:
            mats.append(EnergyMaterialNoMass(ident, c.r, "MediumRough", eps, alfa, alfa))
        else:
            mats.append(EnergyMaterial(ident, c.e, c.lam, c.rho, c.c, "MediumRough", eps, alfa, alfa))
    return OpaqueConstruction(nome, mats), con


def montar(caso, bib):
    sala, area_ext = base.montar_sala(caso["nome"], caso["janelas"], caso["piso"], caso["livre"])
    ids = {el: CONJUNTOS[caso["conjunto"]].get(el, bib.padroes[el]) for el in ELEMENTOS}
    hb = {el: construcao_hb(bib, ids[el], "%s_%s" % (caso["conjunto"], el))[0] for el in ELEMENTOS}
    fach = FACHADAS.get(caso["conjunto"], {})
    hb_f = {o: construcao_hb(bib, cid, "%s_parede_%s" % (caso["conjunto"], o))[0] for o, cid in fach.items()}
    for f in sala.faces:
        n = f.normal
        if abs(n.z) < 0.5:
            o = "N" if n.y > 0.7 else "S" if n.y < -0.7 else "L" if n.x > 0.7 else "O"
            f.properties.energy.construction = hb_f.get(o, hb["parede"])
        elif n.z > 0.5:
            f.properties.energy.construction = hb["cobertura"]
        else:
            f.properties.energy.construction = hb["piso_interno" if caso["piso"] == "adiabatico" else "piso_solo"]
    return sala, area_ext, ids


def main():
    bib = Biblioteca.carregar()
    epw = base.EPW(base.EPW_CAMINHO)
    casos = []
    for conj in CONJUNTOS:
        for nome, jan, piso in (("A", {"N": 0.4}, "adiabatico"), ("B", {"N": 0.4, "O": 0.3}, "solo")):
            for livre in (False, True):
                casos.append({"nome": "%s_%s%s" % (conj, nome, "_livre" if livre else ""),
                              "conjunto": conj, "janelas": jan, "piso": piso, "livre": livre})
    original = base.montar_sala
    for c in casos:
        sala, area_ext, ids = montar(c, bib)
        c["ids"] = ids
        if c["conjunto"] in FACHADAS:
            c["fachadas"] = FACHADAS[c["conjunto"]]
        base.montar_sala = lambda *a, _s=sala, _a=area_ext: (_s, _a)   # o simular da 4b monta a sala
        try:
            c["eplus"] = base.simular(c, epw)
        finally:
            base.montar_sala = original
        c["eplus"].pop("diagnostico", None)
    ref = {"epw": os.path.basename(base.EPW_CAMINHO), "sala": [base.W, base.D, base.H],
           "cargas": base.CARGAS, "conjuntos": CONJUNTOS, "casos": casos}
    with open(SAIDA, "w") as f:
        json.dump(ref, f)
    print("->", SAIDA)


if __name__ == "__main__":
    main()
