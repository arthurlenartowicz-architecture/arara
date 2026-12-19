"""Onda 1 (funções do Jifto): exportar campos em CSV, PNG e GeoTIFF. Referência: ida e volta (gravar e ler
de novo dá os mesmos números) e, se houver o tifffile instalado, a leitura do GeoTIFF por ele."""
import csv
import math

import pytest
import torch

from arara.nucleo import exportar as ex
from arara.nucleo.cena import CODIGO
from arara.nucleo.contrato import Campo


def campo_xadrez(nx=6, ny=4, passo=1.0, variantes=1):
    """Dois triângulos por célula de uma grade em planta; valor = 10·i + j na célula (i coluna, j linha)."""
    tri, val, var = [], [], []
    for k in range(variantes):
        for j in range(ny):
            for i in range(nx):
                x, y = i * passo, j * passo
                a, b, c, d = [x, y, 0], [x + passo, y, 0], [x + passo, y + passo, 0], [x, y + passo, 0]
                tri += [[a, b, c], [a, c, d]]
                val += [10.0 * i + j + 100 * k] * 2
                var += [k, k]
    t = torch.tensor(tri, dtype=torch.float64)
    n = t.shape[0]
    return Campo("m/s", t, torch.tensor(val, dtype=torch.float64), torch.full((n,), passo ** 2 / 2),
                 torch.tensor(var), torch.full((n,), CODIGO["entorno"]))


def test_csv_ida_e_volta(tmp_path):
    c = campo_xadrez(variantes=2)
    p = ex.campo_csv(c, tmp_path / "c.csv")
    linhas = list(csv.DictReader(open(p, encoding="utf-8")))
    assert len(linhas) == c.valores.shape[0]
    assert {r["rotulo"] for r in linhas} == {"entorno"}
    assert [float(r["valor_m/s"]) for r in linhas] == c.valores.tolist()
    cx = ex.centros(c)
    assert float(linhas[5]["x"]) == pytest.approx(float(cx[5, 0]), abs=1e-4)


def test_grade_reproduz_as_celulas():
    g = ex.grade(campo_xadrez(), passo=1.0)
    assert g.valores.shape == (4, 6)
    assert (g.x0, g.y0, g.passo) == (0.0, 4.0, 1.0)
    for j in range(4):
        for i in range(6):
            assert g.valores[3 - j, i].item() == pytest.approx(10 * i + j)   # linha 0 = norte


def test_geotiff_ida_e_volta(tmp_path):
    g = ex.grade(campo_xadrez(), passo=1.0)
    g.valores[0, 0] = float("nan")
    p = ex.grade_geotiff(g, tmp_path / "c.tif")
    h = ex.ler_geotiff(p)
    assert (h.x0, h.y0, h.passo) == (g.x0, g.y0, g.passo)
    assert torch.allclose(h.valores, g.valores, equal_nan=True)
    tifffile = pytest.importorskip("tifffile")
    with tifffile.TiffFile(p) as t:
        arr = t.asarray()
        assert arr.shape == (4, 6) and math.isnan(arr[0, 0]) and arr[3, 5] == pytest.approx(50.0)
        assert t.pages[0].tags["ModelPixelScaleTag"].value[:2] == (1.0, 1.0)
        assert t.pages[0].tags["ModelTiepointTag"].value[3:5] == (0.0, 4.0)


def test_png_ida_e_volta(tmp_path):
    g = ex.grade(campo_xadrez(), passo=1.0)
    g.valores[0, 0] = float("nan")
    p = ex.grade_png(g, tmp_path / "c.png", escala_px=2)
    w, h, linhas = ex.ler_png(p)
    assert (w, h) == (12, 8)
    assert linhas[0][3] == 0                                           # NaN = transparente
    assert tuple(linhas[0][-4:-1]) == ex.PALETA[-1]                    # maior valor (nordeste) = última cor
    assert tuple(linhas[7][0:3]) == ex.PALETA[0]                       # menor valor = primeira cor


def test_exportar_campos_grava_tudo(tmp_path):
    feitos = ex.exportar_campos({"vento.velocidade_pedestre": campo_xadrez()}, tmp_path,
                                ("csv", "png", "geotiff"))
    assert sorted(p.rsplit(".", 1)[1] for p in feitos) == ["csv", "png", "tif"]
