"""Temperatura da superfície do chão (6b, função do Jifto): balanço de energia + condução 1D.

Referências analíticas:
- sólido semi-infinito sob um fluxo q0·cos(ωt) com troca convectiva h e ar constante: amplitude da
  superfície |q0 / (h + √(ωkρc)·e^{iπ/4})| (Carslaw & Jaeger, "Conduction of Heat in Solids", §2.6);
- regime permanente com fundo adiabático: o balanço na superfície fecha (q + εL↓ = εσT⁴ + h(T − T_ar));
- no módulo: chão ao sol mais quente que o chão sob uma laje, e o de baixo da laje perto do ar.
Roda na CPU."""
import math

import pytest
import torch

from arara.modulos.termico import superficie as sp
from arara.nucleo.cache import Cache
from arara.nucleo.motor import avaliar, campos
from arara.nucleo.cena import CenaLote
from arara.nucleo.geometria import retangulo
from testes.referencias import PASTA, carregar
from testes.test_periodo_ceu import clima_de
from testes.test_vistas import _variante


def test_amplitude_periodica_contra_carslaw_jaeger():
    q0, h, k, rc, ta = 300.0, 10.0, 1.3, 1.9e6, 20.0
    dias = 15
    t = (torch.arange(24 * dias, dtype=torch.float64) + 0.5) * 3600
    q = q0 * torch.cos(2 * math.pi * t / 86400)[None, :]
    ts = sp.simular(q, torch.zeros_like(q), torch.full((q.shape[1],), ta), torch.full((q.shape[1],), h),
                    torch.ones(1), k=k, rho_c=rc, radiacao=False, sub=12)
    ultimo = ts[0, -24:]
    amp = float(ultimo.max() - ultimo.min()) / 2
    assert amp == pytest.approx(sp.amplitude_periodica(q0, h, k, rc), rel=0.03)
    assert float(ultimo.mean()) == pytest.approx(ta, abs=0.3)


def test_regime_permanente_fecha_o_balanco():
    q, li, ta, h, eps = 400.0, 330.0, 25.0, 12.0, 0.9
    H = 24 * 4
    z = sp.malha(0.1, 10, dz0=0.002)
    ts = sp.simular(torch.full((1, H), q), torch.full((1, H), li), torch.full((H,), ta), torch.full((H,), h),
                    torch.full((1,), eps), z=z)
    T = float(ts[0, -1])
    resto = q + eps * li - eps * sp.SIGMA * (T + 273.15) ** 4 - h * (T - ta)
    assert abs(resto) < 1.0                                    # W/m²
    assert T > ta


def test_malha_chega_a_profundidade():
    z = sp.malha()
    assert z[0].item() == 0 and z[-1].item() == pytest.approx(sp.PROFUNDIDADE, rel=1e-6)
    assert bool((z[1:] > z[:-1]).all())


def test_chao_ao_sol_e_sob_laje():
    c = clima_de(carregar(PASTA / "curitiba", "sol_ladybug.json"))
    c.dados["dni"] = torch.full((8760,), 600.0, dtype=torch.float64)
    c.dados["dhi"] = torch.full((8760,), 100.0, dtype=torch.float64)
    c.dados["rad_infravermelha_horiz"] = torch.full((8760,), 350.0, dtype=torch.float64)
    c.dados["vento_velocidade"] = torch.full((8760,), 2.0, dtype=torch.float64)
    aberto = _variante([(*retangulo(-5, -5, 5, 5), "entorno")])
    v1, f1 = retangulo(-5, -5, 5, 5)
    v2, f2 = retangulo(-40, -40, 40, 40, z=3.0)
    coberto = _variante([(v1, f1, "entorno"), (v2, f2, "contexto")])
    hora = (14 * 24) + 12                                     # 15/01, 12h–13h
    cena = CenaLote([aberto, coberto], c, device="cpu", opcoes={"termico": {"utci_hora": hora}})
    r = avaliar(cena, ["termico.temp_superficie"], "rapido", Cache())["termico.temp_superficie"]
    assert r[0].item() > r[1].item() + 10                      # o sol do meio-dia esquenta o chão aberto
    # sob a laje: sem sol direto nem céu; só o reflexo das obstruções (ρ 0,2 × GH) aquece um pouco acima do ar
    assert 19.0 < r[1].item() < 28.0
    f = campos(cena, ["termico.temp_superficie"], "rapido", Cache())["termico.temp_superficie"]
    assert f.valores[f.variante == 0].mean().item() == pytest.approx(r[0].item(), abs=1e-6)
