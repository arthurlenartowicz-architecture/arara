"""Casos B a E do AIJ para o Jifto (ferramentas/jifto/preparar_aij_casos.py e comparar_aij_casos.py). CPU."""
import csv
import importlib.util
import json

import numpy as np

from arara.caminhos import FERRAMENTAS


def _modulo(nome):
    spec = importlib.util.spec_from_file_location(nome, FERRAMENTAS / "jifto" / f"{nome}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_d0_escalado_para_os_pontos_ficarem_a_1_5_m():
    prep = _modulo("preparar_aij_casos")
    d = prep.preparar("D-0")
    assert abs(d["escala"] - 3.75) < 1e-9 and len(d["pontos"]) == 66
    assert all(abs(p["z"] - 1.5) < 1e-9 for p in d["pontos"])
    assert abs(d["H_m"] - 75.0) < 1e-6 and abs(d["resolucoes"]["rel16"] - 0.625 * 3.75) < 1e-3
    fator = np.array([p["fator_entrada"] for p in d["pontos"]])
    assert np.all((fator > 0.3) & (fator < 1.0))      # pedestre abaixo da referência


def test_comparar_com_campo_uniforme_da_o_perfil_de_entrada(tmp_path):
    prep, comp = _modulo("preparar_aij_casos"), _modulo("comparar_aij_casos")
    d = prep.preparar("C-0D-0")
    arq = tmp_path / "C-0D-0.json"
    arq.write_text(json.dumps(d), encoding="utf-8")
    x0, y0, _, x1, y1, _ = d["dominio"]
    with open(tmp_path / "aijcaso_C-0D-0_rel16_pontos.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["x", "y", "z", "velocidade"])
        for x in np.arange(x0, x1, 1.0):
            for y in np.arange(y0, y1, 1.0):
                w.writerow([x, y, 1.5, 5.0])
    (tmp_path / "aijcaso_C-0D-0_rel16_resumo.json").write_text(json.dumps(
        {"parametros": {"arquivo": str(arq), "resolucao": 0.469}, "opcoes": {"arquivo_caso": str(arq)}}))
    comp.main(tmp_path, tmp_path / "sem_arara")
    linhas = list(csv.DictReader(open(tmp_path / "comparacao_aij_casos" / "pontos.csv", encoding="utf-8")))
    assert len(linhas) == 120
    assert all(abs(float(r["Jifto rel16"]) - p["fator_entrada"]) < 1e-3 for r, p in zip(linhas, d["pontos"]))
