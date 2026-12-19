"""Diagnóstico depois da fila da madrugada (5-vento-ia.md, "turbulência de entrada: espectro"): a variante B
(vk + t_vw 0,5 + zona congelada) chegou ao prédio com σu 15% abaixo do alvo (o ganho de u fica 1 pela regra da
calibração única), e a esteira ficou mais longa. Aqui, uma 2ª iteração dos ganhos dos três componentes:
ganho_k ← ganho_k / razão_k do perfil incidente de B (média de 0,125b a 2b), depois incidente e prédio b/10,
sementes 0 e 1 (rótulos _ent_b2, _ent_b2s1; ~50 min). Mudança de método só para diagnóstico.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rodar_vento_entrada_noite as fila  # noqa: E402

if __name__ == "__main__":
    RES = fila.RES
    cal = json.loads((RES / "nucleo_aij_vazio_calibrar_ent_b.json").read_text(encoding="utf-8"))["ganhos_novos"]
    rz = json.loads((RES / "nucleo_aij_vazio_incidente_ent_b.json").read_text(encoding="utf-8"))["razoes"]
    g = [f"{c / rz[k]:.4f}" for c, k in zip(cal, "uvw")]
    fila.log(f"DIAGNÓSTICO B2: ganhos {g} (calibração {cal}, razões do incidente B {rz})")
    s = "ferramentas/validar_vento_nucleo_aij.py"
    op = fila.OB + ["--ganhos", *g]
    if fila.rodar([s, "incidente", "--rotulo", "_ent_b2", *op], RES / "nucleo_aij_vazio_incidente_ent_b2.json"):
        novos = []
        if fila.rodar([s, "predio", "--rotulo", "_ent_b2", "--semente", "0", *op], RES / "nucleo_aij_predio_ent_b2.json"):
            novos.append(RES / "nucleo_aij_predio_ent_b2.json")
        shutil.copyfile(RES / "nucleo_aij_vazio_incidente_ent_b2.json", RES / "nucleo_aij_vazio_incidente_ent_b2s1.json")
        if fila.rodar([s, "predio", "--rotulo", "_ent_b2s1", "--semente", "1", *op],
                      RES / "nucleo_aij_predio_ent_b2s1.json"):
            novos.append(RES / "nucleo_aij_predio_ent_b2s1.json")
        import os
        import subprocess
        with open(fila.LOG, "a", encoding="utf-8") as f:
            subprocess.run([fila.PY, "-u", "ferramentas/comparar_predio_aij.py",
                            *map(str, [RES / "nucleo_aij_predio_ent_b.json", RES / "nucleo_aij_predio_ent_bs1.json",
                                       *novos])],
                           cwd=fila.RAIZ, env={**os.environ, "PYTHONIOENCODING": "utf-8"}, stdout=f,
                           stderr=subprocess.STDOUT)
    fila.log("FIM B2")
