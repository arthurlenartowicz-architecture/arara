# Rodar o vento na GPU grátis do Kaggle

O Kaggle empresta **2 × T4 (16 GB cada)** por até **12 h por sessão** e **~30 h por semana** (a cota
reinicia no sábado, 00:00 UTC = sexta 21 h em Brasília). Medido em 2026-12-09 (`--preset verificar`):
cada T4 faz **~450-470 MLUPS** no núcleo (a RTX 5070 ~2000), ou seja **~4,4× mais lenta**. Compensa
para testes e rodadas de até ~2,5 h no PC (≈ 11 h lá); o PC fica livre e as duas T4 rodam juntas.
Avaliação completa (dez/2026): limites, compatibilidade e alternativas pagas estão na conversa da
thread "Avaliar Kaggle para rodar o CFD".

## Uma vez só

1. **Conta e telefone.** Crie a conta em kaggle.com. Em *Settings → Phone verification*, confirme o
   celular. Sem isso o Kaggle não libera GPU nem internet no notebook (e o notebook precisa de internet
   para instalar o torch).
2. **CLI do Kaggle no `.venv`** (pacote pequeno): dois cliques em `scripts\kaggle\instalar_kaggle.bat`.
   Ele roda `.venv\Scripts\python.exe -m pip install kaggle six -c constraints.txt` e confere.
   Não use `pip install` direto: o `pip.exe` do `.venv` ainda aponta para a pasta antiga
   (`plugin-otimizacao`) e falha com "Fatal error in launcher"; `python.exe -m pip` funciona.
3. **Login** (escolha um):
   - **Pelo navegador (mais simples):** `.venv\Scripts\python.exe -m kaggle auth login`. Abre o
     navegador, você autoriza e a credencial fica guardada sozinha.
   - **Pelo token de API:**
     1. No Kaggle, clique na sua foto → *Settings* → seção **API** → **Generate New Token**.
     2. Copie o token que aparece (ele só aparece uma vez).
     3. No PowerShell, guarde no arquivo que o CLI lê (troque `COLE_AQUI` pelo token):
        ```
        mkdir $HOME\.kaggle -Force
        Set-Content -NoNewline -Path $HOME\.kaggle\access_token -Value "COLE_AQUI"
        ```
     O token é uma senha: não ponha no git nem em mensagens. Para cancelar, use *Expire Token* na
     mesma página.
4. **Conferir:** `.venv\Scripts\python.exe scripts\kaggle\kaggle_rodar.py cota` mostra as horas de
   GPU usadas e restantes.

## Cada rodada

Da raiz do projeto:

| comando | o que faz |
|---|---|
| `... kaggle_rodar.py enviar --preset verificar --esperar` | **Faça este primeiro** (~15 min): testes do núcleo numa T4 e MLUPS na outra. Mostra se torch e Warp funcionam lá e a velocidade real. |
| `... kaggle_rodar.py enviar --preset b16-predio --esperar` | o prédio em b/16 (~7,5 h lá) com a calibração b/16 que já está no PC. |
| `... kaggle_rodar.py enviar --preset b16-calibrar` | só a calibração b/16 (~4 h lá). Calibrar + prédio juntos (~11,5 h) não cabem. |
| `... kaggle_rodar.py enviar --gpu0 "CMD" --gpu1 "CMD"` | comandos à escolha; repita `--gpu0` para enfileirar na mesma T4. |
| `... kaggle_rodar.py status` / `log` / `esperar` | situação, saída do notebook, esperar terminar. |
| `... kaggle_rodar.py baixar` | traz `resultados/`, `logs/` e `resumo.json` para `resultados\kaggle\<data-hora>\`. |

(`...` = `.venv\Scripts\python.exe scripts\kaggle\`)

Com `--esperar` o script fica checando (de 1 em 1 min, depois até de 10 em 10) e baixa no fim; pode
fechar o terminal e usar `status`/`baixar` depois. A rodada continua no Kaggle mesmo com o PC desligado.

## Como funciona

- `kaggle_rodar.py enviar` empacota o código **local** (src, scripts, testes, data, pyproject,
  constraints; inclui o que ainda não foi para o git) e sobe como dataset **privado** `arara-codigo`.
  Só sobe versão nova quando o código muda. Depois envia o notebook **privado** `arara-vento`
  (`kernel_arara.py` com a tarefa escrita dentro), com T4 x2 e internet.
- `kernel_arara.py` (roda no Kaggle): extrai o código, instala torch 2.15 cu132, Warp 1.20 e o XLB
  (`--no-deps`, como no PC), roda uma fila de comandos por GPU (cada fila vê só a sua T4, como
  `cuda:0`) e grava em `/kaggle/working`: `resultados/` (o que os scripts gravam), `logs/gpuN_K.log`,
  `logs/gpu_uso.csv` (uso a cada 5 min) e `resumo.json`. Para os comandos 15 min antes do limite.
- Nada roda no Windows lá: Python 3.13 em Linux, driver 580 (CUDA 13.0). Não usar o Rhino nem o
  servidor HTTP lá; é só para scripts e testes.

## Limites

- 12 h por sessão: rodadas mais longas (malha fina) precisariam de checkpoint, que o núcleo ainda não tem.
- Os arquivos só ficam guardados na pasta de saída de cada versão; o resto some ao fim da sessão.
- Uma rodada que precise do resultado de outra (ex.: `predio` depois de `calibrar`) vai na mesma fila,
  ou a calibração vem do PC: o envio leva junto os `resultados/vento/nucleo_aij_vazio_*.json`.
- Os resultados baixados ficam em `resultados/` (fora do git), como os do PC.
