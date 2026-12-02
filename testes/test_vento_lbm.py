"""5a1: o LBM (XLB, backend Warp) contra a cavidade de Ghia et al. (1982) e Poiseuille.

Cada simulação roda num processo isolado (`lbm.rodar_isolado`): o XLB reaproveita kernels entre
configurações de contorno diferentes no mesmo processo (ver o topo de `modulos/vento/lbm.py`).
"""
import numpy as np
import pytest

from otimiza.modulos.vento import casos
from otimiza.modulos.vento.lbm import assinatura, nu_de, omega_de, rodar_isolado
from testes.referencias import PASTA, carregar

# Critérios (velocidades ÷ tampa, n = 129, contra as tabelas I e II de Ghia): o medido na 5a1
# com folga de ~15%. O erro do LBM cai à metade com n = 257 (teste de convergência abaixo).
CRITERIOS = {
    100: dict(u_max=0.020, u_rms=0.010, v_max=0.010, v_rms=0.005),
    400: dict(u_max=0.050, u_rms=0.024, v_max=0.018, v_rms=0.010),
    1000: dict(u_max=0.080, u_rms=0.034, v_max=0.038, v_rms=0.021),
}


@pytest.fixture(scope="module")
def ghia():
    return carregar(PASTA / "vento", "ghia1982.json")


@pytest.fixture(scope="module")
def cavidades():
    return rodar_isolado(casos.ghia_e_convergencia)


def test_omega_e_viscosidade():
    for nu in (0.001, 0.0127, 0.1, 1.0):
        assert nu_de(omega_de(nu)) == pytest.approx(nu, rel=1e-12)


@pytest.mark.parametrize("re", [100, 400, 1000])
def test_cavidade_contra_ghia(cavidades, ghia, re, capsys):
    c = next(c for c in cavidades if int(c["re"]) == re and c["n"] == 129)
    e = casos.comparar_ghia(c, ghia)
    with capsys.disabled():
        print(f"\ncavidade Re {re} (n 129, {c['passos']} passos, {c['mlups']:.0f} MLUPS): "
              f"u máx {e['u_max']:.4f} rms {e['u_rms']:.4f} | v máx {e['v_max']:.4f} rms {e['v_rms']:.4f}")
    for k, lim in CRITERIOS[re].items():
        assert e[k] < lim, (k, e[k], lim)


def test_cavidade_converge_com_a_grade(cavidades, ghia):
    """Dobrar a resolução tem que reduzir o erro (cai ~à metade). Em Re 1000, onde o erro do LBM
    domina; em Re 100 o erro já chega perto da incerteza da própria tabela (grade 129 de Ghia)."""
    grossa = casos.comparar_ghia(next(c for c in cavidades if c["re"] == 1000 and c["n"] == 129), ghia)
    fina = casos.comparar_ghia(next(c for c in cavidades if c["re"] == 1000 and c["n"] == 257), ghia)
    for k in ("u_rms", "v_rms", "u_max", "v_max"):
        assert fina[k] < 0.65 * grossa[k], (k, fina[k], grossa[k])


def test_poiseuille_viscosidade():
    p = rodar_isolado(casos.poiseuille)
    assert p["curvatura"] == pytest.approx(p["g_sobre_nu"], rel=0.015)   # medido: −0,9%
    assert p["ajuste_rms"] < 1e-3                                         # é uma parábola
    a, b = p["raizes"]
    assert a + b == pytest.approx(p["j"][-1], abs=1e-6)                   # simétrico no canal
    assert -0.5 <= a <= 0.0                                               # parede fora da célula


def test_xlb_configuracoes_isoladas():
    """O defeito de cache do XLB: tampas diferentes, cada uma no seu processo, dão velocidades
    proporcionais; e uma 2ª configuração no mesmo processo é recusada."""
    u1 = rodar_isolado(casos.velocidade_apos, 0.1)
    u2 = rodar_isolado(casos.velocidade_apos, 0.04)
    assert u1 / u2 == pytest.approx(2.5, rel=0.02)
    assert rodar_isolado(casos.duas_configuracoes) == "OutraConfiguracao"


def test_assinatura_muda_com_os_contornos():
    class Tampa:   # imita um contorno do XLB (só os atributos importam)
        def __init__(self, u):
            self.u, self.rho, self.indices = (u, 0.0), 1.0, [[0], [1]]

    a = assinatura("D2Q9", "BGK", "FP32FP32", None, [Tampa(0.1)])
    assert a == assinatura("D2Q9", "BGK", "FP32FP32", None, [Tampa(0.1)])
    assert a != assinatura("D2Q9", "BGK", "FP32FP32", None, [Tampa(0.05)])
    assert a != assinatura("D2Q9", "KBC", "FP32FP32", None, [Tampa(0.1)])
    assert a != assinatura("D2Q9", "BGK", "FP32FP32", np.array([1e-6, 0.0]), [Tampa(0.1)])
