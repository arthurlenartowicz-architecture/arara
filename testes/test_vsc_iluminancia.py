"""Onda 1 (funções do Jifto): VSC (componente de céu vertical, BRE 209) e iluminância numa hora.

VSC × integral analítica do céu CIE encoberto (L = Lz·(1 + 2 sen γ)/3) numa parede vertical diante de uma
obstrução horizontal infinita e paralela, de elevação α₀ na perpendicular (no azimute φ a elevação cai para
tan α(φ) = tan α₀ · cos φ):
    I(α)   = (1/3) · [π/4 − α/2 − sen(2α)/4 + (2/3)·cos³α]      (integral em γ de α a 90°)
    E_v    = Lz · ∫ cos φ · I(α(φ)) dφ,  φ de −90° a 90°         (quadratura fina, 20 001 pontos)
    E_h    = 7π Lz / 9                                           (horizontal sem obstrução)
    VSC    = 100 · E_v / E_h            (α₀ = 0 dá 39,6%, o máximo do BRE 209)
Iluminância numa hora × o motor B anual já validado contra o Honeybee/Radiance (mesma hora da série
anual) e × o DF validado (CIE encoberto = DF × E_horiz / 100)."""
import math

import pytest
import torch

from arara.modulos.sol_luz import motor_b
from arara.modulos.sol_luz.modulo import ALTURA_TRABALHO, SOL_LUZ
from arara.nucleo.cache import Cache
from arara.nucleo.cena import CODIGO, CenaLote, Variante
from arara.nucleo.geometria import caixa, juntar, retangulo
from arara.nucleo.motor import avaliar, campos
from testes.test_periodo_ceu import clima_de, lb  # noqa: F401  (fixture e clima sem EPW)


def _faixa(a):
    return (math.pi / 4 - a / 2 - torch.sin(2 * a) / 4 + (2 / 3) * torch.cos(a) ** 3) / 3


def vsc_analitico(alfa0: float) -> float:
    phi = torch.linspace(-math.pi / 2, math.pi / 2, 20_001, dtype=torch.float64)
    a = torch.atan(math.tan(alfa0) * torch.cos(phi))
    ev = torch.trapezoid(torch.cos(phi) * _faixa(a), phi).item()
    return 100 * ev / (7 * math.pi / 9)


def test_formula_da_ao_maximo_do_bre():
    assert vsc_analitico(0.0) == pytest.approx(39.6, abs=0.05)
    assert vsc_analitico(math.pi / 2) == pytest.approx(0.0, abs=1e-9)


def _variante(malhas_rotulos):
    vs, fs, rot = [], [], []
    base = 0
    for (v, f), r in malhas_rotulos:
        vs.append(v)
        fs.append(f + base)
        rot.append(torch.full((f.shape[0],), CODIGO[r]))
        base += v.shape[0]
    f = torch.cat(fs)
    n = f.shape[0]
    rot = torch.cat(rot)
    tau = torch.where(rot == CODIGO["vidro"], 0.6, 0.0).double()
    return Variante(torch.cat(vs), f, rot, torch.full((n,), 0.3), tau)


def _parede_norte(x0, x1, z0, z1, y=0.0):
    v = torch.tensor([[x1, y, z0], [x0, y, z0], [x0, y, z1], [x1, y, z1]], dtype=torch.float64)
    return v, torch.tensor([[0, 1, 2], [0, 2, 3]])


