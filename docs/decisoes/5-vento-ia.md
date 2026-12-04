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
  otimiza.servidor --porta`, PYTHONPATH=src): respondeu `/geradores` e `/gerar` (prédio) e desligou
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
  de kernels (`<cache do Warp>/otimiza_xlb/<assinatura>`); (3) a numeração dos contornos é zerada a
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
