# Marca Arara

Fonte única da identidade visual do Arara (painel no Rhino, site, posters e documentação).

## Tipografia

A Mundial (TipoType / Adobe Fonts) usada inicialmente no painel é paga e não pode ser redistribuída dentro do
plugin nem no site. Escolha aprovada em 20/12/2026 (Issue #12):

- **Texto normal e negrito (`font-style: normal`, pesos 400 e 700):** **Outfit** (`Outfit[wght].ttf`, variável
  `100–900`, SIL OFL 1.1).
- **Itálico e negrito itálico (`font-style: italic`, pesos 400 e 700):** **Red Hat Text Italic**
  (`RedHatText-Italic[wght].ttf`, variável `300–700`, SIL OFL 1.1) com `size-adjust: 98%`, pareada sob o mesmo
  nome de família no CSS. A Outfit não possui arquivo itálico; o itálico da Red Hat Text tem 77% de sobreposição
  geométrica com a Outfit, mesma proporção vertical (altura-x `0,49` contra `0,48`) e o mesmo `a` de um andar só.
- **Pilha CSS:** `"Outfit", "Helvetica Neue", Helvetica, Arial, sans-serif`.

### Arquivos e licenças (`divulgacao/marca/fontes/`)

| arquivo | estilo e pesos | tamanho | origem (`google/fonts`) | SHA-256 |
|---|---|---|---|---|
| `Outfit[wght].ttf` | normal, `100–900` | 110 884 B | `Outfitio/Outfit-Fonts` (`902773808eb3`) | `fc7287273e66929776e2ba54f144fe699080bec29f61bf649d70d871468aeade` |
| `RedHatText-Italic[wght].ttf` | italic, `300–700` | 99 664 B | `RedHatOfficial/RedHatFont` (`32287097803f`) | `e7c263cf563dbd9fea7567839e22f3e34ed21234bd0a9b057402f921d1b1fa7e` |
| `OFL-Outfit.txt` | licença SIL OFL 1.1 | 4 389 B | `ofl/outfit/OFL.txt` | `c676351bf8576b9aba743cd5eaa8c0e7ee0d51f805d720447b4df4ddb6a2e416` |
| `OFL-RedHatText.txt` | licença SIL OFL 1.1 | 4 394 B | `ofl/redhattext/OFL.txt` | `435fbfb7e66988b2a06686a4cb966faec733f35d8fe100a1601573c27f3e0bb8` |

Os dois arquivos de licença `OFL-*.txt` devem acompanhar qualquer distribuição das fontes (plugin e site).

### Declaração CSS (`@font-face`)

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

### Regras de uso

- **Pesos na interface:** usar `400` (corpo, rótulos, tabelas e entradas) e `700` (títulos, cabeçalhos de seção,
  botões principais e valores de destaque).
- **Números tabulares obrigatórios:** toda coluna numérica, métrica, legenda de escala e `input[type=number]` deve
  declarar `font-variant-numeric: tabular-nums` (`tnum`). Conferido no Chromium: `1.111,11` e `8.888,88` têm a
  mesma largura nos pesos `400` e `700`, tanto em `normal` (Outfit) quanto em `italic` (Red Hat Text Italic).
- **Programas gráficos (InDesign, Illustrator, Figma):** como a família instalada `Outfit` não contém subfamília
  itálica, definir nos documentos de prancha/poster um estilo de caractere *Itálico* apontando para
  `Red Hat Text Italic` com corpo em `98%`.

### Registro das candidatas medidas (Issue #12)

Sobreposição de pixels medida no Chromium contra a Outfit na mesma altura do `x` (`a–z`, `A–Z`, `0–9`, pesos 400 e
700) e conferência de `tabular-nums` (`1111,11` vs `8888,88`) e acentos do português:

| família (SIL OFL) | sobreposição (IoU) | altura-x | itálico | `tabular-nums` | observação |
|---|---|---|---|---|---|
| **Outfit** *(escolhida p/ normal)* | 100,0 % | 0,48 | não | sim (`tnum`) | 100% PT-BR; base principal |
| **Red Hat Text** *(escolhida p/ itálico)* | 76,6 % | 0,49 | sim (`300–700`) | sim (`tnum`) | mesma altura-x e `a` cursivo de 1 andar |
| Jost | 74,1 % | 0,46 | sim (`100–900`) | sim (`tnum`) | geométrica estilo Futura; inclui `Δ` |
| Afacad | 73,8 % | 0,42 | sim (`400–700`) | padrão + `tnum` | altura-x menor (exige +8% no corpo) |
| Albert Sans / DM Sans / Urbanist | 67–74 % | 0,50–0,51 | sim | **não** | descartadas: colunas numéricas desalinham |
