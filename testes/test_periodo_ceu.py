"""Onda 1 (funções do Jifto): horas de sol num dia, numa estação ou num intervalo, e radiação com o céu
escolhido (limpo ASHRAE ou só difuso).

Referências:
- horas de sol: o sol do Ladybug em Curitiba (sol_ladybug.json, meio da hora). Num plano sem obstrução, as
  horas de sol do período = horas com o sol acima do horizonte (e na frente da parede, para a fachada).
- céu limpo: `ladybug.skymodel.ashrae_clear_sky` (gabarito de ferramentas/gerar_ref_ceu_limpo.py).
Nada aqui precisa do EPW: o clima é montado com a localização do gabarito do Ladybug."""
import math

import pytest
import torch

from arara.modulos.sol_luz.modulo import SOL_LUZ
from arara.nucleo import periodo as per
from arara.nucleo.cache import Cache
from arara.nucleo.cena import CODIGO, CenaLote, Variante
from arara.nucleo.clima import CAMPOS, Clima, Local
from arara.nucleo.geometria import retangulo
from arara.nucleo.motor import avaliar
from testes.referencias import PASTA, carregar

DIAS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


@pytest.fixture(scope="module")
def lb():
    return carregar(PASTA / "curitiba", "sol_ladybug.json")


def clima_de(lb) -> Clima:
    """Clima de Curitiba só com a localização do gabarito do Ladybug e o calendário de 2017."""
    mes = torch.tensor([m + 1 for m, n in enumerate(DIAS) for _ in range(24 * n)])
    dia = torch.tensor([d + 1 for n in DIAS for d in range(n) for _ in range(24)])
    hora = torch.arange(1, 25).repeat(365)
    z = torch.zeros(8760, dtype=torch.float64)
    dados = {k: z.clone() for k in CAMPOS}
    dados["temp_bulbo_seco"] += 20.0
    dados["temp_orvalho"] += 10.0
    dados["umidade_relativa"] += 50.0
    dados["pressao"] += 101_325.0
    loc = Local("Curitiba", "PR", "BRA", "Ladybug", "838420", lb["latitude"], lb["longitude"], lb["fuso"],
                lb["elevacao"])
    return Clima(loc, mes, dia, hora, dados)


def test_mascara_de_periodos(lb):
    c = clima_de(lb)
    assert int(per.mascara(c).sum()) == 8760
    assert int(per.mascara(c, "06-21").sum()) == 24
    assert int(per.mascara(c, "11-01/02-28").sum()) == 24 * (30 + 31 + 31 + 28)      # vira o ano
    # no sul, o verão vai de 21/12 a 19/03 (inverno do norte): 11 + 31 + 28 + 19 dias
    assert int(per.mascara(c, "verao").sum()) == 24 * (11 + 31 + 28 + 19)
    assert int(per.mascara(c, "06-21", horas=[9, 15]).sum()) == 6                    # 9,5 … 14,5
    with pytest.raises(ValueError):
        per.mascara(c, "02-30")
    with pytest.raises(ValueError):
        per.opcoes({"ceu": "nublado"})


def _plano_entorno():
    v, f = retangulo(-5, -5, 5, 5)
    n = f.shape[0]
    return Variante(v, f, torch.full((n,), CODIGO["entorno"]), torch.full((n,), 0.2), torch.zeros(n))


def _parede_norte():
    """Parede vertical de 10 × 3 m com a face para o norte (+y), sozinha."""
    v = torch.tensor([[10, 0, 0], [0, 0, 0], [0, 0, 3], [10, 0, 3]], dtype=torch.float64)
    f = torch.tensor([[0, 1, 2], [0, 2, 3]])
    return Variante(v, f, torch.full((2,), CODIGO["fachada"]), torch.full((2,), 0.3), torch.zeros(2))


