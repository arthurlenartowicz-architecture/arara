# Marca Arara

Fonte única da identidade visual do Arara (painel no Rhino, site, posters, apresentações e documentação).
A geração de `divulgacao/marca/tokens.css` a partir de `tokens.json` é feita pela Issue #14.

---

## 1. Identidade e posicionamento

- **O que é:** *Arara* é um framework de otimização evolutiva multiobjetivo acelerado por GPU para o projeto
  arquitetônico orientado por desempenho, integrado ao Rhino 8 e ao Grasshopper (sol e luz, térmico, vento,
  estrutura, materiais, carbono e custo, programa).
- **Nome completo (uso técnico, acadêmico e repositório):** *A GPU-accelerated, massively parallel,
  simulation-based and surrogate-assisted multi-objective evolutionary optimization framework for
  performance-driven architectural design, integrated into Rhino and Grasshopper*.
- **Público:** arquitetos, escritórios de arquitetura, construtoras e incorporadoras.
- **Nota de marca e INPI:** existe outro produto de tecnologia chamado *Arara* (`arara.tec.br`). Conferir a
  disponibilidade de registro da marca no INPI antes do lançamento público e **não copiar** paleta, logo nem
  composição visual de `arara.tec.br`.

---

## 2. Princípios do estilo suíço

Herança direta do painel no Rhino (`plugin/web/painel.css`):

1. **Grade e alinhamento à esquerda:** elementos alinhados em eixos verticais claros; rótulos à esquerda,
   controles à direita, colunas numéricas alinhadas à direita com `tabular-nums`.
2. **Hierarquia por tamanho e peso:** apenas dois pesos na interface (`400` e `700`), contraste forte entre
   título, valor, corpo e rótulo em caixa-alta.
3. **Fios finos no lugar de caixas:** divisões com linhas horizontais de `1px` (`border-top` / `border-bottom`).
   Cartões fechados só quando agrupa conteúdo interativo (diagramas, tabelas de índices, listas de paletas).
4. **Sem sombras e sem cantos arredondados:** `box-shadow: none` e `border-radius: 0` em toda a interface,
   botões, campos, amostras e gráficos.
5. **Um destaque em vermelho por tela:** `#CC0000` é reservado à ação principal, à aba ativa ou à seleção
   atual — nunca como decoração nem como fundo de bloco inteiro.

---

## 3. Sistema de cores

Decisão de 20/12/2026: **fundo claro `#F4F2EE` como padrão** no site e no plugin, com opção de **modo escuro
`#262625`** (mais profundo que o `#3B3B3A` original para que as cores saturadas tenham contraste ≥ 3:1).

### 3.1 Base — Tema claro (padrão) e Modo escuro

| papel | variável CSS | claro (padrão) | contraste (fundo / papel) | escuro | contraste (fundo / papel) | uso |
|---|---|---|---|---|---|---|
| Fundo | `--fundo` | `#F4F2EE` | — | `#262625` | — | fundo principal da tela |
| Papel | `--papel` | `#EAE6DF` | — | `#323230` | — | campos, caixas internas, áreas de gráfico |
| Tinta | `--tinta` | `#1E1E1E` | 14,91:1 / 13,40:1 | `#F4F2EE` | 13,55:1 / 11,49:1 | texto principal e fios fortes |
| Escuro | `--escuro` | `#1E1E1E` | 14,91:1 / 13,40:1 | `#171716` | — | trilho lateral, barra de estado, botão escuro |
| Secundário | `--cinza` | `#6B6863` | 4,96:1 / 4,46:1 | `#B8B4AC` | 7,33:1 / 6,22:1 | descrições, rótulos, unidades |
| Apagado | `--claro` | `#8E8B85` | 3,04:1 / 2,73:1 | `#8E8B85` | 4,46:1 / 3,78:1 | apenas placeholders, desabilitados e decorativo |
| Fio | `--fio` | `#D2CEC6` | — | `#474744` | — | divisórias finas de `1px` |
| Realce | `--realce` | `#E1DDD5` | — | `#3D3D3B` | — | hover e trilhas de barra |
| Vermelho | `--vermelho` | `#CC0000` | 5,26:1 / 4,73:1 | `#CC0000` | 2,57:1 / 2,18:1 | 1 destaque por tela; botão com `#FFFFFF` (5,89:1) |
| Vermelho hover | `--vermelho-hover` | `#A30000` | — | `#AD0000` | — | estado hover da ação principal |
| Aviso / erro | `--aviso` | `#CC0000` | 5,26:1 / 4,73:1 | `#FF5C66` | 5,03:1 / 4,27:1 | texto de erro, alerta ou critério reprovado |
| Tema padrão | `--tema` | `#1E1E1E` | 14,91:1 / 13,40:1 | `#F4F2EE` | 13,55:1 / 11,49:1 | sobrescrita pela cor do módulo ativo |

