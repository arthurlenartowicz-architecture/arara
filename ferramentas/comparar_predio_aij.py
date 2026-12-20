"""Compara rodadas do prédio do AIJ (nucleo_aij_predio*.json) por região: onde V e W erram.

Para cada rodada: notas de Gousseau (U/V/W), X_w/b e, por região (frente, lados, telhado, esteira), a taxa de
acerto de V (planos horizontais) e de W (corte vertical), o viés médio, o erro rms e Σ|P|/Σ|O|. Também três
números contínuos, menos ruidosos que a taxa de acerto: U sobre o telhado (x = 0 e 0,5b, z = 2,125b; o
experimento recola no telhado, X_r/b = 0,52), o V médio a |y| = 2b (desvio lateral longe do prédio) e o rms de
W no corte vertical. Uso: python ferramentas/comparar_predio_aij.py resultados/vento/nucleo_aij_predio_b20.json ...
"""
from __future__ import annotations

import json
import sys

import numpy as np

REGIOES = ("frente", "lados", "telhado", "esteira")


def regiao(x, y, z):
    r = np.full(len(x), "lados", dtype=object)
    r[x < -0.5] = "frente"
    r[x > 0.5] = "esteira"
    r[(np.abs(x) <= 0.5) & (np.abs(y) <= 0.5) & (z > 2.0)] = "telhado"
    return r


def acerto(p, o, w=0.03):
    e = np.abs(p - o)
    return (e <= 0.25 * np.abs(o)) | (e <= w)


def comparar(d: dict, nome: str = "total") -> dict:
    P = d["pontos"]
    out = {"gousseau": d["notas"][nome]["gousseau"], "X_w_b": d["X_w_b"][nome]
           if isinstance(d["X_w_b"], dict) else d["X_w_b"]}
    for comp, ks in ((1, ("z0125", "z125")), (2, ("vertical",))):
        for k in ks:
            p = np.asarray(P[k][nome])[comp]
            o = np.asarray(P[k]["ref"])[comp]
            x, y, z = np.asarray(P[k]["xyz_b"])
            r, h = regiao(x, y, z), acerto(p, o)
            for g in REGIOES:
                m = r == g
                if m.any():
                    out[f"{'VW'[comp - 1]}_{k}_{g}"] = {
                        "n": int(m.sum()), "q": float(h[m].mean()), "vies": float(np.mean(p[m] - o[m])),
                        "rms": float(np.sqrt(np.mean((p[m] - o[m]) ** 2))),
                        "P_O": float(np.abs(p[m]).sum() / max(np.abs(o[m]).sum(), 1e-9))}
    v = P["vertical"]
    x, y, z = np.asarray(v["xyz_b"])
    for xb in (0.0, 0.5):
        i = int(np.argmin(np.abs(x - xb) + np.abs(z - 2.125)))
        out[f"U_telhado_x{xb}"] = (float(np.asarray(v[nome])[0][i]), float(np.asarray(v["ref"])[0][i]))
    out["W_vertical_rms"] = float(np.sqrt(np.mean((np.asarray(v[nome])[2] - np.asarray(v["ref"])[2]) ** 2)))
    for k in ("z0125", "z125"):
        x, y, z = np.asarray(P[k]["xyz_b"])
        m = np.abs(np.abs(y) - 2.0) < 1e-6
        out[f"V_y2b_{k}"] = (float(np.mean(np.asarray(P[k][nome])[1][m])), float(np.mean(np.asarray(P[k]["ref"])[1][m])))
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for arq in sys.argv[1:]:
        c = comparar(json.loads(open(arq, encoding="utf-8").read()))
        g = c["gousseau"]
        print(f"== {arq.split('/')[-1].split(chr(92))[-1]}: Gousseau U/V/W {g['U']:.2f}/{g['V']:.2f}/{g['W']:.2f}"
              f"  X_w/b {c['X_w_b']:.2f}  W_rms {c['W_vertical_rms']:.3f}")
        print("   U telhado x=0 / 0,5b (sim/exp): "
              f"{c['U_telhado_x0.0'][0]:.2f}/{c['U_telhado_x0.0'][1]:.2f}  "
              f"{c['U_telhado_x0.5'][0]:.2f}/{c['U_telhado_x0.5'][1]:.2f}   "
              f"V a |y|=2b z0125 {c['V_y2b_z0125'][0]:+.3f}/{c['V_y2b_z0125'][1]:+.3f}  "
              f"z125 {c['V_y2b_z125'][0]:+.3f}/{c['V_y2b_z125'][1]:+.3f}")
        for k, v in c.items():
            if isinstance(v, dict) and "q" in v:
                print(f"   {k:22s} n={v['n']:2d} q={v['q']:.2f} viés={v['vies']:+.3f} rms={v['rms']:.3f} "
                      f"|P|/|O|={v['P_O']:.2f}")
