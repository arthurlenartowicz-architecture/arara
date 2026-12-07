"""Módulo vento (5a3, parte 1): rosa dos ventos × contagem do EPW, Lawson × conta à mão, K num terreno
sem prédio × lei log (docs/decisoes/5-vento-ia.md)."""
import math

import numpy as np
import pytest
import torch

from otimiza.modulos.vento import lawson, rosa
from otimiza.nucleo.clima import ler_epw
from testes.referencias import PASTA

EPW = next((PASTA.parents[1] / "data" / "epw").glob("*.epw"))


def test_rosa_bate_com_a_contagem_do_epw():
    c = ler_epw(EPW)
    d, v = c["vento_direcao"].numpy(), c["vento_velocidade"].numpy()
    for n in (4, 8, 16):
        r = rosa.rosa(c, n)
        conta = np.zeros(n)
        calmas = 0
        for di, vi in zip(d, v):                         # laço simples, linha a linha
            if vi < 0.5:
                calmas += 1
                continue
            conta[int(((di + 180.0 / n) % 360.0) // (360.0 / n))] += 1
        assert r.setor.shape == (8760,)
        np.testing.assert_array_equal(r.frequencia.numpy() * 8760, conta)
        assert int((r.setor.numpy() < 0).sum()) == calmas
        assert r.centros.tolist() == [i * 360.0 / n for i in range(n)]


def test_lawson_contra_conta_a_mao():
    # 2 setores, 3 pontos, 10 horas (P em fração das horas)
    setor = torch.tensor([0, 0, 0, 0, 1, 1, 1, 1, -1, -1])
    v10 = torch.tensor([5.0, 5.0, 5.0, 5.0, 20.0, 20.0, 20.0, 20.0, 0.0, 0.0])
    K = torch.tensor([[1.0, 0.5, 0.1],                  # setor 0: v = 5, 2,5, 0,5
                      [0.6, 0.45, 0.1]])                # setor 1: v = 12, 9, 2
    m = lawson.metricas(K, setor, v10)
    # ponto 0: v > 4 em 8/10 h; > 10 em 4/10; > 15 em 0
    # ponto 1: v > 4 em 4/10;    > 10 em 0;    > 15 em 0
    # ponto 2: v > 4 em 0
    assert m["lawson_sentar"] == pytest.approx(100 / 3)          # só o ponto 2 tem P(>4) < 5%
    assert m["lawson_desconforto"] == pytest.approx(100 / 3)     # só o ponto 0 tem P(>10) ≥ 5%
    assert m["lawson_inseguro"] == pytest.approx(0.0)
    v = np.array([[5, 2.5, .5]] * 4 + [[12, 9, 2]] * 4 + [[0, 0, 0]] * 2)
    assert m["velocidade_pedestre"] == pytest.approx(v.mean())
    # freq: setor 0 4 h, setor 1 4 h; K médio 0,5333 e 0,3833
    assert m["razao_velocidade"] == pytest.approx((4 * 1.6 / 3 + 4 * 1.15 / 3) / 8)
    K2 = K.clone(); K2[1, 0] = 0.8                       # ponto 0, setor 1: v = 16 > 15 em 4/10 h
    assert lawson.metricas(K2, setor, v10)["lawson_inseguro"] == pytest.approx(100 / 3)


@pytest.mark.xfail(strict=True, reason="falha conhecida (5a3 parte 1): em H/10 o ar junto ao chão freia, "
                   "K 0,53 contra 0,68; ver docs/decisoes/5-vento-ia.md")
def test_k_sem_predio_segue_a_lei_log():
    """Terreno 'campo' sem prédio: K a 1,5 m = ln((1,5 + z0)/z0) / ln((10 + z0)/z0) do perfil de entrada,
    ±15% (o perfil se desenvolve junto ao chão; ver o AIJ vazio)."""
    from otimiza.modulos.vento import dominio, tunel_warp

    t = dominio.montar_tunel(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), 0.0, "rapido",
                             terreno="campo", altura=10.0)
    k = tunel_warp.k_pedestre(t, passagens=3.0, transiente=1.0).cpu().numpy()
    z0 = dominio.RUGOSIDADE["campo"]
    esperado = math.log((1.5 + z0) / z0) / math.log((10 + z0) / z0)
    nx = k.shape[0]
    meio = k[nx // 4: nx // 2].mean()                    # depois da zona de forçamento, antes da esponja
    print(f"\nK a 1,5 m sem prédio: {meio:.3f} (lei log {esperado:.3f}); forma {t.forma}")
    assert abs(meio / esperado - 1) < 0.15
