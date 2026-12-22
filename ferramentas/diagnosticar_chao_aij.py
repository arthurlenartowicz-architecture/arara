"""Diagnóstico do vento junto ao chão (casos D e E do AIJ): quanto do erro nas ruas vem da entrada e da leitura na
1ª célula. Usa as médias e o túnel vazio já salvos (só CPU).

Uso (PowerShell): $env:PYTHONPATH="motor"; .venv\\Scripts\\python.exe ferramentas\\diagnosticar_chao_aij.py D-0 0.5 MEDIAS.pt INCIDENTE.json
1. Túnel vazio: U, σu e σw ÷ tabela, por altura (o `incidente`, sem a correção da entrada).
2. Com os prédios: U nas alturas da tabela (em b, iguais em todas as malhas), antes do bairro e nos quatro quartos dele.
3. Nos sensores, |ū| médio, R e acerto com várias leituras: a atual; a lei log a partir da 2ª e da 3ª célula (a 1ª
   é a menos confiável num LES com lei de parede); a 2ª e a 3ª célula sem descer (teto: o vento acima do sensor);
   e cada uma ÷ (U do vazio ÷ tabela) na altura do sensor (como se só o vento que chega estivesse errado). É um
   teto: o vazio é o sem correção da entrada, e a rodada com prédios já usa a entrada corrigida.
"""
import dataclasses
import json
import sys

import numpy as np
import torch

from arara.modulos.vento import aij, dominio, tunel_warp

MARGENS = {"antes": 3.0, "depois": 8.0, "lados": 3.0, "altura": 4.0}      # domínio reduzido da fila
ALTURAS_B = (0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.6, 1.0, 2.0)


def leituras(t, m: dict, caso, z0_b: float) -> dict[str, dict[str, np.ndarray]]:
    """{leitura: {conjunto: ū (3, N) ÷ U_H}} nos pontos do caso, com a simetria do pós-processamento oficial."""
    p_b = t.passo / aij.B_PADRAO
    pts = caso.pontos()

    def ler(k):
        novo = pts if k is None else {c: {**p, "z_b": np.full_like(p["z_b"], (k - 0.5) * p_b)} for c, p in pts.items()}
        cs = dataclasses.replace(caso, leitor_pontos=lambda: novo)
        return {c: r["total"] for c, r in tunel_warp.pos_predio(t, {"total": m["total"]}, m["caixa"], cs)["pontos"].items()}

    fora = {"atual": ler(None)}
    for k in (2, 3):
        cru = ler(k)
        desce = {c: np.log(p["z_b"] / z0_b + 1) / np.log((k - 0.5) * p_b / z0_b + 1) for c, p in pts.items()}
        fora[f"lei log da célula {k}"] = {c: v * desce[c] for c, v in cru.items()}
        fora[f"célula {k} sem descer"] = cru
    return fora


def notas(sim: np.ndarray, med: np.ndarray) -> str:
    return (f"|ū| {sim.mean():.3f}  R {np.corrcoef(sim, med)[0, 1]:.2f}  acerto {100 * aij.taxa_acerto(sim, med, d=0.25, w=0.08):.0f}%"
            f"  viés {np.mean(sim - med):+.3f}")


def main():
    nome, passo, arq_m, arq_i = sys.argv[1], float(sys.argv[2]), sys.argv[3], sys.argv[4]
    dominio.MARGENS.update(MARGENS)
    caso = aij.caso(nome)
    b = aij.B_PADRAO
    with open(arq_i, encoding="utf-8") as f:
        v = json.load(f)
    t = tunel_warp.tunel_aij(predio=True, passo=passo, caso=caso, correcao=v["correcao"], device="cpu")  # U_H da rodada
    tab, u_h_tab = caso.tabela_entrada(), caso.u_h_tunel
    z0_b = tunel_warp.ajuste_log(caso.entrada(b))[1] / b
    print(f"== {nome}, passo {passo} m; z0 = {z0_b:.1e} b = {z0_b * b / passo:.1e} células")

    zb, tot = np.asarray(v["z_b"]), v["total"]
    razao = np.asarray(tot["U"]) / np.asarray(v["U_ref"])
    print("1. túnel vazio ÷ tabela\n   z/b    célula  U     σu    σw    correção da entrada")
    for i, z in enumerate(zb):
        print(f"   {z:5.3f} {z * b / passo:6.2f}  {razao[i]:.2f}  {tot['su'][i] / v['su_ref'][i]:.2f}  "
              f"{tot['sw'][i] / v['sw_ref'][i]:.2f}  {v['correcao'][i]:.2f}")

    m = torch.load(arq_m, map_location="cpu")
    lt = leituras(t, m, caso, z0_b)                # primeiro: para se a malha da CPU não for a da rodada
    i0, i1, j0, j1, k1 = m["caixa"]
    ar = t.fluido.numpy()[i0:i1, j0:j1, :k1]
    sol = t.solido.numpy()[i0:i1, j0:j1, 1]
    u_h = float(t.perfil(caso.z_ref_b * b))
    ux = m["total"].numpy()[..., 0].transpose(2, 1, 0) / u_h
    xs, ys = np.flatnonzero(sol.any(1)), np.flatnonzero(sol.any(0))
    jy = slice(int(ys[0]), int(ys[-1]) + 1)
    c = np.linspace(xs[0], xs[-1] + 1, 5).astype(int)
    faixas = {"antes": slice(0, int(xs[0])), **{f"{i + 1}o quarto": slice(c[i], c[i + 1]) for i in range(4)}}
    zc = (np.arange(1, k1) - 0.5) * passo / b                                # centros das camadas de ar, em b
    print("2. com os prédios, U ÷ U_H (média no ar) por altura\n   z/b          " + " ".join(f"{z:5.2f}" for z in ALTURAS_B))
    print("   tabela       " + " ".join(f"{u:5.2f}" for u in np.interp(ALTURAS_B, tab["z_b"], tab["U"]) / u_h_tab))
    for f, sx in faixas.items():
        q = ar[sx, jy, 1:]
        n = q.sum((0, 1))
        med = np.where(n > 0, (ux[sx, jy, 1:] * q).sum((0, 1)) / np.maximum(n, 1), np.nan)
        print(f"   {f:12s} " + " ".join(f"{u:5.2f}" for u in np.interp(ALTURAS_B, zc, med)))

    pts = caso.pontos()
    for conj, p in pts.items():
        if conj in caso.verticais:              # vários z no conjunto: a leitura pela altura do sensor não se aplica
            continue
        med = (np.asarray(p["S"]) / (1.0 if caso.s_normalizado else u_h_tab) if "S" in p
               else np.sqrt(p["U"] ** 2 + p["V"] ** 2 + p["W"] ** 2) / u_h_tab)
        r = float(np.interp(p["z_b"].mean(), zb, razao))
        print(f"3. {conj}: n {len(med)}, sensor na célula {p['z_b'].mean() * b / passo:.2f}, medido {med.mean():.3f}, "
              f"vazio ÷ tabela {r:.2f}")
        for nome_l, d in lt.items():
            s = np.linalg.norm(d[conj], axis=0)
            print(f"   {nome_l:22s} {notas(s, med)}   ÷ {r:.2f}: {notas(s / r, med)}")
        if "U" in p:
            for i, comp in enumerate("UVW"):
                s, o = lt["atual"][conj][i], np.asarray(p[comp]) / u_h_tab
                print(f"   {comp}: média de |{comp}| simulada {np.abs(s).mean():.3f}, medida {np.abs(o).mean():.3f}, "
                      f"R {np.corrcoef(s, o)[0, 1]:.2f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
