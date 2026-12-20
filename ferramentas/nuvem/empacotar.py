"""Empacota o Arara para a GPU alugada: código, testes, gabaritos, clima e os JSON do vento já rodados no PC.

Rode NO PC, na pasta principal, só depois que tudo estiver no main (e a GPU do PC livre):
    .venv\\Scripts\\python.exe ferramentas\\nuvem\\empacotar.py
Gera `arara_nuvem.zip` (dezenas de MB). Dentro, `comparar/` leva os nucleo_aij_*.json de resultados/vento
(b/10, b/16, b/20), que o relatório usa na tabela de malhas. Nada é apagado nem alterado no PC.
"""
import subprocess
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PASTAS = ["motor", "ferramentas", "testes", "dados/epw"]
ARQUIVOS = ["pyproject.toml", "constraints.txt", "requirements-lock.txt", "AGENTS.md", "CLAUDE.md"]
FORA = {"__pycache__", ".pytest_cache"}


def main(destino: Path = RAIZ / "arara_nuvem.zip") -> Path:
    n = 0
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for p in PASTAS:
            for f in sorted((RAIZ / p).rglob("*")):
                if f.is_file() and not FORA & set(f.parts) and f.suffix not in (".pt", ".pyc"):
                    z.write(f, f.relative_to(RAIZ).as_posix())
                    n += 1
        for a in ARQUIVOS:
            if (RAIZ / a).exists():
                z.write(RAIZ / a, a)
                n += 1
        for f in sorted((RAIZ / "resultados" / "vento").glob("nucleo_aij_*.json")):
            z.write(f, f"comparar/{f.name}")
            n += 1
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ, capture_output=True,
                                text=True).stdout.strip()
        z.writestr("COMMIT", commit or "desconhecido")
    print(f"{destino} ({n} arquivos, {destino.stat().st_size / 2**20:.0f} MB, commit {commit or '?'})")
    return destino


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "arara_nuvem.zip")
