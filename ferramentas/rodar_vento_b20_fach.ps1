# AIJ caso A em b/20 (84 M células) com a lei de parede nas fachadas, na RTX 5070: perfil incidente (~2,7 h)
# e prédio com 2 + 24 passagens (~9 h). Usa a calibração b/20 do Kaggle (resultados\vento\
# nucleo_aij_vazio_calibrar_b20_fach.json). Ocupa ~10,4 GB da GPU: feche jogos e outros programas que usem a GPU.
# Grava um checkpoint de segurança a cada hora (~9 GB em resultados\vento); se o PC reiniciar, rode de novo
# o mesmo comando e ele continua do último checkpoint.
# Rode de dentro da pasta .wale:
#   cd C:\Users\PC\Documents\Arara\trabalho\wale
#   powershell -ExecutionPolicy Bypass -File ferramentas\rodar_vento_b20_fach.ps1            (incidente + prédio)
#   powershell -ExecutionPolicy Bypass -File ferramentas\rodar_vento_b20_fach.ps1 -SoPredio  (só o prédio)
# Log: resultados\vento\b20_fach.log (a última linha é "FIM <código>").
param([switch]$SoPredio)
$env:PYTHONPATH = "motor"
$env:PYTHONIOENCODING = "utf-8"
$env:ARARA_MAX_CELULAS = "90000000"
$env:ARARA_SALVAR_CADA = "3600"
$py = "..\.venv\Scripts\python.exe"
$log = "resultados\vento\b20_fach.log"
$ok = 0
if (-not $SoPredio) {
    & $py ferramentas\validar_vento_nucleo_aij.py incidente --passo 0.5 --rotulo _fach *>> $log
    $ok = $LASTEXITCODE
}
if ($ok -eq 0) {
    & $py ferramentas\validar_vento_nucleo_aij.py predio --passo 0.5 --rotulo _fach --passagens 26 *>> $log
    $ok = $LASTEXITCODE
}
"FIM $ok" | Out-File -Append -Encoding utf8 $log
