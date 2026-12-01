# Etapa 4f3 — componentes de cena e análise, campos por sensor, modificador de cor

Decisões registradas (texto movido do CLAUDE.md em 2026-12-01, sem mudanças).

- 4f3 (2026-11-30), componentes de cena (`Otimiza.GH/ComponentesCena.cs`, aba Otimiza → Cena):
  Clima (`epw` → objeto + `local` lido da linha LOCATION em `Otimiza.Cliente/Analise.cs`; para
  mudar o local troca-se o EPW; rotação do norte não existe no motor e ficou de fora), Edifício
  (uma entrada por rótulo: fachada, vidro, cobertura, piso com Ambiente, interno; escolhida no
  lugar de "geometria + rótulo" para não haver erro de correspondência entre listas) e Entorno
  (entorno, contexto) → `ParteCena` (só etiqueta: guarda as referências, nunca altera a
  geometria; pré-visualização pinta por rótulo), Genes (sliders/Value Lists com as regras do
  `Genoma.De`, que passou a ler as fontes de qualquer componente com entrada `genoma`).
  Otimizar: entradas `cena`, `clima`, `genes` no FIM (depois de `programa`); cena soma-se às
  entradas por rótulo; Clima entra como `epw =` por último no painel opcoes (manda); `genes`
  substitui `genoma` (os dois ligados = erro); o `avaliar` passou a gravar também `parametros`
  (genoma no formato do protocolo). `Raiz`/`SubirServidor` foram para `Servidor` (comum).
- 4f3, componentes de análise (`ComponentesAnalise.cs`, aba Otimiza → Análise): Sol e luz,
  Térmico, Carbono e custo, Programa (análise) e Estrutura (análise), uma variante (a do
  canvas). `metricas` vazio = todas do módulo menos `sol_luz.ga` e `sol_luz.medi_horas` (lentas);
  aceita nome curto (`da`). O `/avaliar` roda num `Task` em segundo plano: o GH não trava, mostra
  o último resultado com "calculando…", e só o último pedido vale (fila de 1; pedido igual ao feito
  não é reenviado). Servidor fora do ar: o próprio componente sobe e espera até 120 s. Durante a
  captura de variantes do Otimizar (`LacoGH.EmCaptura`, estático) as análises não pedem nada
  (senão cada variante viraria um `/avaliar`). `caso = nome` no opcoes grava
  `resultados/<caso>/analise_<módulo>.json` (pedido + resposta) para a conferência.
- 4f3b, campos por sensor: `Modulo.campos_info` + `campos(cena, cache, nomes, nivel)` → `Campo`
  (sub-triângulo de cada sensor, valor, área, variante, rótulo) no contrato; `motor.campos`.
  `geometria.triangulos_de_sensores` devolve os cantos dos n² sub-triângulos na MESMA ordem de
  `sensores_de_malha` (centro = sensor, mesma área e orientação). sol_luz: `radiacao` (fachada +
  vidro e cobertura, 0,1 m para fora), `horas_sol` (fachada, vidro, cobertura e entorno; sol acima
  do horizonte no meio da hora, como a perda de sol), `da` (plano a 0,8 m); termico:
  `utci_conforto/calor/frio` (pessoas na praça; triângulo desenhado no chão + 0,1 m, não a
  0,92 m). Mesmos sensores e motores das métricas (`_sensores(..., extras=True)`,
  `_utci_sensores`). Protocolo v1, só acrescentado: `/avaliar` aceita `"campos": [...]` (sem
  métricas também vale) e devolve por variante `n`, `triangulos` (base64 float32, 9 por sensor,
  nas unidades do modelo = metros ÷ escala), `valores`, `areas` (m²) e `rotulos` (int32, índice em
  `nomes_rotulos`); `GET /metricas` ganhou `campos`. Malha colorida: um triângulo por sensor com
  cor por vértice (`DrawMeshFalseColors`), paleta `Colorset.original` do Ladybug (10 cores,
  interpolação linear, arredondamento par como o `round` do Python; conferida contra o
  `ColorRange` do Ladybug Tools instalado), NaN cinza, legenda de 11 valores desenhada na tela.
