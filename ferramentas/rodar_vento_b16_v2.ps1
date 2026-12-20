# AIJ caso A em b/16 com o gerador novo (v sem o modo uniforme em y): calibração única, correção única do
# perfil incidente (~1 h), portão opcional e prédio com 2 + 24
# passagens (o dobro de média, para o V). ~5–6 h com a GPU livre; jogos ou outros programas na GPU deixam
# 30–45% mais lento. Rode da raiz do projeto:
#   powershell -ExecutionPolicy Bypass -File ferramentas\rodar_vento_b16_v2.ps1          (sem o portão)
#   powershell -ExecutionPolicy Bypass -File ferramentas\rodar_vento_b16_v2.ps1 -Portao  (+ portão, ~1 h a mais)
param([switch]$Portao)
$env:PYTHONPATH = "motor"
$env:PYTHONIOENCODING = "utf-8"
$log = "resultados\vento\b16_v2.log"
New-Item -ItemType Directory -Force resultados\vento | Out-Null
.venv\Scripts\python.exe ferramentas\validar_vento_nucleo_aij.py calibrar --passo 0.625 --rotulo _v2 *> $log
if ($LASTEXITCODE -eq 0) {
    .venv\Scripts\python.exe ferramentas\validar_vento_nucleo_aij.py incidente --passo 0.625 --rotulo _v2 *>> $log
}
if ($LASTEXITCODE -eq 0 -and $Portao) {
    .venv\Scripts\python.exe ferramentas\validar_vento_nucleo_aij.py portao --passo 0.625 --rotulo _v2 *>> $log
}
if ($LASTEXITCODE -eq 0) {
    .venv\Scripts\python.exe ferramentas\validar_vento_nucleo_aij.py predio --passo 0.625 --rotulo _v2 --passagens 26 *>> $log
}
