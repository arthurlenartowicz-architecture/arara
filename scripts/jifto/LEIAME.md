# Comparação Arara × Jifto (automática)

Três scripts rodam os mesmos casos nos dois programas e juntam tudo numa tabela. A geometria sai
de `casos.py`, então os dois analisam exatamente as mesmas faces. Roteiro e contexto: o documento
"Roteiro de testes: Arara × Jifto" (18/12/2026).

| arquivo | onde roda | o que faz |
|---|---|---|
| `casos.py` | (importado) | geometria e constantes: prédio do AIJ (b = 10 m), sala 8 × 6 × 3 m com janela ao norte, bloco da variante B, os 60 pontos do ensaio |
| `rodar_jifto.py` | dentro do Rhino 8 | cria a geometria, liga as análises do Jifto pela API de scripts dele (`jifto.Agents.JiftoAgentApi`, Jifto 1.5+), roda, cronometra e salva os pontos |
| `rodar_arara.py` | `.venv` | as mesmas contas no Arara (nível padrão), duas vezes (fria e aquecida); o AIJ vem da validação b/16 |
| `comparar.py` | `.venv` | casa os pontos, calcula diferenças e taxa de acerto, tempos, gráficos |

## Como rodar

A GPU precisa estar livre (os dois scripts param se outro programa estiver nela, porque o tempo
sairia errado). Rode um programa de cada vez.

1. **Clima no Jifto (uma vez, à mão: a API do Jifto não importa clima).** Rhino 8 com um arquivo
   novo, painel do Jifto aberto (`jiftoTogglePanel`), aba **Start**: procure Curitiba, em
   **Climate** escolha **Local** e o EPW de `data/epw`, desligue Terrain, Buildings e Trees, e
   clique em **Import site context**. Sem isso só os casos do AIJ rodam.
2. **Jifto.** No mesmo arquivo (vazio de geometria):
   `_-ScriptEditor _Run "C:\Users\PC\Documents\arara_framework\scripts\jifto\rodar_jifto.py"`.
   O Rhino fica ocupado até o fim. Os casos estão na lista `CASOS` no começo do arquivo: comente
   os que não quiser. Saída: `resultados/jifto/<data-hora>/`.
3. **Arara.** `.venv\Scripts\python.exe scripts\jifto\rodar_arara.py` (alguns minutos).
   Saída: `resultados/jifto/arara/`. `--so-aij` só lê o AIJ, sem GPU.
4. **Comparar.** `.venv\Scripts\python.exe scripts\jifto\comparar.py`. Saída:
   `resultados/jifto/<data-hora>/comparacao/resumo.md`, mais CSV e gráficos.

## Decisões da comparação

- **Janela:** no Jifto um vidro só existe com material da janela Assets (arrastar à mão), que a
  API não faz. Então a janela é um vão aberto no Jifto e um vidro de τ = 1 no Arara.
- **Horas de sol:** céu "sunny" no Jifto (horas geométricas, como o Arara); radiação com o céu
  "historical" (clima do lugar), como o Arara com o EPW.
- **Luz natural:** plano a 0,8 m e grade de 0,5 m nos dois; DA300 com ocupação 8–18 h nos dois.
  DF também sem reflexões (Jifto Bounces = 0; Arara com refletância 0), para isolar o céu.
  O Jifto avisa que o sDA dele é uma estimativa com céu encoberto, não validada para norma.
- **Vento (AIJ):** o Jifto mede a 1,5 m e o ensaio a 1,25 m. A velocidade do Jifto é dividida
  pelo vento livre a barlavento na mesma altura e multiplicada por U(0,125b)/U_H do ensaio
  (0,654), para ficar na escala do ensaio e do Arara (÷ U_H). Taxa de acerto com o critério da
  validação do Arara (≤ 25% ou ≤ 0,08).
- **UTCI:** o Jifto calcula uma hora (15/01, 15 h); o Arara, a fração do ano. Vai só o resumo.
- **Materiais do Jifto:** as refletâncias padrão dele não aparecem na API; o Arara usa as do
  Honeybee (`prototipos.RHO`). Por isso o DF sem reflexões é a comparação mais limpa.
