# Etapa 5 — ambiente atualizado, vento (XLB) e IA substituta

## Plano (aprovado em 2026-12-02 com as decisões abaixo; 5.0 feita, ver o fim; 5a1 em diante a fazer)

Regra combinada com o usuário (2026-12-02): tudo o que o projeto usa fica na **versão mais
recente**. Quando duas "mais recentes" não cabem juntas, o conflito vai para o usuário decidir.

### Versões mais recentes hoje (PyPI, download.pytorch.org, nvidia-smi; 2026-12-02)
| item | temos | mais recente | observação |
|---|---|---|---|
| PyTorch | 2.11.0+cu128 | **2.15.0** (28/10) | no Windows só sai com CUDA 13.2 (`cu132`, índice do PyTorch; o PyPI dá só CPU). O driver 621.47 aceita até CUDA 13.5: ok |
| Warp | 1.19.0 | **1.20.0** (30/11) | **conflito**: o XLB 0.3.2 (e o `main` do GitHub) exige `warp-lang >=1.19,<1.20` |
| XLB | — | 0.3.2 (10/11) | backend Warp; o JAX na GPU não existe no Windows (o JAX de CPU vem junto, obrigatório) |
| PhysicsNeMo | — | 2.3.0 (21/11) | pede `torch>=2.13` (2.15 serve), `warp>=1.17`, **Python < 3.15**; sem extras não pede torchvision. O extra `cu13` pede `numpy<2.5` (temos 2.5.5): instalar sem extras |
| Python | 3.12.10 | 3.15.2 | **conflito**: PhysicsNeMo não aceita 3.15 e o pymoo 0.6.2 não tem pacote pronto (wheel) para 3.15 no Windows. **3.14.10** é a mais nova em que tudo tem wheel (conferido: torch, warp, vtk, jaxlib, numpy, scipy, matplotlib, pymoo, moocore, pillow, cffi…) |
| numpy, scipy, pymoo, cma | 2.5.5, 1.18.1, 0.6.2, 4.6.0 | iguais | já são as últimas |
| .NET / Rhino | SDK 8 / Rhino 8 | .NET 11 (10 LTS) | o Rhino 8 carrega o .NET 8: o plugin continua `net8.0` (quem manda é o Rhino). Atualizar só o SDK de compilação é opcional |
| Ladybug Tools / EnergyPlus / OpenStudio | os dos gabaritos | — | só geram os gabaritos de validação (ver pergunta 3) |

Decisões do usuário (2026-12-02): **Python 3.14.10**; **Warp 1.20 + XLB instalado sem checar a
dependência** (`--no-deps`), testado na cavidade de Ghia; se quebrar, volta ao Warp 1.19;
**gabaritos do Ladybug/EnergyPlus/OpenStudio ficam como estão** (referências fixas, não regenerar).

### 5.0 — atualizar o ambiente (etapa nova, commit próprio, antes do vento)
Downloads: Python 3.14.10 (instalador oficial do python.org, ~30 MB; hoje só existe o 3.12 na
máquina), torch 2.15.0+cu132 para cp314 (2,1 GB), Warp 1.20 e o resto (algumas centenas de MB).
1. Guardar o `.venv` atual como `.venv-torch211` (volta atrás se algo der errado; entra no
   `.gitignore`) até o novo passar em tudo.
2. `.venv` novo com o Python escolhido; torch `2.15.0+cu132` do índice do PyTorch (explícito, senão
   o pip instala o de CPU); Warp e o resto nas últimas versões.
3. Arquivo de restrições (`constraints.txt`) fixando torch, Warp e numpy: toda instalação depois
   (XLB, PhysicsNeMo) usa esse arquivo, então nada troca o torch em silêncio.
4. Aceite: `scripts/check_gpu.py`; pytest completa (243 testes, inclusive `test_cliente_cs`);
   interop Warp ↔ torch (raios, kernels do RC); refazer os benchmarks 4a, 4b e 4f5 (sala 48 × 20)
   e anotar se algo ficou mais lento. Os testes com tolerância apertada (nativo rtol 1e-9/1e-6,
   `eigh` do RC, reprodutibilidade do CMA-ES/pymoo): se um falhar por diferença numérica, investigo
   e mostro; **não afrouxo tolerância sem avisar**.
5. Atualizar `requirements-lock.txt`, `0-ambiente.md` e a linha "Máquina" do CLAUDE.md.

### Vento (5a)
- **LBM** (Lattice Boltzmann): o ar vira uma grade de cubinhos (voxels) e a GPU atualiza todos ao
  mesmo tempo; não precisa de malha ajustada à geometria, bom para cidade.
- **Razão de velocidade K** = velocidade local ÷ de referência. Com quinas vivas, K quase não
  depende da força do vento (independência de Reynolds, prática padrão em conforto de pedestre):
  simula-se **uma vez por direção** e multiplica-se pelas 8760 horas do EPW.
- Direções: setores da rosa dos ventos do EPW (rápido 4–8, padrão 8, validação 16; só os com
  frequência relevante). Gira-se a geometria, não o túnel.
- Domínio (COST 732 / AIJ, H = maior altura): 5H antes, 15H depois, 5H dos lados, 6H de altura,
  bloqueio < 3%. Entrada com perfil de camada-limite pelo terreno (o mesmo perfil do E+ do RC,
  padrão "cidade"); chão sem deslizamento; topo e lados com deslizamento livre; saída por
  extrapolação. D3Q27 + KBC; média temporal depois de ~3 passagens do ar pelo domínio.
- Voxelização: projeto + `contexto` + `entorno` viram sólido por paridade de cruzamentos de raios
  no BVH do Warp que já existe; malha aberta embaixo é fechada pelo chão. Resolução: rápido ~H/10
  (≥ 1 m), padrão ~H/20, validação ~H/40.
- Estimativa a medir: prédio de 10 m no rápido ≈ 1–2 milhões de células, segundos por direção ⇒
  ~10–40 s por variante. Lento para otimizar centenas: é a razão da 5b.

Métricas do módulo `vento` (rascunho; `depende_de = ()`):
| métrica | unidade | sentido | o que é |
|---|---|---|---|
| `velocidade_pedestre` | m/s | min | velocidade média anual a 1,5 m nas pessoas do entorno |
| `razao_velocidade` | – | min | K médio (ponderado pela frequência das direções) |
| `lawson_sentar` | % | max | % da área onde P(v > 4 m/s) < 5% (critério LDDC de Lawson) |
| `lawson_desconforto` | % | min | % da área onde P(v > 10 m/s) ≥ 5% |
| `lawson_inseguro` | % | min | % da área onde P(v > 15 m/s) > 0,025% (~2 h/ano) |
| `delta_cp` | – | max | diferença média de Cp entre aberturas a barlavento e a sotavento |
| `ventilacao_cruzada` | trocas/h | max | orifício Q = Cd·A·U·√ΔCp (Cd 0,6), média das horas ocupadas |

Campos (malha colorida, como o UTCI): velocidade, classe de Lawson, K, Cp nas fachadas. Opções em
`cena.opcoes["vento"]`: direções, terreno, altura do pedestre, fração operável das janelas e
(5b) `motor: "lbm" | "ia"`.

UTCI com vento local (`termico`): métricas **novas** `utci_conforto_local`, `utci_calor_local`,
`utci_frio_local`; as atuais não mudam. `depende_de = ("sol_luz", "vento")` e o `precisa` só pede o
vento para as `_local`. O UTCI usa vento a 10 m: a velocidade a 1,5 m é convertida pelo perfil
logarítmico; os coeficientes do polinômio passam de um por hora para um por pessoa × hora (cabe na
GPU em lote).

### IA substituta (5b) — PhysicsNeMo
- **O que aprender**: o mapa de K a 1,5 m (2D) a partir de um mapa de alturas visto de cima
  (projeto + contexto + entorno), girado para o vento vir sempre do mesmo lado. Prever o campo
  (não só o número) vale para qualquer geometria; as métricas saem do campo com o mesmo código do
  módulo físico. Cp das fachadas fica no LBM no início.
- **Modelo**: FNO ou U-Net do **PhysicsNeMo 2.3** (sem extras, com o `constraints.txt`); se ele
  não instalar ou não rodar no Windows, a mesma rede em PyTorch puro (plano B).
- **Dados**: gerador nativo (4f5) com parâmetros sorteados + blocos de contexto sorteados,
  simulados pelo LBM (nível padrão) em segundo plano e retomável; ~1000 variantes × 4 direções ≈
  uma noite. `dados/vento/` e `modelos/` no `.gitignore`.
- **No otimizador**: `opcoes.vento.motor = "ia"` faz a triagem (milissegundos por variante); no
  fim a frente de Pareto é **reavaliada pelo LBM** e é ela que vai para o resultado. Os outros
  módulos já são rápidos (sol_luz ~1 ms/variante, RC 70–200 variantes/s): sem IA.

### Subetapas (cada uma: pytest completa, decisões aqui, commit e push só dos arquivos mudados)
| sub | entrega | validação | Rhino |
|---|---|---|---|
| **5.0** | ambiente atualizado (acima) | 243 testes + benchmarks iguais ou melhores | abrir o painel e otimizar a sala no modo nativo |
| **5a1** | instalar o XLB; `modulos/vento/lbm.py` (casca fina) | cavidade com tampa móvel 2D, Re 100/400/1000 × **Ghia et al. (1982)** (`testes/referencias/vento/ghia1982.json`); Poiseuille × analítico; MLUPS na 5070 | — |
| **5a2** | `voxel.py`, `dominio.py`, simulação por direção | túnel vazio (perfil se mantém); **AIJ caso A** (prédio 2:1:1, túnel de Meng & Hibi) com a taxa de acerto da VDI 3783-9 (q ≥ 66%); Cp a barlavento de um cubo × publicado; rápido × padrão × validação | — |
| **5a3** | módulo `vento`: rosa dos ventos, métricas, níveis, campos | Lawson e frequências × conta à mão; rosa × contagem do EPW; ΔCp/vazão × orifício; benchmark | — |
| **5a4** | UTCI com vento local | K que reproduz o EPW ⇒ `_local` = UTCI atual; vento fixo × ladybug_comfort | — |
| **5a5** | protocolo (só acréscimo), aba **Vento** no painel, componente **Vento** no GH, rosa dos ventos | testes do cliente C# | `conferir_vento.py`: Rhino = Python; geometria intacta |
| **5b1** | `ia/dados.py`: conjunto de treino, retomável | treino / validação / teste com formas nunca vistas | — |
| **5b2** | `ia/modelo.py` + treino (PhysicsNeMo) | variantes não vistas: MAE de K < 0,1, R² das métricas > 0,9, Spearman > 0,9 | — |
| **5b3** | `motor: "ia"` + triagem/confirmação; chave na aba Vento e na janela de Otimização | frente IA reavaliada × frente só LBM (hipervolume); tempo | otimizar com IA no painel |

Riscos: (1) XLB nunca rodou no Windows aqui (a 5a1 testa logo; plano B: LBM D3Q27 próprio em
Warp, mesma validação); (2) chão sem rugosidade "envelhece" o perfil de entrada (a 5a2 mede);
(3) os dados do AIJ precisam ser baixados do site do AIJ (peço antes).

## 5.0 — feito (2026-12-02)
- Python 3.14.10 instalado do python.org (assinatura da Python Software Foundation conferida),
  `.venv` antigo renomeado para `.venv-torch211` (o `.gitignore` agora ignora `.venv-*/`), `.venv`
  novo: torch 2.15.0+cu132 do índice do PyTorch, depois o resto com `-c constraints.txt`. Os outros
  pacotes já estavam na última versão (numpy 2.5.5, scipy 1.18.1, pymoo 0.6.2, cma 4.6.0,
  matplotlib 3.11.2, pytest 9.2.0); mudaram só torch, Warp, setuptools e platformdirs.
  O caminho `.venv\Scripts\python.exe` que o `.rhp` usa para subir o servidor não mudou.
- `check_gpu.py`: ~24 TFLOPS FP32 (igual), Warp 1.20 compila para sm_120.
- pytest completa: **243 passam** (60 s; antes ~70 s), sem mexer em nenhuma tolerância. Os números
  de validação impressos são os mesmos (UTCI campo aberto 78,39 × LB 78,86; RC A total +2,0%,
  B +1,5%; evolução livre rms 0,49/0,45 °C).
- Benchmarks com o mesmo script nos dois ambientes (melhor de 3, depois de aquecer):

  | medição | antigo (3.12, torch 2.11, Warp 1.19) | novo (3.14, torch 2.15, Warp 1.20) |
  |---|---|---|
  | 4a geometria, 64 variantes | 5719 /s | 6232 /s |
  | 4a ganho solar | 1165 /s | 1147 /s |
  | 4a UTCI rápido / padrão | 339 / 108 /s | 337 / 109 /s |
  | 4b RC cargas + EUI, 64 / 256 | 135 / 269 /s | 134 / 273 /s |
  | 4b RC tudo, 64 / 256 | 80 / 186 /s | 81 / 189 /s |
  | 4f5 sala 48 × 20 nativa (`medir_nativo.py`) | 2,05–2,08 s | 2,00–2,07 s |
  | 4f5 aquecimento (1ª chamada num processo novo) | 9,4–16,3 s | 1,3 s |

  Tudo igual dentro de ±2% (ruído); nada ficou mais lento. O aquecimento caiu muito (não
  investigado).
- Servidor subido exatamente como o `.rhp` faz (`Comum.Subir`: `.venv\Scripts\python.exe -m
  arara.servidor --porta`, PYTHONPATH=src): respondeu `/geradores` e `/gerar` (prédio) e desligou
  por `/encerrar`. `test_cliente_cs` passa. **Não conferido com o Rhino aberto** (painel otimizando a
  sala no modo nativo): fica para a conferência da 5a5 ou quando o usuário pedir.

## 5a1 — LBM (XLB) instalado e validado (2026-12-02)
- Instalação (aprovada pelo usuário): `pip install -c constraints.txt --no-deps xlb==0.3.2` e depois as
  dependências dele (jax/jaxlib 0.12.1 de CPU, pyvista 0.49.3 + vtk 9.7.2, trimesh 5.2.2, numpy-stl,
  pydantic, ruff, nvtx), todas com `-c constraints.txt`: torch, Warp 1.20.0 e numpy não mudaram.
  O XLB pede `warp-lang<1.20` só no extra `[warp]`, então o `pip check` não acusa nada.
  **O XLB roda no Warp 1.20 e na RTX 5070 (sm_120).**
- `modulos/vento/lbm.py`: casca fina (`Simulacao`: grade, conjunto D2Q9/D3Q19/D3Q27, colisão
  BGK/KBC/Smagorinsky, contornos do XLB, força; `avancar`, `velocidade`/`densidade` como tensor do
  torch sem cópia, `ate_estacionar` que para em NaN); `modulos/vento/casos.py`: cavidade, Poiseuille,
  comparação com Ghia, medição de MLUPS.
- **Defeito do XLB achado (igual no Warp 1.19 e 1.20, então não é da escolha do 1.20):** o XLB monta
  os kernels como funções internas que capturam os parâmetros dos contornos (velocidade da tampa,
  número de cada contorno), e o Warp não põe esses valores no hash. Uma 2ª simulação com outros
  contornos no mesmo processo rodava o kernel da 1ª (campo parado), e o cache em disco entregava o
  binário de outra configuração (tampa a 0,05 rodando como 0,1, mesmo em processo novo). Tentativas que
  não bastaram: descarregar os módulos; pôr uma "assinatura" nas opções do módulo (o binário errado ia
  para o cache sob a chave certa). Proteção adotada (`lbm.py`): (1) `assinatura` = conjunto, colisão,
  precisão, força e tipo + parâmetros de cada contorno; (2) cada assinatura usa a sua pasta de cache
  de kernels (`<cache do Warp>/arara_xlb/<assinatura>`); (3) a numeração dos contornos é zerada a
  cada simulação; (4) um processo aceita várias simulações só com a mesma assinatura (forma da grade e
  ω podem mudar: não entram no kernel); outra assinatura = `OutraConfiguracao` → `rodar_isolado` (roda
  num processo novo, ~5 s de partida). Os binários do XLB no cache padrão (alguns errados) foram
  apagados. Teste: tampas 0,1 e 0,04 em processos isolados dão velocidades na razão 2,5 (±2%), e a
  2ª configuração no mesmo processo é recusada.
- Assinatura **estrita** (revisão da 5a1, no mesmo dia): a 1ª versão deixava passar em silêncio o que
  não reconhecia, e o valor das entradas de velocidade do XLB (`RegularizedBC`/`ZouHeBC`) fica num
  escalar do Warp (`wp.float32`) e na função de perfil: duas entradas com velocidades diferentes teriam
  a mesma assinatura. Agora `_valor_assinatura` percorre tudo (escalares e vetores do Warp, arrays,
  funções com o código e os valores capturados, objetos do XLB pelos atributos) e **dá erro** num tipo
  desconhecido; ignora só o que já está na assinatura (conjunto, precisão, backend) e os kernels. O
  número de cada contorno **entra** (é constante no kernel): ao tirá-lo, a cavidade (que cria a tampa
  antes das paredes: tampa = 1) rodou com o binário do teste da tampa (paredes = 1), com a mesma lista
  final — achado comparando o CUDA gerado nos dois casos. Testes: contornos reais (equilíbrio, entrada
  regularizada e Zou-He de velocidade, pressão, ordem na lista, ordem de criação) com valores iguais =
  mesma assinatura e diferentes = outra; entrada regularizada a 0,05 e 0,02 em processos isolados dá
  essa velocidade no meio do canal; a tampa em valor absoluto (0,08383 medido com o cache vazio).
- Para o servidor (5a3 em diante, um processo só): o que for **parâmetro de contorno** (velocidade de
  referência, rugosidade do terreno) muda a assinatura e daria `OutraConfiguracao` na 2ª simulação.
  Na 5a2 o perfil de entrada tem que ir como **dado em tempo de execução** (campo/array, como a máscara)
  ou o vento roda num processo trabalhador por configuração; a 5a2 confere montando duas entradas com
  z0 diferente e comparando as assinaturas.
- **Posição das paredes no XLB** (medida): a célula marcada com bounce-back "halfway" é fluido e só
  devolve as direções que viriam de fora do domínio; a parede fica **meia célula para fora** dela
  (cavidade: paredes em −0,5 e N − 0,5). Com a convenção "de livro" (parede para dentro) o erro de v
  dobrava. A tampa (EquilibriumBC) fica na linha de células do topo. Com força de corpo (Poiseuille) a
  parede efetiva fica a 0,20–0,26 célula para fora (não 0,5): a força não deve agir nas células de
  contorno. O vento não usa força de corpo; a 5a2 confere a parede de novo com o perfil de entrada.
- Tampas regularizada e Zou-He divergem (NaN) na cavidade (provavelmente os cantos da tampa, onde a
  normal é ambígua): fica a tampa de equilíbrio, a do exemplo do próprio XLB (1ª ordem na tampa).
- Validação (`testes/test_vento_lbm.py`, 10 testes, ~50 s; gabarito `testes/referencias/vento/ghia1982.json`
  = tabelas I e II de Ghia, Ghia & Shin 1982, conferidas contra duas transcrições públicas; Re 1000
  x = 0,9063 divergia entre elas, usado −0,51550 (2 de 3 fontes); Re 400 x = 0,9063 é provável erro de
  impressão do artigo e fica fora). BGK D2Q9, tampa 0,1, n = 129, erro ÷ velocidade da tampa:

  | Re | u máx | u rms | v máx | v rms | passos |
  |---|---|---|---|---|---|
  | 100 | 0,016 | 0,008 | 0,008 | 0,004 | 18 000 |
  | 400 | 0,043 | 0,020 | 0,015 | 0,008 | 42 000 |
  | 1000 | 0,068 | 0,029 | 0,032 | 0,018 | 60 000 |
  | 1000, n = 257 | 0,037 | 0,014 | 0,017 | 0,009 | 102 000 |

  O maior erro fica na camada fina sob a tampa (y 0,95–0,98) e cai à metade ao dobrar a grade
  (convergência consistente). Critérios do teste = medido + ~15%; convergência: n 257 < 0,65 × n 129
  em Re 1000. KBC dá o mesmo que BGK em Re 100. Poiseuille (FP64): curvatura −d²u/dy² = g/ν com −0,9%
  (ω 1,25) e −0,6% (ω 1,07), perfil parabólico (rms < 0,1%).
- Velocidade na RTX 5070 (caixa periódica, FP32): D3Q19 BGK ~3600 MLUPS; D3Q27 BGK/KBC/Smagorinsky
  ~2500 MLUPS (1,3 M e 10,6 M células; GPU ~1,5 e ~3,7 GB contando o que já estava em uso). 2D pequeno
  (129²) ~300 MLUPS (limitado pelo lançamento de kernels); 257² ~1070. Um túnel de 1,3 M células faz
  ~1900 passos/s: ~5 s por direção no rápido, como o plano estimava.

## 5a2 — túnel de vento, parte sem download (2026-12-02; falta o AIJ e a decisão final do chão)
Arquivos: `modulos/vento/voxel.py` (malha → células sólidas), `dominio.py` (giro, passo, margens,
bloqueio, perfil), `tunel.py` (contornos, máscaras, média no tempo), funções novas em `lbm.py`
(`limpar_periodicos`, `marcar_solido`, `iniciar_equilibrio`, `impor_dado_contorno`, `pos_passo`,
`chao_deslizante`, `chao_rugoso`) e
casos em `casos.py`. Testes: `testes/test_vento_tunel.py` (28, ~75 s).

- **Voxelização**: só faces da envoltória (fachada, vidro, cobertura, contexto, entorno); a malha é
  separada em peças (vértices soldados a 1 mm). Peça fechada ou aberta só no chão → volume, pelo
  número de enrolamento do Warp (`mesh_query_point_sign_winding_number`) com a malha **espelhada no
  chão** (fecha os prédios sem a face de baixo) e a orientação acertada pelo volume com sinal. Peça
  com borda solta acima do chão (marquise, muro de um plano, malha furada) → casca de células.
  Escolhido no lugar da paridade de raios do plano: aguenta caixas empilhadas (face duplicada),
  sobrepostas e normais invertidas — todos testados (192 células exatas; união 240; caixa girada 30°
  a ±3% do volume). Limites: malha furada vira casca (oca por dentro; o ar não entra se o furo for
  menor que a célula); chão plano na menor altura da geometria.
- **Direção**: a do EPW (de onde vem, do norte, horário); a geometria gira para o vento correr em
  +x (teste: a face voltada para a direção fica a barlavento, 0/90/180/270/45°).
- **Domínio**: 5H/15H/5H/6H; se o bloqueio passa de 3%, lados e topo crescem até 3%; passo rápido
  H/10 (≥ 1 m), padrão H/20, validação H/40; limite de 30 M células (~7,5 GB) com erro claro.
- **Paredes dos prédios pela máscara (`marcar_solido`)**: o marcador do XLB para obstáculos internos
  (no Warp) trata a camada externa do sólido como fluido e põe a parede meia célula para **dentro**
  dela: o prédio encolheria uma célula de cada lado e a 1ª camada viraria fresta sob o prédio (a
  versão JAX do XLB faz certo, acolchoando os índices). A máscara própria marca o sólido como
  BC_SOLID (o XLB nem calcula) e o fluido vizinho com bounce-back nas direções que vêm do sólido →
  parede na face do voxel. Teste: canal com força em D3Q27/FP64 com paredes da máscara (1 e 3
  camadas) dá **exatamente** o mesmo perfil que as paredes da borda (diferença 0,0).
- **Bordas periódicas**: o XLB marca como "faltando" toda direção cuja origem cai fora da grade,
  mesmo num eixo periódico; nos nós do chão, entrada e saída em y = 0 e y = fim isso virava parede
  e deixava a normal ambígua. `limpar_periodicos` desmarca (teste: borda = meio, 9 direções).
- **Perfil de entrada como dado**: o XLB guarda o valor prescrito do contorno no próprio f_1 (direção
  central dos nós da entrada) e o recupera a cada troca de buffer; o kernel só lê o número. A entrada
  é criada sempre com o mesmo valor fixo (U_TOPO) e o perfil u(z) é gravado depois
  (`impor_dado_contorno`). Teste: dois túneis com formas, terrenos e perfil × 0,5 no **mesmo
  processo** → mesma assinatura e a entrada segue cada perfil nó a nó (erro < 1e-4, 3000 passos). Com
  isso todas as direções, variantes e terrenos usam um kernel só (o servidor não cai em
  `OutraConfiguracao`). Perfil: lei de potência do EnergyPlus do terreno (a do RC), normalizada pela
  velocidade no topo do túnel, U_TOPO = 0,08 (fixa por causa da assinatura); K usa a velocidade do
  perfil a 10 m.
- **Mudanças em relação ao plano** (o XLB 0.3.2 não tem deslizamento livre; testes no 3D):
  - topo = parede móvel a U_TOPO (bounce-back com velocidade; não deixa ar entrar nem sair). O topo
    de equilíbrio (ρ = 1 fixo) virou uma saída: o fluxo caía linearmente ao longo do túnel e o ar
    saía por cima (w = +0,01);
  - lados periódicos (com bloqueio ≤ 3%, uma fileira de prédios iguais a 10H + largura);
  - saída "DoNothing": o nó da saída não recebe nada de fora e fica no estado inicial (ρ = 1, perfil
    de entrada), a 15H da geometria — funciona como saída fixa no perfil sem perturbação. Testadas
    numa grade 120 × 8 × 30 com topo fechado: extrapolação (`ExtrapolationOutflowBC`) acumula massa
    (ρ médio 15,9 em 6000 passos, só 2% do fluxo sai) e, nos nós das bordas laterais, leria fora do
    campo (y − c_y sem dar a volta); gradiente zero próprio (cópia da coluna anterior) também acumula
    (ρ 34); pressão regularizada e Zou-He divergem em < 500 passos; DoNothing: ρ 1,001 e fluxo
    saída/entrada 1,007. Se o AIJ mostrar a esteira distorcida, revisito. As linhas da entrada no
    chão e no topo (x = 0, z = 0 e z = fim) também ficam presas no perfil: na 1ª versão o canto do
    chão era parede e a 1ª camada de ar (k = 0) nunca recebia o perfil (o ar batia e voltava ali);
    no topo, a parede móvel nas pontas empurraria ar em x;
  - colisão BGK com LES de Smagorinsky (C_s 0,17 do XLB) em vez de KBC: com os contornos finais
    (saída DoNothing, topo móvel, cantos presos) o KBC **diverge em < 2000 passos** no túnel vazio,
    com Re_H = 1e5 e também 1e4, nos passos de 2 m e 1 m; a LES roda limpa (ρ médio 0,9998). Re_H =
    1e5 (ν da grade ~4e-6).
- **Defeitos achados e corrigidos no caminho**: (1) o campo começava parado e a partida brusca
  estourava na saída → `iniciar_equilibrio` começa com o perfil; (2) a 1ª versão dele regravava o
  f_1 inteiro e apagava os valores prescritos (pressão, parede móvel) — agora só nós sem contorno;
  (3) a `prepare_fields` do XLB deixa o f_1 zerado e os nós sólidos nunca são calculados → nos passos
  ímpares ρ = 0 e velocidade NaN dentro do prédio (só aparecia quando a amostra caía num passo
  ímpar); (4) Warp e torch em filas (streams) diferentes da GPU → agora a mesma
  (`_mesmo_fluxo_que_o_torch`), para operações do torch nos campos do Warp não correrem junto com um
  passo.
