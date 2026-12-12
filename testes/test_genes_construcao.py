"""Etapa 4g5: gene de construção, métricas das construções e otimização com a NBR 15575.

Validação:
- métricas termico.u_parede/ct_parede/alfa_*/u_cobertura/nbr15575_* = as da biblioteca (4g1) e as
  da verificação conferida à mão (test_normas.py), por variante, no motor e no servidor;
- gerador nativo: o gene vira `Variante.construcoes` (e o vidro, τ e FS da biblioteca);
- otimizador num caso de resposta conhecida: mínimo carbono incorporado com a NBR 15575 atendida,
  conferido contra a enumeração de todas as combinações (22 paredes × 17 coberturas).
"""
import itertools

import numpy as np
import pytest

import arara.modulos.carbono_custo  # noqa: F401  (registra os módulos)
import arara.modulos.termico  # noqa: F401
from arara.nucleo import normas
from arara.nucleo.cena import CODIGO, CenaLote
from arara.nucleo.materiais import Biblioteca
from arara.nucleo.motor import Problema, avaliar
from arara.nucleo.parametros import Categorico, Espaco, cena_de
from arara.otimizacao.otimizador import otimizar_problema
from arara.servidor import protocolo as pr
from arara.servidor.geradores import CATALOGO, GENES_CONSTRUCAO, Gerador
from arara.servidor.servico import Servico

BIB = Biblioteca.carregar()
METS = ["termico.u_parede", "termico.ct_parede", "termico.atraso_parede", "termico.alfa_parede",
        "termico.u_cobertura", "termico.alfa_cobertura", "termico.u_vidro",
        "termico.nbr15575_simplificado", "termico.nbr15575_folga"]


def _opcoes(nome):
    return next(p for p in CATALOGO["predio"]["parametros"] if p["nome"] == nome)["opcoes"]


def test_catalogo_tem_os_genes():
    for nome, el in GENES_CONSTRUCAO.items():
        op = _opcoes(nome)
        assert op[0] == "padrao" and len(op) == len(set(op))
        if el == "vidro":
            assert set(op[1:]) == set(BIB.vidros())
        else:
            assert all(BIB.construcao(i).tipo == el for i in op[1:])
            assert not any(i.startswith("ashrae") for i in op)


def test_gerador_poe_a_construcao_na_variante():
    g = Gerador("predio")
    assert g({}).construcoes is None                        # padrão: nada escolhido
    v = g({"construcao_parede": "parede_drywall_la", "vidro": "vidro_simples_incolor_6"})
    assert v.construcoes == {"parede": "parede_drywall_la", "vidro": "vidro_simples_incolor_6"}
    vb = BIB.vidro("vidro_simples_incolor_6")
    assert v.fator_solar == pytest.approx(vb.FS)
    tau = v.transmitancia[v.rotulos == CODIGO["vidro"]]
    assert tau.numel() and np.allclose(tau.numpy(), vb.tau_vis, atol=1e-6)
    # construções gerais (materiais.construcoes) valem; o gene manda por cima
    g2 = Gerador("predio", materiais={"construcoes": {"cobertura": "cobertura_laje_macica",
                                                       "parede": "parede_concreto_10"}})
    assert g2({"construcao_parede": "parede_bloco_ceramico_14"}).construcoes == \
        {"cobertura": "cobertura_laje_macica", "parede": "parede_bloco_ceramico_14"}
    with pytest.raises(pr.ErroProtocolo):
        Gerador("predio", {"construcao_parede": "cobertura_laje_macica"})


