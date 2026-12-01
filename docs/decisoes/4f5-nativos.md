# Etapa 4f5 — parâmetros nativos (o servidor gera e avalia, sem o Grasshopper)

- 4f5 (2026-12-01). Plano aprovado pelo usuário antes de implementar. Decisões do usuário: "Criar no
  Rhino" grava a etiqueta `otimiza.rotulo` em cada objeto (as outras abas podem analisar a solução); o
  modo nativo atende sol_luz, térmico e carbono_custo com o prédio e estrutura com a treliça (o
  `programa` precisa de ambientes, que o protótipo não tem).
- Protocolo v1, só acrescentado: `/iniciar` aceita `"gerador": "predio" | "trelica"` e `"fixos"`
  (`{nome: valor}` dos parâmetros fora do genoma); as faixas continuam no `parametros` de sempre (sem
  formato novo). `GET /geradores` (catálogo: parâmetros com faixa, padrão e descrição, `genoma_padrao`,
  `fixas` aceitas) e `POST /gerar` (parâmetros → geometria do protocolo nas unidades do modelo, sem
  contexto; é o que o Rhino desenha). `/estado` e `resultado.json` (`info`) dizem o `gerador` e os `fixos`.
  Nome fora do catálogo = erro 400; a treliça recusa `fixas`.
- Servidor (`servidor/geradores.py` + `servico.py`): a mesma `Otimizacao`/`Sessao` do modo GH. No nativo o
  lote não vai para a fila: `_novo_lote` passa os índices novos (fora do cache e sem repetidos) para a
  thread da GPU, que gera com `Gerador` (= `predio_de` / `trelica_pratt_de`) e avalia em seguida. Os
  `/tarefas` ficam vazios, então um Rhino trabalhador não tem o que fazer (a `Configuracao` recusa
  trabalhador + nativo). Variante que o gerador não monta (ex.: treliça com 0 painel) = inviável, como um
  erro do GH. Contexto/entorno do prédio vêm de `fixas` (decodificadas uma vez, em metros) e entram em
  toda variante; o `resultado.json` leva o prédio sem eles, como no modo GH.
- Padrões do prédio = a sala de exemplo do GH (`sala_exemplo.py`): 6 × 12 × 3 m, janela norte 40%, genoma
  janela_N/L/S/O (0–0,8, 2 casas) + rotacao_graus (−45 a 45, inteiro). Com isso o mesmo genoma dá a mesma
  sala nos dois modos sem configurar nada. Cuidado achado no teste: `predio_de({})` não tem janela (o
  padrão N 40% é do `predio()`), por isso o catálogo dá `janela_N = 0,4` explicitamente.
- Rhino: o `.rhp` só mostra. `HospedeiroNativo` (`Otimiza.Rhino/Nativo.cs`) faz no painel o papel do
  componente Otimizar: tabela de parâmetros (catálogo do servidor + escolhas salvas no `.3dm`,
  `doc.Strings` "otimiza"/"nativo"), pedido com contexto/entorno das etiquetas da aba Cena (o edifício
  marcado não entra), Iniciar/Parar em segundo plano, Rodando pela rodada do `/progresso`. Clicar num ponto
  do Pareto chama `/gerar` e o `DisplayConduit` desenha a solução por rótulo (contorno, sem as diagonais);
  nada vai para o documento. **Criar no Rhino** (só quando o usuário pede) põe a solução numa layer nova
  (nome único `Otimiza nativo · solução N`), só objetos novos, num registro de desfazer. Comando
  `-OtimizaNativo` para scripts (modo, gerador, config, pedido, iniciar, mostrar, criar, limpar).
- Seletor de modo: no painel, "Modo: Grasshopper | Nativo" (salvo no `.3dm`, `modo_painel`). Na janela da
  4f2, a lista "modo: GH | nativo: prédio | nativo: treliça" (`Configuracao.Gerador`, salva no `.gh`; vai
  para as opções como `gerador = …`, então o painel `opcoes` também pode mandar). No nativo da janela os
  sliders só definem o genoma (os nomes são os parâmetros do gerador) e os outros parâmetros vêm de
  `fixo.<nome> = valor` no painel `opcoes`; o laço do componente (`Ciclo`) funciona sem mudança: o
  servidor não dá tarefas e ele só acompanha até o fim. `.gh`/`.3dm` antigos = modo GH.
