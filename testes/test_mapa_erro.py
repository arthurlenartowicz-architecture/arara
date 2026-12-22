"""Testes na CPU, sem ler resultados de simulação."""
import importlib.util
import json

import numpy as np
import pytest

from arara.caminhos import FERRAMENTAS

_spec = importlib.util.spec_from_file_location("mapa_erro", FERRAMENTAS / "aij" / "mapa_erro.py")
mapa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mapa)


def test_grupos_e_giro():
    pasta, d, giro = mapa.direcao("D-0")
    plantas, torre = mapa.geometria(pasta, d, giro)
    pontos = np.array([[-.1375, .0625], [-.0875, .1125], [-.0875, .0625], [.0625, .0125], [1, 1]])
    assert tuple(mapa.classificar(pontos, plantas, torre, .1, giro[0])) == mapa.GRUPOS
    _, _, giro = mapa.direcao("D-45")
    np.testing.assert_allclose(np.array([1, 1]) @ giro, [np.sqrt(2), 0], atol=1e-8)


def test_json_sintetico(tmp_path):
    # Ordem inversa entre JSON e CSV. W é a única componente não nula.
    pasta, d, giro = mapa.direcao("D-22.5")
    linhas = [r for r in mapa.ler_csv(pasta / "points.csv")
              if r["instrument"] == "thermistor" and r["wind_direction_deg"] == "22.5" and r["Vs"]]
    xy = np.array([[r["x"], r["y"]] for r in linhas], float) @ giro
    xyz = np.column_stack((xy, np.full(len(xy), .005))) / .125
    obs = np.array([float(r["Vs"]) / 6.632 for r in linhas])
    u = np.zeros_like(xyz)
    u[:, 2] = -obs * .5
    p = {"xyz_b": xyz[::-1].T.tolist(), "total": u[::-1].T.tolist(), "ref_s": obs[::-1].tolist()}
    arq = tmp_path / "sintetico.json"
    arq.write_text(json.dumps({"pontos": {"thermistor": p}, "passo_m": 1, "passagens_pedidas": 6}))
    csv = tmp_path / "validation/results/caseD_openfoam12_realizableKE_pairs.csv"
    csv.parent.mkdir(parents=True)
    csv.write_text("instrument,wind_direction_deg,point_id,measured_over_UH,vector_over_UH,scalar_over_UH\n" +
                   "".join(f"thermistor,22.5,{r['point_id']},{float(r['Vs'])/6.65},{float(r['Vs'])/6.65},0\n"
                           for r in linhas))
    md = mapa.gerar("D-22.5", arq, tmp_path, tmp_path)
    assert "| Total | 66 | -50,0% | 0,0% | 50,0% | 0,0% |" in md
    assert (tmp_path / "sintetico.png").read_bytes().startswith(b"\x89PNG")
    assert len(mapa.ler_csv(tmp_path / "sintetico.csv")) == 66
    # Após o reprocessamento, a malha pode estar apenas no nome.
    sem_passo = tmp_path / "nucleo_aij_predio_b16_casoD-22.5_p6.json"
    sem_passo.write_text(json.dumps({"pontos": {"thermistor": p}, "passagens_pedidas": 6}))
    assert "b/16" in mapa.gerar("D-22.5", sem_passo, tmp_path, tmp_path)
    p["ref_s"][0] = 42
    with pytest.raises(ValueError, match="incompatível"):
        mapa.comparar("D-22.5", {"pontos": {"thermistor": p}}, tmp_path, pasta, d, giro)


def test_e_usa_estados_e_contorno_da_torre():
    pasta, d, giro = mapa.direcao("E-ac-225")
    plantas, torre = mapa.geometria(pasta, d, giro)
    assert len(plantas) > 500 and torre.shape == (4, 2)
    pasta, d, giro = mapa.direcao("E-bc-225")
    assert mapa.geometria(pasta, d, giro)[1] is None
