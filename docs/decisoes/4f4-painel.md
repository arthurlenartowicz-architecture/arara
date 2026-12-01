# Etapa 4f4 — painel Otimiza no Rhino (.rhp)

Decisões registradas (texto movido do CLAUDE.md em 2026-12-01, sem mudanças).

- 4f4 (2026-12-01), painel no Rhino. Decisões do usuário: a página inteira é web (WebView2 num painel
  Eto, `rhino/plugin/web/painel.html` + `painel.css` + `painel.js`), não controles Eto nativos (estilo
  tipográfico suíço e o diagrama editável só ficam bons em HTML/SVG); modelo de aba = jifto (trilho de
  ícones à esquerda, uma página por tema); fundo cinza `#3B3B3A`, letras off-white `#F4F2EE`, cinza bem
  escuro `#1E1E1E` como preto (trilho, barra de estado), vermelho suíço `#E30613` só para destaque, uma
  cor por tema (sol `#F0B400`, térmico `#E0782F`, carbono `#3E8E5E`, programa `#2E5EAA`, estrutura
  `#6D5F8A`, cena `#8C8A85`); fonte Mundial (Adobe Fonts, ativada no Creative Cloud; sem ela,
  Helvetica/Arial); letras ~12% maiores que a maquete inicial; tudo o que se muda nos componentes do GH
  se muda no painel; aba Programa completa com diagrama de bolhas. Maquete aprovada antes de ligar
  (`web/maquete.html` + `maquete.js` + `maquete_dados.js`, dados reais do `/metricas` e das paletas).
- Estrutura: `Otimiza.Rhino.rhp` (projeto `rhino/plugin/Otimiza.Rhino`, namespace `Otimiza.Plugin`
  para não esconder o `Rhino.*`) compila `Otimiza.Cliente` + `Otimiza.UI` + o que o `.gha` e o painel
  dividem (`Geometria`, `Ambiente`, `Unidades`, `Servidor`, `Desenho` = malha colorida e legendas),
  `paletas.json` embutido e `web/` copiada para `bin/web/`. O `.gha` deixou de compilar esses arquivos e
  referencia o `.rhp` (ProjectReference, Private=false); versão 0.2.0. Resolução da DLL: o `.rhp` carrega
  com o Rhino (`AtStartup`) e responde ao `AssemblyResolve` por "Otimiza.Rhino"; se não estiver
  instalado, `PrioridadeOtimiza` (GH_AssemblyPriority) tenta `LoadPlugIn` e, por último, carrega o `.rhp`
  das pastas de componentes do GH só como biblioteca. Conferido no Rhino 8: o `.gha` carrega com o `.rhp`.
- Cena por etiquetas (`Otimiza.Rhino/Cena.cs`): UserText `otimiza.rotulo` (automatico, fachada, vidro,
  cobertura, piso, interno, entorno, contexto, lote, barra, apoio, carga) e `otimiza.ambiente` (uso do
  piso; manda sobre o rótulo). Lida com `ObjectEnumeratorSettings` incluindo escondidos, trancados e layer
  desligada; blocos viram cópias transformadas; "automático" separa as faces (Brep) ou triângulos (malha)
  pela normal (`Classificacao.PorNormal`: < 60° do zênite cobertura, > 130° piso, entre parede, como o
  Honeybee); nada altera a geometria (só leitura, ou cópias). Marcar = comandos `-OtimizaRotulo` e
  `-OtimizaAmbiente` (o rótulo é pedido ANTES dos objetos, para a pré-seleção funcionar em script),
  chamados pelos botões: o desfazer do Rhino cobre a marcação. Configuração do painel em
  `doc.Strings` ("otimiza"/"painel"), salva no `.3dm`.
- Pedido igual ao dos componentes: `Otimiza.Cliente/ConfigPainel.cs` (sem Rhino) converte a config da
  página em linhas `chave = valor` (as do painel opcoes; o texto livre da aba vem por último e manda),
  paleta (= componente Cores: cores próprias → faixas → inverter; faixas vazias = como a paleta),
  programa (= Lote → Programa → entrada programa) e o pedido (`Analise.Pedido` + materiais, carbono_custo,
  programa). Cálculo em `Task` (o Rhino não trava), resultado → página, `DisplayConduit` (rótulos,
  ambientes por uso, malha do módulo ativo) e legenda no estilo do painel (quadro cinza, off-white, fio
  na cor do tema, fonte Mundial). Comandos para script: `-OtimizaCalcular`, `-OtimizaAjuste`,
  `-OtimizaCena` (grava a cena lida), `OtimizaLimpar`, `Otimiza` (abre o painel).
- Protocolo v1, só acrescentado: `/avaliar` aceita `"detalhes": ["programa"]` e devolve por variante a
  área por uso e cada par de adjacência (`atendido`, `distancia`; `modulo.detalhes_programa`, mesma
  conta das métricas): as ligações não atendidas ficam tracejadas em vermelho no diagrama. Teste:
  `test_detalhes_para_o_painel` (pares × métrica `adjacencia` e `distancia_ponderada` da planta da 4e).
- Aba Otimização: até a 4f5 o gerador é um Otimizar aberto no GH, que se registra no `.rhp`
  (`Hospedeiros`, interface `IHospedeiroPainel` : `IAnfitriao`); o painel mexe na mesma `Configuracao`
  da janela da 4f2 (salva no `.gh`), que ganhou `Semente`, `Modo` (principal/trabalhador) e `GenesFora`
  (InstanceGuid dos sliders tirados do genoma; `Genoma.De(comp, fora)`); mín./máx. mudam o slider.
  Progresso por `GET /progresso` (ou o `resultado.json` com o servidor livre), Aplicar = `IAnfitriao.Aplicar`.
  A janela Eto da 4f2 continua no duplo clique do componente.
- Defeito achado pelos testes: `J.Num` não lia números de JSON montado em memória (JsonValue<int>
  só responde a `TryGetValue<int>`): caía no padrão em silêncio (ex.: semente). Corrigido.
- Validação 4f4: `test_cliente_cs.py` (pedido do painel = pedido do componente Sol e luz com o mesmo
  painel opcoes; materiais com o texto livre mandando; métricas marcadas/padrão; paleta = Cores; campo
  "nenhum"; estrutura; programa do painel = Lote → Programa → Otimizar; detalhes do programa pelo
  servidor; importar programa.json; classificação pela normal; etiquetas; Configuracao nova com ida e
  volta, `.gh` antigo = principal/semente 0). Conferido no Rhino 8 (2026-12-01,
  `rhino/grasshopper/conferir_painel.py` + `scripts/conferir_painel.py`: TUDO CERTO): hash de vértices,
  CRC da geometria e atributos (sem UserText) igual depois de marcar, remarcar, esconder/trancar/desligar
  layers, automático, calcular e limpar; cena igual com layers escondidas, trancadas, desligadas e um
  objeto escondido; automático na caixa 5 × 4 × 6 m = fachada 108, cobertura 20, piso 20 m²; Sol e luz e
  Térmico do painel = componentes da 4f3 com os mesmos objetos (pedido idêntico, valores rtol 1e-6, campo
  igual: DA 74,64, ASE 16, UTCI 79,49). O `_Undo` dentro de um script não desfaz os comandos chamados
  pelo script (entram no desfazer do script): o Ctrl+Z foi conferido à mão pelo usuário, com o resto
  (marcar, esconder layers, calcular, legenda).