- **Túnel vazio** (critério fixado antes de rodar: a 5H, ±10% a 10 m e em H, ±20% a 1,5 m), H = 20 m,
  cidade, túnel estreito (8 células em y, periódico), média de 2 passagens, relativo à entrada.
  1ª versão, chão sem deslizamento (bounce-back) com a LES:

  | passo | 1,5 m a 2H | 1,5 m a 5H | 1,5 m a 10H | 10 m a 5H | H a 5H | 10 m a 10H |
  |---|---|---|---|---|---|---|
  | 2 m (rápido) | −65% | −80% | −78% | −2% | +6% | −26% |
  | 1 m (padrão) | −59% | −101% | −74% | +3% | +2% | +2% |
  | 0,5 m (validação) | −24% | −55% | −71% | +1% | +1% | +1% |

  Perto do chão o ar parava em ~2H: a LES não tem modelo de parede, e com uma célula de 0,5–2 m a
  camada limite junto ao chão não é resolvida. O usuário escolheu "parede rugosa (lei log)". Feito em
  duas partes, medindo cada uma:
  - **chão deslizante** (`lbm.chao_deslizante`, o que falta no XLB 0.3.2): a camada z = 0 vira
    "fantasma" (BC_SOLID) e, depois de cada passo, recebe nas direções que sobem as populações da
    camada 1 que descem com o mesmo (c_x, c_y) → reflexão espelhada com o chão meia célula abaixo da
    camada 1; sob os prédios a fantasma é sólida. Teste: canal com força com chão deslizante =
    metade de cima de um canal com o dobro da altura (plano de simetria), diferença 0,0 (D3Q27, FP64).
    Mesma assinatura do XLB (o gancho é torch depois do passo). Custo: ~1900 MLUPS no passo 0,5 m.
  - **atrito da lei log** por cima (`lbm.chao_rugoso`, opção `Tunel.chao = "rugoso"`): a 1ª camada de
    ar perde a tensão de parede τ = ρu*², u* = κ|U₁|/ln((z₁+z₀)/z₀), z₁ = ½ passo, pela diferença
    exata (ρ igual, quantidade de movimento −ρΔu exato: teste) e a entrada vira o perfil log com o z₀
    do terreno (Davenport/Wieringa: campo 0,03, subúrbio 0,5, cidade 1,0 m).

  | chão | passo | 1,5 m a 2H | 1,5 m a 5H | 1,5 m a 10H | 10 m a 5H | H a 5H | MLUPS |
  |---|---|---|---|---|---|---|---|
  | deslizante | 2 m | +20% | +27% | +37% | +1% | +1% | 1160 |
  | deslizante | 1 m | +4% | +6% | +18% | 0% | 0% | 1870 |
  | deslizante | 0,5 m | +2% | +3% | +1% | 0% | 0% | 1950 |
  | rugoso (lei log) | 2 m | −38% | −53% | −49% | +2% | +3% | 110 |
  | rugoso (lei log) | 1 m | −38% | −60% | −59% | +1% | +1% | 370 |

  O chão deslizante **passa o critério** nos passos de 1 e 0,5 m (no de 2 m o ar perto do chão
  acelera +27%, o perfil "achata" sem atrito). A lei log **falha** (como a conta de papel previa): ela
  tira da 1ª camada, a cada passo, uma fração (κ/ln((z₁+z₀)/z₀))² ≈ 0,33 / 0,97 (passo 2 / 1 m, z₀ 1 m)
  da sua velocidade, e numa LES sem turbulência na entrada nada traz quantidade de movimento de cima
  para repor (no ar real é o fluxo turbulento u'w' que sustenta o perfil; a viscosidade de submalha
  junto ao chão é pequena demais). Na prática o atrito só funciona com turbulência sintética na
  entrada (e uma faixa longa antes do prédio para ela se desenvolver) ou com uma força que mantenha o
  perfil (o que anula o atrito). A lenta (110–370 MLUPS) é do gancho em torch com máscara; viraria um
  kernel do Warp se ficar. **Decisão de volta ao usuário** (os números acima): o padrão do código
  ficou o chão deslizante (`chao = "liso"`), o único que passa hoje; o rugoso fica como opção.
- **Turbulência sintética na entrada** (escolha do usuário depois da tabela acima; muda o plano:
  entrada turbulenta, túnel de teste largo e médias longas). Plano e critérios fixados **antes** de
  rodar:
  - gerador de filtro digital (Xie & Castro 2008): ruído gaussiano filtrado em y e z, correlação no
    tempo exponencial com T = L_x/U(z); transformação de Lund com as tensões de Reynolds da camada
    superficial neutra (σu, σv, σw = 2,39 / 1,92 / 1,25·u*, Panofsky & Dutton 1984) e u'w' = −u*²
    (é o u'w' que traz quantidade de movimento de cima para o chão); u* o mesmo da lei log da entrada
    e do atrito (u* = κ·U_topo / ln((z_topo + z₀)/z₀)); escala integral L_x = 100·(z/30)^0,5 m (AIJ);
    em y e z, L_x(10 m)/3, no máximo ¼ da grade (o filtro tem largura 4n);
  - entra como força (diferença exata) num plano 2 células depois da entrada: Δu = U(z)·u'(t) por
    passo, ou seja, o ar que atravessa a célula leva u' (Kim, Castro & Xie 2013 usam termo-fonte no
    mesmo espírito); média zero no tempo; zerada perto do topo (parede móvel);
  - túnel de teste: 20H × 8H × 6H (y periódico; 8H ≈ 8 escalas laterais), H 20 m, cidade; passo 1 m
    (padrão) primeiro — no de 2 m (rápido) os redemoinhos teriam poucas células e o rápido pode
    ficar no chão deslizante; média de 6 passagens depois de 2 de transiente, conferida pelas duas
    metades da janela (diferença de poucos %);
  - critérios a 5H: média ±20% a 1,5 m e ±10% a 10 m e em H (os de antes); **Iu a 10 m dentro de
    ±30% do alvo** (para a turbulência não ter simplesmente morrido); max |u| bem abaixo de 0,3 e ρ
    médio ≈ 1. Se falhar a 1,5 m no passo 1 m, volto ao usuário com a tabela antes de somar qualquer
    outro mecanismo; até passar, o padrão continua o chão deslizante.
  - **gerador sozinho** (teste): variâncias 4,00 / 2,24 / 1,00 (pedido 4 / 2,25 / 1), u'w' −1,006
    (−1), correlação no tempo 0,355 no lag T (e⁻¹ = 0,368) e em y 0,456 no lag n (e^(−π/4) = 0,456);
    junto ao chão a variância continua certa (filtro cortado e renormalizado);
  - **túnel vazio turbulento** (`casos.tunel_vazio_turbulento`; relativo ao perfil log da entrada;
    entre parênteses as duas metades da janela de média; Iu = σu/U alvo, alvo a 10 m = 0,41):

    | passo | x | 1,5 m | 10 m | H (20 m) | Iu a 10 m | u'w' a 10 m ÷ alvo |
    |---|---|---|---|---|---|---|
    | 2 m (3 passagens) | 5H | −21% | +15% | +2% | 0,31 | 0,54 |
    | 1 m (8 passagens) | 0,5H | +1% | +1% | 0% | 0,11 | 0,27 |
    | 1 m | 2H | −3% | +3% | +1% | 0,27 | 0,60 |
    | 1 m | **5H** | **+1%** (0/+3) | **+13%** (+10/+15) | **0%** | **0,30** | 0,61 |
    | 1 m | 10H | +11% | +24% | +5% | 0,30 | 0,51 |

    Passo 1 m: 400 × 160 × 121 = 7,7 M células, 63 mil passos em 388 s (1260 MLUPS; os ganchos em
    torch custam ~1/3), ρ médio 1,0003, max |u| 0,12. **A 1,5 m passa** (a turbulência resolveu o
    freio: −60% → +1%), H passa, Iu a 10 m −27% (passa raspando), **10 m falha** (+13% contra ±10%) e
    o perfil segue mudando com x (a 10H, +24% a 10 m). Perfil inteiro (u médio ÷ entrada; 2ª rodada,
    mesmos números):

    | z | 0,5H | 2H | 5H | 10H |
    |---|---|---|---|---|
    | 0,5 m (1ª camada) | 0,52 | 0,42 | 0,43 | 0,49 |
    | 1,5 m | 1,01 | 0,97 | 1,01 | 1,11 |
    | 2,5 m | 1,12 | 1,22 | 1,30 | 1,43 |
    | 4,5 m | 1,06 | 1,18 | 1,34 | 1,47 |
    | 9,5 m | 1,01 | 1,04 | 1,14 | 1,26 |
    | 14,5 m | 1,00 | 1,01 | 1,05 | 1,13 |
    | 30–100 m | ±1% | ±1% | −2 a +1% | −3 a 0% |

    A vazão (∫u dz) fica igual à da entrada (±0,03%): é uma **redistribuição perto do chão**. A 1ª
    camada é freada à metade e de 2,5 a 15 m o ar acelera 20–47%; **o 1,5 m passa por acaso**, por
    estar no cruzamento entre as duas. Hipótese (não medida): o atrito fica todo na 1ª célula e quase
    nada leva essa falta para as camadas de cima (troca resolvida + submalha fraca entre as camadas 1
    e 2, o "descasamento da camada log" das LES com modelo de parede); o perfil fica íngreme junto ao
    chão e, para a vazão fechar, o ar logo acima acelera. Outra coisa vista: logo depois do plano o Iu
    a 10 m é só ~1/4 do pedido (0,11); o resto cresce até ~2H, provavelmente pelo cisalhamento
    (também não medido). Pela regra fixada, parei aqui e voltei ao usuário; o chão continua
    "liso" (deslizante) por padrão e o "rugoso" (atrito + turbulência) fica como opção.
- **Ajuste do rugoso** (escolha do usuário, 2026-12-03). Causa provável: o atrito tira u* da
  velocidade da própria 1ª camada; com ela freada a ~0,43, a tensão sai ~0,43² ≈ 0,2 da certa — a
  coluna inteira fica com atrito de menos e o ar acima acelera (realimentação). Ajuste: **velocidade
  da amostra numa camada mais alta** (Kawai & Larsson 2012, Phys. Fluids 24, 015105): u* = κ|U_s| /
  ln((z_s + z₀)/z₀) na **3ª camada de ar** (`tunel.CAMADA_AMOSTRA`, fixada antes de rodar; z_s =
  2,5 m no passo 1 m, 5 m no de 2 m), aplicada à 1ª camada. No perfil log da entrada isso dá o u*
  certo para qualquer z_s: entrada e chão ficam em equilíbrio por construção. Onde a amostra não é
  ar comum (prédio, contorno), volta para a 1ª camada. Diagnóstico: τ médio aplicado em 4H–6H ÷ u*²
  alvo, e quantas vezes o limite "não inverter" age. Critério novo (além dos de antes, inalterados):
  **a 5H, toda camada de 1,5 m até H a ±20% da entrada** (da última vez o 1,5 m passou por estar no
  cruzamento). Rodo o passo 1 m e o de 2 m; se falhar, volto ao usuário (outros mecanismos, como
  arrasto distribuído na altura da rugosidade ou mexer na LES junto ao chão, são decisões dele).
  Resultado (túnel vazio turbulento, a 5H; τ = média do aplicado em 4H–6H ÷ u*² alvo):

  | passo | amostra | τ/alvo | 0,5 m | 1,5 m | 10 m | H | Iu 10 m | camadas 1,5 m–H |
  |---|---|---|---|---|---|---|---|---|
  | 2 m (3 pass.) | 1ª camada | 0,58 | — | −21% | +15% | +2% | 0,31 | 1,01–1,23 |
  | 2 m (3 pass.) | 3ª camada | 1,32 | — | −125% | +7% | +3% | 0,40 | 0,53–1,08 |
  | 1 m (8 pass.) | 1ª camada | — | 0,43 | +1% | +13% | 0% | 0,30 | 1,01–1,34 |
  | 1 m (8 pass.) | 3ª camada | 1,32 | **−2,17** | **−77%** | +7% | +3% | 0,35 | **0,23**–1,07 |

  **Falhou.** Com a amostra mais alta, 10 m, H e a turbulência ficam bons (Iu 0,35 de 0,41, u'w'
  0,91 do alvo), mas o chão recebe atrito **demais** (τ 1,32 do alvo) e a 1ª camada **inverte**
  (média −2,2× a entrada, desde 0,5H): a direção do atrito vem da amostra (que corre para a frente)
  e o limite só segura o módulo, então a 1ª camada é empurrada para trás todo passo. Hipótese para o
  τ alto (não medida): o atrito usa a velocidade instantânea, e a média de |U_s|² com Iu ~0,6 a
  2,5 m fica ~1,3–1,6 × o |Ū_s|² da lei log (Bou-Zeid et al. 2005 filtram a amostra no tempo/espaço
  por isso). E na 1ª versão (amostra na 1ª camada) o τ medido foi 0,58 do alvo, não ~0,2 como a
  conta dizia: atrito de menos, mas menos do que o previsto. Parei e voltei ao usuário; o padrão
  continua "liso"; `CAMADA_AMOSTRA` ficou em 3 (só vale no "rugoso", que não é padrão).
- **Amostra filtrada** (escolha do usuário, 2026-12-03). Regras fixadas antes de rodar:
  - a velocidade da amostra (3ª camada) passa por um filtro exponencial no tempo, por coluna:
    Ū_s ← (1 − 1/T_f)·Ū_s + U_s/T_f, com **T_f = z_s/u*** (tempo de giro dos redemoinhos na altura
    da amostra; ~365 passos no passo 1 m e no de 2 m) — a ideia de filtrar a amostra é de Bou-Zeid,
    Meneveau & Parlange 2005 (Phys. Fluids 17, 025105; lá o filtro é no espaço) e o filtro no tempo
    é o de Yang, Park & Moin 2017 (Phys. Rev. Fluids 2, 104601); u* = κ|Ū_s|/ln((z_s+z₀)/z₀);
  - o limite passa a valer na direção: |Δu| ≤ max(U₁·ŝ, 0), ŝ = direção de Ū_s — a 1ª camada não
    pode mais ser empurrada para trás ao longo de ŝ;
  - critérios os mesmos (a 5H: 1,5 m ±20%, 10 m e H ±10%, Iu a 10 m ±30%, toda camada de 1,5 m a H
    ±20%); passo 2 m (curto) e 1 m (8 passagens). Se falhar, volto ao usuário.
  Resultado (a 5H; "limite" = fração dos nós-passos em que o limite da direção cortou o atrito):

  | passo | τ/alvo | limite | 0,5 m | 1,5 m | 2,5–4,5 m | 10 m | H | Iu 10 m |
  |---|---|---|---|---|---|---|---|---|
  | 2 m (3 pass.) | 0,89 | ~0,4 | — | −64% | — | +12% | +2% | 0,36 |
  | 1 m (8 pass.) | 0,56 | 0,75 | −0,14 | −7% | **+26 a +28%** | **+11%** | 0% | 0,33 |

  **Falhou** (10 m +11% e a faixa 1,5 m–H vai a +28%); a 10H piora (10 m +19%, 2,5–4,5 m +35%). Mesmo
  padrão das versões anteriores: a 1ª camada fica parada (média −0,14 da entrada), o limite corta o
  atrito em 3/4 dos passos, a coluna recebe ~½ do atrito certo e o ar de 2–15 m acelera. Leitura
  (hipótese, consistente com as três rodadas): o gargalo não é a fórmula da tensão, é a passagem de
  quantidade de movimento da 2ª para a 1ª camada — qualquer atrito tirado só da 1ª camada a esvazia
  antes de chegar ao valor certo. Corrigir isso pede outro mecanismo (atrito distribuído em algumas
  camadas / arrasto de rugosidade, ou viscosidade extra junto ao chão), decisão do usuário. O padrão
  continua "liso".
- **Atrito distribuído** (escolha do usuário, 2026-12-03; esquema próprio, inspirado no arrasto de
  dossel — sem citação de um trabalho que faça exatamente isto). Regras fixadas antes de rodar, sem
  ajuste depois:
  - u* da amostra filtrada na **4ª camada** (filtro T_f = z_s/u*, como antes);
  - a tensão ρu*² sai das **3 primeiras camadas de ar**, repartida como arrasto quadrático:
    Δu_k = −c·|U_k|·U_k, c = u*²/Σ|U_k|² (a camada mais rápida perde mais; a parada quase nada, e a
    direção é a da própria camada, então nada inverte); limite c·|U_k| ≤ 1, contado;
  - mesma regra nos dois passos: zona de 3 m no passo 1 m e de 6 m no de 2 m. **O 1,5 m fica dentro
    da zona** nos dois passos: lá a velocidade depende da repartição, não da lei log — por isso o
    critério da faixa inteira (toda camada de 1,5 m a H a ±20% a 5H) segue valendo, com os outros;
  - máscara de cada camada separada (só ar comum e parede; entrada, saída e topo nunca);
  - diagnóstico: τ total ÷ alvo (deve dar ~1), parte de cada camada, fração do limite.
  Se falhar, é a 4ª variante do chão rugoso: fica registrado que acabaram os ajustes na tensão de
  parede (o que resta é mexer no modelo de submalha junto ao chão, pesquisa sem prazo).
  Resultado (a 5H; parte = atrito médio de cada camada ÷ u*² alvo, camadas 1/2/3):

  | passo | τ/alvo | parte | 0,5 m | 1,5 m | 2,5 m | 10 m | H | faixa 1,5 m–H | Iu 10 m |
  |---|---|---|---|---|---|---|---|---|---|
  | 2 m (3 pass.) | 1,26 | — | — | +36% | — | +9% | 0% | 0,96–1,10 | 0,34 |
  | 1 m (8 pass.) | 1,12 | 0,24/0,31/0,63 | **1,04** | **−33%** | **0,76** | +8% | +2% | **0,67**–1,10 | 0,35 |

  **Falhou** (1,5 m −33% e a faixa cai a 0,67), e o perfil fica sem sentido físico: a 1ª camada
  corre (1,04 a 5H; 1,47 a 10H) porque leva pouco atrito e está sobre o chão deslizante, e a 2ª e a
  3ª ficam lentas porque a 3ª, a mais rápida, leva 63% do atrito. O total de atrito agora fica perto
  do certo (1,12), o limite nunca agiu e o 10 m passa — mas a repartição desarruma o perfil dentro
  da zona. O cálculo fica mais lento (800 MLUPS no passo 1 m; 612 s).
  **Fim da linha do chão rugoso por ajustes na tensão de parede** (4 variantes: amostra na 1ª camada,
  na 3ª, filtrada, distribuída). O que resta é mexer no modelo de submalha junto ao chão (pesquisa,
  sem prazo). Recomendação: seguir para o AIJ caso A com o chão deslizante, que passa no túnel vazio
  nos passos 1 m e 0,5 m. Obs.: o AIJ usa o perfil medido no túnel dele (não o "cidade" com
  z₀ = 1 m), então o chão escolhido terá de ser conferido de novo com aquela entrada. O código do
  rugoso fica (opção `chao = "rugoso"`, distribuído por padrão; `distribuido=False` volta à amostra
  filtrada).
- **AIJ caso A** (prédio isolado b × b × 2b, Meng & Hibi 1998; gabarito em `testes/referencias/aij/`,
  baixado pelo usuário em 2026-12-03). Regras fixadas **antes** de rodar contra os resultados:
  - configuração: b = 10 m (H = 20 m), nível padrão (passo 1 m = b/10), direção 270° (vento de oeste,
    sem giro), margens do `montar_tunel`; **chão deslizante + turbulência sintética** com o perfil da
    aba Inflow (é a condição de contorno do experimento, que tem Iu ≈ 0,18–0,24). Rápido (b = 5
    células: os pontos a 0,125b ficam a 0,6 célula do chão) e validação (~80 M células, acima do
    limite de 30 M) ficam fora; vão como limites;
  - entrada: U(z) da tabela, constante acima de 7,5b; σu, σv, σw da tabela (proporcionais a U);
    u'w' (a tabela não traz) = −u*² com u* da lei log ajustada aos pontos z ≤ b (u* = 0,035·U_H),
    constante até 2b e caindo linear a zero em 7,5b; escala integral (a tabela não traz): a do AIJ
    para cargas, L_x = 100·(z/30)^0,5 m com z em escala real (b = 10 m) — **suposição**;
  - normalização: velocidades ÷ U_H, U_H = velocidade da entrada em z = H (no túnel 4,491 m/s);
  - **etapa A** (túnel sem o prédio, mesmo domínio): no lugar do prédio, U(z) a ±10% da tabela para
    0,125b ≤ z ≤ 3,5b e σu a ±30% para z ≤ 2b. Permitida **uma** recalibração do ganho da força (só
    com a aba Inflow, nunca com os resultados), depois congelado. Se falhar, paro antes do prédio;
  - **etapa B** (uma rodada com o prédio): campo médio no tempo, interpolação trilinear nos 186
    pontos (verificado antes que todos caem em ar); y espelhado (V → −V) onde há os dois lados;
    convergência pelas duas metades da janela; taxa de acerto q (fração dos pontos com
    |P − O| ≤ 0,25·|O| ou |P − O| ≤ 0,08, normalizados) para U, V e W, e por região (frente,
    telhado, lados, esteira) e a 0,125b em separado. D = 0,25 e W = 0,08 vêm de um resumo
    secundário da VDI 3783-9 (exemplo da Dlubal), e o limiar q ≥ 66% é de memória, **não
    confirmado** no texto da norma: o resultado é um indicador, não um veredito da VDI. Nada é
    ajustado depois de ver os resultados.
  - **etapa A, resultado** (`scripts/validar_vento_aij.py vazio`; 413 × 213 × 121 = 10,6 M células,
    ~62 mil passos em 7 min, 1560 MLUPS; erro relativo à aba Inflow no centro do prédio):

    | z/b | 0,0625 | 0,125 | 0,25 | 0,5 | 1 | 2 | 3,125 | 5 |
    |---|---|---|---|---|---|---|---|---|
    | U, ganho 1 | +18% | **+12%** | +7% | +4% | +2% | −1% | 0% | 0% |
    | σu, ganho 1 | −11% | −11% | −11% | −12% | −17% | −23% | −31% | −40% |
    | U, ganho 1,19 | +21% | **+15%** | +9% | +6% | +2% | −1% | 0% | 0% |
    | σu, ganho 1,19 | +3% | +2% | +1% | −1% | −6% | −10% | −18% | −28% |

    A única recalibração permitida (ganho = 1/0,84 pela média de σu até 2b) deixou σu a ±10% até
    2b, mas **U a 0,125b falha** (+12% → +15%; limite ±10%): sem atrito no chão, o ar junto dele
    acelera ao longo dos 10b até o prédio, e mais turbulência mistura mais (piora). Acima de b o
    perfil fica a ±2%. Pela regra, **parei antes da rodada com o prédio** e voltei ao usuário; o
    ganho fica congelado em 1,19.
  - **etapa B** (rodada a pedido do usuário mesmo com a etapa A falhando a 0,125b; ganho 1,19
    congelado; `scripts/validar_vento_aij.py predio 1.19`; 7 min; saída em `resultados/vento/`).
    Taxa de acerto q (D = 0,25, W = 0,08, velocidades ÷ U_H):

    | conjunto | U | V | W | q_U nas duas metades |
    |---|---|---|---|---|
    | corte vertical (66) | 73% | 100% | 76% | 70 / 73% |
    | pedestre z = 0,125b (60) | 68% | 92% | 92% | 63 / 73% |
    | z = 1,25b (60) | 80% | 88% | 98% | 77 / 80% |
    | **todos (186)** | **74%** | **94%** | **88%** | |

    Por região (q de U): frente 100% / 62% (0,125b) / 100% (1,25b); telhado 88%; lados 90%;
    **esteira 56–69%**, com o vento simulado em média 0,09–0,10 U_H mais lento que o medido (a esteira
    se recupera devagar demais; piores pontos logo atrás do prédio, x = 0,75–1,25b, perto do chão e
    na altura do telhado). Acima do limiar de 66% (não confirmado) no total e nos dois cortes
    horizontais, mas o pedestre fica no limite (as metades da janela dão 63% e 73%: a média de 6
    passagens ainda flutua ±5 pontos ali; maior diferença entre metades 0,17 U_H, na esteira). Leitura:
    o túnel acerta o desvio do vento pelo prédio (frente, lados, telhado) e erra a recuperação da
    esteira — compatível com o chão sem atrito e a resolução de b/10, mas não testado. Indicador, não
    veredito da VDI.
- **Cubo** (sanidade, não validação; H 10 m, rápido, 213 × 113 × 60 = 1,4 M células): 1000 células
  sólidas, bloqueio 1,5%, roda sem NaN (medido com o chão antigo, sem deslizamento: ~2150 MLUPS). As
  velocidades perto do chão ainda não foram comparadas com nada publicado (isso é o Cp e o AIJ).
- Falta para fechar a 5a2: decisão final do chão (deslizante × turbulência sintética); dados do AIJ caso A (download com permissão) e a taxa de
  acerto da VDI 3783-9; Cp a barlavento de um cubo contra valor publicado; rápido × padrão × validação.

## 5a2 — pesquisa: como se faz CFD de vento urbano (2026-12-05)
Relatório completo com ~330 fontes e etiquetas de verificação: página "CFD de vento urbano"
(claude.ai/artifact/N48oUGJ45qgZfZ8gW7cYh8). Síntese do que muda para o projeto:
- **A nota do AIJ estava inflada.** Com o protocolo de Gousseau, Blocken & van Heijst 2013 (Comput. Fluids
  79, 120; W = 0,03·U_H, V só nos planos horizontais, W só no corte vertical) a rodada atual dá **U 67% /
  V 52% / W 35%** (antes 74/94/88 com W = 0,08 em todos os pontos). A LES deles em b/20 faz 84–91 / 67–88 /
  50–73%, e até a LES **sem turbulência na entrada** (84/88/50) vence a nossa. VDI 3783-9 (via relatório do
  PALM): q > 66% por componente, D = 0,25, W = 0,06–0,07 para prédio isolado (0,08 é o caso de cidade),
  normalizado por uma velocidade a montante e acima do telhado; o texto da norma não foi lido.
- **Chão deslizante** = camada limite interna por descasamento de rugosidade (Blocken, Carmeliet &
  Stathopoulos 2007, JWEIA: +15% em 200 m). Nenhum software documentado usa chão sem atrito.
- **As 4 variantes de atrito** batem em problemas conhecidos: amostra instantânea → descasamento da camada
  log (Yang, Park & Moin 2017, PRF 2, 104601); a tensão tirada como força só da 1ª camada sobre chão
  espelhado não sobe. O modelo LBM validado para chão rugoso é o **iMEM** (Asmuth et al. 2021, Phys.
  Fluids 33, 105111; Korb et al. 2026, WES 11, 2567): a tensão entra pela velocidade de deslizamento de um
  bounce-back de parede móvel, amostra no 2º nó filtrada no tempo, direção pela média do 1º nó. Causas
  comuns: o topo móvel não repõe ρu*²; C_s alto; turbulência junto ao chão ainda não desenvolvida.
- **C_s do XLB**: o `SmagorinskyLESBGK` usa 36·C_s² onde a forma padrão (Hou et al. 1996) usa 18√2·C_s²;
  o C_s 0,17 equivale a ~0,20 (+41% de ν_t; conta conferida no código instalado). LES do caso A: C_s 0,1
  foi a melhor de Gousseau; 0,15 derrubou q_k de 0,65 para 0,34.
- **Resolução**: b/10 é o piso do AIJ (feito para RANS); LBM-LES do caso A só validado em b/16 e b/32
  (Han, Ooka & Kikumoto 2020, JWEIA 104277; só resumo). Nenhum caso A publicado em b/10.
- **KBC e saídas**: contornos inconsistentes, não a colisão; códigos de produção (ProLB, LB-LES aninhado,
  LatticeUrbanWind) põem **esponja antes da saída**. Turbulência sintética perde até 50% antes do prédio
  (Lamberti et al. 2018): calibrar v'v' e w'w' na posição do prédio no túnel vazio.
- **XLB 0.3.2** (última versão): sem chão deslizante, modelo de parede, esponja, C_s ajustável ou
  viscosidade por célula; refinamento só no backend Neon (só Linux). FP32FP16 existe, mas com 2 buffers e
  máscara de 27 B/célula o AIJ em b/20 (85 M células) pediria ~11,6 GB. Velocidade não é o gargalo: os
  ~2500 MLUPS já estão em ~80% do teto da RTX 5070 em D3Q27 FP32.
- **Opções de reescrita** (detalhes na página): A. consertos em volta do XLB (b/10 no máximo);
  **B. núcleo LBM próprio em Warp** (um buffer em 16 bits, contornos no kernel, iMEM, esponja, C_s 0,10 na
  forma padrão; AIJ em b/20 cabe em ~6 GB) — recomendada, em 4 marcos com parada; C. outro código (Linux/
  copyleft, não recomendado); D. RANS OpenFOAM (CPU, fora do laço; só referência). **Aguardando a escolha
  do usuário** e a aprovação dos critérios extras (protocolo de Gousseau e piso da VDI com W = 0,06).

## 5a2 — opção B escolhida: núcleo LBM próprio em Warp (2026-12-07)
O usuário escolheu a opção B e aprovou os critérios extras. Plano, constantes e critérios **fixados antes de
rodar** (nada é ajustado depois de ver o AIJ; o que não tem fonte está marcado como [sem fonte]).

