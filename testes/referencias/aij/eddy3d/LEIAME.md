# Casos A a G do AIJ (dados do repositório AIJ-Data-Validation)

Gabaritos dos casos de vento do guia do AIJ ("Guidebook for CFD Predictions of Urban Wind Environment"),
trazidos em 2026-12-20 (issue #20). O site do AIJ (www.aij.or.jp) tem um WAF que barra o download automático e
também o navegador do Arthur, então os dados vêm de um espelho público e citável:

- **Origem:** https://github.com/Eddy3D-Dev/AIJ-Data-Validation, commit
  `c5f33b5bdb7da5000f20af3c481603b5149224b5` (release 3.12.0, 2026-11-29). Karadag & Kastner (2026),
  Sustainable Urban Systems Lab; data paper Kikumoto et al. (2026), doi:10.1002/2475-8876.70083.
  Cada caso tem o seu registro oficial no Zenodo (A 10.5281/zenodo.15050147 · B .15401455 · C .15401791 ·
  D .15402668 · E .15429017 · F .15589621 · G .15589666).
- **Licença:** dados CC BY 4.0 (`LICENSE-DATA`; citar como em `CITATION.cff`); o código deles é MIT (não trouxemos).
- **Conferência:** os 186 pontos do caso A (`caso_a/bruto/RS-caseA.csv`) batem exatamente com o nosso gabarito
  antigo (`../caso_a_*.csv`, da planilha baixada em 03/12): mesmas posições e mesmos U, V, W. Os arquivos
  oficiais do Zenodo de D e E conferem com os `SHA256SUMS.txt` deles. `SHA256SUMS.txt` (aqui) lista o sha256
  de tudo o que foi copiado.

## Pastas

`../caso_<x>/limpo/`: a versão limpa deles (`clean/cases/<X>/`), a mais fácil de usar num `CasoAIJ`:
`points.csv` (uma linha por ponto e direção; colunas em `SCHEMA.md`, unidades SI em `units.json`; o eixo e a
normalização de cada caso estão no `SCHEMA.md`, seção 2), `approach_flow.csv` (perfil de entrada: z, U, uu, vv,
ww, k), `directions.csv` (direção do vento → vetor do escoamento), `geometry.stl` e `geometry.json`.

`../caso_<x>/bruto/`: os arquivos originais do AIJ (`raw/cases/case-<x>/` e, em D e E, os oficiais do Zenodo em
`clean/sources/`): `RS*` resultados, `AF*` escoamento de aproximação, `LF*` planilha, `MP*` mapa dos pontos,
`BD*` geometria, `readme_*` (o leia-me oficial de cada caso). Em D e E, `*_raw.*` é a versão da planilha/leia-me
do espelho antigo, diferente da do Zenodo (a do Zenodo é a que vale).

| caso | o que é | medições |
|---|---|---|
| A | prédio 1:1:2 (b = 0,08 m, H = 0,16 m), Re_H ≈ 24 000 | 186 pontos, U/V/W/k |
| B | lâmina 1:4:4 (0,05 × 0,20 × 0,20 m), Re_H ≈ 72 000 | 224 pontos, U/V/W/k |
| C | arranjo 3 × 3 de blocos, prédio central em 0D/1D/2D | 1080 velocidades escalares a 2 cm (pedestre) |
| D | torre entre quadras | 78 pontos × 3 direções; 33 pontos de velocidade |
| E | bairro de Niigata, 1:250, antes e depois da torre | 80 pontos × 16 direções (razão normalizada por U a 15,9 m) |
| F | Shinjuku, túnel 1:800 e campo (1978) | 472 razões de velocidade em 13 pontos |
| G | faixa de árvores (74 × 2 × 7 m), campo | 28 pontos, U/U_H e k/U_H² |

## Fora do git (> 5 MB)

Baixar do mesmo commit quando precisar (`https://github.com/Eddy3D-Dev/AIJ-Data-Validation/raw/c5f33b5bdb7da5000f20af3c481603b5149224b5/<caminho>`):

| arquivo | bytes | sha256 |
|---|---|---|
| `clean/cases/E/geometry_ac.stl` (E depois, alta resolução; há `geometry_ac_3dm.stl` de 1,2 MB em `caso_e/limpo/`) | 11 514 151 | b5d039633471438d32f61702c4bfdcbeb426065dbc6b717643a011a27a601869 |
| `clean/sources/zenodo_caseE/BD_caseE.stl` (oficial, escala do modelo, não fechado) | 11 847 740 | eef5cae06ea5be7b02f837ba291959e3de25aa47628f5eda1f164f5e4eb549d9 |
| `raw/cases/case-e/case-e.3dm` | 7 865 962 | 769eaaed5de2e2d57746f4fc97681118a1e2a68c98ac1f2019480333873f222f |
| `raw/cases/case-e/case-e.ghx` (definição do Grasshopper deles) | 90 270 906 | 159cee300b400f4764c3db8e678d18bb777911c65cd5f63bad906a068fe33bce |
| `clean/cases/F/geometry.stl` | 9 992 109 | 743d5d159178c5e36a0c7d98d7c5a429375ba655ea727cddc2a37a2424178795 |
| `raw/cases/case-f/BD_caseF.stl` | 9 508 631 | bc3688f5ed22d3cbb7e5db630c30f0ae2a5bce70f10d33ee122ac18df3db772b |

Não trouxemos: as `.parquet` (iguais às `.csv`), as definições `.ghx` de C e D, e as planilhas
`*-eddy3d-prior-comparison.xlsx` (o próprio leia-me deles diz que têm erro de eixo/normalização).
Dúvidas que as fontes não resolvem estão em `clean/QUESTIONS.md` no repositório de origem.
