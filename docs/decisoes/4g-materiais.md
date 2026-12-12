# Etapa 4g — biblioteca de materiais e construções

Plano aprovado em 2026-12-10 (ordem das metas e nome 4g). 4g1 pronta (seção 7). Objetivo: o usuário troca o material de fachadas,
paredes, vidros, pisos, forros e coberturas, e todos os módulos (sol e luz, térmico, UTCI,
carbono/custo, otimizador) passam a responder a essa troca.

## 1. Como o código está hoje (o ponto de partida)

| onde | o que existe | limitação |
|---|---|---|
| `nucleo/cena.py` `Variante` | por face: `refletancia` (visível) e `transmitancia` (τ do vidro); por variante: `fator_solar` | não há λ, ρ, c, α solar nem ε por face |
| `servidor/protocolo.py` `materiais_de` | `materiais: {"fachada": {"rho": 0.5}, "vidro": {"tau": 0.64, "fs": 0.42}}`, **um valor por rótulo** | não dá para ter duas paredes diferentes no mesmo prédio |
| `modulos/termico/rc.py` | `CONSTRUCOES` fixas (genéricas do Honeybee) para parede, cobertura, piso no solo, piso interno; `U_VIDRO = 1,688`; `α = 0,65`; `ALFA_INT` e `TAU_FS` fixos | **trocar o material hoje não muda nada no térmico** |
| `modulos/termico/conforto_externo.py` | UTCI com ρ do piso 0,25 fixo e T das superfícies = T do ar | piso externo (grama × asfalto) não muda o UTCI |
| `carbono_custo/fatores.json` | repete as mesmas camadas do `rc.py` com o fator de carbono | duas tabelas que precisam andar juntas à mão |

Conclusão: a física já está pronta para receber materiais (o RC já é multicamadas por
elemento, com λ, ρ, c, α), o que falta é **o dado vir da cena em vez de constantes**.

## 2. O que o jifto faz (lido do jifto 1.5.1 instalado, só leitura)

