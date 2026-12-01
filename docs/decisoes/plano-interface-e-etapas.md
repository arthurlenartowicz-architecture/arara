# Plano original da interface e das etapas (detalhado)

Texto movido do CLAUDE.md em 2026-12-01, sem mudanças: o plano da interface aprovado em
2026-11-27 e a lista de etapas com a descrição completa de cada subetapa.

## Interface do usuário
Plano aprovado (2026-11-27). Referência: Jifto (painel direto no Rhino, uma aba
por análise, conector ao vivo com o GH). O que este plugin acrescenta: a
otimização. Três camadas, todas chamando a mesma biblioteca C# (a casca de
componentes do GH continua fina). O que já existe: componente Otimizar
(`Otimiza.gha`) e o Pareto (GhPython) = embrião das camadas 2 e 3.

1. **Painel no Rhino** (Eto.Forms, Rhino 8 e 9)
   - Aba **Cena**: botões "Selecionar entorno" e "Selecionar edifício
     analisado", arquivo EPW e localização. A seleção é só uma etiqueta no
     objeto (UserText) que vira o rótulo da `CenaLote` (entorno, contexto,
     fachada, vidro…): nunca apagar, mover nem alterar a geometria do usuário,
     e esconder uma layer não deve mudar a cena por acidente (problemas
     relatados no Jifto).
   - **Uma aba por módulo**: configurações, nível de precisão, botão
     "Calcular", legenda de cores sobre o modelo (DisplayConduit) e métricas
     resumidas.
2. **Componentes do Grasshopper** (os "cards", como Ladybug/Karamba)
   - "Entorno", "Edifício" e "Clima": alimentam a cena ao vivo, sem bake.
   - Um componente de análise por módulo (uma variante, resultado na hora).
   - Os parâmetros do edifício vêm de qualquer coisa do GH (sliders,
     Pufferfish, outros plugins de modelagem). Um componente "Genes" diz ao
     otimizador quais sliders/Value Lists ele pode mexer (hoje o genoma é
     lido direto das entradas do Otimizar).
3. **Aba de Otimização**
   - Lista de todas as métricas registradas pelos módulos: o usuário marca
     1 ou várias, escolhe min/max e define restrições (vira o Problema em
     texto do protocolo).
   - Algoritmo automático pelo número de objetivos: 1 → GA ou CMA-ES (falta
     implementar); 2 → NSGA-II; 3+ → NSGA-III/RVEA.
   - Gráficos ao vivo: convergência por geração (hipervolume / melhor valor),
     frente de Pareto 2D/3D, coordenadas paralelas, clusters (com 1 objetivo:
     só a curva do melhor).
   - Clicar numa solução aplica os valores nos sliders e mostra a geometria
     no Rhino (o `aplicar` do Pareto já faz isso).

### Geração de variantes (dois modos)
- **Via Grasshopper** (já implementado na 3b/4c): o otimizador pede uma
  geração inteira, o GH gera uma a uma e a GPU avalia todas juntas. Flexível;
  o gargalo é o recálculo do GH (~13 ms/variante na sala de exemplo).
- **Parâmetros nativos** (a fazer): formas simples (altura, rotação, recuos,
  janelas, brises, treliças) geradas pelo próprio motor, sem passar pelo GH
  (base: `prototipos.predio_de`, `estrutura.prototipos`). Bem mais rápido.


## Etapas
- [x] 0. Ambiente: CUDA, PyTorch, Warp, teste de GPU, estrutura, git
- [x] 1. Sol e luz
  - [x] 1a · Fundação: leitor de EPW, posição solar, subdivisão do céu
    (Tregenza/Reinhart), matriz de céu anual (modelo de Perez, equivalente ao
    `gendaymtx` do Radiance), malhas de sensores, estrutura de aceleração (BVH)
    e raycasting no Warp, importação da geometria do Rhino.
  - [x] 1b · Motor A: radiação incidente, horas de sol, sombra no entorno e
    fotovoltaico. Validação contra o Ladybug (Incident Radiation, Sunlight Hours).
  - [x] 1c · Motor B: matriz de coeficientes com reflexões, depois fator de luz
    diurna, DA, sDA, UDI e ASE. Validação contra o Honeybee-Radiance.
  - [x] 1d · EML: fatores melanópicos sobre o motor B.
  - [x] 1e · Motor C: render olho-de-peixe e fórmula do DGP (Wienold).
    Validação contra o evalglare.
  - [x] 1f · Integração: tudo no contrato de módulo (`sol_luz`), com os níveis
    rápido, padrão e validação, e um benchmark de quantas variantes por segundo
    a 5070 aguenta.
