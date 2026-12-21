"""Casos do AIJ no núcleo novo (5a2, opção B): túnel vazio (calibração única e portão, marco 3) e prédio (marco 4).
`--caso A..G` escolhe o caso (padrão A; os arquivos do A têm os nomes de antes, os outros levam _casoB etc.).

Uso (PowerShell): $env:PYTHONPATH="motor"; .venv\\Scripts\\python.exe ferramentas\\validar_vento_nucleo_aij.py calibrar
                  depois ... portao | predio (marco 4); --passo 0.625 roda em b/16 (arquivos com _b16)
Regras fixadas em docs/decisoes/5-vento-ia.md (marco 3): uma calibração só dos ganhos de σv e σw
(1/r_k, r_k = média de σ_k medido/alvo entre 0,125b e 2b); o portão roda com esses ganhos.
Desde 2026-12-17 a entrada nova é o padrão e tem ganhos fixos de σu, σv, σw (tunel_warp.GANHOS_ENTRADA_AIJ):
as outras etapas usam esses (não leem o json da calibração) e `calibrar` só os grava, sem rodar.
`--entrada-antiga` volta à entrada e à calibração de antes.
"""
import json
import sys
from pathlib import Path

import numpy as np

from arara.modulos.vento import aij, dominio, tunel_warp

SAIDA = Path(__file__).resolve().parents[1] / "resultados" / "vento"


