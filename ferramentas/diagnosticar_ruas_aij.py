"""Diagnóstico das ruas (casos D e E do AIJ): perfis por camada dentro do bairro, das médias salvas do prédio (só CPU).

Uso (PowerShell): $env:PYTHONPATH="motor"; .venv\\Scripts\\python.exe ferramentas\\diagnosticar_ruas_aij.py D-0 1.0 MEDIAS.pt [...]
Para cada arquivo de `nucleo_aij_predio_medias*.pt` (com --momentos também σ e ν_t): médias horizontais nas células de
ar, por camada, em faixas de x (antes do bairro e quatro quartos dele), com U ÷ U_H, σu e σw ÷ U_H e ν_t ÷ (U_H·Δ);
|ū| médio nos termistores por tipo de rua (células livres à volta em x e em y).
"""
import sys

import numpy as np
import torch

from arara.modulos.vento import aij, dominio, tunel_warp

MARGENS = {"antes": 3.0, "depois": 8.0, "lados": 3.0, "altura": 4.0}      # domínio reduzido da fila


def faixas(sol2d: np.ndarray) -> dict[str, slice]:
    xs = np.flatnonzero(sol2d.any(1))
    a, b = int(xs[0]), int(xs[-1]) + 1
    c = np.linspace(a, b, 5).astype(int)
    return {"antes": slice(max(0, a - 5), a), **{f"{i + 1}o quarto": slice(c[i], c[i + 1]) for i in range(4)}}


def main():
    nome, passo, arquivos = sys.argv[1], float(sys.argv[2]), sys.argv[3:]
    dominio.MARGENS.update(MARGENS)
    caso = aij.caso(nome)
    t = tunel_warp.tunel_aij(predio=True, passo=passo, caso=caso, device="cpu")
    tab = caso.tabela_entrada()
    for arq in arquivos:
        m = torch.load(arq, map_location="cpu")
        i0, i1, j0, j1, k1 = m["caixa"]
        ar = t.fluido.numpy()[i0:i1, j0:j1, :k1]
        sol = t.solido.numpy()[i0:i1, j0:j1, :k1]
        u_h = float(t.perfil(caso.z_ref_b * aij.B_PADRAO))
        u = m["total"].numpy().transpose(2, 1, 0, 3) / u_h                    # (nx, ny, nz, 3)
        var = None if "u2" not in m else np.maximum(m["u2"].numpy().transpose(2, 1, 0, 3) / u_h ** 2 - u * u, 0)
        nut = None if "nut" not in m else m["nut"].numpy().transpose(2, 1, 0) / u_h
        ys = np.flatnonzero(sol[:, :, 1].any(0))
        jy = slice(int(ys[0]), int(ys[-1]) + 1)
        print(f"\n== {arq}\nU da tabela em z = 0,5 1,5 2,5 4,5 células:",
              np.round(np.interp((np.array([.5, 1.5, 2.5, 4.5])) * passo / aij.B_PADRAO, tab["z_b"], tab["U"])
                       / caso.u_h_tunel, 3))
        for f, sx in faixas(sol[:, :, 1]).items():
            print(f"{f}:  k   U    |ū|   σu    σw   ν_t")
            for k in (1, 2, 3, 4, 5, 6, 8, 10, 15, 20):
                a = ar[sx, jy, k]
                md = lambda c: float(c[sx, jy, k][a].mean())
                lin = [md(u[..., 0]), md(np.linalg.norm(u, axis=-1))]
                lin += [float("nan")] * 2 if var is None else [np.sqrt(md(var[..., 0])), np.sqrt(md(var[..., 2]))]
                lin += [float("nan") if nut is None else md(nut)]
                print(f"   {k:3d} " + " ".join(f"{v:6.3f}" for v in lin[:4]) + f" {lin[4]:8.5f}")
        pts = caso.pontos()
        res = tunel_warp.pos_predio(t, {"total": m["total"]}, m["caixa"], caso)["pontos"]
        for conj, p in pts.items():
            if "S" not in p:
                continue
            i = np.floor((p["x_b"] * aij.B_PADRAO - t.origem[0]) / passo).astype(int)
            j = np.floor((p["y_b"] * aij.B_PADRAO - t.origem[1]) / passo).astype(int)
            s = t.solido.numpy()[:, :, 1]
            livre_x = np.array([not s[max(0, a - 8):a + 9, b].any() for a, b in zip(i, j)])
            livre_y = np.array([not s[a, max(0, b - 8):b + 9].any() for a, b in zip(i, j)])
            v, o = np.linalg.norm(res[conj]["total"], axis=0), res[conj]["ref_s"]
            for tipo, q in (("ao longo", livre_x & ~livre_y), ("transversal", ~livre_x & livre_y),
                            ("cruzamento/aberto", livre_x & livre_y), ("entre quadras", ~livre_x & ~livre_y)):
                if q.any():
                    print(f"{conj}, {tipo}: n {q.sum()}, simulado {v[q].mean():.3f}, medido {o[q].mean():.3f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
