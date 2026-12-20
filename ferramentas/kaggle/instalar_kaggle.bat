@echo off
rem Instala o CLI do Kaggle no .venv do projeto (de dois cliques ou rode no terminal).
rem Usa "python -m pip" porque o pip.exe do .venv aponta para a pasta antiga
rem (plugin-otimizacao) e falha com "Fatal error in launcher".
setlocal
chcp 65001 >nul
cd /d "%~dp0..\.."
set PY=.venv\Scripts\python.exe
if not exist "%PY%" (
    echo [erro] Nao achei %PY%. Este arquivo precisa ficar em ferramentas\kaggle\ dentro da pasta do projeto.
    goto fim
)
echo Pasta do projeto: %CD%
"%PY%" --version
echo.
echo == Instalando kaggle e six (com as versoes travadas do constraints.txt) ==
"%PY%" -m pip install --disable-pip-version-check kaggle six -c constraints.txt
if errorlevel 1 (
    echo.
    echo [erro] A instalacao falhou. Copie as linhas acima e mande para o Claude.
    goto fim
)
echo.
echo == Conferindo ==
"%PY%" -m kaggle --version
if errorlevel 1 (
    echo [erro] O kaggle instalou mas nao abre. Copie as linhas acima e mande para o Claude.
    goto fim
)
"%PY%" -c "import torch, warp; print('torch', torch.__version__, '| warp', warp.config.version, '(intactos)')"
echo.
echo Pronto. Proximo passo: o token (ferramentas\kaggle\LEIAME.md, passo 3), depois
echo     .venv\Scripts\python.exe ferramentas\kaggle\kaggle_rodar.py cota
:fim
echo.
pause