> **Regra do vermelho `#CC0000`:** no tema claro ele atinge `5,26:1` contra `#F4F2EE` e `4,73:1` sobre o
> papel `#EAE6DF`, passando em **WCAG AA inclusive para texto pequeno**; como botão com texto branco
> `#FFFFFF`, atinge `5,89:1`. No modo escuro (`#262625`), o contraste cai para `2,57:1` (`2,18:1` no papel):
> use-o apenas como **preenchimento com `#FFFFFF`** e deixe textos de erro/alerta em `--aviso` (`#FF5C66`,
> `5,03:1` no escuro).

### 3.2 Painel atual (legado 4f4, transição via Issue #14)

O painel atual (`plugin/web/painel.css`) usa fundo cinza `#3B3B3A` e vermelho `#E30613`. Em `tokens.json`,
cada token base (`cor.base.*`) e todos os 9 módulos (`cor.modulo.*`) preservam esse conjunto em
`$extensions.arara.modos.painel_legado` para permitir a migração pela Issue #14 sem quebrar variáveis nem
alterar cores antes da hora:

| variável CSS | `--fundo` | `--papel` | `--tinta` | `--escuro` | `--cinza` | `--claro` | `--fio` | `--realce` | `--vermelho` | aviso (literal) |
|---|---|---|---|---|---|---|---|---|---|---|
| valor atual | `#3B3B3A` | `#464645` | `#F4F2EE` | `#1E1E1E` | `#BDB9B2` | `#8E8B85` | `#595957` | `#4F4F4D` | `#E30613` | `#FF4B55` |

### 3.3 Paleta da Arara (4 cores de marca e peças gráficas)

Inspirada na plumagem das araras brasileiras (própria do projeto, independente de `arara.tec.br`), usada em
posters, site, ilustrações e destaques editoriais — sempre dentro do rigor suíço:

| cor | variável CSS | hex | vs claro `#F4F2EE` | vs escuro `#262625` | vs `#1E1E1E` | vs `#FFFFFF` | regra de uso |
|---|---|---|---|---|---|---|---|
| Azul | `--arara-azul` | `#043366` | **11,24:1** | **1,20:1** | 1,33:1 | **12,57:1** | textos/destaques no claro; no escuro, só bloco com texto branco ou recorrer a `#4791E1` |
| Amarelo | `--arara-amarelo` | `#F79E00` | **1,91:1** | 7,10:1 | **7,82:1** | 2,13:1 | **nunca texto no claro**; só preenchimento com `#1E1E1E` ou acento no escuro |
| Verde | `--arara-verde` | `#2A6000` | **6,78:1** | **2,00:1** | 2,20:1 | **7,58:1** | identidade/selos no claro; no escuro só bloco com texto branco ou `#2B9662`; **nunca parear com vermelho em gráficos** |
| Vermelho | `--arara-vermelho` | `#CC0000` | **5,26:1** | 2,57:1 | 2,83:1 | **5,89:1** | destaque único da tela (ação principal com `#FFFFFF`, aba ativa, seleção) |

### 3.4 Cores dos 9 módulos (sugestão derivada da nova paleta — identidade apenas)

Derivadas das **4 cores da marca** mais um neutro suíço (4 cores puras + 4 pontes entre elas + 1
neutro). Todos os 9 módulos atingem ≥ `3,61:1` no escuro (`#262625`) e 8 de 9 atingem ≥ `4,23:1` no claro
(`#F4F2EE`); o amarelo puro de *Sol e luz* (`1,91:1` no claro) nunca é usado como texto sobre claro. Os valores
exatos de hoje em `plugin/web/painel.css` seguem preservados em `painel_legado`:

