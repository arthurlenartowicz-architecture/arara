# Mapas de erro dos termistores

Na raiz do worktree, com NumPy, SciPy e Matplotlib instalados, use o seguinte comando na CPU.

```powershell
python ferramentas/aij/mapa_erro.py D-0 D-22.5 D-45 E-ac-225 --arara resultados/vento --eddy resultados/eddy
```

O argumento `--arara` aceita uma pasta ou um JSON específico. Para cada rodada, o programa grava em
`ferramentas/aij/_saida/` (ou `--saida`) um PNG com escala comum, um CSV por ponto e uma seção de
`mapas.md`. P/O acima de 2 usa a cor extrema. O CSV preserva os valores sem corte. A direção do vento é +x.
As coordenadas são metros do ensaio em C e D e metros reais em E. No D, 0,125 m equivalem a 50 m reais.

## Dados e medidas

Use a raiz da cópia local de [AIJ-Data-Validation da Eddy3D](https://github.com/Eddy3D-Dev/AIJ-Data-Validation/tree/c5f33b5bdb7da5000f20af3c481603b5149224b5)
em `--eddy`. Os arquivos necessários são `validation/results/case{C,D,E}_openfoam12_realizableKE_pairs.csv`.
O caso E tem pares apenas para sudoeste (225°). Dados CC BY 4.0, código MIT.
Medições [AIJ, Kikumoto et al.](https://doi.org/10.1002/2475-8876.70083), dados limpos e validação
de Karadag e Kastner. Mapas, agrupamentos e erros recalculados. Ver também o
[registro de origem](../../testes/referencias/aij/eddy3d/LEIAME.md).

A previsão P usa o módulo 3D do vetor médio do Arara (`total`) e do OpenFOAM
(`vector_over_UH` ou `vector_ratio`), sem o termo de turbulência. O é a medição normalizada.
Em D, o OpenFOAM passa da referência de 6,65 m/s para 6,632 m/s do Arara. Em E, as razões já estão normalizadas.
Os pares usam o ID da sonda, arranjo e direção. O JSON é associado pelas coordenadas giradas em b.
O programa confere as referências contra o CSV limpo, ignora posições sem medição e exige os dois
solvers em cada termistor medido. O erro médio é a média de P/O − 1 e o absoluto é a média de |P/O − 1|,
em porcentagem, com peso igual por ponto. Um erro médio negativo indica subestimação.

## Classificação geométrica

A classificação é uma aproximação em planta. Usa as caixas do `geometry.json` em C e D.
Em E o JSON aponta para uma malha sem caixas. Usamos os triângulos da base do STL 3dm do motor,
removendo as arestas internas. A torre nova é identificada pelo contorno do topo a 60 m.

1. Fora da quadra significa fora do fecho convexo de todas as plantas.
2. Atrás da torre significa que o primeiro obstáculo no raio contra o vento é a torre.
3. Cruzamento exige três ou quatro braços livres ao longo de dois eixos ortogonais.
   Usamos o lado típico dos blocos em C e D (0,20 e 0,10 m). Em E adotamos 25 m como alcance local.
4. Entre os pontos restantes, a rua segue o eixo com maior soma das distâncias livres nos dois sentidos,
   limitadas ao alcance. Os eixos vêm das caixas em C e D e da fachada mais próxima em E.
   A direção mais próxima do vento é a alinhada. Em D-45, ambas fazem 45° com o vento.
   A categoria alinhada designa por convenção o eixo x original, sem preferência física.

Os grupos são exclusivos nessa ordem. Uma linha sem pontos fica sem média. Para testar sem os resultados
locais, rode `python -m pytest -q ferramentas/aij/test_mapa_erro.py`.
