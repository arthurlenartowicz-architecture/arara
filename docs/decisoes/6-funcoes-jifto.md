# Etapa 6 — funções do Jifto no Arara

Plano aprovado pelo Arthur em 19/12/2026 (Claude Doc "Funções do Jifto para o Arara: plano priorizado"):
31 funções levantadas da API do Jifto 1.6.3, 27 a trazer em três ondas, 4 fora (Miro, vistas arquitetônicas,
modelar terreno, biodiversidade BNG). Esta etapa registra a **onda 1** (6a): estende o que já existe, sem
mexer no núcleo do vento. Tudo entra no protocolo v1 só por acréscimo (métricas, campos e opções novos).

## 6a — onda 1 (11 funções)

| função | onde | métricas / opções novas | validação (teste) |
|---|---|---|---|
| LDDC/City Lawson e NEN 8100 | `vento/lawson.py` | `vento.lddc_classe`, `lddc_desconforto`, `lddc_inseguro`, `nen8100_classe`, `nen8100_passeio_bom`, `nen8100_risco`, `nen8100_perigoso` (+ campos) | conta à mão das tabelas (`test_criterios_vento`) |
| UTCI numa hora | `termico/modulo.py` | `termico.utci_hora` (opção `termico.utci_hora`, padrão a mais quente), `utci_hora_quente`, `utci_hora_fria` e as `_local` | UTCI hora a hora do ladybug_comfort em campo aberto (`test_utci_hora`; precisa do EPW) |
| horas de sol por período | `nucleo/periodo.py`, `sol_luz/modulo.py` | `sol_luz.horas_sol_fachada`, `horas_sol_entorno`; opções `sol_luz.periodo` ("MM-DD", "MM-DD/MM-DD", estação) e `sol_luz.horas` | sol do Ladybug em Curitiba (`test_periodo_ceu`) |
| energia com céu escolhido | `nucleo/periodo.py` | opção `sol_luz.ceu`: "epw", "limpo" (ASHRAE 2005), "difuso" | `ladybug.skymodel.ashrae_clear_sky` (`scripts/gerar_ref_ceu_limpo.py`) e Σ GHI num plano livre |
| VSC | `sol_luz/motor_a.py` | `sol_luz.vsc` (média nos vidros) e campo `vsc` (fachadas e vidros) | integral do céu CIE encoberto com obstrução infinita (`test_vsc_iluminancia`) |
| iluminância numa hora | `sol_luz/modulo.py` | `sol_luz.iluminancia` e campo; opções `sol_luz.hora`, `ceu_luz` ("epw", "cie_encoberto"), `e_horiz` | mesma hora da série anual do motor B (validado contra o Honeybee) e DF × E/100 |
| normas de luz | `sol_luz/motor_b.py` | `sol_luz.en17037` (0–3), `nbr15575_luz` (0–3), `nbr15575_luz_lux` | conta à mão (EN 17037 pelo método da iluminância; NBR 15575-1: 60/90/120 lux) |
| superfícies | `nucleo/materiais.json` | `C_escoamento` (TxDOT Tab. 4-10) e `G_solo` (ISO 9613-2) nos acabamentos; `Biblioteca.superficie` | valores da tabela (`test_superficies_jifto`) |
| exportar | `nucleo/exportar.py` | campo `exportar` no `/avaliar`: CSV, PNG, GeoTIFF (sem pacote novo) | ida e volta; tifffile lê o GeoTIFF se instalado (`test_exportar`) |
| sombras e trajetória | `nucleo/sombras.py` | `detalhes: ["trajetoria_solar", "sombras"]` no `/avaliar` | área analítica da sombra de uma caixa; arco de 21/06 (`test_sombras`) |
| API de agentes | `servidor/mcp.py` | servidor MCP stdio (`python -m arara.servidor.mcp`), 9 ferramentas sobre as rotas HTTP | mesmo JSON que a rota HTTP (`test_mcp`) |

## Decisões e limites

- **Vento:** média horária sem rajada (o EPW não tem rajada), então a segurança do City Lawson usa só a média,
  sem a GEM. A NEN 8100 pede 1,75 m; o Arara avalia a 1,5 m. As métricas antigas `lawson_*` (4/10/15 m/s)
  continuam iguais.
- **Classes como número** (1 = A … 5 = E) para servir de objetivo do otimizador; a métrica é a média
  ponderada pela área, e o campo mostra a classe de cada ponto.
- **UTCI numa hora:** a hora mais quente/fria é a da temperatura de bulbo seco do EPW. Durante o dia o Arara
  usa o sol no meio da hora e o Ladybug a hora cheia, então a diferença pode chegar a ~2 °C; à noite bate.
