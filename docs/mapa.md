# Mapa do projeto

Onde fica cada coisa. Leia só a parte que interessa à tarefa; os porquês de cada escolha estão em
`docs/decisoes/` (um arquivo por etapa).

## Pastas (estrutura de 19/12/2026)
| pasta | o que tem | antes |
|---|---|---|
| `AGENTS.md` | regras para todas as IAs: o Codex e o Antigravity leem direto, o `CLAUDE.md` só aponta para ele | `CLAUDE.md` |
| `motor/arara/` | o motor Python (pacote `arara`); vai no `PYTHONPATH` | `src/arara/` |
| `plugin/` | C# do Rhino/Grasshopper (`Arara.*`, `web/`) e `plugin/grasshopper/` (GhPython e `.gh`) | `rhino/plugin/`, `rhino/grasshopper/` |
| `ferramentas/` | scripts de validação, medição, gabaritos, Kaggle, nuvem e Jifto | `scripts/` |
| `testes/` | testes e gabaritos (`testes/referencias/`) | igual |
| `dados/` | clima (`dados/epw/`, fora do git) e fontes dos materiais | `data/` |
| `docs/` | `decisoes/` (histórico por etapa), `planos/`, `pesquisa/` (relatórios com fontes, ex.: casos do AIJ), `etapas.md`, este mapa | igual |
| `divulgacao/` | site, posters, marca | novo |
| `resultados/` | saídas das simulações (fora do git) | igual |

Os arquivos de `docs/decisoes/` anteriores a 19/12/2026 citam os nomes antigos; use a coluna "antes" para
traduzir. Caminhos no Python: `arara.caminhos` (`RAIZ`, `EPW`, `RESULTADOS`, `REFERENCIAS`…).

