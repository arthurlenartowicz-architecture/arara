# Etapa 0 — ambiente, repositório, testes

Decisões registradas (texto movido do CLAUDE.md em 2026-12-01, sem mudanças).

- Etapa 0 (2026-11-26): Python 3.12.10 em `.venv`, PyTorch 2.11.0+cu128,
  Warp 1.19.0, driver 621.24. Versões exatas em `requirements-lock.txt`.
  Teste: `.venv\Scripts\python.exe scripts\check_gpu.py` (~24 TFLOPS FP32).
- Código Python fica no pacote `src/otimiza/` (`nucleo/`, `modulos/`,
  `otimizacao/`, `ia/`); `rhino/` e `testes/` ficam na raiz.
- Repositório privado: github.com/arthurlenartowicz-architecture/plugin-otimizacao
  (branch `main`).
- Testes: `.venv\Scripts\python.exe -m pytest` (config no `pyproject.toml`).
- Etapa 5.0 (2026-12-02): ambiente trocado pelas versões mais recentes (regra do usuário):
  Python 3.14.10 (instalador oficial, só para o usuário, sem mexer no PATH), PyTorch
  2.15.0+cu132 (índice cu132 do PyTorch; no Windows o 2.15 só sai com CUDA 13.2), Warp 1.20.0,
  driver 621.47 (CUDA até 13.5). `constraints.txt` trava torch/Warp/numpy para toda instalação
  futura. O ambiente antigo ficou em `.venv-torch211` (fora do git). Detalhes e medições em
  `5-vento-ia.md`. Voltar atrás: apagar `.venv` e renomear `.venv-torch211` para `.venv` (o
  nome de volta também conserta os `.exe` do `Scripts`, que guardam o caminho absoluto).
