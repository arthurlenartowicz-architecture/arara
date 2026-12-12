"""4g6 · biblioteca na interface: GET /materiais (aba Materiais do painel, componente Construção) e
o gene de construção com só parte das opções.

Referência: a própria conta da NBR 15220-2 (U = 1 / (Rsi + Σ R + Rse) nas construções de uma
seção só) e os valores da `nucleo/materiais.py`, que já foram validados na 4g1."""
import json
import threading
import urllib.request

import pytest

from arara.nucleo.materiais import Biblioteca
from arara.nucleo.parametros import Categorico, Espaco
from arara.servidor import protocolo as pr
from arara.servidor.biblioteca import ELEMENTOS, catalogo_materiais
from arara.servidor.geradores import CATALOGO, Gerador
from arara.servidor.rede import criar


@pytest.fixture(scope="module")
def cat():
    return catalogo_materiais()


def test_rota_materiais():
    srv = criar(porta=0)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/materiais", timeout=30) as r:
            d = json.loads(r.read().decode("utf-8"))
    finally:
        srv.shutdown()
        srv.server_close()
    assert d["versao"] == pr.VERSAO
    assert set(d["elementos"]) == set(ELEMENTOS)
    assert d["padroes"]["parede"] == "parede_bloco_ceramico_9"


def test_valores_iguais_a_biblioteca(cat):
    bib = Biblioteca.carregar()
    assert cat["padroes"] == bib.padroes
    for el in ELEMENTOS:
        ids = [x["id"] for x in cat["elementos"][el]]
        assert set(ids) == set(bib.vidros() if el == "vidro" else bib.construcoes(el))
        assert cat["padroes"][el] in ids
    for el in ("parede", "cobertura", "piso_solo", "piso_interno"):
        for x in cat["elementos"][el]:
            c = bib.construcao(x["id"])
            assert x["U"] == c.transmitancia() and x["CT"] == c.capacidade_termica()
            assert x["atraso"] == c.atraso_nbr() and x["alfa_ext"] == c.alfa_ext
    v = next(x for x in cat["elementos"]["vidro"] if x["id"] == "vidro_simples_incolor_6")
    assert (v["U"], v["FS"], v["tau_vis"]) == (5.778, 0.819, 0.881)
    # as brasileiras (padrão) vêm antes das Honeybee e das ASHRAE
    grupos = [x["grupo"] for x in cat["elementos"]["parede"]]
    assert grupos == sorted(grupos, key=["brasileira", "honeybee", "ashrae"].index)


def test_camadas_da_miniatura_dao_o_U(cat):
    """Nas construções de uma seção, as camadas mostradas fecham o U pela NBR 15220-2."""
    bib = Biblioteca.carregar()
    n = 0
    for el in ("parede", "cobertura", "piso_solo", "piso_interno"):
        for x in cat["elementos"][el]:
            c = bib.construcao(x["id"])
            if len(c.secoes) != 1:
                continue
            r = sum(k["R"] if "R" in k else k["e"] / k["lambda"] for k in x["camadas"])
            fluxo = {"parede": "horizontal"}.get(el, "descendente")
            assert 1.0 / (c.rsi[fluxo] + r + c.rse) == pytest.approx(x["U"], rel=1e-9), x["id"]
            assert x["espessura"] == pytest.approx(sum(k["e"] for k in x["camadas"]))
            n += 1
    assert n > 30


def test_acabamentos_de_chao(cat):
    a = {x["id"]: x for x in cat["acabamentos"]}
    assert a["grama"]["grupo"] == "chao" and a["grama"]["rho_solo"] == 0.25
    assert a["asfalto_envelhecido"]["rho_solo"] == 0.15
    p = next(x for x in cat["acabamentos"] if x["grupo"] == "pele")
    assert p["rho_solo"] == pytest.approx(1 - p["alfa"])


def test_gene_com_parte_das_opcoes(cat):
    todas = next(p for p in CATALOGO["predio"]["parametros"] if p["nome"] == "construcao_parede")["opcoes"]
    # o que o gene oferece é o que o catálogo marca como "no_gene"
    assert set(todas) - {"padrao"} == {x["id"] for x in cat["elementos"]["parede"] if x["no_gene"]}
    escolha = ("padrao", "parede_concreto_10")
    assert escolha[1] in todas
    g = Gerador("predio", espaco=Espaco([Categorico("construcao_parede", escolha)]))
    assert g({"construcao_parede": "parede_concreto_10"}).construcoes["parede"] == "parede_concreto_10"
    with pytest.raises(pr.ErroProtocolo, match="não são opções"):
        Gerador("predio", espaco=Espaco([Categorico("construcao_parede", ("padrao", "parede_de_papel"))]))
