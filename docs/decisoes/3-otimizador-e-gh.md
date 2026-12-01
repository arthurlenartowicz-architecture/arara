# Etapa 3 e 3b — otimizador, Pareto, servidor, protocolo v1, Otimizar no GH, modo trabalhador

Decisões registradas (texto movido do CLAUDE.md em 2026-12-01, sem mudanças).

- Etapa 3 (2026-11-27): pymoo 0.6.2 instalado (traz scipy, matplotlib; lock
  atualizado). `nucleo/parametros.py`: `Continuo`, `Inteiro`, `Categorico`,
  `Espaco`. O otimizador vê só u ∈ [0, 1] por parâmetro; inteiro/categórico =
  faixas iguais de u (sem viés), e um Repair do pymoo leva os discretos ao centro
  da faixa (mesmo projeto = mesmo vetor → duplicatas eliminadas). Operadores
  padrão (SBX + mutação polinomial) para todos os tipos. Gerador = função
  dict → Variante ou Estrutura; `cena_de` monta a CenaLote da população
  (`prototipos.predio_de`, `estrutura.prototipos.trelica_pratt_de` + catálogo `TUBOS`).
- Otimizador (`otimizacao/otimizador.py`): `otimizar(espaco, avaliador, nomes, ...)`,
  avaliador = lista de dicts → (F para minimizar, violação), uma chamada por
  geração; `avaliador_motor`/`otimizar_problema` ligam ao `motor.avaliar_problema`
  (cache do clima mantido entre gerações). `auto` = NSGA-II com 2 objetivos,
  NSGA-III com 3+ (direções de referência "energy", nº = população); RVEA opcional.
  Restrição única G = violação. NaN/inf → F = 1e12 e violação 1e6 (inviável).
  Todas as avaliações ficam no `Resultado`; a frente sai desse arquivo (viáveis,
  sem repetidas, não dominadas), `F_final` = população final. `objetivos` volta
  ao sentido original (max positivo).
- Pareto (`otimizacao/pareto.py`): não dominadas (pymoo), IGD, hipervolume,
  clusters k-means nos objetivos normalizados (representante = mais perto do
  centro; numerados pelo 1º objetivo), coordenadas paralelas (PNG, objetivos +
  parâmetros), `exportar` → `resultado.json` (soluções em ordem do 1º objetivo,
  no máx. 200, com geometria) + `paralelas.png`.
- Validação 3 (`testes/test_otimizacao.py`): ZDT1/2/3 (NSGA-II, 100 × 200): IGD
  do arquivo ≤ 0,0022, da população ≤ 0,006. DTLZ2 (frente = esfera):
  3 obj NSGA-II dist. à esfera 0,008, IGD 0,077; NSGA-III 0,0008 e IGD 0,0091
  (ideal com 92 pontos 0,0083) → com 3 objetivos o NSGA-III espalha bem melhor;
  por isso o `auto` passou a usar NSGA-III a partir de 3 objetivos (decisão do
  usuário, 2026-11-27; o plano original era NSGA-II até 3);
  5 obj NSGA-III e RVEA no IGD ideal (0,1784 com 126 pontos). Treliça Pratt
  (altura contínua, nº de painéis inteiro, tubo categórico; massa × flecha com
  utilização ≤ 100%): NSGA-II com 400 avaliações chega a 100,05% do hipervolume
  da busca exaustiva (735 projetos). sol_luz rápido (janelas + rotação, sDA × ASE)
  como teste de integração.
- Tempos: treliça 60 × 30 no nível padrão 0,5 s (a 1ª chamada da GPU num processo
  novo leva ~11 s a mais: carga do cuSOLVER); sala com torre, 48 × 20, DA × UDI ×
  ASE no nível rápido: ~10 s.
