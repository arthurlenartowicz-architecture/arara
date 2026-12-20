"""Fila da frente das quinas (5-vento-ia.md, "Frente das quinas"). Rode da raiz do .wale:

    $env:PYTHONPATH="motor"; ..\\.venv\\Scripts\\python.exe -u ferramentas\\rodar_vento_quinas.py

Tudo com a entrada nova (padrão desde 17/12) e a lei nas fachadas. Regras fixadas antes de rodar:
0. Testes do núcleo do vento (~2 min); se falharem, a fila para.
1. Prédio b/10 de referência com `--momentos` (`_q0`, semente 0): σ e ν_t em volta do prédio. As notas devem
   repetir as do `_ent_b2` (mesma configuração e semente).
2. Variantes b/10, sementes 0 e 1 (a 0 com `--momentos`):
   `_qc05`  C_s 0,05 nas células de borda junto só ao prédio (faces, quinas, beirais);
   `_qw`    WALE no miolo (nas bordas, o maior entre WALE e Smagorinsky 0,10, como no item 2);
   `_qwc05` WALE no miolo e piso de Smagorinsky 0,05 nas bordas do prédio.
   O túnel vazio não tem prédio: `_qc05` usa o incidente do `_ent_b2`; as com WALE rodam o próprio.
3. Escolha para a b/16 (média das duas sementes, contra `_ent_b2`/`_ent_b2s1`): U no telhado (x = 0,5b,
   z = 2,125b) pelo menos +0,10 OU Gousseau V + W pelo menos +5 pontos; e U antigo ≥ 73,5 e X_w/b ≤ 2,0. Das que
   passam, a de maior U no telhado. Se nenhuma passar, a b/16 não roda.
4. b/16 da escolhida (26 passagens, `--momentos`, checkpoint a cada hora; ~4–5 h).
5. `comparar_predio_aij.py` e `diagnosticar_quinas_aij.py` com as referências e as novas.

Retomável (pula o que já tem JSON). Log: resultados/vento/quinas.log.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rodar_vento_entrada_noite as fila  # noqa: E402

RES = fila.RES
fila.LOG = RES / "quinas.log"
VARIANTES = {"_qc05": ["--cs-quina", "0.05"], "_qw": ["--sgs", "wale"],
             "_qwc05": ["--sgs", "wale", "--cs-quina", "0.05"]}
SEM_TUNEL_PROPRIO = {"_qc05"}                 # o túnel vazio é o mesmo da referência
REF = ("_ent_b2", "_ent_b2s1")
S = "ferramentas/validar_vento_nucleo_aij.py"


def _copiar_incidente(de: str, para: str):
    for et in ("calibrar", "incidente"):
        a = RES / f"nucleo_aij_vazio_{et}{de}.json"
        if a.exists() and not (RES / f"nucleo_aij_vazio_{et}{para}.json").exists():
            shutil.copyfile(a, RES / f"nucleo_aij_vazio_{et}{para}.json")


def predio(rot: str, op: list[str], sem: int, passo: list[str] = (), extra: list[str] = (), env=None) -> Path | None:
    suf = (f"_b{round(10.0 / float(passo[1]))}" if passo else "") + rot
    r, sf = (rot, suf) if sem == 0 else (f"{rot}s{sem}", f"{suf}s{sem}")
    if sem:
        _copiar_incidente(suf, sf)
    mom = ["--momentos"] if sem == 0 else []
    arq = RES / f"nucleo_aij_predio{sf}.json"
    ok = fila.rodar([S, "predio", "--rotulo", r, "--semente", str(sem), *passo, *extra, *mom, *op], arq, env)
    return arq if ok else None


def preparar_tunel(rot: str, op: list[str], passo: list[str] = ()) -> bool:
    pre = "_b16" if passo else ""
    suf = pre + rot
    if rot in SEM_TUNEL_PROPRIO or not op:
        _copiar_incidente(pre + "_ent_b2", suf)
    if not fila.rodar([S, "calibrar", "--rotulo", rot, *passo, *op], RES / f"nucleo_aij_vazio_calibrar{suf}.json"):
        return False
    return fila.rodar([S, "incidente", "--rotulo", rot, *passo, *op], RES / f"nucleo_aij_vazio_incidente{suf}.json")


def resumo(rots) -> dict | None:
    arqs = [RES / f"nucleo_aij_predio{r}.json" for r in rots]
    if not all(a.exists() for a in arqs):
        return None
    d = [json.loads(a.read_text(encoding="utf-8")) for a in arqs]
    if any("notas" not in x for x in d):
        return None
    sys.path.insert(0, str(fila.RAIZ / "ferramentas"))
    import comparar_predio_aij as cp
    c = [cp.comparar(x) for x in d]
    n = len(d)
    return {"U": sum(x["notas"]["total"]["antigo"]["U"] for x in d) / n * 100,
            "VW": sum(x["notas"]["total"]["gousseau"]["V"] + x["notas"]["total"]["gousseau"]["W"] for x in d) / n * 100,
            "Xw": sum(x["X_w_b"]["total"] for x in d) / n,
            "telhado": sum(x["U_telhado_x0.5"][0] for x in c) / n}


def escolher() -> str | None:
    ref = resumo(REF)
    if ref is None:
        fila.log("escolha: falta a referência _ent_b2/_ent_b2s1")
        return None
    fila.log(f"referência: {ref}")
    melhor, tel = None, -9.0
    for rot in VARIANTES:
        v = resumo((rot, rot + "s1"))
        if v is None:
            fila.log(f"escolha: {rot} incompleta")
            continue
        ganho = v["telhado"] >= ref["telhado"] + 0.10 or v["VW"] >= ref["VW"] + 5
        ok = ganho and v["U"] >= 73.5 and v["Xw"] <= 2.0
        fila.log(f"escolha: {rot} {v} -> {'passa' if ok else 'não passa'}")
        if ok and v["telhado"] > tel:
            melhor, tel = rot, v["telhado"]
    return melhor


if __name__ == "__main__":
    RES.mkdir(parents=True, exist_ok=True)
    fila.log("FILA DAS QUINAS")
    env = {**os.environ, "PYTHONPATH": "motor", "PYTHONIOENCODING": "utf-8"}
    with open(fila.LOG, "a", encoding="utf-8") as f:
        t = subprocess.run([fila.PY, "-u", "-m", "pytest", "-q", "testes/test_vento_nucleo.py", "-x"], cwd=fila.RAIZ,
                           stdout=f, stderr=subprocess.STDOUT, env=env)
    if t.returncode != 0:
        fila.log("TESTES FALHARAM: fila parada")
        raise SystemExit(1)
    fila.log("testes passaram")
    novos = []
    if preparar_tunel("_q0", []):
        novos.append(predio("_q0", [], 0))
    for rot, op in VARIANTES.items():
        if preparar_tunel(rot, op):
            novos += [predio(rot, op, 0), predio(rot, op, 1)]
    rot = escolher()
    if rot is None:
        fila.log("nenhuma variante passou a regra: b/16 não roda")
    else:
        fila.log(f"b/16 com {rot}")
        p = ["--passo", "0.625"]
        if preparar_tunel(rot, VARIANTES[rot], p):
            novos.append(predio(rot, VARIANTES[rot], 0, p, ["--passagens", "26"], {"ARARA_SALVAR_CADA": "3600"}))
    novos = [a for a in novos if a is not None]
    refs = [RES / f"nucleo_aij_predio{r}.json" for r in (*REF, "_b16_ent_b2")]
    medias = [RES / a.name.replace("nucleo_aij_predio", "nucleo_aij_predio_medias").replace(".json", ".pt")
              for a in novos]
    with open(fila.LOG, "a", encoding="utf-8") as f:
        subprocess.run([fila.PY, "-u", "ferramentas/comparar_predio_aij.py", *map(str, [r for r in refs if r.exists()] + novos)],
                       cwd=fila.RAIZ, env=env, stdout=f, stderr=subprocess.STDOUT)
        subprocess.run([fila.PY, "-u", "ferramentas/diagnosticar_quinas_aij.py",
                        *map(str, [m for m in medias if m.exists()] + [RES / "nucleo_aij_predio_medias_b16_ent_b2.pt"])],
                       cwd=fila.RAIZ, env=env, stdout=f, stderr=subprocess.STDOUT)
    fila.log("FIM QUINAS")