- [x] 2. Estrutura: FEM de barras em lote (validar contra o Karamba)
  - [x] 2a · FEM de barras (treliça e pórtico 3D) em lote na GPU, módulo
    `estrutura` no contrato, testes analíticos.
  - [x] 2b · Validação contra o Karamba3D 3.1 (pórtico espacial e treliça
    espacial): deslocamentos, rotações, energia e esforços com erro ~1e-13.
- [x] 3. Otimizador + Pareto no Rhino → MVP do TCC
  - [x] 3b · Parâmetros e geometria do Grasshopper (servidor + componente Otimizar);
    conferido no Rhino 8 (validação, otimização e `aplicar` do Pareto)
- [ ] 4. Plugin C# completo + térmico, carbono/custo, programa
  - Plano aprovado (2026-11-27): 4a térmico 🟢 → 4b modelo RC (cargas, EUI, conforto,
    balanço zero; validar contra EnergyPlus via honeybee_energy) → 4c plugin C# (troca só o
    `otimizar_gh.py`, mesmo protocolo v1; precisa do .NET 8 SDK) → 4d carbono/custo → 4e programa.
    Ordem revista (2026-11-27, plano da 4f): 4f1 → 4f2 → 4d → 4e → 4f3 → 4f4 → 4f5 (4d e 4e
    antes dos componentes e do painel, porque devem trazer rótulos/materiais e genes novos).
  - [x] 4a · térmico 🟢: compacidade, WWR, ganho solar, UTCI (módulo `termico`)
  - [x] 4b · térmico 🟡: modelo RC multicamadas em lote (cargas, EUI, balanço zero, PPD,
    conforto adaptativo), validado contra o EnergyPlus
  - [x] 4c · plugin C# (`rhino/plugin/`, Otimiza.gha): componente Otimizar no lugar do
    `otimizar_gh.py`, mesmo protocolo v1; testado contra o servidor real e no Rhino 8
  - [ ] 4f · interface do usuário (seção "Interface do usuário"): painel no Rhino com
    aba Cena e aba por módulo, componentes GH por módulo + Genes, aba de Otimização
    (escolha de 1 ou mais objetivos, GA/CMA-ES para 1, gráficos ao vivo), parâmetros nativos
    - Plano aprovado (2026-11-27). Cada subetapa: entrega · validação · conferência no Rhino.
    - [x] 4f1 · 1 objetivo: `auto` 1 → GA, 2 → NSGA-II, 3+ → NSGA-III; `algoritmo = cmaes`
      (pacote `cma` 4.6.0 já instalado) só com todos os parâmetros contínuos (num categórico o
      CMA-ES supõe uma ordem que não existe). Com 1 objetivo a "frente" = o melhor projeto.
      Validação: esfera 10D (perto de 0 num orçamento fixo); Rastrigin 2D (ótimo global) e
      5D (melhor que a busca aleatória com o mesmo orçamento), GA e CMA-ES; treliça Pratt
      com 1 objetivo (massa, utilização ≤ 100%) = ótimo da busca exaustiva (735 projetos)
      ou a < 1%. Rhino: sala com `max sol_luz.da`, `aplicar` leva ao melhor.
    - [x] 4f2 · Janela de Otimização (Eto), aberta pelo Otimizar: métricas do `GET /metricas`
      (unidade, sentido), 1 ou mais objetivos, min/max, restrições, nível, população,
      gerações; problema guardado no componente (salvo no .gh), entrada `problema` em texto
      sobrescreve. Gráficos num WebView com plotly.js (cópia local, versão fixa, sem
      internet; ponte JS ↔ C# para o clique): convergência (hipervolume; melhor valor com 1
      objetivo), Pareto 2D/3D, coordenadas paralelas, clusters (conta no `pareto.py`).
      Clique → `aplicar` nos sliders. Protocolo: `GET /progresso` novo (histórico por geração
      + frente atual), só adição, versão continua 1. Código em `Otimiza.UI` (sem depender do
      GH, para o painel da 4f4). `pareto.gh` segue valendo até a janela ser aprovada.
      Validação (`Otimiza.Testes`, lógica fora da tela): texto do problema montado = esperado;
      16 × 4 contra o servidor real: hipervolume do arquivo não decresce (referência fixa),
      frente final = `resultado.json`; solução → valores dos sliders. Rhino: sala 48 × 20,
      gráficos andando por geração, clicar em 3 pontos e conferir sliders/geometria; mesma
      solução na janela e no `pareto.gh`.
    - [x] 4d · módulo `carbono_custo`: carbono incorporado (A1–A3) e operacional, total em N
      anos, custo de construção, operação e ciclo de vida; tabela `fatores.json` editável
      (painel `fatores =` ou campo `carbono_custo` do protocolo). Entra na janela pelo `/metricas`.
    - [x] 4e · módulo `programa`: índices urbanísticos (área construída, CA, taxa de ocupação,
      altura, recuo mínimo) com o lote, e programa de necessidades (atendimento e desvio das
      áreas-meta, eficiência, adjacências, distância ponderada) com pisos nomeados. Entrada =
      `programa.json` (ou campo `programa`); componentes Lote, Programa e Ambiente no Otimiza.gha
      e entrada `programa` no Otimizar (adiantados da 4f3). Aba visual do programa fica para a 4f4.
    - [x] 4f3 · Componentes do GH: Clima (EPW, local), Entorno e Edifício (geometria + rótulo
      → objeto Cena), Genes (sliders/Value Lists ligados = genoma), um de análise por módulo
      (`/avaliar` na hora). Otimizar aceita Cena + Genes e mantém as entradas atuais.
      4f3b · campos por sensor: `Modulo.campos(...)` no contrato (sensores + valores: radiação,
      DA, horas de sol, UTCI) e opção no `/avaliar`; malha colorida como no Ladybug.
      Validação: sala montada com os componentes = Python (`predio_de`) no nível validação,
      tolerâncias do `test_gh.py`, mesmo genoma do Otimizar atual; Σ campo × área = métrica.
      Rhino: mexer num slider, métrica e cores mudam na hora.
    - [x] 4f4 · Painel no Rhino (`.rhp`): aba Cena (UserText `otimiza.rotulo`, nunca altera
      geometria; cena lida pela etiqueta, não pela visibilidade da layer; EPW), aba por
      módulo (ajustes, nível, Calcular, DisplayConduit com legenda pelos campos, métricas),
      janela da 4f2 como aba Otimização. Biblioteca comum (Cliente + UI) passa ao `.rhp`; o
      `.gha` depende dele (resolve a DLL ao lado do `.gha` carregado por bytes). Validação:
      selecionar/calcular/limpar não mudam a geometria (hash de vértices e atributos, fora
      o UserText); esconder/trancar layer não muda a cena; métricas = componente da 4f3.
      Rhino: marcar, Ctrl+Z, esconder layers, calcular, ver a legenda.
    - [ ] 4f5 · Parâmetros nativos: `/iniciar` com `gerador` ("predio", "trelica") e faixas;
      o servidor gera e avalia sem o GH; Rhino só mostra (DisplayConduit; bake em layer nova
      só se o usuário pedir); "Modo: GH | nativo" na janela. Validação: nativo = 
      `otimizar_problema` direto (mesma semente); mesmo genoma → mesma geometria nos dois
      modos. Medir: sala 48 × 20 via GH 20,3 s × nativo (previsto ~3 s).
  - Objetivos do módulo `termico` (🟢 = direto na GPU; 🟡 = modelo simplificado):
    - [x] carga de resfriamento e aquecimento, kWh/ano 🟡 (modelo RC em lote
      por zona; ganhos solares vêm do `sol_luz`)
    - [x] consumo energético total, EUI kWh/m²·ano 🟡 (cargas ÷ COP/eficiência
      + iluminação usando a autonomia de luz natural do `sol_luz` + equipamentos)
    - [x] conforto interno 🟡: graus-hora / horas de desconforto, conforto
      adaptativo (ASHRAE 55 / EN 16798), PMV/PPD
    - [x] conforto externo, UTCI 🟢 sem o vento: temperatura radiante média a
      partir da radiação do `sol_luz` (motor A) + ar, umidade e vento do EPW.
      Era parte da Etapa 1 ("conforto externo") e não foi feito lá
    - [x] ganho solar pelas aberturas, W/m² e WWR por orientação 🟢 (radiação
      nos vidros × τ/FS; WWR direto da geometria)
    - [x] compacidade, superfície ÷ volume 🟢 (só geometria)
    - [x] balanço energético zero, geração − consumo kWh/ano 🟡 (depende de
      `sol_luz.fv` e de `termico.eui`: exemplo de `depende_de`)
- [ ] 5. Vento (XLB) + IA substituta

