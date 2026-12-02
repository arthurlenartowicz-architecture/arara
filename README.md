# Plugin de otimização na GPU para Rhino 8 (TCC)

Calcula objetivos de desempenho na GPU (sol/luz, térmico, vento via XLB/LBM,
estrutura FEM, carbono/custo, programa), otimiza com NSGA-II/III e usa IA
substituta (PhysicsNeMo) onde a física é cara.

## Estrutura

```
src/otimiza/
  nucleo/        cena em lote, clima EPW, cache, dependências
  modulos/       um pacote por tema, todos com o mesmo contrato
    sol_luz/ termico/ vento/ estrutura/ acustica/ carbono_custo/ programa/
  otimizacao/    NSGA-II/III, RVEA, análise do Pareto
  ia/            modelos substitutos (PhysicsNeMo)
rhino/           plugin C# para Rhino 8
scripts/         utilitários (check_gpu.py)
testes/          validação de cada módulo
data/epw/        arquivos climáticos (não versionados)
docs/ notebooks/
```

## Ambiente

- Windows, RTX 5070 (Blackwell, sm_120), driver 621.47 (CUDA até 13.5)
- Python 3.14.10, PyTorch 2.15.0+cu132, NVIDIA Warp 1.20.0 (Etapa 5.0)

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe" -m venv .venv
.venv\Scripts\python.exe -m pip install torch==2.15.0+cu132 --index-url https://download.pytorch.org/whl/cu132
.venv\Scripts\python.exe -m pip install -c constraints.txt warp-lang numpy pymoo cma scipy matplotlib pytest
.venv\Scripts\python.exe scripts\check_gpu.py
```

XLB (vento, 5a1): `pip install -c constraints.txt --no-deps xlb==0.3.2` e depois
`pip install -c constraints.txt jax pyvista trimesh numpy-stl pydantic ruff nvtx` (ele pede Warp < 1.20).

`constraints.txt` trava torch, Warp e numpy (use `-c constraints.txt` em toda instalação).
Versões exatas em `requirements-lock.txt`.
