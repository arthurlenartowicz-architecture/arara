"""Fila dos casos B a E do AIJ no núcleo (b/10, domínio reduzido): roda o que falta e resume.

Para cada caso (letra), o `incidente` (túnel vazio: correção do perfil de entrada, que depende só da malha, do
domínio e do perfil medido) roda uma vez, no primeiro arranjo/direção, e a correção vale para os outros. Depois o
`predio` de cada arranjo e direção. Retoma de onde parou (pula o que já tem JSON). Resumo em
resultados/vento/casos_aij/resumo.md (acerto vetorial do protocolo antigo e de Gousseau, e o escalar).

Uso (PowerShell, na raiz do worktree):
    $env:PYTHONPATH="motor"; ..\\..\\arara\\.venv\\Scripts\\python.exe -u ferramentas\\rodar_casos_aij.py rodar B D C E
    ... rodar_casos_aij.py resumir
Opções: --passagens 6 (padrão: 6, o nível rápido da curva acerto × tempo), --passo 1.0 (b/10), --so NOME ... .
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
VENTO = RAIZ / "resultados" / "vento"
SAIDA = VENTO / "casos_aij"
SCRIPT = RAIZ / "ferramentas" / "validar_vento_nucleo_aij.py"
REDUZIDO = (3.0, 8.0, 3.0, 4.0)


def _nomes(letras: list[str]) -> list[str]:
    sys.path.insert(0, str(RAIZ / "motor"))
    from arara.modulos.vento import aij_casos
    return [n for le in letras for n in aij_casos.nomes(le)]


def sufixo(nome: str, passo: float, rotulo: str) -> str:
    return f"_b{round(10.0 / passo)}_caso{nome}{rotulo}"


def _args(nome: str, etapa: str, a) -> list[str]:
    r = [sys.executable, "-u", str(SCRIPT), etapa, "--caso", nome, "--passo", str(a.passo), "--rotulo", a.rotulo,
         "--margens", *map(str, REDUZIDO)]
    return r + (["--passagens", str(a.passagens)] if etapa == "predio" else [])


def _rodar(args: list[str], log: Path) -> tuple[int, float]:
    log.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONPATH": str(RAIZ / "motor"), "PYTHONIOENCODING": "utf-8"}
    t0 = time.time()
    with open(log, "w", encoding="utf-8") as f:
        f.write(" ".join(args) + "\n")
        f.flush()
        cod = subprocess.call(args, cwd=RAIZ, env=env, stdout=f, stderr=subprocess.STDOUT)
    return cod, time.time() - t0


def rodar(nomes: list[str], a) -> int:
    falhas = 0
    tempos_arq = SAIDA / "tempos.json"
    SAIDA.mkdir(parents=True, exist_ok=True)
    tempos = json.loads(tempos_arq.read_text(encoding="utf-8")) if tempos_arq.exists() else {}
    for nome in nomes:
        suf = sufixo(nome, a.passo, a.rotulo)
        if (VENTO / f"nucleo_aij_predio{suf}.json").exists():
            print(f"{nome}: já feito", flush=True)
            continue
        inc = VENTO / f"nucleo_aij_vazio_incidente{suf}.json"
        letra = nome.split("-")[0]
        primeiro = next(n for n in nomes if n.split("-")[0] == letra)
        inc0 = VENTO / f"nucleo_aij_vazio_incidente{sufixo(primeiro, a.passo, a.rotulo)}.json"
        if not inc.exists() and inc0.exists():
            shutil.copyfile(inc0, inc)                    # mesma correção para todo o caso
        if not inc.exists():
            print(f"{nome}: incidente...", flush=True)
            cod, seg = _rodar(_args(nome, "incidente", a), SAIDA / "logs" / f"{nome}_incidente.log")
            tempos.setdefault(nome, {})["incidente_s"] = seg
            tempos_arq.write_text(json.dumps(tempos, indent=1), encoding="utf-8")
            if cod != 0:
                print(f"{nome}: incidente falhou ({cod}); ver o log", flush=True)
                falhas += 1
                continue
        print(f"{nome}: prédio...", flush=True)
        cod, seg = _rodar(_args(nome, "predio", a), SAIDA / "logs" / f"{nome}_predio.log")
        tempos.setdefault(nome, {})["predio_s"] = seg
        tempos_arq.write_text(json.dumps(tempos, indent=1), encoding="utf-8")
        print(f"{nome}: {'ok' if cod == 0 else f'falhou ({cod})'} em {seg / 60:.1f} min", flush=True)
        falhas += cod != 0
        resumir(nomes, a)
    return falhas


def resumir(nomes: list[str], a) -> list[dict]:
    linhas = []
    for nome in nomes:
        arq = VENTO / f"nucleo_aij_predio{sufixo(nome, a.passo, a.rotulo)}.json"
        if not arq.exists():
            continue
        d = json.loads(arq.read_text(encoding="utf-8"))
        if "divergiu" in d:
            linhas.append({"caso": nome, "divergiu": d["divergiu"]})
            continue
        n = d["notas"]["total"]
        linhas.append({"caso": nome, "min": (d.get("segundos") or float("nan")) / 60, "mlups": d.get("mlups"),
                       "U": n.get("antigo", {}).get("U"), "V": n.get("antigo", {}).get("V"),
                       "W": n.get("antigo", {}).get("W"), "gU": n.get("gousseau", {}).get("U"),
                       "esc": n.get("escalar", {}).get("acerto"), "R": n.get("escalar", {}).get("R"),
                       "vies": n.get("escalar", {}).get("vies"), "n": n.get("escalar", {}).get("n")})
    pct = lambda v: "–" if v is None or not np.isfinite(v) else f"{100 * v:.0f}%"
    num = lambda v, f=".2f": "–" if v is None or not np.isfinite(v) else format(v, f)
    md = ["| caso | min | MLUPS | antigo U/V/W | Gousseau U | escalar (acerto) | R | viés | n |",
          "|" + " --- |" * 9]
    for r in linhas:
        if "divergiu" in r:
            md.append(f"| {r['caso']} | divergiu ({r['divergiu']}) |" + " |" * 7)
            continue
        md.append(f"| {r['caso']} | {num(r['min'], '.1f')} | {num(r['mlups'], '.0f')} | {pct(r['U'])}/{pct(r['V'])}/"
                  f"{pct(r['W'])} | {pct(r['gU'])} | {pct(r['esc'])} | {num(r['R'])} | {num(r['vies'])} | "
                  f"{r['n'] if r['n'] is not None else '–'} |")
    md += ["", f"b/{round(10.0 / a.passo)}, domínio reduzido {REDUZIDO} H, {a.passagens} passagens. Escalar = |ū| ÷ U_ref "
           "contra o termistor (C, D) ou a razão de velocidade (E): |P − O| ≤ 25 % ou ≤ 0,08. Viés = média de P − O."]
    SAIDA.mkdir(parents=True, exist_ok=True)
    (SAIDA / "resumo.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md), flush=True)
    return linhas


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("etapa", choices=["rodar", "resumir"])
    ap.add_argument("letras", nargs="*", default=["B", "D", "C", "E"])
    ap.add_argument("--so", nargs="*", help="só estes casos (nomes de aij_casos.nomes())")
    ap.add_argument("--passagens", type=float, default=6.0)
    ap.add_argument("--passo", type=float, default=1.0)
    ap.add_argument("--rotulo", default="", help="sufixo extra dos arquivos")
    a = ap.parse_args()
    nomes = a.so or _nomes(a.letras)
    falhas = rodar(nomes, a) if a.etapa == "rodar" else 0
    resumir(nomes, a)
    if falhas:
        sys.exit(f"{falhas} caso(s) falharam; ver {SAIDA / 'logs'}")
