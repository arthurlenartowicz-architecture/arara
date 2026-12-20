"""Interface comum dos casos do AIJ (issue #21): `aij.CasoAIJ`, `aij.caso`, e o túnel e o pós-processamento
recebendo o caso. Roda na CPU (o túnel é montado na CPU; a simulação não roda). O caso A tem de dar exatamente o
mesmo de antes: conferido em 20/12 contra o código anterior (geometria, entrada, caixa, pontos e notas iguais bit a
bit em b/10 e b/16, domínio padrão e reduzido); aqui fica o mesmo critério contra as funções soltas do caso A."""
import dataclasses

import numpy as np
import pytest
import torch

from arara.modulos.vento import aij, dominio, tunel_warp


@pytest.fixture
def na_cpu(monkeypatch):
    m = dominio.montar_tunel
    monkeypatch.setattr(dominio, "montar_tunel", lambda *a, **k: m(*a, **{**k, "device": "cpu"}))
    monkeypatch.setattr(dominio, "MARGENS", {**dominio.MARGENS, "antes": 3.0, "depois": 8.0, "lados": 3.0,
                                             "altura": 4.0})


def _medias(caixa, semente=1):
    i0, i1, j0, j1, k1 = caixa
    g = torch.Generator().manual_seed(semente)
    return {h: torch.randn((k1, j1 - j0, i1 - i0, 3), generator=g) for h in ("total", "metade1", "metade2")}


def test_caso_por_nome():
    assert aij.caso() is aij.CASO_A
    assert aij.caso("a") is aij.CASO_A and aij.caso(aij.CASO_A) is aij.CASO_A
    with pytest.raises(NotImplementedError):
        aij.caso("G")                       # planejado, ainda sem dados
    with pytest.raises(KeyError):
        aij.caso("H")                       # dispersão, fora da frente do vento
    assert aij.CASO_A.sufixo() == ""
    assert dataclasses.replace(aij.CASO_A, nome="B").sufixo() == "_casoB"


def test_caso_a_igual_as_funcoes_soltas():
    c = aij.CASO_A
    for x, y in zip(c.geometria(aij.B_PADRAO), aij.predio(aij.B_PADRAO)):
        np.testing.assert_array_equal(x, y)
    e, e0 = c.entrada(aij.B_PADRAO), aij.entrada_medida(aij.B_PADRAO)
    assert e.keys() == e0.keys() and all(np.array_equal(e[k], e0[k]) for k in e)
    p, p0 = c.pontos(), aij.pontos()
    assert p.keys() == p0.keys() == {"vertical", "z0125", "z125"}
    assert all(np.array_equal(p[k][col], p0[k][col]) for k in p for col in p[k])
    assert c.u_h_tunel == aij.U_H_TUNEL and c.caixa_b == tunel_warp.CAIXA_B and c.direcao == 270.0
    assert c.tabela_entrada()["z_b"][-1] == pytest.approx(7.5, abs=0.5)


def test_tunel_e_pos_processamento_do_a_sem_mudanca(na_cpu):
    t0 = tunel_warp.tunel_aij(predio=True, passo=1.0)
    t = tunel_warp.tunel_aij(predio=True, passo=1.0, caso="A")
    assert t.forma == t0.forma and t.origem == t0.origem and torch.equal(t.solido, t0.solido)
    cx = tunel_warp.caixa_medias(t, "A")
    assert cx == tunel_warp.caixa_medias(t0)
    med = _medias(cx)
    r0, r = tunel_warp.pos_predio(t0, med, cx), tunel_warp.pos_predio(t, med, cx, "A")
    for k in r0["pontos"]:
        for h in r0["pontos"][k]:
            np.testing.assert_array_equal(r["pontos"][k][h], r0["pontos"][k][h])
    for h in med:
        assert tunel_warp.notas(r["pontos"], h, "A") == tunel_warp.notas(r0["pontos"], h)
    assert set(tunel_warp.notas(r["pontos"])["gousseau"]) == {"U", "V", "W"}


def test_caso_sem_simetria_nao_espelha(na_cpu):
    """Um caso assimétrico (ex.: prédio com vento oblíquo) usa só o ponto medido, sem a média com o espelho."""
    sem = dataclasses.replace(aij.CASO_A, nome="X", simetria_y=False)
    t = tunel_warp.tunel_aij(predio=True, passo=1.0, caso=sem)
    cx = tunel_warp.caixa_medias(t, sem)
    med = _medias(cx, 2)
    r = tunel_warp.pos_predio(t, med, cx, sem)
    from types import SimpleNamespace
    i0, i1, j0, j1, k1 = cx
    sub = SimpleNamespace(passo=t.passo, forma=(i1 - i0, j1 - j0, k1),
                          origem=(t.origem[0] + i0 * t.passo, t.origem[1] + j0 * t.passo, t.origem[2]))
    p = sem.pontos()["z125"]
    xyz = np.stack([p["x_b"], p["y_b"], p["z_b"]], 1) * aij.B_PADRAO
    direto = aij.interpolar(med["total"].permute(3, 2, 1, 0), sub, xyz) / float(t.perfil(2 * aij.B_PADRAO))
    np.testing.assert_allclose(r["pontos"]["z125"]["total"], direto, rtol=1e-12)


def test_notas_sem_corte_vertical(na_cpu):
    """Caso só com pontos horizontais: a nota de Gousseau fica sem W (e sem erro)."""
    so_h = dataclasses.replace(aij.CASO_A, nome="Y", conjuntos={"z0125": aij.ABAS["z0125"]}, verticais=())
    t = tunel_warp.tunel_aij(predio=True, passo=1.0, caso=so_h)
    cx = tunel_warp.caixa_medias(t, so_h)
    r = tunel_warp.pos_predio(t, _medias(cx), cx, so_h)
    n = tunel_warp.notas(r["pontos"], "total", so_h)
    assert set(n["gousseau"]) == {"U", "V"} and "U_0125" in n["antigo"]
