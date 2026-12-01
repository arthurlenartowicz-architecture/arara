# Etapas 4a e 4b — módulo térmico (geometria, ganho solar, UTCI, modelo RC, validação EnergyPlus)

Decisões registradas (texto movido do CLAUDE.md em 2026-12-01, sem mudanças).

- Etapa 4a (2026-11-27), módulo `termico` (`modulos/termico/`), sem pacote novo. Métricas:
  compacidade (1/m), area_envoltoria, volume, wwr e wwr_N/L/S/O (%), ganho_solar (kWh/ano),
  ganho_solar_piso (kWh/m²·ano), ganho_solar_N/L/S/O (kWh/m²·ano de vidro, 0 sem vidro),
  utci_conforto / utci_calor / utci_frio (% das 8760 h com UTCI 9–26, > 26, < 9 °C).
- Envoltória (`envoltoria.py`) = fachada + vidro + cobertura, normais para fora; pisos fora
  (os internos estragariam a conta). Volume pela divergência com (0, 0, z − z_base): faces
  verticais e a base dão zero, então a malha pode vir aberta embaixo; base que falta =
  Σ n_z·A (zero se a base já estiver na malha). Parede = normal entre 60° e 130° do zênite
  (como o Honeybee); orientação N 315–45°, L 45–135°, S 135–225°, O 225–315°. Validação
  analítica (caixa, caixa fechada elevada, rotação, WWR do protótipo).
- Ganho solar = radiação do motor A nos sensores do vidro (0,1 m para fora, grade/MF do
  nível do sol_luz, mesma matriz e cache) × FS constante (sem variação com o ângulo).
  `Variante.fator_solar` novo (padrão 0,42 = Generic Double Pane do Honeybee, τ 0,64);
  no protocolo `materiais → vidro → fs`. Validação: claraboia sem obstrução contra
  Σ (DHI + DNI·sen alt) do EPW, −0,8% (rápido), −0,2% (validação); vertical já validado
  na 1b (LB Incident Radiation).
- UTCI (`conforto_externo.py`): o método do LB Outdoor Solar MRT + LB UTCI Comfort.
  Pessoas = sensores nas faces de `entorno` voltadas para cima (grade do nível), ponto a
  0,918 m (o meio de uma pessoa de 1,8 m, como o LB Human to Sky Relation com 1 ponto).
  Exposição ao céu = patches de Tregenza vistos, ponderados pelo ângulo sólido (Σ = 2π,
  igual ao `dome_patch_weights` do LB); corpo ao sol = 0/1 por hora (sol no meio da hora).
  MRT por SolarCal: T_superfícies = T_ar, céu por IR horizontal (σ 5,6697e-8, ε 0,95),
  em pé, sol a 135°, α 0,7, ρ_piso 0,25, sem onda curta com sol < 2°. UTCI: polinômio de
  Bröde (210 termos) com os coeficientes extraídos exatamente da função do
  ladybug_comfort (`dados_conforto.json`, gerado por `scripts/gerar_ref_termico.py` com o
  Python do Ladybug Tools: o script passa "variáveis simbólicas" para a função); a cada hora
  vira um polinômio de grau 6 em ΔT = MRT − T_ar (Horner em float32 na GPU). Vento do EPW
  (10 m) limitado a 0,5–17 m/s. A tabela do fator de projeção do SolarCal (em pé, 135°)
  também vem do LB. Vento local (XLB) e temperaturas de superfície ficam para depois.
- Validação UTCI contra o ladybug_comfort (`testes/referencias/curitiba/termico_ladybug.json`):
  300 pontos sorteados, |dif| < 1e-9 °C; MRT e UTCI hora a hora com as entradas e altitudes
  do LB em três situações (céu 1/corpo 1; 0,5/0,5; 0,2/0): MRT < 1e-4 °C, UTCI < 1e-3 °C.
  Pegadinha: o leitor de EPW do Ladybug não alinha todos os campos do mesmo jeito (a
  temperatura vem deslocada uma hora, a radiação não), e o sol do LB está no início da
  hora; por isso o gabarito grava as séries que o LB usou. No módulo (sol no meio da hora),
  campo aberto em Curitiba: conforto 78,39% × LB 78,86%, calor 13,70 × 13,44, frio
  7,91 × 7,71. Céu e sol vistos conferidos contra a conta analítica de um muro de 1 km.
- Benchmark 4a (64 variantes com praça de 40 × 40 m, RTX 5070): geometria ~5000/s,
  ganho solar ~1300/s, UTCI 326/s (rápido, grade 2 m) e 105/s (padrão, grade 1 m).
