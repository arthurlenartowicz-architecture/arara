# Plugin C# do Grasshopper (Etapa 4c)

`Arara.gha` traz o componente **Otimizar** (aba *Arara → Otimização*) e, desde a 4e, os
componentes **Lote**, **Programa** e **Ambiente** (aba *Arara → Programa*, ver abaixo) e, desde a 4f3, os de cena
(**Clima**, **Edifício**, **Entorno**, **Genes**) e de análise (**Sol e luz**, **Térmico**, **Vento** (5a5), **Carbono e custo**,
**Programa (análise)**, **Estrutura (análise)**). O Otimizar é o mesmo do
`plugin/grasshopper/otimizar_gh.py`, com as mesmas entradas, saídas e opções (ver
`plugin/grasshopper/LEIAME.md`, Etapa 3b), falando o mesmo protocolo v1 com o servidor
Python. O `otimizar_gh.py` continua funcionando.

| pasta | |
|---|---|
| `Arara.Cliente/` | protocolo v1 sem Rhino: HTTP (`Cliente.cs`), base64 (`Codificacao.cs`), painel de opções (`Opcoes.cs`) e o laço (`Ciclo.cs`: conectar, tarefas, resultados, trabalhador, `/devolver`, parar) |
| `Arara.UI/` | janela de Otimização (Eto, sem Grasshopper): objetivos, restrições, configuração e gráficos (4f2) |
| `web/` | página dos gráficos (`janela.html`, `graficos.js`) e o plotly.js 2.35.2 local (MIT, 4,56 MB, SHA-256 `bSEmbOG9fZ5atOEVmJxwwg3gOC/Zc6jyarWGGeuk1gM=`, do pacote npm plotly.js-dist-min); copiada para `bin/web/` na compilação |
| `Arara.Rhino/` | o `.rhp` (4f4): painel Arara, comandos, cena por etiquetas, desenho na vista; e a biblioteca comum (compila `Arara.Cliente`, `Arara.UI`, geometria, servidor e desenho) |
| `Arara.GH/` | o `.gha`: componentes, genoma (sliders/Value Lists), timer da interface. Referencia o `Arara.Rhino.rhp` (desde a 4f4) |
| `Arara.Testes/` | console que faz o papel do Rhino contra o servidor real (rodado pelo `testes/test_cliente_cs.py`) |
| `bin/` | saída da compilação (fora do git) |

## Compilar (precisa do .NET 8 SDK)

Feche o Rhino antes (o Grasshopper trava o `.gha` aberto). Na raiz do projeto:

```powershell
dotnet build plugin\Arara.GH -c Release
```

Gera `plugin\bin\Arara.Rhino.rhp` e `plugin\bin\Arara.gha` (o `.gha` compila o `.rhp` antes).
Com o Rhino aberto, compile numa pasta temporária (`-o %TEMP%\arara`) só para conferir. Teste sem Rhino (compila e roda o console contra o
servidor Python):

```powershell
.venv\Scripts\python.exe -m pytest testes\test_cliente_cs.py -v -s
```

## Carregar no Rhino (uma vez)

> Vindo do nome antigo (Otimiza): com o Rhino fechado, apague `Otimiza.gha`, `Otimiza.Rhino.rhp` e os `.pdb`
> de `plugin\bin` (e de qualquer outra pasta de componentes), compile e arraste o `Arara.Rhino.rhp`
> para o Rhino uma vez. Os comandos agora começam com `Arara` (`AraraCalcular`, `AraraRotulo`…). Os `.gh` e
> `.3dm` antigos continuam abrindo (ver `docs/decisoes/identidade-arara.md`).

1. No Rhino 8, digite `GrasshopperDeveloperSettings`, clique em **Add Folder** e escolha
   `C:\Users\PC\Documents\Arara\arara\plugin\bin`. OK.
