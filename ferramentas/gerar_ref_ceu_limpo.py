# -*- coding: utf-8 -*-
"""Gabarito da onda 1 (funções do Jifto): céu limpo ASHRAE original com o ladybug-core.

Rodar com um Python que tenha o ladybug-core (o do Ladybug Tools ou `pip install ladybug-core`):
    python ferramentas/gerar_ref_ceu_limpo.py

Lê as altitudes solares do Ladybug em Curitiba (testes/referencias/curitiba/sol_ladybug.json), pega uma
hora a cada 7 (todas as horas do dia e da noite aparecem ao longo do ano) e grava DNI e DHI de
`ladybug.skymodel.ashrae_clear_sky` em testes/referencias/curitiba/ceu_limpo_ladybug.json.
"""
import io
import json
import os

from ladybug.skymodel import ashrae_clear_sky

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASTA = os.path.join(RAIZ, "testes", "referencias", "curitiba")
DIAS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)

with io.open(os.path.join(PASTA, "sol_ladybug.json"), encoding="utf-8") as f:
    g = json.load(f)
mes_da_hora = [m + 1 for m, n in enumerate(DIAS) for _ in range(24 * n)]
horas = list(range(0, 8760, 7))
alt = [g["altitude"][h] for h in horas]
mes = [mes_da_hora[h] for h in horas]
dni, dhi = [], []
for a, m in zip(alt, mes):
    d1, d2 = ashrae_clear_sky([a], m)
    dni.append(round(d1[0], 6))
    dhi.append(round(d2[0], 6))
saida = {"origem": "ladybug.skymodel.ashrae_clear_sky (sky_clearness = 1)", "horas": horas, "mes": mes,
         "altitude": alt, "dni": dni, "dhi": dhi}
with io.open(os.path.join(PASTA, "ceu_limpo_ladybug.json"), "w", encoding="utf-8") as f:
    json.dump(saida, f)
print("gravado", len(horas), "horas")
