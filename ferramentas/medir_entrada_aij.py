"""Turbulência que CHEGA ao prédio no túnel vazio do AIJ: σ, escalas integrais e espectro de u, v, w,
comparados com von Kármán nas escalas do experimento (5-vento-ia.md, "turbulência de entrada: espectro").

Grava séries no tempo (a cada par de passos) em dois planos x: o fim da zona de força (o que o gerador
entrega) e o centro do prédio (o que chega), em algumas alturas e em todo y. Calcula, por componente e altura:
- σ ÷ U_H;
- L_x (Taylor: integral da autocorrelação no tempo até o 1º zero × U local) e L_y (correlação em y), em b;
- espectro (Welch, média em y) e a fração da variância por faixa de comprimento de onda λ = U/f;
- as mesmas frações para von Kármán com ^xL_u = 0,56 × fórmula do AIJ (semelhança 1:400) e
  ^xL_v = ^xL_w = ½·^xL_u (isotropia), na mesma faixa de frequências que a série resolve.

Uso (PowerShell, na raiz): $env:PYTHONPATH="motor"; .venv\\Scripts\\python.exe ferramentas\\medir_entrada_aij.py --rotulo _base
  opções do gerador: --escala-entrada 0.56 --filtro-entrada vk --t-vw 0.5 --zona-sigma 0.1 --zona-congelada
Saída: resultados/vento/entrada_espectro{rotulo}.json (fora do git).
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

SAIDA = Path(__file__).resolve().parents[1] / "resultados" / "vento"
Z_B = (0.125, 0.25, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
FAIXAS_B = (4.0, 2.0, 1.0, 0.5)              # λ/b: > 4, 2–4, 1–2, 0,5–1, < 0,5
SEGMENTO = 1024                              # amostras por janela do Welch


# ---------- análise (numpy puro; testada em testes/test_vento_entrada_espectro.py) ----------
def escala_tempo(s: np.ndarray, dt: float) -> float:
    """Escala integral no tempo de séries (..., N): ∫R até o 1º zero (regra do trapézio), média das séries."""
    x = s - s.mean(-1, keepdims=True)
    n = x.shape[-1]
    f = np.fft.rfft(x, 2 * n, axis=-1)
    r = np.fft.irfft(np.abs(f) ** 2, axis=-1)[..., :n].reshape(-1, n).mean(0)
    r = r / r[0]
    z = int(np.argmax(r <= 0)) if (r <= 0).any() else n // 2
    return float((r[:z].sum() - 0.5) * dt)


def escala_periodica(s: np.ndarray, eixo: int) -> float:
    """Escala integral (em amostras) ao longo de um eixo periódico, ∫R até o 1º zero."""
    x = np.moveaxis(s - s.mean(eixo, keepdims=True), eixo, -1)
    n = x.shape[-1]
    r = np.fft.irfft(np.abs(np.fft.rfft(x, axis=-1)) ** 2, n, axis=-1).reshape(-1, n).mean(0)
    r = r / r[0]
    z = int(np.argmax(r[: n // 2] <= 0)) if (r[: n // 2] <= 0).any() else n // 2
    return float(r[:z].sum() - 0.5)


def welch(s: np.ndarray, dt: float, seg: int = SEGMENTO) -> tuple[np.ndarray, np.ndarray]:
    """PSD unilateral (f > 0) média de séries (..., N), janela de Hann, 50% de sobreposição;
    Σ PSD·df ≈ variância."""
    x = (s - s.mean(-1, keepdims=True)).reshape(-1, s.shape[-1])
    seg = min(seg, x.shape[-1])
    w = np.hanning(seg)
    passos = range(0, x.shape[-1] - seg + 1, seg // 2)
    p = np.zeros(seg // 2 + 1)
    for i in passos:
        p += (np.abs(np.fft.rfft(x[:, i:i + seg] * w, axis=-1)) ** 2).mean(0)
    p *= 2 * dt / ((w * w).sum() * len(passos))
    f = np.fft.rfftfreq(seg, dt)
    return f[1:], p[1:]


def vk(f: np.ndarray, L: float, U: float, comp: str) -> np.ndarray:
    """f·S(f)/σ² de von Kármán (L e U nas mesmas unidades; f em 1/tempo)."""
    n = f * L / U
    if comp == "u":
        return 4 * n / (1 + 70.8 * n * n) ** (5 / 6)
    return 4 * n * (1 + 755.2 * n * n) / (1 + 283.2 * n * n) ** (11 / 6)


def fracoes(f: np.ndarray, fs: np.ndarray, U: float, b: float) -> list[float]:
    """Frações de Σ(f·S)·dln f por faixa de λ/b (FAIXAS_B), de λ grande para pequeno. `fs` = f·S."""
    lam = U / f / b
    dl = np.gradient(np.log(f))
    e = fs * dl
    bordas = (np.inf,) + FAIXAS_B + (0.0,)
    tot = e.sum()
    return [float(e[(lam <= bordas[i]) & (lam > bordas[i + 1])].sum() / tot) for i in range(len(bordas) - 1)]


def analisar(series: np.ndarray, U: np.ndarray, dt: float, b_cel: float, u_h: float,
             lx_ref_cel: np.ndarray) -> dict:
    """series (N, nzsel, ny, 3) em unidades da grade; U (nzsel,) média local; dt em passos; b_cel = b em
    células; lx_ref_cel (nzsel,) ^xL_u de referência em células. Devolve tabelas por altura e componente."""
    out = {"sigma": [], "Lx_b": [], "Ly_b": [], "fracoes": [], "fracoes_vk": [], "espectro": []}
    for k in range(series.shape[1]):
        lin = {c: {} for c in ("sigma", "Lx_b", "Ly_b", "fracoes", "fracoes_vk", "espectro")}
        for i, c in enumerate("uvw"):
            s = series[:, k, :, i].T                                     # (ny, N)
            lin["sigma"][c] = float(s.std(-1).mean() / u_h)
            lin["Lx_b"][c] = escala_tempo(s, dt) * float(U[k]) / b_cel
            lin["Ly_b"][c] = escala_periodica(series[:, k, :, i], 1) / b_cel
            f, p = welch(s, dt)
            fs = f * p
            lin["fracoes"][c] = fracoes(f, fs, float(U[k]), b_cel)
            L = lx_ref_cel[k] * (1.0 if c == "u" else 0.5)
            lin["fracoes_vk"][c] = fracoes(f, vk(f, L, float(U[k]), c), float(U[k]), b_cel)
            m = np.unique(np.geomspace(1, len(f), 40).astype(int)) - 1     # pontos em escala log
            var = float(p.sum() * (f[1] - f[0]))
            lin["espectro"][c] = {"lambda_b": (float(U[k]) / f[m] / b_cel).tolist(),
                                  "fS_var": (fs[m] / var).tolist(),
                                  "vk": vk(f[m], L, float(U[k]), c).tolist()}
        for c in lin:
            out[c].append(lin[c])
    return out


# ---------- simulação ----------
def medir(a) -> dict:
    import torch
    import warp as wp

    from arara.modulos.vento import aij, entrada, tunel_warp

    b = aij.B_PADRAO
    t = tunel_warp.tunel_aij(passo=a.passo)
    sim, info = tunel_warp.preparar(t, tuple(a.ganhos), a.semente)
    nx, ny, nz = t.forma
    b_cel = b / t.passo
    sigma = max(tunel_warp.ZONA_SIGMA_MIN, tunel_warp.ZONA_SIGMA_H * t.altura / t.passo)
    ix = [int(round(7 * sigma)), int(round((0.0 - t.origem[0]) / t.passo - 0.5))]     # fim da zona, prédio
    ks = [int(round(zb * b / t.passo + 0.5)) for zb in Z_B]
    u_h = float(t.perfil(2 * b))
    passagem = int(math.ceil(nx / float(t.perfil(t.altura))))
    sim.avancar(int(passagem * a.transiente) // 2 * 2)
    dados = torch.zeros((a.amostras, 2, len(ks), ny, 3), device="cuda", dtype=torch.float32)
    kk = torch.as_tensor(ks, device="cuda")
    xx = torch.as_tensor(ix, device="cuda")
    t0 = time.perf_counter()
    for n in range(a.amostras):
        sim.avancar(2)
        sim._macros()
        u = wp.to_torch(sim._u).view(nz, ny, nx, 3)
        dados[n] = u.index_select(0, kk).index_select(2, xx).permute(2, 0, 1, 3)
    torch.cuda.synchronize()
    seg = time.perf_counter() - t0
    if not torch.isfinite(dados).all():
        return {**info, "divergiu": f"{sim.passos} passos"}
    d = dados.cpu().numpy().astype(np.float64)
    zm = np.array([(k - 0.5) * t.passo for k in ks])
    lx_ref = entrada.escala_x(zm).numpy() * 0.56 / t.passo                     # células
    fe = tunel_warp.ESCALA_ENTRADA_AIJ
    r = {**info, "passos": sim.passos, "segundos_amostras": seg, "z_b": list(Z_B), "x_planos_celulas": ix,
         "opcoes": {"escala_entrada": fe, "filtro": tunel_warp.FILTRO_ENTRADA_AIJ,
                    "t_vw": tunel_warp.T_VW_ENTRADA_AIJ, "zona_sigma_H": tunel_warp.ZONA_SIGMA_H,
                    "zona_congelada": tunel_warp.ZONA_CONGELADA,
                    "zona_sigma_celulas": sigma, "ganhos": list(a.ganhos), "semente": a.semente},
         "pedido": {"Lx_u_b": (fe * entrada.escala_x(zm).numpy() / b).tolist(),
                    "Lyz_b": fe * float(entrada.escala_x(10.0)) / 3 / b},
         "referencia": {"Lx_u_b": (lx_ref / b_cel).tolist(), "Lx_vw_b": (0.5 * lx_ref / b_cel).tolist(),
                        **{f"s{c}": (np.interp(Z_B, aij._ler("caso_a_entrada.csv")["z_b"],
                                               aij._ler("caso_a_entrada.csv")[f"s{c}"]) / aij.U_H_TUNEL).tolist()
                           for c in "uvw"}},
         "faixas_lambda_b": [">4", "2-4", "1-2", "0.5-1", "<0.5"]}
    for j, nome in enumerate(("zona", "predio")):
        U = d[:, j, :, :, 0].mean((0, 2))
        r[nome] = {"U": (U / u_h).tolist(), **analisar(d[:, j], U, 2.0, b_cel, u_h, lx_ref)}
    return r


def resumo(r: dict) -> str:
    linhas = [f"opções {r['opcoes']}"]
    for nome in ("zona", "predio"):
        p = r[nome]
        linhas.append(f"--- {nome}")
        for k, zb in enumerate(r["z_b"]):
            s = " ".join(f"σ{c} {p['sigma'][k][c]:.3f}/{r['referencia'][f's{c}'][k]:.3f}" for c in "uvw")
            lx = " ".join(f"Lx{c} {p['Lx_b'][k][c]:.2f}" for c in "uvw")
            ly = " ".join(f"Ly{c} {p['Ly_b'][k][c]:.2f}" for c in "uvw")
            fr = " ".join(f"{c}<1b {sum(p['fracoes'][k][c][3:]):.3f}/{sum(p['fracoes_vk'][k][c][3:]):.3f}"
                          for c in "uvw")
            linhas.append(f"z/b {zb:5.3f} | {s} | {lx} (ref u {r['referencia']['Lx_u_b'][k]:.2f}) | {ly} | {fr}")
    return "\n".join(linhas)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--passo", type=float, default=None, help="m por célula (padrão b/10)")
    ap.add_argument("--rotulo", default="", help="sufixo do arquivo de saída")
    ap.add_argument("--ganhos", type=float, nargs=3, default=None,
                    help="ganhos σu σv σw (padrão: os fixos da entrada nova; com --entrada-antiga, os da v3 b/10)")
    ap.add_argument("--semente", type=int, default=0)
    ap.add_argument("--transiente", type=float, default=2.0, help="passagens antes de amostrar")
    ap.add_argument("--amostras", type=int, default=8192, help="amostras (uma a cada 2 passos)")
    ap.add_argument("--escala-entrada", type=float, default=None)
    ap.add_argument("--filtro-entrada", choices=["gauss", "vk"], default=None)
    ap.add_argument("--t-vw", type=float, default=None)
    ap.add_argument("--zona-sigma", type=float, default=None)
    ap.add_argument("--zona-congelada", action="store_true", help="zona de força com o atraso do transporte (padrão)")
    ap.add_argument("--entrada-antiga", action="store_true", help="entrada de até 2026-12-17 (gauss, t_vw 1, sem atraso)")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    from arara.modulos.vento import tunel_warp

    if a.entrada_antiga:
        tunel_warp.entrada_antiga()
    if a.escala_entrada is not None:
        tunel_warp.ESCALA_ENTRADA_AIJ = a.escala_entrada
    if a.filtro_entrada is not None:
        tunel_warp.FILTRO_ENTRADA_AIJ = a.filtro_entrada
    if a.t_vw is not None:
        tunel_warp.T_VW_ENTRADA_AIJ = a.t_vw
    if a.zona_sigma is not None:
        tunel_warp.ZONA_SIGMA_H = a.zona_sigma
    if a.zona_congelada:
        tunel_warp.ZONA_CONGELADA = True
    if a.ganhos is None:
        a.ganhos = tunel_warp.ganhos_fixos_aij() or (1.0, 1.48, 2.07)
    r = medir(a)
    SAIDA.mkdir(parents=True, exist_ok=True)
    suf = ("" if a.passo is None else f"_b{round(10.0 / a.passo)}") + a.rotulo
    (SAIDA / f"entrada_espectro{suf}.json").write_text(json.dumps(r, indent=1, default=float), encoding="utf-8")
    if "divergiu" in r:
        print("DIVERGIU", r["divergiu"])
        raise SystemExit(1)
    print(resumo(r))
