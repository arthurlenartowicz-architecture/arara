"""Comparação de solvers com previsões sintéticas, sem rede e sem GPU."""
import importlib.util
import json
from pathlib import Path

import pytest

arquivo = Path(__file__).resolve().parents[1] / "ferramentas/aij/comparar_solvers.py"
spec = importlib.util.spec_from_file_location("comparar_solvers", arquivo)
comp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comp)


def gravar(pasta, nome, dados):
    arq = pasta / nome
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(dados, encoding="utf-8")


def test_limites_inclusivos_e_correlacao():
    obs = [(0,), (1,), (2,), (3,)]
    pred = [(0.08,), (1.25,), (2.51,), (3,)]
    assert comp.nota(pred, obs, range(4)).startswith("75.0%")
    assert comp.nota(obs, obs, range(4)) == "100.0% · 1.000 · +0.000"
    assert comp.nota([(1,)] * 4, obs, range(4)) == "25.0% · — · -0.500"


def test_compara_apenas_pontos_comuns_e_preserva_rodadas(tmp_path):
    # A primeira posição do corte vertical também existe no plano z0125.
    ref = [[v / 4.491] for v in (0.208, -0.088, -0.667)]
    p = {"ref": ref, "xyz_b": [[-0.75], [0], [0.125]], "total": ref}
    for rotulo in ("p6", "p14"):
        gravar(tmp_path, f"nucleo_aij_predio_b10_{rotulo}.json", json.dumps({"pontos": {"vertical": p}}))
    gravar(tmp_path, "submissions/eddy3d-of12-measured-inlet/cases/A/probes.csv",
           "point_id,config,wind_direction_deg,U,V,W\n67,default,0,0,0,0\n1,default,0,0,1,-0.15\n")
    md = comp.relatorio(tmp_path, tmp_path)
    assert md.count("1/186 | 100.0% / 100.0% / 100.0% | 100.0% / 0.0% / 100.0%") == 2
    assert "_b10_p6" in md and "_b10_p14" in md
    assert all(f"## Caso {le}" in md for le in "ABCDE")


def test_d_usa_modulo_3d_e_referencia_medida(tmp_path):
    # Ponto 26 sem medição. O ponto 1 tem Vs = 1,296. As referências do JSON podem ser NaN.
    o = 1.296 / 6.632
    p = {"ref_s": [None, None], "xyz_b": [[-0.3, -1.1], [0.3, 0.5], [0.04, 0.04]],
         "total": [[0, 0], [0, 0], [0, -o]]}
    gravar(tmp_path, "nucleo_aij_predio_b10_casoD-0_p6.json", json.dumps({"pontos": {"thermistor": p}}))
    rel = "validation/results/caseD_openfoam12_realizableKE_pairs.csv"
    cab = "instrument,wind_direction_deg,point_id,measured_over_UH,scalar_over_UH,vector_over_UH\n"
    linha = f"thermistor,0.0,1,{1.296/6.65},0,{1.296/6.65}\n"
    gravar(tmp_path, rel, cab + linha)
    md = comp.relatorio(tmp_path, tmp_path)
    assert "1/66 | 100.0% · — · +0.000 | 100.0% · — · +0.000" in md
    gravar(tmp_path, rel, cab + linha * 2)
    with pytest.raises(ValueError, match="repete"):
        comp.relatorio(tmp_path, tmp_path)


def test_e_separa_estados_e_direcoes(tmp_path):
    gravar(tmp_path, "validation/results/caseE_openfoam12_realizableKE_pairs.csv",
           "config,wind_direction,point_id,measured_ratio,scalar_ratio,vector_ratio\n"
           "bc,SW,1,0.257665265,0.25,0\nac,SW,1,0.15856324,0,0.16\n")
    md = comp.relatorio(tmp_path, tmp_path)
    assert "E-bc-225 | escalar | — | openfoam12_realizableKE | 1/80 | — | 0.0%" in md
    assert "E-ac-225 | escalar | — | openfoam12_realizableKE | 1/80 | — | 100.0%" in md
    assert "E-ac-0 | escalar | — | — | 0/80" in md
