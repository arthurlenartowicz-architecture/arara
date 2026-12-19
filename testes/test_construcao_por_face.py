"""Etapa 4g3: várias construções no mesmo prédio (construção por face).

Validação:
- consistência exata: todas as fachadas com a construção X por face = a variante com parede X
  (o grupo é só outro elemento com as mesmas camadas e a mesma área total);
- lote misturado (com e sem grupos, entradas completadas com zeros) = cada variante sozinha;
- U, α, CT ponderados (NBR 15575-4) e carbono por área de cada construção, conferidos à mão;
- contra o EnergyPlus (sala com 3 paredes diferentes): em test_termico_rc.py, caso "misto".
"""
import pytest
import torch

import arara.modulos.carbono_custo  # noqa: F401
import arara.modulos.termico  # noqa: F401
from arara.modulos.sol_luz.modulo import NIVEIS
from arara.modulos.termico import rc, zona
from arara.nucleo.cache import Cache
from arara.nucleo.cena import CODIGO, CenaLote
from arara.nucleo.clima import ler_epw
from arara.nucleo.materiais import Biblioteca
from arara.nucleo.motor import avaliar
from arara.nucleo.prototipos import predio
from arara.servidor import protocolo as pr
from arara.servidor.geradores import CATALOGO, Gerador, _por_fachada
from testes.conftest import EPWS_REAIS

BIB = Biblioteca.carregar()
DW, CONC = "parede_drywall_la", "parede_concreto_10"


@pytest.fixture(scope="module")
def clima():
    if not EPWS_REAIS:
        pytest.skip("sem EPW real em dados/epw")
    return ler_epw(EPWS_REAIS[0])


def _anual(clima, variantes):
    cena = CenaLote(list(variantes), clima)
    geo = zona.geometria_rc(cena, "adiabatico")
    conjs = [rc.conjunto_de(dict(v.construcoes or {}), grupos=ch) for v, ch in zip(variantes, geo["chaves"])]
    z = rc.montar_zonas(geo, clima, rc.Programa(), zona.irradiancias(cena, Cache(), NIVEIS["rapido"]),
                        device=cena.device, conjuntos=conjs)
    p = rc.Programa()
    aq = torch.full((8760,), p.aquecimento, dtype=torch.float64, device=cena.device)
    rf = torch.full((8760,), p.resfriamento, dtype=torch.float64, device=cena.device)
    return {"clim": rc.simular(z, aq, rf, True), "livre": rc.simular(z, aq, rf, False)}, geo


def _area_fachada(v, o):
    from arara.modulos.termico.envoltoria import ORIENTACOES, orientacao
    from arara.nucleo.geometria import normais_e_areas
    n, a = normais_e_areas(v.vertices.double(), v.faces)
    m = (v.rotulos == CODIGO["fachada"]) & (orientacao(n) == ORIENTACOES.index(o))
    return a[m].sum().item()


def test_grupos_e_areas():
    v = predio(janelas={"N": 0.4})
    _por_fachada(v, {"L": DW, "O": CONC, "S": BIB.padroes["parede"]})   # S = o padrão: não vira grupo
    ch, idx = zona.grupos_de(v)
    assert ch == [f"parede:{DW}", f"parede:{CONC}"]
    geo = zona.geometria_rc(CenaLote([v], None, device="cpu"))
    assert geo["chaves"] == [tuple(ch)]
    assert geo["grupos"][f"parede:{DW}"][0].item() == pytest.approx(8 * 3)        # leste 8 × 3 m
    assert geo["grupos"][f"parede:{CONC}"][0].item() == pytest.approx(8 * 3)
    assert geo["parede"][0].item() == pytest.approx(2 * 6 * 3 - 0.4 * 18)          # N (com janela) + S
    with pytest.raises(ValueError):
        w = predio()
        w.construcao_face = torch.where(w.rotulos == CODIGO["cobertura"], 0, -1)
        w.construcoes_face = (DW,)                                                  # parede no teto
        zona.grupos_de(w)


def test_tudo_por_face_igual_a_parede_escolhida(clima):
    a = predio(janelas={"N": 0.4})
    a.construcoes = {"parede": CONC}
    b = predio(janelas={"N": 0.4})
    _por_fachada(b, {o: CONC for o in "NLSO"})
    ra, _ = _anual(clima, [a])
    rb, geo = _anual(clima, [b])
    assert geo["parede"][0].item() == 0.0
    for modo in ("clim", "livre"):
        for k in ("t_ar", "t_op"):
            assert (ra[modo][k][0] - rb[modo][k][0]).abs().max().item() < 2e-3, (modo, k)
    pa, pb = ra["clim"]["phi_hc"][0], rb["clim"]["phi_hc"][0]
    assert pb.abs().sum().item() == pytest.approx(pa.abs().sum().item(), rel=1e-3)


