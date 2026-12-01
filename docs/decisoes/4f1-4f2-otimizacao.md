# Etapas 4f1 e 4f2 — 1 objetivo (GA/CMA-ES), semente dos raios, progresso e janela de Otimização

Decisões registradas (texto movido do CLAUDE.md em 2026-12-01, sem mudanças).

- 4f1 (2026-11-27): `auto` 1 objetivo → GA (`pymoo` GA: mesmos SBX + mutação polinomial e
  reparo dos discretos do NSGA-II; torneio e sobrevivência "viável primeiro, depois menor F").
  `algoritmo = cmaes` (pymoo CMAES sobre o `cma` 4.6.0): recusa inteiro/categórico; lote =
  população (1º lote = amostra LHS do mesmo tamanho, x0 = o melhor), sigma 0,25 do intervalo,
  tolfun/tolx 1e-11 (pode parar antes das gerações pedidas). O CMAES do pymoo ignora o Repair e
  põe os inviáveis em inf (se todos forem inviáveis ele fica cego): no nosso problema o CMA-ES
  vê F = 1e13 + violação nos inviáveis, sem restrição para o pymoo (só a ordem importa, então
  equivale ao "viável primeiro" do GA); o registro guarda F e violação reais. ga/cmaes com 2+
  objetivos → erro. `Resultado.melhores(n)`: n melhores viáveis distintos; com 1 objetivo o
  `exportar` grava os 20 melhores (a frente seria só o melhor), em ordem.
- Validação 4f1 (`testes/test_mono_objetivo.py`, ótimos deslocados para x* = 1,234 em
  [−5,12; 5,12]): esfera 10D (100 × 200) GA f = 1,4e-5, CMA-ES 5e-14 (13 mil avaliações, parou
  pela tolerância); Rastrigin 2D os dois no ótimo global; 5D (100 × 100, 3 sementes) GA
  ≤ 0,001 e CMA-ES 0, aleatória com o mesmo orçamento 17,1; restrição ativa (x0 ≥ 3) GA
  +0,03% de f*, CMA-ES exato, ambos viáveis. Treliça Pratt, massa com utilização ≤ 100% e
  flecha ≤ L/250 (4,8 cm): GA 400 avaliações 143,5 kg × busca exaustiva (735) 143,2 kg (+0,2%).
  Servidor com 1 objetivo = `otimizar_problema` direto (mesma semente; `test_servidor`).
  Conferência no Rhino: `rhino/grasshopper/conferir_1objetivo.py` (monta a definição com
  Otimiza.gha, `max sol_luz.da`, caso `sala_1obj`, salva em `resultados/`) e
  `scripts/conferir_1objetivo.py` (lê o resultado.json, reavalia pelo protótipo, compara com a
  busca aleatória e com a otimização de 3 objetivos).
- Conferido no Rhino 8 (2026-11-27, Otimiza.gha, sala de exemplo, `max sol_luz.da`, rápido,
  48 × 20): algoritmo ga, 960 avaliações (937 geradas no GH), 28,3 s; 20 soluções distintas em
  ordem; melhor = todas as janelas 80% (rotação −45°), DA 93,79. Reavaliadas pelo protótipo em
  Python: |dif| máx 0,03 ponto (já com a semente por variante). Busca aleatória com o mesmo
  orçamento 93,69; maior DA da otimização de 3 objetivos (sala_gh) 93,62. O DA máximo da sala é
  um platô fácil (as 20 melhores têm DA 93,79): serve para conferir o fluxo, não para mostrar
  vantagem do GA (isso está nos testes: Rastrigin, treliça).
- Semente dos raios (achado na 4f1): o DA de um projeto dependia dos vizinhos de lote (a
  semente seguia a posição no lote). 192 salas, lote 192 × lotes de 48: rápido |dif| média 0,09,
  p95 0,30, máx 1,6 pontos; padrão 0,02 / 0,05 / 0,56. Corrigido: motores B e C usam como
  semente a posição do sensor/pixel dentro da própria variante (`Cena._indice_local`); a mesma
  variante dá o mesmo valor em qualquer lote, e variantes diferentes usam os mesmos números
  aleatórios por sensor (comparar projetos tem menos ruído). Com uma variante só nada muda
  (índice local = índice antigo): validações 1c/1d/1e iguais. Teste: `test_semente_lote.py`
  (sala sozinha, no início, no meio e no fim do lote; falhava com o código antigo).
  Na sala de exemplo o DA máximo é fácil (janelas grandes): GA 93,8 × busca aleatória 93,7.