def test_metricas_das_construcoes_por_variante():
    g = Gerador("predio")
    escolhas = [{}, {"construcao_parede": "parede_concreto_10"},
                {"construcao_parede": "parede_drywall_la", "construcao_cobertura": "cobertura_laje_pre_eps"},
                {"vidro": "vidro_duplo_incolor"}]
    cena = cena_de(g, escolhas)
    r = avaliar(cena, METS, "rapido")
    for i, e in enumerate(escolhas):
        par = BIB.construcao(e.get("construcao_parede", BIB.padroes["parede"]))
        cob = BIB.construcao(e.get("construcao_cobertura", BIB.padroes["cobertura"]))
        ver = normas.verificar(par, cob, "1")
        assert r["termico.u_parede"][i].item() == pytest.approx(par.transmitancia(), rel=1e-12)
        assert r["termico.ct_parede"][i].item() == pytest.approx(normas.ct_parede_15575(par), rel=1e-12)
        assert r["termico.atraso_parede"][i].item() == pytest.approx(par.atraso_nbr(), rel=1e-12)
        assert r["termico.u_cobertura"][i].item() == pytest.approx(cob.transmitancia(), rel=1e-12)
        assert r["termico.nbr15575_simplificado"][i].item() == float(ver.ok)
        assert r["termico.nbr15575_folga"][i].item() == pytest.approx(ver.folga(), rel=1e-12)
    assert r["termico.nbr15575_simplificado"].tolist() == [1.0, 0.0, 0.0, 1.0]   # conferido à mão
    assert r["termico.u_vidro"][3].item() == pytest.approx(BIB.vidro("vidro_duplo_incolor").U)
    # zona nas opções: zona 3 reprova a cobertura padrão (α 0,775 > 0,6 → U ≤ 1,5)
    cena3 = CenaLote(cena.variantes[:1], None, opcoes={"termico": {"zona_bioclimatica": "3"}})
    assert avaliar(cena3, ["termico.nbr15575_simplificado"], "rapido")[
        "termico.nbr15575_simplificado"].item() == 0.0


def test_servidor_construcoes_por_geometria_e_zona():
    """Modo GH: 'construcoes' em cada geometria (gene), sobre materiais.construcoes; sem EPW."""
    m = pr.malhas_de_variante(Gerador("predio")({}))
    ped = dict(versao=1, metricas=["termico.u_parede", "termico.nbr15575_simplificado",
                                   "carbono_custo.carbono_incorporado"],
               geometrias=[{"malhas": m}, {"malhas": m, "construcoes": {"parede": "parede_concreto_10"}}],
               materiais={"construcoes": {"cobertura": "cobertura_telha_metalica_laje_pre_eps"}},
               epw="C:/nao/existe.epw")
    s = Servico()
    try:
        a = s.avaliar(ped)["valores"]
        assert a["termico.u_parede"] == pytest.approx(
            [BIB.construcao(BIB.padroes["parede"]).transmitancia(), BIB.construcao("parede_concreto_10").transmitancia()])
        assert a["termico.nbr15575_simplificado"] == [1.0, 0.0]
        assert a["carbono_custo.carbono_incorporado"][0] != a["carbono_custo.carbono_incorporado"][1]
        b = s.avaliar(dict(ped, termico={"zona_bioclimatica": "8"}))["valores"]
        assert b["termico.nbr15575_simplificado"] == [1.0, 0.0]
        for ruim in ({"zona_bioclimatica": "9"}, {"zona": "1"}):
            with pytest.raises(pr.ErroProtocolo):
                s.avaliar(dict(ped, termico=ruim))
        with pytest.raises(pr.ErroProtocolo):
            s.avaliar(dict(ped, geometrias=[{"malhas": m, "construcoes": {"parede": "nao_existe"}}]))
    finally:
        s.encerrar()


def test_otimizador_escolhe_a_construcao():
    """Mínimo carbono incorporado com a NBR 15575 atendida (zona 1): o GA acha o mesmo projeto que a
    enumeração das 22 × 17 combinações."""
    paredes, coberturas = _opcoes("construcao_parede")[1:], _opcoes("construcao_cobertura")[1:]
    g = Gerador("predio")
    todos = [{"construcao_parede": p, "construcao_cobertura": c}
             for p, c in itertools.product(paredes, coberturas)]
    r = avaliar(cena_de(g, todos), ["carbono_custo.carbono_incorporado", "termico.nbr15575_folga"], "rapido")
    co2 = r["carbono_custo.carbono_incorporado"].double().cpu().numpy()
    ok = r["termico.nbr15575_folga"].double().cpu().numpy() >= 0
    assert 0 < ok.sum() < len(todos)
    i_best = int(np.argmin(np.where(ok, co2, np.inf)))
    esperado = todos[i_best]
    esp = Espaco([Categorico("construcao_parede", tuple(paredes)),
                  Categorico("construcao_cobertura", tuple(coberturas))])
    prob = Problema(["carbono_custo.carbono_incorporado"], restricoes=[("termico.nbr15575_folga", ">=", 0.0)])
    res = otimizar_problema(esp, g, prob, "rapido", populacao=24, geracoes=25, semente=1)
    melhor = res.parametros[int(res.melhores(1)[0])]
    assert {k: melhor[k] for k in esperado} == esperado
    assert res.F[int(res.melhores(1)[0]), 0] == pytest.approx(co2[i_best], rel=1e-9)
