"""4f3b: campos por sensor (`Modulo.campos`) — valor de cada sensor com o sub-triângulo que ele
representa, para a malha colorida no Rhino.

Validação:
- os sub-triângulos cobrem a malha (Σ áreas = área) e o centro de cada um = o sensor;
- Σ campo × área ÷ Σ área (por variante) = a métrica de mesmo nome: radiacao (fachada+vidro e
  cobertura), da, utci_conforto/calor/frio;
- horas de sol numa cobertura sem obstrução = horas com o sol acima do horizonte (analítico);
- uma variante sozinha = a mesma no meio de um lote;
- pelo protocolo (/avaliar com "campos", em mm): triângulos voltam em mm e a média = a métrica.
"""
import numpy as np
import pytest
import torch

import arara.modulos.sol_luz  # noqa: F401  (registra)
import arara.modulos.termico  # noqa: F401
from arara.nucleo.cache import Cache
from arara.nucleo.cena import CODIGO, CenaLote
from arara.nucleo.clima import ler_epw
from arara.nucleo.geometria import caixa, normais_e_areas, retangulo, sensores_de_malha, \
    triangulos_de_sensores
from arara.nucleo.motor import avaliar, campos
from arara.nucleo.prototipos import predio_de
from arara.nucleo.sol import posicao_solar_clima
from arara.servidor import protocolo as pr
from testes.conftest import EPWS_REAIS

precisa_epw = pytest.mark.skipif(not EPWS_REAIS, reason="sem EPW em dados/epw")
TORRE = caixa(-10, 14, 0, 16, 24, 30)
PRACA = retangulo(-15, -15, 25, 30)


@pytest.fixture(scope="module")
def clima():
    return ler_epw(EPWS_REAIS[0])


def _salas(params, **kw):
    return [predio_de(p, profundidade=12.0, contexto=[TORRE], entorno=[PRACA], **kw) for p in params]


PARAMS = [{"janela_N": 0.5, "janela_L": 0.1, "rotacao_graus": 20.0},
          {"janela_S": 0.3, "janela_O": 0.6, "rotacao_graus": -10.0}]


def _media(c, n, rotulos=None):
    sel = torch.ones_like(c.variante, dtype=torch.bool)
    if rotulos:
        sel = torch.zeros_like(sel)
        for r in rotulos:
            sel |= c.rotulos == CODIGO[r]
    out = []
    for i in range(n):
        s = sel & (c.variante == i)
        out.append(float((c.valores[s] * c.areas[s]).sum() / c.areas[s].sum()))
    return np.array(out)


def test_triangulos_dos_sensores_cobrem_a_malha():
    v, f = caixa(0, 0, 0, 3.7, 2.2, 5.1)
    for esp in (0.3, 1.0, 4.0):
        s = sensores_de_malha(v, f, esp, 0.1)
        t = triangulos_de_sensores(v, f, esp, 0.1)
        assert t.shape == (s.n, 3, 3)
        assert torch.allclose(t.mean(dim=1), s.pontos, atol=1e-12)
        n_t, a_t = normais_e_areas(t.reshape(-1, 3), torch.arange(3 * s.n).reshape(-1, 3))
        assert torch.allclose(a_t, s.areas, atol=1e-12)
        assert torch.allclose(n_t, s.normais, atol=1e-9)         # mesma orientação
        assert float(a_t.sum()) == pytest.approx(float(normais_e_areas(v, f)[1].sum()), rel=1e-12)


@precisa_epw
@pytest.mark.parametrize("nivel", ["rapido", "padrao"])
def test_campos_somam_a_metrica(clima, nivel):
    cena = CenaLote(_salas(PARAMS), clima)
    cache = Cache()
    chaves = ["sol_luz.radiacao_fachada", "sol_luz.radiacao_cobertura", "sol_luz.da",
              "termico.utci_conforto", "termico.utci_calor", "termico.utci_frio"]
    m = {k: v.double().cpu().numpy() for k, v in avaliar(cena, chaves, nivel, cache).items()}
    c = campos(cena, ["sol_luz.radiacao", "sol_luz.da", "sol_luz.horas_sol", "termico.utci_conforto",
                      "termico.utci_calor", "termico.utci_frio"], nivel, cache)
    n = cena.n
    assert np.allclose(_media(c["sol_luz.radiacao"], n, ["fachada", "vidro"]),
                       m["sol_luz.radiacao_fachada"], rtol=1e-5)   # métrica somada em float32
    assert np.allclose(_media(c["sol_luz.radiacao"], n, ["cobertura"]),
                       m["sol_luz.radiacao_cobertura"], rtol=1e-5)
    # DA: path tracing com a mesma semente por sensor (índice local) → igual
    assert np.allclose(_media(c["sol_luz.da"], n), m["sol_luz.da"], atol=1e-6)
    for k in ("conforto", "calor", "frio"):
        assert np.allclose(_media(c[f"termico.utci_{k}"], n), m[f"termico.utci_{k}"], atol=1e-6)
    # rótulos e unidades
    assert set(c["sol_luz.radiacao"].rotulos.tolist()) == {CODIGO[r] for r in ("fachada", "vidro", "cobertura")}
    assert set(c["sol_luz.horas_sol"].rotulos.tolist()) == {CODIGO[r] for r in ("fachada", "vidro", "cobertura",
                                                                                "entorno")}
    assert set(c["termico.utci_conforto"].rotulos.tolist()) == {CODIGO["entorno"]}
    assert c["sol_luz.da"].unidade == "%" and c["sol_luz.radiacao"].unidade == "kWh/m²·ano"
    # DA no plano de trabalho (0,8 m), UTCI desenhado no chão + 0,1 m
    assert torch.allclose(c["sol_luz.da"].triangulos[..., 2], torch.tensor(0.8, dtype=torch.float64))
    assert torch.allclose(c["termico.utci_conforto"].triangulos[..., 2], torch.tensor(0.1, dtype=torch.float64))