## Python: o motor (`motor/arara/`)
| arquivo | o que faz |
|---|---|
| `nucleo/contrato.py` | `Metrica`, `Modulo` (nome, depende_de, metricas, `avaliar`, `precisa`, `campos`), registro |
| `nucleo/cena.py` | `CenaLote` (variantes com rótulo e material por face, `estruturas`, `opcoes`), `ROTULOS` |
| `nucleo/motor.py` | `avaliar(cena, ["mod.metrica"], nivel, cache)`, dependências em ordem, `avaliar_problema`, `campos` |
| `nucleo/sol.py`, `clima.py`, `ceu.py`, `matriz_ceu.py` | posição solar, leitor de EPW, patches do céu, matriz de Perez |
| `nucleo/geometria.py`, `raios.py` | sensores por sub-triângulo, BVH e raios no Warp (`Cena`) |
| `nucleo/parametros.py`, `prototipos.py` | `Continuo/Inteiro/Categorico/Espaco`; prédio paramétrico `predio_de` |
| `nucleo/normas.py` | 4g5: procedimento simplificado da NBR 15575 (U, CT, α de parede e cobertura por zona; zonas de 2005 e 2024); testes em `testes/test_normas.py` e `testes/test_genes_construcao.py` |
| `ferramentas/gerar_ref_mrt_solo.py` | 4g4: gabarito do MRT/UTCI externo com refletância do chão (Ladybug); teste em `testes/test_superficies_externas.py` |
| `nucleo/cache.py` | sol e matrizes de céu por clima |
| `nucleo/periodo.py`, `exportar.py`, `sombras.py` | 6a (funções do Jifto): período e céu das análises de sol; exportar campos em CSV/PNG/GeoTIFF; trajetória solar e contorno das sombras |
| `nucleo/materiais.py`, `materiais.json` | 4g: biblioteca de materiais, acabamentos, construções e vidros; U, CT, atraso (NBR 15220-2) e ISO 13786; testes em `testes/test_materiais.py`. `materiais_energyplus.json` é gerado por `ferramentas/importar_energyplus_materiais.py` (ASHRAE + janelas do LBNL); vidros do CB3E em `dados/materiais/cb3e_vidros_2015.csv` |
| `modulos/sol_luz/` | `motor_a` (radiação, horas de sol, FV), `motor_b` (DA, sDA, UDI, ASE, DF, m-EDI), `motor_c` (DGP/GA), `modulo` |
| `modulos/termico/` | `envoltoria` (compacidade, WWR), `conforto_externo` (UTCI), `rc` + `zona` (modelo RC), `conforto_interno`, `modulo` |
| `modulos/estrutura/` | `fem` (barras em lote), `prototipos` (treliça Pratt, `TUBOS`), `modulo` |
| `modulos/carbono_custo/` | `fatores.json` (editável), `fatores.py`, `modulo` |
| `modulos/vento/` | 5a1: `lbm` (casca do XLB: `Simulacao`, `rodar_isolado`, assinatura de kernels; 5a2: máscaras de sólido, perfil como dado), `casos` (cavidade, Poiseuille, Ghia, MLUPS, túnel vazio, cubo). 5a2: `voxel` (malha → células), `dominio` (giro, passo, margens, perfil), `tunel` (contornos, simulação por direção, média; chão deslizante ou rugoso), `entrada` (turbulência sintética: filtro digital + Lund, força num plano), `aij` (validação contra os casos do AIJ: `CasoAIJ` por caso, `aij.caso("A")`, gabarito, pontos, taxa de acerto; teste da interface em `testes/test_vento_casos_aij.py`; casos B a E montados dos dados limpos em `aij_casos` (`nomes()`, fila `ferramentas/rodar_casos_aij.py`); roda com `ferramentas/validar_vento_aij.py`; gabarito em `testes/referencias/aij/`). Opção B (núcleo próprio em Warp, sem XLB): `nucleo` (D3Q27 FP32 em padrão AA; colisão híbrida RR3 no miolo e BGK nas bordas + Smagorinsky; chão log iMEM, topo por tensão, entrada/saída de túnel, esponja, zona de forçamento; `Simulacao`, `Contornos`), `tunel_warp` (AIJ no núcleo: preparar, túnel vazio, prédio, notas antigo/Gousseau/VDI, recolamento; `k_pedestre`: K a 1,5 m por direção); testes em `testes/test_vento_nucleo.py` (gabarito de Botella & Peyret em `testes/referencias/vento/`). 5a3: `rosa` (setores do EPW, calmaria), `lawson` (velocidade de pedestre, K médio, classes de Lawson), `modulo` (`Vento`, registrado no motor ao importar `arara.modulos.vento`: K por setor no núcleo, pontos de pedestre a 1,5 m, 7 métricas: velocidade, K, Lawson, ΔCp das janelas e ventilação cruzada pelo orifício; 6 campos coloridos: pedestre no chão e Cp nos vidros; simulação por variante no `Cache`); 5a5: no servidor (`"vento"` e `detalhes: ["vento"]` = rosa, `rosa.opcoes`/`rosa.resumo`), aba Vento do painel e componente Vento do GH; testes em `testes/test_vento_modulo.py` e `testes/test_vento_servidor.py`; conferência no Rhino `plugin/grasshopper/conferir_vento.py` + `ferramentas/conferir_vento.py`. 5a6: `visual` (setas, linhas de corrente, cortes de UMA direção a partir do campo médio 3D; `para_mundo`, integrador RK2, tubos; testes em `testes/test_vento_visual.py`). 5a4: `Vento.vento_pessoas` (K nas pessoas do UTCI) → `termico.utci_*_local` (`conforto_externo.utci_coef_vento`/`utci_vento_delta`, `FATOR_10M`); testes em `testes/test_utci_local.py`, gabarito `testes/referencias/curitiba/utci_vento_fixo_ladybug.json` (`ferramentas/gerar_ref_utci_vento.py`, Python do Ladybug) |
| `modulos/programa/` | `necessidades.py` (programa.json), `modulo` (índices, adjacências, `detalhes_programa`) |
| `modulos/vistas/` | `modulo` (6b): céu visto (SVF), vista para fora pelos vidros, linha de visada até `vistas.alvos` |
| `otimizacao/otimizador.py` | `otimizar`, `Sessao` (ask/tell), GA, CMA-ES, NSGA-II/III, RVEA, `Resultado` |
| `otimizacao/pareto.py`, `progresso.py` | frente, hipervolume, clusters, `exportar`; progresso por geração |
| `servidor/` | `protocolo.py` (JSON ↔ objetos, v1), `servico.py` (fila, thread da GPU, `/avaliar`, `/gerar`), `rede.py` (HTTP 127.0.0.1:8765), `geradores.py` (4f5: catálogo e `Gerador` nativo, prédio e treliça), `biblioteca.py` (4g6: `GET /materiais`; teste `testes/test_materiais_interface.py`), `mcp.py` (6a: servidor MCP stdio sobre as rotas HTTP, `python -m arara.servidor.mcp`) |

Rodar o servidor: `.venv\Scripts\python.exe -m arara.servidor` (com `PYTHONPATH=motor`; o Rhino sobe sozinho).

## Rhino / Grasshopper (`plugin/`)
| pasta | o que faz |
|---|---|
| `plugin/Arara.Cliente/` | C# sem Rhino: protocolo (`Cliente.cs`), `Ciclo.cs` (laço da otimização), `Opcoes`, `Configuracao` (janela 4f2), `Analise`, `Paletas`, `ProgramaJson`, `ConfigPainel` (4f4), `Nativo` (4f5: tabela de parâmetros e pedido nativo), `Biblioteca` (4g6: catálogo de materiais, linhas opcoes) |
| `plugin/Arara.UI/` | janela de Otimização (Eto) |
| `plugin/Arara.Rhino/` | `.rhp`: painel (`Painel.cs`, `Estado.cs`), cena por etiquetas (`Cena.cs`), `Calculo.cs`, `Conduit.cs`, `Comandos.cs`, `Nativo.cs` (4f5: modo nativo, desenho e "Criar no Rhino"), comum (`Geometria.cs`, `Comum.cs`) |
| `plugin/Arara.GH/` | `.gha`: Otimizar, componentes de cena/análise/programa/Cores, genoma, Construção (4g6, `ComponentesMateriais.cs`) |
| `plugin/Arara.Testes/` | console C# que faz o papel do Rhino (rodado por `testes/test_cliente_cs.py`) |
| `plugin/web/` | página do painel (`painel.*`), gráficos da janela (`janela.html`, `graficos.js`), plotly local, maquete |
| `plugin/LEIAME.md` | compilar, instalar, usar cada componente e o painel |
| `plugin/grasshopper/` | GhPython antigos (`otimizar_gh.py`, `pareto_rhino.py`), montadores de definição, `conferir_*.py` (roteiros no Rhino) |

