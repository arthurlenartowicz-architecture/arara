# Comparação Arara × Jifto (automática)

Três scripts rodam os mesmos casos nos dois programas e juntam tudo numa tabela. A geometria sai
de `casos.py`, então os dois analisam exatamente as mesmas faces. Roteiro e contexto: o documento
"Roteiro de testes: Arara × Jifto" (18/12/2026).

| arquivo | onde roda | o que faz |
|---|---|---|
| `casos.py` | (importado) | geometria e constantes: prédio do AIJ (b = 10 m), sala 8 × 6 × 3 m com janela ao norte, bloco da variante B, os 60 pontos do ensaio |
| `rodar_jifto.py` | dentro do Rhino 8 | importa o clima, cria a geometria, liga as análises do Jifto pela API de scripts dele (`jifto.Agents.JiftoAgentApi`, Jifto 1.6+), roda, cronometra e exporta os pontos |
| `rodar_arara.py` | `.venv` | as mesmas contas no Arara (nível padrão), duas vezes (fria e aquecida); o AIJ vem da validação b/16 |
| `comparar.py` | `.venv` | casa os pontos, calcula diferenças e taxa de acerto, tempos, gráficos |

## Como rodar

A GPU precisa estar livre (os dois scripts param se outro programa estiver nela, porque o tempo
sairia errado). Rode um programa de cada vez.

1. **Jifto.** Rhino 8 com um arquivo novo e vazio, Jifto carregado (`jiftoTogglePanel`):
   `_-ScriptEditor _Run "C:\Users\PC\Documents\Arara\arara\ferramentas\jifto\rodar_jifto.py"`.
   Se faltar clima, o script importa o EPW de `dados/epw` (Climate = Local, sem terreno, prédios e
   árvores) e o Jifto pergunta se pode ler a pasta do EPW: responda **Yes**. O Rhino não trava (um
   passo por segundo, andamento na linha de comando); rodar o script de novo = parar. Os casos
   estão na lista `CASOS` no começo do arquivo. Saída: `resultados/jifto/<data-hora>/`.
   Os 14 casos levaram ~2 min em 18/12 (Jifto 1.6.3).
2. **Arara.** `.venv\Scripts\python.exe ferramentas\jifto\rodar_arara.py` (alguns minutos).
   Saída: `resultados/jifto/arara/`. `--so-aij` só lê o AIJ, sem GPU.
3. **Comparar.** `.venv\Scripts\python.exe ferramentas\jifto\comparar.py`. Saída:
   `resultados/jifto/<data-hora>/comparacao/resumo.md`, mais CSV e gráficos.

## Rodada 2 (21/12): funções da onda 1

Os casos ficam em `casos.ONDA1` (o que o Jifto roda e o campo + opções do Arara) e `casos.CASOS_ONDA1`
(19 casos nas salas A e B): VSC nas fachadas, iluminância numa hora no plano de trabalho (CIE encoberto
10 klx e 21/03 12h do EPW), horas de sol em 21/06, 21/12 e no verão (21/12 a 19/03), radiação do ano com
céu limpo, UTCI em 15/01 15h e na hora mais quente que o Jifto escolher. Da onda 2 (6b): classes de plantio,
temperatura do chão na hora do UTCI e linha de visada até um alvo atrás do bloco. Vento: classes LDDC e NEN 8100
com a rosa do EPW (no Arara, nível rápido; o LBM leva alguns minutos por setor na GPU).

1. Jifto: o `rodar_jifto.py` já roda a lista `CASOS = CASOS_ONDA1` (a rodada 1 ficou em `CASOS_RODADA1`).
2. Arara: `.venv\Scripts\python.exe ferramentas\jifto\rodar_arara.py --onda1` (depois do Jifto: o UTCI
   na hora mais quente lê a data que o Jifto usou, do `ultimo.txt` ou de `--jifto PASTA`).
3. Comparar: o mesmo `comparar.py`; a tabela nova sai em "Rodada 2" (`onda1_pares.csv`, `onda1_dispersao.png`).

