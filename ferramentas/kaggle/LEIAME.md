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
2. **CLI do Kaggle no `.venv`** (pacote pequeno): dois cliques em `ferramentas\kaggle\instalar_kaggle.bat`.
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
4. **Conferir:** `.venv\Scripts\python.exe ferramentas\kaggle\kaggle_rodar.py cota` mostra as horas de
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

(`...` = `.venv\Scripts\python.exe ferramentas\kaggle\`)

Com `--esperar` o script fica checando (de 1 em 1 min, depois até de 10 em 10) e baixa no fim; pode
fechar o terminal e usar `status`/`baixar` depois. A rodada continua no Kaggle mesmo com o PC desligado.

## Rodadas maiores que 12 h: salvar e retomar (b/20)

O b/20 no domínio do AIJ tem ~84 M células (~13 GB numa T4, não cabe folgado nos 12 GB da 5070). Numa T4
a calibração leva ~6 h e o prédio ~11 h (estimativa pelos 470 MLUPS medidos), mais que uma sessão.

1. `... kaggle_rodar.py enviar --preset b20-calibrar --esperar` (cabe numa sessão).
2. `... kaggle_rodar.py enviar --preset b20-predio --esperar`. Perto do fim da sessão o script grava um
   **checkpoint** (populações, médias acumuladas, sorteio da turbulência; ~11 GB) e para; o resumo diz
   "pausado".
3. `... kaggle_rodar.py enviar --continuar --esperar`: roda a mesma tarefa num segundo notebook
   (`arara-vento-b`) que lê a saída do primeiro, pula o que já terminou e continua do checkpoint.
   Repita se pausar de novo (os dois notebooks se alternam).

Retomar dá exatamente o mesmo resultado que rodar direto (`testes/test_vento_checkpoint.py`). Regras:
- **Não mude o código do vento entre as partes** (o `enviar` sobe o código do PC de novo se ele mudar).
- O `baixar` não traz o checkpoint (use `--tudo` se quiser); ele é apagado quando a rodada termina.
- O mesmo vale no PC: com `ARARA_PRAZO` (hora em segundos desde 1970) o `validar_vento_nucleo_aij.py`
  para e grava `resultados/vento/nucleo_aij_<etapa>_checkpoint_<sufixo>.pt`; rodar de novo continua dele.

## Como funciona

- `kaggle_rodar.py enviar` empacota o código **local** (motor, ferramentas, testes, dados, pyproject,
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

- 12 h por sessão: rodadas mais longas usam o checkpoint (acima) e gastam a cota semanal (~30 h).
- Os arquivos só ficam guardados na pasta de saída de cada versão; o resto some ao fim da sessão.
- Uma rodada que precise do resultado de outra (ex.: `predio` depois de `calibrar`) vai na mesma fila,
  ou a calibração vem do PC: o envio leva junto os `resultados/vento/nucleo_aij_vazio_*.json`.
- Os resultados baixados ficam em `resultados/` (fora do git), como os do PC.
