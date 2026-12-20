# Arara

**A GPU-accelerated, massively parallel, simulation-based and surrogate-assisted multi-objective evolutionary optimization framework for performance-driven architectural design, integrated into Rhino and Grasshopper.**

Framework de otimização evolutiva multiobjetivo para o projeto arquitetônico orientado
por desempenho (TCC). Calcula os objetivos na GPU, em lote (sol/luz, térmico, vento via
LBM, estrutura FEM, carbono/custo, programa), otimiza com GA/CMA-ES, NSGA-II/III e RVEA
e usa IA substituta (PhysicsNeMo) onde a física é cara. Integrado ao Rhino 8 e ao
Grasshopper: painel no Rhino, componentes no Grasshopper e um servidor local em Python.

## Estrutura

```
AGENTS.md        regras para todas as IAs (o Codex e o Antigravity leem direto; o CLAUDE.md aponta para ele)
motor/arara/     o motor Python
  nucleo/        cena em lote, clima EPW, cache, dependências, caminhos
  modulos/       um pacote por tema, todos com o mesmo contrato
    sol_luz/ termico/ vento/ estrutura/ acustica/ carbono_custo/ programa/
  otimizacao/    GA/CMA-ES, NSGA-II/III, RVEA, análise do Pareto
  servidor/      servidor HTTP local (protocolo v1) que o Rhino usa
  ia/            modelos substitutos (PhysicsNeMo)
plugin/          Rhino 8 e Grasshopper (C#: Arara.Rhino.rhp + Arara.gha; GhPython em plugin/grasshopper)
ferramentas/     scripts de validação, medição, Kaggle e nuvem
testes/          validação de cada módulo (gabaritos em testes/referencias)
dados/           clima (dados/epw, fora do git) e fontes dos materiais
docs/            mapa, decisões por etapa, planos
divulgacao/      site, posters, marca
resultados/      saídas das simulações (fora do git)
```

Detalhes de cada pasta em `docs/mapa.md`.

## Ambiente

- Windows, RTX 5070 (Blackwell, sm_120), driver 621.47 (CUDA até 13.5)
- Python 3.14.10, PyTorch 2.15.0+cu132, NVIDIA Warp 1.20.0 (Etapa 5.0)

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe" -m venv .venv
.venv\Scripts\python.exe -m pip install torch==2.15.0+cu132 --index-url https://download.pytorch.org/whl/cu132
.venv\Scripts\python.exe -m pip install -c constraints.txt warp-lang numpy pymoo cma scipy matplotlib pytest
.venv\Scripts\python.exe ferramentas\check_gpu.py
```

XLB (vento, 5a1): `pip install -c constraints.txt --no-deps xlb==0.3.2` e depois
`pip install -c constraints.txt jax pyvista trimesh numpy-stl pydantic ruff nvtx` (ele pede Warp < 1.20).

`constraints.txt` trava torch, Warp e numpy (use `-c constraints.txt` em toda instalação).
Versões exatas em `requirements-lock.txt`.