- Etapa 4b (2026-11-27), modelo térmico (`modulos/termico/rc.py`, `zona.py`,
  `conforto_interno.py`). Primeiro tentei a 5R1C da ISO 13790: com uma massa só não dava
  conta de parede leve por dentro + forro + laje pesada (aquecimento 2–3× o do E+, sala livre
  1 °C mais fria, oscilação errada) — trocada por um RC multicamadas no espírito da ISO
  52016-1: uma zona por variante; cada elemento (parede, cobertura, piso no solo, piso
  interno/adiabático, vidro) com as camadas reais em nós de ≤ 4 cm + faces sem massa; nós de
  ar e radiante (estrela, h_r ≈ 5,2). Externo: h_e = 4 + 4·v_local + h_r (vento médio do
  ano na altura, perfil do E+ para o terreno, padrão "cidade" como o HB), sol α·I e onda
  longa com o céu F_r·h_r·(θ_céu − θ_e) (F_r = F_céu·β do E+: parede 0,35, cobertura 1; h_r
  hora a hora na média céu–ar). Interno: convecção típica do TARP (parede e piso 2,0; teto
  1,5 W/m²K). Solo: face externa do piso na temperatura do solo do cabeçalho do EPW (0,5 m,
  mensal; `Clima.temp_solo` novo). Vidro: um nó (U = 1,688 com películas). Sol pelos vidros
  (FS × I × fator angular de vidro duplo por Fresnel): transmitido τ = 0,84·FS (razão do
  Generic Double Pane), o direto cai no piso (α 0,8) e o difuso + refletido vão às faces
  por área × absortância (gesso 0,5, forro 0,2, concreto 0,8), como o E+; o absorvido no
  vidro (FS − τ) entra pela face interna da janela. Infiltração ρ·c·vazão (ρ médio pela T e
  pressão do EPW). Climatização ideal no ar, sem limite. Euler implícito de 1 h; a matriz é
  constante, então vai para coordenadas modais (√D·M⁻¹·√D simétrica → `eigh`, exato, sem
  truncar): cada modo evolui sozinho num kernel Warp (uma thread por variante, variante no
  último eixo); o ano roda 2× (a 1ª aquece). 36 nós.
- Radiação horária nas superfícies: `motor_a.ceu_direcional_horario` (céu + solo
  lambertiano por hora; `componente="direta"` só o sol) e `irradiancia_agregada` (Σ área·I
  por variante × tipo antes de multiplicar pelas horas: o custo não cresce com sensores ×
  horas).
- Programa padrão (`rc.Programa`, = caso de validação): pessoas 0,0565/m² × 120 W sensível
  (30% radiante), iluminação 10 W/m² (57% radiante), equipamentos 10 W/m² (50%), seg–sex 8–18 h
  (ano 2017; iluminação/equipamentos 5% fora do horário), infiltração 0,5 trocas/h, termostato
  20/24 °C sempre, COP 3/3. Construções = genéricas do HB (camadas em `CONSTRUCOES`).
  EUI = (aquec/COP + resfr/COP + iluminação + equipamentos)/área de piso; a iluminação desliga
  nas horas ocupadas na fração do `sol_luz.da` médio (vale também como ganho interno).
  balanco_zero = sol_luz.fv − consumo.
- Contrato: `Modulo.precisa(metricas)` novo (métricas das dependências que as pedidas usam;
  None = todas, o comportamento antigo). O motor só roda dependências necessárias: pedir
  `termico.compacidade` não roda o sol_luz; as métricas RC pedem só `sol_luz.da` (e `fv`).
- Conforto interno: adaptativo ASHRAE 55 80% como o padrão do LB (prevalente = média mensal
  externa limitada a 10–33,5; neutra 0,31·T + 17,8; ±3,5 °C), em evolução livre, horas
  ocupadas: `conforto_adaptativo` (%), `graus_hora_calor`/`frio` (°C·h). PPD de Fanger (a
  iteração do ladybug_comfort, em lote) no climatizado, horas ocupadas, v 0,1 m/s, met 1,1,
  roupa de Schiavon pela temperatura das 6 h, UR interna com a pressão de vapor externa.
  EN 16798 ficou para depois.
- Validação 4b (`scripts/gerar_ref_rc.py` com o Python do Ladybug Tools: HB Model → IDF →
  EnergyPlus do OpenStudio 3.10, sem Rhino; gabarito `testes/referencias/rc/eplus_rc.json`).
  Sala 6×8×3 m, Curitiba, cargas ideais 20/24 °C. A (janela N 40%, piso adiabático):
  aquecimento 252 × E+ 229 kWh (+10%), resfriamento 2437 × 2407 (+1,3%), total +2,0%.
  B (N 40% + O 30%, piso no solo com a temperatura do solo do EPW): aquecimento 361 × 302
  (+19%), resfriamento 2158 × 2180 (−1,0%), total +1,5%. Evolução livre (operativa hora a
  hora): viés −0,17 / −0,28 °C, rms 0,49 / 0,45 °C, amplitude diária 5,94 × 6,07 /
  5,40 × 5,38. Conforto adaptativo (ocupadas) 27,6 × 27,5% / 44,6 × 41,7%. Critérios dos
  testes: resfriamento e total ±10%; aquecimento ±25% e ≤ 3% da carga total (é ~10% da carga
  em Curitiba; o plano previa ±15% em todas — o aquecimento da B fica acima, decisão a rever
  se o TCC usar clima frio); livre viés < 0,4 e rms < 0,8 °C; conforto ±5 pontos.
  Adaptativo e PMV/PPD contra o ladybug_comfort com as mesmas entradas: iguais (PMV < 1e-6).
  O ladybug.sql já converte J → kWh. O HB precisa de `heating_limit=no_limit` e sizing
  desligado (sem dias de projeto).
- Benchmark 4b (RTX 5070, rápido): 64 variantes, cargas + EUI ~120/s; tudo do RC (cargas,
  EUI, balanço, PPD, adaptativo: duas simulações) ~70/s; com 256 variantes ~200/s e ~110/s
  (a simulação de um ano leva ~0,3 s para qualquer lote: o custo é a sequência de horas).
