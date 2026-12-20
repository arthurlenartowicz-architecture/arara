"""Onda 1 (funções do Jifto): UTCI numa hora, na hora mais quente e na mais fria, contra o UTCI hora a
hora do ladybug_comfort em campo aberto (gabarito de ferramentas/gerar_ref_termico.py)."""
import pytest
import torch

import arara.modulos.termico  # noqa: F401  (registra o módulo)
from arara.modulos.termico.modulo import TERMICO, horas_utci
from arara.nucleo.cena import CODIGO, CenaLote, Variante
from arara.nucleo.clima import ler_epw
from arara.nucleo.geometria import retangulo
from arara.nucleo.motor import avaliar
from testes.conftest import PASTA_EPW
from testes.referencias import PASTA, carregar

REF = PASTA / "curitiba" / "termico_ladybug.json"
EPW = PASTA_EPW / "BRA_PR_Curitiba.838420_INMET.epw"
precisa_epw = pytest.mark.skipif(not (REF.is_file() and EPW.is_file()), reason="sem gabarito/EPW")


@pytest.fixture(scope="module")
def ref():
    return carregar(PASTA / "curitiba", "termico_ladybug.json")


def test_horas_escolhidas_pela_temperatura(ref):
    ta = torch.tensor(ref["entradas"]["ta"], dtype=torch.float64)
    h = horas_utci({"temp_bulbo_seco": ta}, None)
    assert h["hora_quente"] == int(ta.argmax()) and h["hora_fria"] == int(ta.argmin())
    assert h["hora"] == h["hora_quente"]                       # padrão: a mais quente
    assert horas_utci({"temp_bulbo_seco": ta}, {"termico": {"utci_hora": 4000}})["hora"] == 4000
    with pytest.raises(ValueError):
        horas_utci({"temp_bulbo_seco": ta}, {"termico": {"utci_hora": 8760}})


def test_metricas_e_campos_declarados():
    for nome in ("utci_hora", "utci_hora_quente", "utci_hora_fria"):
        for suf in ("", "_local"):
            assert TERMICO.metricas[nome + suf].unidade == "°C"
            assert TERMICO.campos_info[nome + suf].unidade == "°C"


@precisa_epw
def test_utci_hora_campo_aberto_contra_ladybug(ref, capsys):
    """Entorno plano sem nada em volta = caso campo aberto do LB. À noite (hora mais fria) não há sol e o
    valor bate quase exato; de dia a diferença vem do sol no meio da hora (nós) × hora cheia (LB).
    O leitor de EPW do LB desloca a temperatura uma hora (ver ferramentas/gerar_ref_termico.py): a nossa hora h
    corresponde à hora h + 1 do gabarito."""
    clima = ler_epw(EPW)
    v, f = retangulo(-10, -10, 10, 10)
    n = f.shape[0]
    piso = Variante(v, f, torch.full((n,), CODIGO["entorno"]), torch.full((n,), 0.3), torch.zeros(n))
    h = horas_utci(clima, None)
    lb_bruto = torch.tensor(ref["casos"][0]["utci"], dtype=torch.float64)
    lb = torch.cat([lb_bruto[1:], lb_bruto[-1:]])          # lb[h] = gabarito na hora h + 1
    cena = CenaLote([piso], clima, opcoes={"termico": {"utci_hora": 4000}})
    r = avaliar(cena, ["termico.utci_hora", "termico.utci_hora_quente", "termico.utci_hora_fria"], "rapido")
    with capsys.disabled():
        print(f"\nUTCI hora mais quente ({h['hora_quente']}): {r['termico.utci_hora_quente'].item():.2f} × LB "
              f"{lb[h['hora_quente']].item():.2f}; mais fria ({h['hora_fria']}): "
              f"{r['termico.utci_hora_fria'].item():.2f} × LB {lb[h['hora_fria']].item():.2f}; hora 4000: "
              f"{r['termico.utci_hora'].item():.2f} × LB {lb[4000].item():.2f}")
    assert r["termico.utci_hora_fria"].item() == pytest.approx(lb[h["hora_fria"]].item(), abs=0.1)
    assert r["termico.utci_hora_quente"].item() == pytest.approx(lb[h["hora_quente"]].item(), abs=2.0)
    assert r["termico.utci_hora"].item() == pytest.approx(lb[4000].item(), abs=2.0)
