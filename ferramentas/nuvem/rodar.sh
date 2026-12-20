#!/usr/bin/env bash
# Roda (ou continua) a validação do vento. Pode chamar de novo depois de uma queda: retoma do checkpoint.
# Argumentos extras vão para o validar_vento_nuvem.py (ex.: --herdar-calibracao comparar/x.json).
set -uo pipefail
cd "$(dirname "$0")/../.."
. .venv-nuvem/bin/activate
CMP=()
[ -d comparar ] && CMP=(--comparar comparar)
python ferramentas/nuvem/validar_vento_nuvem.py --retomar "${CMP[@]}" "$@"
echo "Relatório: resultados/validacao_nuvem/relatorio.html (e relatorio.md, resumo.json)"