Hora: o Jifto põe o sol no meio da hora (iluminância: "12" = 12h às 13h), como o Arara; `casos.hora_do_ano`
dá o índice 0–8759. A iluminância roda no Jifto sem `kind` (a opção `daylight.interior.metric` = Illuminance
escolhe a conta). Diferenças conhecidas: a hora mais quente do Jifto é a do maior UTCI; a do Arara
(`utci_hora_quente`) é a do maior bulbo seco, por isso o Arara usa a data do Jifto. O UTCI do Arara usa o
vento do EPW (sem o CFD); o do Jifto, o vento simulado no domínio.

## Decisões da comparação

- **Janela:** vão aberto no Jifto e vidro de τ = 1 no Arara. (O Jifto 1.6 já atribui material pela
  API, `assets.assign.selection` com `material="Glass"`, mas a transmitância desse vidro não aparece
  na API; o vão deixa os dois iguais.)
- **Pontos:** cada ponto do Jifto é casado com o sensor do Arara mais próximo da mesma superfície
  (o CSV do Jifto traz o objeto de cada ponto; o resumo guarda objeto → rótulo).
- **Horas de sol:** céu "sunny" no Jifto (horas geométricas, como o Arara); radiação com o céu
  "historical" (clima do lugar), como o Arara com o EPW.
- **Luz natural:** plano a 0,8 m e grade de 0,5 m nos dois; DA300 com ocupação 8–18 h nos dois.
  DF também sem reflexões (Jifto Bounces = 0; Arara com refletância 0), para isolar o céu.
  O Jifto avisa que o sDA dele é uma estimativa com céu encoberto, não validada para norma.
- **Vento (AIJ):** o Jifto mede a 1,5 m e o ensaio a 1,25 m. A velocidade do Jifto é dividida
  pelo vento livre a barlavento na mesma altura e multiplicada por U(0,125b)/U_H do ensaio
  (0,654), para ficar na escala do ensaio e do Arara (÷ U_H). Taxa de acerto com o critério da
  validação do Arara (≤ 25% ou ≤ 0,08).
- **Vento:** entrada de 5 m/s de oeste, suavização 0 (o padrão 25% é só para a imagem) e média do
  vetor velocidade (`wind.toggle.average` desligado), como o U e o V médios do ensaio.
- **UTCI:** o Jifto calcula uma hora (15/01, 15 h, ano de projeto 2025, céu do EPW); o Arara, a
  fração do ano. Vai só o resumo.
- **Materiais do Jifto:** as refletâncias padrão dele não aparecem na API; o Arara usa as do
  Honeybee (`prototipos.RHO`). Por isso o DF sem reflexões é a comparação mais limpa.

## Casos B a E do AIJ (vento)

1. **Preparar** (no .venv, sem GPU): `$env:PYTHONPATH="motor"; .venv\Scripts\python.exe ferramentas\jifto\preparar_aij_casos.py`
   grava um JSON por caso em `resultados/jifto/aij_casos/` (B, C-0D-0, C-1D-0, C-2D-0, C-0D-45, D-0, D-22.5, D-45,
   E-ac-225, E-bc-225). Cada caso é escalado para os pontos do ensaio ficarem a 1,5 m, a altura em que o Jifto mede
   (D ×3,75, E ×2,25, B ×1,2, C ×0,75), girado para o vento vir de oeste, com o domínio reduzido do Arara (3H antes,
   6H depois, 3H dos lados, 4H de altura).
2. **Jifto** (Rhino, arquivo novo): o mesmo comando do `rodar_jifto.py`. Com `SO_CASOS_AIJ = True` e os JSON na pasta,
   a fila é só esses casos, cada um em duas resoluções: `rel16` (a b/16 do Arara na mesma escala) e `rel10`.
3. **Comparar**: `$env:PYTHONPATH="motor"; .venv\Scripts\python.exe ferramentas\jifto\comparar_aij_casos.py --arara <pasta com os nucleo_aij_predio_*.json>`
   escreve `comparacao_aij_casos/resumo.md` na pasta da rodada do Jifto: acerto, R e viés do Arara (b/10, b/16) e do
   Jifto contra o ensaio, nos mesmos pontos. Velocidade do Jifto ÷ vento livre a barlavento × U(z)/U_ref do ensaio.
