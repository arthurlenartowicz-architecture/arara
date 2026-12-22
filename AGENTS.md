# Arara (TCC)

Regras do projeto para todas as IAs (Claude, Codex, Gemini/Antigravity). O `CLAUDE.md` só aponta para
este arquivo.

## Objetivo
Arara: "A GPU-accelerated, massively parallel, simulation-based and surrogate-assisted multi-objective evolutionary optimization framework for performance-driven architectural design, integrated into Rhino and Grasshopper".
Framework próprio (não só um plugin) que calcula objetivos de desempenho arquitetônico
na GPU, otimiza com algoritmos evolutivos multiobjetivo e usa IA substituta onde a física
é cara. Parte do meu TCC de arquitetura. Sou estudante, não programador
experiente: explique o essencial de cada passo, sem exagero.

## Como se achar (leia antes de abrir arquivos)
- `docs/mapa.md`: onde fica cada coisa (pastas, arquivos principais, testes, comandos). Pastas:
  `motor/arara` (Python), `plugin/` (C# e Grasshopper), `ferramentas/` (scripts), `testes/`, `dados/`,
  `docs/`, `divulgacao/`, `resultados/` (fora do git). Antes de 19/12/2026 eram `src/`, `rhino/`, `scripts/`,
  `data/`; os `docs/decisoes/` antigos usam esses nomes.
- `docs/decisoes/<etapa>.md`: o porquê de cada escolha, validações e números, um arquivo por
  etapa. Leia SÓ o da etapa em que vai mexer (ex.: mexer no térmico → `4ab-termico.md`).
- `docs/etapas.md`: índice por etapa/subetapa (conversa, código, testes, etiqueta git `etapa-<sub>`).
- `plugin/LEIAME.md`: compilar, instalar e usar o plugin C# (componentes e painel).

## Máquina
- Windows, GPU NVIDIA RTX 5070 (Blackwell, 12 GB VRAM), CUDA 13.2 (driver até 13.5), sm_120
- Python 3.14.10 em `.venv`, PyTorch 2.15.0+cu132, Warp 1.20.0 (versões em `requirements-lock.txt`;
  instale sempre com `-c constraints.txt`); .NET 8 SDK; Rhino 8. `.venv-torch211` = ambiente antigo.
- O motor de cálculo roda local, na GPU

## Arquitetura
Ciclo: Rhino (parâmetros) → núcleo → módulos → otimizador → aplica solução no Rhino
- Python em `motor/arara/`: `nucleo/` (cena em lote, clima, céu, raios, parâmetros, cache,
  motor), `modulos/` (sol_luz, termico, estrutura, carbono_custo, programa; vento e acustica
  vazios), `otimizacao/` (GA/CMA-ES com 1 objetivo, NSGA-II com 2, NSGA-III/RVEA com 3+, Pareto),
  `servidor/` (HTTP local, protocolo v1), `ia/` (vazio).
- C# em `plugin/`: `Arara.Rhino.rhp` (painel + biblioteca comum) e `Arara.gha`
  (componentes). O Rhino/GH gera a geometria; o servidor Python avalia na GPU.
- Protocolo v1: mudanças só por acréscimo (campos opcionais), nunca quebrar o que existe.

## Contrato de módulo
Cada módulo declara `nome`, `depende_de`, `metricas` (unidade e sentido min/max) e implementa
`avaliar(cena: CenaLote, cache) -> dict[str, Tensor]`, um valor por variante, tudo em lote.
Níveis: `rapido` | `padrao` | `validacao`. Um problema = objetivos e restrições no formato
`"modulo.metrica"`; o motor roda só os módulos necessários (`precisa`).

## Interface do usuário (três camadas, a mesma biblioteca C#)
1. Painel no Rhino (4f4, pronto): trilho de ícones como o jifto, aba Cena (etiquetas UserText,
   nunca alterar geometria; esconder layer não muda a cena), uma aba por módulo, aba Otimização.
   Estilo suíço: fundo cinza, letras off-white, vermelho só em destaque, fonte Mundial.
2. Componentes do Grasshopper (4f3, pronto): Clima, Edifício, Entorno, Genes, análise por módulo.
3. Otimização (4f2, pronto): objetivos, restrições, gráficos ao vivo, aplicar nos sliders.
Geração de variantes: via Grasshopper (pronto; gargalo = recálculo do GH, ~13 ms/variante) e
parâmetros nativos (4f5, pronto: o servidor gera, ~2,6 s na sala 48 × 20). Plano original detalhado: `docs/decisoes/plano-interface-e-etapas.md`.

## Stack
Python 3 · PyTorch (CUDA 12.8+) · NVIDIA Warp · XLB (vento/LBM) ·
PhysicsNeMo (IA) · pymoo (otimização) · C# / RhinoCommon / Eto.Forms + WebView2 (plugin)

## Etapas (detalhe de cada uma em `docs/decisoes/`)
- [x] 0. Ambiente (`0-ambiente.md`)
- [x] 1. Sol e luz: 1a fundação, 1b motor A, 1c motor B, 1d melanópico, 1e motor C/DGP,
  1f integração (`1-sol-luz.md`)
- [x] 2. Estrutura: FEM de barras em lote, validado contra o Karamba (`2-estrutura.md`)
- [x] 3. Otimizador + Pareto no Rhino; 3b servidor + Otimizar no GH (`3-otimizador-e-gh.md`)
- [ ] 4. Plugin C# completo + térmico, carbono/custo, programa
  - [x] 4a/4b térmico: geometria, ganho solar, UTCI, modelo RC validado contra o EnergyPlus (`4ab-termico.md`)
  - [x] 4c plugin C# (`4c-plugin-csharp.md`)
  - [x] 4d carbono_custo (`4d-carbono-custo.md`) · [x] 4e programa (`4e-programa.md`)
  - [x] 4f1 1 objetivo (GA/CMA-ES) · [x] 4f2 janela de Otimização (`4f1-4f2-otimizacao.md`)
  - [x] 4f3 componentes de cena e análise, campos, Cores (`4f3-cena-analise.md`)
  - [x] 4f4 painel no Rhino (`4f4-painel.md`)
  - [x] 4f5 parâmetros nativos: o servidor gera e avalia, sem o GH; sala 48 × 20 em ~2,6 s (`4f5-nativos.md`)
  - [x] 4g materiais e construções (`4g-materiais.md`): [x] 4g1 biblioteca + U/CT/atraso validados · [x] 4g2 térmico lê a construção (validado contra o E+; piso adiabático em espelho) · [x] 4g5 gene de construção, NBR 15575 simplificada, carbono pela biblioteca · [x] 4g3 várias construções por prédio (misto validado contra o E+) · [x] 4g4 superfícies externas (chão no UTCI, validado contra o Ladybug) · [x] 4g6 interface: aba Materiais, componente Construção, genes com parte das opções (conferido no Rhino)
- [ ] 5. Vento (XLB) + IA substituta (plano em `5-vento-ia.md`)
  - [x] 5.0 ambiente nas versões mais recentes: Python 3.14, PyTorch 2.15 cu132, Warp 1.20
  - [x] 5a1 LBM (XLB 0.3.2) validado: cavidade × Ghia 1982, Poiseuille; ~2500 MLUPS em D3Q27
  - [x] 5a5 vento no servidor, aba Vento no painel e componente Vento no GH; conferido no Rhino
  - [x] 5a4 UTCI com vento local (`termico.utci_*_local`), validado contra o ladybug_comfort
  - [x] 5a6 visualização do vento: setas, linhas de corrente (espessura ajustável), cortes; conferido no Rhino
  - [x] 5a7 entrada do túnel do AIJ com espectro de von Kármán e zona congelada (padrão desde 17/12; b/16: Gousseau 78/61/53, X_w/b 1,68)
  - Limite conhecido: vento do pedestre 35 a 40% fraco em bairro denso (AIJ D; causa não achada, frente encerrada em 22/12)
  - [ ] validação b/16 com `ESCALA_ENTRADA_AIJ = 0,56` (pendente, o Arthur roda depois; ver o fim de `5-vento-ia.md`)
- [ ] 6. Funções do Jifto (plano aprovado em 19/12; `6-funcoes-jifto.md`): [ ] 6a onda 1 (motor pronto, falta o C# e rodar no PC) · [ ] 6b onda 2 · [ ] 6c onda 3

## Várias IAs ao mesmo tempo
- Cada tarefa é uma issue do GitHub com critério de pronto e uma etiqueta da IA responsável (`claude`, `codex`,
  `gemini`, `antigravity`; `arthur` = só ele faz) e uma da frente (`vento`, `marca`, `site`). Pegue só issues
  da sua etiqueta; ao abrir o PR, escreva `Closes #<n>` (o GitHub só fecha a issue sozinho com a palavra em inglês).
- Uma branch por tarefa com o nome da IA na frente (`codex/aij-caso-b`, `antigravity/site-v1`, `claude/...`);
  nada direto no `main` e ninguém mexe na branch de outra IA. Tudo entra por PR; o Claude revisa a física e o
  Arthur mescla (ou manda mesclar).
- Donos de pasta: `motor/arara/modulos/vento/` = Claude; `testes/referencias/aij/` e `ferramentas/aij/` = Codex;
  `divulgacao/site/` = Antigravity; `divulgacao/marca/` só muda com o ok do Arthur. Fora da sua pasta, só o que
  a issue pedir.
- Todo PR diz o que rodou (testes, caso validado, números). Pesquisa entra em `docs/pesquisa/` com links e só
  vira código por uma issue com teste.
- Visual (site, posters, painel, slides): só cores, fontes e logo de `divulgacao/marca/`.
- No PC, cada IA trabalha numa cópia própria (`git worktree`) em `C:\Users\PC\Documents\Arara\trabalho\`,
  nunca na pasta principal `Documents\Arara\arara` (ela pode estar empacotando uma rodada para o Kaggle).
- A GPU é uma só: um programa por vez (Arara, Jifto ou outra IA), sempre com o ok do Arthur. Lotes grandes vão
  para o Colab (`ferramentas/colab/`).
- Validação continua sendo o critério de "pronto" (regra abaixo), seja qual for a IA que escreveu o código.

## Regras de trabalho
- Sempre em português (código e nomes de variáveis podem ser em português)
- Economize uso: comece pelo `docs/mapa.md`, leia só os arquivos e o `docs/decisoes/` da etapa
  em questão; edite trechos em vez de reescrever arquivos inteiros
- Todo módulo novo precisa de teste de validação contra uma referência
  (Ladybug, Karamba ou resultado analítico) antes de ser dado como pronto
- Peça confirmação antes de instalar pacotes grandes ou mudar a arquitetura
- Sempre a versão mais recente de todo software/biblioteca/algoritmo; se duas não cabem juntas,
  mostre o conflito e deixe eu escolher
- Nunca versionar no git: resultados de simulação, dados de treino, modelos
  treinados, arquivos .3dm grandes (manter no .gitignore)
- Ao terminar uma etapa: marcar o checkbox acima, neste `AGENTS.md` (uma linha) e registrar as decisões em
  `docs/decisoes/<etapa>.md` (arquivo novo por etapa; atualizar o `docs/mapa.md` se surgirem
  pastas/arquivos importantes). Este arquivo deve continuar curto.

## Fatos que valem para tudo (detalhes em `docs/decisoes/`)
- Repositório privado github.com/arthurlenartowicz-architecture/arara, branch `main`. Nome Arara
  (antes "Otimiza"/plugin-otimizacao; renomeação e compatibilidade em `identidade-arara.md`).
- Pasta no PC: `C:\Users\PC\Documents\Arara\arara` (antes `Documents\arara_framework`).
- Testes: `.venv\Scripts\python.exe -m pytest` (config no `pyproject.toml`; ~460 s, 353 testes). Scripts e
  servidor rodam com `PYTHONPATH=motor`; caminhos de pastas no Python ficam em `arara.caminhos`.
- O GitHub testa na CPU a cada PR e push no `main`. Os testes que exigem GPU ou EPW real rodam no PC.
- Convenções: azimute a partir do norte, horário; vetor solar do ponto para o sol; eixos do Rhino
  (x leste, y norte, z cima); geometria em metros no motor (o protocolo leva a `escala`).
- Clima de referência: Curitiba (`dados/epw/`); ano fixo 2017; sol no meio da hora.
- Gabaritos de validação versionados em `testes/referencias/`; resultados em `resultados/` (fora do git).
- O Rhino precisa estar fechado para compilar o `.rhp`/`.gha` (ou compile com `-o` numa pasta temporária).
