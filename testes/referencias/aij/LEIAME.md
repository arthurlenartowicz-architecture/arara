# AIJ caso A — prédio isolado 1:1:2 (gabarito do vento, 5a2)

- Origem: AIJ, "Guidebook for CFD Predictions of Urban Wind Environment",
  https://www.aij.or.jp/jpn/publish/cfdguide/index_e.htm → `CaseA(1_1_2).xls` (baixado pelo
  navegador em 2026-12-03; sha256 c2fab8c1…bad74cff). Experimento: Meng & Hibi 1998, J. Wind Eng.
  76, 55–64 (túnel de vento, camada limite turbulenta).
- Geometria: prédio b × b × 2b (largura, profundidade, altura), centrado em x = y = 0; vento em +x.
  Todas as coordenadas em unidades de b (x/b, y/b, z/b); velocidades em m/s do túnel.
- `converter.py` gera os CSV a partir do .xls (precisa do `xlrd`):
  - `caso_a_entrada.csv`: perfil de entrada (z/b até 7,5; U, σu, σv, σw, k);
  - `caso_a_corte_vertical.csv`: 66 pontos no plano y = 0;
  - `caso_a_z0125.csv`: 60 pontos a z = 0,125b (altura do pedestre);
  - `caso_a_z125.csv`: 60 pontos a z = 1,25b (na planilha a coluna z repete 0,125 por engano; a aba
    é z = 1,25b e o conversor corrige).

## Casos A a G (desde 2026-12-20)

Os dados de todos os casos de vento (A a G), versão limpa e arquivos originais, estão em `caso_a/` … `caso_g/`,
trazidos do repositório público AIJ-Data-Validation (CC BY 4.0). Origem, commit, licença, sha256 e o que ficou
fora do git: `eddy3d/LEIAME.md`. O gabarito do caso A acima continua sendo o usado no código (é idêntico ao deles).
