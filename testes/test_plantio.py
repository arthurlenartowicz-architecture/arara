"""Classes de plantio (onda 2 das funções do Jifto): sol pleno, sol misto, meia-sombra, sombra aberta, sombra.

Referências: as regras de motor_a.classes_plantio (limiares da horticultura, RHS: 6 h e 3 h) aplicadas a
padrões de sol montados à mão, e casos geométricos com resposta analítica: um plano aberto (todo o dia de
sol, céu inteiro) e um plano sob uma laje grande (sem sol, pouco céu). As horas do dia aberto conferem com o
sol do Ladybug em Curitiba (sol_ladybug.json). Roda na CPU."""
import pytest
import torch

from arara.modulos.sol_luz import motor_a
from arara.modulos.sol_luz.modulo import PASSO_PLANTIO_H
from arara.nucleo import periodo as per
from arara.nucleo.cache import Cache
from arara.nucleo.cena import CODIGO, CenaLote, Variante
from arara.nucleo.geometria import retangulo
from arara.nucleo.motor import avaliar, campos
from testes.referencias import PASTA, carregar
from testes.test_periodo_ceu import clima_de

P = 1 / 6        # 10 min
T = 78           # 13 h de sol
MEIO = 39


def _vis(*trechos):
    """Uma linha de sol: trechos (h_ini, h_fim) com sol, em horas desde o nascer."""
    v = torch.zeros(T, dtype=torch.bool)
    for a, b in trechos:
        v[int(round(a / P)):int(round(b / P))] = True
    return v


def test_regras_das_classes():
    casos = {   # nome: (linha de sol, céu visto, classe esperada)
        "dia todo": (_vis((0, 13)), 1.0, 1),
        "sem sol, céu aberto": (_vis(), 0.8, 4),
        "sem sol, sob laje": (_vis(), 0.2, 5),
        "2 h no meio-dia": (_vis((5.5, 7.5)), 0.9, 5),
        "4 h de manhã": (_vis((0, 4)), 0.9, 3),
        "4 h + 4 h, meio-dia na sombra": (_vis((0, 4), (9, 13)), 0.7, 2),
        "6 h só de manhã, antes do meio-dia": (_vis((0, 6)), 0.7, 3),
        "6 h ou mais em volta do meio-dia": (_vis((3, 10)), 0.7, 1),
        "sombra de 20 min no meio-dia": (_vis((0, 6.4), (6.7, 13)), 1.0, 1),
    }
    vis = torch.stack([c[0] for c in casos.values()])
    ceu = torch.tensor([c[1] for c in casos.values()])
    r = motor_a.classes_plantio(vis, P, MEIO, ceu)
    for (nome, (_, _, esperado)), obtido in zip(casos.items(), r["classe"].tolist()):
        assert obtido == esperado, nome
    assert r["horas"][0].item() == pytest.approx(13.0)
    assert r["janelas"][-1].item() == 1          # a sombra curta não parte a janela
    assert r["janelas"][5].item() == 2


def test_dia_da_analise():
    assert per.dia_unico(None, -25.4) == (12, 21)
    assert per.dia_unico("verao", -25.4) == (12, 21)       # intervalo: o solstício de verão do hemisfério
    assert per.dia_unico(None, 40.0) == (6, 21)
    assert per.dia_unico("03-20", -25.4) == (3, 20)


def _chao():
    v, f = retangulo(-5, -5, 5, 5)
    n = f.shape[0]
    return Variante(v, f, torch.full((n,), CODIGO["entorno"]), torch.full((n,), 0.2), torch.zeros(n))


def _chao_sob_laje():
    """Chão 10 × 10 m sob uma laje de 60 × 60 m a 3 m: sem sol direto e quase sem céu."""
    v1, f1 = retangulo(-5, -5, 5, 5)
    v2, f2 = retangulo(-30, -30, 30, 30, z=3.0)
    v = torch.cat([v1, v2])
    f = torch.cat([f1, f2 + v1.shape[0]])
    rot = torch.tensor([CODIGO["entorno"]] * 2 + [CODIGO["contexto"]] * 2)
    return Variante(v, f, rot, torch.full((4,), 0.2), torch.zeros(4))


@pytest.mark.parametrize("periodo", [None, "06-21", "03-20"])
def test_plano_aberto_e_sob_laje(periodo):
    lb = carregar(PASTA / "curitiba", "sol_ladybug.json")
    c = clima_de(lb)
    op = {"sol_luz": {"periodo": periodo}} if periodo else {}
    cena = CenaLote([_chao(), _chao_sob_laje()], c, device="cpu", opcoes=op)
    r = avaliar(cena, ["sol_luz.plantio_sol_pleno", "sol_luz.plantio_sombra"], "rapido", Cache())
    assert r["sol_luz.plantio_sol_pleno"].tolist() == pytest.approx([100.0, 0.0])
    assert r["sol_luz.plantio_sombra"].tolist() == pytest.approx([0.0, 100.0])
    # horas de sol do plano aberto = duração do dia pelo sol do Ladybug (horas com o sol acima do horizonte)
    mes, dia = per.dia_unico(periodo, c.local.latitude)
    no_dia = (c.mes == mes) & (c.dia == dia)
    dia_lb = float((torch.tensor(lb["altitude"])[no_dia] > 0).sum())
    sens = _sol_do_dia(cena)
    assert sens["horas"].mean().item() == pytest.approx(dia_lb, abs=1.0)
    k = campos(cena, ["sol_luz.plantio"], "rapido", Cache())["sol_luz.plantio"]
    assert set(k.valores[k.variante == 0].tolist()) == {1.0}
    assert set(k.valores[k.variante == 1].tolist()) == {5.0}


def _sol_do_dia(cena):
    from arara.modulos.sol_luz.modulo import NIVEIS, SOL_LUZ
    c, _ = SOL_LUZ._plantio(CenaLote([cena.variantes[0]], cena.clima, device="cpu", opcoes=cena.opcoes),
                            Cache(), NIVEIS["rapido"])
    assert PASSO_PLANTIO_H == pytest.approx(1 / 6)
    return c
