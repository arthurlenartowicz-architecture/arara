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


def test_k_sem_predio_segue_a_lei_log():
    """Terreno 'campo' sem prédio, com o comprimento de mistura junto ao chão: K a 1,5 m = ln((1,5 + z0)/z0) / ln((10 + z0)/z0) do perfil de entrada,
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


# ---------- módulo no motor (5a3, parte 2a) ----------

def _cena_predio(altura=10.0, opcoes=None):
    from otimiza.nucleo.cena import CenaLote
    from otimiza.nucleo.prototipos import predio
    return CenaLote([predio(10.0, 10.0, altura)], ler_epw(EPW), opcoes={"vento": opcoes or {}})


def test_modulo_registrado():
    import otimiza.modulos.vento  # noqa: F401
    from otimiza.nucleo.contrato import modulo
    m = modulo("vento")
    assert set(m.metricas) == {"velocidade_pedestre", "razao_velocidade", "lawson_sentar",
                               "lawson_desconforto", "lawson_inseguro"}
    assert m.depende_de == ()


def test_metricas_com_k_constante_batem_com_a_conta_direta(monkeypatch):
    """K = 0,7 em todo ponto e setor: v(h) = 0,7·V10_local(h) fora da calmaria."""
    import torch as T

    from otimiza.modulos.termico.rc import vento_local
    from otimiza.modulos.vento import modulo as mv
    from otimiza.nucleo import motor

    monkeypatch.setattr(mv, "_k_plano", lambda t, nivel: T.full(t.forma[:2], 0.7, dtype=T.float64))
    cena = _cena_predio(opcoes={"terreno": "campo"})
    nomes = ["vento." + k for k in mv.Vento.metricas]
    r = motor.avaliar(cena, nomes, "rapido")
    c = cena.clima
    v10 = vento_local(c["vento_velocidade"].double(), T.tensor([10.0]), "campo")[0]
    v = 0.7 * v10 * (c["vento_velocidade"] >= rosa.CALMARIA).double()
    assert r["vento.velocidade_pedestre"].shape == (1,)
    assert float(r["vento.velocidade_pedestre"][0]) == pytest.approx(float(v.mean()), rel=1e-6)
    assert float(r["vento.razao_velocidade"][0]) == pytest.approx(0.7, rel=1e-6)
    p4, p10, p15 = (float((v > lim).double().mean()) for lim in (4.0, 10.0, 15.0))
    assert float(r["vento.lawson_sentar"][0]) == (100.0 if p4 < 0.05 else 0.0)
    assert float(r["vento.lawson_desconforto"][0]) == (100.0 if p10 >= 0.05 else 0.0)
    assert float(r["vento.lawson_inseguro"][0]) == (100.0 if p15 > 0.00025 else 0.0)


def test_predio_isolado_no_nucleo():
    from otimiza.modulos.vento import modulo as mv
    from otimiza.nucleo import motor

    cena = _cena_predio(opcoes={"terreno": "campo"})
    r = motor.avaliar(cena, ["vento.razao_velocidade", "vento.velocidade_pedestre"], "rapido")
    k = float(r["vento.razao_velocidade"][0])
    print(f"\nprédio 10 m, rápido: K médio {k:.3f}, v média {float(r['vento.velocidade_pedestre'][0]):.2f} m/s")
    assert 0.0 < k < 2.0
    # esteira × barlavento num setor (oeste): no túnel o vento corre em +x
    from otimiza.modulos.vento import dominio
    vert, faces = mv._envoltoria(cena.variantes[0])
    t = dominio.montar_tunel(vert, faces, 270.0, "rapido", terreno="campo")
    kp = mv._k_plano(t, "rapido").cpu().numpy()
    sol = t.solido[:, :, 2].cpu().numpy()
    ix = np.nonzero(sol.any(1))[0]
    jy = np.nonzero(sol.any(0))[0]
    duas_h = int(round(20.0 / t.passo))
    bar = kp[max(ix.min() - duas_h, 0): ix.min() - 1, jy].mean()
    est = kp[ix.max() + 2: ix.max() + duas_h + 1, jy].mean()
    print(f"forma {t.forma}; K barlavento {bar:.3f}, esteira {est:.3f}")
    assert est < bar