@precisa_epw
def test_horas_de_sol_sem_obstrucao(clima):
    """Cobertura sem nada em volta: todo sensor vê o sol em todas as horas com sol acima do
    horizonte (o vetor do meio da hora)."""
    sala = predio_de({"janela_N": 0.0}, largura=6.0, profundidade=8.0)
    c = campos(CenaLote([sala], clima), ["sol_luz.horas_sol"], "rapido")["sol_luz.horas_sol"]
    cob = c.rotulos == CODIGO["cobertura"]
    esperado = int((posicao_solar_clima(clima).altitude > 0).sum())
    assert cob.any()
    assert torch.all(c.valores[cob] == esperado)
    # fachadas veem no máximo metade do céu: menos horas
    assert float(c.valores[~cob].max()) < esperado


@precisa_epw
def test_campo_igual_sozinho_e_no_lote(clima):
    lote = _salas(PARAMS + [{"janela_N": 0.2, "rotacao_graus": 45.0}])
    nomes = ["sol_luz.radiacao", "sol_luz.da", "termico.utci_conforto"]
    c_lote = campos(CenaLote(lote, clima), nomes, "rapido")
    c_so = campos(CenaLote([lote[1]], clima), nomes, "rapido")
    for k in nomes:
        a, b = c_lote[k], c_so[k]
        s = a.variante == 1
        assert torch.allclose(a.triangulos[s], b.triangulos)
        assert torch.allclose(a.valores[s], b.valores, atol=1e-6), k


@precisa_epw
def test_campos_pelo_protocolo_em_mm():
    from arara.servidor.servico import Servico, campos as campos_srv
    disp = campos_srv()
    assert set(disp["sol_luz"]) == {"radiacao", "horas_sol", "da", "vsc", "iluminancia"}   # 6a
    utci = {"utci_conforto", "utci_calor", "utci_frio", "utci_hora", "utci_hora_quente", "utci_hora_fria"}
    assert set(disp["termico"]) == utci | {k + "_local" for k in utci}      # 5a4 (_local) e 6a (horas)
    projetos = [predio_de(p, profundidade=12.0) for p in PARAMS]
    fix = pr.malhas_de_variante(predio_de({}, contexto=[TORRE], entorno=[PRACA]))
    fixas = {r: fix[r] for r in ("contexto", "entorno")}

    def em_mm(m):
        return {r: {"vertices": pr.para_b64(pr.array(d["vertices"], "f8", 3) * 1000, "f4"),
                    "faces": d["faces"]} for r, d in m.items()}

    sv = Servico()
    try:
        r = sv.avaliar(dict(geometrias=[{"malhas": em_mm(pr.malhas_de_variante(v))} for v in projetos],
                            metricas=["sol_luz.radiacao_cobertura", "termico.utci_conforto"],
                            campos=["sol_luz.radiacao", "termico.utci_conforto"], nivel="rapido",
                            escala=0.001, epw=str(EPWS_REAIS[0]), fixas={"malhas": em_mm(fixas)}))
        with pytest.raises(pr.ErroProtocolo, match="campo desconhecido"):
            sv.avaliar(dict(geometrias=[{"malhas": em_mm(pr.malhas_de_variante(projetos[0]))}],
                            campos=["sol_luz.ga"], epw=str(EPWS_REAIS[0])))
        # só campos, sem métricas
        so = sv.avaliar(dict(geometrias=[{"malhas": em_mm(pr.malhas_de_variante(projetos[0]))}],
                             campos=["sol_luz.radiacao"], nivel="rapido", escala=0.001,
                             epw=str(EPWS_REAIS[0])))
        assert so["valores"] == {} and so["campos"]["sol_luz.radiacao"]["variantes"][0]["n"] > 0
    finally:
        sv.encerrar()
    rad = r["campos"]["sol_luz.radiacao"]
    assert rad["unidade"] == "kWh/m²·ano" and rad["nomes_rotulos"][CODIGO["cobertura"]] == "cobertura"
    for i, d in enumerate(rad["variantes"]):
        tri = pr.array(d["triangulos"], "f4", 9)
        val = pr.array(d["valores"], "f4", 1)[:, 0]
        area = pr.array(d["areas"], "f4", 1)[:, 0]
        rot = pr.array(d["rotulos"], "i4", 1)[:, 0]
        assert tri.shape[0] == d["n"] == val.size == area.size == rot.size
        assert tri[:, 2::3].max() == pytest.approx(3100, abs=1)       # mm: cobertura a 3 m + 0,1 m
        cob = rot == CODIGO["cobertura"]
        assert (val[cob] * area[cob]).sum() / area[cob].sum() == pytest.approx(
            r["valores"]["sol_luz.radiacao_cobertura"][i], rel=1e-5)
    u = r["campos"]["termico.utci_conforto"]["variantes"]
    for i, d in enumerate(u):
        val = pr.array(d["valores"], "f4", 1)[:, 0]
        area = pr.array(d["areas"], "f4", 1)[:, 0]
        assert (val * area).sum() / area.sum() == pytest.approx(r["valores"]["termico.utci_conforto"][i],
                                                                abs=1e-3)
