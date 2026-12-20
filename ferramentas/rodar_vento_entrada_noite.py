"""Fila da madrugada da frente "turbulência de entrada: espectro" (5-vento-ia.md). Rode da raiz do .wale:

    $env:PYTHONPATH="motor"; ..\\.venv\\Scripts\\python.exe -u ferramentas\\rodar_vento_entrada_noite.py

0. Testes do vento novos (entrada e núcleo, ~2 min); se falharem, a fila para.
1. Medição do espectro no prédio (túnel vazio b/10) com a zona congelada: combinado e vk + t_vw (~6 min cada).
2. Prédio b/10, variantes A (escala × 0,56 + vk + t_vw 0,5 + zona congelada) e B (vk + t_vw 0,5 + zona
   congelada): calibração → incidente → prédio semente 0 → prédio semente 1 (~50 min por variante).
3. Escolha da variante para a b/16 (regra fixada antes de rodar): entre A e B, as que mantêm a média das duas
   sementes do U antigo ≥ 73 (o b/10 com a lei faz 74; 1 ponto é o ruído de U) e X_w/b ≤ 1,9; dessas, a de
   maior média de Gousseau V + W. Se nenhuma passar, não roda a b/16.
4. b/16 da escolhida: calibração → incidente → prédio com 26 passagens (~5–6 h), checkpoint a cada hora.
5. `comparar_predio_aij.py` com as rodadas de referência e as novas.

Retomável: uma etapa cujo JSON já existe é pulada (rode de novo depois de uma queda de energia; a b/16 retoma
do checkpoint). Log em UTF-8: resultados/vento/entrada_noite.log.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
RES = RAIZ / "resultados" / "vento"
LOG = RES / "entrada_noite.log"
PY = sys.executable
# --entrada-antiga: a fila foi fixada com a entrada e a calibração de antes de 2026-12-17 (refazer igual)
OA = ["--entrada-antiga", "--escala-entrada", "0.56", "--filtro-entrada", "vk", "--t-vw", "0.5", "--zona-congelada"]
OB = ["--entrada-antiga", "--filtro-entrada", "vk", "--t-vw", "0.5", "--zona-congelada"]
VARIANTES = {"_ent_a": OA, "_ent_b": OB}
REFERENCIAS = ["nucleo_aij_predio_fach.json", "nucleo_aij_predio_fachs1.json", "nucleo_aij_predio_esc.json",
               "nucleo_aij_predio_escs1.json", "nucleo_aij_predio_b16_fach.json"]


def log(msg: str):
    linha = f"===== {dt.datetime.now().isoformat(timespec='seconds')} {msg}"
    print(linha, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(linha + "\n")


def rodar(args: list[str], saida: Path, env_extra: dict | None = None) -> bool:
    """Roda um script (se `saida` ainda não existe), anexando a saída ao log. True se a saída existe no fim."""
    if saida.exists():
        log(f"pula (já existe {saida.name}): {' '.join(args)}")
        return True
    log("inicio " + " ".join(args))
    env = {**os.environ, "PYTHONPATH": "motor", "PYTHONIOENCODING": "utf-8", **(env_extra or {})}
    t0 = dt.datetime.now()
    with open(LOG, "a", encoding="utf-8") as f:
        r = subprocess.run([PY, "-u", *args], cwd=RAIZ, env=env, stdout=f, stderr=subprocess.STDOUT)
    log(f"fim (saída {r.returncode}, {(dt.datetime.now() - t0).total_seconds() / 60:.1f} min)")
    return saida.exists() and r.returncode == 0


def variante(rot: str, op: list[str], passo: list[str] = (), extra_predio: list[str] = (),
             sementes=(0, 1), env_extra: dict | None = None) -> list[Path]:
    v = "validar_vento_nucleo_aij.py"
    suf = (f"_b{round(10.0 / float(passo[1]))}" if passo else "") + rot
    s = "ferramentas/" + v
    if not rodar([s, "calibrar", "--rotulo", rot, *passo, *op], RES / f"nucleo_aij_vazio_calibrar{suf}.json", env_extra):
        return []
    if not rodar([s, "incidente", "--rotulo", rot, *passo, *op], RES / f"nucleo_aij_vazio_incidente{suf}.json",
                 env_extra):
        return []
    feitos = []
    for sem in sementes:
        r = rot if sem == 0 else f"{rot}s{sem}"
        sf = suf if sem == 0 else f"{suf}s{sem}"
        if sem:
            for et in ("calibrar", "incidente"):
                shutil.copyfile(RES / f"nucleo_aij_vazio_{et}{suf}.json", RES / f"nucleo_aij_vazio_{et}{sf}.json")
        arq = RES / f"nucleo_aij_predio{sf}.json"
        if rodar([s, "predio", "--rotulo", r, "--semente", str(sem), *passo, *extra_predio, *op], arq, env_extra):
            feitos.append(arq)
    return feitos


def escolher() -> str | None:
    melhor, nota = None, -1.0
    for rot in VARIANTES:
        arqs = [RES / f"nucleo_aij_predio{rot}.json", RES / f"nucleo_aij_predio{rot}s1.json"]
        if not all(a.exists() for a in arqs):
            continue
        d = [json.loads(a.read_text(encoding="utf-8")) for a in arqs]
        if any("notas" not in x for x in d):
            continue
        u = sum(x["notas"]["total"]["antigo"]["U"] for x in d) / 2 * 100
        xw = sum(x["X_w_b"]["total"] for x in d) / 2
        vw = sum(x["notas"]["total"]["gousseau"]["V"] + x["notas"]["total"]["gousseau"]["W"] for x in d) / 2 * 100
        ok = u >= 73 and xw <= 1.9
        log(f"escolha: {rot} U antigo {u:.1f}, X_w/b {xw:.2f}, Gousseau V+W {vw:.1f} -> {'passa' if ok else 'não passa'}")
        if ok and vw > nota:
            melhor, nota = rot, vw
    return melhor


if __name__ == "__main__":
    RES.mkdir(parents=True, exist_ok=True)
    log("FILA DA MADRUGADA (turbulência de entrada)")
    with open(LOG, "a", encoding="utf-8") as f:
        t = subprocess.run([PY, "-u", "-m", "pytest", "-q", "testes/test_vento_entrada_espectro.py",
                            "testes/test_vento_nucleo.py", "-x"], cwd=RAIZ, stdout=f, stderr=subprocess.STDOUT,
                           env={**os.environ, "PYTHONPATH": "motor", "PYTHONIOENCODING": "utf-8"})
    if t.returncode != 0:
        log("TESTES FALHARAM: fila parada")
        raise SystemExit(1)
    log("testes passaram")
    m = "ferramentas/medir_entrada_aij.py"
    rodar([m, "--rotulo", "_combo_cong", *OA], RES / "entrada_espectro_combo_cong.json")
    rodar([m, "--rotulo", "_vktvw_cong", *OB], RES / "entrada_espectro_vktvw_cong.json")
    novos = []
    for rot, op in VARIANTES.items():
        novos += variante(rot, op)
    rot = escolher()
    if rot is None:
        log("nenhuma variante passou a regra: b/16 não roda")
    else:
        log(f"b/16 com {rot}")
        novos += variante(rot, VARIANTES[rot], passo=["--passo", "0.625"], extra_predio=["--passagens", "26"],
                          sementes=(0,), env_extra={"ARARA_SALVAR_CADA": "3600"})
    refs = [RES / r for r in REFERENCIAS if (RES / r).exists()]
    with open(LOG, "a", encoding="utf-8") as f:
        subprocess.run([PY, "-u", "ferramentas/comparar_predio_aij.py", *map(str, refs + novos)], cwd=RAIZ,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"}, stdout=f, stderr=subprocess.STDOUT)
    log("FIM")
