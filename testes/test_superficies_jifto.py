"""Onda 1 (funções do Jifto): propriedades de superfície para a chuva e o ruído (ondas 2 e 3).

Referência: as tabelas das fontes, conferidas valor a valor (TxDOT Hydraulic Design Manual, Tab. 4-10, para o
coeficiente de escoamento; ISO 9613-2, 7.3.1, para o fator de solo G)."""
import pytest

from arara.nucleo.materiais import Biblioteca, ErroMaterial
from arara.servidor.biblioteca import catalogo_materiais as catalogo

# (mínimo, máximo) da Tab. 4-10 do TxDOT
TXDOT = {"asfalto": (0.85, 0.95), "asfalto_envelhecido": (0.85, 0.95), "concreto_aparente": (0.90, 0.95),
         "piso_concreto_externo": (0.90, 0.95), "tijolo_aparente": (0.70, 0.85), "telha_de_barro": (0.75, 0.95),
         "grama": (0.18, 0.22), "vegetacao": (0.18, 0.22)}
ISO9613 = {"grama": 1.0, "vegetacao": 1.0, "agua": 0.0, "asfalto": 0.0, "piso_concreto_externo": 0.0}


@pytest.fixture(scope="module")
def bib():
    return Biblioteca.carregar()


def test_coeficiente_de_escoamento_e_o_meio_da_faixa_da_tabela(bib):
    for i, (lo, hi) in TXDOT.items():
        s = bib.superficie(i)
        assert s["C_escoamento"] == pytest.approx((lo + hi) / 2), i
        assert bib.acabamentos[i]["faixa_C"] == [lo, hi]
        assert "TxDOT" in bib.acabamentos[i]["fonte_C"]


def test_fator_de_solo_da_iso_9613(bib):
    for i, g in ISO9613.items():
        assert bib.superficie(i)["G_solo"] == g, i
    assert bib.superficie("pintura_branca")["G_solo"] is None        # pele de parede: não se aplica


def test_superficie_sem_rho_solo_usa_1_menos_alfa(bib):
    s = bib.superficie("pintura_branca")
    assert s["rho_solo"] == pytest.approx(1 - s["alfa"])
    with pytest.raises(ErroMaterial):
        bib.superficie("nao_existe")


def test_catalogo_do_servidor_leva_os_campos_novos():
    acab = {a["id"]: a for a in catalogo()["acabamentos"]}
    assert acab["grama"]["G_solo"] == 1.0 and acab["grama"]["C_escoamento"] == pytest.approx(0.20)
    assert "C_escoamento" not in acab["pintura_branca"]
