"""4g6 · GET /materiais: a biblioteca de materiais resumida para a interface (aba Materiais do
painel e componente Construção do GH). Tudo calculado aqui, pela mesma `nucleo/materiais.py` que
o térmico usa (U e CT pela NBR 15220-2, atraso pela NBR e pela ISO 13786): a interface só mostra.

Só leitura e só acrescentado ao protocolo v1."""
from __future__ import annotations

from functools import lru_cache

from arara.nucleo.materiais import TIPOS, Biblioteca

ELEMENTOS = (*TIPOS, "vidro")


def _grupo(i: str) -> str:
    """Grupo para a lista: brasileiras (padrão, NBR/LabEEE), Honeybee (genéricas da 4b) e ASHRAE (EUA)."""
    if i.startswith("honeybee"):
        return "honeybee"
    if i.startswith("ashrae"):
        return "ashrae"
    return "brasileira"


def _camadas(bib: Biblioteca, c) -> list[dict]:
    """Camadas da seção de maior área, de fora para dentro (é o desenho da miniatura). Na forma
    'equivalente' são as camadas equivalentes (Weber), que dão o mesmo U e a mesma CT."""
    base = max(c.secoes, key=lambda s: s.area)
    r = []
    for k in base.camadas:
        m = bib.materiais.get(k.material, {}) if k.material else {}
        d = {"nome": m.get("nome", k.nome) if k.material else k.nome, "material": k.material,
             "categoria": "ar" if k.camara else m.get("categoria", "outro"), "e": k.e}
        if k.camara or k.r is not None:
            d["R"] = k.resistencia
        else:
            d.update({"lambda": k.lam, "rho": k.rho, "c": k.c})
        r.append(d)
    return r


def _construcao(bib: Biblioteca, i: str) -> dict:
    c = bib.construcao(i)
    r = c.resumo()
    d = {"id": i, "nome": r["nome"], "tipo": r["tipo"], "grupo": _grupo(i),
         "U": r["U"], "CT": r["CT"], "Rt": r["Rt"], "atraso": r["atraso_nbr"],
         "atraso_iso": r["atraso_iso"], "decremento": r["decremento"],
         "alfa_ext": r["alfa_ext"], "FSo": r.get("FSo"), "fonte": r["fonte"],
         "espessura": sum(k["e"] for k in _camadas(bib, c)), "camadas": _camadas(bib, c),
         # o gene de construção (4g5) deixa as ASHRAE de fora: sem α e sem fator de carbono
         "no_gene": not i.startswith("ashrae")}
    dados = bib._construcoes[i]
    for k in ("acabamento_ext", "acabamento_int"):
        if dados.get(k):
            d[k] = dados[k]
    return d


@lru_cache(maxsize=1)
def _catalogo() -> dict:
    bib = Biblioteca.carregar()
    ordem = {"brasileira": 0, "honeybee": 1, "ashrae": 2}        # as do padrão primeiro
    elementos = {el: sorted((_construcao(bib, i) for i in bib.construcoes(el)), key=lambda d: ordem[d["grupo"]])
                 for el in TIPOS}
    vidros = []
    for i in bib.vidros():
        v = bib.vidro(i)
        vidros.append({"id": i, "nome": v.nome, "grupo": "cb3e" if "CB3E" in v.fonte else "energyplus",
                       "U": v.U, "FS": v.FS, "tau_vis": v.tau_vis, "rho_vis": v.rho_vis,
                       "fonte": v.fonte, "a_conferir": v.a_conferir, "no_gene": True})
    elementos["vidro"] = sorted(vidros, key=lambda d: d["grupo"] != "cb3e")
    acab = []
    for i, a in bib.acabamentos.items():
        x = {"id": i, "nome": a.get("nome", i), "alfa": float(a["alfa"]),
             "epsilon": float(a.get("epsilon", 0.9)), "fonte": a.get("fonte", ""),
             # 4g4: só o chão (entorno) usa o acabamento hoje, pela refletância no UTCI
             "rho_solo": float(a.get("rho_solo", 1.0 - float(a["alfa"]))),
             "grupo": "chao" if "rho_solo" in a else "pele"}
        for k in ("C_escoamento", "G_solo"):       # onda 1 (Jifto): chuva e ruído; só quando a fonte dá
            if k in a:
                x[k] = float(a[k])
        acab.append(x)
    acab.sort(key=lambda x: x["grupo"] != "chao")             # os do chão primeiro (os que o UTCI usa)
    return {"padroes": dict(bib.padroes), "elementos": elementos, "acabamentos": acab,
            "materiais": len(bib.materiais)}


def catalogo_materiais() -> dict:
    """{"padroes": {elemento: id}, "elementos": {parede|cobertura|piso_solo|piso_interno|vidro: [...]},
    "acabamentos": [...], "materiais": n}. Uma cópia (o cache fica intacto)."""
    import copy
    return copy.deepcopy(_catalogo())