2. Reinicie o Rhino e abra o Grasshopper: aparece a aba **Arara**.
3. Monte a definição de exemplo (sala + sliders + Otimizar C# + Pareto):

   ```
   _-RunPythonScript "C:\Users\PC\Documents\Arara\arara\plugin\grasshopper\montar_otimizar_cs.py"
   ```

   Cria `plugin/grasshopper/otimizar_cs.gh`. Daí em diante é igual ao `otimizar.gh`.

O componente acha a pasta do projeto subindo a partir do `.gha` (ou do `.gh`) até a que tiver
`motor\arara`; se mover o plugin para outro lugar, use `raiz = <pasta>` no painel `opcoes`.

## Janela de Otimização (4f2)

**Duplo clique** no componente Otimizar (ou botão direito → *Abrir janela de Otimização…*).

- À esquerda: a lista de métricas do servidor (`GET /metricas`), com unidade e sentido.
  Marque 1 ou mais como objetivo e escolha min/max; acrescente restrições; nível,
  população, gerações e algoritmo (`auto`: 1 objetivo → ga, 2 → nsga2, 3+ → nsga3).
  Tudo fica salvo **dentro do componente** (no `.gh`).
- Quem manda: se um Panel estiver ligado em `problema`, ele manda no problema; se o
  painel `opcoes` tiver `nivel`, `populacao`, `geracoes` ou `algoritmo`, ele sobrescreve a
  janela. A janela avisa nos dois casos.
- **Iniciar** / **Parar** fazem o mesmo que os botões do componente.
- À direita (WebView2 + plotly.js, sem internet): convergência (hipervolume por geração;
  com 1 objetivo, o melhor valor), frente de Pareto 2D/3D com clusters, coordenadas
  paralelas (objetivos + parâmetros) e a tabela das soluções. Atualiza a cada 0,5 s
  (`GET /progresso`). Sem otimização no servidor, mostra o último
  `resultados/<caso>/resultado.json`.
- Clique numa solução (ponto ou linha da tabela) e em **Aplicar no Grasshopper**: os
  sliders recebem os valores e a geometria aparece no Rhino (só com a otimização parada).
- **Modo** (4f5): *GH* (o Grasshopper gera cada variante, como antes) ou *nativo: prédio / treliça* (o
  servidor gera a geometria e avalia; o GH não recalcula nada durante a otimização). No nativo, os
  sliders só definem o genoma: os nomes deles são os parâmetros do gerador (`janela_N`, `rotacao_graus`…,
  veja `GET /geradores`), e os outros parâmetros vêm de linhas `fixo.<nome> = valor` no painel `opcoes`
  (sem elas, o padrão: a sala de exemplo). Também dá para escrever `gerador = predio` no painel `opcoes`.
  Na sala de exemplo 48 × 20: ~2,4 s no servidor contra 20,3 s pelo GH.

Conferência: `plugin/grasshopper/conferir_janela.py` (roteiro no próprio arquivo).

## Programa (4e): Lote, Programa e Ambiente

Aba *Arara → Programa*. Todos escrevem o formato do `programa.json` (módulo `programa`);
nenhum altera a geometria do usuário.

- **Lote**: curva fechada e plana (do Rhino: botão direito → *Set one Curve*; ou do GH) →
  `lote` (JSON, pontos em metros) e `area`. Arcos viram polígono com flecha ≤ 1 cm.
- **Programa**: `usos` (textos) + `areas` (m², na mesma ordem; podem vir de sliders) +
  `adjacencias` (`sala-cozinha`, `sala-cozinha:2` com peso, ou `sala, cozinha, 2` se o nome
  tiver hífen) + `lote` (opcional) e os limites `parede_max` / `comprimento_min` → `programa`
  e um `resumo` para conferir.
- **Ambiente**: `piso` + `nome` → um piso com nome (mostra o nome no Rhino). Ligue na entrada
  `piso` do Otimizar junto com os outros pisos; pisos sem nome contam como circulação.
- **Otimizar** ganhou a entrada `programa` (a última, para os `.gh` antigos abrirem com as
  entradas no lugar): ligue a saída do Lote e/ou do Programa (vários fios: juntados em ordem).
  O painel `opcoes` aceita `necessidades = arquivo.json` (vem antes dos componentes).
- Métricas: `programa.area_construida`, `ca`, `taxa_ocupacao`, `altura`, `recuo_min` (com o
  lote) e `atendimento_programa`, `desvio_programa`, `eficiencia_planta`, `adjacencia`,
  `distancia_ponderada` (com os ambientes). Ex.: `programa.ca <= 4`, `programa.recuo_min >= 3`.
- O Otimizar GhPython (`otimizar_gh.py`) também entende os pisos do Ambiente e o
  `necessidades =`; uma entrada `programa` só existe nele se for acrescentada à mão.

Conferência: `plugin/grasshopper/conferir_programa.py` monta uma definição com tudo ligado
(casa com sala, cozinha, quarto, banheiro e corredor em `casa_programa.py`, num lote de
24 × 30 m). Aperte `avaliar` e rode `.venv\Scripts\python.exe ferramentas\conferir_programa.py`:
compara as 10 métricas com a conta à mão (precisa dizer TUDO CERTO). O `avaliar` grava
`testes/referencias/gh/variante_programa_gh.json` (não precisa ir para o git).

## Cena e análise (4f3)

Aba *Arara → Cena*. A cena é só uma etiqueta: nada é copiado, apagado nem alterado no Rhino.

- **Clima**: `epw` (caminho) → `clima` e `local` (cidade, latitude, longitude, fuso e altitude
  do cabeçalho do EPW; para mudar o local, troque o arquivo).
- **Edifício**: uma entrada por rótulo (`fachada`, `vidro`, `cobertura`, `piso`, `interno`;
  `piso` aceita o Ambiente) → `cena`. Geometria do GH ou do Rhino, sem bake; a pré-visualização
  pinta cada rótulo de uma cor.
- **Entorno**: `entorno` (chão e praças avaliados: UTCI, perda de sol) e `contexto` (só
  sombra) → `cena`. Fixo: vai uma vez só ao servidor na otimização.
- **Genes**: ligue os sliders e Value Lists (mesmas regras do `genoma`) → `genes` e os
  `parametros` como vão ao servidor.
- **Otimizar** ganhou `cena`, `clima` e `genes` (no fim, depois de `programa`). A cena se soma
  às entradas por rótulo; o Clima manda no `epw =` do painel; `genes` substitui `genoma`
  (ligar os dois dá erro). Nada muda para os `.gh` antigos.

Aba *Arara → Análise*: um componente por módulo, para a variante do canvas. Entradas
`cena`, `clima`, `metricas` (vazio = todas do módulo, menos `ga` e `medi_horas`, que são
lentas; aceita `da` ou `sol_luz.da`), `nivel` (padrão rápido), `opcoes` (as mesmas chaves do
Otimizar; `caso = nome` grava `resultados/<caso>/analise_<módulo>.json`) e `ao_vivo`. O
`/avaliar` roda em segundo plano: o Grasshopper não trava, a mensagem "calculando…" aparece e
vale só o último pedido. Durante uma otimização as análises ficam paradas.

Campos (4f3b): **Sol e luz** e **Térmico** têm `campo`, `min` e `max` e devolvem `malha`
(colorida com a paleta escolhida; padrão: Ladybug), `campo` (valor por sensor) e `legenda` (também desenhada
à esquerda da vista). Campos: `radiacao` (padrão; fachada, vidro e cobertura), `horas_sol`
(fachada, vidro, cobertura e entorno), `da` (plano de trabalho a 0,8 m), `utci_conforto`
(padrão do Térmico se houver entorno), `utci_calor`, `utci_frio` (pessoas na praça, desenhadas
no chão). `campo = nenhum` desliga. Com o vento local (5a4): `utci_conforto_local`, `utci_calor_local`,
`utci_frio_local`, como métricas e campos. Rodam o LBM do vento (minutos), por isso só quando pedidos. No GH,
`terreno = …` e `setores = …` nas opções do Térmico; no painel, valem os da aba Vento.

**Vento** (5a5) também tem campos: `velocidade_pedestre` (padrão), `razao_velocidade` e `lawson_*` (grade a
1,5 m em volta do projeto, desenhada no chão) e `cp` (nos vidros). Opções: `terreno = campo | suburbio |
cidade` (padrão cidade), `setores = n` (direções; padrão 4 / 8 / 16 pelo nível), `fracao_operavel = 0.5`.
Cada avaliação roda uma simulação LBM por direção e leva minutos: `ao_vivo` começa **desligado**
(ligue para calcular). O Otimizar e o modo nativo passam as mesmas opções.
Visualização (5a6), de UMA direção: campos `setas` (a 1,5 m), `linhas_corrente` (tubos), `corte_horizontal`
e `corte_vertical` (no sentido do vento), em m/s. Opções: `visual_direcao = graus` (de onde o vento vem;
padrão: a mais frequente), `corte_z = 1.5` (m acima do chão), `instantaneo = sim` (cortes do último instante
em vez da média), `linhas_espessura = 0.4` (m, diâmetro dos tubos; padrão 0,3 célula). No painel: seção **Visualização** da aba Vento. Pedem uma simulação a mais (cache próprio).
**Limite conhecido do vento:** em bairro denso, com ruas estreitas entre quadras baixas, a velocidade a 1,5 m tende a sair
baixa (no ensaio D do AIJ, 35 a 40% abaixo do medido). Ali, confie mais na comparação entre variantes do que no valor.

Cores (modificador de cor): o componente **Cores** (aba Arara → Análise) escolhe a paleta da
malha e da legenda. Botão direito → `Paleta` → grupo → paleta (cada uma com uma amostra): a do
Ladybug (padrão) e as 294 do jifto (Analíticas, Cromáticas, Naturais e as de cada análise do
jifto, vivas e suaves). Entradas: `paleta` (nome ou `grupo / nome`, manda sobre o menu), `cores`
(cores próprias, do mínimo ao máximo), `faixas` (0 = contínua, n = n faixas iguais) e `inverter`.
Ligue a saída `paleta` na entrada `paleta` (a última) de Sol e luz ou Térmico; um texto com o nome
também vale. Paletas "em degraus" (as Analíticas do jifto) pintam uma faixa por parada; a legenda
mostra uma caixa por faixa com o limite de baixo. As paletas ficam em
`Arara.Cliente/paletas.json` (embutido no .gha), extraídas do jifto 1.5.1 instalado por
`ferramentas/extrair_paletas_jifto` (`dotnet run`).

Conferência: `plugin/grasshopper/conferir_cena.py` monta a sala de exemplo com os componentes
novos, as duas análises e dois Otimizar (um com cena + clima + genes, outro com as entradas
antigas). Aperte `avaliar` nos dois e rode `.venv\Scripts\python.exe ferramentas\conferir_cena.py`
(precisa dizer TUDO CERTO). Os `avaliar` gravam `testes/referencias/gh/variante_cena_gh.json`
e `variante_cena_rotulos_gh.json` (não precisam ir para o git).

## Painel no Rhino (4f4)

O `Arara.Rhino.rhp` traz o painel **Arara** (comando `Arara`): um trilho de ícones à esquerda,
como o jifto, e uma página por tema: **Cena**, **Sol e luz**, **Térmico**, **Vento**, **Carbono e custo**,
**Programa**, **Estrutura** e **Otimização**. A página é HTML (`web/painel.html`, `painel.css`,
`painel.js`) num WebView2, no estilo tipográfico suíço: fundo cinza, letras off-white, vermelho só para
destaque e uma cor por tema. A fonte é a Mundial (Adobe Fonts: ative-a no Creative Cloud); sem ela,
Helvetica/Arial. Tudo o que se muda nos componentes do Grasshopper também se muda no painel; os ajustes
ficam salvos no `.3dm`.

Instalar (uma vez): com o Rhino aberto, arraste `plugin\bin\Arara.Rhino.rhp` para a janela (ou
`PluginManager` → Install). Ele carrega com o Rhino; o `Arara.gha` depende dele.

- **Cena**: selecione objetos e clique num rótulo (Automático, Fachada, Vidro, Cobertura, Piso, Interno,
  Entorno, Contexto). Fica só o UserText `arara.rotulo` no objeto: a geometria nunca muda e o Ctrl+Z
  desfaz. **Automático** separa as faces de um sólido pela normal (parede entre 60° e 130° do zênite,
  acima cobertura, abaixo piso). A cena é lida pelas etiquetas: objetos escondidos, trancados ou em layer
  desligada continuam nela. EPW e local; "mostrar os rótulos na vista".
- **Materiais** (4g6): a biblioteca (construções brasileiras, Honeybee e ASHRAE; vidros; acabamentos) com
  busca, miniatura do corte e U, CT e atraso calculados pelo servidor. **Usar em todo o edifício** vale
  para todo o prédio (parede, cobertura, pisos, vidro; chão do entorno); **Aplicar à seleção** põe a
  construção só nos objetos escolhidos (UserText `arara.construcao.parede`/`.cobertura`, só fachada e
  cobertura) ou o acabamento (`arara.acabamento`, ex.: grama aqui, asfalto ali no entorno). Ctrl+Z desfaz.
- **Uma aba por módulo**: métricas, precisão, materiais (`rho_*`, `tau_vidro`), campo, mín./máx., paleta
  (as do componente Cores), faixas, inverter, cores próprias, opções avançadas (`chave = valor`, como o
  painel opcoes), **Calcular** (em segundo plano), "recalcular ao mudar a cena", resultado e a malha
  colorida com a legenda na vista. O pedido ao servidor é o mesmo dos componentes de análise da 4f3.
- **Vento** (5a5): além disso, o local (terreno, direções, fração das janelas que abre) e, no resultado,
  a rosa dos ventos do EPW (barras por faixa de velocidade, % das horas do ano; calmaria à parte).
- **Programa**: lote (curva marcada), usos e áreas-meta, **diagrama de adjacências** (bolhas com área
  proporcional à meta: Mover arrasta, Ligar liga dois usos, clique na ligação para o peso), ambientes
  (pisos com o UserText `arara.ambiente`, cor por uso na vista), critérios de adjacência, índices
  urbanísticos e meta × real; as ligações não atendidas ficam tracejadas em vermelho (o `/avaliar`
  ganhou `"detalhes": ["programa"]`, só acrescentado ao protocolo v1). Importa/exporta `programa.json`.
- **Estrutura**: rótulos Barra (curvas), Apoio e Carga (pontos); seção, pórtico/treliça, apoios, força,
  gravidade.
- **Otimização**, **Modo Grasshopper**: quem gera os projetos é um componente **Otimizar** aberto no
  Grasshopper (ele se registra no painel). Genes (marcar quais sliders entram; mín./máx. mudam o slider),
  geometria (o GH gera, ou o servidor com os sliders como genoma: o modo nativo da janela), objetivos
  (min/máx), restrições, algoritmo, população, gerações, semente, precisão, principal/trabalhador,
  Iniciar/Parar e os gráficos ao vivo; clicar numa solução e **Aplicar** leva os valores aos sliders. É a
  mesma configuração da janela da 4f2 (salva no `.gh`).
- **Otimização**, **Modo Nativo** (4f5, sem Grasshopper): escolha o gerador (**Prédio** ou **Treliça**) e
  marque na tabela os parâmetros que o otimizador mexe (mín./máx., em metros); os desmarcados ficam no
  valor fixo. Contexto e entorno do prédio = os objetos marcados assim na aba Cena (o edifício marcado não
  entra: o servidor gera o prédio). O servidor gera e avalia tudo; clicar num ponto do Pareto **mostra** a
  solução na vista (DisplayConduit, nada vai para o documento); **Criar no Rhino** põe a solução numa
  **layer nova** (`Arara nativo · solução N`), com a etiqueta de cada rótulo, e só quando você pede (o
  Ctrl+Z tira). A configuração fica no `.3dm`; o resultado em `resultados/nativo/`.

Comandos (também para scripts): `Arara` (abre o painel), `-AraraRotulo <rótulo|nenhum>`,
`-AraraAmbiente <uso|nenhum>`, (4g6) `-AraraConstrucao <parede|cobertura> <id|nenhum>`, `-AraraAcabamento <id|nenhum>`, `-AraraCalcular <módulo>`, `-AraraAjuste <seção> <chave> <valor>`,
`-AraraCena <caso> <arquivo>` (grava a cena lida), `AraraLimpar` e (4f5) `-AraraNativo <ação>`:
`modo gh|nativo`, `gerador predio|trelica`, `config <arquivo.json>`, `pedido` (grava o `/iniciar` em
`resultados/nativo/pedido_painel.json`), `iniciar` (espera o fim), `mostrar <i>`, `criar <i>`, `limpar`.

Maquete fora do Rhino: `web/maquete.html` (vista falsa + painel com dados de exemplo; sirva a pasta
`web/` por HTTP, ex. `python -m http.server`).

Conferência: num arquivo novo, `_-RunPythonScript` em `plugin/grasshopper/conferir_painel.py` (cria a
geometria de teste numa layer própria, marca, desfaz, esconde/tranca layers, calcula e monta o
Grasshopper com as análises da 4f3 nos mesmos objetos). Quando as análises calcularem:
`.venv\Scripts\python.exe ferramentas\conferir_painel.py` (precisa dizer TUDO CERTO).

Conferência do modo nativo (4f5): num arquivo novo (metros), `_-RunPythonScript` em
`plugin/grasshopper/conferir_nativo.py` (roteiro no arquivo: painel nativo, mostrar, Criar no Rhino, sala do
GH com os mesmos genomas e o componente Otimizar nos dois modos, com tempos). Depois:
`.venv\Scripts\python.exe ferramentas\conferir_nativo.py` (precisa dizer TUDO CERTO).

Conferência da aba Materiais (4g6): num arquivo novo (metros), `_-RunPythonScript` em
`plugin/grasshopper/conferir_materiais.py`; depois `.venv\Scripts\python.exe ferramentas\conferir_materiais.py`
(precisa dizer TUDO CERTO). Componente **Construção** (Arara → Cena): elemento (parede, cobertura,
piso_solo, piso_interno, vidro, acabamento) e id → linha para o painel opcoes, U, CT, atraso e os ids; com
geometria, a mesma geometria com a construção só dela, para o Edifício (ou o acabamento, para o Entorno).