**Núcleo** (`src/arara/modulos/vento/nucleo.py`, sem o XLB): D3Q27, um buffer só (padrão AA:
passo par lê e escreve na própria célula com as direções trocadas, passo ímpar lê dos vizinhos e escreve
nos vizinhos; cada posição é lida e escrita pela mesma thread, sem corrida), armazenamento f − w em
32 bits ou 16 bits, BGK + Smagorinsky na forma padrão (Hou et al. 1996):
τ = ½(τ0 + √(τ0² + 18√2·C_s²·|Π_neq|/ρ)), **C_s = 0,10** (Gousseau 2013). Força pela diferença exata
(Kupershtokh). Prédios por máscara com bounce-back no meio do caminho. Camada 0 = chão fantasma (mesma
grade do `dominio.py`, o `aij.py` não muda). Contornos no próprio kernel:
- chão e topo: parede (com velocidade, bounce-back de Ladd) ou **tensão imposta** pela velocidade de
  deslizamento da parede móvel, u_w = 3(F − τ)/ρ (F = fluxo de quantidade de movimento que chega à parede
  pelos 9 elos; τ = 0 é chão deslizante exato);
- chão **log (iMEM)** (Asmuth 2021, Korb 2026): u* = κ|Ū_s|/ln(z_s/z0), amostra na camada 2
  (z_s = 1,5 célula), filtro exponencial no tempo T = z_s/(κu*) (Yang, Park & Moin 2017), direção pela
  média filtrada da camada 1; κ = 0,41;
- topo do túnel: tensão = −ρ⟨u'w'⟩ do perfil de entrada no topo (0 no AIJ, ρu*² nos perfis log);
- entrada: velocidade dada (Zou–He na densidade, equilíbrio na saída do passo); saída: ρ = 1;
- **esponja** antes da saída: ν_s = ν_max·((x − x_s)/L)², L = 3H, ν_max = 1/6 (τ até ~1) [sem fonte;
  os códigos de produção usam esponja, mas não publicam o perfil];
- turbulência de entrada: plano sintético somado por força numa zona gaussiana (x_c, σ) perto da entrada
  (marco 3), uma calibração só dos ganhos de v'v' e w'w' na posição do prédio no túnel vazio.

**Critérios de aceite** (todos fixados agora):
- Marco 1 (núcleo): repouso fica em repouso (|u| < 1e-7); Poiseuille periódico com força, curvatura
  ±1,5% e resíduo do ajuste < 1e-3 (os mesmos de hoje); chão deslizante = metade de um canal com o dobro
  da altura (±2%); Couette por tensão no topo, inclinação τ/(ρν) ±1%; fluxo de quantidade de movimento
  exato (ganho por passo = (τ_topo − τ_chão)·A, ±1e-3); paredes por máscara = paredes do domínio
  (diferença < 1e-6); cavidade de Ghia Re 100/400/1000 com os mesmos `CRITERIOS` e convergência em
  n = 257; túnel laminar com entrada e saída (u = U ±1%, ρ = 1 ± 1e-3, fluxo saída/entrada = 1 ± 1e-3);
  Poiseuille em 16 bits com curvatura ±3% (g = 3e-5, u_máx ≈ 0,04; 16 bits guardam (f − w)·2¹⁵ para
  fugir dos subnormais, como o FP16S do FluidX3D); túnel laminar com chão e topo deslizantes (tensão 0);
  Ghia e Poiseuille com C_s = 0; MLUPS e memória por célula medidos.
- Marco 2 (túnel vazio com a entrada do AIJ, chão log): na posição do prédio, U ±10% da entrada de 0,125b
  a 3,5b; σu ±30% até 2b; ρ = 1 ± 1e-3. O perfil de cidade (z0 = 1 m) é avaliado à parte.
- Marco 4 (AIJ caso A, b/10 em 32 bits e b/20 em 16 bits): vencer o estado atual no protocolo antigo
  (U 74 / V 94 / W 88% no total; U 68% a 0,125b; esteira 56–69%); no protocolo de Gousseau vencer
  67/52/35% (meta q_U ≥ 0,85) e recolamento X_w/b entre 1,4 e 1,9; piso da VDI q ≥ 66% por componente
  com D = 0,25 e W = 0,06 (normalizado por U_H). 16 × 32 bits em b/10: diferença ≤ 3 pontos.

### Marco 1 — resultado (2026-12-07; `testes/test_vento_nucleo.py`, `scripts/medir_vento_nucleo.py`)
11 de 13 testes passam; 2 critérios pré-registrados **falham** e estão abertos para decisão do usuário.
- Passam: repouso; Poiseuille 32 bits (curvatura −0,01%, resíduo 7e-7); máscara = domínio; chão
  deslizante = meio canal (±2%); Couette por tensão (±1%); fluxo de quantidade de movimento exato (±1e-3)
  e massa (1e-6); túnel laminar com entrada e saída; memória 109 B/célula (32 bits) e 55 B (16 bits).
- Ghia (n 129, máx. |Δ|/tampa): Re 100 u 0,005 / v 0,006; Re 400 u 0,008 / v 0,007; Re 1000 u 0,012 /
  v 0,009 — 4 a 9 vezes abaixo dos limites do XLB (0,02 / 0,05 / 0,08).
- **Falha 1, convergência em n 257 (Re 1000)**: u cai à metade (0,0122 → 0,0054), mas v_max fica em 0,0093
  e v_rms cai só 23% (0,0060 → 0,0046; o critério pede < 0,65×). Com 800 k e 1,6 M passos o resultado é o
  mesmo, então está convergido no tempo. Autoconvergência por estação: em 12 das 15 estações de v o erro
  cai 5–8× com n 257; nas 4 junto à parede de jusante (x 0,945–0,969, o pico de v) a grade fina se afasta
  de Ghia (n 129: −0,002 a +0,002; n 257: −0,008 a −0,009; extrapolação de Richardson ≈ −0,012). Sem uma
  referência espectral (Botella & Peyret 1998) não dá para dizer se o erro ali é da tabela (Ghia tem
  poucos nós nessa camada) ou do núcleo.
- **Falha 2, Poiseuille em 16 bits**: curvatura −12% (critério ±3%). Não é defeito de arredondamento (o
  Warp arredonda para o par mais próximo, como o FluidX3D) nem de subnormais (escala 2¹⁵). O erro cresce com
  H²/ν em τ = 0,8 (H 8: −1%; 16: −3%; 32: −11%; 64: −37%), mas em τ = 0,53 fica em 0,2–4% (sem ordem: H 16
  −4%, H 64 −0,3%). O crescimento com o raio confere com Lehmann et al. 2022 (arXiv 2112.08926, Fig. 4–5;
  lá o FP16C, 1|4|11 bits com conversão própria, é "quase sempre superior" ao FP16S); a dependência com τ
  não está explicada (lá o erro mínimo fica perto de τ = 1, aqui τ = 0,53 é melhor que 0,8). Conferências
  extras: Couette por parede móvel em 16 bits (H 32, τ 0,8) erra −2,3% (32 bits: −0,003%); o fluxo de
  quantidade de movimento em 16 bits fica 2–4e-4 abaixo do exato (32 bits: 3e-6). Ou seja, os 16 bits
  perdem parte dos incrementos pequenos por passo, que é o que a tensão do chão (marco 2) e a força da
  turbulência (marco 3) somam. **Fixado agora, antes do marco 2:** o portão do túnel vazio e a calibração
  dos ganhos rodam no mesmo armazenamento da rodada final em b/20.
- Velocidade (8,2 M células, RTX 5070): 32 bits 2090 MLUPS (BGK), 2070 (Smagorinsky), 1940 (túnel); 16 bits
  2045 / 2020 / 1870. O kernel está limitado por conta, não por memória (os 16 bits não aceleram); o XLB
  fazia ~2500. AIJ em b/20 (85 M células): 8,6 GiB em 32 bits, 4,4 GiB em 16 bits só para o LBM.

### Marco 1 — FP16C (2026-12-07, escolha do usuário: testar o FP16C)
Implementado como `armazenamento="fp16c"` (1|4|11 bits, viés 15, faixa ±2; ida e volta confere: erro ≤
meia unidade do último bit nos normais, ≤ 2⁻²⁶ nos subnormais). O mesmo critério pré-registrado (±3%) foi
aplicado sem mudança:
- Poiseuille H 32, τ 0,8, g 3e-5: **−5,6%, falha** (FP16S −12%). O bit a mais corta o erro à metade,
  o que confirma o limite de arredondamento. Varredura: H 16/32/64 em τ 0,8 → −1,3 / −5,0 / −21%
  (FP16S −2,9 / −11 / −37%); em τ 0,53, o regime do vento → −2,1 / −2,1 / +0,2% (FP16S −4,4 / +0,4 / −0,3%).
- Couette por parede móvel: −1,1% (FP16S −2,3%). Fluxo de quantidade de movimento partindo do repouso:
  +1,4e-3 / −1,7e-3 (**pior** que o FP16S, 2–4e-4): perto de zero o FP16C tem passo absoluto 2⁻²⁵ ≈ 3e-8,
  enquanto o FP16S, escalado por 2¹⁵, desce a ~6e-14.
- Velocidade: ~1640 MLUPS (FP16S ~2000; a conversão própria custa conta inteira, e o kernel já é limitado
  por conta). Memória igual: 55 B/célula.

### Decisão: só 32 bits (2026-12-07, escolha do usuário)
Os dois formatos de 16 bits foram retirados do núcleo e dos testes (os resultados acima ficam como
registro; o código de 16 bits não foi commitado). Efeitos nos critérios do marco 4,
anotados antes de rodar: saem "b/20 em 16 bits" e "16 × 32 bits em b/10 ≤ 3 pontos". Em 32 bits o AIJ em
b/20 com o domínio atual (85 M células) pede 8,6 GiB só do LBM (109 B/célula) mais as médias, e não cabe
nos 12 GB. No marco 4, o usuário escolhe entre domínio menor em b/20 e o domínio atual em b/16
(o mínimo validado para LBM, Han et al. 2020); os critérios de acerto do marco 4 não mudam.
Estado do marco 1 em 32 bits: 11 de 12 testes passam; segue aberta a convergência de v em Ghia (acima).

### Convergência da cavidade contra Botella & Peyret 1998 (critério fixado antes de rodar)
O usuário escolheu trocar a referência do teste de convergência (não os limites absolutos contra Ghia).
Botella & Peyret 1998 (Comput. Fluids 27, 421; método espectral, Re 1000) tabelam u na vertical central e
v na horizontal central. Critério: o mesmo de antes (n 257 < 0,65 × n 129 em u_máx, u_rms, v_máx e v_rms,
Re 1000), agora contra a tabela deles nas estações deles. Os valores entram em `testes/referencias/vento/`
só se duas fontes independentes concordarem; se não houver, o teste fica como está e isso é registrado.
- Fontes (`testes/referencias/vento/botella1998.json`; o artigo pago não foi lido): u por duas transcrições
  iguais nos 7 dígitos (CSV do repositório IncompressibleCFD, que cita as tabelas 9 e 10; Povitsky 2020,
  arXiv 1807.04896, tabela A-1); v pelo mesmo CSV e pelo benchmark de Papadopoulos (acenumerics, Re 1000,
  coluna y = 0,5; ψ mínimo −0,118936603, o mesmo de Botella), também iguais nos 7 dígitos. Tampa em +x.
- **Resultado: passa.** Núcleo × Botella, n 129 → 257: u_máx 0,0153 → 0,0078; u_rms 0,0078 → 0,0041;
  v_máx 0,0208 → 0,0102; v_rms 0,0128 → 0,0064 (razão ≈ 0,5 em tudo). Em n 129 o erro contra Botella é
  maior que contra Ghia (v_máx 0,021 × 0,009): perto da parede de jusante, Ghia e o núcleo em n 129
  erravam para o mesmo lado, e a grade fina se afastava de Ghia **na direção** da solução espectral.
  A razão 0,5 (e não 0,25) é compatível com um erro que não cai com a grade, como o de compressibilidade
  com a tampa fixa em 0,1 [hipótese, não testada].
- **Marco 1 fechado** (só 32 bits): 12 de 12 testes do núcleo passam.

### Marco 2 — escopo e testes (fixados antes de rodar, 2026-12-07)
**Ordem:** o portão do túnel vazio (U ±10% de 0,125b a 3,5b; σu ±30% até 2b; ρ) passa para o fim do
marco 3. Sem turbulência na entrada o escoamento junto ao chão fica quase laminar: o Smagorinsky com
C_s 0,10 em b/10 dá ν_t ≈ 0,016·u*·Δ a 1,5 célula, ~40× menos que o κu*z que a camada log precisa. Assim,
o portão mediria a falta da turbulência, não o chão. Os critérios do portão não mudam.

O marco 2 implementa e testa, contra o balanço exato, as peças do chão e do domínio:
- **Chão log (iMEM):** u* = κ|Ū_s|/ln(z_s/z0), com amostra na camada 2 (z_s = 1,5 célula) e direção dada
  pela média filtrada da camada 1. Filtro exponencial atualizado a cada par de passos, com
  ε = 2/T_f e T_f = z_s/(κ·u*_ref) em passos, onde u*_ref é o da entrada. Se a camada 2 for sólida
  (beiral), a amostra passa para a camada 1, com z_s = 0,5. Colunas com a camada 1 sólida ficam sem tensão.
  - Teste: canal periódico com tensão τ no topo, em regime permanente. A tensão média do chão deve dar
    τ (±1%). O |U| filtrado na camada 2 deve dar (√τ/κ)·ln(1,5/z0) (±1%). A direção deve ficar paralela
    a τ (±1°), com τ na diagonal.
  - Teste: num beiral, a tensão da coluna sai da camada 1 (±1%).
- **Esponja:** ν_s(x) = ν_max·((x − x_s)/L)², para ν_max = 1/6.
  - Teste: o τ0 por coluna confere com a fórmula.
  - Teste: o túnel laminar uniforme com esponja continua uniforme (u = U ±1%).
- **Topo com tensão:** já coberto pelo Couette do marco 1. No AIJ, τ_topo = 0, porque o u'w' da entrada
  zera acima de 7,5b e o topo fica em 12b.
- **z0 do AIJ:** sai do mesmo ajuste log (z ≤ b) que dá o u* da entrada, ln z0 = −a/b do ajuste. Não é
  calibrado.

### Marco 2 — resultado (2026-12-07)
16 de 16 testes do núcleo passam (`testes/test_vento_nucleo.py`, ~60 s): chão log equilibrado com a
tensão do topo (±1%; amostra na lei log ±1%; direção < 1°), beiral usando a camada 1, perfil da esponja e
esponja sem perturbar o escoamento uniforme.
- Ajuste de teste, não de critério: o canal com chão log, partindo do repouso, leva ~600 mil passos para
  acelerar (tempo de relaxação H·U_s/2τ ≈ 1e5 passos; medido sem oscilar, 0,5% → 99% em 600 k). O teste
  parte do perfil permanente (lei log + parte linear) e roda 300 mil passos (~3 tempos de relaxação).
  Para isso, `iniciar` aceita um perfil u(z).
- z0 do AIJ pelo ajuste log da entrada (6 pontos com z ≤ b): z0/b = 5,3e-5, u*/U_H = 0,035. Em células:
  0,0005 (b/10), 0,0008 (b/16), 0,0011 (b/20). O chão do túnel do AIJ é quase liso, e o perfil
  rugoso da entrada vem de montante. Sem calibração; vale o que foi fixado.
- O túnel vazio com a entrada do AIJ roda no marco 3, como fixado acima.

### Marco 3 — plano e constantes (fixados antes de rodar, 2026-12-07)
- **Gerador:** o mesmo de `entrada.py`. É o filtro digital de Xie & Castro 2008 com a transformação de
  Lund, e o alvo (σu, σv, σw, u'w' e T) vem da tabela do AIJ. Ele é atualizado a cada par de passos;
  por isso a escala T entra em pares, T/2.
- **Zona de força** (ideia de fonte volumétrica: Schmidt & Breuer 2017): Δu(x, y, z) = G(x)·d(y, z) a
  cada passo, com d = ganho·U(z)·u'(t) e G gaussiana normalizada, Σ_x G = 1. Uma parcela que atravessa a
  zona ganha ≈ u', como no plano único antigo. Constantes: σ = 2 células e centro x_c = 8 células
  (4σ depois da entrada) [sem fonte]. A velocidade devolvida soma Δu/2 também na zona.
- **Túnel do AIJ no núcleo novo:**
  - grade: mesmo domínio do `dominio.py` ("padrao" = b/10, b = 10 m), mesmo Re_H = 1e5, C_s 0,10;
  - entrada com U(z) da tabela; chão log com z0 e u* do ajuste; topo com tensão 0;
  - esponja: L = 3H antes da saída.
- **Calibração (uma só):** a 1ª rodada do túnel vazio usa ganhos 1. Os ganhos de v'v' e w'w' viram
  1/r_k, onde r_k é a média de σ_k(medido)/σ_k(alvo) entre 0,125b e 2b na posição do prédio. O ganho de
  u fica em 1. A 2ª rodada, com esses ganhos, é a do portão (U ±10% de 0,125b a 3,5b; σu ±30% até 2b;
  ρ = 1 ± 1e-3). Não há 3ª rodada.
- **Testes:**
  - G soma 1, centrada em x_c;
  - impulso exato: com d constante, num domínio periódico, a quantidade de movimento cresce
    d·(células de ar no plano y–z) por passo (±1e-3). Correção da expectativa (não do critério): depois
    de n passos o esperado é (n + ½)·d·A, porque a velocidade física soma Δu/2. A 1ª rodada deu
    exatamente esse meio passo a mais (+2,5e-3 em n = 200).

### Marco 3 — resultado: o portão falhou (2026-12-07)
Implementado: a zona de força gaussiana no núcleo (testes de soma 1 e de impulso exato passam; 18/18
testes do núcleo); `tunel_warp.py` (túnel do AIJ no núcleo novo; 10,6 M células, ~1780 MLUPS com o
gerador em torch); `scripts/validar_vento_nucleo_aij.py` (calibração e portão).
- **Calibração (única):** σu/σv/σw medido/alvo entre 0,125b e 2b = 1,057 / 0,990 / 1,052. Ganhos novos:
  u 1, v 1,010, w 0,951.
- **Portão** (com esses ganhos, 62 k passos, 370 s): **falha nos três critérios.** U desvia até 55%
  (0,0625b 0,66; 0,125b 1,14; 0,25b 1,55; 0,5b 0,75; de 1b para cima ±2%). σu até 38% (junto ao chão
  1,2–1,4×; de 1,5b a 6b 0,73–0,89×). |ρ − 1| até 6,8%. Resultado em `resultados/vento/` (fora do git).

**Diagnóstico depois do portão** (nada foi ajustado):
- Sem a turbulência o perfil médio fica liso. Com turbulência e chão deslizante, também liso no prédio.
  O serrilhado junto ao chão só aparece com turbulência e chão log juntos.
- O balanço de tensões no prédio não é de camada log: a tensão resolvida −⟨u'w'⟩ vale 5 a 16× u*² até
  a camada 10 (correlação u–w perto de 1), e a tensão total não fica constante.
- ρ: sem turbulência, |ρ − 1| fica em 2% perto da entrada, no alto (x ≈ 22, camada ≈ 89). Com
  turbulência, o máximo (5–7%) fica sempre na camada 117 (o topo é a 120), no meio do túnel. Com o topo
  trocado por parede móvel (só diagnóstico) fica pior (8–11%), então não é a fórmula do topo deslizante.
- Espectro de ρ no tempo: junto ao topo, 1,3–1,7% rms em períodos de **5 e 32 passos**; no meio do
  domínio, 0,1%. O 1º modo acústico vertical (416 passos) não aparece. Leitura: instabilidade numérica
  de alta frequência presa às fronteiras. São os modos "fantasma" (não hidrodinâmicos) do BGK com
  τ0 = 0,50003, que quase não se amortecem; o Smagorinsky só atua na deformação e não os filtra. O
  serrilhado junto ao chão pode ter a mesma causa [hipótese, não testada].
- O que a literatura usa nesse regime: colisão regularizada (Latt & Chopard 2006), regularizada
  recursiva/híbrida (Malaspinas 2015; Jacob et al. 2018, a do ProLB), cumulantes (Geier et al. 2015) ou
  entrópica (KBC; a do XLB gerava picos na saída aqui). **Decisão do usuário pendente** (troca a colisão
  fixada no plano B). Depois de qualquer troca: refazer os testes do marco 1 e a calibração única, com
  o motivo registrado (mudança numérica depois do portão, não ajuste de nota).

### Colisão regularizada recursiva (escolha do usuário, 2026-12-07; fixado antes de rodar)
- **Reprodução pequena** (48×48×40, x/y periódicos, chão e topo deslizantes, U = 0,06, ν = 1e-5,
  C_s 0,10): ruído injetado por 200 passos e depois desligado. Sem fonte, o rms das flutuações **cresce**
  de 0,0032 (1,2 k passos) a 0,020 (6,2 k), e |ρ − 1| chega a 5%. Com ν = 1e-3 tudo decai. Instabilidade
  do BGK, confirmada.
- **Colisão:** regularizada recursiva até a 3ª ordem (Malaspinas 2015; Coreixas et al. 2017 para o
  D3Q27; a mesma ordem do HRR de Jacob et al. 2018).
  - f* = f_eq + (1 − 1/τ)·f1 + [f_eq(u + Δu) − f_eq(u)].
  - f1_i = w_i·[(9/2)·H2_i : a1⁽²⁾ + (27/2)·Σ_{a≠b} H_{aab,i}·a1_{aab} + 27·H_{xyz,i}·a1_{xyz}].
  - a1⁽²⁾ = Π_neq.
  - a1_{abc} = u_a·a1_{bc} + u_b·a1_{ac} + u_c·a1_{ab}.
  - O equilíbrio ganha os mesmos termos de 3ª ordem: a_eq,abc = ρ·u_a·u_b·u_c.
  - Os 7 polinômios de 3ª ordem são os que o D3Q27 suporta (xxy, xxz, xyy, yyz, xzz, yzz, xyz); H_aaa
    fica de fora. O τ do Smagorinsky (forma padrão, C_s 0,10) não muda.
- **Critérios:**
  - Teste novo: no caso acima, com ν = 1e-5, o rms das flutuações em 6,2 k passos ≤ o de 1,2 k, e
    |ρ − 1| < 1e-2.
  - Todos os testes anteriores do núcleo, sem mudar nenhum limite.
  - Depois, a calibração única e o portão do marco 3 são refeitos. Motivo: mudança numérica depois do
    portão, não ajuste de nota.
- **Resultado (2026-12-07): o critério falha.**
  - Teste novo: passa. O ruído decai e |ρ − 1| fica < 1e-2.
  - 18 de 19 testes do núcleo passam. Falha a cavidade Re 1000 em n 129 contra Ghia:
    | | resultado | limite |
    |---|---|---|
    | u_máx | 0,074 | 0,080 |
    | u_rms | 0,038 | 0,034 |
    | v_máx | 0,084 | 0,038 |
    | v_rms | 0,048 | 0,021 |
  - A cavidade não estaciona: roda os 400 k passos, e |u| chega a **1,77× a tampa** junto ao canto de
    jusante. Isso é defeito, não perda de precisão.
  - O teste de convergência contra Botella passou **por motivo errado**. Em n 257 os valores ficam iguais
    aos do BGK (u_rms 0,0043); em n 129 piora 5× (0,0078 → 0,041). A razão ≈ 0,1 vem só da grade grossa
    ter piorado.
  - Variantes, só diagnóstico, em n 129 / Re 1000 (τ 0,539), com |u|máx/U depois de 100 k passos:
    - BGK: 0,95, estacionário.
    - Regularizada simples de 2ª ordem: 1,76.
    - Recursiva com equilíbrio de 2ª ordem: 1,77.
    - Recursiva com a parede fixa vencendo a tampa nos links diagonais do canto: 1,22.
  - Em n 257 (τ 0,577) não acontece. Leitura: interação da regularização com o bounce-back da tampa
    móvel, não a álgebra de 3ª ordem. Calibração e portão **não** foram refeitos com esta colisão.
- **Diagnóstico depois da falha** (só variantes de teste fora do projeto; nada adotado):
  - **Álgebra no miolo: certa.** Num LBM D3Q27 periódico nos três eixos, em numpy, os vórtices de
    Taylor–Green decaem a 0,994 do analítico. Vale igual para BGK, regularizada de 2ª ordem e RR3, em
    τ 0,51 e 0,54, com e sem escoamento médio de 0,06.
  - **Cavidade Re 1000, n 129:**
    - RR3 só no miolo e BGK nas células que têm algum link para parede, chão, topo ou máscara:
      estacionária, |u|máx 0,947 (BGK: 0,947).
    - RR3 só nas células de parede: 0,946, mas não estaciona.
    - O jato só aparece com RR3 nos dois lugares juntos.
  - **Paredes deslizantes com nz = 4** (toda célula toca o chão ou o topo): a RR3 amortece demais um
    Taylor–Green (sobra 0,013 do esperado; BGK 0,66). A projeção de Hermite leva para a tensão física o
    erro que o bounce-back cria em Π_neq, e o BGK deixa esse erro nos modos fantasma.
  - **Variante híbrida** (RR3 no miolo, BGK nas células de parede):
    - Teste de estabilidade: rms de 0,0024 para 0,0013 e |ρ − 1| 1,8e-4. BGK puro: rms até 0,020,
      |ρ − 1| 5%.
    - Os **19 testes do núcleo passam**, sem mudar limite. Cavidade Re 1000 contra Ghia: u_rms 0,0060,
      v_máx 0,0096. Contra Botella, n 129 → 257: u_rms 0,0078 → 0,0042, os mesmos números do BGK.
  - Adotar a híbrida muda a colisão pré-registrada: **decisão do usuário**. Alternativas da literatura,
    mais caras:
    - contornos regularizados (Latt et al. 2008);
    - HRR, com a deformação por diferenças finitas (Jacob et al. 2018): mais uma passada e mais memória.

### Colisão híbrida: RR3 no miolo, BGK nas bordas (escolha do usuário, 2026-12-07; fixado antes de rodar)
- **Regra:** uma célula é "de borda" se algum dos 26 links sai do domínio em x (túnel), bate no chão, no
  topo ou num sólido da máscara. As de borda colidem com BGK + Smagorinsky; as demais, com RR3 (fórmulas
  acima). Entrada e saída do túnel não mudam. O τ do Smagorinsky é o mesmo nas duas.
- **Implementação:** a marca vai num vetor de 1 byte por célula, calculado uma vez ao criar a simulação
  (110 B/célula; o teste de memória segue com ≤ 112).
- **Critérios:** os mesmos da RR3. São os 19 testes do núcleo, incluindo o de estabilidade, sem mudar
  limite. Depois, a calibração única e o portão do marco 3, refeitos com o motivo registrado: mudança
  numérica depois do portão. A velocidade é só medida, não é critério.
- **Resultado dos testes: passa.**
  - 19 de 19 testes do núcleo, incluindo o de estabilidade.
  - Cavidade contra Ghia, n 129:
    | Re | u_rms | v_máx |
    |---|---|---|
    | 100 | 0,0025 | 0,0059 |
    | 400 | 0,0036 | 0,0072 |
    | 1000 | 0,0060 | 0,0096 |
  - Botella, n 129 → 257: u_rms 0,0078 → 0,0042; v_máx 0,0205 → 0,0103 (razão ≈ 0,5, como no BGK).
  - Velocidade: ~1370 MLUPS no periódico (BGK: ~2000) e 1280 no túnel (BGK: 1900), cerca de −32%.
    Memória: 110 B/célula.
  - Os resultados do portão com o BGK foram guardados em `resultados/vento/bgk/`.
- **Calibração única refeita** (motivo: mudança numérica depois do portão, não ajuste de nota). 62 k passos,
  556 s, 1190 MLUPS. Razões σ (u, v, w): 0,75 / 0,80 / 0,47. Ganhos novos: 1 / 1,26 / 2,13.
- **Portão refeito: falha, mas perto dos três limites.**

  | | limite | BGK | híbrida |
  |---|---|---|---|
  | U, 0,125b ≤ z ≤ 3,5b | ±10% | 55% | 12,0% (+12% em 0,25b e 0,5b; −2% de 1b para cima) |
  | σu, z ≤ 2b | ±30% | 38% | 30,04% (1,30 em 0,25b) |
  | \|ρ − 1\| | 1e-3 | 6,8% | 0,68% |

  - As duas metades da janela diferem: U em 0,25b é 1,15 na 1ª e 1,09 na 2ª; σu, 1,39 e 1,19. A média
    ainda não é estacionária com 8 passagens.
  - O excesso junto ao chão é o mesmo de antes do prédio na etapa A do XLB: +12–15% em 0,25b.
  - Resultado em `resultados/vento/nucleo_aij_vazio_*.json`; o do BGK em `resultados/vento/bgk/`.
