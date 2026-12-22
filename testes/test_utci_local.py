"""5a4: UTCI com vento local (termico.utci_*_local). Critérios em docs/decisoes/5-vento-ia.md."""
import math

import numpy as np
import pytest
import torch

import arara.modulos.termico  # noqa: F401  (registra o módulo)
import arara.modulos.vento  # noqa: F401
from arara.modulos.termico import conforto_externo as ce
from arara.nucleo.cena import CODIGO, CenaLote, Variante
from arara.nucleo.clima import ler_epw
from arara.nucleo.geometria import caixa, juntar, retangulo
from arara.nucleo.motor import avaliar
from testes.conftest import PASTA_EPW
from testes.referencias import PASTA, carregar

EPW = PASTA_EPW / "BRA_PR_Curitiba.838420_INMET.epw"


def test_fator_de_altura_do_utci():
    assert ce.FATOR_10M == pytest.approx(math.log(10 / 0.01) / math.log(1.5 / 0.01), rel=1e-15)
    assert ce.FATOR_10M == pytest.approx(1.3787, abs=1e-4)


def test_utci_com_vento_por_ponto_contra_o_ladybug():
    """Os 300 pontos sorteados do gabarito da 4a (vento variado): cada "hora" é um ponto."""
    p = torch.tensor(carregar(PASTA / "curitiba", "termico_ladybug.json")["utci_pontos"], dtype=torch.float64)
    ta, tr, vel, rh, ref = p.T
    c2 = ce.utci_coef_vento(ta, rh)
    u = ce.utci_vento_delta(c2, vel[None], (tr - ta)[None])[0]
    assert (u - ref).abs().max().item() < 1e-3


@pytest.mark.parametrize("i", [0, 1, 2])
def test_utci_com_vento_fixo_hora_a_hora_contra_o_ladybug(i):
    g = carregar(PASTA / "curitiba", "termico_ladybug.json")
    r = carregar(PASTA / "curitiba", "utci_vento_fixo_ladybug.json")
    ta = torch.tensor(g["entradas"]["ta"], dtype=torch.float64)
    rh = torch.tensor(g["entradas"]["rh"], dtype=torch.float64)
    mrt = torch.tensor(g["casos"][0]["mrt"], dtype=torch.float64)
    vel = torch.full((1, ta.shape[0]), r["ventos"][i], dtype=torch.float64)
    u = ce.utci_vento_delta(ce.utci_coef_vento(ta, rh), vel, (mrt - ta)[None])[0]
    assert (u - torch.tensor(r["utci"][i], dtype=torch.float64)).abs().max().item() < 1e-3


def _cena(opcoes=None):
    """Prédio 10 × 10 × 10 m no meio de uma praça de 50 × 50 m (entorno)."""
    if not EPW.is_file():
        pytest.skip("sem EPW de Curitiba em dados/epw")
    v, f = juntar(caixa(-5, -5, 0, 5, 5, 10), retangulo(-25, -25, 25, 25))
    n_caixa = caixa(-5, -5, 0, 5, 5, 10)[1].shape[0]
    rot = torch.tensor([CODIGO["fachada"]] * n_caixa + [CODIGO["entorno"]] * (f.shape[0] - n_caixa))
    n = f.shape[0]
    return CenaLote([Variante(v, f, rot, torch.full((n,), 0.3), torch.zeros(n))], ler_epw(EPW), opcoes={"vento": opcoes or {"terreno": "campo"}})


LOCAL = ["termico.utci_conforto_local", "termico.utci_calor_local", "termico.utci_frio_local"]
ATUAL = ["termico.utci_conforto", "termico.utci_calor", "termico.utci_frio"]


def test_k_que_reproduz_o_epw_da_o_utci_atual(monkeypatch):
    from arara.modulos.termico import rc
    from arara.modulos.vento import modulo as mv, rosa

    def falso(cena, cache, nivel, pts, var):
        terreno, _, rs, v10 = mv.VENTO._setup(cena, nivel)
        h = int(torch.argmax(rs.v10))
        k = float(rs.v10[h] / (v10[h] * ce.FATOR_10M))                  # V_EPW = K·V₁₀,local·fator
        return rs, torch.full((len(rs.centros), pts.shape[0]), k, dtype=torch.float64), v10

    monkeypatch.setattr(mv.VENTO, "vento_pessoas", falso)
    cena = _cena()
    r = avaliar(cena, LOCAL + ATUAL, nivel="rapido")
    for a, b in zip(LOCAL, ATUAL):
        assert r[a].item() == pytest.approx(r[b].item(), abs=0.02), (a, r[a].item(), r[b].item())
    from arara.nucleo.cache import Cache
    from arara.modulos.termico.modulo import TERMICO
    c = TERMICO.campos(cena, Cache(), {"utci_conforto", "utci_conforto_local"}, "rapido")
    d = (c["utci_conforto"].valores - c["utci_conforto_local"].valores).abs()
    assert len(d) > 0 and d.max().item() <= 0.02


def test_vento_mais_fraco_esquenta(monkeypatch):
    """Sem GPU: K = 0,3 em tudo (abrigo) → menos frio e mais calor que com o vento do aeroporto."""
    from arara.modulos.vento import modulo as mv

    def falso(cena, cache, nivel, pts, var):
        terreno, _, rs, v10 = mv.VENTO._setup(cena, nivel)
        return rs, torch.full((len(rs.centros), pts.shape[0]), 0.3, dtype=torch.float64), v10

    monkeypatch.setattr(mv.VENTO, "vento_pessoas", falso)
    r = avaliar(_cena(), LOCAL + ATUAL, nivel="rapido")
    assert r["termico.utci_frio_local"].item() < r["termico.utci_frio"].item()
    assert r["termico.utci_calor_local"].item() > r["termico.utci_calor"].item()


@pytest.mark.skipif(not torch.cuda.is_available(), reason="precisa de GPU")
def test_k_das_pessoas_vem_do_campo_do_vento():
    """vento_pessoas = K do por_setor interpolado nas pessoas (mesmo cache, sem simular de novo)."""
    from arara.modulos.vento import modulo as mv
    from arara.nucleo.cache import Cache
    cena = _cena({"terreno": "campo", "setores": 1})
    cache = Cache()
    terreno, fracao, rs, _ = mv.VENTO._setup(cena, "rapido")
    ps = mv.VENTO._por_setor(cache, cena.variantes[0], rs, "rapido", terreno, fracao)
    pts = ps["pontos"][:50]
    _, K, _ = mv.VENTO.vento_pessoas(cena, cache, "rapido", pts, torch.zeros(len(pts), dtype=torch.long))
    np.testing.assert_allclose(K.numpy(), ps["K"][:, :50].numpy(), rtol=1e-12)
