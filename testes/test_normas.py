"""Etapa 4g5: verificação simplificada da NBR 15575 (sem GPU).

Conferência manual: os limites de cada caso foram lidos à mão nas tabelas (NBR 15575-4 Tab. 13/14 e
-5 Tab. 5, versão 2021 / projeto da emenda de 2025) e escritos aqui como números; U, CT e α das
construções são os do catálogo do LabEEE (Morishita et al., 2010) já validados na 4g1.
"""
import pytest

from arara.nucleo import normas
from arara.nucleo.materiais import Biblioteca


@pytest.fixture(scope="module")
def bib():
    return Biblioteca.carregar()


def test_caso_1_bloco_ceramico_e_telha_com_laje(bib):
    """Bloco cerâmico 9 cm rebocado (U 2,59; CT 145; α 0,40 reboco claro) + telha cerâmica sobre
    laje (U 2,05; α 0,775).
    Zona 1 (Curitiba): parede 2,59 ≤ 2,7 e 145 ≥ 130; cobertura 2,05 ≤ 2,3 → atende.
    Zona 3: parede α ≤ 0,6 → 2,59 ≤ 3,7; cobertura α > 0,6 → 2,05 > 1,5 → NÃO atende."""
    par = bib.construcao("parede_bloco_ceramico_9")
    cob = bib.construcao("cobertura_telha_ceramica_laje")
    z1 = normas.verificar(par, cob, "1")
    assert z1.u_parede == pytest.approx(2.59, abs=0.01) and z1.ct_parede == pytest.approx(145, abs=0.5)
    assert (z1.u_max_parede, z1.ct_min_parede, z1.u_max_cobertura) == (2.7, 130.0, 2.3)
    assert z1.parede_ok and z1.cobertura_ok and z1.ok
    assert z1.folga() == pytest.approx(min(1 - 2.59 / 2.7, 1 - z1.u_cobertura / 2.3, 145 / 130 - 1), abs=1e-3)
    z3 = normas.verificar(par, cob, "3")
    assert (z3.u_max_parede, z3.u_max_cobertura) == (3.7, 1.5)
    assert z3.parede_ok and not z3.cobertura_ok and not z3.ok and z3.folga() < 0
    # zoneamento de 2024: Curitiba = 1M, mesmos limites da zona 1 antiga
    assert normas.verificar(par, cob, "1M").ok


def test_caso_2_concreto_e_drywall(bib):
    """Parede de concreto 10 cm (U 4,40; α 0,725): reprova em U na zona 1 (2,7) e na 8 (α > 0,6 → 2,5).
    Drywall com lã de vidro (U 0,74): CT pela NBR 15575-4 = só o que fica para dentro da lã
    (gesso 12,5 mm × 750 × 840 = 7,9 kJ/m²K) → reprova em CT na zona 1; na zona 8 (sem CT) passa."""
    cob = bib.construcao("cobertura_telha_ceramica_laje")
    con = bib.construcao("parede_concreto_10")
    assert not normas.verificar(con, cob, "1").parede_ok
    v8 = normas.verificar(con, cob, "8")
    assert v8.u_max_parede == 2.5 and not v8.parede_ok
    dw = bib.construcao("parede_drywall_la")
    assert normas.ct_parede_15575(dw) == pytest.approx(0.0125 * 750 * 840 / 1000, rel=1e-9)
    assert dw.capacidade_termica() > normas.ct_parede_15575(dw)
    v1 = normas.verificar(dw, cob, "1")
    assert v1.u_parede < 2.7 and not v1.parede_ok
    assert normas.verificar(dw, cob, "8").parede_ok           # zona 8: sem exigência de CT
    assert normas.verificar(dw, cob, "5A").parede_ok          # 2024: CT só nas zonas 1–4


def test_limites_por_zona():
    assert [normas.u_max_parede(z, 0.3) for z in "12345678"] == [2.7, 2.7] + [3.7] * 6
    assert [normas.u_max_parede(z, 0.7) for z in "12345678"] == [2.7, 2.7] + [2.5] * 6
    assert [normas.ct_min_parede(z) for z in "12345678"] == [130.0] * 7 + [None]
    assert [normas.ct_min_parede(z) for z in normas.ZONAS_2024] == [130.0] * 8 + [None] * 4
    assert [normas.u_max_cobertura(z, 0.7) for z in "123456"] == [2.3, 2.3, 1.5, 1.5, 1.5, 1.5]
    assert normas.u_max_cobertura("7", 0.3) == 2.3 and normas.u_max_cobertura("8", 0.5) == 1.5
    ft = 1.17 - 1.07 * 10 ** -1.04                            # abertura de 10 cm
    assert normas.u_max_cobertura("8", 0.5, 10) == pytest.approx(1.5 * ft)
    assert normas.u_max_cobertura("5B", 0.3, 10) == pytest.approx(2.3 * ft)
    assert normas.u_max_cobertura("4A", 0.7) == 1.5
    with pytest.raises(ValueError):
        normas.u_max_parede("9", 0.5)


def test_massas_para_o_carbono(bib):
    """Massa por material (kg/m²) das construções: camadas × ρ; o equivalente preserva a massa."""
    m = bib.construcao("parede_drywall_la").massas()
    assert m == pytest.approx({"gesso_placa": 2 * 0.0125 * 750, "la_de_vidro": 0.05 * 50})
    # bloco cerâmico 9: CT do núcleo = 145 − 2 × 0,025 × 2000 × 1000/1000 = 45 kJ/m²K → 45/0,92 kg/m²
    m = bib.construcao("parede_bloco_ceramico_9").massas()
    assert m["argamassa"] == pytest.approx(2 * 0.025 * 2000)
    assert m["ceramica"] == pytest.approx(45 / 0.92, rel=1e-6)
    assert bib.construcao("honeybee_parede").massas().keys() == {""}