- **Marco 3 parado para o usuário.** O portão falha por pouco nos três critérios. Nada foi ajustado
  depois de ver.

### Diagnóstico do excesso junto ao chão (marco 3, híbrida; só diagnóstico, nada adotado)
Túnel vazio com os ganhos calibrados; média de 3 passagens depois de 2 de transiente; b = 10 células.
- **U:**
  - A entrada reproduz o perfil alvo até x = 25. Depois o perfil evolui sem parar.
  - Em 0,25b, U/U_H vai de 0,712 (x 25) para 0,813 (x 106, o prédio) e 0,886 (x 250).
  - Na camada 1 cai de 0,64 para 0,49. Entre 3b e 6b cai: 1,237 → 1,172 em 4b.
- **Tensão:**
  - O alvo da entrada é −u'w' = u*² (u* do ajuste log da tabela, z0 = 0,5 mm), igual à tensão do chão.
  - A tensão resolvida no escoamento passa disso: 2,8 u*² em x 12; 8–12 u*² em 1–2b de x 50 em diante.
  - O chão tira só 1,0–1,3 u*².
  - Leitura: a tabela tem σu/U_H ≈ 0,2, ou σu ≈ 7u* (camada limite em equilíbrio: ~2,5u*). O perfil
    medido é bem mais achatado perto do chão (inclinação dU/dln z ≈ 0,08 U_H até 1b) do que acima
    (≈ 0,25 U_H de 1b a 3b).
  - A turbulência leva para baixo a tensão compatível com a parte de cima (~10–13 u*²). O chão log, com
    o u* da parte de baixo, não a absorve, e a quantidade de movimento se acumula junto ao chão
    [hipótese em teste].
- **ρ:**
  - |ρ̄ − 1| médio no tempo: até 4,7e-4.
  - rms de ρ: 2,1e-3 na entrada (x = 1), 1,0e-3 no prédio, 6,7e-4 perto da saída.
  - Pressão turbulenta estimada (3σu²): ≈ 5e-4.
  - O excesso nasce na entrada; suspeita de ondas acústicas da zona de forçamento refletidas na
    entrada Zou–He [hipótese].
  - O critério do portão é o extremo instantâneo (0,68%).
- **Portão por metades:** na 2ª metade da janela, U fica em 9% e σu em 1,19, os dois dentro. Quem falha é
  a 1ª metade. Falta saber se o excesso ainda está caindo (transiente) ou se para perto de 10%.
- **Estacionariedade** (mesma semente e ganhos; 2 passagens de transiente e mais 14, média por passagem;
  só diagnóstico):
  - Desvio de U no prédio em 0,25b, por passagem: de +1% a +29%, sem tendência.
    - Média das 14: +11,5% (erro padrão ~2%).
    - Passagens 3–9: +14%; passagens 10–16: +9%.
  - σu, desvio máximo por passagem: 14–60%.
  - Tensão resolvida na camada 20 (2b) no prédio: 5–16 u*², todas as passagens. O chão fica em
    0,9–1,4 u*².
  - **Leitura:** é patamar, não transiente. O excesso de ~10–12% em 0,25b fica, e a tensão resolvida
    segue muito acima da do chão. A variação entre passagens é grande: o portão com 6 passagens de média
    tem incerteza de ~±3% em U junto ao chão.
- **Gerador** (sem LBM, 30 k passos, 3 sementes): a covariância u–w sai 1,6–5,8× o alvo nas camadas
  5–30. É ruído de amostra (correlação pedida −0,03; ~550 amostras independentes) com possível viés
  para cima. Mesmo assim fica bem abaixo dos ~10 u*² que o escoamento cria. O grosso vem da produção
  pelo cisalhamento médio.
- **Previsão para a opção "u* do chão compatível com a turbulência"** (u* = √10·u*_ref, z0 casando U
  em 1b; z0 sai 0,2 m): U em 0,125b, 0,25b e 1b = −38%, −23% e 0%. Falharia junto ao chão pelo outro
  lado. O arrasto rugoso distribuído (XLB, commit 506a41f) também falhou.
- **Decisões do usuário (2026-12-07):**
  - Perfil: seguir para o marco 4 aceitando a falha registrada do portão. U fica +11% em 0,25b (patamar);
    de 1b para cima, dentro de 2%.
  - ρ: deixar como está. Extremo instantâneo 0,68%, média 4,7e-4. A falha fica registrada.
  - O marco 3 fecha com o portão **não** aprovado e as falhas conhecidas.

### Marco 4 — AIJ caso A com o prédio, b/10 (plano fixado antes de rodar, 2026-12-07)
- **Rodada:**
  - Mesmo túnel do marco 3 (413 × 213 × 121, passo 1 m = b/10), agora com o prédio por máscara.
  - Colisão híbrida, ganhos da calibração única (1 / 1,26 / 2,13), semente 0.
  - 2 passagens de transiente e **12 de média**, não 6: no túnel vazio a média de 6 passagens oscila ~±3%
    em U junto ao chão.
  - Médias no tempo do campo inteiro, nas duas metades e no total. Pontos espelhados em y, como antes.
- **Notas** (pontos do AIJ, velocidades ÷ U_H da entrada em 2b):
  1. Protocolo antigo: D 0,25, W 0,08, todos os pontos; total U/V/W, U em 0,125b e esteira. Vencer
     74 / 94 / 88; U 68% em 0,125b; esteira 56–69%.
  2. Gousseau 2013: D 0,25, W 0,03; U em todos os pontos, V só nos planos horizontais (0,125b e 1,25b),
     W só no corte vertical. Vencer 67 / 52 / 35 (meta q_U ≥ 0,85).
  3. Piso da VDI: D 0,25, W 0,06, todos os pontos, q ≥ 66% por componente.
- **Recolamento X_w/b** (definição minha; a tabela não define): no eixo (y = 0), na altura 0,125b, é a
  distância da face de sotavento (x = +0,5b) ao primeiro ponto a jusante onde o U médio passa de negativo
  para positivo, em b. Alvo: entre 1,4 e 1,9.
- Depois desta rodada, o usuário escolhe a resolução maior: domínio menor em b/20 ou o atual em b/16.
- **Resultado em b/10 (2026-12-07):** o núcleo **não vence** o estado anterior (XLB) e falha a maior
  parte dos critérios. Notas em %, média de 12 passagens (metades: 1ª / 2ª):

  | | núcleo | metades | alvo |
  |---|---|---|---|
  | antigo U / V / W | 68 / 91 / 86 | 68–74 / 87–93 / 84 | vencer 74 / 94 / 88 |
  | antigo U em 0,125b | **75** | 73 / 90 | vencer 68 |
  | antigo esteira | 54 | 55 / 64 | vencer 56–69 |
  | Gousseau U / V / W | 63 / 52 / 30 | 65–68 / 32–57 / 29–30 | vencer 67 / 52 / 35 |
  | VDI U / V / W | **67 / 83 / 75** | 65–69 / 72–85 / 73 | q ≥ 66 |
  | X_w/b | 2,02 | 2,37 / 1,61 | 1,4–1,9 |

  - Passam: U em 0,125b (75 contra 68) e o piso da VDI nos três componentes (U por 1 ponto).
  - Empate: Gousseau V (52).
  - O resto falha.
  - **As metades diferem muito** (Gousseau V 32 contra 57; X_w/b 2,37 contra 1,61): 6 passagens por
    metade ainda não dão uma média estável.
  - As funções de nota foram conferidas: aplicadas ao resultado antigo do XLB, reproduzem 74/94/88,
    68 em 0,125b, 62 na esteira e 67/52/35. Teste das regras de cada protocolo em `test_vento_nucleo.py`.
  - Tempo e ρ desta rodada não foram registrados: o pós-processamento caiu duas vezes, e as notas saíram
    dos campos médios gravados (`resultados/vento/nucleo_aij_predio_medias.pt`, fora do git).
- **Para o usuário:**
  - Escolher a resolução maior. Han et al. 2020 só validam LBM-LES do caso A a partir de b/16.
    - Domínio atual em b/16: ~43 M células, ~4,8 GB, ~2 h por rodada.
    - Domínio menor em b/20.
  - Mais passagens de média.
- **Escolha do usuário (2026-12-07): b/16 no domínio atual**, rodado quando o PC estiver livre. Fixado antes
  de rodar:
  - Passo 0,625 m: 659 × 339 × 193 = 43,1 M células, 4,4 GiB do LBM + 1,0 GiB das médias. O limite do
    túnel para o núcleo sobe para 60 M células (o de 30 M era do XLB, 250 B/célula).
  - Uma calibração única nova em b/16, pela mesma regra.
  - Depois, o prédio com 2 + 12 passagens. Mesmas notas, critérios e definição de X_w.
  - Tempo estimado: ~1 h a calibração e ~2 h o prédio.
  - Comando: `validar_vento_nucleo_aij.py calibrar --passo 0.625`, depois `predio --passo 0.625`.
    Arquivos com `_b16`.
- **Resultado em b/16 (2026-12-07):**
  - Calibração: 99 056 passos em 56 min (1273 MLUPS). Razões σ/alvo u 0,81 / v 0,79 / w 0,48, que dão
    os ganhos novos 1 / 1,27 / 2,09.
    - Perfil U/U_ref da calibração: 0,97 a 1,06 de 0,125b a 3,5b (em b/10, +11% em 0,25b). O portão em
      b/16 não foi rodado, então isto é só informação, não aprovação do marco 3.
  - Prédio: 2 + 12 passagens, 173 356 passos em 99 min (1261 MLUPS). ρ de 0,973 a 1,030 no campo
    médio.
  - Notas em % (total; metades 1ª / 2ª), lado a lado com b/10:

  | | b/16 | metades | b/10 | alvo | |
  |---|---|---|---|---|---|
  | antigo U | 76 | 77 / 76 | 68 | vencer 74 | **passa** |
  | antigo V | 78 | 91 / 73 | 91 | vencer 94 | falha |
  | antigo W | 90 | 90 / 81 | 86 | vencer 88 | **passa** |
  | antigo U em 0,125b | 72 | 73 / 75 | 75 | vencer 68 | **passa** |
  | antigo esteira | 65 | 65 / 65 | 54 | vencer 56–69 | dentro da faixa do XLB, não acima |
  | Gousseau U | 70 | 70 / 73 | 63 | vencer 67 (meta 85) | **passa** (meta não) |
  | Gousseau V | 35 | 48 / 30 | 52 | vencer 52 | falha |
  | Gousseau W | 39 | 39 / 35 | 30 | vencer 35 | **passa** |
  | VDI U / V / W | 75 / 72 / 76 | 73–76 / 68–80 / 70–84 | 67 / 83 / 75 | q ≥ 66 | **passa** |
  | X_w/b | 1,98 | 1,94 / 2,01 | 2,02 | 1,4–1,9 | falha (por 0,08) |

  - Em b/16 o núcleo vence o XLB em U e W nos dois protocolos e em U a 0,125b. Passa o piso da VDI nos
    três componentes. U e W melhoram em relação a b/10.
  - **Falham:** V (antigo 78 contra 94; Gousseau 35 contra 52), a meta q_U ≥ 0,85 e X_w/b (1,98).
  - **V é o componente instável:** as metades diferem 18 pontos no antigo e no Gousseau. U, W e X_w/b
    agora ficam estáveis entre as metades. O V é pequeno perto do prédio, então a nota com tolerância
    W 0,03 é sensível à média de poucas passagens.
  - A esteira (65) fica dentro da faixa do XLB (56–69). Não a vence.
- **Decisão do usuário (2026-12-08): aceitar o b/16 como estado da validação do núcleo** e seguir para a
  5a5. Falhas que ficam registradas: V (instável entre as metades), X_w/b 1,98 e a meta q_U ≥ 0,85. Uma
  rodada mais longa de média para o V fica para depois, se for preciso.

## 5a3 (parte 1) — módulo `vento` no núcleo novo (fixado antes de rodar, 2026-12-07)
Escopo desta parte: rosa dos ventos, K por direção e as métricas de velocidade e Lawson. Ficam para a
parte 2: `delta_cp`, `ventilacao_cruzada`, os campos coloridos e o UTCI local (5a4).
- **Rosa** (`vento/rosa.py`):
  - Setores de 360/n graus centrados no norte; n = 4 (rápido), 8 (padrão), 16 (validação).
  - Horas com vento < 0,5 m/s são **calmaria**: velocidade 0, nenhum setor.
  - Frequência de cada setor = horas do setor ÷ 8760.
  - Teste: a contagem bate com um laço simples sobre as 8760 linhas do EPW de Curitiba.
- **Velocidade local:** v(p, h) = K_s(p)·V₁₀,local(h).
  - V₁₀,local = vento do EPW levado a 10 m no terreno do local pela fórmula do EnergyPlus (a mesma do
    RC, `termico.rc.vento_local`).
  - K_s(p) = |ū_horizontal| médio no tempo a 1,5 m ÷ velocidade do perfil de entrada a 10 m, na direção
    s. Um K por setor: o vento não muda de direção dentro do setor.
- **Métricas** (médias sobre os pontos de pedestre, todos com a mesma área):
  - `velocidade_pedestre` = média de v sobre horas e pontos.
  - `razao_velocidade` = Σ_s freq_s·K̄_s ÷ Σ_s freq_s.
  - `lawson_sentar` = % dos pontos com P(v > 4) < 5%.
  - `lawson_desconforto` = % com P(v > 10) ≥ 5%.
  - `lawson_inseguro` = % com P(v > 15) > 0,025%.
  - P = fração das 8760 horas.
  - Teste: casos montados com K e horas conhecidos, conferidos à mão.
- **Pontos de pedestre:**
  - Células de ar na camada que contém 1,5 m, dentro da caixa do projeto ampliada em 1·H para cada lado.
  - Ficam de fora sólidos e as células vizinhas a sólido.
- **K no núcleo:**
  - Túnel do `dominio` com chão log (z0 do terreno), topo com tensão ρu*², entrada com o perfil log e
    turbulência sintética do `entrada` (σ padrão, sem calibração).
  - Colisão híbrida; média de 2 passagens depois de 1 de transiente (rápido) ou 3 depois de 2
    (padrão e validação).
- **Teste do K:** num terreno sem prédio, K a 1,5 m tem de dar ln(1,5/z0)/ln(10/z0) do perfil de
  entrada, ±15%. O ±15% vem do desenvolvimento do perfil já medido no AIJ: +11% junto ao chão.
- **Limite do chão log:** o iMEM pede z0 < 0,5 célula. O chão usa z0 = min(z0 do terreno, 0,4·passo);
  na cidade (z0 = 1 m) com passo de 1 m, fica 0,4 m. O perfil de entrada continua com o z0 do terreno.
  Esse descasamento está registrado e o teste do K usa terreno "campo" (z0 = 0,03 m).
- **Resultado da parte 1 (2026-12-07):**
  - Rosa × contagem linha a linha do EPW, n = 4, 8 e 16: **passa**, igual em todas as horas.
  - Lawson e velocidades × conta à mão: **passa**.
  - **K sem prédio: falha.**
    - Terreno campo, rápido (H/10, passo 1 m). Esperado 0,676; saiu 0,530, ou −22% contra o limite de
      ±15%.
    - Ao longo de x: 0,66–0,72 até x 15 (a entrada está certa), depois cai: 0,62 (x 40), 0,55 (x 60),
      0,50–0,51 (x 90–150).
    - Diagnóstico: com 1,5 m na 2ª camada, a turbulência resolvida junto ao chão não se sustenta.
    - O Smagorinsky dá ν_t ≈ (C_sΔ)²|S| ≈ 7e-5, contra ≈ κu*z ≈ 2,6e-3 de uma camada log (37× menor).
    - Nada repõe a quantidade de movimento que o chão tira, e o ar junto ao chão freia.
    - No AIJ o efeito apareceu ao contrário (+11%) porque lá a turbulência de entrada é ~7u*.
  - O teste fica como `xfail` estrito, com o motivo.
  - **Decisão do usuário pendente:** modelo de parede com viscosidade de comprimento de mistura junto ao
    chão (WMLES ou híbrido RANS/LES, ν_t = max(Smagorinsky, (κz)²|S|) nas primeiras camadas), ou outro
    caminho.
  - O módulo `vento` (registro no motor) **não foi feito** ainda. Ficou para depois dessa decisão, para
    não ligar ao otimizador um K que ainda falha.
- **Modelo de parede por comprimento de mistura** (escolha do usuário, 2026-12-07; fixado antes de rodar):
  - Comprimento do modelo de turbulência por camada: l(z) = max(C_s·Δ, κz/(1 + κz/λ)).
    - z = altura do centro da camada em células.
    - Blackadar, com λ = 0,1·z_topo ≈ 0,6H.
    - Na forma padrão do Smagorinsky, C_s² vira l(z)² na fórmula de τ.
  - Junto ao chão dá ν_t ≈ (κz)²|S| = κu*z, a viscosidade de uma camada log. Acima vira LES com C_s 0,10
    só quando κz/(1 + κz/λ) < C_s (nunca, para λ ≈ 6 células). Na prática é um modelo de comprimento de
    mistura em toda a altura, com o C_s como piso.
  - Só no túnel do módulo `vento` (`k_pedestre`). O AIJ e os testes do núcleo não mudam: a opção é
    desligada por padrão.
  - Limitação: só a distância ao chão entra (não a distância às fachadas).
  - Critérios: o mesmo teste do K sem prédio (±15% da lei log a 1,5 m) e todos os testes do núcleo sem
    mudar limite.
  - **Resultado: passa.** K sem prédio a 1,5 m = 0,706 contra 0,676 da lei log (+4,4%; sem o modelo era
    0,530, −22%).
  - Os 21 testes do núcleo passam sem mudar limite; a opção é desligada por padrão.
  - O teste do K deixou de ser `xfail`.
  - Pendente da parte 2: ligar o módulo ao motor (`registrar`, pontos de pedestre, setores por nível),
    `delta_cp`, `ventilacao_cruzada`, campos e um caso com prédio.

### 5a3 (parte 2a) — módulo `vento` ligado ao motor (fixado antes de rodar, 2026-12-07)
- `vento/modulo.py` registra o `Vento` (`depende_de = ()`) com as 5 métricas da parte 1. Importar
  `arara.modulos.vento` registra o módulo.
- O servidor e o painel ficam para a 5a5. Ligar no servidor expõe métricas novas ao cliente C#, e
  isso é da 5a5.
- **Opções** (`cena.opcoes["vento"]`):
  - `terreno`: padrão "cidade".
  - `setores`: padrão por nível, 4 / 8 / 16.
  - Setores sem nenhuma hora não são simulados.
- **Por variante:**
  - Túnel com as faces da envoltória (fachada, vidro, cobertura, contexto, entorno).
  - Um `k_pedestre` por setor, com a geometria girada para o centro do setor.
  - Passagens: rápido 1 + 2; padrão e validação 2 + 3.
- **Pontos de pedestre:**
  - Grade em coordenadas do mundo a 1,5 m, com espaçamento igual ao passo do nível.
  - Cobre a caixa das faces do projeto (fachada, vidro, cobertura) ampliada em H para cada lado.
  - Fica de fora o ponto cuja célula, ou uma das 8 vizinhas no plano, é sólida em qualquer setor.
  - K de cada ponto por interpolação bilinear no plano de 1,5 m.
- **Vento local a 10 m:** `termico.rc.vento_local(v10, 10 m, terreno)`.
- **Testes:**
  1. Com o K trocado por uma constante (sem GPU), as 5 métricas batem com a conta direta sobre o EPW.
  2. Prédio de 10 m isolado, rápido, campo, 4 setores. As métricas saem uma por variante; 0 < K < 2;
     na esteira (até 2H a sotavento, no eixo) o K médio é menor que a barlavento (até 2H antes).
- **Resultado (2026-12-07):**
  - Registro e métricas declaradas: passa.
  - K constante (0,7) contra a conta direta sobre o EPW: **passa** nas 5 métricas (rel 1e-6).
  - Prédio de 10 m isolado, rápido, campo, 4 setores: **passa**.
    - K médio a 1,5 m em volta do prédio: 0,470. Velocidade média: 1,01 m/s.
    - No setor oeste, a até 2H do prédio no eixo: K 0,427 a barlavento e 0,125 na esteira.
    - Leva ~75 s por variante (4 setores, túnel de 213 × 113 × 61).
  - Ainda falta (parte 2b):
    - `delta_cp` e `ventilacao_cruzada`;
    - campos coloridos;
    - servidor, painel e GH (5a5);
    - um caso com prédio contra uma referência publicada de K de pedestre.

### 5a3 (parte 2b) — Cp e ventilação cruzada (fixado antes de rodar, 2026-12-07)
- **Mesma simulação do K:** cada setor também guarda o ρ médio no tempo do túnel inteiro.
- **Cp:**
  - Cp = (ρ̄ − ρ_ref)/3 ÷ (½·U_H²) (p = ρ/3 no LBM; U_H = perfil de entrada na altura H do prédio).
  - ρ_ref = ρ̄ no ponto 3H antes da face de barlavento, no eixo, na altura H.
- **Cp de cada face de vidro:**
  - ρ̄ na célula de ar que contém o centroide deslocado 0,75 passo ao longo da normal para fora (regra
    da mão direita, a mesma dos outros módulos).
  - Se essa célula for sólida, anda mais meio passo, até 3 passos.
- **ΔCp de um setor:**
  - Vidros a barlavento: normal com componente contra o vento > 0,1. A sotavento: < −0,1.
  - ΔCp = Cp médio (por área) a barlavento − Cp médio a sotavento.
  - Sem vidro de um dos lados, ΔCp = 0.
- **`delta_cp`** = Σ_s freq_s·ΔCp_s ÷ Σ_s freq_s.
- **`ventilacao_cruzada`** (trocas/h), aberturas em série (BS 5925):
  - Q(h) = C_d·A_ef·U_H(h)·√max(ΔCp_s(h), 0), com C_d = 0,6.
  - A_ef = (1/A_b² + 1/A_s²)^(−1/2), com A = fração operável × área de vidro de cada lado (padrão 0,5,
    opção `fracao_operavel`).
  - U_H(h) = vento do EPW levado à altura H pelo terreno (`termico.rc.vento_local`).
  - Trocas/h = Q·3600/volume (volume do `termico.zona.geometria_rc`).
  - Média nas horas ocupadas do programa padrão do térmico (`rc.ocupacao`). Calmaria = 0.
- **Testes:**
  1. Com ΔCp e K trocados por constantes (sem GPU), `delta_cp` e `ventilacao_cruzada` batem com a conta
     do orifício feita à mão sobre o EPW.
  2. Cubo de 10 m com janelas nas quatro faces, rápido, campo, só o setor oeste. Cp médio da face a
     barlavento entre +0,4 e +1,0; da face a sotavento entre −0,5 e −0,05.
     - A faixa é a da literatura de cubo em camada limite (Castro & Robins 1977; cubo de Silsoe,
       Richards et al. 2001): ~+0,6 a +0,8 a barlavento e ~−0,2 a −0,3 a sotavento.
     - Valores de memória, ainda não conferidos no texto. Por isso a faixa larga, e o teste é de
       sanidade, não de validação fina.
- **Resultado (2026-12-07):**
  - ΔCp e ventilação com ΔCp = 0,5 constante contra a conta do orifício sobre o EPW: **passa**
    (rel 1e-6).
  - Cubo de 10 m, janelas nas 4 faces, vento de oeste, rápido, campo: Cp médio **+0,526** a barlavento e
    **−0,373** a sotavento. **Passa** na faixa fixada. O sotavento ficou mais negativo que o
    ~−0,2 a −0,3 citado de memória; a conferir quando houver o texto da referência.
  - O módulo agora tem as 7 métricas do plano. Cp e ventilação saem da mesma simulação do K.
  - Ainda falta: campos coloridos e servidor, painel e GH (5a5).

### 5a3, parte 2c: campos coloridos (registrado antes de rodar)

- **Campos de pedestre** (`vento.campos`), um valor por ponto da grade de 1,5 m que entra nas métricas:
  - `velocidade_pedestre` (m/s): média anual de v no ponto.
  - `razao_velocidade` (–): Σ_s freq_s·K_s(ponto) ÷ Σ_s freq_s.
  - `lawson_sentar`, `lawson_desconforto`, `lawson_inseguro` (%): 100 se o ponto cumpre a regra, senão 0.
  - Desenho: quadrado de lado `passo` centrado no ponto, em dois triângulos, no chão do projeto + 0,1 m
    (como o UTCI do térmico). Rótulo `entorno`.
- **Campo `cp`** (–): Cp de cada triângulo de vidro, média dos setores pesada pela frequência
  (Σ_s freq_s·Cp_s ÷ Σ_s freq_s). Desenhado no próprio triângulo, rótulo `vidro`.
- **Cache:** o resultado de `por_setor` fica no `Cache` por variante (geometria, nível, terreno, fração,
  setores). `avaliar` e `campos` na mesma cache não repetem a simulação.
- **Critérios (sem GPU, `_simular` trocado por campos fixos):**
  1. Média por área de cada campo de pedestre, por variante = a métrica do mesmo nome (rel 1e-9).
  2. `cp` com Cp_s = direção do setor ÷ 360: valor de cada triângulo = Σ freq_s·d_s/360 ÷ Σ freq_s;
     área total = área de vidro do cubo (160 m²); todos com rótulo `vidro`.
  3. `avaliar` seguido de `campos` na mesma cache chama `_simular` uma vez por setor com frequência.
- **Resultado (2026-12-07):** os 3 critérios **passam**.
  - Para o teste, o K fixo é em faixas de 4 células (0,5 e 6,5), para os pontos caírem nas duas classes de
    Lawson. A primeira tentativa (rampa de 0,2 a 2,5, depois a 8) deixava todos os pontos numa classe só,
    porque os pontos ficam no meio do túnel. Só a montagem do teste mudou, não o critério.
  - `lawson.metricas` agora é a média de `lawson.pontos`, então campo e métrica saem da mesma conta.
  - `por_setor` sempre calcula o Cp (é barato; o ρ já vem da simulação), para a cache servir aos dois usos.

## 5a5 — vento no servidor, no painel e no Grasshopper (fixado antes de rodar, 2026-12-08)
Fica para depois a 5a4 (UTCI com vento local); a ordem foi escolha do usuário.
- **Protocolo v1 (só acréscimo):**
  - Campo opcional `"vento": {"terreno", "setores", "fracao_operavel"}` no /avaliar e na otimização.
    Vai para `cena.opcoes["vento"]`.
    - `terreno` ∈ campo | suburbio | cidade (padrão cidade).
    - `setores` inteiro de 1 a 36 (padrão: 4 rápido, 8 padrão, 16 validação).
    - `fracao_operavel` em ]0, 1] (padrão 0,5).
    - Valor fora disso: erro do protocolo, antes de simular.
  - `"detalhes": ["vento"]` devolve a rosa do EPW: `{"vento": {"centros", "frequencia", "v10_media",
    "faixas", "frequencia_faixas", "calmaria"}}`.
    - `faixas` = limites de velocidade 0, 2, 4, 6, 8 m/s e acima.
    - `frequencia_faixas` = fração das horas por setor e faixa.
    - Velocidades do EPW (a 10 m, aeroporto), sem levar ao terreno.
  - O servidor carrega o módulo `vento` com os outros. O /metricas passa a listar as 7 métricas e os
    6 campos.
- **Cliente C#:**
  - `Opcoes.Vento()`: `terreno = …`, `setores = …`, `fracao_operavel = …` → o campo `vento` do pedido.
  - `ConfigPainel`: módulo `vento`, linhas de opções, campos, pedido com `vento` e `detalhes`.
- **Grasshopper:**
  - Componente **Vento** (análise). Campo padrão `velocidade_pedestre`.
  - `ao_vivo` começa **desligado**: uma avaliação leva minutos (tempo medido abaixo). Os outros
    componentes seguem ligados.
  - O Otimizar e o modo nativo passam o campo `vento`.
- **Painel:**
  - Aba **Vento**: métricas, precisão, local (terreno, setores, fração operável), campo, calcular e
    resultado.
  - Rosa dos ventos do EPW no resultado: barras polares empilhadas por faixa de velocidade.
- **Testes (sem GPU: `_simular` trocado por campos fixos, como na 5a3):**
  1. Servidor: o mesmo prédio pelo protocolo (em mm, escala 0,001) dá as 7 métricas e os campos iguais
     ao motor direto (rel 1e-6). Área dos campos em m². Rosa igual à `rosa.rosa` do EPW, e
     Σ `frequencia_faixas` de um setor = `frequencia` do setor.
  2. Servidor: terreno, setores e fração inválidos dão erro do protocolo.
  3. Cliente C# (`test_cliente_cs.py`): as opções do painel e as do componente dão o mesmo pedido, com
     `vento` e `detalhes`.