- Rhino (MVP): `scripts/otimizar_exemplo.py <caso>` grava `resultados/<caso>/`;
  `rhino/grasshopper/montar_pareto.py` monta `pareto.gh` com um GhPython
  (`pareto_rhino.py`, IronPython, lido do disco) que lê o resultado.json e
  mostra a solução escolhida (slider), a frente lado a lado e os parâmetros
  (`valores` para sliders); botão `rodar` chama o Python da `.venv`. Conferido no
  Rhino 8 pelo usuário (2026-11-27): montagem, botão `rodar`, slider, tabela e
  `todas` funcionando; `pareto.gh` versionado (pequeno, como o `validar_karamba.gh`). Os parâmetros
  ainda vêm dos protótipos em Python (geometria do Rhino como parâmetro fica
  para o plugin C#, Etapa 4).
- Etapa 3b (2026-11-27): **GH gera, Python avalia.** `otimizacao.Sessao` = ask/tell do
  pymoo (infill → avaliar → advance, mesma sequência do `minimize`: resultado idêntico
  com a mesma semente); `otimizar()` virou um laço sobre ela. `Continuo.casas` (casas
  do slider): valor decodificado já arredondado e o reparo leva u ao valor arredondado
  (parâmetro gravado = geometria avaliada; repetidos somem).
- Servidor (`src/otimiza/servidor/`): `protocolo.py` (JSON ↔ Espaco, Problema em texto
  "max x.y" / "x.y <= v", Variante por rótulo, Estrutura por linhas + pontos),
  `servico.py` (fila de tarefas + thread única da GPU), `rede.py` (`ThreadingHTTPServer`
  em 127.0.0.1:8765, só stdlib). Escolhas para não haver gargalo: geometria em base64
  float32/int32 (sai direto do `ToFloatArray`/`ToIntArray` da RhinoCommon, sem laço em
  IronPython); contexto/entorno mandados uma vez (`fixas`) e fora do resultado.json;
  projetos repetidos saem do cache (não voltam ao GH); fila com reatribuição (120 s)
  para vários Rhinos/Compute no futuro sem mudar o protocolo; avaliação na thread da
  GPU enquanto o HTTP responde "aguardar". Medido (sala, rápido, DA+UDI+ASE): HTTP +
  decodificação 0,18 ms/variante, GPU 6,6 ms/variante → o custo fica no recálculo do GH.
- Componente Otimizar (`otimizar_gh.py`, IronPython lido do disco; `montar_otimizar.py`
  → `otimizar.gh` com a `sala_exemplo.py`): genoma = sliders (Integer → inteiro,
  Even/Odd → categórico, demais → contínuo com casas) e Value Lists (nomes). Laço num
  `Eto.Forms.UITimer` (fora do SolveInstance, blocos de 0,25 s): seta os sliders com
  `RaiseEvents = False` + `ExpireSolution(False)`, `NewSolution(False)`, e o próprio
  componente captura a geometria no seu SolveInstance (modo captura). Vista sem redraw
  durante o laço; Esc/parar gravam o parcial; no fim restaura os sliders. Breps malhados
  com `MeshingParameters.Minimal` (planos: poucos triângulos; os sensores vêm da nossa
  subdivisão). Pareto ganhou `aplicar` (acha os sliders pelo GUID em `info.cliente`).
- Grade de sensores: `ceil(√área/espaçamento)` com folga relativa de 1e-6 (6,0000001 de
  ruído de float, ex.: geometria em mm, dava 7 divisões e mudava a ASE). Todos os
  testes de validação seguem iguais.
- Testes 3b: `test_servidor.py` (protocolo; dois clientes falsos por HTTP na mesma fila;
  servidor = `otimizar_problema` direto, mesma semente; erro de geometria → inviável;
  sala pelo protocolo em mm com contexto em `fixas` = protótipo nas 6 métricas do
  sol_luz) e `test_gh.py` (sala exportada pelo `avaliar` do GH × `predio_de`).
- Validação GH (2026-11-27, Rhino 8, sala com janela N 40%, rotação 0): áreas e normais
  por rótulo iguais ao protótipo; no nível validação radiação na cobertura igual
  (731,98), fachada +0,15%, DA −0,04, UDI +0,01, sDA −0,35 ponto. No rápido a cobertura
  deu −2,3%: o `MeshingParameters.Minimal` sem SimplePlanes fez uma grade (32
  triângulos na cobertura, 182 na fachada × 2 e 14 no protótipo) e com a grade de 2 m
  os sensores caem em outros lugares. Por isso o teste compara no validação e o
  `minima` do componente liga `SimplePlanes`. Malhar + converter a sala no GH: ~1 ms.
  Gabarito em `testes/referencias/gh/variante_sala_gh.json` (versionado).
- Otimização pelo GH (2026-11-27, Rhino 8, sala de exemplo, 5 sliders, DA × UDI × ASE,
  rápido, NSGA-III 48 × 20): 960 avaliações em 19,2 s, 959 geradas no GH (1 do cache).
  GH 15,8 ms/variante (sliders → NewSolution → malha → base64) = 79% do tempo; GPU
  1,3 ms/variante = 6%; o resto é HTTP e espera do timer. O gargalo é o recálculo do GH,
  como previsto: para acelerar, vários Rhinos/Compute na mesma fila (protocolo pronto).
- `otimizar.gh` traz Otimizar e Pareto na mesma definição (`montar_otimizar.py` chama
  `adicionar_pareto` do `montar_pareto.py`, carregado com `_SO_FUNCOES`): cada montador
  criava um documento novo e um "fechava" o outro. Conferido no Rhino 8 (2026-11-27):
  Pareto recarrega no fim da otimização e o `aplicar` leva a solução aos sliders.
- Modo trabalhador (2026-11-27): vários Rhinos no mesmo PC dividem a geração. `modo =
  trabalhador` no `opcoes`: não chama `/iniciar`, espera `estado` = gerando, confere os
  nomes do genoma (`/estado` → `parametros`), pega tarefas da mesma fila e, no fim,
  espera a próxima otimização até `parar`. Servidor: id das tarefas `rodada-geração-
  índice` (resposta de otimização antiga é ignorada), `POST /devolver` (trabalhador que
  para devolve as não feitas na hora; senão voltam em 120 s). `lote` padrão 16 → 4 (com
  16 e população 48, dois Rhinos ficavam 32/16). Testado sem Rhino (`test_devolver_e_
  rodada_antiga`). Esc é global (GetAsyncKeyState): para todos; o botão `parar` para um só.
- Conferido com dois Rhinos (2026-11-27, sala 48 × 20): 12,7 s contra 19,2 s só com o A
  (1,5×); A gerou 516, B 444. Perdas: espera de 0,1 s por consulta enquanto a GPU avalia
  (~65 ms/geração) → baixada para 0,02 s; o resto é a barreira de cada geração (todos
  esperam a GPU e o último lote). Na 1ª tentativa o B não entrou e não deixou pista
  (provavelmente servidor/código antigo ainda carregado); com o diagnóstico ("Trabalhador
  vê: …" e contador na mensagem) entrou normalmente. O log do componente agora se
  atualiza quando o laço escreve (ScheduleSolution → ExpireSolution).