@pytest.mark.parametrize("d,h", [(10.0, 0.0), (10.0, 10.0), (6.0, 15.0)])
def test_vsc_contra_obstrucao_infinita(lb, d, h):  # noqa: F811
    """Parede de 4 × 12 m virada para o norte; obstrução de 1000 m de comprimento a d metros, altura h."""
    malhas = [(_parede_norte(-2, 2, 0, 12), "fachada")]
    if h > 0:
        malhas.append((caixa(-500, d, 0, 500, d + 5, h), "contexto"))
    cena = CenaLote([_variante(malhas)], clima_de(lb), device="cpu")
    c = campos(cena, ["sol_luz.vsc"], "validacao", Cache())["sol_luz.vsc"]
    centro = c.triangulos.mean(1)
    erros = []
    for p, val in zip(centro, c.valores):
        dist = d - float(p[1])                       # o sensor fica 0,1 m à frente da parede
        alfa = math.atan2(max(h - float(p[2]), 0.0), dist) if h > 0 else 0.0
        erros.append(float(val) - vsc_analitico(alfa))
    erros = torch.tensor(erros)
    # a discretização do céu em patches (mf = 2, 577 patches) dá ~1 ponto de VSC
    assert erros.abs().max().item() < 1.5, erros
    assert erros.abs().mean().item() < 0.7


def test_vsc_no_modulo_media_dos_vidros(lb):  # noqa: F811
    malhas = [(_parede_norte(-2, 2, 0, 3), "vidro")]
    cena = CenaLote([_variante(malhas)], clima_de(lb), device="cpu")
    r = avaliar(cena, ["sol_luz.vsc"], "validacao", Cache())["sol_luz.vsc"].item()
    assert r == pytest.approx(39.6, abs=1.0)


def _sala(lb, opcoes):  # noqa: F811
    """Sala 6 × 4 × 3 m com uma janela de 4 × 1,5 m ao norte; EPW de mentira com sol e céu constantes."""
    c = clima_de(lb)
    alt = torch.tensor(lb["altitude"], dtype=torch.float64)
    c.dados["dni"] = 600.0 * (alt > 5)
    c.dados["dhi"] = 120.0 * (alt > 0)
    piso = retangulo(-3, -4, 3, 0, z=0.0)
    teto = retangulo(-3, -4, 3, 0, z=3.0)
    teto = (teto[0], teto[1].flip(1))
    sul = _parede_norte(-3, 3, 0, 3, y=-4.0)
    leste = (torch.tensor([[3, -4, 0], [3, 0, 0], [3, 0, 3], [3, -4, 3]], dtype=torch.float64),
             torch.tensor([[0, 2, 1], [0, 3, 2]]))
    oeste = (torch.tensor([[-3, -4, 0], [-3, 0, 0], [-3, 0, 3], [-3, -4, 3]], dtype=torch.float64),
             torch.tensor([[0, 1, 2], [0, 2, 3]]))
    norte = [_parede_norte(-3, 3, 0, 1), _parede_norte(-3, 3, 2.5, 3),
             _parede_norte(-3, -2, 1, 2.5), _parede_norte(2, 3, 1, 2.5)]     # parede com o vão da janela
    malhas = [(piso, "piso"), (teto, "interno"), (sul, "interno"), (leste, "interno"), (oeste, "interno"),
              *[(m, "fachada") for m in norte], (_parede_norte(-2, 2, 1.0, 2.5), "vidro")]
    cena = CenaLote([_variante(malhas)], c, device="cpu", opcoes=opcoes)
    return cena, c


def test_iluminancia_hora_igual_a_serie_anual(lb):  # noqa: F811
    hora = (31 + 28 + 20) * 24 + 12                    # 21/03, 12h30, sol alto
    cena, c = _sala(lb, {"sol_luz": {"hora": hora}})
    cfg = dict(SOL_LUZ_NIVEL)
    s = SOL_LUZ._sensores(cena, ("piso",), cfg["grade_int"], forcar_cima=True, altura=ALTURA_TRABALHO)
    cache = Cache()
    sol, ceu, m, e_sol, horas = SOL_LUZ._luz_comum(cena, cache, cfg)
    raios, mat = cena.raios(), cena.materiais()
    coef = motor_b.coeficientes_luz(raios, mat, ceu, s[0], s[1], variante=s[3],
                                    n_raios=cfg["raios"], max_reflexoes=cfg["reflexoes"])
    fs = motor_b.fator_sol_direto(raios, mat, s[0], s[1], sol.vetores[horas], variante=s[3])
    anual = motor_b.iluminancia_anual(coef, m, fs, e_sol, horas)[:, hora]
    agora = SOL_LUZ._iluminancia_hora(cena, cache, cfg, s, coef)
    assert agora.shape == anual.shape
    assert torch.allclose(agora, anual, rtol=1e-4, atol=1e-2)
    assert float(anual.mean()) > 100                    # a janela deixa entrar luz