- Validação (`testes/test_nativo.py`, 7 testes; `test_cliente_cs.py` ampliado):
  - nativo = `otimizar_problema` direto, mesma semente: mesmos projetos em todas as gerações e F iguais
    (rtol 1e-9) com a treliça (NSGA-II e GA, `fixos` vão/carga) e com o prédio (rtol 1e-6; torre em
    `fixas` em mm; métricas determinísticas do sol_luz: radiação e ASE). O DA/UDI (path tracing) varia
    com a composição do lote, e o cache do servidor tira do lote os projetos já vistos: por isso a
    igualdade exata usa as métricas determinísticas;
  - `/gerar` = `predio_de` / `trelica_pratt_de` (vértices em mm e cm voltando a metros, nós e barras);
  - mesmo genoma → mesma geometria: o gerador nativo × a sala exportada pelo GH
    (`testes/referencias/gh/variante_sala_gh.json`): áreas por rótulo iguais (fachada 100,8, vidro 7,2,
    cobertura e piso 72, torre 2680 m²) e normais iguais; τ e FS do vidro iguais;
  - C# (console de testes): catálogo → tabela → pedido (genoma marcado, faixas, fixos, erros de mín. ≥ máx.
    e de nada marcado), `gerador = trelica` + `fixo.*` pelas opções da janela, o `Ciclo` termina sem gerar
    nada (0 chamadas) e a frente é a do `otimizar_problema` direto; `Configuracao` ida e volta, antiga = gh.
  - pytest completa: 243 testes passam (236 + 7).
- Medido (`scripts/medir_nativo.py`, sem Rhino; sala 48 × 20, DA × UDI × ASE, rápido, NSGA-III, torre de
  contexto): **2,3–2,4 s** contra 20,3 s pelo GH na 4c (≈ 8,5×; previsto ~3 s). Gerar 0,7 ms/variante, GPU
  1,2 ms/variante (GPU total 1,2 s); o resto é o pymoo e a espera entre gerações. A 1ª chamada num
  processo novo leva ~5–15 s a mais (carga da GPU e matrizes do céu).
- Conferência no Rhino: `rhino/grasshopper/conferir_nativo.py` + `scripts/conferir_nativo.py` (hash da
  geometria do usuário depois de otimizar, mostrar e Criar no Rhino; pedido do painel; a sala do GH com 6
  genomas da frente × o gerador; o componente Otimizar nos dois modos, com tempos). Conferido no Rhino 8
  (2026-12-01): hash igual depois de otimizar, mostrar, Criar no Rhino (4 objetos só na layer nova
  `Otimiza nativo · solução 1`, com as etiquetas cobertura/fachada/piso/vidro) e do Grasshopper; pedido do
  painel = genoma e fixos da sala, só o contexto em `fixas`; as 6 soluções da frente com o genoma nos
  sliders da `sala_exemplo.py` = gerador nativo (áreas e normais por rótulo). Na 2ª rodada o arquivo já
  tinha a torre da 1ª (contexto com 2 torres iguais, 5360 m², 8 pontos distintos): o painel mandou
  exatamente o que estava marcado; o script agora recusa um arquivo que não esteja vazio.
- Tempos no Rhino (sala 48 × 20, DA × UDI × ASE, rápido, NSGA-III, semente 0):

  | caminho | no Rhino | no servidor |
  |---|---|---|
  | componente Otimizar, modo GH (o GH gera; 5,9 ms/variante no GH, GPU 1,2) | 13,5 s | 12,5 s |
  | componente Otimizar, modo nativo (janela) | 2,8 s | 1,8 s |
  | painel, modo nativo | 2,6 s | 2,2 s |

  Nativo ≈ 5× o GH desta rodada e ≈ 8× os 20,3 s da 4c (o GH ficou mais rápido que na 4c: 5,9 contra
  12,7 ms/variante). O previsto era ~3 s.
- Defeitos achados na conferência: (1) o painel, solto da lateral, abria como uma janelinha de ~100 px (só
  o trilho): `PainelOtimiza.MinimumSize` = 380 × 520; (2) o relatório do script não gravava (um número
  `Single` do .NET no JSON): a gravação converte esses valores e guarda o erro do roteiro no próprio
  `conferencia.json`.
