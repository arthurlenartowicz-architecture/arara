"""Onda 1 (funções do Jifto): sombras e trajetória solar para desenhar.

Referências analíticas: a sombra de uma caixa de altura H com o sol na altitude a e azimute z vai até
H / tan(a) do lado oposto ao sol; a área é a da planta somada à do "rastro" projetado. A trajetória usa a
posição solar do motor (validada contra o Ladybug em test_sol.py): o arco de 21/06 tem a menor altura
máxima do ano em Curitiba e o meio-dia solar fica ao norte."""
import math

import pytest
import torch

from arara.nucleo import sombras as sb
from arara.nucleo.cena import CODIGO, Variante
from arara.nucleo.clima import Local
from arara.nucleo.geometria import caixa

CURITIBA = Local("Curitiba", "PR", "BRA", "teste", "838420", -25.43, -49.27, -3.0, 935.0)


def _caixa(h=10.0, lado=10.0):
    v, f = caixa(0, 0, 0, lado, lado, h)
    n = f.shape[0]
    return Variante(v, f, torch.full((n,), CODIGO["fachada"]), torch.full((n,), 0.3), torch.zeros(n))


@pytest.mark.parametrize("alt,az", [(45.0, 0.0), (30.0, 90.0), (60.0, 225.0)])
def test_area_da_sombra_de_uma_caixa(alt, az):
    h, lado = 10.0, 10.0
    a, z = math.radians(alt), math.radians(az)
    sol = [math.cos(a) * math.sin(z), math.cos(a) * math.cos(z), math.sin(a)]
    r = sb.sombra_contornos(_caixa(h, lado), sol, passo=0.1)
    L = h / math.tan(a)                                  # comprimento do rastro
    dx, dy = abs(L * math.sin(z)), abs(L * math.cos(z))
    area = lado * lado + lado * dx + lado * dy           # planta + rastro (soma de Minkowski com o segmento)
    assert r["area"] == pytest.approx(area, rel=0.03)
    pts = torch.tensor([p for s in r["segmentos"] for p in s])
    # a sombra vai para o lado contrário ao sol
    if abs(sol[1]) > 1e-6:
        alcance = float(pts[:, 1].min()) if sol[1] > 0 else float(pts[:, 1].max()) - lado
        assert abs(alcance) == pytest.approx(dy, abs=0.2)


def test_sol_abaixo_do_horizonte_sem_sombra():
    assert sb.sombra_contornos(_caixa(), [1.0, 0.0, -0.1])["area"] == 0.0


def test_contorno_fechado():
    """Cada ponto do contorno aparece num número par de segmentos (polígonos fechados)."""
    r = sb.sombra_contornos(_caixa(), [0.0, -0.5, 0.8], passo=0.5)
    cont = {}
    for s in r["segmentos"]:
        for p in s:
            k = (round(p[0], 6), round(p[1], 6))
            cont[k] = cont.get(k, 0) + 1
    assert cont and all(v % 2 == 0 for v in cont.values())


def test_trajetoria_solar_curitiba():
    t = sb.trajetoria(CURITIBA, raio=100.0)
    assert len(t["arcos"]) == 12 and 10 <= len(t["analemas"]) <= 16
    alt_max = {a["mes"]: max(p[2] for p in a["pontos"]) for a in t["arcos"]}
    assert min(alt_max, key=alt_max.get) == 6 and max(alt_max, key=alt_max.get) in (12, 1)
    # 21/06 ao meio-dia solar: sol ao norte, altura ≈ 90 − 25,4 − 23,4 = 41,2°
    jun = next(a for a in t["arcos"] if a["mes"] == 6)
    topo = max(jun["pontos"], key=lambda p: p[2])
    assert topo[1] > 0
    assert math.degrees(math.asin(topo[2] / 100.0)) == pytest.approx(41.2, abs=0.5)
    assert all(abs(math.dist(p, (0, 0, 0)) - 100.0) < 1e-6 for a in t["arcos"] for p in a["pontos"])