- Validação 4f3 (`testes/test_campos.py`): sub-triângulos cobrem a malha (centro = sensor, área,
  normal); Σ campo × área ÷ Σ área por variante = `radiacao_fachada`, `radiacao_cobertura`, `da`,
  `utci_*` (rápido e padrão; DA exato pela semente por sensor); horas de sol numa cobertura livre =
  nº de horas com sol acima do horizonte; campo sozinho = no meio do lote; protocolo em mm.
  C# (`test_cliente_cs.py`): local do EPW = 1ª linha, métricas padrão/curtas/erradas, pedido com
  campo, Σ campo × área feito no C# = métrica do servidor, cores = Ladybug, faixa e legenda.
  Conferência no Rhino: `rhino/grasshopper/conferir_cena.py` (sala de exemplo + praça
  `praca_exemplo.py`, Clima/Edifício/Entorno/Genes, Sol e luz e Térmico ao vivo, e DOIS Otimizar:
  cena + clima + genes × entradas por rótulo + genoma) e `scripts/conferir_cena.py` (mesmo
  genoma, geometria, EPW e valores nos dois; análises = avaliar; sala dos componentes =
  `predio_de` no nível validação com as tolerâncias do `test_gh.py`, mais UTCI ±0,5 ponto;
  Σ campo × área = métrica). Ensaiado sem Rhino com arquivos fabricados pelo protocolo: TUDO CERTO.

- Conferido no Rhino 8 (2026-11-30, `conferir_cena.py`; sliders N 0,37, L 0,37, S 0,11, O 0,20,
  rotação −9°): os dois Otimizar (cena + clima + genes × rótulos + genoma + `epw =`) mandam o mesmo
  genoma, geometria, fixas e EPW; análises Sol e luz e Térmico = `avaliar`; sala dos componentes ×
  `predio_de` no validação: radiação −0,2% / −0,03%, DA +0,01, UDI −0,04, UTCI igual; Σ campo × área
  = métrica. Dois ajustes no comparador (não no plugin): valores dos dois `avaliar` com rtol 1e-6 (DA
  87,19788 × 87,19786: soma em float32 com atômicos na GPU) e ASE/sDA comparados com o protótipo usando
  os triângulos do piso do GH: o piso é o mesmo retângulo, mas o GH o corta pela outra diagonal, os
  sensores (centros dos sub-triângulos, grade 0,5 m = 0,35 ponto cada) mudam de lugar e a ASE deu
  21,53 × 20,49 (3 sensores); com o piso do GH no protótipo, 21,53 = 21,53. Resultado: TUDO CERTO.
  Mexendo num slider, métricas e cores das análises mudam na hora (conferido pelo usuário).
- Modificador de cor (2026-11-30, pedido do usuário): componente Cores (`ComponentesCores.cs`, aba
  Análise) → entrada `paleta` (a última) de Sol e luz e Térmico; aceita também um nome. Paletas: Ladybug
  (padrão, como antes) + as 294 do jifto 1.5.1 instalado (37 grupos: Analíticas, Cromáticas, Naturais e
  os presets de cada análise, vivas/suaves), lidas por reflexão da `jifto.Data.dll`
  (`GradientPresets`) com `scripts/extrair_paletas_jifto` → `Otimiza.Cliente/paletas.json` (recurso
  embutido). Modificadores: cores próprias, n faixas (0 = contínua), inverter; menu do botão direito com
  amostra. Interpolação = `GetInterpolatedColor` do jifto (float32, `(int)(a + (b − a)·f)`: as 1107
  amostras de 27 paletas batem; arredondar em vez de cortar errava ~70%). A flag das paletas = `stepped`
  do `GradientBinding`: em degraus, faixa entre paradas na cor da de baixo, a última só fecha (como a
  legenda do jifto); n faixas = cor em k/(n−1), = `GenerateSteppedColors(n)` do jifto nas 14 em degraus
  (nas contínuas o jifto repete paradas; nós amostramos o gradiente). Gabaritos em
  `testes/referencias/jifto/`. As cores são dados do jifto (plugin comercial, licença do usuário): rever
  antes de distribuir o plugin fora do TCC. Conferido no Rhino 8 pelo usuário (2026-11-30): paleta do
  menu, faixas, inverter e cores próprias mudam a malha e a legenda na hora.