- **Rhino (`conferir_vento.py`):** marcar uma caixa e um chão de entorno; calcular pelo painel e pelo
  componente. Conferir que:
  - pedidos e valores são iguais (rtol 1e-6), e iguais ao Python direto;
  - a geometria não muda.
  - Roda no nível rápido.
- **Resultado (2026-12-08):**
  - Testes 1 e 2 (servidor, `testes/test_vento_servidor.py`): **passam**. As 7 métricas pelo protocolo
    (em mm) batem com o motor direto, e os campos e a rosa batem com a `rosa.rosa`. Opções inválidas dão
    erro antes de simular. O /metricas lista o vento num processo novo.
  - Teste 3 (cliente C#, `test_cliente_cs.py`): **passa**. Pedido da aba Vento = pedido do componente
    Vento, com `vento` e `detalhes`. As opções escritas à mão aceitam vírgula decimal, e o resto vai como
    texto para o servidor recusar.
  - Compilação do `.rhp`/`.gha`: sem avisos nem erros.
  - Aba Vento conferida no navegador (`painel.html?maquete`, com a rosa de Curitiba do EPW): local,
    campos e rosa desenhados, sem erros no console. Em Curitiba predominam os ventos de leste e
    lés-nordeste; calmaria 9,1%.
  - A rosa só aparece no painel, não no componente do GH, que mostra valores, campo e legenda como os
    outros.
  - Suíte completa: 323 testes passam.
  - **Tempo de uma avaliação** (prédio 10 × 20 × 25 m, janelas N e S, terreno cidade, EPW de Curitiba,
    uma variante, todas as 7 métricas):
    - Rápido (4 direções): **71 s**. Os campos depois, na mesma cache: 0,02 s.
    - Padrão (8 direções): **3300 s (55 min)**. Parte dele dividiu a GPU com a suíte de testes (~11 min).
      É lento demais para usar no painel; serve para conferir uma solução.
  - **Achado (só registro, nada ajustado):** K médio 0,115 no rápido contra 0,324 no padrão (velocidade
    0,11 contra 0,31 m/s; ΔCp 0,18 contra 0,30; ventilação 4,1 contra 9,1 trocas/h). O nível muda o
    resultado por um fator de ~3 no terreno cidade.
    - Ordem de grandeza: no perfil log de cidade (z₀ = 1 m) sem prédio, |u| a 1,5 m ÷ a 10 m ≈
      ln(1,5)/ln(10) ≈ 0,18.
    - Hipótese: junto ao chão, a malha grossa do rápido (z₀ limitado a 0,4 passo, poucas células abaixo de
      1,5 m) não resolve a camada de pedestre.
    - Antes de otimizar com o vento, precisa de um teste de convergência rápido × padrão × validação
      (critério a fixar).
  - **Conferência no Rhino (2026-12-08): TUDO CERTO.** O usuário rodou `rhino/grasshopper/conferir_vento.py`,
    e depois `scripts/conferir_vento.py` (rápido, campo, 4 direções). A geometria ficou intacta. O pedido
    do painel é igual ao do componente em todos os campos. As 7 métricas, o campo (68 sensores, média
    0,737 m/s = métrica) e a rosa são iguais entre painel e GH, e também iguais ao mesmo pedido refeito no
    Python, num processo novo (rtol 1e-6). **5a5 fechada.**
    - Tropeço: na 1ª rodada o componente Vento ficou cinza e não pediu nada. O roteiro liga `ao_vivo`
      (que no Vento começa desligado) depois de o componente existir, e nada pedia uma solução nova. Com
      F5 ele calculou. O roteiro agora chama `NewSolution(True)` no fim. O componente em si não tinha
      defeito.

### Diagnóstico: K muda ~3× entre rápido e padrão (2026-12-08; correção fixada antes de rodar)
- **Evidência:**
  - Túnel vazio, H = 25 m, K a 1,5 m no meio do túnel, contra a lei log da entrada:
    - campo: 0,636 (rápido) e 0,627 (padrão), lei 0,676.
    - cidade: **0,068** (rápido) e 0,304 (padrão), entrada 0,382.
  - O que desaba é só a **1ª camada de ar** (meia célula). Na cidade, no rápido: ū/u_ref 0,015 contra
    0,338 da entrada. A 2ª camada para cima fica a menos de ~10% da entrada.
  - O erro cresce com z₀ em células: campo 0,012, subúrbio 0,2, cidade 0,4.
  - Média 2× mais longa não muda o resultado.
- **Causa:** a entrada usa a lei log de parede rugosa, u = (u*/κ)·ln((z + z₀)/z₀). O chão e o
  comprimento de mistura usavam as formas de parede lisa:
  1. iMEM: u* = κ|Ū_s|/ln(z_s/z₀). A tensão sai maior que a que o perfil sustenta (+39% na cidade, rápido).
  2. Comprimento de mistura l = κz, sem z₀: a viscosidade turbulenta da 1ª camada fica ~3× pequena
     (cidade) e não desce a tensão do chão.
  3. z₀ do chão limitado a 0,4 célula (só por causa do ln(z/z₀)), enquanto a entrada usa o z₀ inteiro.
     Isso faz rápido e padrão terem chãos diferentes (cidade, H 25 m: 1,0 m e 0,5 m).
- **Teste das hipóteses** (rápido, diagnóstico; K no meio, cidade / subúrbio / campo):
  - Hoje: 0,069 / 0,248 / 0,618.
  - Só a mistura com κ(z + z₀): 0,224 / 0,347 / 0,623.
  - Só o iMEM com ln((z + z₀)/z₀): 0,127 na cidade.
  - Os dois juntos: 0,304 / 0,377 / 0,623.
- **Correção** (forma de parede rugosa em todo lugar; vale para o chão log, inclusive o AIJ):
  1. iMEM: u* = κ|Ū_s|/ln((z_s + z₀)/z₀).
  2. l(z) = máx(C_s, κ(z + z₀)/(1 + κ(z + z₀)/λ)), com z₀ do chão em células.
  3. Sem limite de z₀: o chão usa o z₀ do terreno, o mesmo da entrada. Só exige z₀ > 0.
  - No AIJ o z₀ é ~1e-3 célula: a mudança lá é desprezível (os testes do núcleo e a suíte conferem).
- **Critérios** (fixados antes de rodar):
  1. Túnel vazio, H = 25 m, passagens do módulo:
     - K a 1,5 m no meio fica a ±15% da lei log da entrada, ln((1,5 + z₀)/z₀)/ln((10 + z₀)/z₀), nos 3
       terrenos × rápido e padrão.
     - |K_rápido/K_padrão − 1| ≤ 10% em cada terreno.
  2. Teste novo na suíte: cidade, rápido, túnel vazio, a mesma faixa de ±15%. Hoje falharia.
  3. Prédio 10 × 20 × 25 m, cidade, 4 direções nos dois níveis: K médio rápido × padrão.
     - Só informativo: a esteira muda com a malha.
  4. A suíte completa passa, com os testes do AIJ e do núcleo.
- **Resultado da correção (2026-12-08):**
  - Critério 1, túnel vazio, H = 25 m, K a 1,5 m (rápido / padrão, lei log):

    | terreno | rápido | padrão | rápido ÷ padrão | desvio da lei |
    |---|---|---|---|---|
    | campo | 0,641 | 0,631 | +1,6% | −5% / −7% |
    | subúrbio | 0,390 | 0,392 | −0,5% | −14% / −14% |
    | cidade | 0,314 | 0,318 | −1,3% | **−18% / −17%** |

    - **Rápido × padrão: passa** nos três (antes, na cidade: 0,068 × 0,304).
    - **Lei log ±15%: passa** no campo e no subúrbio. **Falha na cidade** (−17 a −18%).
    - Fica um déficit junto ao chão que cresce com z₀ em células e não depende do nível.
  - Critério 2: o teste novo da cidade (rápido, 3 passagens) dá 0,318, −16,8%. **Falha.** Fica como
    `xfail` em `test_k_sem_predio_segue_a_lei_log[cidade]`, à espera da decisão do usuário.
  - Critério 3 (informativo), prédio 10 × 20 × 25 m, cidade, 4 direções:
    - Rápido: K 0,296, velocidade 0,288 m/s, ΔCp 0,182, ventilação 4,11 trocas/h; 74 s.
    - Padrão: K 0,333, velocidade 0,323 m/s, ΔCp 0,178, ventilação 4,07 trocas/h; 1476 s.
    - Antes da correção: rápido 0,115 × padrão 0,324. A diferença caiu de ~3× para 11%.
  - Critério 4, a suíte: o teste do canal log (`test_chao_log_equilibra_a_tensao_do_topo`) falhou
    por 1,1%. Ele esperava a lei antiga ln(z/z₀) na amostra; passou para ln((z + z₀)/z₀).
    - O teste do beiral (`test_chao_log_sob_beiral_usa_a_camada_1`) era **insensível**, defeito que já
      existia: com tensões de ~1e-13, o `pytest.approx` aceitava tudo pelo erro absoluto padrão (1e-12).
      Também comparava a velocidade do instante com uma tensão calculada da velocidade filtrada.
    - Agora ele usa o filtro do próprio modelo, a forma de parede rugosa e abs = 0 (rel 1e-4).
- **Decisão do usuário (2026-12-08): aceitar o déficit da cidade e seguir.**
  - A falha fica registrada: K a 1,5 m sem prédio na cidade 17–18% abaixo da lei log, igual nos dois
    níveis.
  - O teste segue como `xfail` (não estrito), para avisar se um dia passar.

## 5a6 — visualização do vento: setas, linhas de corrente e cortes (fixado antes de rodar, 2026-12-08)
- **Pedido do usuário:** setas, linhas e cortes. Mandou três imagens de referência: cortes do instante em
  volta de um prédio, linhas de corrente coloridas pela velocidade e os vórtices de um carro. Os vórtices
  (superfície de Q na GPU, `wp.geometry.IsoSurfaceMarchingCubes`) ficam para uma etapa seguinte.
- **Escopo:**
  - **Uma direção por vez.** Opção `vento.visual_direcao` em graus, de onde o vento vem. O padrão é o
    centro do setor mais frequente. Outros valores vão para o centro de setor mais próximo.
    - Seta média da rosa inteira não faz sentido: o norte e o sul se anulam.
  - **Simulação própria.** A visualização roda uma simulação só dela, para esse setor, com a mesma semente
    e os mesmos parâmetros do caminho das métricas. Ela tem cache próprio e só roda quando um campo
    visual é pedido.
    - O caminho das métricas não muda: `simular_media` ganha a média 3D de u como opção, desligada por
      padrão.
  - **Tudo vai como `Campo` (triângulos), em m/s.** A escala é (|u|/u_ref) × a média do vento local a
    10 m nas horas desse setor. O protocolo só ganha nomes de campo e chaves de opção. O painel e o GH
    desenham com a mesma paleta e legenda.
    - `corte_horizontal`: na altura `vento.corte_z`, em metros acima do chão (padrão 1,5), sobre a caixa
      do projeto ampliada em H.
      - Valor: |u horizontal| interpolado como o K (camadas em z, depois bilinear).
      - Pontos sólidos ficam de fora.
    - `corte_vertical`: plano no sentido do vento, pelo centro do projeto. Vai de 2H antes até 4H depois
      e do chão até 2H. O valor é |u| 3D.
    - `setas`: na grade do pedestre, uma a cada 2 pontos. Setas chatas a 0,15 m do chão, no sentido de
      u horizontal, com comprimento proporcional a |u|. O valor é |u horizontal|.
    - `linhas_corrente`: no campo médio 3D.
      - Sementes: 15 × 8 pontos num plano perpendicular ao vento, 1,5H antes do projeto, na largura do
        projeto + H e de 0,1H a 1,2H de altura.
      - Integração: RK2 com interpolação trilinear, passo de 0,5 célula, até 4000 passos.
      - Para ao sair da região (de 2H antes a 6H depois), ao entrar em sólido ou com |u| < 0,001 u_ref.
      - Desenho: tubos de seção triangular (6 triângulos por trecho), valor |u|.
  - **Opção `vento.instantaneo`** (padrão não): os cortes mostram o último instante simulado em vez da
    média.
  - **Teto de 200 000 triângulos por campo.** Acima disso, as linhas são reamostradas em trechos maiores.
  - **Velocidade, não giro:** os vetores do túnel voltam para o mundo pela rotação inversa de `girar`.
- **Critérios** (fixados antes de rodar):
  1. Corte horizontal a 1,5 m = K do mesmo setor, nos mesmos pontos (rtol 1e-6, mesma semente).
  2. Túnel vazio, terreno campo: no corte vertical, |u|/u_ref no meio segue a lei log da entrada,
     ln((z + z₀)/z₀)/ln((10 + z₀)/z₀), com ±15% (a tolerância de antes), de 1,5 m até H.
  3. Setas no túnel vazio, direções 45° e 200°: o sentido fica a ≤ 2° do sentido para onde o vento vai.
     |u horizontal| ÷ u_ref = K.
  4. O integrador das linhas, contra campos analíticos:
     - campo uniforme: linha reta, erro < 1e-6;
     - rotação de corpo rígido: depois de uma volta, fecha com erro < 1% do raio.
  5. Prédio: nenhum ponto de linha dentro de célula sólida. Cada campo fica com ≤ 200 000 triângulos.
  6. As métricas não mudam: `simular_media` sem a opção dá o mesmo resultado bit a bit, e a suíte passa.
  7. Rhino (usuário): os campos aparecem no painel e no componente Vento. As linhas contornam o prédio.
- **Resultado (2026-12-08):**
  - Critério 1 **passa**: o corte horizontal a 1,5 m é igual ao K nos mesmos pontos (rtol 1e-6).
  - Critério 2 **passa**: no túnel vazio, no terreno campo, o corte vertical segue a lei log com ±15%, de
    1,5 m a H, a 45° e a 200°.
  - Critério 3 **falha no sentido das setas**: elas desviam até 7,3° do sentido do vento, nas duas
    direções (o desvio é idêntico nas duas). A parte do módulo (|u|/u_ref = K) passa.
    - Diagnóstico: o giro para o mundo está certo; o desvio está no próprio campo médio do túnel.
      - No túnel vazio, entre ¼ e ½ do comprimento, o vento médio desvia em média −3,6° de lado, igual
        em todas as alturas até 12 m. Na entrada, a componente lateral média é ~0.
      - Com a média do rápido (2 passagens): −3,7° de média e 7,6° no máximo (semente 0); −4,3° e 6,9°
        (semente 1).
      - Com 8 passagens: −0,8° e 2,5°. É tempo de média curto: os redemoinhos grandes não se cancelam
        em 2 passagens. O sinal se repete com outra semente, então parece uma oscilação lenta de lado a
        lado que sempre começa igual.
      - Nas métricas o efeito é pequeno: o K é um módulo, e cos 4° = 0,998.
  - Critério 4 **passa**: reta exata no campo uniforme; a volta fecha com < 1% do raio.
  - Critério 5 **passa**: nenhum ponto de linha dentro do prédio; cada campo fica abaixo de 200 000
    triângulos.
  - Critério 6 **passa**: `simular_media` com e sem o campo 3D dá K e ρ bit a bit iguais. Suíte:
    340 passam, 1 xfail (a cidade, já aceita), 2 falham (as setas, acima).
  - Painel (maquete): a seção "Visualização" aparece na aba Vento, e os 4 campos novos estão na lista de
    campos, sem erros no console.
  - **Falta:** a decisão do usuário sobre o critério 3 e a conferência no Rhino (critério 7).
- **Decisão do usuário (2026-12-08): aceitar o desvio das setas e registrar.**
  - As setas mostram o vento médio do rápido como ele é: até ~7° de desvio lateral no túnel vazio. A
    simulação da visualização continua com as passagens do nível, e os cortes seguem iguais ao K.
  - `test_setas_no_vazio_vao_para_onde_o_vento_vai` fica como `xfail` (não estrito), para avisar se um
    dia passar.
- **Acréscimo pedido pelo usuário (2026-12-08), depois da conferência no Rhino ("deu certo"):** opção
  `vento.linhas_espessura` (m, diâmetro dos tubos das linhas de corrente, > 0; padrão 0,3 passo). É só
  desenho: não muda a simulação nem o cache dela. Está no painel (seção Visualização, "Espessura das
  linhas") e no componente Vento (`linhas_espessura = 0.4`).
  - Critério 7 (Rhino): o usuário conferiu os campos no painel ("deu certo").

## 5a4 — UTCI com vento local (fixado antes de rodar, 2026-12-08)
- **Escopo:**
  - **Métricas novas no `termico`**, com campos coloridos: `utci_conforto_local`, `utci_calor_local` e
    `utci_frio_local`. As atuais (vento do EPW) não mudam. As opções de vento vêm de `cena.opcoes["vento"]`
    (terreno, setores), as mesmas do módulo vento.
  - **Vento de cada pessoa em cada hora:** v₁,₅(p, h) = K_s(h)(p) · V₁₀,local(h).
    - K_s(p): o campo K a 1,5 m do setor s, interpolado (bilinear) na posição (x, y) da pessoa.
    - Usa a mesma simulação e o mesmo cache do módulo vento (`por_setor` passa a devolver também os
      campos K e os túneis). Sem recálculo se o vento também for pedido.
    - Pessoa fora do túnel: o K da borda. Pessoa junto a um sólido: o K interpolado, sem exclusão.
  - **Calmaria** (setor −1, EPW < 0,5 m/s): o vento do EPW, como hoje (o UTCI já limita a 0,5 m/s).
  - **Altura:** o UTCI pede vento a 10 m. v₁₀ = v₁,₅ · ln(10/0,01)/ln(1,5/0,01), a conversão
    logarítmica do procedimento operacional do UTCI (Bröde et al. 2012, z₀ = 0,01 m). Depois, limite de
    0,5–17 m/s, como hoje.
  - **Cálculo:** por hora, o polinômio de Bröde vira um polinômio em (vento, ΔT) com 7 × 7 coeficientes,
    calculados uma vez por clima. Por pessoa × hora, são 49 termos em float64, na GPU, em lotes.
- **Critérios** (fixados antes de rodar):
  1. Conversão de altura igual à fórmula (teste analítico).
  2. UTCI com vento por pessoa × hora contra o ladybug_comfort, nos 300 pontos do gabarito da 4a (vento
     variado): |dif| < 1e-3 °C.
  3. **Vento fixo × ladybug_comfort:** gabarito novo, gerado com o Python do Ladybug Tools, com o UTCI
     hora a hora do caso céu 1 / corpo 1 do gabarito da 4a (mesmos T_ar, MRT e UR) e o vento fixo em 0,5,
     2 e 5 m/s a 10 m. A nossa função com as mesmas entradas fica com |dif| < 1e-3 °C em todas as horas.
  4. **K que reproduz o EPW** (K = V_EPW/(V₁₀,local · fator de altura), constante): as `_local` ficam
     iguais às atuais com |dif| ≤ 0,02 ponto percentual, nas métricas e nos campos.
  5. Informativo: prédio 10 × 10 × 10 m com praça de entorno, campo, rápido: `_local` × atuais.
     - Esperado: o vento local é mais fraco que o do aeroporto, então menos frio e mais calor.
  6. A suíte passa, e as métricas atuais do térmico ficam bit a bit iguais.
- **Resultado (2026-12-08):**
  - Critério 1 **passa**: o fator de altura é ln(1000)/ln(150) = 1,3786.
  - Critério 2 **passa**: nos 300 pontos do gabarito da 4a, |dif| < 1e-3 °C contra o ladybug_comfort.
  - Critério 3 **passa**: com o vento fixo em 0,5, 2 e 5 m/s, |dif| < 1e-3 °C em todas as 8760 horas.
    Gabarito novo em `testes/referencias/curitiba/utci_vento_fixo_ladybug.json` (gerado por
    `scripts/gerar_ref_utci_vento.py` com o Python do Ladybug Tools).
  - Critério 4 **passa**: com o K que reproduz o EPW, as `_local` ficam a ≤ 0,02 ponto percentual das
    atuais, nas métricas e no campo.
  - Critério 5 (informativo): prédio 10 × 10 × 10 m numa praça de 50 × 50 m, rápido, 4 direções.

    | terreno | K médio | conforto local × atual | calor local × atual | frio local × atual | tempo |
    |---|---|---|---|---|---|
    | campo | 0,50 | 80,25 × 80,13 | 14,22 × 12,20 | 5,54 × 7,67 | 121 s |
    | cidade | 0,29 | 79,44 × 80,13 | 19,06 × 12,20 | 1,51 × 7,67 | 157 s |

    - Como esperado, o vento local é mais fraco que o do aeroporto: menos frio e mais calor. Na cidade o
      efeito é maior.
  - Critério 6: a suíte passa (ver o commit). O caminho atual do UTCI não mudou de código.
- **Decisões de interface:**
  - As `_local` entram na lista de métricas **lentas**: o componente Térmico e o painel não as calculam
    por padrão, porque rodam o LBM e levam minutos.
  - No painel, o térmico leva o terreno e as direções da aba Vento quando uma `_local` é pedida (métrica
    ou campo). No GH, o componente Térmico usa `terreno = …` e `setores = …` do próprio painel de opções.
  - **Rhino (2026-12-08):** o usuário conferiu o UTCI local no painel e no Grasshopper ("deu tudo certo").
- **Correção (2026-12-08), achada pelo usuário no Rhino:** a aba Vento do painel aparecia com "MÉTRICAS · 0 DE 0"
  e sem a seção "Campo sobre o modelo".
  - Causa: o catálogo só chegava à página quando a consulta periódica do plugin o buscava. Se o 1º Calcular
    ligava o servidor, era ele que guardava o catálogo; a consulta via o catálogo já guardado e não o
    mandava à página.
  - O defeito já existia desde a 4f4 e valia para qualquer aba. Nas conferências anteriores o servidor já
    estava ligado antes de abrir o painel.
  - Correção em `Arara.Rhino/Estado.cs`: a página recebe o catálogo assim que ele existir, venha de onde
    vier. Sem teste automático (é o laço da interface do Rhino); compilado sem erros.
  - Contorno sem recompilar: fechar e reabrir o painel.

## Correção das 4 falhas aceitas (pedido do usuário, 2026-12-09; fixado antes das rodadas de validação)
Falhas aceitas em 08/12: (1) AIJ caso A, V instável, X_w/b 1,98 e q_U < 0,85; (2) portão do perfil
junto ao chão no túnel vazio (marco 3); (3) K a 1,5 m na cidade sem prédio −17%; (4) setas do rápido
desviando até ~7°. Regra: nenhum critério muda; o que é diagnóstico fica marcado como diagnóstico.

### Diagnóstico (2026-12-09; só diagnóstico, antes de mudar código)
- **Modo uniforme em y do gerador (itens 1 e 4).**
  - Nas médias do b/16 (`nucleo_aij_predio_medias_b16.pt`), o V médio em todo o y, longe do prédio, é
    −0,008 a −0,021 U_H na 1ª metade e +0,010 a +0,017 na 2ª, igual a montante, na esteira e nas faixas
    laterais. O escoamento inteiro escorrega de lado e troca de sentido entre as metades.
  - O gerador sozinho (sem LBM): a média em y de v' de cada camada tem rms de 0,44–0,49 σv, com tempo de
    correlação de 200–500 pares de passos. O túnel é periódico em y e nada freia um v uniforme em y, a
    não ser o chão. A força o injeta e ele se acumula.
  - Setas no rápido (campo, túnel vazio, 45°, 2 passagens): desvio médio entre ¼ e ½ do túnel −3,7°
    (semente 0) e −4,8° (semente 1).
- **Cidade sem prédio (item 3).** Rápido, H = 25 m, entre ¼ e ½ do túnel: a 1ª camada fica a 0,84 da lei
  log e a 2ª a 0,98; a tensão do chão é 0,97 u*². No padrão o perfil inteiro fica 4–8% abaixo, e a
  1ª camada 21% abaixo. A tensão resolvida junto ao chão é < 0,3 u*²: quem leva a tensão é o comprimento
  de mistura. Com o teto de Blackadar (λ = 0,1·z_topo), ν_t = l²|S| fica menor que κu*(z + z₀) acima de
  poucos metros, e a entrada log (tensão constante) não é equilíbrio do modelo (Richards & Hoxey 1993;
  Blocken et al. 2007): o perfil se desenvolve ao longo do túnel.
  - A interpolação linear da própria lei log entre as camadas 1 e 2 dá 0,369 contra 0,382 (−3,4%): é parte
    do erro, e não muda (é a regra do K).

### Mudanças (fixadas antes de rodar)
1. **Gerador** (`entrada.Gerador`, opção `v_sem_media_y`, ligada no `tunel_warp`): tira de v' a média em y
   de cada camada e multiplica por 1/√(1 − (Σb)²/ny), o que mantém σv (b = filtro em y). Só v: u e w
   ficam como estavam (o modo uniforme deles não se acumula: u sai pela saída, w é barrado pelo chão e
   pelo topo). Vale para o AIJ e para o módulo. O caminho antigo do XLB não muda.
2. **Módulo vento:** comprimento de mistura sem o teto de Blackadar, l = κ(z + z₀) (λ = ∞), o único
   compatível com a entrada log. O AIJ não usa o comprimento de mistura e não muda. **Atenção:** este
   valor foi escolhido depois de uma varredura de λ no rápido/cidade (diagnóstico abaixo), e só depois
   conferido nos 3 terrenos × 2 níveis; não foi fixado antes de rodar. O λ = 0,1·z_topo era do plano
   aprovado na 5a3: a troca é decisão do usuário (proposta no PR). Os números de K, UTCI local e
   ventilação registrados antes desta data são com λ = 0,1·z_topo.
3. AIJ: a calibração única é refeita (o gerador mudou), pela mesma regra. Motivo: mudança numérica, não
   ajuste de nota.

### Resultados (2026-12-09)
- **Item 4, setas** (rápido, campo, túnel vazio, 45°; 200° dá os mesmos números; máximo e média dos 25 pontos
  da caixa do teste, sementes 0 / 1 / 2):

  | média no tempo | sem a correção | com a correção |
  |---|---|---|
  | 2 passagens (o nível) | 7,3 / 6,6 / 4,2° | 4,3 / 1,5 / 3,7° |
  | 4 passagens | — | 1,3 / 0,7 / 2,9° |
  | 8 passagens | 2,5° (5a6) | 0,3 / 1,1 / 1,2° |
  | 16 passagens | — | 0,2 / 0,7 / 1,2° |

  - O desvio médio entre ¼ e ½ do túnel cai de −3,7 / −4,8 / +0,4° para +0,25 / +0,09 / −0,14°.
  - O que sobra com 2 passagens é amostragem: σv/U a 1,5 m ≈ 0,2 (≈ 11°), e 2 passagens dão ~4–5
    amostras independentes nessa altura, então ~5° de rms. A correção tira o viés; com 2 passagens o
    critério de 2° segue fora de alcance. Com 8 passagens passa nas 3 sementes.
  - O teste segue `xfail` até o usuário decidir as passagens da simulação da visualização (custo:
    ~12 s → ~37 s por direção no rápido).
- **Item 3, K sem prédio** (H = 25 m, 3 passagens, com as duas mudanças; K a 1,5 m no meio do túnel × lei log):

  | terreno | rápido | padrão | lei | desvio (rápido / padrão) | rápido ÷ padrão |
  |---|---|---|---|---|---|
  | campo | 0,660 | 0,665 | 0,676 | −2,4 / −1,6% | −0,8% |
  | subúrbio | 0,431 | 0,439 | 0,455 | −5,3 / −3,5% | −1,8% |
  | cidade | 0,366 | 0,371 | 0,382 | −4,2 / −2,9% | −1,3% |

  - Antes: cidade −18 / −17%. Agora os 3 terrenos passam ±15% nos 2 níveis, e rápido × padrão fica ≤ 10%.
  - Diagnóstico de λ (rápido, cidade): λ = 0,1 / 0,3 / 1 / ∞·z_topo → K 0,318 / 0,348 / 0,361 / 0,366.
  - Efeito colateral: acima da 2ª camada o perfil fica 2–6% acima da lei (antes 1–2%, no rápido).
  - O teste da cidade deixa de ser `xfail`.
- **AIJ b/10, calibração única refeita** (gerador novo): razões σ u / v / w = 0,78 / 0,69 / 0,48; ganhos
  1 / 1,44 / 2,06 (antes 1 / 1,26 / 2,13). O σv medido cai porque o modo uniforme não conta mais.
  - Velocidade: 851 MLUPS na calibração e 662 no portão. Não é comparável às rodadas antigas: um jogo
    dividia a GPU nessa hora.
- **Item 2, portão b/10 com o gerador novo: falha igual.** U 12,2% (+12% em 0,25b e 0,5b), σu 31% (1,31
  em 0,25b), |ρ − 1| 0,71%. Antes: 12,0% / 30,04% / 0,68%. A correção do gerador não mexe no excesso junto
  ao chão, como esperado: a causa registrada (a turbulência de entrada, ~7u*, leva para baixo uma tensão
  de ~10 u*² e o chão liso do ajuste tira ~1 u*²) não depende de v.
- **Item 1, AIJ b/10 com o prédio** (gerador novo, ganhos 1 / 1,44 / 2,06, 2 + 12 passagens; total, metades 1ª / 2ª):

  | | v2 | metades | b/10 antigo | alvo |
  |---|---|---|---|---|
  | antigo U / V / W | 68 / 89 / 81 | 69–67 / 76–92 / 80–81 | 68 / 91 / 86 | vencer 74 / 94 / 88 |
  | antigo U em 0,125b / esteira | 78 / 53 | 77 / 54–55 | 75 / 54 | vencer 68 / 56–69 |
  | Gousseau U / V / W | 62 / 48 / 24 | 63 / 22–60 / 20–23 | 63 / 52 / 30 | vencer 67 / 52 / 35 |
  | VDI U / V / W | 65 / 82 / 70 | | 67 / 83 / 75 | q ≥ 66 |
  | X_w/b | 2,27 | 2,45 / 2,03 | 2,02 | 1,4–1,9 |

  - O V uniforme em y das metades caiu de até ±0,026 U_H para ≤ 0,006 U_H. Mesmo assim o V segue
    instável entre as metades (Gousseau V 22 × 60). Leitura: o que sobra é a esteira, não o túnel inteiro.
    Com 6 passagens por metade, o V perto do prédio não tem média estável: **não resolvido**.
  - W caiu nas duas metades (30 → 24 no Gousseau) e X_w ficou mais longo. Não se sabe se é o gerador ou a
    calibração nova (ganho de v 1,44); b/10 está abaixo do mínimo de Han et al. (b/16).
  - Velocidade 906 MLUPS (jogo na GPU).
- **Item 2, diagnóstico do perfil incidente** (mudança de método, não aprovada: a regra é uma calibração
  só): uma correção da entrada, U_in(z) ← U_in(z)·U_tabela/U_medido no prédio, com o chão e os σ do ajuste
  original. Portão b/10: U 8,3% (**passa**), σu 28% (**passa**), |ρ − 1| 0,78% (falha).
- **ρ** (b/10 vazio, 1 passagem de média depois de 2): rms de ρ no tempo 6,3e-4 no meio do túnel (máx.
  2,8e-3 em x = 4, na zona de forçamento), contra 3σu² ≈ 7e-5 da pressão da turbulência. O ruído é ~9×
  a pressão física: é acústico, nasce na entrada, e não é inevitável no Mach atual. Tirar a média em y
  também de u e w (diagnóstico) só baixa ~10% (rms 5,8e-4). Extremo instantâneo 0,5–0,85%; |ρ̄ − 1|
  máx. 1,9e-3. Precisaria de uma entrada não refletora ou de outra forma de forçamento (não feito).
- **Item 3, efeito num prédio** (10 × 20 × 25 m, cidade, rápido, 4 direções; informativo): K médio
  0,300 / 0,327 / 0,344 e velocidade 0,291 / 0,318 / 0,334 m/s com λ = 0,1 / 0,3 / ∞·z_topo.
- Suíte (2026-12-09): 352 passam, 2 xfail (as setas, 45° e 200°). O teste da cidade passa.
- **Decisão do usuário (2026-12-09): setas com 8 passagens.** A simulação só da visualização passa a ter
  8 passagens de média em todo nível (`modulo.PASSAGENS_VISUAL`; transiente igual ao do nível). As métricas
  não mudam (2 passagens no rápido). Consequência: o corte horizontal a 1,5 m deixa de ser igual ao K do
  painel (são simulações com médias diferentes). O teste das setas usa essas passagens e passa
  (45° e 200°); deixou de ser `xfail`. Custo no rápido: ~12 s → ~37 s por direção; no padrão, ~2× o de antes.
- **Decisão do usuário (2026-12-09): o portão aceita a correção pelo perfil incidente.** Etapa nova
  `validar_vento_nucleo_aij.py incidente`, entre a calibração e o portão (e também antes do prédio):
  - Com os ganhos da calibração, roda o túnel vazio e grava U_in ← U_tabela·(U_tabela/U_medido no prédio),
    ponto a ponto da tabela (`correcao` em `nucleo_aij_vazio_incidente*.json`). **Uma iteração só.**
  - O topo da tabela não muda (é a escala da grade). O chão (u*, z0) e os σ alvo seguem os da tabela original.
  - `tunel_warp.tunel_aij(correcao=…)`; o portão e o prédio usam a correção se a etapa rodou.
  - Critérios do portão sem mudança.
  - **Portão b/10 com a correção (oficial): U 8,3% (passa), σu 28,1% (passa), |ρ − 1| 0,78% (falha).** Igual
    bit a bit ao diagnóstico. A 1ª metade da janela sozinha daria U 10,6%.
  - O `incidente_v2` de b/10 foi copiado do portão anterior sem correção, que é a mesma rodada (mesmos ganhos,
    sem correção, semente 0).
  - Fica aberto: o ρ (ruído acústico da entrada; ver acima). O b/16 roda `calibrar → incidente → predio`
    (`scripts/rodar_vento_b16_v2.ps1`).

## Vento mais realista (pedido do usuário, 2026-12-09)
O usuário pediu para diminuir bastante as margens de erro. Plano em 5 frentes, na ordem: (1) entrada sem eco
acústico, (2) LES WALE, (3) lei de parede nas fachadas, (4) médias longas em b/16, (5) malha mais fina perto do
prédio. O usuário aprovou começar pelo 1. A rodada b/16 fica para quando o PC estiver livre.
- **Teto do comprimento de mistura (escolha delegada ao Claude pelo usuário):** sem teto (λ = ∞). É o mais
  preciso no único caso com referência (K a 1,5 m no túnel vazio: −2 a −5% da lei nos 3 terrenos, contra −9%
  com λ = 0,3 e −17% com 0,1). Também é o único em equilíbrio com a entrada log (Richards & Hoxey 1993).
  O AIJ não usa o comprimento de mistura. Com prédio ainda não há referência para o módulo.

### Item 1 — entrada sem eco (diagnóstico e escolha, 2026-12-09)
Medida: b/10 vazio, ganhos da calibração v2, 2 passagens de transiente e 1 de média; rms de ρ no tempo.
- **Achado:** o rms de ρ cai da entrada (1,4e-3) até a saída (≈ 0, onde ρ = 1 é imposto). É o modo de um quarto
  de onda entre a entrada Zou–He (velocidade imposta: reflete tudo) e a saída. No meio do túnel o rms é 6,3e-4,
  contra 3σu² ≈ 7e-5 da pressão da turbulência (~9×).
- **Testado** (rms no meio do túnel / extremo instantâneo no campo todo):

  | variante | rms meio | extremo |
  |---|---|---|
  | antes | 6,3e-4 | 8,5e-3 |
  | viscosidade volumétrica ζ = 0,01 / 0,05 no miolo (Dellar 2001) | 5,7e-4 / 4,5e-4 | 7,4e-3 / 6,5e-3 |
  | entrada sem eco | 2,2e-4 | 8,6e-3 |
  | entrada sem eco + zona σ = 6 células (centro 24) | 2,2e-4 | 4,4e-3 |
  | + ζ 0,05 / 0,2 | 2,0e-4 / 1,8e-4 | 4,3e-3 / 4,4e-3 |
  | + turbulência sem divergência (Kim, Castro & Xie 2013, derivada no tempo do u') | 1,3e-3 | 1,3e-2 |

  - A turbulência sem divergência piorou: o gerador é um processo AR(1), áspero no tempo, e a derivada no
    tempo do u' vira ruído grande. Foi retirada.
  - A viscosidade volumétrica quase não muda o extremo. Foi retirada (código não fica).
- **Adotado:**
  1. **Entrada sem eco** (característica 1D, `nucleo.Simulacao(sem_eco=ε)`): u_x = u_in − c_s(ρ − ρ_ref),
     ρ de Zou–He com esse u (raiz da equação de 2º grau). ρ_ref é a média lenta de ρ na célula (ε = 5e-5 por
     passo, ~20 000 passos), para a vazão média não mudar. Vale para o AIJ e para o módulo.
  2. **Zona de força mais larga:** σ = 0,3H (mínimo 2 células), centro em 4σ. AIJ b/10: σ 6, centro 24
     (antes 2 e 8). Rápido com H = 10 m e passo 1 m: σ 3, centro 12. [sem fonte, como o valor antigo]
- O extremo restante (4,4e-3) fica na zona do forçamento e na entrada (rms 1–1,4e-3 em x ≤ 24). No meio do
  túnel o rms (2,2e-4) ainda é ~4× a pressão física. O critério do portão (|ρ − 1| ≤ 1e-3 no campo todo, no
  instante final) **não deve passar** com isto; fica registrado antes de rodar.
- Testes do núcleo, do módulo e da visualização com as duas mudanças: 54 passam.
- **Rodada b/10 (fixada antes de rodar):** calibração única, perfil incidente e portão, rótulo `_v3`. Critérios
  do portão sem mudança.
- **Resultado b/10 `_v3` (2026-12-09):**
  - Calibração: razões σ u / v / w 0,78 / 0,68 / 0,48; ganhos 1 / 1,48 / 2,07.
  - Portão sem a correção (etapa `incidente`): U 9,3% (**passa**), σu 14,5% (**passa**), |ρ − 1| 0,35% (falha).
    Antes (v2): U 12,2%, σu 31%, ρ 0,71%. A zona mais larga já resolve o excesso junto ao chão.
  - Portão com a correção (o oficial): U 7,5% (**passa**), σu 21,6% (**passa**), |ρ − 1| 0,49% (falha).
    O extremo de ρ caiu de 0,78% para 0,49%, e fica na zona do forçamento.
  - Velocidade 820–1166 MLUPS (o custo da entrada sem eco é desprezível; a variação é a GPU dividida).

### Item 2 — LES WALE (fixado antes de rodar, 2026-12-10)
Feito numa cópia separada (`.wale\`, branch `claude/project-thread-rb6fet-wale`) para não mexer no código que
a rodada do Kaggle empacota (pedido do usuário).
- **Modelo:** WALE (Nicoud & Ducros 1999), ν_t = (C_wΔ)²(Sd:Sd)^{3/2}/((S:S)^{5/2} + (Sd:Sd)^{5/4}), τ = τ0 + 3ν_t.
  C_w = 0,325 (C_w² ≈ 10,6·C_s², o mesmo nível do C_s = 0,10 de antes), Δ = 1 célula. Sem ajuste de C_w
  contra o AIJ.
- **Gradiente:** diferença central da velocidade do passo anterior (unilateral junto a parede, sólido ou
  fim do túnel). Pede dois campos a mais (24 B/célula, ~25% mais lento: 1497 → 1118 MLUPS em 128³).
- **Onde:** só no túnel do AIJ (`tunel_warp.SGS`, `--sgs wale`). O módulo, com o comprimento de mistura,
  continua com o Smagorinsky. Critérios do portão e notas do prédio sem mudança.
- **Por quê:** no cisalhamento puro (perto do chão, nas camadas cisalhantes do prédio) o Smagorinsky
  liga ν_t e amortece a turbulência; o WALE dá ν_t = 0 ali e só age onde há rotação e deformação juntas.
- **Testes:** ν_t = 0 em repouso e no Poiseuille (viscosidade exata, como sem modelo); a fórmula do kernel
  contra a de numpy em gradientes sorteados; retomada do checkpoint exata com WALE. Checkpoints antigos
  (sem os campos do WALE) continuam carregando.
- **Rodadas b/10 (ordem fixa):** (1) calibração, perfil incidente e portão com WALE (rótulo `_wale`); se U ou
  σu deixarem de passar, paro e registro antes do prédio. (2) Prédio com Smagorinsky e a entrada nova
  (calibração `_v3`, rótulo `_v3`), que faltava para comparar. (3) Prédio com WALE (`_wale`).
- **Mudança depois da 1ª tentativa (2026-12-10):** com WALE puro a calibração divergiu no transiente (passo
  ~6 700), começando no chão (z = 1, células de borda com BGK e o chão log). O WALE leva ν_t → 0 junto à
  parede, τ fica perto de ½ e o BGK da borda fica instável. Correção (estabilidade, não ajuste de meta): nas
  células de borda (parede, chão, sólido) τ = máx(τ_WALE, τ_Smagorinsky); no miolo, WALE puro. Com isso 20 000
  passos sem divergir. Testes refeitos antes de rodar de novo.
- **Resultado b/10 (2026-12-10):**
  - Portão com WALE (calibração própria, ganhos 1 / 1,47 / 2,07): U 8,7% e σu 21,0% passam, ρ 0,48% falha;
    sem a correção U 9,4%, σu 13,8%. Praticamente igual ao Smagorinsky `_v3` (7,5% / 21,6% / 0,49%).
  - Prédio, notas do total (antigo U/V/W · Gousseau U/V/W · VDI U/V/W · X_w/b):

    | rodada | antigo | Gousseau | VDI | X_w/b |
    |---|---|---|---|---|
    | Smagorinsky v2 (entrada antiga) | 68 / 89 / 81 | 62 / 48 / 24 | 65 / 82 / 70 | 2,27 |
    | Smagorinsky v3 (entrada sem eco) | 68 / 90 / 86 | 62 / 51 / 30 | 66 / 84 / 72 | 1,92 |
    | WALE | 68 / 90 / 84 | 61 / 51 / 29 | 66 / 83 / 73 | 2,02 |

  - Metades (V Gousseau): v3 28 / 59, WALE 28 / 58; X_w/b por metade v3 0,05 / 1,84, WALE 2,12 / 1,90. O V
    continua instável entre metades nas duas.
  - **Leitura:** em b/10 o modelo de submalha quase não muda nada (diferenças de 1–2 pontos, dentro da
    variação entre metades). Com C_s = 0,10 o Smagorinsky já é fraco; o erro vem da resolução (10 células
    na largura do prédio) e da parede das fachadas, não do ν_t. A entrada sem eco (item 1) ajudou mais:
    W e o Gousseau V e W subiram, X_w/b de 2,27 para 1,92.
  - **Não adotado como padrão:** o WALE custa ~20–25% a mais sem ganho medido em b/10. Fica como opção
    (`--sgs wale`). Pode valer em b/16 ou mais fino, onde o filtro é menor; não testado.

### Rodadas da noite de 2026-12-10 (autorizadas pelo usuário, GPU do PC livre; fixado antes de rodar)
- **Ruído entre rodadas:** prédio b/10 `_v3` de novo com `--semente 1` (mesma calibração). A diferença entre as
  duas sementes é o piso abaixo do qual uma mudança de modelo não pode ser chamada de ganho.
- **b/16 com a entrada sem eco (`_v3`, Smagorinsky):** calibração → incidente → portão → prédio com 26 passagens
  (2 + 24), como a b/16 v2 planejada. Critérios do portão e notas sem mudança. Feito em `.wale\`.
- **Ruído entre rodadas (resultado):** prédio b/10 `_v3`, semente 0 × semente 1, notas do total:
  antigo U/V/W 68/90/86 × 69/85/87; Gousseau U/V/W 62/51/30 × 62/37/41; VDI 66/84/72 × 67/73/76;
  X_w/b 1,92 × 2,10. U fica estável (±1); V e W do Gousseau variam 11–14 pontos e X_w/b ~0,2 só pela
  semente. Com 12 passagens de média, diferenças menores que isso não são ganho. O WALE (−1/0/−1 pontos)
  fica dentro do ruído. Para julgar V e W é preciso média mais longa (item 4) ou várias sementes.

### Item 3 — lei de parede nas fachadas (fixado antes de rodar, 2026-12-10)
- **Diagnóstico:** nas médias do prédio b/10 (`_v3`) a 1ª célula das faces tem y⁺ ≈ 5–27 (camada de
  transição). Pela média, o bounce-back com o ν_t de borda dá uma tensão ~5–7× a da lei log. É uma conta
  grosseira (usa a média, e o teto e as laterais estão em recirculação), mas indica atrito demais nas faces.
- **Modelo:** parede lisa (o modelo do AIJ é liso), lei de Reichardt (1951) para cobrir y⁺ de 1 a 100+. u_τ por
  Newton com a velocidade tangencial **instantânea** da 2ª célula (y = 1,5); direção da tensão = a da
  velocidade tangencial da 1ª célula. Sem filtro no tempo.
- **Mecanismo:** o mesmo do chão log. Os links que batem na face recebem a correção de parede móvel que
  impõe a tensão τ (a soma da troca de quantidade de movimento dá exatamente τ).
- **Onde:** só nas células de fluido cujos 9 vizinhos do lado da face são sólido (o miolo das faces planas:
  4 fachadas e teto). Quinas, a fileira junto ao chão, a do topo do domínio e beirais ficam com o bounce-back
  de sempre. Opcional (`fachada=True`, `--fachada`); desligado não muda nada. O ν_t das células de borda
  continua o de antes, por estabilidade.
- **Testes:** canal entre piso e teto-máscara puxado por g: tensão = gL/2 e velocidade da 2ª célula na lei de
  Reichardt (1%). Faces normais a x e a y: τ = lei(u da 2ª célula), no sentido do escoamento; x = y. Desligado:
  campo igual ao de antes, bit a bit. Retomada do checkpoint exata (`tauf` no estado).
- **Rodadas (depois da b/16, GPU livre):** prédio b/10 com a calibração `_v3` e `--fachada`, sementes 0 e 1
  (rótulos `_fach`, `_fachs1`). Comparar com a média das duas sementes do `_v3`. Ganho só se passar do ruído
  medido (V e W do Gousseau ±11–14 pontos).

### Queda de energia (2026-12-10) e calibração b/20 do Kaggle
- O PC reiniciou de madrugada. A b/16 `_v3` já tinha terminado calibração, incidente e portão; o prédio b/16
  (sem checkpoint local) se perdeu e as rodadas da fachada não chegaram a começar.
- **b/16 `_v3`:** calibração com razões σ u/v/w 0,79/0,67/0,47, ganhos 1/1,49/2,12. Portão sem a correção:
  U 8,0%, σu 22,3% (passam); com a correção: U 5,9%, σu 13,4% (passam), |ρ − 1| 0,42% (falha). Melhor que em b/10.
- **b/20 no Kaggle (T4, 385 MLUPS, 7,5 h; código de `cd05776`, com a entrada sem eco):** razões σ u/v/w
  0,77/0,70/0,49, ganhos 1/1,44/2,06.
- **Leitura:** as razões quase não mudam de b/10 a b/20 (u 0,78–0,79, v 0,67–0,70, w 0,47–0,49). O que
  falta de σ na entrada vem do gerador e do forçamento, não da malha. Por isso a calibração por ganhos vale
  em qualquer resolução.
- **Resultado do item 3 (b/10, 2026-12-10):** notas do total, sementes 0 / 1:

  | | antigo U | antigo V | antigo W | U_0125 | U_esteira | Gousseau U/V/W | VDI U/V/W | X_w/b |
  |---|---|---|---|---|---|---|---|---|
  | `_v3` (bounce-back) | 68 / 69 | 90 / 85 | 86 / 87 | 78 / 78 | 53 / 55 | 62/51/30 · 62/37/41 | 66/84/72 · 67/73/76 | 1,92 / 2,10 |
  | `_fach` (Reichardt) | 74 / 74 | 93 / 87 | 88 / 90 | 75 / 73 | 63 / 64 | 69/52/33 · 70/42/47 | 72/85/76 · 72/74/82 | 1,74 / 1,79 |

  - **U melhora de verdade:** +5 a +8 pontos nas três notas, com o ruído de U em ±1. A esteira (U_esteira)
    sobe 9–10 pontos, e X_w/b passa a ficar abaixo de 1,9 nas duas sementes (antes 1,92 e 2,10).
  - **V e W:** sobem 2–6 pontos em média, dentro do ruído (11–14); não dá para afirmar.
  - **U a 0,125b (recolamento no teto):** cai 3–5 pontos. Pequeno, mas fora do ruído de U; fica anotado.
  - Custo: ~10% mais lento (1046 contra ~1160 MLUPS).
- **Adotado (escolha do usuário, 2026-12-10):** a lei nas fachadas fica ligada por padrão no túnel do AIJ
  (`tunel_warp.FACHADA = True`; `--sem-fachada` volta ao bounce-back). O módulo (com o comprimento de mistura)
  continua como antes, até ter uma referência com prédio para ele. Testes do módulo e do túnel: 41 passam.
- **Prédio b/16 com a lei nas fachadas (fixado antes de rodar):** calibração e correção do `_v3` b/16 (a
  fachada não muda o túnel vazio), 26 passagens (2 + 24), rótulo `_fach`, semente 0.
- **Resultado do prédio b/16 com a lei nas fachadas (`_b16_fach`, 26 passagens, 3,6 h, 2026-12-10):**
  - Total: antigo U/V/W 80/90/91 (U_0125 83, U_esteira 69); Gousseau 75/47/41; VDI 78/81/84; X_w/b 1,83.
  - Metades: Gousseau V 47 / 46, W 50 / 45; X_w/b 1,84 / 1,83. **As metades agora concordam:** a
    instabilidade do V entre metades (antes 22/60 ou 28/59) some com 12 passagens de média por metade em b/16.
  - Contra o b/10 com a lei (média das 2 sementes): U antigo 74 → 80, Gousseau U 70 → 75, VDI U 72 → 78,
    U_esteira 64 → 69, U_0125 74 → 83. A malha mais fina ajuda U de forma clara.
  - Metas: X_w/b ≤ 1,9 atingida. q_U ≥ 0,85 (U antigo 80) ainda não. Gousseau V e W (47/41) seguem baixos.

### Item 5 — primeiro a b/20 inteira no PC (2026-12-10)
O refino local leva vários dias. Antes, rodar a malha b/20 em todo o domínio, que é o teto do que um refino
para b/20 perto do prédio pode dar. Se a b/20 não melhorar U e V/W, o refino também não melhora.
- **Memória:** o AIJ b/20 tem 84 M células. Medido na RTX 5070: com as médias do campo todo e τ das fachadas
  em todas as células, a simulação ocupava os 10,8 GB livres. Mudanças (sem efeito no resultado):
  - médias do prédio só numa caixa (x −1,75..6b, |y| ≤ 3b, z ≤ 4,5b; `tunel_warp.CAIXA_B`): pontos e eixo
    iguais aos do campo todo (teste com campo aleatório e conferência nas médias `_v3`);
  - τ das fachadas guardada só nas células de fachada (lista ordenada, busca binária no kernel).
  - Resultado: 10,4 GB ocupados, 0,4 GB livres; 1056 MLUPS (sem paginação). 73 testes do vento passam.
- **Rodada (fixada antes de rodar):** b/20 com a lei nas fachadas, calibração b/20 do Kaggle (ganhos
  1/1,44/2,06), perfil incidente e prédio com 26 passagens (2 + 24), rótulo `_fach`. ~2,7 h + ~8,9 h.
  O Kaggle roda o mesmo prédio b/20 sem a lei nas fachadas (código da pasta principal): juntas, as duas dão
  também o efeito da lei em b/20.
- **1ª tentativa (noite de 10 para 11/12):** o perfil incidente b/20 terminou (razões σ u/v/w 0,96/1,08/0,82;
  portão sem a correção U 6,6%, σu 17,5%, ρ 0,40%). O prédio rodou 1,6 h e se perdeu: o Windows Update
  reiniciou o PC às 05:41. Agora as rodadas longas gravam um checkpoint de segurança a cada hora
  (`ARARA_SALVAR_CADA`, teste: gravar no meio não muda as médias e retomar dá o mesmo), e o script tem
  `-SoPredio` para não refazer o incidente.
- **Kaggle, prédio b/20 sem a lei nas fachadas (2026-12-11):** código `3ebee64` (entrada sem eco, bounce-back
  nas faces), passo 0,5 m, 84 M células, 216 510 passos, ganhos 1/1,44/2,06 da calibração b/20, 26
  passagens. Pós-processamento no PC (`--de-novo-das-medias`; `resultados/vento/nucleo_aij_predio_b20.json`
  na pasta principal). Notas do total: antigo U/V/W 80/88/89 (U_0125 85, U_esteira 71); Gousseau 78/51/26;
  VDI 79/80/78; X_w/b 1,69 (metades 1,86 / 1,50); ρ 0,993..1,004.
  - Comparação: o b/10 sem a lei (média de 2 sementes) dá antigo U 68,5 e Gousseau U 62; o b/16 com a lei,
    80 e 75. **A malha sozinha (b/10 → b/20) sobe U ~12 pontos**, tanto quanto a malha b/16 com a lei.
    O b/20 com a lei (rodando no PC) mostra se os dois efeitos se somam.
  - V e W do Gousseau seguem baixos (51/26) também em b/20: o que falta neles não é resolução.
  - Cuidado: o b/16 antigo (sem a lei) rodou com o gerador antigo; a comparação b/16 × b/20 sem a lei mistura
    malha e código.
- **Prédio b/20 com a lei nas fachadas (PC, 2026-12-11):** 400 834 passos; 671 MLUPS em média (parte da
  rodada ficou lenta com a GPU cheia de outros programas; depois de reiniciar o PC voltou a ~1050).
  Notas do total: antigo U/V/W 80/89/90 (U_0125 85, U_esteira 71); Gousseau 79/48/36; VDI 79/80/75;
  X_w/b 1,59 (metades 1,66 / 1,53); ρ 0,994..1,003. Metades: antigo U 78 / 83.

  | rodada | antigo U | Gousseau U/V/W | VDI U/V/W | U_0125 | U_esteira | X_w/b |
  |---|---|---|---|---|---|---|
  | b/10 sem a lei (2 sementes) | 68,5 | 62/44/36 | 66,5/78,5/74 | 78 | 54 | 2,01 |
  | b/10 com a lei (2 sementes) | 74 | 69,5/47/40 | 72/79,5/79 | 74 | 63,5 | 1,77 |
  | b/16 com a lei | 80 | 75/47/41 | 78/81/84 | 83 | 69 | 1,83 |
  | b/20 sem a lei (Kaggle) | 80 | 78/51/26 | 79/80/78 | 85 | 71 | 1,69 |
  | b/20 com a lei | 80 | 79/48/36 | 79/80/75 | 85 | 71 | 1,59 |

  - **U satura em ~80 (protocolo antigo) a partir de b/16.** De b/16 para b/20 o U antigo não muda e o
    Gousseau U sobe 4. Em b/20, a lei nas fachadas quase não muda nada: o ganho dela em b/10 era corrigir
    a parede mal resolvida, e em b/20 a parede já está mais bem resolvida.
  - **V e W do Gousseau ficam em 44–51 e 26–41 em todas as resoluções:** não é a malha.
  - **Conclusão para o item 5:** um refino local até b/20 daria no máximo o que a b/20 inteira deu, que é o
    mesmo U da b/16 com a lei. Não vale construir o refino em 2 níveis para o AIJ. O erro que sobra (U 80 → 85,
    V e W) não vem da resolução. O suspeito principal é a turbulência de entrada: as razões σ são as mesmas de
    b/10 a b/20, e os ganhos corrigem só a amplitude, não as escalas (comprimento integral, espectro).
- Testes do vento depois do merge da correção do Kaggle: 74 passam.

## Turbulência de entrada: escalas integrais (2026-12-12; o usuário aprovou investigar)
- **Achado:** o gerador usa a fórmula do AIJ para o vento real, L_x = 100·(z/30)^0,5 m (L_y = L_z = L_x(10 m)/3),
  direto nos metros do túnel virtual (b = 10 m). O prédio do experimento (b = 0,08 m no túnel) corresponde a
  b ≈ 32 m no protótipo (1:400; uma fonte cita B = 32 m, H = 64 m, U_H = 4,49 m/s). Em semelhança geométrica
  a fórmula tem de ser aplicada na altura do protótipo e escalada de volta: L/b no túnel virtual =
  L_real(3,2·z)/(3,2·b) = 0,56 × o valor de hoje. A escala da meia-medida do Meng & Hibi (1998) não está na
  planilha; outra fonte cita 1:500, que daria 0,50. Fica 0,56 (1:400).
- **Medido no túnel vazio b/10** (calibração `_v3`, 3000 amostras a cada 2 passos depois de 2 passagens):
  no prédio, L_x/b de u = 2,9 / 5,9 / 8,3 a z = 0,125b / 1b / 2b (pedido em 2b: 8,1); L_y/b de u ≈ 1,3, de v ≈
  2,1, de w ≈ 1,1. O gerador entrega o que pede, e o que pede é ~2× maior que o do experimento. σw a 0,125b é
  ~1/3 do alvo (I_w 0,028 × 0,080), efeito da 1ª célula junto ao chão.
- **Teste (fixado antes de rodar):** `ESCALA_ENTRADA_AIJ = 0,56` (`--escala-entrada 0.56`), só no túnel do AIJ:
  escala no tempo (L_x) e em y, z do gerador × 0,56. Com escalas menores a turbulência decai mais antes do
  prédio, então a calibração é refeita do zero (rótulo `_esc`), depois perfil incidente e prédio b/10 com a
  lei nas fachadas, sementes 0 e 1. Comparar com o b/10 com a lei (U antigo 74, Gousseau 69,5/47/40,
  X_w/b 1,77). Ganho só acima do ruído entre sementes (V e W ±11–14 pontos). Critérios sem mudança.
- **Resultado b/10 com escalas × 0,56** (com a lei nas fachadas; sementes 0 / 1; antes, com escala 1,0, entre parênteses):
  antigo U 76 / 77 (74 / 74), U_0125 77 / 78 (~74), U_esteira 67 / 67 (63 / 64); Gousseau U 73 / 71 (69 / 70),
  V 58 / 48 (47), W 44 / 44 (40); VDI U 75 / 75, V 87 / 81, W 83 / 83; X_w/b 1,95 / 1,81 (1,74 / 1,79).
  - Todos os U sobem 2–4 pontos nas duas sementes, acima do ruído de U (±1). V e W sobem, mas dentro do ruído.
  - Piora: X_w/b 1,88 em média (passa de 1,9 com a semente 0). O portão do perfil incidente sem correção
    piora (σu 33% contra 22%): com turbilhões menores, a turbulência decai mais no caminho e a calibração
    não compensa tudo perto do chão (σu/σu_ref 0,67 na 1ª camada).
  - Fica opcional (`ESCALA_ENTRADA_AIJ = 1,0` por padrão) até o usuário decidir. A b/20 completa não foi
    repetida com 0,56.
- **Pendente (2026-12-12, decisão do usuário): validação b/16 com `ESCALA_ENTRADA_AIJ = 0,56`.** A rodada no
  Kaggle (calibração, incidente e prédio, `--rotulo _esc16 --escala-entrada 0.56 --passagens 26`, ~13,5 h
  numa T4, ~5,7 h na RTX 5070) foi cancelada para mesclar o trabalho no main. Até ela rodar, o fator fica
  desligado (1,0) e a b/10 é a única evidência. Comparar com a b/16 com a lei (U antigo 80, Gousseau 75/47/41,
  X_w/b 1,83).

## Turbulência de entrada: espectro (2026-12-16; o usuário abriu a frente)
Branch `claude/project-thread-me425c`, rodada no PC no worktree `.wale\`.

### Diagnóstico nos resultados que já existiam (só leitura dos JSON, `scripts/comparar_predio_aij.py`)
- **V e W não saem fracos: saem fortes demais.** Na b/20 com a lei nas fachadas, Σ|V_sim|/Σ|V_exp| é 1,3–1,5 na
  frente e nos lados; o V médio a |y| = 2b a 0,125b é −0,156 contra −0,077 medido (e piora com a malha: b/10
  −0,09, b/16 −0,13, b/20 −0,15). Sobre o telhado o escoamento não recola: U em x = 0,5b, z = 2,125b sai 0,15
  contra 0,61 medido (o experimento recola em X_r/b = 0,52, Gousseau et al. 2013). O W do telhado tem viés
  +0,06 e sinal errado em 40–50% dos pontos; atrás do prédio a descida é mais forte que a medida.
- **Leitura:** as camadas de cisalhamento das quinas (telhado e lados) se abrem demais e não recolam: bolhas
  grandes demais. A causa clássica é faltar turbulência de escala ~b e menor chegando às quinas.
- **Meta de referência corrigida:** Gousseau et al. 2013 (LES b/20, Smagorinsky 0,1, entrada pelo método de
  vórtices) tiraram q U/V/W = 0,90/0,78/0,71 e X_w/b 1,65 (exp 1,42). Os "67/52/35" da tabela do marco 4 são
  do XLB antigo (as funções de nota reproduzem esses números a partir do resultado do XLB), não do artigo.

### O gerador (antes desta frente)
- Em y e z o filtro é o de Klein et al. (2003), gaussiano, e não o exponencial de Xie & Castro (2008) que o
  texto citava: o ruído filtrado tem ~1% da variância abaixo de 2L (von Kármán: ~22%).
- No tempo, um AR(1) com a escala de u para os três componentes: v e w herdam ^xL_u. Na turbulência
  isotrópica ^xL_v = ^xL_w = ½·^xL_u.
- A zona de força gaussiana (σ = 0,3H = 0,6b) soma o mesmo d(y, z, t) em toda a zona: o ar que a atravessa
  recebe a média do sinal no tempo, um filtro de amplitude exp(−(2πσ/λ)²/2) (~8e-4 em λ = b, 0,17 em λ = 2b).

### Opções novas (padrão sem mudança, só no túnel do AIJ)
- `--filtro-entrada vk`: filtro em y e z cuja correlação é a de von Kármán, b = F⁻¹[√S], S(k) = (1 + 1,793(kL)²)^(−5/6),
  cortado em ±4L, com a mesma escala integral (teste: variância 1 e L ± 10%).
- `--t-vw f`: escala no tempo de Ψ2 e Ψ3 (v e a parte própria de w) = f × a de u.
- `--zona-congelada`: G só em x_c ± 3σ e um d por coluna x, com o atraso do transporte (x − x0)/U(z) (buffer
  circular; b/10 ~0,2 GB, b/16 ~0,7 GB; não cabe na b/20 da RTX 5070). Com d igual em todas as colunas a
  quantidade de movimento injetada é a mesma da zona comum (teste).
- `--zona-sigma`: σ da zona em H.
- `scripts/medir_entrada_aij.py`: séries no fim da zona e no centro do prédio (túnel vazio), σ, L_x (Taylor),
  L_y e frações da variância por faixa de λ, contra von Kármán com ^xL_u = 0,56 × fórmula do AIJ e
  ^xL_v = ^xL_w = ½·^xL_u.

### Medição no prédio, túnel vazio b/10 (ganhos v3 1/1,48/2,07, 8192 amostras a cada 2 passos, 5,8 min cada)
z = 2b, no centro do prédio (referência: σ u/v/w 0,180/0,137/0,117; L_x u 4,5b, v e w 2,25b; fração em λ < b
de von Kármán 0,15–0,16):

| variante | σu / σv / σw | L_x u / v / w (b) | L_y u / v / w (b) | λ < b u / v / w |
|---|---|---|---|---|
| atual | 0,156 / 0,132 / 0,127 | 6,1 / 6,5 / 5,7 | 1,1 / 2,1 / 1,2 | 0,000 / 0,000 / 0,000 |
| escala × 0,56 | 0,167 / 0,137 / 0,134 | 2,6 / 2,9 / 2,4 | 0,7 / 1,2 / 0,8 | 0,002 / 0,003 / 0,004 |
| filtro vk | 0,148 / 0,130 / 0,120 | 4,1 / 5,0 / 3,8 | 0,8 / 1,7 / 0,7 | 0,006 / 0,006 / 0,008 |
| t_vw 0,5 | 0,152 / 0,125 / 0,123 | 4,8 / 3,7 / 3,4 | 1,1 / 1,8 / 1,2 | 0,000 / 0,000 / 0,000 |
| zona σ 0,1H | 0,166 / 0,141 / 0,130 | 5,9 / 5,6 / 5,0 | 1,1 / 2,0 / 1,1 | 0,002 / 0,003 / 0,003 |
| × 0,56 + vk + t_vw 0,5 | 0,138 / 0,121 / 0,120 | 2,1 / 1,6 / 1,3 | 0,6 / 1,0 / 0,5 | 0,011 / 0,018 / 0,018 |

- **Em todas as variantes, quase nada abaixo de b chega ao prédio** (0–2%, contra 15–16% de von Kármán; parte
  disso é a malha: b/10 não carrega λ < ~0,5b). Junto ao chão (0,125–0,25b) o combinado chega a 3–7% em w.
- Hoje v e w chegam com ^xL ≈ 6b, ~2,7× o de referência. O t_vw 0,5 baixa para ~3,5b e mantém o u (4,8b ≈ 4,5b).
- No fim da zona σu é ~0,10 (0,05 com a zona estreita) e chega a ~0,16 no prédio: boa parte do u' é refeita
  pelo cisalhamento médio no caminho (por isso o L_x de u fica ~5–6b em quase todas).
- σw junto ao chão segue ~1/3 do alvo em todas (efeito da 1ª célula; já registrado em 12/12).

### Fila da madrugada (fixada antes de rodar; `scripts/rodar_vento_entrada_noite.py`, a pedido do usuário)
- Testes do vento novos; medição do espectro com a zona congelada (A e B abaixo, túnel vazio).
- Prédio b/10 com a lei nas fachadas, sementes 0 e 1, calibração e perfil incidente próprios de cada variante:
  **A** = escala × 0,56 + vk + t_vw 0,5 + zona congelada; **B** = vk + t_vw 0,5 + zona congelada (escala 1,0).
  Referência: b/10 com a lei (U antigo 74/74, Gousseau V 53/42, W 33/47, X_w/b 1,74/1,79).
- **Regra da b/16:** entre A e B, as que mantêm a média das duas sementes do U antigo ≥ 73 e X_w/b ≤ 1,9; dessas,
  a de maior média de Gousseau V + W. Se nenhuma passar, a b/16 não roda. b/16 com 26 passagens, checkpoint a cada hora.
- Critérios e notas sem mudança. Ganho em V/W só conta acima do ruído entre sementes (±11–14 pontos) ou se os
  números contínuos (U sobre o telhado, V a |y| = 2b, rms de W) melhorarem nas duas sementes.

### Resultado da madrugada (2026-12-17, PC, 00:45–02:55)
- **Espectro com a zona congelada** (túnel vazio b/10, z = 2b, frações da variância por faixa de λ: > 4b / 2–4b /
  1–2b / 0,5–1b / < 0,5b; von Kármán de referência 0,555 / 0,188 / 0,095 / 0,067 / 0,096):

  | variante | u | v | L_x u / v / w (b) |
  |---|---|---|---|
  | atual | 0,954 / 0,043 / 0,002 / 0 / 0 | 0,912 / 0,084 / 0,004 / 0 / 0 | 6,1 / 6,5 / 5,7 |
  | A: × 0,56 + vk + t_vw 0,5 + congelada | 0,604 / 0,254 / 0,111 / 0,030 / 0,001 | 0,456 / 0,307 / 0,169 / 0,064 / 0,003 | 2,0 / 1,2 / 1,0 |
  | B: vk + t_vw 0,5 + congelada | 0,672 / 0,218 / 0,088 / 0,021 / 0,000 | 0,559 / 0,278 / 0,120 / 0,041 / 0,002 | 3,2 / 2,3 / 1,9 |

  - **O espectro passou a bater com von Kármán até λ ≈ b.** Abaixo de 0,5b nada chega (limite da malha b/10). A zona
    congelada dobra a energia em 0,5–1b em relação à zona comum (combinado: 0,011 → 0,030 em u).
- **Prédio b/10** (com a lei nas fachadas; sementes 0 / 1; X_w/b pela função corrigida, ver abaixo):

  | rodada | antigo U | Gousseau U / V / W | X_w/b | U telhado x = 0,5b (exp 0,61) | incidente σ u/v/w ÷ alvo |
  |---|---|---|---|---|---|
  | b/10 com a lei (entrada atual) | 74 / 74 | 69/53/33 · 70/42/47 | 1,74 / 1,79 | 0,15 / 0,28 | 1,02 / 1,14 / 0,88 |
  | A | 72 / 72 | 67/60/39 · 66/54/41 | 2,31 / 2,10 | 0,17 / 0,18 | 0,77 / 0,90 / 0,87 |
  | B | 72 / 71 | 67/60/36 · 66/53/52 | 2,11 / 2,02 | 0,17 / 0,20 | 0,85 / 0,97 / 0,87 |

  - V do Gousseau sobe ~+10 pontos em média (53/42 → 60/54 e 60/53), W fica igual ou sobe um pouco: dentro do ruído
    entre sementes (±11–14), mas nas duas sementes e nas duas variantes.
  - **Piora:** U antigo −2 a −3 pontos (fora do ruído de U, ±1) e a esteira fica mais longa (X_w/b ~2,0–2,3, contra
    1,74–1,79; exp 1,42), com recirculação mais forte (U mínimo no eixo −0,17 a −0,21 contra −0,08). O telhado continua
    sem recolar (0,17–0,20 contra 0,61).
  - **Regra da b/16: nenhuma variante passou** (U antigo 72 e 71,5 < 73; X_w/b > 1,9). A b/16 não rodou.
  - **Leitura:** a entrada atual tem ~95% da energia de u em λ > 4b. Esse excesso de turbilhões grandes faz a esteira
    oscilar inteira e encurta a bolha média: o X_w/b "bom" de antes era em parte compensação. Com o espectro certo,
    sobra o que a malha b/10 não resolve (camadas cisalhantes das quinas, λ < 0,5b) e o σu que chega 15–23% abaixo do
    alvo (o ganho de u fica 1 pela regra da calibração única, e com v e w mais curtos o cisalhamento refaz menos u').
- **X_w/b, correção da função (definição minha):** em `_ent_as1` U ≈ 0 junto à face trocou de sinal no vórtice do
  canto e a função devolveu 0,10. Agora a busca do recolamento começa no mínimo de U. Nas rodadas antigas o valor não
  muda (conferido em fach, fachs1, esc, escs1, b16_fach, ent_a, ent_b); em `_ent_as1` passa a 2,10.
- **Diagnóstico B2 (fora da regra, só para separar os efeitos):** B com uma 2ª iteração dos ganhos dos três componentes,
  ganho_k / razão_k do incidente de B → 1,174 / 1,551 / 1,989 (`scripts/rodar_vento_entrada_b2.py`, `--ganhos`).
  Pergunta: com σu no alvo, a esteira volta e o ganho em V fica?
- **Resultado do B2 (2026-12-17, só a semente 0; o PC desligou às 03:25 no começo da semente 1, sem erro no log):**
  - Incidente com os ganhos 1,174 / 1,551 / 1,989: razões σ u/v/w 0,94 / 1,06 / 0,98 (B: 0,85 / 0,97 / 0,87). Portão sem
    a correção: U 9,8% e σu 26% passam (B: σu 35% falhava), ρ 0,23% falha.
  - Prédio b/10, semente 0: antigo U/V/W 76/94/90 (U_0125 80, U_esteira 65); Gousseau 72/57/44; VDI 73/88/83;
    **X_w/b 1,92** (metades 1,90 / 1,93); ρ 0,995..1,005.
  - Contra o b/10 com a entrada atual (sementes 0/1): antigo U 76 × 74/74, Gousseau U 72 × 69/70, V 57 × 53/42,
    W 44 × 33/47, U_esteira 65 × 63/64; X_w/b 1,92 × 1,74/1,79. Contra B: U volta (+4) e a esteira encurta
    (2,11 → 1,92), com o V do B mantido.
  - **Leitura:** a esteira longa de A e B vinha em boa parte do σu baixo, não do espectro. Com σu no alvo e o espectro
    de von Kármán, U melhora acima do ruído e V/W ficam no lado de cima do ruído; X_w/b fica 0,02 acima da meta de 1,9.
    Uma semente só: falta a semente 1 para confirmar.
- **Próximo passo preparado (fixado antes de rodar; `scripts/rodar_vento_entrada_b2_b16.py`):** semente 1 do B2 em b/10;
  se a média das duas sementes tiver U antigo ≥ 74 (não pior que a entrada atual) e X_w/b ≤ 2,0, a b/16 roda com os
  mesmos ganhos da b/10 (perfil incidente próprio e prédio com 26 passagens). Comparar com a b/16 com a lei
  (U antigo 80, Gousseau 75/47/41, X_w/b 1,83).
- **B2 semente 1 (2026-12-17, 09:34–09:53):** antigo U/V/W 73/90/90; Gousseau 68/52/55; VDI 72/83/84; X_w/b 2,00.
  Média das duas sementes contra a entrada atual (b/10 com a lei): antigo U 74,5 × 74; Gousseau U/V/W 70 / 54,5 / 49,5 ×
  69,5 / 47,5 / 40; X_w/b 1,96 × 1,77; U no telhado em x = 0,5b 0,20–0,22 × 0,15–0,28 (exp 0,61). V e W sobem 7–10 pontos
  na média (cada semente ainda dentro do ruído), U igual, a esteira 0,2b mais longa (acima da meta de 1,9).
  A regra passou (U 74,7 ≥ 74, X_w/b 1,96 ≤ 2,0): a b/16 começou às 09:53.
- **B2 em b/16 (2026-12-17, 09:53–14:45, semente 0; ganhos da b/10 sem recalibrar):**
  - Incidente b/16 (68 min): razões σ u/v/w 0,94 / 1,08 / 1,05 (b/16 com a entrada atual: 1,03 / 1,13 / 0,88). Portão
    sem a correção: U 7,9% e σu 16% passam (atual: 8,0% e 22%); ρ 0,36% falha como na atual (0,43%).
  - Prédio b/16, 26 passagens (224 min, 1029 MLUPS, ρ 0,993..1,006):

    | b/16 | antigo U/V/W | Gousseau U/V/W | VDI U/V/W | X_w/b | U telhado 0,5b (exp 0,61) |
    |---|---|---|---|---|---|
    | entrada atual (`b16_fach`) | 80 / 90 / 91 | 75 / 47 / 41 | 78 / 81 / 84 | 1,83 | 0,18 |
    | B2 | 81 / 95 / 94 | 78 / 61 / 53 | 80 / 86 / 89 | **1,68** | 0,19 |
    | metades do B2 | 81 / 81 | 78/60/62 · 78/62/45 | | 1,65 / 1,70 | |

  - Por região (`comparar_predio_aij.py`): V sobe na esteira (z = 0,125b: q 0,50 → 0,69; z = 1,25b: 0,50 → 0,81) e W na
    frente (0,70 → 1,00) e na esteira (0,42 → 0,57). Não muda: V nos lados junto ao chão (q 0,10 → 0,15, o desvio lateral
    ainda 30% forte), V a |y| = 2b (−0,139 × −0,077 exp) e o telhado, que segue sem recolar (W +0,05, U 0,19 × 0,61).
  - **Leitura:** em b/16 a entrada nova melhora tudo ao mesmo tempo: U +1/+3, V +14, W +12 pontos (as metades de V
    ficam ambas ~60, contra 47/46: acima do ruído; W varia 45–62 entre metades), e a esteira encurta para 1,68 (meta
    1,4–1,9; Gousseau 2013 LES 1,65). Os ganhos achados em b/10 valem em b/16 sem recalibrar (razões 0,94–1,08).
    O que falta (lados junto ao chão e telhado) é a separação nas quinas, não a entrada. Referência: Gousseau 2013
    LES b/20 tirou 90/78/71.

### Entrada nova como padrão do túnel do AIJ (2026-12-17; escolha do usuário)
- `tunel_warp`: `FILTRO_ENTRADA_AIJ = "vk"`, `T_VW_ENTRADA_AIJ = 0.5`, `ZONA_CONGELADA = True` e
  `GANHOS_ENTRADA_AIJ = (1,174; 1,551; 1,989)` (os do B2). Os ganhos fixos só valem com a entrada nova inteira e as
  escalas ×1 (`ganhos_fixos_aij()`); com eles, `calibrar` só grava o json (sem rodar) e as outras etapas não leem a
  calibração. Fora disso (ex.: `--escala-entrada 0.56`), calibra σv e σw como antes.
- `--entrada-antiga` (validar e medir) / `tunel_warp.entrada_antiga()`: volta à entrada e à calibração de antes,
  para refazer rodadas antigas. As filas da madrugada passam a usá-la (foram fixadas com a de antes).
- O módulo do produto (servidor, comprimento de mistura) não muda: as opções são só do túnel do AIJ.
- Memória da zona congelada: ~0,2 GB em b/10, ~0,7 GB em b/16, ~1,4 GB em b/20, ~6,5 GB em b/32 (cresce com
  1/Δ³). A b/20 numa T4 do Kaggle (14,0 GB de 15) provavelmente deixa de caber; na GPU alugada de 80 GB cabe.

### Frente das quinas (2026-12-17; fixado antes de rodar)
Com a entrada nova no padrão, o que falha é local: o telhado não recola e o V junto ao chão nos lados segue forte.
- **Diagnóstico pelas médias b/16 do B2** (`scripts/diagnosticar_quinas_aij.py`, eixo y = 0):
  - O prédio está alinhado com a grade (16 × 16 × 32 células): a voxelização não cria degrau nas arestas.
  - Telhado: só a 1ª célula (0,03b) tem U < 0 (mínimo −0,25 em x = −0,3b); da metade para trás U ≈ 0 nas duas
    primeiras células (0,03 e 0,09b), uma camada "morta", nem recirculação nem recolamento. U = 0,5 só a ~0,2b do
    telhado em x = 0..0,5b. No ensaio U já é +0,28 (x = 0) e +0,61 (x = 0,5b) a 0,125b, e W é negativo na metade de
    trás (−0,04 a −0,11; simulado ~0): a camada cisalhante do ensaio desce e recola, a simulada segue reta.
  - Leitura: a camada que se separa na aresta mistura pouco (cresce devagar e não arrasta o ar da bolha). A bolha
    do ensaio tem menos de 0,125b de altura (2 células em b/16): a malha é o limite de fundo, mas a mistura na
    camada depende também do ν_t. O Smagorinsky não se anula no cisalhamento puro, e nas células de borda (BGK) ele
    é calculado da Π_neq, que o bounce-back distorce na quina. O WALE do item 2 (b/10, entrada antiga) não mudou
    o telhado (U a 0,5b: 0,04 contra 0,05), mas nas células de borda ficava o Smagorinsky inteiro (o máximo dos dois).
  - Lados (x = 0): a bolha lateral é fina (0,16b a z = 1,25b; nenhuma a 0,125b) e V a |y| = 2b junto ao chão piora
    com a malha (b/10 −0,09, b/16 −0,14, b/20 −0,16; ensaio −0,08).
- **Código novo (opcional, padrão sem mudança):**
  - `Simulacao(cs_quina=...)`: as células de borda cujos links para fora vão todos para o sólido da máscara (faces,
    quinas e beirais do prédio; `borda = 2`) usam C_s próprio; o chão, o topo, a entrada e a fileira do prédio junto
    ao chão ficam como antes (`borda = 1`). None = o mesmo C_s, bit a bit (teste). `tunel_warp.CS_QUINA`,
    `--cs-quina`; `--cs` troca o C_s do túnel todo.
  - `--momentos` (prédio): grava também as médias de u_i² e do ν_t do Smagorinsky (pela Π_neq, a fórmula do kernel;
    teste contra numpy) na caixa das médias, para o diagnóstico (σu na camada cisalhante, ν_t na quina).
- **Fila** (`scripts/rodar_vento_quinas.py`, b/10, ~2,5 h): referência `_q0` com `--momentos` (deve repetir o
  `_ent_b2`); variantes `_qc05` (C_s 0,05 nas bordas do prédio), `_qw` (WALE no miolo) e `_qwc05` (WALE e piso 0,05
  nas bordas do prédio), sementes 0 e 1. Com WALE os ganhos da entrada são os do B2 (sem recalibrar) e o incidente
  roda de novo; `_qc05` usa o túnel vazio da referência (o vazio não tem prédio).
- **Regra da b/16 (média das duas sementes contra `_ent_b2`/`_ent_b2s1`):** U no telhado (x = 0,5b, z = 2,125b)
  ≥ referência + 0,10 ou Gousseau V + W ≥ referência + 5 pontos; e U antigo ≥ 73,5 e X_w/b ≤ 2,0. Das que passam,
  a de maior U no telhado roda em b/16 (26 passagens). Se o C_s menor nas bordas divergir (BGK com τ perto de ½), a
  variante conta como reprovada.
- **Resultado da fila (b/10, 2026-12-17 16:02–17:02 SP; a fila parou sem erro no começo de `_qws1`, com o PC ligado):**
  - `_q0` (referência com `--momentos`) repete o `_ent_b2` em todos os números: o núcleo é determinístico e os
    momentos não mudam o campo.
  - `_qc05` **divergiu** nas duas sementes no passo 15 568 (transiente). Com C_s 0,05 nas células de borda do
    prédio (BGK, τ perto de ½) fica instável, como o WALE puro no chão em 10/12. O Smagorinsky nas bordas é,
    antes de tudo, o piso de estabilidade do BGK. `_qwc05` (mesmo piso) não rodou.
  - `_qw` semente 0: antigo U/V/W 76/96/89; Gousseau 72/62/42 (ref. 72/57/44); X_w/b 1,95 (ref. 1,92); U no
    telhado a 0,5b 0,22 (ref. 0,20); X_r/b na 1ª célula 0,52 (ref. 0,67). Dentro do ruído; o telhado não muda.
  - **ν_t na quina não é anômalo** (`diagnosticar_quinas_aij.py`, b/10): ν_t/(U_H·Δ) = 0,011 na célula da aresta,
    0,014–0,018 na camada cisalhante e na 1ª fileira sobre o telhado, ~0,004 acima. A camada é turbulenta: σu/U_H
    0,35–0,46 a 0,05–0,25b do telhado. Então a hipótese "camada laminar por excesso de ν_t na quina" não se sustenta.
  - **Leitura:** mexer no SGS das quinas não recola o telhado (instável ou sem efeito). O U no telhado a 0,5b também
    não melhora com a malha (b/10 0,20; b/16 0,19; b/20 0,15). O erro que cresce com a malha é o V junto ao chão a
    |y| = 2b (−0,10 / −0,14 / −0,16; ensaio −0,08), que aponta para o chão e a parte baixa do prédio, não para as arestas.

### Frente do chão: V lateral junto ao chão (2026-12-18; escolha do usuário; fixado antes de rodar)
- **Dados que já existiam (b/10 e b/16 com a entrada nova, b/20 antiga), plano z = 0,125b:**
  - A |y| = 2b o V é forte demais e cresce com a malha; o U fica 10–15% abaixo do ensaio em todo x (−0,75 a 3,25b).
    O ângulo de desvio V/U em (−0,75b, 2b) é −0,29 (b/16) contra −0,16 no ensaio; a z = 1,25b ele quase bate
    (−0,075 × −0,065). Na frente (x = −0,75b, |y| = 0,25–0,62b) V já sai 25–35% forte em todas as malhas.
  - O ar perto do chão chega lento e com pouca mistura vertical: no túnel vazio, σw/alvo = 0,22 / 0,37 / 0,69 em
    z = 0,0625 / 0,125 / 0,25b (b/10) e 0,30 / 0,56 / 0,94 (b/16); a correção da entrada sobe U_in em 21–25% a 0,0625b.
  - Nas médias b/16 (a montante, longe do prédio) a 1ª célula fica 27% abaixo da lei log com o z0 da tabela e a 2ª,
    7% abaixo: é o **descasamento da camada log** típico de LES com modelo de parede amostrado na 1ª ou 2ª célula
    (Kawai & Larsson 2012 recomendam amostrar a ≥ 3 células). Ar lento e pouco misturado junto ao chão é desviado
    mais pelo mesmo gradiente de pressão do prédio (curvatura ∝ 1/U²).
- **Código (opcional, padrão sem mudança):** `Contornos.amostra_chao` (camada de amostra do iMEM; 2 = como sempre,
  bit a bit; sob beiral usa a mais alta com ar livre desde o chão), `tunel_warp.AMOSTRA_CHAO`, `--amostra-chao`.
  Testes: equilíbrio do canal log com amostra 2 e 3; beiral com amostra 4. `diagnosticar_quinas_aij.py` mostra o
  perfil junto ao chão contra a lei log e o σw.
- **Fila** (`scripts/rodar_vento_chao.py`, b/10, ~2 h): `_c3` e `_c4` (amostra na 3ª e na 4ª célula), cada uma com
  perfil incidente próprio (ganhos da entrada nova sem recalibrar) e prédio com 2 sementes. Melhora o chão se o erro
  médio de V a |y| = 2b (z = 0,125b) cair ≥ 0,02 sem piorar U antigo (≥ 73,5), X_w/b (≤ 2,0) e Gousseau V + W
  (no máximo −5). A b/16 fica para depois, com o resultado.
- **Resultado da fila do chão (b/10, 20/12 01:27–02:53 SP; sementes 0 / 1, contra `_ent_b2` / `_ent_b2s1`):**

  | | V a \|y\| = 2b, z = 0,125b (ensaio −0,077) | antigo U (média) | Gousseau V + W (média) | X_w/b (média) | 1ª célula do chão ÷ lei log | σw/U_H nas células 1 / 2 |
  |---|---|---|---|---|---|---|
  | amostra 2 (padrão) | −0,096 / −0,090 | 74,7 | 103,8 | 1,96 | 0,83 | 0,007 / 0,024 |
  | `_c3` (3ª célula) | −0,094 / −0,086 | 75,5 | 101,7 | 1,95 | 0,86 | 0,008 / 0,024 |
  | `_c4` (4ª célula) | −0,093 / −0,085 | 74,5 | 106,0 | 2,02 | 0,88 | 0,008 / 0,024 |

  - Amostrar mais alto reduz o descasamento da 1ª célula (de 17% para 12–14% abaixo da lei log) e tira V a 2b na
    direção certa nas duas sementes, mas só 0,002–0,005 de um erro de ~0,016: pouco. O σw junto ao chão não muda
    (continua 2–6× abaixo da tabela). As notas ficam dentro do ruído; `_c4` passa de 2,0 em X_w/b.
  - **A regra fixada estava mal posta:** ela usava a média com sinal dos erros de V nos 9 pontos a 2b, que na
    referência já era só −0,016 (os erros de sinais opostos se cancelam), então nenhuma variante poderia cair 0,02.
    A leitura acima usa a comparação por semente, que tira o ruído comum.
  - **Leitura:** a altura da amostra do chão explica uma parte pequena do V lateral. O que fica é a turbulência
    vertical que falta junto ao chão (σw), que o modelo de parede não cria. A amostra fica opcional e desligada.

## Curva acerto × tempo (2026-12-20; pedido do usuário, roda no Colab; fixado antes de rodar)

Pergunta: quanto acerto se perde ao baratear a conta, para escolher o nível `rapido` (meta proposta em 18/12:
≤ 2 min por caso na 5070 e ≥ 80% de acerto no AIJ). Script `ferramentas/curva_acerto_tempo.py`, notebook
`ferramentas/colab/curva_acerto_tempo.ipynb`.

- Alavancas: malha (b/10, b/12, b/16), domínio (padrão 5/15/5/6 H e reduzido 3/8/3/4 H, com
  `validar_vento_nucleo_aij.py --margens`; o reduzido mantém a caixa das médias, 3 H de esponja e bloqueio
  ~1,9%) e passagens (6, 14, 26 = 2 de transiente + média). Cada rodada também dá a nota da primeira metade da
  média, como ponto a mais.
- Grade (da mais barata à mais cara): b10_red_p14, b10_red_p6, b12_red_p14, b16_red_p6, b16_red_p14,
  b10_pad_p26, b12_pad_p14; mais a b/16 padrão com 26 passagens do PC (17/12) sem rodar de novo.
- O `incidente` (correção do perfil de entrada) roda uma vez por malha e domínio e não entra no tempo do caso:
  é propriedade do túnel, não do prédio.
- Métrica principal: a da comparação com o Jifto (|U,V| a 1,25 m nos 60 pontos, |P − O| ≤ 25% de |O| ou
  ≤ 0,08), também por região; guarda Gousseau U/V/W e X_w/b. O tempo vai para a 5070 pela razão de MLUPS
  (tempo × MLUPS da rodada ÷ 1028, a 5070 no caso inteiro na b/16 de 17/12; o núcleo puro faz ~2000).

### Resultado (2026-12-20, Colab L4; o usuário parou antes das 2 rodadas com domínio padrão)

Sem A100 disponível, rodou numa L4 (~545 MLUPS no caso inteiro, metade da 5070, que faz 1028; 1ª compilação do
núcleo 4 min). A 1ª tentativa caiu porque o notebook não instalava o xlb (corrigido). Tempo = só o prédio,
convertido para a 5070 pela razão de MLUPS; o `incidente` (1,5 a 8 min na 5070) fica à parte, uma vez por túnel.

| rodada (domínio reduzido, semente 0) | média | 5070 (min) | acerto 1,25 m | Gousseau U/V/W | X_w/b |
| --- | --- | --- | --- | --- | --- |
| b/10, 6 passagens | 4 | 1,1 | 87% | 69/50/36 | 2,05 |
| b/10, 14 passagens | 12 | 2,6 | 85% | 70/54/29 | 1,98 |
| b/12, 14 passagens | 12 | 5,4 | 87% | 72/65/48 | 1,98 |
| b/16, 6 passagens | 4 | 6,9 | 82% | 73/52/55 | 1,74 |
| b/16, 14 passagens | 12 | 16,1 | 87% | 76/48/38 | 1,64 |
| b/16 domínio padrão, 26 (PC, 17/12) | 24 | 224 | 90% | 78/61/53 | 1,68 |

Jifto: 73% em 12 s e 71 s; 63% em 2 s. Leitura: o acerto do pedestre fica em 82–88% de 1 a 16 min (cada ponto
vale 1,7%, então essas diferenças estão no ruído de uma semente) e o domínio padrão soma ~3 pontos a 7–15× o tempo.
A esteira (X_w/b, meta 1,4–1,9) pede b/16: b/10 e b/12 dão ~2,0 com o domínio reduzido. W fica fraco na b/10.
Proposta: nível rápido = b/10 + domínio reduzido + 6 passagens (≤ 2 min, ≥ 80%); nível padrão = b/16 + domínio
reduzido; o domínio padrão só na validação. Falta confirmar com mais sementes antes de levar ao módulo.

## Casos A a G do AIJ: interface comum (2026-12-20; issue #21)

O usuário pediu validar o vento nos casos A a G do guia do AIJ (H a L são de dispersão; M não tem dados). Antes
tudo era o caso A fixo no código; agora cada caso é um `aij.CasoAIJ` e o túnel recebe o caso:

- `aij.CasoAIJ`: `geometria(b)` (vértices, faces em m, vento em +x), `entrada(b)` (perfil para
  `Tunel.entrada_dados`), `conjuntos` (nome → CSV com x_b, y_b, z_b, U, V, W), `arquivo_entrada`, `u_h_tunel` e
  `z_ref_b` (velocidade de referência), `verticais` (conjuntos que dão o W de Gousseau), `pedestre` (conjunto do
  acerto a 1,25 m), `direcao` (270° = vento de oeste no túnel), `simetria_y` (média com o espelho em y),
  `caixa_b` (onde se guardam as médias), `regioes`. `aij.caso("A")` devolve o caso; `aij.CASOS` lista os prontos.
- `tunel_warp.tunel_aij`, `tunel_vazio_aij`, `tunel_predio_aij`, `caixa_medias`, `pos_predio` e `notas` têm
  `caso=None` (= A). `validar_vento_nucleo_aij.py --caso X` e `curva_acerto_tempo.py --caso X`; os arquivos
  do A continuam com os nomes de antes, os outros levam `_casoX` (a curva vai para `resultados/vento/curva_casoX/`).
- **O caso A não mudou:** geometria, entrada, caixa, pontos interpolados e notas iguais bit a bit ao código
  anterior em b/10 e b/16, domínio padrão e reduzido (conferido na CPU com campos sorteados; a simulação usa o
  mesmo caminho de código). Teste: `testes/test_vento_casos_aij.py` (CPU).
- Ganhos fixos da entrada (`GANHOS_ENTRADA_AIJ`) valem para todos os casos: corrigem a perda do gerador e da zona
  de força, não o perfil. Num caso com outro perfil, a etapa `incidente` mostra no portão se ainda servem.

### Como acrescentar um caso do AIJ (guia para o Codex e as outras IAs)

1. **Dados** (`testes/referencias/aij/caso_x/`, pasta do Codex): planilha original + `converter.py` que gera
   CSV com colunas `x_b, y_b, z_b, U, V, W` (coordenadas em b, velocidades em m/s do túnel, eixo x no sentido
   do vento) e o perfil de entrada `z_b, U, su, sv, sw`. `LEIAME.md` com origem, sha256 e o que cada aba é.
   Se o guia der velocidades já normalizadas, use `u_h_tunel = 1.0`.
2. **Caso** (`motor/arara/modulos/vento/aij.py`, ou um arquivo `aij_caso_x.py` importado no fim de `aij.py`):
   escreva a geometria (uma função `b → (v, f)`, caixas como `aij.predio`; vários prédios = vértices e faces
   juntos), monte o `CasoAIJ(...)` com `pasta=PASTA / "caso_x"` e acrescente em `CASOS`. Para vento oblíquo,
   gire a geometria e os pontos para o vento ficar em +x (não mude `direcao`, que é a do túnel) e ponha
   `simetria_y=False`. Confira se `caixa_b` cobre todos os pontos com folga de 0,5b.
3. **Teste na CPU** (em `testes/test_vento_casos_aij.py`, com o fixture `na_cpu`): o túnel monta, todos os pontos
   caem no ar (`aij.em_ar`) e dentro da caixa, e `pos_predio` + `notas` rodam com campos sorteados.
4. **Rodar** (GPU, com o ok do Arthur, ou no Colab): `validar_vento_nucleo_aij.py incidente --caso X --passo 1
   --margens 3 8 3 4` e depois `predio` com os mesmos argumentos (b/10 reduzido, ~2 min na 5070); a malha b/16
   reduzida para o número que vale. Ou `curva_acerto_tempo.py rodar --caso X`.
5. **PR** com `Closes #<n>`, os números (acerto a 1,25 m, Gousseau U/V/W, tempo) e a comparação com o que a
   literatura tem para o caso (`docs/pesquisa/`).

## Casos B a E do AIJ no túnel (2026-12-20; pedido do usuário: "rodar os casos de B a G")

`aij_casos.py` monta um `CasoAIJ` por caso, arranjo e direção a partir dos dados limpos (`caso_<x>/limpo/`):
B (1), C (arranjos 0D/1D/2D × 0°/22,5°/45° = 9), D (0°/22,5°/45° = 3; a 0° também as 33 fibras), E (antes/depois ×
16 direções = 32). Nomes "B", "C-0D-22.5", "D-45", "E-ac-112.5" (`aij_casos.nomes()`).

- Escala: L (o "b" do código) = H/2 da altura de referência (B 0,20 m, C 0,20 m, D 0,25 m, E 60 m), L = 10 m no
  túnel virtual; H = 20 m como no A. No C-2D as margens usam a altura dos blocos (`altura_dominio_b`), não a do
  bloco central dobrado (senão 65 M células em b/10).
- Direção: geometria e pontos girados para o `flow_dir` do `directions.csv` ficar em +x (os sentidos de giro do C
  e do D são opostos; vêm do repositório de origem, QUESTIONS.md Q1/Q2). Simetria em y só a 0° com geometria simétrica.
- Entrada: `approach_flow.csv`; onde falta σv/σw, σv = 0,75σu e σw = 0,5σu; onde só há k, σu do k com essas razões
  [hipótese, ESDU 85020]. u'w' como no A (lei log até H/2, constante até H, zero no topo da tabela).
- Pontos escalares (termistor do C e D; razões do E, normalizadas por U a 15,9 m em escala real): nota `escalar`
  = acerto de |ū|/U_ref (módulo do vetor médio 3D) contra o medido, |P − O| ≤ 25 % ou ≤ 0,08, mais R e viés.
  O termistor mede a velocidade escalar média (inclui a turbulência): |ū| tende a ficar abaixo nas esteiras.
  Próximo passo possível: √(|ū|² + 2k) com os momentos (`--momentos`).
- Malha grossa: pontos abaixo do centro da 1ª camada de ar (D a 0,02H = 0,4 m em b/10) sobem para ele; pontos com
  sólido no estêncil (junto às paredes) usam só as células de ar (`aij.interpolar_ar`). O caso A não muda (nenhum
  ponto nessas condições; conferido de novo, igual bit a bit).
- Custo em b/10 reduzido na 5070 (estimado pelas células e 1028 MLUPS): 6 passagens = B 1 min, D 13 min, E 2 h,
  C 2 h 50 (os C girados passam de 30 M células: o bloqueio de 3 % alarga o domínio); 5,1 h ao todo (14 passagens:
  12 h). Fila: `ferramentas/rodar_casos_aij.py rodar B D E C` (retoma só se o JSON tem as mesmas passagens e
  margens; arquivos com `_p<passagens>`; um `incidente` por túnel vazio de mesma forma e origem, porque a correção
  é medida em x = 0 e a distância de desenvolvimento muda com o domínio; resumo em
  `resultados/vento/casos_aij/resumo_p<N>.md`). Revisão do Codex no PR #32.
- Fora por enquanto: F (Shinjuku; a geometria de 10 MB não está no git e o ensaio é em escala real, com o modelo
  elevado 10 m) e G (faixa de árvores: precisa de um modelo de vegetação porosa, issue #25).

## Ruas estreitas: vento fraco nos casos D e E (2026-12-21; pedido do usuário)
- **Sintoma:** nos termistores do D e do E o Arara dá ~1/3 da velocidade medida (D-0: |ū|/U_ref 0,12 em b/10 e 0,17 em
  b/16, contra 0,40; OpenFOAM 0,28), e o Jifto acerta 38–53% na mesma resolução relativa. No C (blocos de 20 células)
  vai bem.
- **Achado:** a lei de parede das fachadas (item 3) só vale onde os 9 vizinhos do lado da parede são sólido. A fileira do
  chão e a do beiral ficam no bounce-back, então uma quadra de 2 células de altura não recebe a lei em célula nenhuma.
  Células de fachada até 5 células do chão que recebem a lei (contagem na voxelização, domínio reduzido):

  | caso | b/10 | b/16 |
  |---|---|---|
  | A | 64% | 70% |
  | C-0D-0 | 72% | 75% |
  | D-0 | 1% | 28% |
  | D-22.5 | <1% | 12% |
  | E-ac-225 | 4% | 11% |

  As ruas do D ao longo do vento (0,025 m) têm 2 células em b/10: todo o ar delas encosta numa parede sem lei. Por isso
  o teste `--sem-fachada` (D-0 12% → 9%) não descartava as paredes: no D a lei quase não existia.
- **Sobre o relatório do Gemini** (`vento-aij/relatorio_gemini_lbm_les.md`, arquivos do projeto): a troca do BGK por uma
  colisão regularizada já está no núcleo desde o começo (miolo regularizado recursivo; o BGK só nas células de borda).
  A amostra do chão na 4ª célula já tinha sido testada, e a lei log abaixo do centro da 1ª célula diminui a velocidade.
- **Código (opcional, padrão igual bit a bit):** `Simulacao(fachada="toda")`, `tunel_warp.FACHADA = "toda"`,
  `--fachada-toda`. Cada célula encostada no prédio impõe τ (Reichardt) em cada face sólida, com os links que de fato
  batem nela: correção = −6w(c − s/W)·u_w, M·u_w = F − τ (contas em `_corrigir_muro`). Não cria massa e a pressão não
  entra na tensão. Os links que só tocam uma aresta deslizam ao longo dela (área zero); os cantos ficam no bounce-back.
- **Testes (CPU):** com τ = 0, o vento uniforme numa rua de 1, 2 e 6 células entre quadras de 2 células não perde nada
  (10⁻⁴), e com a lei só nas faces planas perde mais da metade; massa e repouso; igual à lei plana num canal sem quinas.
- **Rodadas (fixado antes de rodar; b/10, domínio reduzido, 6 passagens, semente 0):** D-0 e C-0D-0 com
  `--fachada-toda` (rótulo `_ft`). Confirma se |ū| médio nos termistores do D-0 subir de 0,12 para ≥ 0,25. Só vira padrão
  se, além disso, o C-0D-0 não cair mais de 5 pontos (76%) e o caso A mantiver as notas dentro do ruído.
- **D-0 com `--fachada-toda` (b/10, GPU, 580ba5a):** |ū| nos termistores 0,124 → 0,157 (medido 0,400), R 0,37 → 0,78,
  acerto 12% → 6%. Não passa no critério (≥ 0,25): as paredes distorciam o padrão, mas não são o freio principal.
- **C-0D-0 com `--fachada-toda`:** acerto 75,8% → 70,8% (exatamente no limite de 5 pontos; as metades da mesma rodada
  diferem 6), R 0,949 → 0,953, viés −0,023 → −0,019. Custo: MLUPS 1041 → 851 (−18%).
- **Por camada** (`ferramentas/diagnosticar_ruas_aij.py`): do 2º quarto do bairro em diante, U médio nas ruas ~0 a 0,1
  (k = 1 e 2) contra 0,4–0,55 logo acima dos telhados (k = 4); σu 0,03–0,07 e σw 0,02–0,03 dentro das ruas. O vento
  acima do bairro está certo e não desce. ν_t/(U_H·Δ) no topo das quadras 0,002–0,004; a conta l²|∂U/∂z| com l = κz
  daria ~5–10× mais. Leitura [hipótese]: com 2 a 3 células a LES não resolve os turbilhões que trocam ar com a rua, e o
  Smagorinsky (C_s 0,10) não os substitui: falta mistura, não sobra dissipação (o contrário do relatório do Gemini).
- **Bairro periódico na CPU (quadra de 2 células, lei em tudo; |ū|/U_topo a 0,2 h, rua ao longo / transversal):** C_s
  0,05 a 0,4 não muda nada de útil (0,02–0,05); κz em toda a altura 0,14/0,09; κz só até 5 células 0,16/0,08; até 3
  células 0,06/0,04; até 2, nada. A quadra de 4 células dá 0,11/0,07 (não é gabarito).
- **Código (opcional):** `mistura_ate`, `tunel_warp.MISTURA_CHAO`, `--mistura-chao CELULAS`: comprimento de mistura κ(z + z0)
  até essa altura, caindo ao C_s no dobro dela; o resto do túnel segue LES.
- **Próximas rodadas (fixado antes de rodar; D-0 b/10, 6 passagens, com `--fachada-toda`):** `--mistura-chao 5` (_ftm5),
  `--mistura-chao 3` (_ftm3) e `--cs 0.05` (_ftc05, a hipótese contrária). Mesmo critério de antes; a que passar vai ao
  C-0D-0 e ao A.
- **Resultado das 3 rodadas (GPU, fd17963): a hipótese da mistura caiu.** |ū| nos termistores (sem → com):
  0,157 (`_ft`) → 0,119 (`_ftm5`) e 0,128 (`_ftm3`), com R 0,78 → 0,71 e 0,70. A mistura extra freia o ar logo acima
  dos telhados (3º quarto, k = 5: U 0,64 → 0,32 e 0,22) em vez de levar velocidade para baixo. O bairro periódico da CPU
  apontava o contrário: ele é puxado por força e não tem a torre. `--cs 0.05` divergiu no passo 12 696, então a hipótese
  da dissipação ficou sem teste no D. `--mistura-chao` fica desligada e não é recomendada.
- **O que a geometria mostra:** os 66 termistores ficam a até 0,16 m da torre (0,0625 × 0,0625 × 0,25 m), na zona em que o
  vento que desce pela torre alimenta as ruas [hipótese]. O "b" do código é H/2 = 0,125 m, então a torre tem só 5 células
  de largura em b/10 e 8 em b/16; o prédio do A tem 10 em b/10. A malha do D equivalente à b/10 do A é a b/20.
- **Ressalva na comparação com o Jifto:** a velocidade dele é dividida pelo vento livre dele mesmo na altura do sensor e
  multiplicada pelo perfil do ensaio; a do Arara é dividida só por U_H. No túnel vazio, o Arara tem 75% do perfil nessa
  altura, e esse erro só conta contra o Arara. "Mesma resolução, logo não é a malha" não está provado. A malha é a única
  mudança, fora a lei em todas as faces, que aumentou a velocidade (b/10 → b/16: 0,12 → 0,17).
- **D-0 em b/16 com `--fachada-toda` (GPU, fd17963, 1721 s):** |ū| nos termistores 0,173 → 0,198 (metades 0,187 e
  0,209), R 0,59 → 0,80, acerto 12% → 9% (2 termistores). Não passa no critério (≥ 0,25). Ao longo do vento 0,195 →
  0,260, cruzamentos 0,140 → 0,217, transversais iguais (0,17).
- **O alvo de 0,400 não é o de |ū|:** nos 33 pontos do D-0 medidos com os dois instrumentos (contando o espelho em y), a
  fibra dá |Ū| = 0,298 e √(|Ū|² + 2k) = 0,377, e o termistor, 0,400 (tudo ÷ U_H). O termistor inclui a turbulência. A
  comparação certa da b/16 é 0,198 contra ~0,30 (|ū|) e ~0,24 contra 0,40 (com a turbulência): faltam ~35 a 40%, não 50%.
  O critério de 0,25 tinha sido fixado contra o 0,400 e fica registrado como não cumprido.
- **Malha:** com a lei em tudo, 0,157 (b/10) e 0,198 (b/16); uma reta no tamanho da célula daria ~0,27 na malha infinita
  [só 2 pontos, e as metades da b/16 diferem 12%: indicação, não prova].
- **D-0 em b/20 com `--fachada-toda` (GPU, fd17963; 49,3 M células, túnel vazio 88 min + prédios 68 min, pico de 11,5 dos
  12,2 GB):** |ū| 0,180 (metades 0,178 e 0,182), R 0,76, acerto 6%; com a turbulência, 0,226. Contra b/16: ao longo 0,244
  (era 0,259), transversais 0,148 (0,168), cruzamentos 0,201 (0,217). A queda de 0,018 é do tamanho do ruído da b/16
  (metades a 0,022), então conta como "não melhorou". A extrapolação para ~0,27 acima não se confirmou. Ressalvas: uma
  rodada por malha, e cada malha tem a própria correção do perfil de entrada.
- **Refinamento local perto dos prédios: abandonado.** Regra fixada antes da rodada: abaixo de 0,205, não programar. A b/20
  no túnel todo indica o teto aproximado de uma caixa fina b/20. A diferença que resta (0,18 × 0,30 em |ū|) não parece vir
  da malha até b/20. Pista seguinte: o vento que chega junto ao chão (75% do perfil no túnel vazio) [hipótese]; mesmo
  corrigido em proporção, daria ~0,24, então explicaria só uma parte.
- **Vento junto ao chão (diagnóstico sem GPU, regra fixada antes de ler os números):** o sensor do D (0,04b) cai na 1ª
  célula em toda malha rodada (0,4 em b/10; 0,64 em b/16; 0,8 em b/20) e o do E também (0,67 em b/10); os do A (1,25) e do
  C (2,0), que vão bem, não. `ferramentas/diagnosticar_chao_aij.py` relê os sensores pela lei log da 2ª e da 3ª célula e
  divide pelo déficit do túnel vazio. A causa está no chão se isso levar o |ū| do D-0 (fibra, medido 0,298) a ≥ 0,25 em
  b/16 e b/20, com R ≥ 0,7. Senão, a frente é encerrada com a limitação registrada.
- **Resultado (22/12, CPU, D-0 com `--fachada-toda`; |ū| da fibra, medido 0,298):**

  | leitura | b/10 | b/16 | b/20 |
  |---|---|---|---|
  | atual | 0,157 | 0,198 | 0,180 |
  | lei log da 2ª célula | 0,136 | 0,185 | 0,171 |
  | lei log da 3ª célula | 0,270 | 0,222 | 0,198 |
  | lei log da 3ª célula ÷ déficit do vazio | 0,363 | 0,290 | 0,251 |

  - **A leitura na 1ª célula não é a causa:** a 2ª célula não sobe nada, e o ganho da 3ª encolhe com a malha (em b/10 ela já
    está a 0,25b, acima dos telhados de 0,2b).
  - **A regra não aponta causa clara.** Só a 3ª célula ÷ déficit passa de 0,25, e em b/20 por 0,001; com a 2ª, 0,241 e
    0,216. Além disso, a regra tinha um erro: o déficit (0,77 a 0,79 na altura do sensor) vem do túnel vazio SEM a correção
    da entrada, e as rodadas com prédios já usam a entrada corrigida (×1,26 a 1,34 ali). Dividir de novo pode contar a
    correção duas vezes; vale como teto.
  - **O vento chega fraco ao bairro:** antes da 1ª quadra, a 0,05b, U é 0,41 a 0,43 (tabela 0,59) nas três malhas, mesmo com
    a entrada corrigida. Parte é o próprio bairro freando o ar; sem o vazio com a correção no D não dá para separar.
  - **O que falta é a componente ao longo do vento:** |U| 0,12 a 0,13 contra 0,22 (R 0,92 em b/16 e b/20); |V| 0,09 a 0,11 contra 0,13.
    O desenho do escoamento está certo e a intensidade não.
  - Controle: o C-0D-0 (sensor na 2ª célula, 1,04 da tabela no vazio) dá 0,415 contra 0,437 medido, R 0,95.
  - O E-ac-225 ficou fora: remontado na CPU, o túnel sai com ny 269 (267 na GPU) e origem 1 m fora em y, e os sensores são
    lidos na célula errada (|ū| 0,174 contra 0,194 no JSON da rodada, que é o que vale). Suspeita: arredondamento da
    voxelização na borda do modelo [não localizado]. `pos_predio` agora para com erro se a caixa das médias não for a do
    túnel remontado (vale também para o `refazer --device cpu`). D-0, C-0D-0 e E-bc-225 saem iguais nos dois.
- **Frente encerrada com a limitação registrada (escolha do Arthur: encerrar se não houvesse causa clara).** Em bairro denso
  (quadras baixas, ruas da largura de poucas células), o vento do pedestre sai ~35 a 40% fraco no D-0, em qualquer malha até
  b/20. O padrão relativo (onde venta mais ou menos, R ~0,8 com `--fachada-toda` em b/16) é mais confiável que o valor.
  Prédio isolado (A, B) e quadras altas com ruas largas (C) não têm esse erro. Descartados: WALE, mistura junto ao chão, Cs
  menor (diverge), malha até b/20 e leitura na 1ª célula. Se a frente voltar, o próximo teste é o D-0 vazio com a entrada
  corrigida (GPU), para ver se o déficit junto ao chão some antes do bairro.
- **Decisão técnica:** `--fachada-toda` e `--mistura-chao` ficam desligadas por padrão. A primeira melhora o padrão do
  vento no D (R ~0,8 nas duas malhas), mas não passou no critério, o C-0D-0 ficou no limite e o A não foi rodado.

## Caso F do AIJ no túnel (Shinjuku, #33)

- `aij_casos.nomes("F")` lista 16 direções, de `F-0` a `F-337.5`. A fila aceita `rodar F`. A primeira montagem
  baixa o STL da revisão Eddy3D indicada em `testes/referencias/aij/eddy3d/LEIAME.md`, confere o SHA256 e guarda
  em `resultados/vento/aij/F/geometry.stl`. A listagem e os outros casos dispensam o download.
- O STL e os pontos limpos já estão em escala real (modelo 1:800). Subtrai-se 10 m de ambos. Para o chão plano
  do túnel, os vértices subterrâneos ficam em z = 0 e as faces inteiramente no chão saem antes do espelhamento.
  H = 225 − 10 = 215 m, L = H/2 = 107,5 m. A malha b/10 equivale a 10,75 m reais por célula. Pontos abaixo
  de 5,375 m são amostrados na primeira camada, com contagem em `z_levantados`.
- Campo (208 medições) e túnel (264 a 5, 9 e 20 m) ficam em conjuntos distintos na mesma direção. Quatro
  direções só têm campo. A nota `escalar` usa apenas os termistores do túnel. Os anemômetros de campo têm
  nota própria, `escalar_campo`, a única disponível nessas quatro direções.
- O perfil de entrada também desce 10 m. Descartam-se alturas não positivas antes do ajuste logarítmico.
  A primeira amostra válida passa a 10 m (4,5 m/s) e a última a 390 m. A referência publicada de 500 m
  fica a 490 m acima do chão. O interpolador mantém 10 m/s de 390 a 490 m por hipótese.
- CPU, b/10 reduzido, 16 direções entre 6.693.512 e 8.252.792 células. Interpolação finita nas 472 medições
  com campo uniforme. Em Shinjuku, b/10 serve apenas para testar a montagem e o pós-processamento.
  Ruas estreitas e edifícios baixos podem desaparecer nessa malha, e a primeira camada abrange boa parte
  dos pontos de pedestre. Para validar a física, usar b/16 ou mais fina e conferir a sensibilidade à malha.
