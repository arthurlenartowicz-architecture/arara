"""Põe no Google Drive o que o notebook do Colab precisa: o código (zip), o notebook e as rodadas do PC.

Rode NO PC, na pasta principal (não mexe no checkout nem na GPU; só lê o git e copia arquivos):
    .venv\\Scripts\\python.exe ferramentas\\colab\\preparar_drive.py
    .venv\\Scripts\\python.exe ferramentas\\colab\\preparar_drive.py --ref origin/claude/minha-branch
O código vem do commit `--ref` (padrão: origin/main), via `git archive`, e não da pasta: assim dá para
mandar uma branch sem trocar de branch no PC. Destino padrão: `<Drive>\\Arara\\colab` (o Google Drive para
computador costuma ficar em G:\\Meu Drive). O Drive sobe os arquivos sozinho em alguns minutos.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CONTEUDO = ["motor", "ferramentas", "testes", "pyproject.toml", "constraints.txt", "requirements-lock.txt",
            "AGENTS.md"]
NOTEBOOKS = ["ferramentas/colab/curva_acerto_tempo.ipynb", "ferramentas/colab/casos_aij.ipynb"]
# rodadas já feitas no PC que entram na curva sem rodar de novo (resultados/ fica fora do git)
REFERENCIAS = ["nucleo_aij_predio_b16_ent_b2.json"]


def achar_drive() -> Path:
    """A pasta raiz do Google Drive para computador (G:\\Meu Drive, G:\\My Drive ou ~/Google Drive)."""
    candidatos = [Path(f"{l}:/{n}") for l in "GHIJKLMNOPQRSTUVWXYZ" for n in ("Meu Drive", "My Drive")]
    candidatos += [Path.home() / "Google Drive" / n for n in ("Meu Drive", "My Drive")]
    for c in candidatos:
        if c.is_dir():
            return c
    raise SystemExit("Não achei o Google Drive (G:\\Meu Drive?). Passe a pasta com --destino.")


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(RAIZ), *args], check=True, capture_output=True).stdout


def main(ref: str = "origin/main", destino: Path | None = None, buscar: bool = True) -> Path:
    destino = destino or achar_drive() / "Arara" / "colab"
    destino.mkdir(parents=True, exist_ok=True)
    if buscar and ref.startswith("origin/"):
        git("fetch", "origin", ref.removeprefix("origin/"))      # só atualiza a referência, não o checkout
    commit = git("rev-parse", "--short", ref).decode().strip()
    zip_ = destino / "arara_codigo.zip"
    tmp = destino / "arara_codigo.zip.parcial"                   # o Drive não sobe um zip pela metade
    git("archive", "--format=zip", "-o", str(tmp), ref, *CONTEUDO)
    os.replace(tmp, zip_)
    print(f"{zip_} ({zip_.stat().st_size / 2**20:.1f} MB, commit {commit})")
    for nb in NOTEBOOKS:
        alvo = destino / Path(nb).name
        alvo.write_bytes(git("show", f"{ref}:{nb}"))
        print(alvo)
    for nome in REFERENCIAS:
        f = RAIZ / "resultados" / "vento" / nome
        if f.exists():
            shutil.copy2(f, destino / nome)
            print(destino / nome)
        else:
            print(f"(sem {f}: a curva sai sem essa rodada do PC)")
    return destino


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="origin/main", help="commit ou branch do código (padrão origin/main)")
    ap.add_argument("--destino", type=Path, help="pasta de destino (padrão <Drive>/Arara/colab)")
    a = ap.parse_args()
    main(a.ref, a.destino)
