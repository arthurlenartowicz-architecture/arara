"""Prepara os casos B a E do AIJ para o Jifto: geometria, domínio e pontos do ensaio num JSON por caso.

    $env:PYTHONPATH="motor"; .venv\\Scripts\\python.exe ferramentas\\jifto\\preparar_aij_casos.py [NOMES...]

Roda no .venv (usa o `aij_casos` do motor); o `rodar_jifto.py`, dentro do Rhino, só lê os JSON de
`resultados/jifto/aij_casos/` (fora do git). Sem NOMES usa `PADRAO`.

Escala: o Jifto mede o vento a 1,5 m do chão. O caso é escalado para os pontos do ensaio ficarem a 1,5 m
(D: termistores a 0,4 m no túnel do Arara → ×3,75; C: 2 m → ×0,75; E: 0,67 m → ×2,25; B: fibras a 1,25 m →
×1,2). Número de Reynolds alto nos dois lados: a forma do escoamento não depende da escala.
Comparação (em `comparar_aij_casos.py`): velocidade do Jifto ÷ vento livre a barlavento na mesma altura,
× U(z do ponto)/U_ref do perfil de entrada do ensaio, contra o medido ÷ U_ref.
Resoluções: a da b/16 do Arara na mesma escala (`rel16`, a comparação justa) e a b/10 (`rel10`).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "motor"))

from arara.modulos.vento import aij  # noqa: E402

SAIDA = RAIZ / "resultados" / "jifto" / "aij_casos"
B_VIRTUAL = 10.0          # m: o b (= L) do túnel do Arara
Z_JIFTO = 1.5             # m: altura em que o Jifto mede o vento
PADRAO = ["B", "C-0D-0", "C-1D-0", "C-2D-0", "C-0D-45", "D-0", "D-22.5", "D-45", "E-ac-225", "E-bc-225"]
MARGENS_H = {"antes": 3.0, "depois": 6.0, "lados": 3.0, "altura": 4.0}   # como o domínio reduzido do Arara


def u_tabela(caso, z_b: np.ndarray) -> np.ndarray:
    """U do perfil de entrada do ensaio em z_b (interpolação log-linear em z; abaixo do 1º ponto, lei log)."""
    t = caso.tabela_entrada()
    z, u = np.asarray(t["z_b"], dtype=float), np.asarray(t["U"], dtype=float)
    ordem = np.argsort(z)
    z, u = z[ordem], u[ordem]
    lz = np.log(np.maximum(np.asarray(z_b, dtype=float), 1e-9))
    out = np.interp(lz, np.log(z), u)
    baixo = z_b < z[0]
    if baixo.any() and len(z) > 1:
        a = (u[1] - u[0]) / (np.log(z[1]) - np.log(z[0]))
        out[baixo] = u[0] + a * (lz[baixo] - np.log(z[0]))
    return out


def preparar(nome: str) -> dict:
    caso = aij.caso(nome)
    v, f = caso.geometria(B_VIRTUAL)
    v, f = np.asarray(v, dtype=float), np.asarray(f, dtype=int)
    pts = caso.pontos()[caso.pedestre]
    z_b = np.asarray(pts["z_b"], dtype=float)
    if "S" in pts:                                   # termistor / razão: velocidade escalar
        medido = np.asarray(pts["S"], dtype=float)
        sel = np.isfinite(medido)
        tipo = "escalar"
    else:                                            # fibras (B): |U,V| só no plano mais baixo com pontos
        z_ped = float(np.min(z_b[np.isclose(z_b, np.median(z_b))])) if np.isclose(z_b, np.median(z_b)).any() \
            else float(np.min(z_b))
        sel = np.isclose(z_b, z_ped)
        medido = np.hypot(np.asarray(pts["U"], dtype=float), np.asarray(pts["V"], dtype=float))
        tipo = "horizontal"
    z_m = float(np.median(z_b[sel])) * B_VIRTUAL
    s = Z_JIFTO / z_m
    H = float(v[:, 2].max()) * s
    vs = v * s
    lo, hi = vs.min(0), vs.max(0)
    dom = [float(lo[0] - MARGENS_H["antes"] * H), float(lo[1] - MARGENS_H["lados"] * H), 0.0,
           float(hi[0] + MARGENS_H["depois"] * H), float(hi[1] + MARGENS_H["lados"] * H), float(MARGENS_H["altura"] * H)]
    fator = u_tabela(caso, z_b) / float(u_tabela(caso, np.array([caso.z_ref_b]))[0])
    # medido ÷ U_ref no mesmo referencial do Arara (o termistor do D vem em m/s do túnel)
    ref = medido if (tipo == "escalar" and caso.s_normalizado) else medido / caso.u_h_tunel
    pontos = [{"i": int(i), "id": str(pts["id"][i]) if "id" in pts else str(i),
               "x": float(pts["x_b"][i] * B_VIRTUAL * s), "y": float(pts["y_b"][i] * B_VIRTUAL * s),
               "z": float(z_b[i] * B_VIRTUAL * s), "medido": float(ref[i]), "fator_entrada": float(fator[i])}
              for i in np.nonzero(sel)[0]]
    passo16 = 0.625 * s
    return {"nome": nome, "conjunto": caso.pedestre, "tipo": tipo, "escala": s, "H_m": H, "direcao": 270.0,
            "malhas": [[vs.round(4).tolist(), f.tolist(), "contexto"]], "dominio": dom,
            "livre": {"x_max": float(lo[0] - 1.0 * H), "y_abs_max": float(max(abs(lo[1]), abs(hi[1])))},
            "resolucoes": {"rel16": round(passo16, 3), "rel10": round(1.0 * s, 3)}, "pontos": pontos,
            "origem": "aij_casos (Eddy3D, CC BY 4.0); ferramentas/jifto/preparar_aij_casos.py"}


def main(nomes: list[str]) -> list[Path]:
    SAIDA.mkdir(parents=True, exist_ok=True)
    feitos = []
    for nome in nomes:
        d = preparar(nome)
        arq = SAIDA / f"{nome}.json"
        arq.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        dx, dy, dz = (d["dominio"][3] - d["dominio"][0], d["dominio"][4] - d["dominio"][1], d["dominio"][5])
        print(f"{nome}: escala ×{d['escala']:.3g}, H {d['H_m']:.1f} m, {len(d['pontos'])} pontos, domínio "
              f"{dx:.0f} × {dy:.0f} × {dz:.0f} m, resoluções {d['resolucoes']}", flush=True)
        feitos.append(arq)
    return feitos


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:] or PADRAO)
