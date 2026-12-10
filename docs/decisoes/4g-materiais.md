# Etapa 4g — biblioteca de materiais e construções (PLANO, aguardando aprovação)

Plano de 2026-12-10. Nada implementado ainda. Objetivo: o usuário troca o material de fachadas,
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

Arquivos: `src/arara/dados/materiais.json` versionado e editável (como o `fatores.json`), com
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
