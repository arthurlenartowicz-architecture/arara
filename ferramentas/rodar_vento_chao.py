"""Fila da frente do chão (5-vento-ia.md, "Frente do chão"). Rode da raiz do .wale:

    $env:PYTHONPATH="motor"; ..\\.venv\\Scripts\\python.exe -u ferramentas\\rodar_vento_chao.py

Tudo com a entrada nova e a lei nas fachadas (padrão). Regras fixadas antes de rodar:
0. Testes do núcleo do vento (~3 min); se falharem, a fila para.
1. Para cada camada de amostra do chão log (`_c3`: 3ª célula, `_c4`: 4ª), em b/10: perfil incidente (túnel vazio,
   ganhos da entrada nova sem recalibrar) e prédio com as sementes 0 e 1 (a 0 com `--momentos`).
2. Comparação com `_ent_b2`/`_ent_b2s1` (amostra na 2ª célula), média das duas sementes. A variante melhora o
   chão se o erro médio de V a |y| = 2b em z = 0,125b (sim − ensaio, nos 9 pontos) cair pelo menos 0,02, sem
   piorar U antigo (≥ 73,5), X_w/b (≤ 2,0) e Gousseau V + W (no máximo −5 pontos). A b/16 não roda aqui.
3. `comparar_predio_aij.py` e `diagnosticar_quinas_aij.py` com a referência e as novas.

Retomável (pula o que já tem JSON). Log: resultados/vento/chao.log.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rodar_vento_entrada_noite as fila  # noqa: E402
import rodar_vento_quinas as quinas  # noqa: E402

RES = fila.RES
fila.LOG = RES / "chao.log"
VARIANTES = {"_c3": ["--amostra-chao", "3"], "_c4": ["--amostra-chao", "4"]}
REF = ("_ent_b2", "_ent_b2s1")
S = "ferramentas/validar_vento_nucleo_aij.py"


def v_2b(rot: str) -> float | None:
    a = RES / f"nucleo_aij_predio{rot}.json"
    if not a.exists():
        return None
    d = json.loads(a.read_text(encoding="utf-8"))
    if "pontos" not in d:
        return None
    p = d["pontos"]["z0125"]
    x, y, z = np.asarray(p["xyz_b"])
    m = np.abs(np.abs(y) - 2.0) < 1e-6
    return float(np.mean(np.asarray(p["total"])[1][m] - np.asarray(p["ref"])[1][m]))


def avaliar():
    ref = quinas.resumo(REF)
    vr = [v_2b(r) for r in REF]
    if ref is None or None in vr:
        fila.log("comparação: falta a referência")
        return
    ref["V2b"] = float(np.mean(vr))
    fila.log(f"referência (amostra 2): {ref}")
    for rot in VARIANTES:
        v = quinas.resumo((rot, rot + "s1"))
        vv = [v_2b(r) for r in (rot, rot + "s1")]
        if v is None or None in vv:
            fila.log(f"{rot}: incompleta")
            continue
        v["V2b"] = float(np.mean(vv))
        ok = (abs(v["V2b"]) <= abs(ref["V2b"]) - 0.02 and v["U"] >= 73.5 and v["Xw"] <= 2.0
              and v["VW"] >= ref["VW"] - 5)
        fila.log(f"{rot}: {v} -> {'melhora o chão' if ok else 'não passa'}")


if __name__ == "__main__":
    RES.mkdir(parents=True, exist_ok=True)
    fila.log("FILA DO CHÃO")
    env = {**os.environ, "PYTHONPATH": "motor", "PYTHONIOENCODING": "utf-8"}
    with open(fila.LOG, "a", encoding="utf-8") as f:
        t = subprocess.run([fila.PY, "-u", "-m", "pytest", "-q", "testes/test_vento_nucleo.py", "-x", "-k",
                            "chao_log or cs_quina or momentos or fachada_desligada"], cwd=fila.RAIZ,
                           stdout=f, stderr=subprocess.STDOUT, env=env)
    if t.returncode != 0:
        fila.log("TESTES FALHARAM: fila parada")
        raise SystemExit(1)
    fila.log("testes passaram")
    novos = []
    for rot, op in VARIANTES.items():
        if not fila.rodar([S, "calibrar", "--rotulo", rot, *op], RES / f"nucleo_aij_vazio_calibrar{rot}.json"):
            continue
        if not fila.rodar([S, "incidente", "--rotulo", rot, *op], RES / f"nucleo_aij_vazio_incidente{rot}.json"):
            continue
        novos += [quinas.predio(rot, op, 0), quinas.predio(rot, op, 1)]
    novos = [a for a in novos if a is not None]
    avaliar()
    refs = [RES / f"nucleo_aij_predio{r}.json" for r in REF]
    medias = [RES / a.name.replace("nucleo_aij_predio", "nucleo_aij_predio_medias").replace(".json", ".pt")
              for a in novos]
    with open(fila.LOG, "a", encoding="utf-8") as f:
        subprocess.run([fila.PY, "-u", "ferramentas/comparar_predio_aij.py", *map(str, [r for r in refs if r.exists()] + novos)],
                       cwd=fila.RAIZ, env=env, stdout=f, stderr=subprocess.STDOUT)
        subprocess.run([fila.PY, "-u", "ferramentas/diagnosticar_quinas_aij.py",
                        *map(str, [RES / "nucleo_aij_predio_medias_q0.pt"] + [m for m in medias if m.exists()])],
                       cwd=fila.RAIZ, env=env, stdout=f, stderr=subprocess.STDOUT)
    fila.log("FIM CHÃO")
