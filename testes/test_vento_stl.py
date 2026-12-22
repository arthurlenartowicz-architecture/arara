"""STL ASCII no túnel do AIJ. Só a geometria, na CPU, sem executar o escoamento."""
import math

import numpy as np
import pytest

from arara.modulos.vento.aij_casos import ler_stl
from arara.modulos.vento.dominio import montar_tunel
from arara.nucleo.geometria import caixa

L, B, H = 18, 4, 2  # comprimento, largura e altura em metros


@pytest.fixture
def bloco(tmp_path):
    """Doze triângulos, cada um com seus três vértices como no STL do caso E."""
    v, f = caixa(-L / 2, -B / 2, 0, L / 2, B / 2, H)
    arq = tmp_path / "bloco.stl"
    with arq.open("w", encoding="ascii") as stl:
        stl.write("solid bloco\n")
        for a, b, c in v[f].numpy():
            n = np.cross(b - a, c - a)
            x, y, z = n / np.linalg.norm(n)
            stl.write(f"  facet normal {x} {y} {z}\n    outer loop\n")
            for x, y, z in (a, b, c):
                stl.write(f"      vertex {x} {y} {z}\n")
            stl.write("    endloop\n  endfacet\n")
        stl.write("endsolid bloco\n")
    vertices, faces = ler_stl(arq)
    assert vertices.shape == (8, 3) and faces.shape == (12, 3)
    return vertices, faces


def medidas(bloco, giro, passo):
    # Vento de oeste (270°) mantém os eixos. De noroeste (315°) gira o bloco +45°.
    t = montar_tunel(*bloco, direcao=270 + giro, passo=passo, device="cpu")
    solido = t.solido[:, :, 1:].numpy()  # k=0 é a camada fantasma abaixo do chão
    volume = solido.sum() * passo**3
    frontal = solido.any(axis=0).sum() * passo**2
    assert frontal == t.info["frontal_m2"]

    # A conta analítica independe da triangulação. Desfaz o giro nos centros das células.
    x = t.origem[0] + (np.arange(t.forma[0])[:, None] + 0.5) * passo
    y = t.origem[1] + (np.arange(t.forma[1])[None, :] + 0.5) * passo
    a = math.radians(giro)
    u, v = x * math.cos(a) + y * math.sin(a), y * math.cos(a) - x * math.sin(a)
    planta = (np.abs(u) < L / 2) & (np.abs(v) < B / 2)
    z = (np.arange(solido.shape[2]) + 0.5) * passo
    np.testing.assert_array_equal(solido, planta[:, :, None] & (z < H))
    return volume, frontal


def test_bloco_alinhado_exato(bloco):
    assert medidas(bloco, 0, 1) == (L * B * H, B * H)


def test_bloco_girado_converge_ao_refinar(bloco):
    volume = L * B * H
    frontal = H * (L + B) / math.sqrt(2)
    anterior = (math.inf, math.inf)
    for passo in (1, 0.5, 0.25):
        vol, area = medidas(bloco, 45, passo)
        dv, da = abs(vol - volume), abs(area - frontal)
        # A altura é exata. Em planta, cada ponto dista no máximo meia diagonal
        # do centro. Expandir ou encolher cada face por essa distância limita o
        # erro de volume. A 45°, a largura projetada varia no máximo 2 passos.
        d = passo / math.sqrt(2)
        assert dv <= H * ((L + 2 * d) * (B + 2 * d) - L * B)
        assert da <= H * 2 * passo
        assert dv < anterior[0] and da < anterior[1]
        anterior = dv, da
