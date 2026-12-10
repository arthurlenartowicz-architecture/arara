# AIJ caso A em b/20 (84 M células) com a lei de parede nas fachadas, na RTX 5070: perfil incidente (~2,7 h)
# e prédio com 2 + 24 passagens (~9 h). Usa a calibração b/20 do Kaggle (resultados\vento\
# nucleo_aij_vazio_calibrar_b20_fach.json). Ocupa ~10,4 GB da GPU: feche jogos e outros programas que usem a GPU.
# Rode de dentro da pasta .wale:
#   cd C:\Users\PC\Documents\arara_framework\.wale
#   powershell -ExecutionPolicy Bypass -File scripts\rodar_vento_b20_fach.ps1
# Log: resultados\vento\b20_fach.log (a última linha é "FIM <código>").
$env:PYTHONPATH = "src"
$env:PYTHONIOENCODING = "utf-8"
$env:ARARA_MAX_CELULAS = "90000000"
$py = "..\.venv\Scripts\python.exe"
$log = "resultados\vento\b20_fach.log"
& $py scripts\validar_vento_nucleo_aij.py incidente --passo 0.5 --rotulo _fach *> $log
if ($LASTEXITCODE -eq 0) {
    & $py scripts\validar_vento_nucleo_aij.py predio --passo 0.5 --rotulo _fach --passagens 26 *>> $log
}
"FIM $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
