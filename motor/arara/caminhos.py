"""Pastas do projeto num lugar só.

Se a estrutura do repositório mudar de novo, ajuste só este arquivo. A raiz é a pasta acima de `motor/`
(ou a variável de ambiente ARARA_RAIZ, útil quando o código roda fora do repositório, como no Kaggle).
"""
import os
from pathlib import Path

RAIZ = Path(os.environ.get("ARARA_RAIZ") or Path(__file__).resolve().parents[2])
MOTOR = RAIZ / "motor"              # o pacote Python (motor/arara); vai no PYTHONPATH
FERRAMENTAS = RAIZ / "ferramentas"  # scripts de validação, medição, Kaggle e nuvem
PLUGIN = RAIZ / "plugin"            # C# do Rhino/Grasshopper e exemplos .gh
TESTES = RAIZ / "testes"
REFERENCIAS = TESTES / "referencias"  # gabaritos de validação (versionados)
DADOS = RAIZ / "dados"
EPW = DADOS / "epw"                 # arquivos de clima (fora do git)
RESULTADOS = RAIZ / "resultados"    # saídas das simulações (fora do git)


def epws() -> list[Path]:
    """Os .epw de dados/epw, em ordem alfabética (o primeiro é o padrão quando o pedido não informa)."""
    return sorted(EPW.glob("*.epw"))
