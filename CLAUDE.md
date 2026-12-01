# Plugin de otimização na GPU para Rhino (TCC)

## Objetivo
Plugin próprio para Rhino 8 que calcula objetivos de desempenho arquitetônico
na GPU, otimiza com algoritmos multiobjetivo e usa IA substituta onde a física
é cara. Parte do meu TCC de arquitetura. Sou estudante, não programador
experiente: explique o essencial de cada passo, sem exagero.

## Como se achar (leia antes de abrir arquivos)
- `docs/mapa.md`: onde fica cada coisa (pastas, arquivos principais, testes, comandos).
- `docs/decisoes/<etapa>.md`: o porquê de cada escolha, validações e números, um arquivo por
  etapa. Leia SÓ o da etapa em que vai mexer (ex.: mexer no térmico → `4ab-termico.md`).
- `rhino/plugin/LEIAME.md`: compilar, instalar e usar o plugin C# (componentes e painel).

## Máquina
- Windows, GPU NVIDIA RTX 5070 (Blackwell, 12 GB VRAM), CUDA 12.8+, PyTorch e Warp (sm_120)
- Python 3.12 em `.venv` (versões em `requirements-lock.txt`); .NET 8 SDK; Rhino 8.
- O motor de cálculo roda local, na GPU

## Arquitetura
Ciclo: Rhino (parâmetros) → núcleo → módulos → otimizador → aplica solução no Rhino
- Python em `src/otimiza/`: `nucleo/` (cena em lote, clima, céu, raios, parâmetros, cache,
  motor), `modulos/` (sol_luz, termico, estrutura, carbono_custo, programa; vento e acustica
  vazios), `otimizacao/` (GA/CMA-ES com 1 objetivo, NSGA-II com 2, NSGA-III/RVEA com 3+, Pareto),
  `servidor/` (HTTP local, protocolo v1), `ia/` (vazio).
- C# em `rhino/plugin/`: `Otimiza.Rhino.rhp` (painel + biblioteca comum) e `Otimiza.gha`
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
parâmetros nativos (4f5, a fazer). Plano original detalhado: `docs/decisoes/plano-interface-e-etapas.md`.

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
  - [ ] 4f5 · Parâmetros nativos: `/iniciar` com `gerador` ("predio", "trelica") e faixas;
    o servidor gera e avalia sem o GH; Rhino só mostra (DisplayConduit; bake em layer nova
    só se o usuário pedir); "Modo: GH | nativo" na aba Otimização do painel (e na janela).
    Validação: nativo = `otimizar_problema` direto (mesma semente); mesmo genoma → mesma
    geometria nos dois modos. Medir: sala 48 × 20 via GH 20,3 s × nativo (previsto ~3 s).
    Base: `prototipos.predio_de`, `estrutura.prototipos.trelica_pratt_de`.
- [ ] 5. Vento (XLB) + IA substituta

## Regras de trabalho
- Sempre em português (código e nomes de variáveis podem ser em português)
- Economize uso: comece pelo `docs/mapa.md`, leia só os arquivos e o `docs/decisoes/` da etapa
  em questão; edite trechos em vez de reescrever arquivos inteiros
- Todo módulo novo precisa de teste de validação contra uma referência
  (Ladybug, Karamba ou resultado analítico) antes de ser dado como pronto
- Peça confirmação antes de instalar pacotes grandes ou mudar a arquitetura
- Nunca versionar no git: resultados de simulação, dados de treino, modelos
  treinados, arquivos .3dm grandes (manter no .gitignore)
- Ao terminar uma etapa: marcar o checkbox acima (uma linha) e registrar as decisões em
  `docs/decisoes/<etapa>.md` (arquivo novo por etapa; atualizar o `docs/mapa.md` se surgirem
  pastas/arquivos importantes). Este arquivo deve continuar curto.

## Fatos que valem para tudo (detalhes em `docs/decisoes/`)
- Repositório privado github.com/arthurlenartowicz-architecture/plugin-otimizacao, branch `main`.
- Testes: `.venv\Scripts\python.exe -m pytest` (config no `pyproject.toml`; ~70 s, 236 testes).
- Convenções: azimute a partir do norte, horário; vetor solar do ponto para o sol; eixos do Rhino
  (x leste, y norte, z cima); geometria em metros no motor (o protocolo leva a `escala`).
- Clima de referência: Curitiba (`data/epw/`); ano fixo 2017; sol no meio da hora.
- Gabaritos de validação versionados em `testes/referencias/`; resultados em `resultados/` (fora do git).
- O Rhino precisa estar fechado para compilar o `.rhp`/`.gha` (ou compile com `-o` numa pasta temporária).