| módulo | variável CSS | origem na paleta | claro (`#F4F2EE`) | vs claro | escuro (`#262625`) | vs escuro | legado (`#3B3B3A`) | vs legado |
|---|---|---|---|---|---|---|---|---|
| Cena | `--t-cena` | Neutro suíço (`--tinta` + `--fundo`) | `#76736D` | 4,23:1 | `#A39F98` | 5,75:1 | `#8C8A85` | 3,25:1 |
| Materiais | `--t-materiais` | Ocre-argila (`#F79E00` + `#1E1E1E`) | `#8A561E` | 5,47:1 | `#CC8B44` | 5,30:1 | `#A65E46` | 2,30:1 |
| Sol e luz | `--t-sol_luz` | Amarelo Arara puro | `#F79E00` | 1,91:1 | `#F79E00` | 7,10:1 | `#F0B400` | 6,00:1 |
| Térmico | `--t-termico` | Carmim (`#CC0000` + `#043366`, quente) | `#941B43` | 7,52:1 | `#E05A82` | 4,29:1 | `#E0782F` | 3,68:1 |
| Vento | `--t-vento` | Azul-petróleo (`#043366` + `#2A6000`) | `#0D7377` | 5,03:1 | `#32B2B8` | 5,91:1 | `#5BA3B5` | 3,93:1 |
| Carbono e custo | `--t-carbono_custo` | Verde Arara puro | `#2A6000` | 6,78:1 | `#5CA828` | 5,11:1 | `#3E8E5E` | 2,80:1 |
| Programa | `--t-programa` | Azul Arara puro | `#043366` | 11,24:1 | `#4791E1` | 4,62:1 | `#2E5EAA` | 1,76:1 |
| Estrutura | `--t-estrutura` | Índigo-aço (`#043366` + `#CC0000`, frio) | `#5E3F85` | 7,44:1 | `#A285CC` | 4,88:1 | `#6D5F8A` | 1,95:1 |
| Otimização | `--t-otimizacao` | Vermelho Arara puro | `#CC0000` | 5,26:1 | `#E63939` | 3,61:1 | `#E30613` | 2,30:1 |

> **Regra obrigatória:** as cores dos módulos servem **exclusivamente como identidade** (ícone, ponto indicador
> de 5 px, fio de 5 px sob o título da página), **sempre acompanhadas do nome do módulo**. **Nunca** use as
> cores dos módulos como séries de gráfico: pares como *programa × estrutura* e *térmico × otimização* ficam
> próximos demais em visão daltônica.

### 3.5 Séries de gráfico (validadas para WCAG e daltonismo — Viénot 1999)

Derivadas diretamente das 3 cores não-vermelhas da nova paleta (`#CC0000` fica reservado ao destaque único
suíço ou linha de corte, nunca como série ao lado do verde). Usar no máximo **3 séries** por gráfico, sempre
com **rótulo direto** (sem depender apenas da legenda ou da cor para distinguir uma série da outra):

| série | variável CSS | claro (`#F4F2EE`) | contraste claro | prota / deut (claro) | escuro (`#262625`) | contraste escuro | prota / deut (escuro) |
|---|---|---|---|---|---|---|---|
| Série 1 (Azul) | `--g-1` | `#043366` | 11,24:1 *(papel 10,11:1)* | `#163868` / `#002F65` | `#4791E1` | 4,62:1 *(papel 3,92:1)* | `#6D96E4` / `#5787DF` |
| Série 2 (Amarelo) | `--g-2` | `#F79E00` | 1,91:1 *(traço ≥ 2 px + rótulo `#1E1E1E`)* | `#BCA500` / `#D1BA0C` | `#F79E00` | 7,10:1 *(papel 6,02:1)* | `#BCA500` / `#D1BA0C` |
| Série 3 (Verde) | `--g-3` | `#2A6000` | 6,78:1 *(papel 6,09:1)* | `#645700` / `#5D520F` | `#2B9662` | 4,07:1 *(papel 3,45:1)* | `#958A5F` / `#878065` |