@pytest.mark.parametrize("periodo", [None, "06-21", "12-21", "inverno", "verao", "03-01/05-31"])
def test_horas_de_sol_sem_obstrucao_contra_o_sol_do_ladybug(lb, periodo):
    c = clima_de(lb)
    alt = torch.tensor(lb["altitude"])
    az = torch.deg2rad(torch.tensor(lb["azimute"]))
    no_periodo = per.mascara(c, periodo)
    ref_plano = int(((alt > 0) & no_periodo).sum())
    ref_norte = int(((alt > 0) & (torch.cos(az) > 0) & no_periodo).sum())     # sol do lado norte
    op = {"sol_luz": {"periodo": periodo}} if periodo else {}
    cena = CenaLote([_plano_entorno(), _parede_norte()], c, device="cpu", opcoes=op)
    r = avaliar(cena, ["sol_luz.horas_sol_entorno", "sol_luz.horas_sol_fachada"], "rapido", Cache())
    plano, parede = r["sol_luz.horas_sol_entorno"], r["sol_luz.horas_sol_fachada"]
    # nascer e pôr do sol: o Arara e o Ladybug podem discordar numa hora de cada ponta quando o sol
    # está a frações de grau do horizonte (refração); tolerância de 1 hora a cada 10 dias
    tol = max(1, no_periodo.sum().item() / 24 / 10)
    assert plano[0].item() == pytest.approx(ref_plano, abs=tol)
    assert parede[1].item() == pytest.approx(ref_norte, abs=tol)
    assert math.isnan(plano[1].item()) and math.isnan(parede[0].item())       # cada variante tem só uma


def test_ceu_limpo_contra_ladybug():
    g = carregar(PASTA / "curitiba", "ceu_limpo_ladybug.json")
    dni, dhi = per.ceu_limpo_ashrae(torch.tensor(g["altitude"], dtype=torch.float64), torch.tensor(g["mes"]))
    # o Arara zera o sol abaixo de 0,001 W/m² (rente ao horizonte); fora isso, igual ao Ladybug
    assert (dni - torch.tensor(g["dni"])).abs().max().item() < 1e-3
    assert (dhi - torch.tensor(g["dhi"])).abs().max().item() < 1e-3
    assert float(torch.tensor(g["dni"]).max()) > 800                          # há horas de sol forte


def test_radiacao_com_ceu_escolhido_no_modulo(lb):
    """Num plano horizontal sem obstrução, a radiação anual = Σ GHI do céu (o solo não conta para cima).
    Céu limpo: Σ (DHI + DNI·sen h) do modelo ASHRAE; difuso: só a parte difusa."""
    c = clima_de(lb)
    c.dados["dhi"] = torch.full((8760,), 100.0, dtype=torch.float64) * (torch.tensor(lb["altitude"]) > 0)
    c.dados["dni"] = torch.full((8760,), 300.0, dtype=torch.float64) * (torch.tensor(lb["altitude"]) > 0)
    v, f = retangulo(-5, -5, 5, 5, z=0.0)
    n = f.shape[0]
    cob = Variante(v, f, torch.full((n,), CODIGO["cobertura"]), torch.full((n,), 0.2), torch.zeros(n))
    res = {}
    for ceu in ("epw", "limpo", "difuso"):
        cena = CenaLote([cob], c, device="cpu", opcoes={"sol_luz": {"ceu": ceu}})
        res[ceu] = avaliar(cena, ["sol_luz.radiacao_cobertura"], "rapido", Cache())["sol_luz.radiacao_cobertura"].item()
    sol, _ = SOL_LUZ._clima(CenaLote([cob], c, device="cpu"), Cache(), 1)
    s = torch.sin(torch.deg2rad(sol.altitude)).clamp(min=0)
    dni_l, dhi_l = per.ceu_limpo_ashrae(sol.altitude, c.mes)
    esperado = {"epw": float((c["dhi"] + c["dni"] * s).sum()) / 1000,
                "limpo": float((dhi_l + dni_l * s).sum()) / 1000,
                "difuso": float(c["dhi"].sum()) / 1000}
    for ceu, e in esperado.items():
        assert res[ceu] == pytest.approx(e, rel=0.03), ceu      # discretização do céu em patches
    assert res["limpo"] > res["epw"] > res["difuso"]
