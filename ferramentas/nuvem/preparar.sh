#!/usr/bin/env bash
# Prepara uma máquina Linux alugada (A100/H100/B200) para o validador do vento.
# Uso, dentro da pasta extraída do arara_nuvem.zip:  bash ferramentas/nuvem/preparar.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=${PY:-python3}
echo "== GPU"; nvidia-smi
echo "== Python: $($PY --version)"
[ -d .venv-nuvem ] || $PY -m venv .venv-nuvem
. .venv-nuvem/bin/activate
python -m pip install -q -U pip
TORCH=$(grep '^torch==' constraints.txt)
CU=$(echo "$TORCH" | sed -n 's/.*+\(cu[0-9]*\)$/\1/p')
python -m pip install -q "$TORCH" --index-url "https://download.pytorch.org/whl/${CU:-cu132}"
python -m pip install -q -c constraints.txt warp-lang numpy scipy pytest pymoo
# XLB sem dependências (pede warp < 1.20); o pacote importa nvtx, trimesh e pyvista (como no Kaggle)
python -m pip install -q --no-deps xlb==0.3.2
python -m pip install -q -c constraints.txt nvtx trimesh pyvista
python - <<'PY'
import torch, warp as wp
wp.init()
print("torch", torch.__version__, "| CUDA", torch.version.cuda, "|",
      [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])
print("warp", wp.config.version)
assert torch.cuda.is_available(), "o torch não vê a GPU"
PY
command -v tmux >/dev/null || (apt-get install -y tmux >/dev/null 2>&1 || true)
echo
echo "Pronto. Para rodar (sobrevive à queda do SSH):"
echo "  tmux new -s vento 'bash ferramentas/nuvem/rodar.sh; bash'"
