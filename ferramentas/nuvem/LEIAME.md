# Validação final do vento numa GPU alugada (b/32)

Uma rodada só do AIJ caso A em **b/32** (passo 0,3125 m, ~345 M células), numa GPU de 80 GB alugada.
Ela vale como o validador do vento, junto com a b/10, b/16 e b/20 já rodadas no PC e no Kaggle. O
relatório final marca cada critério como aprovado, reprovado ou pulado, e monta a tabela de malhas.

**Quando rodar:** depois que o vento (checkpoint, entrada sem eco, lei nas fachadas e o que vier) estiver
no `main`. O validador confere sozinho o que o código tem. Sem o checkpoint ele não roda.

## O que é preciso alugar

| item | mínimo | por quê |
|---|---|---|
| GPU | 1 × 80 GB (A100 80 GB, H100, H200, B200) | b/32 ≈ 345 M células × ~115 B ≈ 40 GB |
| RAM | 64 GB (melhor 128) | o checkpoint passa as populações (~37 GB) pela RAM |
| disco | 150 GB | checkpoint (~37 GB) + a cópia temporária da troca + médias |
| sistema | Linux com driver NVIDIA ≥ 580 (CUDA 13) | torch cu132 |

Com 2 GPUs, o portão e o prédio rodam ao mesmo tempo, o que poupa ~25% do tempo.

**Tempo (estimativa, não medido):** extrapolado da b/20 na RTX 5070 com custo × (32/20)⁴ ≈ 6,6.
Numa H100 (~4–5× a 5070) dá ~25 h com a calibração própria, ou ~20 h herdando a calibração da b/20. Numa
B200 é mais ou menos a metade. A etapa `velocidade` mede a GPU alugada nos primeiros minutos e escreve no
log a estimativa ajustada. Se ela sair muito acima disso, dá para parar e trocar de máquina.

## Passo a passo

1. **No PC** (pasta principal, depois dos merges, com a GPU livre):
   `.venv\Scripts\python.exe ferramentas\nuvem\empacotar.py`
   Gera `arara_nuvem.zip` com o código, os testes, o clima e, em `comparar/`, os JSON do vento já
   rodados (b/10, b/16, b/20). Não altera nada no PC.
2. **Na máquina alugada:** suba o zip pelo painel do provedor ou com `scp`, e depois:
   ```bash
   unzip arara_nuvem.zip -d arara && cd arara
   bash ferramentas/nuvem/preparar.sh              # torch cu132, warp, xlb --no-deps, nvtx/trimesh/pyvista
   tmux new -s vento 'bash ferramentas/nuvem/rodar.sh; bash'
   ```
   Para sair sem parar a rodada, use `Ctrl-b d`. Para voltar, `tmux attach -t vento`.
3. **Se cair** (máquina reiniciou, SSH caiu, erro da GPU): rode `bash ferramentas/nuvem/rodar.sh` de novo.
   O que terminou não é refeito, e a etapa em curso continua do último checkpoint (no máximo 2 h perdidas).
4. **No fim:** baixe `resultados/validacao_nuvem/` (relatório, logs, resumo.json) e
   `resultados/vento/*.json`. O checkpoint e as médias `.pt` são grandes e não precisam vir.

Opções úteis de `rodar.sh` (vão para o `validar_vento_nuvem.py`):
- `--herdar-calibracao comparar/nucleo_aij_vazio_calibrar_b20.json`: pula a calibração (~1/3 do túnel
  vazio). As razões de σ quase não mudam de b/10 a b/20 (5-vento-ia.md), mas a calibração própria é o
  protocolo fixado.
- `--passagens 38`: média mais longa no prédio (padrão 26 = 2 + 24, o mesmo da b/16 e da b/20).
- `--extra "--sgs wale"`: argumentos a mais para o prédio (recursos novos do vento).
- `--bloco-h 2`: horas entre checkpoints. `--uma-gpu`: não roda em paralelo.
- `--so-relatorio --comparar comparar`: só refaz o relatório.

## Etapas e critérios

As etapas rodam nesta ordem: `ambiente` → `testes` (pytest rápido do vento; se falhar, para) →
`velocidade` → `calibrar` → `incidente` → `portao` → `predio` → `relatorio`.

| critério | classe | de onde vem |
|---|---|---|
| testes rápidos do vento passam | exigido | núcleo, checkpoint, túnel e visual |
| grade cabe em VRAM/RAM/disco | exigido | conferido antes de começar |
| portão: U ±10% (0,125b–3,5b), σu ±30% (≤ 2b), \|ρ−1\| ≤ 1e-3 | exigido | marco 3 |
| prédio roda sem divergir | exigido | |
| X_w/b entre 1,4 e 1,9 | exigido | marco 4 |
| VDI 3783-9: q ≥ 66% em U, V e W (D 0,25, W 0,06) | exigido | marco 4 |
| protocolo antigo q_U ≥ 85% | meta | marco 4 (ainda não atingida em b/16: 80%) |
| metades da janela a ≤ 5 pontos (VDI e Gousseau) | meta | |
| q_U não piora em relação à malha mais grossa | meta | convergência de malha |

**Exigido** reprova a validação. **Meta** só aparece no relatório. Veredito: APROVADO, REPROVADO ou
INCOMPLETO (alguma etapa exigida não chegou a rodar). Atenção: o |ρ−1| ≤ 1e-3 do portão falhou em b/16
(0,42%). Ele continua exigido porque foi fixado antes das rodadas.

## Limites conhecidos

- b/40 ou mais fino não cabe no índice de 32 bits do Warp (cada linha do array de populações com mais
  de 536 M células). O validador recusa antes de começar. b/64 também não caberia na VRAM (~340 GB).
- Testes sem GPU: `testes/test_validacao_nuvem.py` (script falso que pausa e retoma).