A biblioteca do jifto está embutida em `jifto.UI.Core.dll` (JSON) e aparece na janela
**Assets** ("a biblioteca de materiais, objetos e gradientes, com um painel de propriedades do
item escolhido; um material arrastado para um objeto na viewport é atribuído a ele").

- 51 materiais de **superfície** em categorias: solo/natureza (grama, solo, areia, água, 13
  classes de uso do solo), pedras, metais, revestimentos (concreto, reboco, cerâmica, tijolo…),
  madeiras, vidros (Glass, Tinted, Low-E, Frosted, Double); mais árvores e postes.
- Campos de cada material: `Albedo`, `Reflectivity`, `VisibleTransmittance`, `DaylightModel`
  (1 = vidro transparente, 2 = difuso/fosco), `Opacity`, `RunoffCoefficient` (drenagem),
  `EvaporativeFraction` (resfriamento por evaporação), `HexColor` e miniatura.
- Constantes globais no núcleo: `SurfaceEmissivity`, `SolarAbsorptance`,
  `PersonShortwaveAbsorptivity`, `PersonLongwaveEmissivity`.
- O terreno é "pintado" por modificadores (Material, Pad, Path…), cada um com seu material.
- **Não há camadas, λ, ρ, c, U, capacidade térmica nem inércia**: o jifto é de microclima e
  luz, não de envoltória. Ou seja, nele o material é só a "pele".

O que vale copiar: a experiência (biblioteca com categorias, miniatura e cor, painel de
propriedades, arrastar para o objeto) e a ideia de propriedades de superfície para o chão
(albedo, evaporação). Os **valores** do jifto são dado de um produto comercial: servem de
conferência, os nossos saem de fontes abertas e citáveis no TCC (mesma regra das paletas, 4f3).

## 3. Embasamento técnico (as fontes de cada número)

- **ABNT NBR 15220-2** (revisão de 2022, ISO 6946:2017 modificada): R e U de componentes,
  Rsi/Rse, câmaras de ar, CT (capacidade térmica). A edição de 2005 trazia também atraso
  térmico φ, fator solar de opacos e tabelas de λ, ρ, c e de α/ε por cor; conferir o que ficou
  na edição vigente (não tenho o texto final, só o projeto de 2021).
- **ISO 13786**: propriedades dinâmicas (admitância, atraso térmico, fator de decremento) pelo
  método matricial a partir das camadas; é o jeito correto de calcular a "inércia".
- **ABNT NBR 15575-1/-4/-5 (emenda de 2021)**: procedimento simplificado. Paredes: U ≤ 2,5
  W/m²K (zonas 3–8; zonas 1–2 até 3,7 se α ≤ 0,6), CT ≥ 130 kJ/m²K (zonas 1–7); cobertura com
  limites de U por α; vidros por área e fator solar. Pede U e CT calculados pela NBR 15220-2.
  Curitiba = zona 1. Números do projeto de emenda; conferir no texto publicado.
- **INI-C / INI-R (Inmetro, PBE Edifica)**: usam as mesmas grandezas (U, CT, α de parede e
  cobertura, FS e transmitância visível dos vidros, sombreamento).
- **LabEEE/UFSC**: Weber et al. (2017), *biblioteca de componentes construtivos brasileiros*
  para o EnergyPlus (66 componentes, U e CT, modelo equivalente que preserva os dois);
  Morishita et al. (2010), *catálogo de propriedades térmicas de paredes e coberturas* (U, CT,
  fator de calor solar). São o gabarito das nossas construções brasileiras.
- **Dornelles (2008, USP)**: absortância solar medida de tintas brasileiras por cor; a fonte
  para α (o parâmetro que mais pesa no clima quente).
- **ASHRAE Handbook Fundamentals (cap. 26)** e o **EnergyPlus** (`Material`: espessura, λ, ρ,
  c, absortância térmica ε, solar α, visível; `WindowMaterial:SimpleGlazingSystem`: U, SHGC,
  VT); as **construções genéricas do Honeybee**, que já usamos e já validamos (4b).

## 4. Modelo de dados proposto (três níveis)

1. **Material** (uma camada): nome, categoria, λ (W/mK), ρ (kg/m³), c (J/kgK), fonte;
   opcionais: kgCO₂e/kg e custo (substitui a lista de `fatores.json`).
2. **Acabamento** (a pele, como o jifto): α solar, ε onda longa, ρ visível, cor; opcionais:
   escoamento e fração evaporativa (para o chão).
3. **Construção** (o que o usuário escolhe): camadas (material + espessura, de fora para
   dentro), acabamento externo e interno. Calculados automaticamente: R, U (NBR 15220-2), CT,
   atraso φ e fator de decremento (ISO 13786), massa por m², carbono por m².
4. **Vidro** (construção própria): U, FS (SHGC), τ visível, ρ visível; opcional τ solar.

Arquivos: `src/arara/nucleo/materiais.json` versionado e editável (como o `fatores.json`), com
"fonte" em cada linha; o usuário pode apontar o seu próprio arquivo.

Atribuição, do mais simples ao mais fino:
- **por papel** (fachada, cobertura, piso, vidro…): padrão da cena, igual ao de hoje;
- **por objeto** no Rhino (etiqueta UserText `arara.construcao`, sem alterar a geometria, como
  a aba Cena): permite duas paredes diferentes no mesmo prédio;
- **como gene** do otimizador (`Categorico` "construção da fachada" ∈ lista): o ganho grande
  para o TCC, o otimizador escolhe o material junto com a forma.

Protocolo v1 só por acréscimo: `materiais` continua aceitando `rho`/`tau`/`fs` e passa a aceitar
`{"fachada": {"construcao": "bloco_ceramico_14"}}`.

## 5. Metas (cada uma com sua validação, como manda o CLAUDE.md)

| meta | entrega | validação (critério de pronto) |
|---|---|---|
| **4g1** biblioteca e cálculo | `materiais.json` (≈40 materiais, ≈25 construções brasileiras, ≈8 vidros) e `arara/nucleo/materiais.py` (U, CT, φ, decremento) | U e CT contra o catálogo do LabEEE e os exemplos da NBR 15220 (dif. ≤ 2%); φ e decremento contra a solução analítica da ISO 13786 |
| **4g2** térmico lê a construção (por papel) | `rc.py` monta a rede a partir da construção da cena; o padrão passa a ser a construção brasileira | com as genéricas do Honeybee, a validação 4b contra o EnergyPlus dá **o mesmo número**; 3 construções brasileiras (bloco cerâmico, concreto maciço, drywall com lã) contra o EnergyPlus com a mesma tolerância da 4b |
| **4g3** várias construções por prédio | construção por face; o RC passa de 5 elementos fixos para K grupos por variante | parede dividida em 2 construções contra o EnergyPlus |
| **4g4** superfícies externas | α, ε e ρ do chão e do entorno no UTCI e no sol e luz (hoje ρ do piso = 0,25 fixo) | contra o Ladybug (refletância do solo no Outdoor Solar MRT) |
| **4g5** otimização e normas | gene de construção; métricas `termico.u_parede`, `ct_parede`, `alfa_parede`, `u_cobertura`, `nbr15575_simplificado` (usáveis como restrição); carbono/custo lendo a mesma biblioteca | teste do otimizador escolhendo a construção num caso de resposta conhecida; conferência manual da NBR 15575 em 2 casos |
| **4g6** interface | aba **Materiais** no painel (categorias, miniatura e cor, tabela de propriedades com U/CT/φ calculados na hora, atribuir ao objeto/layer), componente **Construção** no GH | conferência no Rhino, como nas etapas anteriores |

Ordem sugerida: 4g1 → 4g2 → 4g5 (já dá para otimizar material no TCC) → 4g3 → 4g4 → 4g6.

## 6. Cuidados

- Nada disso toca o vento nem a pasta principal do PC enquanto a rodada do Kaggle estiver de
  pé: o trabalho fica no branch da nuvem e só vai para o PC quando o Arthur liberar.
- **Padrão = construções brasileiras** (decisão do Arthur, 10/12). Proposta, a confirmar na 4g1
  com as fontes: parede de bloco cerâmico rebocado, cobertura de telha cerâmica com laje de
  concreto, piso de laje de concreto com contrapiso, vidro simples incolor de 6 mm (as do
  modelo de referência da NBR 15575/INI-R, se a escolha delas se confirmar adequada).
- Consequência: térmico e carbono/custo **mudam de número** em relação aos resultados de hoje.
  As genéricas do Honeybee continuam na biblioteca, e os testes de validação 4b contra o
  EnergyPlus passam a pedi-las explicitamente, então a validação já feita continua valendo.
  Os gabaritos e as conferências no Rhino que usam o padrão serão refeitos.
- Nenhum pacote novo: é cálculo em PyTorch sobre o RC que já existe.

## 7. 4g1 feita (2026-12-10): biblioteca e cálculo

- `nucleo/materiais.json`: 36 materiais (NBR 15220-2:2005 Tab. B.3), 20 acabamentos (α e ε da
  Tab. B.2), 20 construções (17 brasileiras + 4 genéricas do Honeybee iguais às do `rc.py`),
  6 vidros, câmaras de ar (Tab. B.1) e Rsi/Rse (Tab. A.1). Cada linha tem `fonte`; `a_conferir`
  marca o que não deu para conferir na fonte (vidro incolor 6 mm e duplo incolor: valores
  típicos; pintura "alumínio"; vidro do Honeybee). Sem pacote novo, só a biblioteca padrão.
- Padrões (decisão do Arthur): parede de bloco cerâmico 9 cm rebocado (P8 do LabEEE, U 2,59,
  CT 145), cobertura de telha cerâmica + câmara + laje 10 cm (C4, U 2,05, CT 238), piso no solo
  e piso interno de laje com contrapiso e cerâmica, vidro simples incolor 6 mm.
- `nucleo/materiais.py`: `Biblioteca.carregar()`, `construcao(id)`, `vidro(id)`, `padrao(el)`.
  `Construcao`: `transmitancia()`, `capacidade_termica()`, `atraso_nbr()` (expressões 10–15),
  `fator_solar_opaco()`, `iso13786()` (decremento, atraso, admitância e κ1 interna),
  `camadas_homogeneas()` (o que o RC vai usar na 4g2), `resumo()`.
- Três formas de construção: `camadas`; `secoes` (método das seções da NBR; R e CT por média
  harmônica ponderada pela área, como no Anexo C); `equivalente` (U e CT do catálogo →
  revestimentos reais + duas faces do material do bloco com a capacidade que falta + câmara
  com a resistência que falta, método de Weber et al. 2017). As seções viram camadas
  homogêneas multiplicando λ e ρ·c por fatores únicos (mantém Rt, CT e a ordem).
- Convenções: U de parede com fluxo horizontal (Rsi 0,13), de cobertura e piso com fluxo
  descendente (0,17, verão, como o catálogo); Rse 0,04. A camada externa das expressões 13–15
  é a 1ª camada com massa da seção de maior área (assim batem C.1 e C.2).
- Pegadinhas da norma lida (cópia OCR): a expressão 11 é φ = 0,7284·√(Rt·CT) (igual à 10); a
  Tab. B.1 veio com linhas e colunas trocadas (conferida pelo catálogo do LabEEE e pelos
  exemplos); no C.2 a área Aa impressa (0,0038) está corrompida: 0,0057 reproduz o Rt e o CT
  impressos, que concordam entre si. O C.3 (tijolo de 6 furos) ficou de fora: as áreas
  impressas não fecham.
- Validação (`testes/test_materiais.py`, 21 testes, < 1 s, gabaritos em
  `testes/referencias/materiais/gabaritos.json`): NBR 15220-2 Anexo C.1 e C.2 (Rt, RT, U, CT,
  B0, B1, B2, φ: todos dentro do arredondamento impresso; C.1 U 3,338 × 3,34, φ 3,29 × 3,3;
  C.2 U 3,319 × 3,32, φ 1,80 × 1,8); 5 coberturas do catálogo do LabEEE (U ≤ 0,6%, CT ≤ 0,1%);
  modelo equivalente de Weber (U 2,66 × 2,68); ISO 13786 contra diferenças finitas independentes
  (1 mm × 60 s): transmitância periódica ≤ 0,3% e atraso ≤ 0,01 h em 4 construções (concreto
  10 cm 2,80 h, telha + laje 4,74 h, bloco cerâmico 2,65 h, parede do Honeybee 7,51 h).
- Pendências: conferir os valores `a_conferir` (catálogo de vidros com vidros comuns, NBR
  15220-2 vigente de 2022); absortância medida da Dornelles (2008) por cor; ρ visível dos
  acabamentos (4g4).

### 4g1b — biblioteca ampliada (2026-12-10, pedido do Arthur: "o máximo, com fonte confiável")

- Total: **381 materiais, 19 acabamentos, 64 construções, 270 vidros**, todos com `fonte`.
- NBR 15220-2:2005 Tab. B.3 inteira (76 materiais nossos; ficaram fora só as linhas sem calor
  específico legível na cópia: argila expandida solta, areias úmidas, palha, borrachas).
- Catálogo do LabEEE completo: 17 paredes (P1–P17) e 16 coberturas (C1–C16; a C17 tem o U
  ilegível). Blocos e lajes pré-moldadas pelo método equivalente (reproduzem U e CT do
  catálogo); as homogêneas (C1, C4, C7–C9, C12, C13) são calculadas pelas camadas e conferidas.
  Quando o núcleo é maciço (P17, tijolo maciço) o equivalente vira uma camada só com λ e ρ
  ajustados (ρ 1620 × 1600 da cerâmica). C16: o catálogo imprime telha metálica de 0,6 cm, mas
  a CT só fecha com 0,6 mm.
- EnergyPlus (`scripts/importar_energyplus_materiais.py` → `nucleo/materiais_energyplus.json`,
  gerado, incluído pela biblioteca via `"incluir"`): 306 materiais do ASHRAE Handbook of
  Fundamentals 2005 (com absortâncias quando o dataset traz), 9 construções leve/média/pesada
  do ASHRAE (sem divisórias e mobiliário), 12 paredes compostas do ASHRAE 1145-RP e 207 janelas
  do LBNL (U, SHGC, τ solar e visível; ρ visível da lâmina externa).
- 60 vidros do catálogo CB3E/ABIVIDRO 2015 (Cebrace e Guardian, monolíticos e laminados),
  transcritos em `data/materiais/cb3e_vidros_2015.csv`; 7 linhas conferidas numa segunda
  leitura independente (teste).
- Os dois vidros `a_conferir` foram resolvidos pelo EnergyPlus: incolor 6 mm = Sgl Clr 6mm
  (U 5,778, FS 0,819, τv 0,881; o "valor típico" estava certo); duplo incolor = Dbl Clr
  6mm/13mm Air (U 2,67, FS 0,703, τv 0,781). Os outros 2 de antes (verde, controle solar)
  saíram, porque estão no CB3E completo.
- Validação nova: ASHRAE 1145-RP, Rt das camadas × R médio publicado das 12 paredes (≤ 1,4%);
  26 equivalentes do LabEEE reproduzem U e CT; coerência física de todos os vidros
  (τ_sol ≤ FS). 29 testes, < 1 s.
- Pendente: as construções do ASHRAE não têm α externo (o dataset não traz); a 4g2 vai precisar
  de um α padrão ou de um acabamento para elas.

## 8. 4g2 — o térmico lê a construção (2026-12-10, código pronto; falta rodar no PC)

- `rc.Conjunto` (imutável): camadas de cada elemento, α externa (parede, cobertura), α interna
  de cada elemento, U do vidro, τ_sol/FS do vidro e FS (None = o da variante).
  `rc.HONEYBEE` = as constantes antigas (as da validação 4b); `rc.conjunto_de(ids)` monta a
  partir da biblioteca; `rc.padrao()` = construções brasileiras. Câmara de ar vira camada com
  λ = d/R e ρ = c = 0 (o RC já trata ρ·c·d < 1000 como só resistência). Construção sem α
  externa (as do ASHRAE) usa 0,65 (`ALFA_PADRAO`, a das genéricas do Honeybee).
- `rc.montar_zonas(..., conjuntos=)`: um para todas, um por variante ou None (= padrão).
  Variantes com o mesmo conjunto dividem a rede; grupos com redes de tamanhos diferentes são
  montados à parte e juntados completando os modos com zeros (λ = 0, sem entrada nem saída),
  o que é exato (teste: lote misturado = cada um sozinho).
- **Vidro**: sem vidro escolhido, o RC continua com o Generic Double Pane do Honeybee e o FS da
  variante, porque é o mesmo vidro que o sol e luz usa por padrão (τ 0,64, FS 0,42). Trocar o
  vidro padrão mexe na luz natural também: fica para quando luz e térmico usarem a mesma
  biblioteca (4g4). Com vidro escolhido, o RC usa U, FS e τ_sol/FS dele.
- Cena: `Variante.construcoes` ({"parede", "cobertura", "piso_solo", "piso_interno", "vidro"} → id).
  Protocolo (por acréscimo): `materiais.construcoes = {...}`; ids e tipos conferidos na
  chegada (`ErroProtocolo`); vidro escolhido troca também o FS e o τ visível da variante
  (o `rho`/`tau`/`fs` explícitos continuam mandando).
- Testes (em `testes/test_termico_rc.py`; precisam do PyTorch e do Warp, rodam no PC): a
  validação 4b passa `conjuntos=rc.HONEYBEE`; HONEYBEE = constantes antigas; camadas do RC
  com o mesmo Rt e CT da biblioteca; lote misturado = separado; sentido físico (bloco sem
  isolante aquece mais que o Honeybee em Curitiba; vidro simples esfria menos); módulo e
  protocolo. Validação contra o EnergyPlus: `scripts/gerar_ref_rc_construcoes.py` (Python do
  Ladybug Tools) gera `testes/referencias/rc/eplus_rc_construcoes.json` com o padrão
  brasileiro e um conjunto leve (drywall + forro de gesso), casos A e B, climatizado e
  livre; o teste usa as mesmas tolerâncias da 4b.
- Pendente na 4g5: o carbono_custo ainda tem as camadas do Honeybee em `fatores.json`.

### 8.1 Rodado no PC (RTX 5070, 2026-12-11): piso adiabático em espelho

- Primeira rodada: 5 de 6 casos passaram; o leve_A falhou na evolução livre (rms 1,23 °C, limite
  0,8). **Causa: não era a convecção.** Pondo no RC os coeficientes de convecção do próprio
  E+ hora a hora (externos e internos), o rms só caiu para 1,00; céu, sol pelas janelas,
  discretização do gesso e câmara de ar batem. A diferença era o piso "adiabático": no E+ a face
  de baixo da laje fica na temperatura da face de cima (espelho, conferido nas saídas: as duas
  faces diferem ≤ 0,35 °C), e o RC usava fluxo zero embaixo. Com o E+ refeito com isolante
  R = 100 sob a laje (fluxo zero), o mesmo RC dava rms 0,56 no leve_A e 0,47 no br_A. Na
  construção leve o piso é quase toda a massa da sala, então o efeito aparece ali.
- Decisão do Arthur: o RC passa a tratar o piso adiabático como espelho ("pavimento sobre
  outro igual"), sem mudar o gabarito. A 1ª forma tentada (laje ligada à sala pelas duas faces,
  metade da área cada) é exata para laje simétrica, mas quebrou a 4b A: o piso interno do
  Honeybee é muito assimétrico (forro acústico + câmara embaixo, concreto em cima) e o
  aquecimento foi a +54%. Ficou a forma equivalente que trata a assimetria:
  `rc.plano_neutro` acha, no regime de 24 h (ISO 13786, as duas faces na mesma temperatura), o
  plano de menor fluxo dentro da laje; o RC usa só a parte acima dele, com fluxo zero no plano.
  Laje simétrica: o plano é o meio (= as duas faces com metade da área). Laje do Honeybee:
  ficam 8,75 dos 10 cm de concreto; laje brasileira: 7,4 dos 15,5 cm.
- O mesmo corrige a massa dobrada das lajes entre andares: a geometria conta 2× a área (as
  duas faces) e cada face agora enxerga só a sua parte da laje, então a massa conta uma vez.
- Antes → depois (livre rms °C; carga total): 4b A 0,49 → 0,44 (+2,0% → +3,3%; aquecimento
  +10% → +17%, limite 25%); 4b B 0,45 = 0,45; br_A 0,68 → 0,49 (−1,5% → +2,2%); br_B 0,37 =;
  leve_A 1,23 → 0,63 (−7,2% → −2,7%); leve_B 0,54 =. Casos B não têm piso interno.
- Subpassos de 10 min: adotados depois (aprovados pelo Arthur), ver 8.2.

### 8.2 Subpassos de 10 min (2026-12-12)

- `rc.SUBPASSOS = 6`: Euler implícito com Δt = 600 s (o timestep padrão do E+/Honeybee), mesmas
  matrizes simétricas e método modal. θ_e e a troca com o céu são interpoladas linearmente
  dentro da hora entre o valor do EPW da hora anterior e o da hora (como o E+); θ_solo é mensal.
  Sol e cargas internas ficam constantes na hora (o nosso sol já é a média da hora e as agendas
  do E+ são horárias). O termostato age em cada subpasso; a saída horária é a média dos 6
  (= a saída "Hourly" do E+). Nenhuma tolerância nem gabarito mudou.
- Antes → depois (carga total vs E+; aquecimento; livre: rms °C):
  | caso | total | aquecimento | resfriamento | livre rms (Δmédia) |
  |---|---|---|---|---|
  | 4b A | +3,3% → +2,0% | +17,0% → +12,6% | +2,0% → +1,0% | 0,44 → 0,42 (−0,17 =) |
  | 4b B | +1,5% → +0,2% | +19,4% → +16,0% | −1,0% → −2,0% | 0,45 = 0,45 (−0,28 =) |
  | br_A | +2,2% → +1,8% | −0,2% → −0,7% | +5,6% → +5,3% | 0,49 → 0,44 (+0,00) |
  | br_B | +3,2% → +3,5% | +4,7% → +4,8% | −2,3% → −1,3% | 0,37 → 0,30 (−0,03) |
  | leve_A | −2,7% → −2,8% | −9,0% → −9,3% | +1,4% → +1,5% | 0,63 → 0,52 (+0,16) |
  | leve_B | −5,0% → −3,1% | −4,9% → −3,6% | −5,3% → −2,3% | 0,54 → 0,44 (+0,10) |
- Kernel: a parte constante na hora (sol, cargas, solo) é somada uma vez por hora; nos
  subpassos entram só θ_e, céu e termostato. O estado modal fica na memória local da thread
  (`NM_MAX = 64` modos; a pior combinação da biblioteca tem ~31) e o lançamento usa blocos de 32
  (o laço no tempo é sequencial por thread; espalhar as variantes por mais multiprocessadores
  rende ~1,7×). Tempo de `simular` (climatizado + livre) com V = 960 (48 × 20) na RTX 5070,
  medido com outro processo de vento ocupando a GPU: 0,94 s → 1,21 s (~1,3×). Sem os dois
  ajustes do kernel, os 6 subpassos custavam ~5×.
- Não adotado (não aprovado): subpassos de 10 min com saída média da hora e θ_e interpolada
  como o E+; melhora 0,05–0,15 de rms em todos os casos.

## 9. 4g5 (otimização e normas), feito na noite de 2026-12-12; rodado no PC: 100 testes dos 9 arquivos afetados passam (o GA acha o ótimo da enumeração)

- **Métricas novas no termico** (sem clima, sem GPU; `Termico._construcoes`): `u_parede`,
  `ct_parede` (pela NBR 15575-4: sem o lado de fora de um isolante com λ ≤ 0,065 e R > 0,5),
  `atraso_parede`, `alfa_parede`, `u_cobertura`, `alfa_cobertura`, `u_vidro`,
  `nbr15575_simplificado` (1/0) e `nbr15575_folga` (menor folga relativa; usar como restrição ≥ 0).
  Zona em `opcoes.termico.zona_bioclimatica` (padrão "1" = Curitiba; aceita 1–8 de 2005 e
  1R…6B de 2024) e `h_ventilacao_atico_cm` (FT). No protocolo: campo `"termico"` (acréscimo).
- **Norma** (`nucleo/normas.py`): parede U ≤ 2,7 (zonas 1–2) ou 3,7/2,5 conforme α ≤/> 0,6;
  CT ≥ 130 (zonas 1–7); cobertura U ≤ 2,3 (1–2), 2,3/1,5 por α (3–6), × FT com α 0,4 (7–8).
  Fontes: projetos de emenda 1 da NBR 15575-4/-5 (LabEEE, 2020–21) e resumo da emenda de
  12/2025 (12 zonas da NBR 15220-3:2024). **A conferir no texto publicado da ABNT.**
  Conferência manual em 2 casos (`testes/test_normas.py`).
- **Gene de construção**: o gerador nativo `predio` ganhou os categóricos `construcao_parede`,
  `construcao_cobertura`, `construcao_piso_solo`, `construcao_piso_interno` e `vidro`
  ("padrao" + ids da biblioteca; as ASHRAE ficam fora do gene por não terem α nem fator de
  carbono). Modo GH: `"construcoes"` opcional em cada geometria, sobre `materiais.construcoes`.
  O painel já mostra categóricos (4f5); escolher só algumas opções fica para a 4g6.
- **Carbono pela biblioteca**: `carbono_custo` usa a construção de cada variante (padrão =
  brasileiras, as mesmas do térmico): massa de cada material (`Construcao.massas`, média por
  área das seções; o equivalente preserva a massa) × fator (`fatores.json`, seção
  `biblioteca`: por id do material, senão pela categoria). Fontes: Tavares & Bragança (2016,
  índices brasileiros: argamassa 0,34, cerâmica 0,17, concreto 0,12, fibrocimento 0,72,
  madeira 0,11, vidro 0,99, plásticos 5,02, aço 2,73, alumínio 10,19) e ICE (resumo da v4.1)
  onde não há dado brasileiro (placa de gesso 0,39, lãs 1,28/1,35, EPS 3,29, XPS, PU, OSB,
  compensado, betume). Vidro, construções honeybee_* e elementos trocados pelo usuário
  continuam nas camadas de `construcoes` (resultado igual à 4d). Material sem fator → erro
  claro. **Muda o padrão do carbono incorporado** (antes Honeybee): sala 6 × 8 × 3 m,
  parede 87,8 → 42,3 kgCO2e/m², cobertura 57,2 → 29,8, piso no solo 53,2 → 50,2.
  Pendentes: o vidro da biblioteca não tem camadas (carbono do vidro fica o duplo 6 mm);
  custo continua por elemento (R$/m², ordem de grandeza), não por construção; o aço da
  estrutura segue o ICE (1,55) e o da biblioteca o índice brasileiro (2,73).
- **Otimizador**: teste de resposta conhecida (mínimo carbono com a NBR 15575 atendida, GA
  contra a enumeração das 22 × 17 combinações) em `testes/test_genes_construcao.py`.

## 10. 4g3 — várias construções no mesmo prédio (2026-12-12, aprovado pelo Arthur)

- **Cena**: `Variante.construcao_face` (F,) índice em `Variante.construcoes_face` (ids), −1 = a
  construção do elemento. Só fachada opaca e cobertura (pisos e vidro por face ficam fora).
  `zona.grupos_de(v)` dá os grupos ("parede:id", "cobertura:id"); face com a mesma construção
  do elemento não vira grupo. Protocolo (acréscimo): `"construcao": id` em cada malha de
  fachada/cobertura (ida e volta em `malhas_de_variante`). Gerador nativo: genes
  `construcao_parede_N/L/S/O` (orientação real da normal, depois de girar).
- **RC**: cada grupo é mais um elemento da rede (`Conjunto.extras`, mesmas regras do tipo) com a
  sua área e um canal de entrada próprio para o sol absorvido (α do grupo × irradiância só das
  faces do grupo; `zona.irradiancias` soma por grupo). O kernel recebe o nº de entradas como constante de compilação (não
  é mais fixo em 10; um kernel por nº, ver 10.1); lotes com grupos diferentes completam modos e entradas com zeros (exato).
  A arquitetura (rede linear, matriz simétrica, modal, um thread por variante) não muda.
- **Norma e métricas**: U e α ponderados pela área (NBR 15575-4, paredes com características
  distintas); CT = a menor entre as paredes (cada uma precisa atender; interpretação nossa).
- **Carbono**: cada grupo com a construção dele × a sua área; custo pelo tipo (R$/m²).
- **Validação**: `testes/test_construcao_por_face.py` (tudo por face = parede escolhida; lote
  misturado = separado; U/α/CT e carbono à mão; protocolo) e o caso "misto" do EnergyPlus
  (N/S bloco cerâmico, L drywall com lã, O concreto 10 cm; A e B) em
  `test_construcoes_da_biblioteca_contra_energyplus`, mesmas tolerâncias da 4b.

### 10.1 Rodado no PC (RTX 5070, 2026-12-12)

- 1ª rodada: misto_A falhou (livre Δmédia +0,42 °C, limite 0,4; resfriamento 2234 × E+ 1812).
  O agrupamento estava exato (4 fachadas por grupo = a mesma parede como base, bit a bit; áreas e
  irradiâncias por grupo somam o total). Rodando à parte no E+ "todas as paredes em drywall" e
  "todas em concreto": o drywall batia, o concreto não (RC 2764/2725 × E+ 3291/1793). **Causa:
  defeito do script do gabarito, não do RC.** No `construcao_hb`, numa construção de **uma camada
  só** (concreto 10 cm) a camada 0 é também a última, e o α interno (0,5) sobrescrevia o externo
  (0,725). O E+ usa o α da camada de fora na face externa e o da de dentro na interna, então as
  duas faces ficavam com 0,5. Conferido nas saídas do E+: sol absorvido nas paredes = 20 118 kWh,
  α efetivo ≈ 0,47. Correção: camada única vira duas metades iguais (mesma condução e massa), a de
  fora com o α externo e a de dentro com o interno. br/leve não mudam (várias camadas; gabarito
  idêntico, conferido caso a caso). Todo concreto, caso A, depois da correção: RC 2764/2725 ×
  E+ 2843/2686 (total −0,7%).
- Depois (climatizado; livre Δmédia e rms °C): misto_A aquecimento 2245 × E+ 2291, resfriamento
  2234 × 2126, total +1,4%, livre +0,05 / 0,56; misto_B 3895 × 3721, 1214 × 1232, +3,1%,
  −0,01 / 0,34. br/leve como na 8.1/8.2.
- Kernel: com o nº de entradas lido do array na execução, o laço nas entradas (dentro do laço dos
  modos) deixou de ser desenrolado e o RC ficou ~25% mais lento (960 variantes sem grupos: 0,31 →
  0,39 s). Agora `rc._kernel_rc(n)` gera um kernel por nº de entradas (`wp.static`, em cache):
  0,32 s, resultado idêntico. Tempo da 4f5 (`scripts/medir_nativo.py`, sala 48 × 20, só sol_luz):
  1,95 s.

## 11. 4g4 — superfícies externas (2026-12-12; rodado no PC, ver 11.1)

- **O que muda**: o acabamento do chão externo (α/ρ solar) entra no UTCI ao ar livre. Antes o
  ρ do chão era 0,25 fixo para todo ponto (`conforto_externo.RHO_PISO`, o padrão do Ladybug).
  Agora `mrt_externa(..., rho_piso)` aceita um ρ por pessoa: a parcela refletida pelo chão
  (½·fe·GHI) é multiplicada pelo ρ do chão debaixo de cada ponto. O resto da conta (céu, corpo,
  sombra) não muda; ρ = 0,25 reproduz o resultado anterior bit a bit.
- **De onde vem o ρ**: `materiais.json` → `acabamentos` (já existiam os de fachada). Acrescentados
  os de chão: grama 0,25, vegetação densa 0,2, água 0,15, piso de concreto externo 0,3, asfalto
  envelhecido 0,15 (Page & Lebens, "Climate in the UK", via IES VE, tabela 1). Ordem: `rho_solo`
  do acabamento; se faltar, 1 − α; sem acabamento, 0,25.
- **Como se escolhe**: protocolo (acréscimo) `materiais[rótulo]["acabamento"] = id` vale para
  todas as malhas do rótulo; `"acabamento": id` numa malha vale só para ela (ganha do rótulo).
  Cena: `Variante.acabamento_face` (F,) índice em `acabamentos_face`, −1 = sem acabamento. O
  gerador nativo só aceita no nível do rótulo (sem gene ainda; fica para a 4g6).
- **O que não muda**: a refletância visível do sol_luz continua por rótulo (os acabamentos não
  têm ρ visível); a refletância do chão na matriz do céu continua 0,2; o térmico interno (RC) não
  usa o chão externo.
- **Validação**: `scripts/gerar_ref_mrt_solo.py` (Python do Ladybug Tools) roda o
  `OutdoorSolarCal` (céu 1, corpo 1) com `floor_reflectance` 0,085/0,15/0,25/0,30 e grava
  `testes/referencias/curitiba/mrt_solo_ladybug.json` (MRT, UTCI e % de conforto).
  `testes/test_superficies_externas.py`: MRT contra o Ladybug (1e-4 °C), UTCI de campo aberto por
  acabamento (tolerâncias da 4a), protocolo/padrão e a leitura dos acabamentos de chão.

### 11.1 Rodado no PC (RTX 5070, 2026-12-12)

- Gabarito gerado com o Python do Ladybug Tools (`C:\Program Files\ladybug_tools\python`), sem
  mudar o script. % de horas no LB (conforto / calor / frio): ρ 0,085 → 81,23 / 10,95 / 7,82;
  0,15 → 80,25 / 11,96 / 7,79; 0,25 → 78,86 / 13,44 / 7,71; 0,30 → 78,26 / 14,08 / 7,66.
- MRT hora a hora × LB: diferença máxima 5,3 × 10⁻⁶ °C nos quatro ρ (limite do teste 10⁻⁴).
- UTCI do campo aberto no módulo (sol no meio da hora × hora cheia do LB), RC × LB:
  asfalto (0,085) calor 11,46 × 10,95, conforto 80,54 × 81,23, frio 8,00 × 7,82; asfalto
  envelhecido (0,15) 12,32 × 11,96, 79,70 × 80,25; grama (0,25) 13,70 × 13,44, 78,39 × 78,86,
  frio 7,91 × 7,71; concreto (0,30) 14,37 × 14,08, 77,75 × 78,26, frio 7,88 × 7,66. Tudo
  dentro das tolerâncias da 4a (1 ponto em conforto/calor, 0,3 em frio). A tendência bate: chão
  claro devolve mais sol, mais horas de calor.
- Sem acabamento = grama (ρ 0,25): conforto/calor/frio idênticos (78,3904 / 13,6986 / 7,9110),
  ou seja, o resultado antigo se mantém.
- Defeito encontrado (nos testes, não no modelo): os `print` dentro de `capsys.disabled()` com
  "ρ" (test_superficies_externas) e "Δ" (test_termico_rc, da 4g3) quebravam com
  UnicodeEncodeError no console cp1252 do Windows. Trocados por texto ASCII; nenhuma tolerância
  mudou.
- Testes: os 9 arquivos afetados, 59 passam em 47 s. Suíte completa: 409 passam, 3 xfail, em
  ~7 min 7 s (a única falha da 1ª rodada era o print do test_termico_rc; depois da troca os 20
  testes desse arquivo passam, com os mesmos números da 10.1).

## 12. 4g6 — interface dos materiais (2026-12-12; código pronto, falta compilar e conferir no Rhino)

- **Servidor** (acréscimo ao v1): `GET /materiais` (`servidor/biblioteca.py`) = a biblioteca resumida
  para a interface: construções por elemento (U, CT, Rt, atraso NBR e ISO, amortecimento, α, FSo,
  espessura e as camadas da seção de maior área, de fora para dentro, com a categoria de cada material),
  vidros (U, FS, τ e ρ visíveis), acabamentos (α, ε, ρ do chão), padrões. Tudo calculado pela mesma
  `nucleo/materiais.py` do térmico: a interface só mostra. Grupos: brasileiras (padrão) primeiro, depois
  Honeybee e ASHRAE; vidros do CB3E primeiro; acabamentos do chão primeiro.
- **Gene com parte das opções**: um categórico do genoma pode trazer só algumas opções do catálogo
  (ex.: 3 paredes); o `Gerador` recusa opção que o catálogo não tem. No painel (modo nativo), "k de N"
  abre a lista para marcar; menos de 2 marcadas com o parâmetro ligado = erro claro.
- **Escolha do edifício todo**: seção `materiais` da config do painel (`construcoes` {elemento: id},
  `acabamentos` {rótulo: id}) → linhas `construcao_<elemento> = id` e `acabamento_<rótulo> = id` (as
  mesmas do painel opcoes do GH; `Opcoes.Materiais` as leva a `materiais.construcoes` e
  `materiais[rótulo].acabamento`). Vale para todos os módulos menos estrutura e programa, e para o
  modo nativo.
- **Por objeto** (UserText, como os rótulos; geometria intacta, Ctrl+Z desfaz):
  `arara.construcao.parede`, `arara.construcao.cobertura` (uma chave por elemento: um objeto
  "automático" pode ter as duas) e `arara.acabamento`. Comandos `-AraraConstrucao <parede|cobertura>
  <id|nenhum>` e `-AraraAcabamento <id|nenhum>` (botões "Aplicar/Tirar da seleção"). A cena vira
  `Pele` (geometria + construção + acabamento) e a malha do rótulo ganha um item por par
  (construção, acabamento), com os campos da 4g3/4g4. Construção só em fachada/cobertura (o protocolo
  só aceita lá); pisos e vidro só para o edifício todo (o RC tem um piso por zona).
- **Aba Materiais** (`web/painel.js`, cor tijolo `#A65E46`): "o edifício usa" (escolha e nº de objetos
  por etiqueta), lista por elemento com busca, miniatura (corte das camadas, cor pela categoria; vidro
  pela τ; acabamento em cinza pela refletância), U/CT/atraso, detalhe com as propriedades e a tabela
  das camadas, "Usar em todo o edifício", "Voltar ao padrão", "Aplicar/Tirar da seleção" e
  "⌖ n objetos" (seleciona no Rhino). Busca o catálogo ao abrir (liga o servidor se preciso).
- **Grasshopper**: componente **Construção** (Arara → Cena): elemento + id → linha opcoes, U, CT,
  atraso, resumo e a lista de ids; com geometria, sai `Pele` para as entradas do Edifício/Entorno
  (encadeia: parede de um, acabamento de outro). `-AraraAjuste` aceita chave com ponto
  (`materiais construcoes.parede <id>`).
- **Validação**: `testes/test_materiais_interface.py` (rota; valores = biblioteca; as camadas mostradas
  fecham o U pela NBR 15220-2 em todas as construções de uma seção; gene com parte das opções) e o
  bloco 4g6 do `test_cliente_cs.py` (painel → pedido → servidor: `termico.u_parede` = U do catálogo;
  linhas opcoes; genes com subconjunto). Conferência no Rhino: `rhino/grasshopper/conferir_materiais.py`
  + `scripts/conferir_materiais.py` (hash da geometria; itens por objeto com as áreas à mão; U, α e CT
  da parede = média pela área das três construções; o acabamento por objeto muda o UTCI).

### 12.1 Compilado e testado no PC (RTX 5070, 2026-12-12)
- **C#**: `dotnet build Arara.Testes -c Release` e `dotnet build Arara.GH -c Release -o <pasta temporária>`
  compilaram de primeira, **0 erros e 0 avisos**; nada precisou ser corrigido. O `.rhp`/`.gha` novos
  ficaram numa pasta temporária (o `bin` que o Rhino usa não foi tocado): para instalar, feche o Rhino e
  compile normalmente (ver `rhino/plugin/LEIAME.md`).
- **Testes da 4g6** (`test_materiais_interface`, `test_cliente_cs`, `test_nativo`, `test_genes_construcao`,
  `test_servidor`, `test_superficies_externas`, `test_construcao_por_face`): 39 passam em 16 s.
- **Painel fora do Rhino**: Edge headless com a maquete + o catálogo real do `GET /materiais`; a aba
  Materiais desenha (o edifício usa, biblioteca por elemento, U/CT/atraso) sem erro de JavaScript.
- **Suíte completa**: 414 passam, 3 xfail (os do vento, já marcados), em 432 s.
- Falta: a conferência no Rhino (`rhino/grasshopper/conferir_materiais.py`), feita pelo Arthur.

### 12.2 Conferido no Rhino (2026-12-12)

- 1ª tentativa: a aba não achava o Python ("biblioteca de materiais: … .mat4g\.venv\Scripts\python.exe"
  não existe). O plugin procurava o `.venv` só na raiz do código; num worktree (`.mat4g` dentro da pasta
  principal) o `.venv` é o da pasta de cima. `Servidor.Python(raiz)` agora sobe as pastas até achar um
  `.venv` (o código continua o da raiz, pelo PYTHONPATH).
- Depois: `rhino/grasshopper/conferir_materiais.py` + `scripts/conferir_materiais.py` = TUDO CERTO
  (Arthur, Rhino 8). Com isto a 4g fica completa.

## 13. Conferência dos limites da NBR 15575 (2026-12-12, pedido do Arthur)

Comparados, valor a valor, com `nucleo/normas.py` (o texto foi lido linha a linha nos PDFs do LabEEE):
- **Paredes, Tab. 13** (projeto de Emenda 1 da NBR 15575-4, pós-consulta nacional, mar/2021):
  "Zonas bioclimáticas 1 e 2: Upar ≤ 2,7 · Zonas 3 a 8: αpar ≤ 0,6 → Upar ≤ 3,7; αpar > 0,6 → Upar ≤ 2,5". Igual.
- **Paredes, Tab. 14**: CTpar ≥ 130 kJ/(m²K) nas zonas 1 a 7; zona 8 sem exigência. Igual. Nota do
  isolante (11.2.4: λ ≤ 0,065 W/(mK) e R > 0,5 m²K/W → desconsiderar o que fica para fora). Igual.
- **Coberturas, Tab. 1/5** (projeto de emenda da NBR 15575-5, out/2020): zonas 1–2 Ucob ≤ 2,30; zonas 3–6
  α ≤ 0,6 → 2,3, α > 0,6 → 1,5; zonas 7–8 α ≤ 0,4 → 2,3·FT, α > 0,4 → 1,5·FT; FT = 1,17 − 1,07·h^−1,04
  (h = altura da abertura em dois beirais opostos, cm). Igual.
- **Emenda de 2025** (projeto da seção 11, zonas da NBR 15220-3:2024; publicada em 05/12/2025 segundo a
  CBIC): paredes com os mesmos valores (zonas 1–2 e 3–6), CT ≥ 130 nas zonas 1 a 4; coberturas 2,30 nas
  1–2, por α (0,6) nas 3–4 e com FT (α 0,4) nas 5–6. Igual.
- Não lido: o texto final da ABNT (pago). Os projetos acima são os que viraram as emendas; para citar no
  TCC, confira o exemplar da biblioteca. Nada mudou no código.
- Fontes: labeee.ufsc.br (P_ABNTNBR15575_4_2020CNGPR_PosCN_SiteLabEEE.pdf, DT_NBR-15575-5_Emenda_Out2020.pdf,
  Emenda_NBR15575-4_Secao11.pdf, Emenda_NBR15575-5_Secao11.pdf) e ugreen.com.br (resumos de 2021 e 2025).