def _json(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, dict):
        return {k: _json(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_json(v) for v in o]
    return o


def razoes(r: dict, de: float = 0.125, ate: float = 2.0) -> dict:
    m = (r["z_b"] >= de) & (r["z_b"] <= ate)
    return {c: float(np.mean(r["total"][f"s{c}"][m] / r[f"s{c}_ref"][m])) for c in "uvw"}


def portao(r: dict) -> dict:
    t, zb = r["total"], r["z_b"]
    mu = (zb >= 0.125) & (zb <= 3.5)
    ms = zb <= 2.0
    du = t["U"][mu] / r["U_ref"][mu] - 1
    ds = t["su"][ms] / r["su_ref"][ms] - 1
    drho = max(abs(r["rho_min"] - 1), abs(r["rho_max"] - 1))
    return {"U_desvio_max": float(np.abs(du).max()), "U_passa": bool(np.abs(du).max() <= 0.10),
            "su_desvio_max": float(np.abs(ds).max()), "su_passa": bool(np.abs(ds).max() <= 0.30),
            "rho_desvio_max": drho, "rho_passa": bool(drho <= 1e-3)}


def _correcao(suf: str):
    """Fatores da etapa `incidente` (None se ela não rodou: entrada = tabela, como antes)."""
    arq = SAIDA / f"nucleo_aij_vazio_incidente{suf}.json"
    return json.loads(arq.read_text(encoding="utf-8"))["correcao"] if arq.exists() else None


def _pausou(r: dict):
    """A rodada parou no prazo e gravou o checkpoint: sai com o código PAUSOU, sem gravar resultado."""
    if "interrompido" in r:
        print("PAUSOU no passo", r["interrompido"], "-> checkpoint", r["checkpoint"], flush=True)
        raise SystemExit(tunel_warp.PAUSOU)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("etapa", choices=["calibrar", "incidente", "portao", "predio"])
    ap.add_argument("--passo", type=float, default=None, help="m por célula (padrão: o do nível; 0.625 = b/16)")
    ap.add_argument("--rotulo", default="", help="sufixo extra dos arquivos (ex.: _v2), para não sobrescrever rodadas antigas")
    ap.add_argument("--passagens", type=float, default=None, help="predio: passagens no total (padrão 14 = 2 + 12)")
    ap.add_argument("--semente", type=int, default=0, help="predio: semente da turbulência de entrada (ruído entre rodadas)")
    ap.add_argument("--fachada", action="store_true", help="(padrão) lei de parede nas fachadas e no teto do prédio")
    ap.add_argument("--sem-fachada", action="store_true", help="bounce-back puro nas fachadas (como até a v3)")
    ap.add_argument("--fachada-toda", action="store_true",
                    help="lei de parede em todas as faces: beirais, quinas e a fileira do chão também (ruas estreitas)")
    ap.add_argument("--mistura-chao", type=float, default=None, metavar="CELULAS",
                    help="comprimento de mistura κz só até esta altura (células), caindo ao C_s no dobro dela")
    ap.add_argument("--escala-entrada", type=float, default=None, help="fator das escalas integrais da entrada (0.56 = semelhança com o protótipo 1:400)")
    ap.add_argument("--sgs", choices=["smagorinsky", "wale"], default=None, help="modelo de submalha do túnel")
    ap.add_argument("--filtro-entrada", choices=["gauss", "vk"], default=None,
                    help="correlação da turbulência de entrada em y e z (vk = von Kármán)")
    ap.add_argument("--t-vw", type=float, default=None, help="escala no tempo de v e w ÷ a de u (0.5 = isotrópica)")
    ap.add_argument("--zona-sigma", type=float, default=None, help="σ da zona de força, em H (padrão 0.3)")
    ap.add_argument("--ganhos", type=float, nargs=3, default=None,
                    help="incidente/portao/predio: ganhos σu σv σw no lugar dos da calibração (diagnóstico)")
    ap.add_argument("--zona-congelada", action="store_true", help="zona de força com o atraso do transporte (padrão)")
    ap.add_argument("--entrada-antiga", action="store_true",
                    help="entrada de até 2026-12-17 (gauss, t_vw 1, sem atraso, calibração de σv e σw); "
                         "as opções acima valem por cima dela")
    ap.add_argument("--cs", type=float, default=None, help="C_s do Smagorinsky no túnel (padrão 0.10)")
    ap.add_argument("--cs-quina", type=float, default=None,
                    help="C_s nas células de borda junto só ao prédio (faces, quinas, beirais); padrão = --cs")
    ap.add_argument("--amostra-chao", type=int, default=None,
                    help="camada de amostra do chão log (padrão 2; 3 ou 4 contra o descasamento da camada log)")
    ap.add_argument("--momentos", action="store_true",
                    help="predio: grava também u_i² e ν_t médios nas médias (.pt), para diagnosticar_quinas_aij.py")
    ap.add_argument("--margens", type=float, nargs=4, default=None, metavar=("ANTES", "DEPOIS", "LADOS", "ALTURA"),
                    help="margens do domínio em H (padrão 5 15 5 6, a recomendação do COST/AIJ); para a curva acerto × tempo")
    ap.add_argument("--caso", default="A", help="caso do AIJ (A..G; padrão A). Casos prontos: aij.CASOS")
    ap.add_argument("--de-novo-das-medias", action="store_true", help="predio: só refaz o pós-processamento")
    ap.add_argument("--device", default="cuda", help="--de-novo-das-medias: onde remontar o túnel (cpu dispensa a GPU)")
    a = ap.parse_args()
    if a.entrada_antiga:
        tunel_warp.entrada_antiga()
    if a.sgs is not None:
        tunel_warp.SGS = a.sgs
    if a.sem_fachada and a.fachada_toda:
        ap.error("--sem-fachada e --fachada-toda não combinam")
    tunel_warp.FACHADA = "toda" if a.fachada_toda else not a.sem_fachada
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
    if a.cs is not None:
        tunel_warp.CS = a.cs
    if a.cs_quina is not None:
        tunel_warp.CS_QUINA = a.cs_quina
    if a.amostra_chao is not None:
        tunel_warp.AMOSTRA_CHAO = a.amostra_chao
    if a.mistura_chao is not None:
        if a.sgs == "wale":
            ap.error("--mistura-chao não combina com --sgs wale")
        tunel_warp.MISTURA_CHAO = a.mistura_chao
    if a.margens is not None:
        dominio.MARGENS.update(zip(("antes", "depois", "lados", "altura"), a.margens))
    etapa = a.etapa
    sys.stdout.reconfigure(encoding="utf-8")
    caso = aij.caso(a.caso)
    suf = ("" if a.passo is None else f"_b{round(10.0 / a.passo)}") + caso.sufixo() + a.rotulo   # b = 10 m
    SAIDA.mkdir(parents=True, exist_ok=True)
    # salvar e retomar: se ARARA_PRAZO estiver definido (kernel do Kaggle), a rodada para antes do prazo e
    # grava este checkpoint; rodar de novo com o checkpoint na pasta continua de onde parou.
    ck = {"checkpoint": SAIDA / f"nucleo_aij_{etapa}_checkpoint{suf}.pt", "prazo": tunel_warp.prazo_do_ambiente()}
    fixos = tunel_warp.ganhos_fixos_aij()
    if etapa == "calibrar" and fixos is not None:
        r = {"ganhos_novos": list(fixos), "fixos": True,
             "origem": "tunel_warp.GANHOS_ENTRADA_AIJ (B2, 5-vento-ia.md); sem rodar"}
        (SAIDA / f"nucleo_aij_vazio_calibrar{suf}.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
        print("ganhos fixos da entrada nova (u, v, w):", r["ganhos_novos"])
        raise SystemExit(0)
    if etapa == "calibrar":
        r = tunel_warp.tunel_vazio_aij((1.0, 1.0, 1.0), passo=a.passo, caso=caso, **ck)
        _pausou(r)
        rz = razoes(r)
        r["razoes"] = rz
        r["ganhos_novos"] = [1.0, 1.0 / rz["v"], 1.0 / rz["w"]]
    elif etapa == "incidente":
        # correção única do perfil de entrada (escolha do usuário, 2026-12-09): com os ganhos da calibração,
        # U_in ← U_in·U_tabela/U_medido no prédio. Uma iteração só.
        g = a.ganhos or fixos or json.loads((SAIDA / f"nucleo_aij_vazio_calibrar{suf}.json").read_text(encoding="utf-8"))["ganhos_novos"]
        r = tunel_warp.tunel_vazio_aij(tuple(g), passo=a.passo, caso=caso, **ck)
        _pausou(r)
        r["razoes"] = razoes(r)
        r["portao_sem_correcao"] = portao(r)
        r["correcao"] = (np.asarray(r["U_ref"]) / np.asarray(r["total"]["U"])).tolist()
    elif etapa == "portao":
        g = a.ganhos or fixos or json.loads((SAIDA / f"nucleo_aij_vazio_calibrar{suf}.json").read_text(encoding="utf-8"))["ganhos_novos"]
        r = tunel_warp.tunel_vazio_aij(tuple(g), passo=a.passo, correcao=_correcao(suf), caso=caso, **ck)
        _pausou(r)
        r["razoes"] = razoes(r)
        r["portao"] = portao(r)
    else:
        g = a.ganhos or fixos or json.loads((SAIDA / f"nucleo_aij_vazio_calibrar{suf}.json").read_text(encoding="utf-8"))["ganhos_novos"]
        arq = SAIDA / f"nucleo_aij_predio_medias{suf}.pt"
        if a.de_novo_das_medias:
            import torch
            m = torch.load(arq, map_location=a.device)
            u2 = m.pop("u2", None)                     # momentos (--momentos): não são campos médios de u
            m.pop("nut", None), m.pop("nu", None)
            # o JSON da rodada guarda o que só a simulação sabe (MLUPS, passo, forma, ganhos...): fica; só o
            # pós-processamento (pontos, eixo, notas) é refeito por cima
            arq_json = SAIDA / f"nucleo_aij_predio{suf}.json"
            antigo = json.loads(arq_json.read_text(encoding="utf-8")) if arq_json.exists() else {}
            r = {"mlups": float("nan"), **antigo,
                 "passos": m.pop("passos", antigo.get("passos")), "segundos": m.pop("segundos", antigo.get("segundos")),
                 "rho_min": m.get("rho", (float("nan"),) * 2)[0], "rho_max": m.pop("rho", (float("nan"),) * 2)[1],
                 **tunel_warp.pos_predio(tunel_warp.tunel_aij(predio=True, passo=a.passo, correcao=_correcao(suf),
                                                              caso=caso, device=a.device),
                                         m, m.pop("caixa", None), caso, u2=u2)}
            if u2 is not None:
                r["momentos"] = True
        else:
            extra = {} if a.passagens is None else {"passagens": a.passagens}
            if a.momentos:
                extra["momentos"] = True
            r = tunel_warp.tunel_predio_aij(tuple(g), salvar=arq, passo=a.passo,
                                            correcao=_correcao(suf), semente=a.semente, caso=caso, **extra, **ck)
            if a.momentos:
                r["momentos"] = True
        _pausou(r)
        r["margens_H"] = dict(dominio.MARGENS)
        r["caso"] = caso.nome
        r["passagens_pedidas"] = a.passagens if a.passagens is not None else 14.0
        if "divergiu" not in r:
            r["notas"] = {h: tunel_warp.notas(r["pontos"], h, caso) for h in ("total", "metade1", "metade2")}
            r["X_w_b"] = {h: tunel_warp.recolamento(np.asarray(r["eixo_x_b"]), np.asarray(r["eixo_U"][h]),
                                                    caso.face_sotavento_b)
                          for h in ("total", "metade1", "metade2")}
            print(f"predio{suf}: {r['passos']} passos, {r['segundos']} s, {r['mlups']:.0f} MLUPS, "
                  f"rho {r['rho_min']:.4f}..{r['rho_max']:.4f}")
            pct = lambda c, v: v if c == "n" else (round(v * 100) if np.isfinite(v) else None)
            for h, n in r["notas"].items():
                print(h, {k: {c: pct(c, v) for c, v in d.items()} for k, d in n.items()},
                      f"X_w/b {r['X_w_b'][h]:.2f}")
        else:
            print("DIVERGIU", r["divergiu"])
        (SAIDA / f"nucleo_aij_predio{suf}.json").write_text(json.dumps(_json(r), indent=1), encoding="utf-8")
        raise SystemExit(1 if "divergiu" in r else 0)
    (SAIDA / f"nucleo_aij_vazio_{etapa}{suf}.json").write_text(json.dumps(_json(r), indent=1), encoding="utf-8")
    if "divergiu" in r:
        print("DIVERGIU", r["divergiu"])
        raise SystemExit(1)
    print(f"{etapa}: {r['passos']} passos, {r['segundos']:.0f} s, {r['mlups']:.0f} MLUPS, razões σ {r['razoes']}")
    for nome in ("total", "metade1", "metade2"):
        print(nome, "U/U_ref", np.round(r[nome]["U"] / r["U_ref"], 3).tolist())
        print(nome, "su/su_ref", np.round(r[nome]["su"] / r["su_ref"], 3).tolist())
    print("z_b", np.round(r["z_b"], 3).tolist())
    if etapa == "calibrar":
        print("ganhos novos (u, v, w):", r["ganhos_novos"])
    elif etapa == "incidente":
        print("portão sem correção:", r["portao_sem_correcao"])
        print("correção U_in:", np.round(r["correcao"], 3).tolist())
    else:
        print("portão:", r["portao"])
