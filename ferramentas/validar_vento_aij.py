r"""Roda o AIJ caso A no túnel virtual (5a2) e grava o resultado em resultados/vento/ (fora do git).

    .venv\Scripts\python.exe ferramentas\validar_vento_aij.py vazio [ganho]
    .venv\Scripts\python.exe ferramentas\validar_vento_aij.py predio [ganho]

Regras e critérios: docs/decisoes/5-vento-ia.md (5a2, AIJ caso A). ~10 min cada, nível padrão.
"""
import json
import sys
from pathlib import Path

import numpy as np

from arara.modulos.vento import aij, casos, lbm

SAIDA = Path(__file__).resolve().parents[1] / "resultados" / "vento"


def _json(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    raise TypeError(type(o))


def resumo_vazio(r):
    print(f"forma {r['forma']} {r['mlups']:.0f} MLUPS {r['segundos']:.0f} s rho {r['rho_medio']:.4f} max|u| {r['max_u']:.3f}")
    zb = np.array(r["z_b"])
    for i, z in enumerate(zb):
        eu = r["total"]["U"][i] / r["U_ref"][i] - 1
        es = r["total"]["su"][i] / r["su_ref"][i] - 1
        m = [r[h]["U"][i] / r["U_ref"][i] - 1 for h in ("metade1", "metade2")]
        print(f"z/b {z:6.3f}  U {eu*100:+5.0f}% ({m[0]*100:+.0f}/{m[1]*100:+.0f})  σu {es*100:+5.0f}%")
    faixa = (zb >= 0.125) & (zb <= 3.5)
    eu = np.array(r["total"]["U"]) / np.array(r["U_ref"]) - 1
    es = np.array(r["total"]["su"]) / np.array(r["su_ref"]) - 1
    print(f"critério U ±10% em 0,125b–3,5b: pior {np.abs(eu[faixa]).max()*100:.0f}%  |  σu ±30% em z ≤ 2b: "
          f"pior {np.abs(es[zb <= 2]).max()*100:.0f}%  (σu médio {es[zb <= 2].mean()*100:+.0f}%)")


def resumo_predio(r):
    print(f"forma {r['forma']} {r['mlups']:.0f} MLUPS {r['segundos']:.0f} s rho {r['rho_medio']:.4f} max|u| {r['max_u']:.3f}")
    todos = {c: ([], []) for c in "UVW"}
    for k, p in r["pontos"].items():
        P, O, xyz = np.array(p["total"]), np.array(p["ref"]), np.array(p["xyz_b"])
        reg = aij.regiao(*xyz)
        linha = []
        for i, c in enumerate("UVW"):
            todos[c][0].append(P[i]); todos[c][1].append(O[i])
            linha.append(f"{c} {aij.taxa_acerto(P[i], O[i])*100:.0f}%")
        d = np.abs(np.array(p["metade1"])[0] - np.array(p["metade2"])[0]).max()
        print(f"{k:9s} ({len(reg)} pontos): " + "  ".join(linha) + f"  | metades: maior diferença em U {d:.3f}")
        for g in ("frente", "telhado", "lados", "esteira"):
            m = reg == g
            if m.any():
                print(f"    {g:8s} ({m.sum():2d}): U {aij.taxa_acerto(P[0][m], O[0][m])*100:.0f}%")
    print("TOTAL: " + "  ".join(f"{c} {aij.taxa_acerto(np.concatenate(a), np.concatenate(o))*100:.0f}%"
                                for c, (a, o) in todos.items()))


if __name__ == "__main__":
    etapa = sys.argv[1]
    ganho = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
    r = lbm.rodar_isolado(casos.aij_caso_a, etapa, ganho=ganho)
    SAIDA.mkdir(parents=True, exist_ok=True)
    arq = SAIDA / f"aij_caso_a_{etapa}_ganho{ganho:g}.json"
    arq.write_text(json.dumps(r, default=_json), encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    if "divergiu" in r:
        print("divergiu:", r["divergiu"])
    else:
        (resumo_vazio if etapa == "vazio" else resumo_predio)(r)
    print("gravado em", arq)
