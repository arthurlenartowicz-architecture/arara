"""Módulo vento (5a3, parte 1): rosa dos ventos × contagem do EPW, Lawson × conta à mão, K num terreno
sem prédio × lei log (docs/decisoes/5-vento-ia.md)."""
import math

import numpy as np
import pytest
import torch

from arara.modulos.vento import lawson, rosa
from arara.nucleo.clima import ler_epw
from testes.conftest import epw_real, precisa_gpu


def test_rosa_bate_com_a_contagem_do_epw():
    c = ler_epw(epw_real())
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


@pytest.mark.parametrize("terreno", ["campo", "cidade"])
@precisa_gpu
def test_k_sem_predio_segue_a_lei_log(terreno):
    """Terreno sem prédio, com o comprimento de mistura junto ao chão: K a 1,5 m = ln((1,5 + z0)/z0) / ln((10 + z0)/z0) do perfil de entrada,
    ±15% (o perfil se desenvolve junto ao chão; ver o AIJ vazio)."""
    from arara.modulos.vento import dominio, tunel_warp

    t = dominio.montar_tunel(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), 0.0, "rapido",
                             terreno=terreno, altura=10.0 if terreno == "campo" else 25.0)
    k = tunel_warp.k_pedestre(t, passagens=3.0, transiente=1.0).cpu().numpy()
    z0 = dominio.RUGOSIDADE[terreno]
    esperado = math.log((1.5 + z0) / z0) / math.log((10 + z0) / z0)
    nx = k.shape[0]
    meio = k[nx // 4: nx // 2].mean()                    # depois da zona de forçamento, antes da esponja
    print(f"\nK a 1,5 m sem prédio: {meio:.3f} (lei log {esperado:.3f}); forma {t.forma}")
    assert abs(meio / esperado - 1) < 0.15


# ---------- módulo no motor (5a3, parte 2a) ----------

def _cena_predio(altura=10.0, opcoes=None):
    from arara.nucleo.cena import CenaLote
    from arara.nucleo.prototipos import predio
    return CenaLote([predio(10.0, 10.0, altura)], ler_epw(epw_real()), opcoes={"vento": opcoes or {}})


def test_modulo_registrado():
    import arara.modulos.vento  # noqa: F401
    from arara.nucleo.contrato import modulo
    m = modulo("vento")
    assert set(m.metricas) == {"velocidade_pedestre", "razao_velocidade", "lawson_sentar",
                               "lawson_desconforto", "lawson_inseguro", "delta_cp", "ventilacao_cruzada",
                               # 6a: LDDC/City Lawson e NEN 8100
                               "lddc_classe", "lddc_desconforto", "lddc_inseguro", "nen8100_classe",
                               "nen8100_passeio_bom", "nen8100_risco", "nen8100_perigoso"}
    assert m.depende_de == ()


def test_metricas_com_k_constante_batem_com_a_conta_direta(monkeypatch, tunel_sem_simulacao):
    """K = 0,7 em todo ponto e setor: v(h) = 0,7·V10_local(h) fora da calmaria."""
    import torch as T

    from arara.modulos.termico.rc import vento_local
    from arara.modulos.vento import modulo as mv
    from arara.nucleo import motor

    monkeypatch.setattr(mv, "_simular", lambda t, nivel: {"K": np.full(t.forma[:2], 0.7), "rho": None})
    cena = _cena_predio(opcoes={"terreno": "campo"})
    nomes = ["vento." + k for k in ("velocidade_pedestre", "razao_velocidade", "lawson_sentar",
                                     "lawson_desconforto", "lawson_inseguro")]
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


@precisa_gpu
def test_predio_isolado_no_nucleo():
    from arara.modulos.vento import modulo as mv
    from arara.nucleo import motor

    cena = _cena_predio(opcoes={"terreno": "campo"})
    r = motor.avaliar(cena, ["vento.razao_velocidade", "vento.velocidade_pedestre"], "rapido")
    k = float(r["vento.razao_velocidade"][0])
    print(f"\nprédio 10 m, rápido: K médio {k:.3f}, v média {float(r['vento.velocidade_pedestre'][0]):.2f} m/s")
    assert 0.0 < k < 2.0
    # esteira × barlavento num setor (oeste): no túnel o vento corre em +x
    from arara.modulos.vento import dominio
    vert, faces = mv._envoltoria(cena.variantes[0])
    t = dominio.montar_tunel(vert, faces, 270.0, "rapido", terreno="campo")
    kp = mv._simular(t, "rapido")["K"]
    sol = t.solido[:, :, 2].cpu().numpy()
    ix = np.nonzero(sol.any(1))[0]
    jy = np.nonzero(sol.any(0))[0]
    duas_h = int(round(20.0 / t.passo))
    bar = kp[max(ix.min() - duas_h, 0): ix.min() - 1, jy].mean()
    est = kp[ix.max() + 2: ix.max() + duas_h + 1, jy].mean()
    print(f"forma {t.forma}; K barlavento {bar:.3f}, esteira {est:.3f}")
    assert est < bar


# ---------- Cp e ventilação cruzada (5a3, parte 2b) ----------

JANELAS = {"N": 0.4, "L": 0.4, "S": 0.4, "O": 0.4}


def _cena_cubo(opcoes=None):
    from arara.nucleo.cena import CenaLote
    from arara.nucleo.prototipos import predio
    return CenaLote([predio(10.0, 10.0, 10.0, janelas=JANELAS)], ler_epw(epw_real()), opcoes={"vento": opcoes or {}})


def test_delta_cp_e_ventilacao_contra_o_orificio(monkeypatch, tunel_sem_simulacao):
    """ΔCp = 0,5 em todo setor: Q = 0,6·A_ef·U_H·√0,5; cubo 10 m, janelas de 40% nas 4 faces, metade abre:
    20 m² de cada lado, A_ef = 20/√2; 1000 m³; média nas horas ocupadas, calmaria = 0."""
    import torch as T

    from arara.modulos.termico import rc
    from arara.modulos.vento import modulo as mv
    from arara.nucleo import motor

    monkeypatch.setattr(mv, "_simular", lambda t, nivel: {"K": np.full(t.forma[:2], 0.7),
                                                         "rho": np.ones(t.forma)})
    monkeypatch.setattr(mv, "cp_vidros", lambda t, rho, c, n: np.zeros(len(c)))
    monkeypatch.setattr(mv, "_dcp", lambda cp, a, b, s: 0.5)
    cena = _cena_cubo({"terreno": "campo"})
    r = motor.avaliar(cena, ["vento.delta_cp", "vento.ventilacao_cruzada"], "rapido")
    c = cena.clima
    vel = c["vento_velocidade"].double()
    u_h = rc.vento_local(vel, T.tensor([10.0], dtype=T.float64), "campo")[0] * (vel >= rosa.CALMARIA).double()
    q = 0.6 * (20.0 / math.sqrt(2.0)) * u_h * math.sqrt(0.5)
    occ = rc.ocupacao(rc.Programa()).bool()
    esperado = float((q[occ] * 3600.0 / 1000.0).mean())
    assert float(r["vento.delta_cp"][0]) == pytest.approx(0.5, rel=1e-9)
    assert float(r["vento.ventilacao_cruzada"][0]) == pytest.approx(esperado, rel=1e-6)


@precisa_gpu
def test_cp_do_cubo_na_faixa_da_literatura():
    from arara.modulos.vento import dominio
    from arara.modulos.vento import modulo as mv

    v = _cena_cubo().variantes[0]
    vert, faces = mv._envoltoria(v)
    t = dominio.montar_tunel(vert, faces, 270.0, "rapido", terreno="campo")
    r = mv._simular(t, "rapido")
    centros, normais, areas = mv._vidros(v)
    cp = mv.cp_vidros(t, r["rho"], centros, normais)
    bar, sot = mv._lados(normais, 270.0)
    cb = (cp[bar] * areas[bar]).sum() / areas[bar].sum()
    cs = (cp[sot] * areas[sot]).sum() / areas[sot].sum()
    print(f"\ncubo 10 m, vento de oeste, rápido: Cp barlavento {cb:+.3f}, sotavento {cs:+.3f}")
    assert 0.4 <= cb <= 1.0
    assert -0.5 <= cs <= -0.05


# ---------- campos coloridos (5a3, parte 2c) ----------

_PEDESTRE = ("velocidade_pedestre", "razao_velocidade", "lawson_sentar", "lawson_desconforto", "lawson_inseguro")


def _k_variavel(t, nivel):
    """K em faixas de 4 células (0,5 e 6,5) ao longo do túnel: pontos em classes de Lawson diferentes."""
    nx, ny = t.forma[:2]
    k = np.where(np.arange(nx) % 8 < 4, 0.5, 6.5)[:, None] * np.ones((1, ny))
    return {"K": k, "rho": np.ones(t.forma)}


def test_campos_de_pedestre_tem_media_igual_a_metrica(monkeypatch, tunel_sem_simulacao):
    from arara.modulos.vento import modulo as mv
    from arara.nucleo import motor
    from arara.nucleo.cache import Cache
    from arara.nucleo.cena import CODIGO, CenaLote
    from arara.nucleo.prototipos import predio

    monkeypatch.setattr(mv, "_simular", _k_variavel)
    cena = CenaLote([predio(10.0, 10.0, 10.0), predio(10.0, 20.0, 25.0)], ler_epw(epw_real()),
                    opcoes={"vento": {"terreno": "campo"}})
    cache = Cache()
    chaves = ["vento." + k for k in _PEDESTRE]
    r = motor.avaliar(cena, chaves, "rapido", cache)
    cs = motor.campos(cena, chaves, "rapido", cache)
    for c in chaves:
        f = cs[c]
        assert f.triangulos.shape == (f.valores.shape[0], 3, 3)
        assert bool((f.rotulos == CODIGO["entorno"]).all())
        for iv in range(2):
            m = f.variante == iv
            media = float((f.valores[m] * f.areas[m]).sum() / f.areas[m].sum())
            assert media == pytest.approx(float(r[c][iv]), rel=1e-9, abs=1e-12), c
    ls = cs["vento.lawson_sentar"].valores
    assert 0 < int((ls > 0).sum()) < ls.numel()   # o K variável separa as classes
    z = cs["vento.velocidade_pedestre"].triangulos[..., 2]
    assert torch.allclose(z, torch.full_like(z, 0.1))


def test_campo_cp_pesa_os_setores_pela_frequencia(monkeypatch, tunel_sem_simulacao):
    from arara.modulos.vento import modulo as mv
    from arara.nucleo import motor
    from arara.nucleo.cena import CODIGO

    monkeypatch.setattr(mv, "_simular", _k_variavel)
    monkeypatch.setattr(mv, "cp_vidros", lambda t, rho, c, n: np.full(len(c), t.direcao / 360.0))
    cena = _cena_cubo({"terreno": "campo"})
    f = motor.campos(cena, ["vento.cp"], "rapido")["vento.cp"]
    rs = rosa.rosa(cena.clima, rosa.SETORES["rapido"])
    esperado = float((rs.frequencia * rs.centros / 360.0).sum() / rs.frequencia.sum())
    assert torch.allclose(f.valores, torch.full_like(f.valores, esperado), rtol=1e-9)
    assert float(f.areas.sum()) == pytest.approx(160.0, rel=1e-9)
    assert bool((f.rotulos == CODIGO["vidro"]).all())


def test_avaliar_e_campos_compartilham_a_simulacao(monkeypatch, tunel_sem_simulacao):
    from arara.modulos.vento import modulo as mv
    from arara.nucleo import motor
    from arara.nucleo.cache import Cache

    chamadas = []
    monkeypatch.setattr(mv, "_simular", lambda t, nivel: chamadas.append(t.direcao) or _k_variavel(t, nivel))
    cena = _cena_cubo({"terreno": "campo"})
    cache = Cache()
    motor.avaliar(cena, ["vento.velocidade_pedestre", "vento.delta_cp"], "rapido", cache)
    motor.campos(cena, ["vento.lawson_sentar", "vento.cp"], "rapido", cache)
    rs = rosa.rosa(cena.clima, rosa.SETORES["rapido"])
    assert len(chamadas) == int((rs.frequencia > 0).sum())
