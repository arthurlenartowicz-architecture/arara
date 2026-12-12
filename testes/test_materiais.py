"""Etapa 4g1: biblioteca de materiais e construções (sem GPU).

Validação:
- regime permanente (U, CT, atraso) contra os exemplos C.1 e C.2 do Anexo C da NBR 15220-2:2005
  e as coberturas homogêneas do catálogo do LabEEE (2010);
- regime periódico (ISO 13786) contra uma simulação numérica independente (diferenças finitas,
  Euler implícito, 1 mm × 60 s) com temperatura externa senoidal.
"""
import json
import math
from pathlib import Path

import numpy as np
import pytest

from arara.nucleo.materiais import Biblioteca, Camada, Construcao, ErroMaterial, Secao

REF = json.loads((Path(__file__).parent / "referencias" / "materiais" / "gabaritos.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def bib():
    return Biblioteca.carregar()


def test_biblioteca_carrega_tudo(bib):
    for i in bib.construcoes():
        r = bib.construcao(i).resumo()
        assert r["U"] > 0 and r["CT"] > 0 and 0 < r["decremento"] <= 1
    for i in bib.vidros():
        v = bib.vidro(i)
        assert 0 < v.FS < 1 and 0 < v.tau_vis < 1 and v.U > 0
    for el in ("parede", "cobertura", "piso_solo", "piso_interno", "vidro"):
        assert bib.padrao(el) is not None


def test_padroes_sao_brasileiros(bib):
    assert not any(v.startswith("honeybee") for v in bib.padroes.values())


@pytest.mark.parametrize("cid", ["parede_tijolo_macico", "parede_bloco_concreto_colado"])
def test_nbr15220_anexo_c(bib, cid):
    g = REF["nbr15220_2_anexo_c"][cid]
    c = bib.construcao(cid)
    assert c.resistencia_termica() == pytest.approx(g["Rt"], abs=6e-4)
    assert c.resistencia_total() == pytest.approx(g["RT"], abs=6e-4)
    assert c.transmitancia() == pytest.approx(g["U"], abs=0.006)
    assert c.capacidade_termica() == pytest.approx(g["CT"], rel=0.01)
    assert c.atraso_nbr() == pytest.approx(g["atraso"], abs=0.05)


def test_nbr15220_c1_termos_do_atraso(bib):
    """B0, B1 e B2 do exemplo C.1 (camada externa = reboco de 2 cm)."""
    c = bib.construcao("parede_tijolo_macico")
    g = REF["nbr15220_2_anexo_c"]["parede_tijolo_macico"]
    rt, ct, ext = c.resistencia_termica(), c.capacidade_termica(), c._camada_externa()
    b0 = ct - ext.capacidade
    b1 = 0.226 * b0 / rt
    b2 = 0.205 * ext.lam * ext.rho * ext.c / 1000 / rt * (ext.resistencia - (rt - ext.resistencia) / 10)
    assert b0 == pytest.approx(g["B0"], rel=0.01)
    assert b1 == pytest.approx(g["B1"], rel=0.01)
    assert b2 == pytest.approx(g["B2"], rel=0.01)


@pytest.mark.parametrize("cid", list(k for k in REF["labeee_2010"] if k != "fonte"))
def test_catalogo_labeee(bib, cid):
    g = REF["labeee_2010"][cid]
    c = bib.construcao(cid)
    assert c.transmitancia() == pytest.approx(g["U"], rel=0.01)
    assert c.capacidade_termica() == pytest.approx(g["CT"], rel=0.005)


def test_atraso_homogeneo_expressoes_10_e_11(bib):
    """Concreto maciço 10 cm: 1,382·e·√(ρc/3,6λ) = 0,7284·√(Rt·CT) ≈ 2,7 h."""
    c = bib.construcao("parede_concreto_10")
    esperado = 1.382 * 0.10 * math.sqrt(2400 * 1.0 / (3.6 * 1.75))
    assert c.atraso_nbr() == pytest.approx(esperado, rel=1e-3)
    assert esperado == pytest.approx(2.70, abs=0.01)


def test_equivalente_preserva_u_e_ct(bib):
    for cid in bib.construcoes():
        c = bib.construcao(cid)
        if "equivalente" in bib.dados["construcoes"][cid]:
            hom = Construcao("x", "x", c.tipo, [Secao(1.0, c.camadas_homogeneas())], c.rsi, c.rse)
            assert hom.transmitancia() == pytest.approx(c.referencia["U"], rel=1e-9)
            assert hom.capacidade_termica() == pytest.approx(c.referencia["CT"], rel=1e-9)


def test_secoes_viram_homogeneas_com_mesmo_rt_e_ct(bib):
    c = bib.construcao("parede_tijolo_macico")
    hom = Construcao("x", "x", c.tipo, [Secao(1.0, c.camadas_homogeneas())], c.rsi, c.rse)
    assert hom.resistencia_termica() == pytest.approx(c.resistencia_termica(), rel=1e-12)
    assert hom.capacidade_termica() == pytest.approx(c.capacidade_termica(), rel=1e-12)


def test_weber_modelo_equivalente():
    """O modelo equivalente do bloco de 6 furos de Weber et al. (2017) dá U ≈ 2,68 (NBR)."""
    g = REF["weber_2017"]
    camadas = [Camada(e, lam, rho, c) for e, lam, rho, c in g["camadas"]]
    c = Construcao("w", "w", "parede", [Secao(1.0, camadas)], {"horizontal": 0.13}, 0.04)
    assert c.transmitancia() == pytest.approx(g["U_nbr"], rel=0.01)
    assert c.capacidade_termica() == pytest.approx(g["CT_equivalente"], rel=0.01)


def test_equivalente_incompativel_da_erro(bib):
    d = json.loads(json.dumps(bib.dados))
    d["construcoes"]["parede_bloco_ceramico_9"]["equivalente"]["CT"] = 500
    with pytest.raises(ErroMaterial):
        Biblioteca(d).construcao("parede_bloco_ceramico_9")


def test_camara_de_ar_tabela_b1(bib):
    assert bib.r_camara(0.05, "alta", "horizontal") == 0.16   # exemplo C.2
    assert bib.r_camara(0.10, "alta", "descendente") == 0.21
    assert bib.r_camara(0.10, "baixa", "descendente") == 0.61


def test_fator_solar_opaco(bib):
    c = bib.construcao("parede_bloco_ceramico_9")
    assert c.fator_solar_opaco(0.5) == pytest.approx(4 * c.transmitancia() * 0.5, rel=1e-12)


# ---------------------------------------------------------------- ISO 13786 × diferenças finitas
def _periodico_fd(camadas, rsi, rse, periodo_h=24.0, dx=0.001, dt=60.0, dias=12):
    """Amplitude e atraso (h) do fluxo que entra no ambiente com θe = sen(2πt/T) e θi = 0."""
    lam, cap, dxs = [], [], []
    for c in camadas:
        if c.camara:
            lam.append(None)
            cap.append(0.0)
            dxs.append(c.resistencia)          # resistência pura
            continue
        n = max(4, int(round(c.e / dx)))
        for _ in range(n):
            lam.append(c.lam)
            cap.append(c.rho * c.c * c.e / n)
            dxs.append(c.e / n)
    m = len(lam)
    # nó no meio de cada fatia; resistência entre nós vizinhos = meia fatia + meia fatia
    rmeia = [(d / 2 / l) if l is not None else d / 2 for d, l in zip(dxs, lam)]
    k = np.zeros((m, m))
    g_e, g_i = 1 / (rse + rmeia[0]), 1 / (rsi + rmeia[-1])
    k[0, 0] += g_e
    k[-1, -1] += g_i
    for j in range(m - 1):
        g = 1 / (rmeia[j] + rmeia[j + 1])
        k[j, j] += g
        k[j + 1, j + 1] += g
        k[j, j + 1] -= g
        k[j + 1, j] -= g
    capv = np.array(cap)
    # câmaras sem massa: massa mínima para a matriz não ficar singular no passo implícito
    capv = np.where(capv > 0, capv, 1e-3)
    a = np.diag(capv / dt) + k
    ainv = np.linalg.inv(a)
    t_per = periodo_h * 3600
    passos = int(round(t_per / dt))
    x = np.zeros(m)
    ts, qs = [], []
    for s in range(passos * dias):
        t = (s + 1) * dt
        b = capv / dt * x
        b[0] += g_e * math.sin(2 * math.pi * t / t_per)
        x = ainv @ b
        if s >= passos * (dias - 1):
            ts.append(t)
            qs.append(g_i * x[-1])            # fluxo para o ar interno (θi = 0)
    ts, qs = np.array(ts), np.array(qs)
    w = 2 * math.pi / t_per
    a_s, a_c = 2 * np.mean(qs * np.sin(w * ts)), 2 * np.mean(qs * np.cos(w * ts))
    amp = math.hypot(a_s, a_c)
    atraso = (-math.atan2(a_c, a_s) / w / 3600) % periodo_h
    return amp, atraso


@pytest.mark.parametrize("cid", ["parede_concreto_10", "cobertura_telha_ceramica_laje",
                                 "parede_bloco_ceramico_9", "honeybee_parede"])
def test_iso13786_contra_diferencas_finitas(bib, cid):
    c = bib.construcao(cid)
    iso = c.iso13786()
    from arara.nucleo.materiais import FLUXO
    amp, atraso = _periodico_fd(c.camadas_homogeneas(), c.rsi[FLUXO[c.tipo]], c.rse)
    assert amp == pytest.approx(iso["transmitancia_periodica"], rel=0.01)
    assert atraso == pytest.approx(iso["atraso"], abs=0.05)


# ---------------------------------------------------------------- biblioteca ampliada
def test_tamanho_da_biblioteca(bib):
    assert len(bib.materiais) >= 350 and len(bib.construcoes()) >= 60 and len(bib.vidros()) >= 250
    for d in list(bib.materiais.values()) + list(bib._construcoes.values()) + list(bib._vidros.values()):
        assert d.get("fonte"), d


def test_ashrae_1145_r_medio_publicado(bib):
    """Paredes compostas do ASHRAE 1145-RP: Rt das camadas = R médio publicado (≤ 1,5%)."""
    n = 0
    for cid in bib.construcoes():
        c = bib.construcao(cid)
        if "R_medio_publicado" in c.referencia:
            assert c.resistencia_termica() == pytest.approx(c.referencia["R_medio_publicado"], rel=0.015), cid
            n += 1
    assert n == 12


def test_labeee_equivalentes_reproduzem_o_catalogo(bib):
    n = 0
    for cid in bib.construcoes():
        c = bib.construcao(cid)
        if "equivalente" in bib.dados["construcoes"].get(cid, {}):
            assert c.transmitancia() == pytest.approx(c.referencia["U"], rel=1e-9), cid
            assert c.capacidade_termica() == pytest.approx(c.referencia["CT"], rel=1e-9), cid
            n += 1
    assert n == 26     # 17 paredes + 9 coberturas do catálogo


def test_vidro_padrao_igual_ao_energyplus(bib):
    v, ep = bib.vidro("vidro_simples_incolor_6"), bib.vidro("ep_sgl_clr_6mm")
    assert (v.U, v.FS, v.tau_vis) == (ep.U, ep.FS, ep.tau_vis)


def test_cb3e_transcricao(bib):
    amostra = {k: v for k, v in REF["cb3e_2015_amostra"].items() if k.isdigit()}
    for k, g in amostra.items():
        (vid,) = [i for i in bib.vidros() if i.startswith(f"cb3e_{int(k):02d}_")]
        v = bib.vidro(vid)
        assert (v.tau_vis, v.rho_vis, v.FS, v.U) == (g["tau_vis"], g["rho_vis"], g["FS"], g["U"]), vid


def test_vidros_fisicamente_coerentes(bib):
    for i in bib.vidros():
        v = bib.vidro(i)
        assert 0 < v.tau_vis < 1 and 0 < v.FS < 1 and 0.3 < v.U < 6.5, i
        if v.tau_sol is not None:
            assert v.tau_sol <= v.FS + 0.02, i      # FS = τ_sol + parte absorvida que entra