def test_iluminancia_cie_encoberto_igual_ao_df(lb):  # noqa: F811
    cena, _ = _sala(lb, {"sol_luz": {"ceu_luz": "cie_encoberto", "e_horiz": 20_000}})
    r = avaliar(cena, ["sol_luz.iluminancia", "sol_luz.df"], "rapido", Cache())
    assert r["sol_luz.iluminancia"].item() == pytest.approx(r["sol_luz.df"].item() * 200, rel=0.03)


SOL_LUZ_NIVEL = {"mf": 1, "grade_int": 1.0, "raios": 512, "reflexoes": 2}


# ---------------------------------------------------------------- normas de luz (EN 17037, NBR 15575-1)
def test_nivel_en17037_conta_a_mao():
    """4 sensores de mesma área, 10 horas de luz. Conta à mão de cada nível pelas tabelas da EN 17037."""
    luz = torch.zeros(20, dtype=torch.bool)
    luz[:10] = True
    e = torch.zeros(4, 20)
    e[:, 10:] = 5000.0                                   # fora das horas de luz: não conta
    # 6 das 10 horas: sensores 0–1 com 800 lux, sensor 2 com 350, sensor 3 com 120
    e[0, :6] = e[1, :6] = 800.0
    e[2, :6] = 350.0
    e[3, :6] = 120.0
    var = torch.zeros(4, dtype=torch.long)
    # mínimo: 100 lux em ≥ 95% da área (4/4 ok) e 300 lux em ≥ 50% (3/4 ok) → passa
    # médio: 300 lux em 95% (3/4 = 75%, falha)                               → nível 1
    assert motor_b.nivel_en17037(e, luz, var, 1).item() == 1.0
    e[3, :6] = 600.0                                      # agora todos ≥ 300 e 3/4 ≥ 500: médio passa
    assert motor_b.nivel_en17037(e, luz, var, 1).item() == 2.0
    e[:, :6] = 800.0                                      # todos ≥ 500 e ≥ 750: alto
    assert motor_b.nivel_en17037(e, luz, var, 1).item() == 3.0
    e[:, :6] = 800.0
    e[:, :5] = 0.0                                        # só 1 de 10 horas: não atende
    assert motor_b.nivel_en17037(e, luz, var, 1).item() == 0.0


def test_horas_e_niveis_da_nbr15575(lb):  # noqa: F811
    c = clima_de(lb)
    h = motor_b.horas_nbr15575(c)
    # 23/04 = dia 113 do ano (índice 112); 9h30 = intervalo que termina às 10h (índice 9 do dia)
    assert h == [112 * 24 + 9, 112 * 24 + 15, 295 * 24 + 9, 295 * 24 + 15]
    assert motor_b.nivel_nbr15575(torch.tensor([59.0, 60.0, 95.0, 130.0])).tolist() == [0.0, 1.0, 2.0, 3.0]


def test_nbr15575_no_modulo_usa_o_centro(lb):  # noqa: F811
    cena, c = _sala(lb, {})
    cache = Cache()
    r = avaliar(cena, ["sol_luz.nbr15575_luz_lux", "sol_luz.nbr15575_luz", "sol_luz.en17037"], "rapido", cache)
    lux = r["sol_luz.nbr15575_luz_lux"].item()
    assert lux > 0
    assert r["sol_luz.nbr15575_luz"].item() == motor_b.nivel_nbr15575(torch.tensor([lux])).item()
    assert 0 <= r["sol_luz.en17037"].item() <= 3