Compilar (Rhino fechado): `dotnet build plugin\Arara.GH -c Release` → `plugin\bin\` (`.rhp` + `.gha`).

## Testes, ferramentas e dados
- `testes/test_*.py`: um por tema (sol, céu, motores, fem/karamba, otimização, servidor, térmico, rc,
  carbono_custo, programa, campos, cliente_cs…). Gabaritos versionados em `testes/referencias/`.
  Tudo: `.venv\Scripts\python.exe -m pytest` (~70 s).
- `ferramentas/`: `conferir_*.py` (comparam o que o Rhino gravou com a conta em Python), `gerar_ref_*.py`
  (gabaritos com o Ladybug Tools/EnergyPlus), `otimizar_exemplo.py`, `medir_nativo.py` (4f5: sala 48 × 20 nativa),
  `check_gpu.py`; `nuvem/` (validação final do vento em b/32 numa GPU alugada: `empacotar.py` no PC, `preparar.sh` e `rodar.sh` na máquina, `validar_vento_nuvem.py` retomável com relatório aprovado/reprovado; ver `nuvem/LEIAME.md`); vento no núcleo: `validar_vento_nucleo_aij.py` (calibrar | portao | predio, `--passo 0.625` = b/16), `rodar_vento_b16.ps1` (b/16 inteiro, ~3 h), `medir_vento_nucleo.py` (MLUPS e memória), `medir_entrada_aij.py` (espectro e escalas da turbulência que chega ao prédio, túnel vazio), `comparar_predio_aij.py` (erros de V e W por região), `diagnosticar_quinas_aij.py` (telhado, camada cisalhante, ν_t, chão e lados a partir das médias; σ e ν_t com `--momentos`), `rodar_vento_entrada_*.py` (filas da frente da entrada, 16–17/12), `rodar_vento_quinas.py` e `rodar_vento_chao.py` (frentes das quinas e do chão, 17–20/12; opções `--cs-quina`, `--amostra-chao`, desligadas).
  `jifto/`: comparação automática Arara × Jifto (`casos.py`, `rodar_jifto.py` dentro do Rhino pela API de scripts do Jifto, `rodar_arara.py`, `comparar.py`; ver `jifto/LEIAME.md`).
  `colab/`: rodadas no Colab do AI Pro, com tudo no Google Drive: `preparar_drive.py` (no PC: código via `git archive`, notebook e rodadas do PC no Drive), `curva_acerto_tempo.ipynb` (curva acerto × tempo do vento; ver `colab/LEIAME.md`). A grade da curva fica em `ferramentas/curva_acerto_tempo.py` (`rodar`, `resumir`, `--espelho`; `validar_vento_nucleo_aij.py --margens` muda o domínio).
  `kaggle/`: rodar scripts e testes na GPU grátis do Kaggle (T4 x2): `kaggle_rodar.py` (enviar, status, baixar), `kernel_arara.py` (o que roda lá), `LEIAME.md` (login, uso e b/20 em várias sessões). Salvar e retomar no núcleo: `Simulacao.estado/restaurar`, `Gerador.estado/restaurar`, `tunel_warp.Retomada` (teste em `testes/test_vento_checkpoint.py`).
- `constraints.txt`: versões travadas (torch, Warp, numpy); toda instalação usa `pip install -c constraints.txt`.
- `dados/epw/`: arquivo climático de Curitiba. `resultados/`: saídas (fora do git).

## Decisões por etapa (`docs/decisoes/`)
`0-ambiente` · `1-sol-luz` · `2-estrutura` · `3-otimizador-e-gh` · `4ab-termico` · `4c-plugin-csharp` ·
`4d-carbono-custo` · `4e-programa` · `4f1-4f2-otimizacao` · `4f3-cena-analise` · `4f4-painel` · `4f5-nativos` · `4g-materiais` · `5-vento-ia` ·
`6-funcoes-jifto` ·
`plano-interface-e-etapas` (o plano original detalhado de cada subetapa) · `identidade-arara` (o nome Arara e a renomeação Otimiza → Arara).

## Índice por etapa (`docs/etapas.md`)
Para cada subetapa: a conversa do Claude, o arquivo de decisões, o código, os testes, a conferência no
Rhino e a etiqueta git (`etapa-1a`, `etapa-4f5`, `etapa-5a6`…) no commit que a fechou.
