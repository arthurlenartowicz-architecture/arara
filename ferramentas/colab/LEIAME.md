# Colab (Google AI Pro): rodadas de GPU no navegador

O Colab do AI Pro dá ~200 unidades por mês. Uma A100 40 GB gasta ~5,4 unidades por hora (≈ 37 h/mês). No
plano Pro **não roda em segundo plano**: a aba precisa ficar aberta, e a GPU não é garantida (às vezes só
tem L4 ou T4). Por isso cada notebook daqui grava tudo no Google Drive e retoma de onde parou.

## Curva acerto × tempo do vento (`curva_acerto_tempo.ipynb`)

Roda a grade de `ferramentas/curva_acerto_tempo.py` (malha b/10 a b/16, domínio padrão e reduzido,
6 a 26 passagens) e compara o acerto do pedestre com o tempo. No caso A, a curva inclui o Jifto a 1,25 m.
Para A com uma semente, a estimativa é de 1 h 15 numa A100, cerca de 7 unidades.

1. **No PC** (pasta principal; não usa a GPU nem troca de branch):
   ```
   .venv\Scripts\python.exe ferramentas\colab\preparar_drive.py
   ```
   Põe em `<Drive>\Arara\colab\` o `arara_codigo.zip` (código do `origin/main` via `git archive`; outra
   branch com `--ref origin/<branch>`), o notebook e a rodada b/16 do PC (17/12), que entra na curva sem rodar.
2. **No navegador:** drive.google.com → `Arara/colab/curva_acerto_tempo.ipynb` → Abrir com →
   Google Colaboratory. Na primeira célula, mantenha `CASO = "A"` e `SEMENTES = [0]` para repetir a grade
   original. Para comparar duas entradas turbulentas no D a 22,5°, use `CASO = "D-22.5"` e `SEMENTES = [0, 1]`.
3. **Ambiente de execução → Alterar o tipo → GPU A100**, depois **Executar tudo** e aceite o acesso ao Drive.
4. Deixe a aba aberta. Se cair, "Executar tudo" de novo: o que já terminou não é refeito.
5. No fim o notebook mostra a tabela e o gráfico e desliga a máquina. Os resultados ficam em
   `Arara/colab/resultados/` no Drive. A tabela, o gráfico, o CSV e os logs ficam na pasta `curva/` para A
   e em `curva_casoD-22.5/` para D a 22,5°, por exemplo.

A semente 0 conserva os nomes antigos. As demais acrescentam `_s1`, `_s2` etc. ao nome da rodada.
Só o prédio se repete. Cada malha e domínio do caso usa uma única correção do túnel vazio.
Na retomada, a fila verifica cada semente separadamente. Para refazer só o resumo, use
`python ferramentas/curva_acerto_tempo.py resumir --caso D-22.5 --sementes 0 1` com `PYTHONPATH=motor`.

O CSV e a tabela separam a média total da primeira metade. Em cada janela, a diferença é o máximo
menos o mínimo entre as sementes disponíveis, em pontos percentuais para o acerto e segundos para o tempo
medido. Com só uma semente válida a diferença fica em branco no CSV. No gráfico, cada símbolo representa
uma semente e o losango marca a média, com barras do mínimo ao máximo para acerto e tempo estimado na 5070.

O que o notebook faz: confere a GPU e o driver; instala torch 2.15 e Warp 1.20 (CUDA 13 se o driver for
R580 ou mais novo, senão as versões para CUDA 12) e o XLB 0.3.2 sem dependências, com jax, nvtx, trimesh e
pyvista nas versões do PC (o túnel importa o `lbm.py`, que importa o xlb); confere que o torch e o Warp
enxergam a GPU e que o túnel importa; roda `curva_acerto_tempo.py rodar --espelho <Drive>/Arara/colab/resultados`.
Se uma rodada falha em menos de 2 min (pacote faltando, sem GPU), a grade para e o erro aparece na célula.

Primeira tentativa (20/12): A100, driver 580.82 (CUDA 13.0), Warp ok; as 7 rodadas caíram em 4 s porque o
notebook não instalava o xlb. Corrigido no notebook.

## Casos B a E do AIJ (`casos_aij.ipynb`)

Roda `ferramentas/rodar_casos_aij.py` nos casos da lista `CASOS` da primeira célula de código (padrão:
`D-22.5` e `D-45` em b/16, as direções do D que o PC não roda; nomes em `aij_casos.nomes()`), com a malha
(`PASSO`), as passagens e `--momentos` escolhidos ali. Cada caso roda o túnel vazio (uma vez por domínio) e
o prédio, e tudo vai para o Drive a cada caso.

1. **No PC** (pasta principal; não usa a GPU), numa pasta NOVA do Drive (o modo automático do Remote
   Control não deixa sobrescrever arquivos no Drive):
   ```
   .venv\Scripts\python.exe ferramentas\colab\preparar_drive.py --ref origin/<branch> --destino "G:\Meu Drive\Arara\colab_casos"
   ```
2. drive.google.com → `Arara/colab_casos/casos_aij.ipynb` → Abrir com → Google Colaboratory. Se a pasta
   não for `colab_casos`, troque `PASTA_DRIVE` na primeira célula.
3. **GPU A100**, **Executar tudo**, aceite o Drive e deixe a aba aberta. Se cair, "Executar tudo" de novo:
   os casos que terminaram não são refeitos.
4. Resultados em `Arara/colab_casos/resultados/`: os JSON de cada caso e `casos_aij/resumo_p6.md`.
   Para juntar com as rodadas do PC, copie os `nucleo_aij_*.json` para `resultados\vento\` e rode
   `rodar_casos_aij.py resumir`.
