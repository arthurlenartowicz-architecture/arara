# -*- coding: utf-8 -*-
"""Gabarito da 5a4 (UTCI com vento fixo) com o ladybug_comfort.

Rodar com o Python do Ladybug Tools (não o da .venv):
    "C:\\Program Files\\ladybug_tools\\python\\python.exe" ferramentas\\gerar_ref_utci_vento.py

Lê o gabarito da 4a (testes/referencias/curitiba/termico_ladybug.json): T_ar e UR hora a hora e a MRT do
caso céu 1 / corpo 1. Calcula o UTCI de cada hora com o vento FIXO em 0,5, 2 e 5 m/s (a 10 m) e grava
testes/referencias/curitiba/utci_vento_fixo_ladybug.json.
"""
import io
import json
import os

from ladybug_comfort.utci import universal_thermal_climate_index

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASTA = os.path.join(RAIZ, "testes", "referencias", "curitiba")
VENTOS = (0.5, 2.0, 5.0)

with io.open(os.path.join(PASTA, "termico_ladybug.json"), encoding="utf-8") as f:
    g = json.load(f)
ta, rh = g["entradas"]["ta"], g["entradas"]["rh"]
caso = g["casos"][0]
mrt = caso["mrt"]
saida = {"origem": "ladybug_comfort.utci.universal_thermal_climate_index", "caso": {
    "sky_exposure": caso["sky_exposure"], "fract_exposed": caso["fract_exposed"]},
    "ventos": list(VENTOS),
    "utci": [[round(universal_thermal_climate_index(ta[h], mrt[h], v, rh[h]), 9) for h in range(len(ta))]
             for v in VENTOS]}
with io.open(os.path.join(PASTA, "utci_vento_fixo_ladybug.json"), "w", encoding="utf-8") as f:
    f.write(json.dumps(saida, ensure_ascii=True))
print("ok: %d horas x %d ventos" % (len(ta), len(VENTOS)))