- O CMA-ES do pymoo não é reprodutível entre processos/ordens de teste (depende de estado
  global de números aleatórios): no Rastrigin 5D a semente 0 deu 0 sozinha e 1,99 na suíte.
  O `test_sessao_igual_ao_otimizar` (mesmo processo) continua idêntico.
  Causa achada (2026-12-01): o pymoo passa a semente ao `cma` como está, e o `cma` trata
  seed 0/None como "relógio" (`np.random.seed()` sem argumento). Corrigido no `otimizador.py`
  (`_CMAES`): o `cma` recebe semente + 1 e reinicia o gerador global do numpy com ela, então o
  resultado não depende mais do processo nem dos testes anteriores. O `np.random.seed(0)` do
  Rastrigin 2D saiu; `test_cmaes_reprodutivel` confere (mesma semente com estados globais
  diferentes = mesmo resultado). Rastrigin 2D cmaes: 10 de 10 execuções iguais (f = 0).
- 4f2 (2026-11-27), servidor: `otimizacao/progresso.py` (`Progresso.registrar` por lote, com
  os mesmos F/violação do registro da Sessao): histórico por geração (avaliações, viáveis,
  n na frente, melhor por objetivo no sentido original, hipervolume) e a frente atual (=
  `Resultado.frente()`; 1 objetivo = `melhores(20)`), até 300 pontos com clusters, refeita só
  quando chega geração nova. Hipervolume com normalização FIXA (ideal/nadir dos viáveis da 1ª
  geração com algum, referência 1,1): nunca diminui; até 3 objetivos exato (pymoo), 4+ Monte
  Carlo com 20 mil amostras fixas em [−1; 1,1]^m (também nunca diminui). `GET /progresso
  [?desde=g]` = `/estado` + `parametros_espaco` + histórico + frente (só acrescentado ao v1).
  Testes: `test_progresso.py` (ZDT1: frente = a do Resultado em toda geração, HV igual ao
  calculado à parte; DTLZ2 4 obj.; 1 objetivo; inviáveis/NaN) e `test_servidor` (rota HTTP).
- 4f2, janela: `rhino/plugin/Otimiza.UI/JanelaOtimizacao.cs` (Eto Form, sem Grasshopper;
  quem abre implementa `IAnfitriao`) + modelo sem tela em `Otimiza.Cliente/Configuracao.cs`
  (`Catalogo` do `/metricas`, `Configuracao` → problema em texto, JSON salvo no .gh,
  `DeProblema` lê o painel, `DadosGraficos.DeResultadoJson`). Gráficos num WebView (Eto 2.11 do
  Rhino 8 = WebView2) com `rhino/plugin/web/janela.html` + `graficos.js` + plotly.js 2.35.2
  local (versionado, MIT, 4,56 MB, SHA-256 conferido com o do jsdelivr). C# → JS:
  `ExecuteScriptAsync("otimiza.atualizar(json)")` só quando os dados mudam (consulta a cada
  0,5 s; servidor fora do ar: tenta a cada 3 s com timeout de 0,4 s para não travar). JS → C#:
  `window.eto.postMessage` (ou o título da página, `DocumentTitleChanged`). Componente:
  duplo clique/menu abre a janela; config em `Write/Read` (chave `otimiza.janela`); painel
  `problema` ligado manda; painel `opcoes` sobrescreve nivel/populacao/geracoes/algoritmo
  (linhas da janela entram antes); Iniciar da janela = `pedidoIniciar` + `ExpireSolution`;
  Aplicar = `Genoma.Aplicar` num `ScheduleSolution`. `.gha` passa a referenciar Rhino.UI
  (`RhinoEtoApp.MainWindow` como dono da janela) e copia `web/` para `bin/web/`.
  Página conferida no navegador do app com dados reais (treliça 1 e 2 obj., DTLZ2 3 obj.):
  achou e corrigiu gráfico invadindo a tabela (altura fixa de 450 px do plotly) e eixo z
  preso ao trocar de 2 para 3 objetivos. Testes C#: `test_cliente_cs.py` (catálogo, problema
  da janela usado na otimização de verdade, ida e volta do JSON, painel → janela, erros,
  painel opcoes manda, `/progresso` e `resultado.json` convertido = mesma frente).
  Conferência no Rhino: `rhino/grasshopper/conferir_janela.py`.
- Conferido no Rhino 8 (2026-11-27, Otimiza.gha, sala de exemplo sem painel `problema`): a
  janela abre no duplo clique, lista as métricas do servidor, e os objetivos marcados nela
  (DA max, ASE min, UDI max) foram os da otimização (auto → NSGA-III, 48 × 20, rápido): 960
  avaliações em 21,5 s (GH 14,7 ms/variante, GPU 1,4 ms). Gráficos no WebView2 do Rhino
  atualizando por geração (convergência, Pareto 2D/3D, coordenadas paralelas); Aplicar levou a
  solução aos sliders e à sala no Rhino; objetivos voltam ao reabrir o .gh salvo. Sem erros.
- `test_rastrigin_2d_global[cmaes]` dependia da ordem dos testes (falhava sozinho; com o
  `test_campos.py` da 4f3 passou a falhar também na suíte): o `cma` usa o gerador global do
  numpy. O teste agora fixa `np.random.seed(0)` antes de otimizar: passa sozinho e na suíte.
  (Não bastava: falhava ~1 em 3 execuções. Causa e correção definitiva na 4f1, `_CMAES`.)
