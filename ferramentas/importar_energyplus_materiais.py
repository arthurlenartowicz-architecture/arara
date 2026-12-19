"""Importa os conjuntos de dados de referência do EnergyPlus para a biblioteca (etapa 4g).

Lê, da pasta dada (baixe de github.com/NREL/EnergyPlus/tree/develop/datasets):
  ASHRAE_2005_HOF_Materials.idf   materiais do ASHRAE Handbook of Fundamentals 2005 (cap. 25 e 30)
                                  e as construções leve/média/pesada do cap. 30
  CompositeWallConstructions.idf  paredes compostas do ASHRAE 1145-RP (camadas equivalentes,
                                  com o R médio publicado nos comentários)
  WindowGlassMaterials.idf        vidros (lâminas) do LBNL, para a refletância visível
  WindowConstructs.idf            janelas (centro do vidro) com U, SHGC, τ solar e τ visível

e grava `motor/arara/nucleo/materiais_energyplus.json`, que a Biblioteca junta à principal.

    python ferramentas/importar_energyplus_materiais.py <pasta_dos_idf>
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

SAIDA = Path(__file__).resolve().parents[1] / "motor" / "arara" / "nucleo" / "materiais_energyplus.json"
FONTE_HOF = "ASHRAE Handbook of Fundamentals 2005 (cap. 25 e 30), via EnergyPlus datasets/ASHRAE_2005_HOF_Materials.idf"
FONTE_1145 = "ASHRAE 1145-RP (EnerModal/ORNL, 2001), via EnergyPlus datasets/CompositeWallConstructions.idf"
FONTE_JAN = "EnergyPlus datasets/WindowConstructs.idf (LBNL; U no inverno e SHGC no verão, NFRC/ASHRAE, centro do vidro)"


def slug(nome: str) -> str:
    s = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def objetos(texto: str):
    """(tipo, [campos], comentários antes do objeto) de cada objeto do IDF."""
    comentario, buf = [], []
    for linha in texto.splitlines():
        cod, _, com = linha.partition("!")
        if not buf and not cod.strip():
            if com.strip():
                comentario.append(com.strip())
            continue
        buf.append(cod)
        if ";" in cod:
            campos = [c.strip() for c in " ".join(buf).replace(";", ",").split(",")]
            campos = [c for c in campos]
            while campos and campos[-1] == "":
                campos.pop()
            yield campos[0], campos[1:], comentario
            buf, comentario = [], []


def num(x):
    return float(x) if x not in ("", None) else None


def ler_materiais(texto, fonte, prefixo):
    mats = {}
    for tipo, c, _ in objetos(texto):
        if tipo == "Material":
            d = {"nome": c[0], "categoria": "ashrae", "lambda": num(c[3]), "rho": num(c[4]),
                 "c": num(c[5]), "espessura_ref": num(c[2]), "rugosidade": c[1], "fonte": fonte}
            if len(c) > 6 and c[6]:
                d["epsilon"] = num(c[6])
            if len(c) > 7 and c[7]:
                d["alfa"] = num(c[7])
            mats[prefixo + slug(c[0])] = d
        elif tipo in ("Material:NoMass", "Material:AirGap"):
            r = num(c[2]) if tipo == "Material:NoMass" else num(c[1])
            mats[prefixo + slug(c[0])] = {"nome": c[0], "categoria": "ashrae_resistiva", "R": r,
                                         "fonte": fonte}
    return mats


def ler_construcoes(texto, mats, prefixo_mat, prefixo, fonte, tipo_de):
    cons = {}
    for tipo, c, com in objetos(texto):
        if tipo != "Construction":
            continue
        t = tipo_de(c[0])
        if t is None:
            continue
        camadas = []
        for nome in c[1:]:
            mid = prefixo_mat + slug(nome)
            m = mats[mid]
            camadas.append({"material": mid} if "R" in m else {"material": mid, "e": m["espessura_ref"]})
        d = {"nome": c[0], "tipo": t, "camadas": camadas, "fonte": fonte}
        r = [x for x in com if "Area-average R-Value" in x]
        if r:
            d["referencia"] = {"R_medio_publicado": float(re.search(r"\(([\d.]+) m2-K/W\)", r[-1]).group(1))}
        cons[prefixo + slug(c[0])] = d
    return cons


def tipo_hof(nome):
    n = nome.lower()
    if "exterior wall" in n:
        return "parede"
    if "roof" in n:
        return "cobertura"
    if "floor" in n:
        return "piso_interno"
    return None  # divisórias e mobiliário ficam de fora


def ler_janelas(texto_c, texto_v):
    vidros = {}
    laminas = {}
    for tipo, c, _ in objetos(texto_v):
        if tipo == "WindowMaterial:Glazing":
            # 0 nome, 1 tipo óptico, 2 dados, 3 espessura, 4 τsol, 5 ρsol fr, 6 ρsol tr,
            # 7 τvis, 8 ρvis fr, 9 ρvis tr, 10 τ IR, 11 ε fr, 12 ε tr, 13 λ
            laminas[c[0].upper()] = {"rho_vis": num(c[8]) if len(c) > 8 else None}
    for tipo, c, com in objetos(texto_c):
        if tipo != "Construction":
            continue
        u = [x for x in com if x.startswith("U=")]
        if not u:
            continue
        v = dict(re.findall(r"(\w+)=([\d.]+)", u[-1]))
        fora = laminas.get(c[1].upper(), {})
        d = {"nome": c[0], "U": float(v["U"]), "FS": float(v["SHGC"]), "tau_vis": float(v["TVIS"]),
             "tau_sol": float(v["TSOL"]), "camadas": c[1:], "fonte": FONTE_JAN}
        if fora.get("rho_vis") is not None:
            d["rho_vis"] = fora["rho_vis"]
        vidros["ep_" + slug(c[0])] = d
    return vidros


def main(pasta: str):
    p = Path(pasta)
    hof = (p / "ASHRAE_2005_HOF_Materials.idf").read_text(encoding="latin-1")
    comp = (p / "CompositeWallConstructions.idf").read_text(encoding="latin-1")
    mats = ler_materiais(hof, FONTE_HOF, "ashrae_")
    mats_comp = ler_materiais(comp, FONTE_1145, "ashrae1145_")
    cons = ler_construcoes(hof, mats, "ashrae_", "ashrae_", FONTE_HOF, tipo_hof)
    cons.update(ler_construcoes(comp, mats_comp, "ashrae1145_", "ashrae1145_", FONTE_1145,
                                lambda n: "parede"))
    vidros = ler_janelas((p / "WindowConstructs.idf").read_text(encoding="latin-1"),
                         (p / "WindowGlassMaterials.idf").read_text(encoding="latin-1"))
    saida = {"_leia": "GERADO por ferramentas/importar_energyplus_materiais.py a partir dos datasets do "
                      "EnergyPlus (não editar à mão). Unidades SI; c em J/(kg·K).",
             "materiais": {**mats, **mats_comp}, "construcoes": cons, "vidros": vidros}
    SAIDA.write_text(json.dumps(saida, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(mats) + len(mats_comp)} materiais, {len(cons)} construções, {len(vidros)} vidros → {SAIDA}")


if __name__ == "__main__":
    main(sys.argv[1])