def test_lote_misturado_igual_a_separado(clima):
    vs = [predio(janelas={"N": 0.4}) for _ in range(3)]
    _por_fachada(vs[1], {"L": DW, "O": CONC})
    _por_fachada(vs[2], {"N": DW})
    vs[2].construcoes = {"cobertura": "cobertura_laje_macica"}
    junto, _ = _anual(clima, vs)
    for i, v in enumerate(vs):
        so, _ = _anual(clima, [v])
        for modo in ("clim", "livre"):
            for k in ("phi_hc", "t_ar", "t_op"):
                assert torch.allclose(junto[modo][k][i], so[modo][k][0], atol=1e-8), (i, modo, k)


def test_metricas_ponderadas_e_carbono_a_mao():
    g = Gerador("predio")
    assert {"construcao_parede_N", "construcao_parede_L", "construcao_parede_S", "construcao_parede_O"} <= \
        {p["nome"] for p in CATALOGO["predio"]["parametros"]}
    base = g({})
    v = g({"construcao_parede_L": DW})
    a_l = _area_fachada(v, "L")
    assert a_l == pytest.approx(12 * 3)                    # gerador: 6 × 12 m, leste = 12 × 3
    cena = CenaLote([base, v], None, device="cpu")
    r = avaliar(cena, ["termico.u_parede", "termico.ct_parede", "termico.alfa_parede",
                       "carbono_custo.carbono_incorporado"], "rapido")
    br, dw = BIB.construcao(BIB.padroes["parede"]), BIB.construcao(DW)
    geo = zona.geometria_rc(cena)
    a_resto = geo["parede"][1].item()
    u = (br.transmitancia() * a_resto + dw.transmitancia() * a_l) / (a_resto + a_l)
    alfa = (br.alfa_ext * a_resto + dw.alfa_ext * a_l) / (a_resto + a_l)
    assert r["termico.u_parede"][1].item() == pytest.approx(u, rel=1e-9)
    assert r["termico.alfa_parede"][1].item() == pytest.approx(alfa, rel=1e-9)
    assert r["termico.ct_parede"][1].item() == pytest.approx(0.0125 * 750 * 840 / 1000, rel=1e-9)  # a menor
    # carbono: bloco cerâmico (42,32 kgCO2e/m², ver test_carbono_custo) → drywall com lã
    br_m2 = 100 * 0.34 + 45 / 0.92 * 0.17
    dw_m2 = 2 * 0.0125 * 750 * 0.39 + 0.05 * 50 * 1.35
    d = (r["carbono_custo.carbono_incorporado"][0] - r["carbono_custo.carbono_incorporado"][1]).item()
    assert d == pytest.approx(a_l * (br_m2 - dw_m2), rel=1e-9)


def test_protocolo_construcao_por_malha():
    v = predio(janelas={"N": 0.4})
    m = pr.malhas_de_variante(v)
    fach = m["fachada"]
    m2 = dict(m, fachada=[dict(fach, construcao=CONC)])
    w = pr.variante_de(m2)
    assert w.construcoes_face == (CONC,)
    assert (w.construcao_face[w.rotulos == CODIGO["fachada"]] == 0).all()
    assert (w.construcao_face[w.rotulos != CODIGO["fachada"]] == -1).all()
    with pytest.raises(pr.ErroProtocolo):
        pr.variante_de(dict(m, fachada=[dict(fach, construcao="cobertura_laje_macica")]))
    with pytest.raises(pr.ErroProtocolo):
        pr.variante_de(dict(m, vidro=[dict(m["vidro"], construcao=CONC)]))


def test_ida_e_volta_pelo_protocolo():
    v = Gerador("predio")({"construcao_parede_L": DW, "construcao_parede_O": CONC})
    w = pr.variante_de(pr.malhas_de_variante(v))
    assert set(w.construcoes_face) == {DW, CONC}
    cena = CenaLote([v, w], None, device="cpu")
    r = avaliar(cena, ["termico.u_parede", "carbono_custo.carbono_incorporado"], "rapido")
    for k, x in r.items():
        assert x[0].item() == pytest.approx(x[1].item(), rel=1e-9), k