> **Separação perceptual (`ΔE76` em CIE Lab, simulação Viénot 1999):**
> - **Tema claro (`#F4F2EE`):** `min ΔE = 77,1` (visão normal), `40,3` (protanopia) e `55,4` (deuteranopia).
>   Como `#F79E00` tem contraste `1,91:1` sobre `#F4F2EE`, usar traço ≥ `2 px`, barra ou marcador contornado e
>   rótulo direto em `#1E1E1E` (nunca texto amarelo no claro).
> - **Modo escuro (`#262625`):** todas as 3 séries passam de `4,0:1` (`min ΔE = 80,3` normal, `47,3` protanopia
>   e `64,0` deuteranopia). `#4791E1` mantém o mesmo matiz HSL (`211,2°`) do `#043366`, e `#2B9662` desloca o
>   verde para o eixo frio porque clarear `#2A6000` em verde-amarelado colidiria com `#F79E00` na protanopia
>   (`ΔE ≈ 6`).
> - **Proibição de daltonismo:** **nunca** coloque verde `#2A6000` e vermelho `#CC0000` lado a lado como séries
>   de um mesmo gráfico — na visão normal `ΔE = 102,8`, mas em protanopia colapsam para `#645700` × `#564A00`
>   (`ΔE = 7,2`, contraste `1,22:1`) e em deuteranopia para `#5D520F` × `#827200` (`ΔE = 20,8`, `1,63:1`).
>   Quando houver mais de 3 séries, separe em pequenos múltiplos ou combine cor + padrão de traço (sólido,
>   tracejado, pontilhado).

---

## 4. Tipografia

