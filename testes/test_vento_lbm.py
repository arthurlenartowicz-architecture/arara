"""5a1: o LBM (XLB, backend Warp) contra a cavidade de Ghia et al. (1982) e Poiseuille.

Cada simulação roda num processo isolado (`lbm.rodar_isolado`): o XLB reaproveita kernels entre
configurações de contorno diferentes no mesmo processo (ver o topo de `modulos/vento/lbm.py`).
"""
import numpy as np
import pytest

from arara.modulos.vento import casos
from arara.modulos.vento.lbm import assinatura, nu_de, omega_de, rodar_isolado
from testes.conftest import precisa_gpu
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
@precisa_gpu
def test_cavidade_contra_ghia(cavidades, ghia, re, capsys):
    c = next(c for c in cavidades if int(c["re"]) == re and c["n"] == 129)
    e = casos.comparar_ghia(c, ghia)
    with capsys.disabled():
        print(f"\ncavidade Re {re} (n 129, {c['passos']} passos, {c['mlups']:.0f} MLUPS): "
              f"u máx {e['u_max']:.4f} rms {e['u_rms']:.4f} | v máx {e['v_max']:.4f} rms {e['v_rms']:.4f}")
    for k, lim in CRITERIOS[re].items():
        assert e[k] < lim, (k, e[k], lim)


@precisa_gpu
def test_cavidade_converge_com_a_grade(cavidades, ghia):
    """Dobrar a resolução tem que reduzir o erro (cai ~à metade). Em Re 1000, onde o erro do LBM
    domina; em Re 100 o erro já chega perto da incerteza da própria tabela (grade 129 de Ghia)."""
    grossa = casos.comparar_ghia(next(c for c in cavidades if c["re"] == 1000 and c["n"] == 129), ghia)
    fina = casos.comparar_ghia(next(c for c in cavidades if c["re"] == 1000 and c["n"] == 257), ghia)
    for k in ("u_rms", "v_rms", "u_max", "v_max"):
        assert fina[k] < 0.65 * grossa[k], (k, fina[k], grossa[k])


@precisa_gpu
def test_poiseuille_viscosidade():
    p = rodar_isolado(casos.poiseuille)
    assert p["curvatura"] == pytest.approx(p["g_sobre_nu"], rel=0.015)   # medido: −0,9%
    assert p["ajuste_rms"] < 1e-3                                         # é uma parábola
    a, b = p["raizes"]
    assert a + b == pytest.approx(p["j"][-1], abs=1e-6)                   # simétrico no canal
    assert -0.5 <= a <= 0.0                                               # parede fora da célula


@precisa_gpu
def test_xlb_configuracoes_isoladas():
    """O defeito de cache do XLB: tampas diferentes, cada uma no seu processo, dão velocidades
    proporcionais; e uma 2ª configuração no mesmo processo é recusada."""
    u1 = rodar_isolado(casos.velocidade_apos, 0.1)
    u2 = rodar_isolado(casos.velocidade_apos, 0.04)
    assert u1 / u2 == pytest.approx(2.5, rel=0.02)
    # valor absoluto (medido com o cache vazio): pega também o binário de outra configuração com a
    # mesma tampa, como o da cavidade, que cria os contornos em outra ordem
    assert u1 == pytest.approx(0.08383, rel=0.005)
    assert rodar_isolado(casos.duas_configuracoes) == "OutraConfiguracao"


def test_assinatura_com_contornos_reais_do_xlb():
    """Contornos reais (inclusive as entradas de velocidade, cujo valor fica num escalar do Warp e na
    função de perfil): valores iguais = mesma assinatura; valores diferentes ou outra ordem = outra."""
    r = rodar_isolado(casos.assinaturas_reais)
    for nome, d in r.items():
        assert d["iguais"] and d["diferentes"], (nome, d)


@precisa_gpu
def test_entrada_regularizada_em_processos_isolados():
    """O contorno de entrada do túnel (5a2) com duas velocidades: a velocidade média no meio do
    canal é a da entrada (o kernel não é o da outra configuração)."""
    for u in (0.05, 0.02):
        assert rodar_isolado(casos.canal_com_entrada, u) == pytest.approx(u, rel=0.08)


def test_assinatura_recusa_tipo_desconhecido():
    class Estranho:
        pass

    class Contorno:
        def __init__(self):
            self.algo = Estranho()

    with pytest.raises(TypeError, match="não sei classificar"):
        assinatura("D2Q9", "BGK", "FP32FP32", None, [Contorno()])
