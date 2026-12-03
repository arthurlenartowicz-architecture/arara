r"""Converte a planilha do AIJ caso A (prédio 1:1:2, Meng & Hibi 1998) nos gabaritos CSV desta pasta.

Origem: https://www.aij.or.jp/jpn/publish/cfdguide/index_e.htm → "CaseA(1_1_2).xls" (baixado pelo
navegador em 2026-12-03; sha256 c2fab8c1494e777381c3819cb8874a10d3f1c5595f701d3f83119d09bad74cff).
Uso (precisa do xlrd): .venv\Scripts\python.exe testes\referencias\aij\converter.py
"""
import csv
import sys
from pathlib import Path

import xlrd

AQUI = Path(__file__).parent
ABAS = {  # aba → (arquivo, coluna inicial, cabeçalho)
    "Inflow": ("caso_a_entrada.csv", 1, ["z_b", "U", "su", "sv", "sw", "k"]),
    "Results (Ver. sec.)": ("caso_a_corte_vertical.csv", 1, ["x_b", "y_b", "z_b", "U", "V", "W", "su", "sv", "sw", "k"]),
    "Results(Hol. sec.; z=0.125b）": ("caso_a_z0125.csv", 1, ["x_b", "y_b", "z_b", "U", "V", "W", "su", "sv", "sw", "k"]),
    "Results (Hol. sec.; z=1.25b）": ("caso_a_z125.csv", 1, ["x_b", "y_b", "z_b", "U", "V", "W", "su", "sv", "sw", "k"]),
}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    wb = xlrd.open_workbook(str(AQUI / "CaseA(1_1_2).xls"))
    for aba, (nome, c0, cab) in ABAS.items():
        s = wb.sheet_by_name(aba)
        linhas = []
        for r in range(2, s.nrows):
            v = s.row_values(r)[c0:c0 + len(cab)]
            if all(isinstance(x, float) for x in v):
                linhas.append(v)
        if nome == "caso_a_z125.csv":       # a coluna z da planilha repete 0,125; a aba é z = 1,25b
            for v in linhas:
                v[2] = 1.25
        with open(AQUI / nome, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cab)
            w.writerows(linhas)
        print(nome, len(linhas), "linhas")


if __name__ == "__main__":
    main()
