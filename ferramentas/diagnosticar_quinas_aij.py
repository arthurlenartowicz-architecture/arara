"""Diagnóstico das quinas do prédio do AIJ (frente das quinas, 5-vento-ia.md) a partir das médias gravadas por
`validar_vento_nucleo_aij.py predio` (nucleo_aij_predio_medias*.pt; com `--momentos` também σ e ν_t).

Para cada arquivo, no eixo (y = 0, média das duas fileiras centrais) e em unidades de U_H (perfil de entrada a
2b, como `pos_predio`):
- telhado: U e W por altura acima do telhado (em células e em b) e x/b; X_r/b no telhado = onde U na 1ª célula
  volta a ser ≥ 0 depois do mínimo, medido da aresta de barlavento (experimento: 0,52);
- camada cisalhante que sai da aresta: σu máximo na vertical e a altura onde U = 0,5 (só com --momentos);
- ν_t / (U_H·Δ) nas 4 primeiras células acima do telhado e na quina (só com --momentos);
- chão a montante: U por célula contra a lei log (descasamento) e σw (só com --momentos);
- lados, a x = 0 (meio da face lateral), z = 0,125b e 1,25b: U e V por distância à face (bolha lateral).

Uso (PC): $env:PYTHONPATH="motor"; ..\\.venv\\Scripts\\python.exe ferramentas\\diagnosticar_quinas_aij.py resultados\\vento\\nucleo_aij_predio_medias_q0.pt ...
"""
from __future__ import annotations

import sys

import numpy as np
import torch

from arara.modulos.vento import aij, tunel_warp

XS = (-0.45, -0.35, -0.25, -0.1, 0.0, 0.1, 0.25, 0.4, 0.5)


def geometria(u: np.ndarray):
    """Índices do prédio na caixa (sólido = velocidade média exatamente 0) e células por b."""
    s = np.abs(u).sum(-1) == 0
    s[0] = False                                                   # camada fantasma do chão
    k, j, i = np.nonzero(s)
    g = {"k1": k.max(), "j0": j.min(), "j1": j.max(), "i0": i.min(), "i1": i.max()}
    g["nb"] = g["i1"] - g["i0"] + 1
    return g


def u_h(nb: int) -> float:
    b = aij.B_PADRAO
    t = tunel_warp.tunel_aij(passo=None if nb == 10 else b / nb)
    return float(t.perfil(2 * b))