A Mundial (TipoType / Adobe Fonts) usada inicialmente no painel é paga e não pode ser redistribuída dentro do
plugin nem no site. Escolha aprovada em 20/12/2026 (Issue #12):

- **Texto normal e negrito (`font-style: normal`, pesos 400 e 700):** **Outfit** (`Outfit[wght].ttf`, variável
  `100–900`, SIL OFL 1.1).
- **Itálico e negrito itálico (`font-style: italic`, pesos 400 e 700):** **Red Hat Text Italic**
  (`RedHatText-Italic[wght].ttf`, variável `300–700`, SIL OFL 1.1) com `size-adjust: 98%`, pareada sob o mesmo
  nome de família no CSS. A Outfit não possui arquivo itálico; o itálico da Red Hat Text tem 77% de sobreposição
  geométrica com a Outfit, mesma proporção vertical (altura-x `0,49` contra `0,48`) e o mesmo `a` de um andar só.
- **Pilha CSS:** `"Outfit", "Helvetica Neue", Helvetica, Arial, sans-serif`.

### 4.1 Arquivos e licenças (`divulgacao/marca/fontes/`)

| arquivo | estilo e pesos | tamanho | origem (`google/fonts`) | SHA-256 |
|---|---|---|---|---|
| `Outfit[wght].ttf` | normal, `100–900` | 110 884 B | `Outfitio/Outfit-Fonts` (`902773808eb3`) | `fc7287273e66929776e2ba54f144fe699080bec29f61bf649d70d871468aeade` |
| `RedHatText-Italic[wght].ttf` | italic, `300–700` | 99 664 B | `RedHatOfficial/RedHatFont` (`32287097803f`) | `e7c263cf563dbd9fea7567839e22f3e34ed21234bd0a9b057402f921d1b1fa7e` |
| `OFL-Outfit.txt` | licença SIL OFL 1.1 | 4 389 B | `ofl/outfit/OFL.txt` | `c676351bf8576b9aba743cd5eaa8c0e7ee0d51f805d720447b4df4ddb6a2e416` |
| `OFL-RedHatText.txt` | licença SIL OFL 1.1 | 4 394 B | `ofl/redhattext/OFL.txt` | `435fbfb7e66988b2a06686a4cb966faec733f35d8fe100a1601573c27f3e0bb8` |

Os dois arquivos de licença `OFL-*.txt` devem acompanhar qualquer distribuição das fontes (plugin e site).

### 4.2 Declaração CSS (`@font-face`)

Mapear os dois arquivos na mesma `font-family` garante que `<i>`, `<em>` e `*itálico*` em Markdown usem a
`RedHatText-Italic` automaticamente, sem trocar de família no código:

```css
@font-face {
  font-family: "Outfit";
  src: url("./fontes/Outfit[wght].ttf") format("truetype");
  font-weight: 100 900;
  font-style: normal;
  font-display: swap;
}

@font-face {
  font-family: "Outfit";
  src: url("./fontes/RedHatText-Italic[wght].ttf") format("truetype");
  font-weight: 300 700;
  font-style: italic;
  size-adjust: 98%;
  font-display: swap;
}
```

### 4.3 Regras de uso

- **Pesos na interface:** usar `400` (corpo, rótulos, tabelas e entradas) e `700` (títulos, cabeçalhos de seção,
  botões principais e valores de destaque).
- **Números tabulares obrigatórios:** toda coluna numérica, métrica, legenda de escala e `input[type=number]` deve
  declarar `font-variant-numeric: tabular-nums` (`tnum`). Conferido no Chromium: `1.111,11` e `8.888,88` têm a
  mesma largura nos pesos `400` e `700`, tanto em `normal` (Outfit) quanto em `italic` (Red Hat Text Italic).
- **Programas gráficos (InDesign, Illustrator, Figma):** como a família instalada `Outfit` não contém subfamília
  itálica, definir nos documentos de prancha/poster um estilo de caractere *Itálico* apontando para
  `Red Hat Text Italic` com corpo em `98%`.

### 4.4 Escala de tipos

**Painel no Rhino (`plugin/web/painel.css`):**

| papel | tamanho | peso | entrelinha | espaçamento entre letras | caixa |
|---|---|---|---|---|---|
| Título de página (`h1`) | `34 px` | `700` | `1,0` | `-0,02em` | normal |
| Índice em cartão | `27 px` | `700` | `1,0` | `-0,02em` | normal (`tabular-nums`) |
| Valor de resultado | `25 px` | `700` | `1,0` | `-0,02em` | normal (`tabular-nums`) |
| Corpo / controle | `13,5 px` | `400` | `1,4` | `0` | normal |
| Nota / descrição | `12,5 px` | `400` | `1,4` | `0` | normal |
| Legenda / índice de página | `12 px` | `400` / `700` | `1,3` | `0` / `+0,06em` | normal |
| Cabeçalho de seção (`h2`) | `11,5 px` | `700` | `1,2` | `+0,09em` | MAIÚSCULAS |
| Rótulo / cabeçalho de tabela | `11 px` | `400` | `1,2` | `+0,07em` | MAIÚSCULAS |
| Trilho lateral | `10 px` | `700` | `1,0` | `+0,08em` | MAIÚSCULAS |

**Site (`divulgacao/site/`):**

| papel | tamanho | peso | entrelinha | espaçamento entre letras |
|---|---|---|---|---|
| Hero (`h1`) | `48 px` | `700` | `1,05` | `-0,02em` |
| Título de seção (`h2`) | `28 px` | `700` | `1,15` | `-0,015em` |
| Subtítulo (`h3`) | `20 px` | `700` | `1,25` | `-0,01em` |
| Corpo de texto | `16 px` | `400` | `1,6` | `0` |

### 4.5 Registro das candidatas medidas (Issue #12)

Sobreposição de pixels medida no Chromium contra a Outfit na mesma altura do `x` (`a–z`, `A–Z`, `0–9`, pesos 400 e
700) e conferência de `tabular-nums` (`1111,11` vs `8888,88`) e acentos do português:

| família (SIL OFL) | sobreposição (IoU) | altura-x | itálico | `tabular-nums` | observação |
|---|---|---|---|---|---|
| **Outfit** *(escolhida p/ normal)* | 100,0 % | 0,48 | não | sim (`tnum`) | 100% PT-BR; base principal |
| **Red Hat Text** *(escolhida p/ itálico)* | 76,6 % | 0,49 | sim (`300–700`) | sim (`tnum`) | mesma altura-x e `a` cursivo de 1 andar |
| Jost | 74,1 % | 0,46 | sim (`100–900`) | sim (`tnum`) | geométrica estilo Futura; inclui `Δ` |
| Afacad | 73,8 % | 0,42 | sim (`400–700`) | padrão + `tnum` | altura-x menor (exige +8% no corpo) |
| Albert Sans / DM Sans / Urbanist | 67–74 % | 0,50–0,51 | sim | **não** | descartadas: colunas numéricas desalinham |

---

## 5. Grade, espaçamentos e formas

- **Espaçamentos do painel (`px`):** `4`, `6`, `8`, `10`, `14`, `18`, `28`, `56` (`--trilho: 56px`).
- **Grade do painel:** duas colunas (`56px 1fr`); pares rótulo–controle em `minmax(100px, 40%) 1fr`; tabelas
  com `gap` horizontal mínimo de `6px`.
- **Grade do site:** `12` colunas, largura máxima do contêiner `1120px`, largura máxima de leitura `64ch`,
  calha (`gutter`) de `24px`.
- **Bordas e traços:**
  - `1px`: divisórias horizontais, bordas de botão secundário e campos.
  - `3px`: indicador vertical da aba ativa no trilho (em `--vermelho`).
  - `5px`: fio horizontal sob o título da página (largura `56px`, na cor `--tema`).
- **Cantos:** `0px` (sempre retos).
- **Sombras:** `none` (sem elevação por sombra).

---

## 6. Tom de voz e exemplos (Certo × Errado)

Português brasileiro **direto, técnico e verificável**. Toda afirmação de desempenho ou validação deve citar a
fonte (referência normativa, caso de validação e tempo medido em `docs/decisoes/`). Sem adjetivos de marketing
vazios.

**Limites que devem ser ditos com clareza em materiais externos:**
- Roda localmente (sem nuvem obrigatória).
- Exige GPU NVIDIA.
- Integrado ao Rhino 8 e ao Grasshopper.
- Ainda sem download público.
- Não mencionar o Jifto em materiais de divulgação externos por enquanto.

| tema | ✅ Certo | ❌ Errado |
|---|---|---|
| Desempenho | "87% dos pontos do AIJ caso A em 1,1 min na RTX 5070 (b/10, domínio reduzido)." | "Simulação de vento revolucionária e ultrarrápida em tempo real!" |
| Validação | "FEM de barras validado contra o Karamba3D com erro relativo de ~1e-13." | "Precisão absoluta garantida em qualquer estrutura." |
| Disponibilidade | "Roda localmente em GPU NVIDIA dentro do Rhino 8; ainda sem download público." | "Baixe grátis agora e rode em qualquer computador ou navegador." |
| Comparações | "Comparado com EnergyPlus, Ladybug Tools, Karamba3D e guia do AIJ." | Citar comparativos com o Jifto em site/posters nesta fase. |
| Cor vermelha | Um botão principal `#CC0000` com texto branco `#FFFFFF` por tela. | Vários banners, títulos e ícones vermelhos competindo na mesma tela. |
| Amarelo | Preenchimento `#F79E00` com texto escuro `#1E1E1E` (contraste 7,82:1). | Texto amarelo `#F79E00` sobre fundo claro `#F4F2EE` (1,91:1). |
| Gráficos | Séries `#043366`, `#F79E00`, `#2A6000` no claro (`#4791E1`, `#F79E00`, `#2B9662` no escuro), com rótulo direto. | Usar as cores dos módulos ou colocar verde `#2A6000` e vermelho `#CC0000` lado a lado. |
| Forma | Cantos retos (`0px`), fios de `1px`, sem sombra. | Cartões com `border-radius: 12px`, gradientes e `box-shadow`. |

---

## 7. Uso de `tokens.json` e ponte com o painel

`divulgacao/marca/tokens.json` segue o formato W3C Design Tokens (`$value`, `$type`, `$description`).

- Cada token que corresponde a uma variável já existente em `plugin/web/painel.css` traz
  `$extensions.arara.css` com o **nome exato da variável** (ex.: `--fundo`, `--tinta`, `--vermelho`,
  `--t-sol_luz`, `--t-vento`, `--fonte`, `--trilho`).
- Tokens de cor que variam entre temas guardam os três conjuntos em `$extensions.arara.modos`:
  - `claro`: padrão oficial da marca (`#F4F2EE`);
  - `escuro`: modo escuro acessível (`#262625`);
  - `painel_legado`: valores exatos atuais de `plugin/web/painel.css` (`#3B3B3A`).
- A Issue #14 gera `divulgacao/marca/tokens.css` automaticamente a partir desse arquivo sem quebrar o painel.