- **Estações** astronômicas de 2017, trocadas no hemisfério sul (verão = 21/12 a 19/03).
- **Céu limpo:** o ASHRAE original, igual ao do Ladybug; o sol abaixo de 0,001 W/m² vira zero (evita 0/0 no
  Perez). O térmico continua sempre com o EPW.
- **VSC:** só o céu (sem solo e sem reflexões), como o BRE 209; patches do céu de Tregenza/Reinhart
  (erro < 1,5 ponto em "validacao").
- **Iluminância numa hora:** céus CIE claro e intermediário ainda não (só EPW e CIE encoberto).
- **EN 17037:** horas de luz = as 4380 horas com maior iluminância global horizontal do EPW (a norma pede "a
  metade do ano com mais luz"). Mínimo 100/300, médio 300/500, alto 500/750 lux em 95%/50% da área.
- **NBR 15575-1:** sensor mais perto do centro do piso de cada variante (0,8 m, perto dos 0,75 m da norma),
  23/04 e 23/10 às 9h30 e 15h30 com o céu do EPW (a norma pede céu parcialmente nublado). Um ambiente por
  variante; vários ambientes ficam para depois.
- **Exportar:** PNG e GeoTIFF só em planta, da variante 0 por padrão; GeoTIFF num sistema local em metros.
- **Sombras:** contorno por raster (passo 0,5 m) e marching squares; só o projeto (fachada, vidro, cobertura)
  faz sombra no desenho.
- **MCP:** JSON-RPC escrito à mão (só biblioteca padrão) para não instalar o pacote `mcp` e suas dependências.

## Falta (para fechar a 6a)

- Rodar a suíte inteira no PC (vários testes novos precisam do EPW de Curitiba e da GPU).
- Interface (bb3604a, 21/12): no GH, em `opcoes` (`periodo`, `horas`, `ceu`, `hora_luz`, `ceu_luz`, `e_horiz`,
  `utci_hora = dd/mm hh`, `alvos`, `distancia`); no painel, seções "Período e céu" (Sol e luz), "UTCI numa hora"
  (Térmico) e a aba Vistas; componente Vistas no GH. Compila sem avisos e o `test_cliente_cs` passa; falta conferir
  no Rhino. Ainda faltam no C#: exportar e o desenho das sombras e da trajetória solar (o servidor já devolve).

## 6b — onda 2, começada em 21/12 (Jifto grátis até 23/12)

Ordem combinada em 21/12 pelo que dá para comparar no Jifto até o dia 23: rodada 2 da comparação com a onda 1
(`ferramentas/jifto/`, casos em `casos.ONDA1`), classes de plantio, vistas, temperatura de superfície, conforto
de vento × Jifto. Árvores, ruído e terreno ficam para depois (o Jifto tem ruído e vistas na API; serve de
referência mais tarde).

| função | onde | métricas / opções novas | validação (teste) |
|---|---|---|---|
| classes de plantio | `sol_luz/motor_a.py` (`classes_plantio`, `ceu_visivel`, `visibilidade_sol`), `sol_luz/modulo.py` (grupo P) | `sol_luz.plantio_sol_pleno`, `plantio_sombra` (% da área do entorno) e campo `plantio` (classe 1–5, entorno e cobertura); dia = `sol_luz.periodo` se for um dia, senão o solstício de verão | regras à mão e plano aberto / sob laje, horas do dia pelo sol do Ladybug (`test_plantio`); comparação de classes com o Jifto (`casos.ONDA1["plantio"]`) |
| vistas | `modulos/vistas/` (módulo novo) | `vistas.ceu_visivel` (SVF no entorno), `vista_externa` (faixa de ±30° pelos vidros, dos olhos), `alvo_visivel_entorno`, `alvo_visivel_interno`; campos `ceu_visivel`, `exposicao_ceu`, `vista_externa`, `alvo_visivel`; opções `vistas.alvos` e `vistas.distancia` | analítico (`test_vistas`): plano aberto 100%, parede sozinha 50%, cânion H/W 0,5 contra Oke (SVF 70,7%, exposição 50%), sala com uma parede de vidro 25%, alvo atrás de muro; linha de visada × Jifto (`casos.ONDA1["alvo"]`) |
| temperatura de superfície | `termico/superficie.py`, `termico/modulo.py` | `termico.temp_superficie` (média no chão do entorno) e campo, na hora `termico.utci_hora` (padrão: a mais quente) | amplitude periódica contra Carslaw & Jaeger e balanço em regime permanente (`test_superficie`); chão ao sol × sob laje; × Jifto (`casos.ONDA1["superficie"]`). Falta: × EnergyPlus no PC |

- **Plantio:** limiares da horticultura (RHS): sol pleno = 6 h ou mais de sol direto numa janela que contém o
  meio-dia solar; sol misto = 6 h ou mais em duas ou mais janelas; meia-sombra = 3 h ou mais (ou 6 h numa
  janela só, longe do meio-dia); sombra aberta = nenhum sol e ≥ 50% do céu (cosseno); sombra = o resto. Sombras
  de menos de 30 min não partem a janela. Sol a cada 10 min. As cinco classes são as do Jifto 1.6.3, mas ele
  não publica os limiares (só descreve as classes): a comparação mostra a concordância e a matriz de confusão.
  O "sol tarde demais para contar" do Jifto ainda não entra.
- **Vistas:** as definições do LB View Percent (SkyView, SkyExposure, Horizontal30DegreeOffset) e do "Visibility
  Percent". Vidros transparentes; na vista para fora o chão do entorno não bloqueia (é paisagem). O "score" do
  Jifto ainda não foi comparado: a rodada 2 grava a ajuda das ações de vistas, ruído e chuva do Jifto
  (`acoes_views.json` etc.) para casar as definições depois. O SVF do `motor_a.ceu_visivel` passou a dividir pelo
  π do céu (parede vertical sem obstrução = 0,5); no chão, onde o plantio usa, não muda nada.
- **Temperatura de superfície:** só o chão do entorno (fachadas e coberturas dependem do interior: ficam para o
  RC). Balanço com sol direto (raios), céu difuso pelo SVF, reflexo das obstruções (ρ 0,2 × GH × (1 − SVF)), onda
  longa do céu (IR do EPW) e das obstruções (à temperatura do ar), convecção de McAdams com o vento a 1 m, e
  condução 1D até 2 m. Aquecimento de 7 dias antes da hora; o chão começa na média do ar desses dias. Material
  padrão: concreto/solo compactado (k 1,3, ρc 1,9 MJ/m³K, α 0,75, ε 0,9); α e ε do acabamento (4g4) quando houver
  (a biblioteca ainda não tem k e ρc dos acabamentos).

## Rodada 2 Arara × Jifto (21/12/2026)
Jifto 1.6.5, `resultados/jifto/20261221-1419` (19 casos; iluminância, UTCI e chão refeitos com `REFAZER`); Arara na
RTX 5070, commit 170a9fc+. Média Jifto × Arara, erro médio absoluto (EMA) e correlação ponto a ponto:

| Função | Jifto × Arara | EMA | Correlação |
| --- | --- | --- | --- |
| VSC (fachadas, janela) | 39,6 × 39,8 % (A); 32,0 × 31,6 % (B) | 0,2–1,1 pp | 0,95 |
| Iluminância, CIE encoberto 10 klx | 465 × 476 lux (A); 287 × 317 (B) | 78–94 lux | 0,98–0,99 |
| Iluminância, EPW 21/03 12h | 2404 × 2584 lux | 859 lux | 0,94 |
| Horas de sol no verão | 1165 × 1164 h (cobertura) | 0–26 h | 0,90–0,96 |
| Radiação anual, céu limpo | cobertura +4 %, fachadas −6 a −7 % (Arara) | 31–107 kWh/m² | 0,80–0,91 |
| Plantio 21/12 | mesma classe 98–100 % | – | – |
| Temperatura do chão 15/01 15h | 32,5 × 33,1 °C | 1,8 °C | 0,49 |
| UTCI hora mais quente (09/12 12h) | 37,4 × 38,4 °C | 1,2 °C | 0,51 |
| UTCI 15/01 15h | 23,1 × 23,6 °C | 1,7 °C | ~0 |
| NEN 8100 | mesma classe 93 % | – | – |
| Alvo visível do chão | 20,6 × 20,3 %; mesma resposta 99 % | 0,5 pp | 0,98 |
| LDDC | mesma classe 29 % (Arara mais calmo) | – | – |

Diferenças explicadas (não são erro do Arara):
- **Horas de sol num dia:** o Jifto conta instantes nas horas cheias, o Arara as horas do EPW com o sol no meio da hora.
  Curitiba 21/06: 10 × 11 instantes, dia real 10,4 h. No período inteiro os dois empatam.
- **LDDC:** o Jifto parece aplicar o vento do EPW (10 m) como vento do pedestre; o Arara leva a 1,5 m (K ~0,5).
  Com o EPW de Curitiba, P(V10 > 2,5) = 36 %, P(0,5·V10 > 2,5) = 2,6 %: isso basta para 1–2 classes de diferença.
- **UTCI 15/01:** a variação no Jifto vem do vento local (CFD); o `termico.utci_hora` do Arara usa o vento do EPW
  igual em todo lugar (o par justo seria `utci_hora_local`, com o LBM).
- Cuidados com a API do Jifto 1.6.5: `jifto_run` sem kind roda o padrão (daylight = vsc); a iluminância é
  `interior_illuminance` e a temperatura de superfície `surface_temperature`; as classes no CSV começam em 0; o
  microclima usa o slider do vento (padrão 5 m/s), não o EPW, e o script agora põe o vento da hora.