def analisar(arq: str):
    m = torch.load(arq)
    u = m["total"].numpy().astype(np.float64)                     # (nz, ny, nx, 3), caixa
    g = geometria(u)
    nb, k1 = g["nb"], g["k1"]
    uh = u_h(nb)
    jc = (g["j0"] + g["j1"]) // 2                                  # fileiras centrais (nb par: jc e jc + 1)
    eixo = 0.5 * (u[:, jc] + u[:, jc + 1]) / uh                    # (nz, nx, 3)
    xc = (np.arange(u.shape[2]) + 0.5 - 0.5 * (g["i0"] + g["i1"] + 1)) / nb     # x/b do centro da célula
    ix = [int(np.argmin(np.abs(xc - x))) for x in XS]
    print(f"\n== {arq}  (b/{nb}, U_H {uh:.4f}, {m.get('passos')} passos)")
    print("   telhado, U/U_H no eixo; linhas = células acima do telhado (z − 2b em b); colunas x/b:")
    print("   " + " " * 12 + "".join(f"{xc[i]:+7.2f}" for i in ix))
    for dk in range(1, 6):
        k = k1 + dk
        print(f"   {dk} ({(dk - 0.5) / nb:.3f}b) " + "".join(f"{eixo[k, i, 0]:+7.2f}" for i in ix))
    print("   W/U_H:")
    for dk in range(1, 4):
        k = k1 + dk
        print(f"   {dk} ({(dk - 0.5) / nb:.3f}b) " + "".join(f"{eixo[k, i, 2]:+7.2f}" for i in ix))
    # recolamento no telhado: 1ª célula, da aresta de barlavento
    l1 = eixo[k1 + 1, g["i0"]:g["i1"] + 1, 0]
    xr = float("nan")
    if (l1 < 0).any():
        a = int(np.argmin(l1))
        for i in range(a, len(l1) - 1):
            if l1[i] < 0 <= l1[i + 1]:
                xr = (i + 0.5 + (-l1[i]) / (l1[i + 1] - l1[i])) / nb
                break
    print(f"   X_r/b no telhado (1ª célula, da aresta; exp 0,52): {xr:.2f}   U mín na 1ª célula {l1.min():+.2f}")
    if "u2" in m:
        u2 = m["u2"].numpy().astype(np.float64)
        e2 = 0.5 * (u2[:, jc] + u2[:, jc + 1]) / uh ** 2
        su = np.sqrt(np.maximum(e2[..., 0] - eixo[..., 0] ** 2, 0.0))
        print("   camada cisalhante: σu/U_H máx acima do telhado | altura (b) do máx | altura onde U = 0,5:")
        for i in ix:
            col = su[k1 + 1:k1 + 1 + nb, i]
            kk = int(np.argmax(col))
            uc = eixo[k1 + 1:k1 + 1 + nb, i, 0]
            z5 = next(((d + 0.5) / nb for d in range(len(uc)) if uc[d] >= 0.5), float("nan"))
            print(f"   x/b {xc[i]:+.2f}: σu {col[kk]:.3f} em {(kk + 0.5) / nb:.3f}b, U=0,5 em {z5:.3f}b")
        nut = m["nut"].numpy().astype(np.float64)
        nu = float(m["nu"])
        ne = 0.5 * (nut[:, jc] + nut[:, jc + 1])
        print(f"   1000·ν_t/(U_H·Δ) no eixo (ν molecular: {1000 * nu / uh:.3f}); linhas = células acima do telhado:")
        print("   " + " " * 12 + "".join(f"{xc[i]:+7.2f}" for i in ix))
        for dk in range(1, 5):
            k = k1 + dk
            print(f"   {dk} ({(dk - 0.5) / nb:.3f}b) " + "".join(f"{1000 * ne[k, i] / uh:7.2f}" for i in ix))
        i_ar = g["i0"] - 1                                         # a célula diagonal da aresta de barlavento
        print(f"   quina (x = −0,5b, 1ª célula acima e à frente): ν_t/(U_H·Δ) {ne[k1 + 1, i_ar] / uh:.3f}; "
              f"miolo da camada (x = −0,25b, máx em 1–4 células) {ne[k1 + 1:k1 + 5, ix[2]].max() / uh:.3f}")
    # chão a montante e longe do prédio (x = −1,75..−1,5b, |y| > 2,5b): U por célula contra a lei log com o z0 da
    # tabela, ajustada na 4ª célula (descasamento da camada log), e σw/U_H com --momentos
    nj = u.shape[1]
    lon = [j for j in range(nj) if abs((j + 0.5 - 0.5 * (g["j0"] + g["j1"] + 1)) / nb) > 2.5]
    il = slice(0, max(1, nb // 4))
    pu = u[:, lon][:, :, il, 0].mean((1, 2)) / uh
    z0 = 0.00053 / (aij.B_PADRAO / nb)                              # z0 da tabela (ajuste log), em células
    lei = [pu[4] * np.log((k - 0.5) / z0) / np.log(3.5 / z0) for k in range(1, 6)]
    print("   chão a montante, U/U_H nas células 1..5 | lei log (z0 da tabela, ajustada na 4ª): "
          + " ".join(f"{pu[k]:.3f}" for k in range(1, 6)) + " | " + " ".join(f"{v:.3f}" for v in lei))
    if "u2" in m:
        sw = np.sqrt(np.maximum(u2[:, lon][:, :, il, 2].mean((1, 2)) / uh ** 2 - (u[:, lon][:, :, il, 2].mean((1, 2)) / uh) ** 2, 0))
        print("   σw/U_H nas células 1..5 (tabela: 0,042 a 0,0625b; 0,052 a 0,125b; 0,068 a 0,25b): "
              + " ".join(f"{sw[k]:.3f}" for k in range(1, 6)) + f"  (células a {1 / nb:.4f}b)")
    # lados: meio da face lateral (x = 0), y > 0 e espelho
    ic = (g["i0"] + g["i1"]) // 2
    for zb in (0.125, 1.25):
        k = int(round(zb * nb + 0.5))
        ld = []
        for d in range(1, nb + 1):
            jp, jm = g["j1"] + d, g["j0"] - d
            uu = 0.25 * (u[k, jp, ic, 0] + u[k, jp, ic + 1, 0] + u[k, jm, ic, 0] + u[k, jm, ic + 1, 0]) / uh
            vv = 0.25 * (u[k, jp, ic, 1] + u[k, jp, ic + 1, 1] - u[k, jm, ic, 1] - u[k, jm, ic + 1, 1]) / uh
            ld.append((uu, vv))
        ld = np.array(ld)
        larg = next(((d + 0.5) / nb for d in range(nb) if ld[d, 0] >= 0 and (ld[:d, 0] < 0).any()), float("nan"))
        print(f"   lado x = 0, z = {zb}b: U nas células 1..{min(nb, 8)} da face "
              + " ".join(f"{v:+.2f}" for v in ld[:8, 0]) + f"  | largura da bolha {larg:.3f}b | V máx {ld[:, 1].max():+.2f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for a in sys.argv[1:]:
        analisar(a)
