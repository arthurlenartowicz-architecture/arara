"""Continuação do diagnóstico B2 (5-vento-ia.md, "turbulência de entrada: espectro"):

1. prédio b/10 B2, semente 1 (~20 min; a da madrugada parou quando o PC desligou);
2. se a média das sementes 0 e 1 tiver U antigo ≥ 74 (não pior que a entrada atual em b/10) e X_w/b ≤ 2,0 (regra
   fixada antes de rodar), b/16 com os mesmos ganhos da b/10 (as razões σ quase não mudam de b/10 a b/20):
   perfil incidente (~1 h) e prédio com 26 passagens (~3,6 h), checkpoint a cada hora.

Uso (raiz do .wale): $env:PYTHONPATH="motor"; ..\\.venv\\Scripts\\python.exe -u ferramentas\\rodar_vento_entrada_b2_b16.py [--so-b10]
Retomável como a fila da madrugada (etapas com JSON pronto são puladas). Log: resultados/vento/entrada_noite.log.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rodar_vento_entrada_noite as fila  # noqa: E402

GANHOS = ["1.1740", "1.5508", "1.9893"]          # B2 (b/10): calibração de B ÷ razões do incidente de B


def _recolamento(d: dict) -> float:
    import numpy as np
    sys.path.insert(0, str(fila.RAIZ / "motor"))
    src = (fila.RAIZ / "motor/arara/modulos/vento/tunel_warp.py").read_text(encoding="utf-8")
    ns = {"np": np}
    exec(src[src.index("def recolamento"): src.index("\ndef notas")], ns)   # sem importar warp
    return ns["recolamento"](np.asarray(d["eixo_x_b"]), np.asarray(d["eixo_U"]["total"]))


if __name__ == "__main__":
    RES = fila.RES
    s = "ferramentas/validar_vento_nucleo_aij.py"
    op = fila.OB + ["--ganhos", *GANHOS]
    fila.log("B2: semente 1 em b/10")
    fila.rodar([s, "predio", "--rotulo", "_ent_b2s1", "--semente", "1", *op], RES / "nucleo_aij_predio_ent_b2s1.json")
    arqs = [RES / "nucleo_aij_predio_ent_b2.json", RES / "nucleo_aij_predio_ent_b2s1.json"]
    d = [json.loads(a.read_text(encoding="utf-8")) for a in arqs if a.exists()]
    with open(fila.LOG, "a", encoding="utf-8") as f:
        subprocess.run([fila.PY, "-u", "ferramentas/comparar_predio_aij.py",
                        *map(str, [RES / "nucleo_aij_predio_fach.json", RES / "nucleo_aij_predio_fachs1.json",
                                   RES / "nucleo_aij_predio_ent_b.json", RES / "nucleo_aij_predio_ent_bs1.json",
                                   *[a for a in arqs if a.exists()]])],
                       cwd=fila.RAIZ, env={**os.environ, "PYTHONIOENCODING": "utf-8"}, stdout=f, stderr=subprocess.STDOUT)
    if len(d) < 2 or any("notas" not in x for x in d):
        fila.log("B2: falta uma semente; b/16 não roda")
        raise SystemExit(1)
    u = sum(x["notas"]["total"]["antigo"]["U"] for x in d) / 2 * 100
    xw = sum(_recolamento(x) for x in d) / 2
    ok = u >= 74 and xw <= 2.0
    fila.log(f"B2 b/10 (2 sementes): U antigo {u:.1f}, X_w/b {xw:.2f} -> {'b/16 roda' if ok else 'b/16 não roda'}")
    if "--so-b10" in sys.argv or not ok:
        fila.log("FIM B2 b/10")
        raise SystemExit(0)
    passo = ["--passo", "0.625"]
    env = {"ARARA_SALVAR_CADA": "3600"}
    if fila.rodar([s, "incidente", "--rotulo", "_ent_b2", *passo, *op], RES / "nucleo_aij_vazio_incidente_b16_ent_b2.json", env):
        fila.rodar([s, "predio", "--rotulo", "_ent_b2", *passo, "--passagens", "26", *op],
                   RES / "nucleo_aij_predio_b16_ent_b2.json", env)
    with open(fila.LOG, "a", encoding="utf-8") as f:
        subprocess.run([fila.PY, "-u", "ferramentas/comparar_predio_aij.py",
                        *map(str, [p for p in (RES / "nucleo_aij_predio_b16_fach.json",
                                               RES / "nucleo_aij_predio_b16_ent_b2.json") if p.exists()])],
                       cwd=fila.RAIZ, env={**os.environ, "PYTHONIOENCODING": "utf-8"}, stdout=f, stderr=subprocess.STDOUT)
    fila.log("FIM B2 b/16")
