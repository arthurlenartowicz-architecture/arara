"""Etapa 4g4: superfícies externas (acabamento do chão do entorno no UTCI).

Validação contra o Ladybug (LB Outdoor Solar MRT, floor_reflectance) com os valores dos
acabamentos de chão da biblioteca (ferramentas/gerar_ref_mrt_solo.py): MRT hora a hora e, no
módulo, o UTCI do campo aberto com o chão de cada acabamento.
"""
import pytest
import torch

import arara.modulos.termico  # noqa: F401
from arara.modulos.termico import conforto_externo as ce
from arara.nucleo.cena import CenaLote
from arara.nucleo.clima import ler_epw
from arara.nucleo.geometria import retangulo
from arara.nucleo.materiais import Biblioteca
from arara.nucleo.motor import avaliar
from arara.servidor import protocolo as pr
from testes.conftest import PASTA_EPW
from testes.referencias import PASTA, carregar

REF = PASTA / "curitiba" / "mrt_solo_ladybug.json"
REF_4A = PASTA / "curitiba" / "termico_ladybug.json"
EPW = PASTA_EPW / "BRA_PR_Curitiba.838420_INMET.epw"
precisa_ref = pytest.mark.skipif(not (REF.is_file() and REF_4A.is_file() and EPW.is_file()),
                                 reason="rode ferramentas/gerar_ref_mrt_solo.py (Python do Ladybug)")
BIB = Biblioteca.carregar()
ACAB = {round(1 - 0.915, 3): "asfalto", 0.15: "asfalto_envelhecido", 0.25: "grama", 0.30: "piso_concreto_externo"}


def _rho(i):
    a = BIB.acabamentos[i]
    return a.get("rho_solo", 1 - a["alfa"])


def test_acabamentos_de_chao():
    for rho, i in ACAB.items():
        assert _rho(i) == pytest.approx(rho, abs=1e-9)
        assert BIB.acabamentos[i]["fonte"]


@precisa_ref
def test_mrt_com_refletancia_do_chao_contra_ladybug():
    ref, r4 = carregar(PASTA / "curitiba", "mrt_solo_ladybug.json"), carregar(PASTA / "curitiba", "termico_ladybug.json")
    e = {k: torch.tensor(v, dtype=torch.float64) for k, v in r4["entradas"].items()}
    alt = torch.tensor(r4["casos"][0]["altitude"], dtype=torch.float64)
    corpo = torch.ones(1, 8760, dtype=torch.float64)
    rhos = torch.tensor([c["rho"] for c in ref["casos"]], dtype=torch.float64)
    # por pessoa (S,): uma pessoa por refletância, na mesma chamada
    mrt = ce.mrt_externa(e["ta"], e["ir"], e["dhi"], e["dni"], alt, torch.ones(len(rhos)),
                         corpo.expand(len(rhos), -1), rhos)
    for i, c in enumerate(ref["casos"]):
        assert (mrt[i] - torch.tensor(c["mrt"])).abs().max().item() < 1e-4, c["rho"]
        um = ce.mrt_externa(e["ta"], e["ir"], e["dhi"], e["dni"], alt, torch.ones(1), corpo, c["rho"])[0]
        assert torch.allclose(um, mrt[i], atol=1e-9)
    assert (mrt[-1] - mrt[0]).max().item() > 0.5          # chão claro devolve mais sol


@precisa_ref
def test_utci_campo_aberto_por_acabamento(capsys):
    """Entorno plano com o acabamento → o caso campo aberto do LB com aquele floor_reflectance
    (mesma tolerância do teste da 4a: o sol no meio da hora × hora cheia)."""
    ref = carregar(PASTA / "curitiba", "mrt_solo_ladybug.json")
    clima = ler_epw(EPW)
    v, f = retangulo(-10, -10, 10, 10)
    variantes = []
    for c in ref["casos"]:
        m = {"entorno": {"vertices": v.tolist(), "faces": f.tolist(), "acabamento": ACAB[c["rho"]]}}
        variantes.append(pr.variante_de(m))
    r = avaliar(CenaLote(variantes, clima), ["termico.utci_conforto", "termico.utci_calor", "termico.utci_frio"],
                "rapido")
    for i, c in enumerate(ref["casos"]):
        with capsys.disabled():
            # só ASCII: o console do Windows (cp1252) não imprime ρ e quebra o teste
            print(f"\nrho {c['rho']:.3f}: calor {r['termico.utci_calor'][i].item():.2f} x LB {c['calor_pct']:.2f}; "
                  f"conforto {r['termico.utci_conforto'][i].item():.2f} x {c['conforto_pct']:.2f}")
        assert r["termico.utci_conforto"][i].item() == pytest.approx(c["conforto_pct"], abs=1.0)
        assert r["termico.utci_calor"][i].item() == pytest.approx(c["calor_pct"], abs=1.0)
        assert r["termico.utci_frio"][i].item() == pytest.approx(c["frio_pct"], abs=0.3)
    calor = r["termico.utci_calor"].cpu()
    assert calor[-1] >= calor[0]                          # concreto (claro) ≥ asfalto


def test_acabamento_pelo_protocolo_e_padrao():
    v, f = retangulo(-5, -5, 5, 5)
    base = {"entorno": {"vertices": v.tolist(), "faces": f.tolist()}}
    w = pr.variante_de(base)
    assert w.acabamento_face is None                      # sem acabamento: ρ = 0,25 como antes
    w = pr.variante_de(base, materiais={"entorno": {"acabamento": "grama"}})
    assert w.acabamentos_face == ("grama",) and (w.acabamento_face == 0).all()
    m = {"entorno": [dict(base["entorno"], acabamento="asfalto")]}
    w2 = pr.variante_de(m, materiais={"entorno": {"acabamento": "grama"}})   # a malha manda
    assert w2.acabamentos_face == ("asfalto",)
    assert pr.variante_de(pr.malhas_de_variante(w2)).acabamentos_face == ("asfalto",)
    with pytest.raises(pr.ErroProtocolo):
        pr.variante_de(base, materiais={"entorno": {"acabamento": "nao_existe"}})
