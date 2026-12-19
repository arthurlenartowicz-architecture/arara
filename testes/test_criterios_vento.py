"""Onda 1 (funções do Jifto): critérios LDDC/City Lawson e NEN 8100 × conta à mão.

Referência analítica: séries horárias montadas com a fração de horas acima de cada limiar conhecida, e a
classe esperada contada à mão pelas tabelas dos critérios (docs/decisoes/6-funcoes-jifto.md)."""
import torch

from arara.modulos.vento import lawson
from arara.modulos.vento.modulo import VENTO

H = 10_000


def _serie(fracoes: dict[float, float], base: float = 1.0) -> torch.Tensor:
    """(H,) velocidades: `fracoes` = {velocidade: fração das horas}; o resto fica em `base`."""
    v = torch.full((H,), base, dtype=torch.float64)
    i = 0
    for vel, f in sorted(fracoes.items(), reverse=True):
        n = round(f * H)
        v[i:i + n] = vel
        i += n
    return v


def _classe_lddc_a_mao(v):
    for c, lim in enumerate((2.5, 4.0, 6.0, 8.0), start=1):
        if sum(1 for x in v.tolist() if x > lim) / len(v) <= 0.05:
            return c
    return 5


def _classe_nen_a_mao(v):
    p = sum(1 for x in v.tolist() if x > 5.0) / len(v)
    for c, lim in enumerate((0.025, 0.05, 0.10, 0.20), start=1):
        if p < lim:
            return c
    return 5


CASOS = [
    ({}, 1, 1),                                  # tudo a 1 m/s: A nos dois
    ({3.0: 0.04}, 1, 1),                         # 4% acima de 2,5: A no LDDC
    ({3.0: 0.06}, 2, 1),                         # 6% acima de 2,5, nada acima de 4: B
    ({5.0: 0.06}, 3, 1),                         # 6% acima de 4 (v = 5 não passa de 5): C; NEN A
    ({7.0: 0.06}, 4, 3),                         # 6% acima de 6: D; NEN: 6% acima de 5 → C
    ({9.0: 0.06}, 5, 3),                         # 6% acima de 8: E
    ({9.0: 0.04, 5.5: 0.20}, 3, 5),              # 24% acima de 5 m/s: NEN E; LDDC: 4% acima de 6 → C
    ({6.0: 0.03}, 1, 2),                         # LDDC: 3% acima de 2,5 → A; NEN: 3% acima de 5 → B
]


def test_classes_batem_com_a_conta_a_mao():
    for fr, _, _ in CASOS:
        v = _serie(fr)
        assert int(lawson.classe_lddc(v[:, None])[0]) == _classe_lddc_a_mao(v)
        assert int(lawson.classe_nen8100(v[:, None])[0]) == _classe_nen_a_mao(v)


def test_classes_esperadas_pelas_tabelas():
    for fr, lddc, nen in CASOS:
        v = _serie(fr)[:, None]
        assert int(lawson.classe_lddc(v)[0]) == lddc, fr
        assert int(lawson.classe_nen8100(v)[0]) == nen, fr


def test_limites_de_perigo():
    # 0,04% das horas a 16 m/s: City Lawson inseguro (> 0,022%), NEN sem risco (< 0,05%)
    v = _serie({16.0: 0.0004})[:, None]
    c = lawson.criterios(v)
    assert float(c["lddc_inseguro"][0]) == 100.0
    assert float(c["nen8100_risco"][0]) == 0.0
    # 0,1%: NEN risco limitado, ainda não perigoso
    c = lawson.criterios(_serie({16.0: 0.001})[:, None])
    assert float(c["nen8100_risco"][0]) == 100.0 and float(c["nen8100_perigoso"][0]) == 0.0
    # 0,5%: perigoso
    c = lawson.criterios(_serie({16.0: 0.005})[:, None])
    assert float(c["nen8100_perigoso"][0]) == 100.0


def test_pontos_e_modulo_declaram_os_mesmos_nomes():
    K = torch.tensor([[0.5, 1.2]], dtype=torch.float64)
    setor = torch.zeros(H, dtype=torch.long)
    v10 = _serie({8.0: 0.1}, base=2.0)
    p = lawson.pontos(K, setor, v10)
    novos = {k for k in p if k.startswith(("lddc_", "nen8100_"))}
    assert novos == {k for k in VENTO.metricas if k.startswith(("lddc_", "nen8100_"))}
    assert novos <= set(VENTO.campos_info)
    # ponto 0 (K = 0,5): 10% a 4 m/s (não passa de 4) e 90% a 1 m/s → LDDC B, NEN A
    # ponto 1 (K = 1,2): 10% a 9,6 m/s e 90% a 2,4 m/s → LDDC E; NEN: 10% acima de 5 → D
    assert p["lddc_classe"].tolist() == [2.0, 5.0]
    assert p["nen8100_classe"].tolist() == [1.0, 4.0]
