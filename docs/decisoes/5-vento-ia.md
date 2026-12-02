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
