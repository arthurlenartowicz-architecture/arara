# Marco 4 em b/16 (5a2, opção B): calibração única e AIJ caso A com o prédio, ~3 h na RTX 5070.
# Rode da raiz do projeto: powershell -ExecutionPolicy Bypass -File ferramentas\rodar_vento_b16.ps1
$env:PYTHONPATH = "motor"
$env:PYTHONIOENCODING = "utf-8"
$log = "resultados\vento\b16.log"
New-Item -ItemType Directory -Force resultados\vento | Out-Null
.venv\Scripts\python.exe ferramentas\validar_vento_nucleo_aij.py calibrar --passo 0.625 *> $log
if ($LASTEXITCODE -eq 0) {
    .venv\Scripts\python.exe ferramentas\validar_vento_nucleo_aij.py predio --passo 0.625 *>> $log
}
