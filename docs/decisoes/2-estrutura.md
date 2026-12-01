# Etapa 2 — estrutura (FEM de barras, validação Karamba)

Decisões registradas (texto movido do CLAUDE.md em 2026-12-01, sem mudanças).

- Estrutura (2a, `modulos/estrutura/fem.py`): unidades kN, m (massa kg,
  tensões kN/m²). Pórtico de Euler-Bernoulli 12 GL e treliça (só axial; não
  subdividida; rotações de nós só de treliça travadas). Eixos locais como o
  Karamba (a conferir): x = i→j, y = Z × x, z = x × y; barra vertical: z = X.
  Cargas: nodais, distribuída uniforme global por barra (cargas equivalentes
  consistentes) e peso próprio ρ·g·A (`gravidade` em m/s², 0 = sem). Um caso
  de carga. Lote: variantes completadas até o mesmo nº de GL (GL extras e
  apoios por eliminação), K denso float64 por scatter, Cholesky em lote
  (`torch.linalg`), divide em lotes para caber na memória (1,5 GB). Mecanismo
  (pivô < 1e-11 · máx. diagonal) → NaN. Flambagem linear: K φ = λ(−Kg) φ com
  Kg cúbica (N médio do elemento), maior autovalor de L⁻¹(−Kg)L⁻ᵀ via `eigvalsh`.
  Utilização = máx. (|N|/A + flexão elástica)/fy em 5 pontos por elemento
  (tubo: √(My²+Mz²)/W; retângulo: soma) — sem flambagem local/EC3.
  Níveis: barras de pórtico em 1 / 2 / 4 elementos (rápido/padrão/validação);
  nos nós o resultado é exato com qualquer subdivisão.
- `CenaLote.estruturas`: uma `Estrutura` por variante, à parte da malha (cena só
  de estrutura: `variantes=[]`, `clima=None`). Import de `Materiais` em
  `cena.py` passou a ser local (evita import circular).
- Métricas do `estrutura`: deslocamento_max (cm), energia (kN·m), massa (kg),
  utilizacao (%), flambagem (fator, max). Testes analíticos (`test_fem.py`):
  console (ponta, axial, torção, peso próprio), biapoiada com distribuída,
  treliças (tripé, triângulo), Euler (console e biarticulado, n_sub 8: < 1e-4),
  equilíbrio, mecanismo, lote = individual.
- Benchmark 2a (256 variantes, RTX 5070): pórtico 16 nós ~7800 variantes/s
  (rápido), ~4200/s (padrão); treliça 42 nós ~5200/s; com flambagem ~200/s
  (o `eigvalsh` em lote domina; se pesar, trocar por iteração de subespaço).
- Validação Karamba (2b): casos em `testes/referencias/karamba/entrada_<caso>.json`
  (`scripts/gerar_casos_karamba.py`; pórtico espacial 2 pav. engastado e malha
  espacial 4×3 articulada nos cantos; tubo RO114.3/4 e aço S235, os padrões do
  Karamba; só cargas nodais). O 1º montador (componentes do Karamba no canvas,
  dentro da definição do LB/HB) travava o Rhino: refeito como definição à parte
  (`montar_karamba.py` → `validar_karamba.gh`) com UM componente GhPython
  (`karamba_validar.py`) que usa a API do Karamba 3.1.60921, conferida por
  reflexão do `KarambaCommon.dll` instalado e pelos exemplos em
  `Examples/Scripts` (o guia online estava fora do ar): `Toolkit().Part.LineToBeam`
  (bending=False = treliça), `CroSec.CircularHollow` (cm), `FemMaterial.defaultSteel()`,
  `Support.Support(Point3, conds)`, `Load.PointLoad(Point3, F, M, "LC0", False)`,
  `Model.AssembleModel(..., points=nós)`, `Algorithms.Analyze.solve(m, ["LC0"])`,
  `Results.NodeDisplacements.solve`, `Results.BeamForces.solve(..., ts)`,
  `Algorithms.Buckling.solve(m, 1, 3, 300, 1e-7, 1)`. Saídas com out em
  IronPython: tupla (finais) ou `clr.Reference` (no meio). Seção sempre em cm
  (a troca automática para m pela massa errou na 1ª rodada: seção 10⁴ menor).
  O json do IronPython quebra com acentos (arquivo saía cortado): textos são
  passados para ASCII antes de gravar. O componente do `.gh` só carrega o
  `karamba_validar.py` do disco (correções valem sem remontar). Licença do
  usuário: lic_student. O teste casa nós por posição, deduz unidades e usa as
  áreas de cisalhamento (Ay, Az) informadas pelo Karamba.
- Deformação por cortante (Timoshenko) opcional no nosso elemento: `Secao.Ay/Az`
  (0 = Euler-Bernoulli, o padrão), φ = 12EI/(G·As·L²). O Karamba usa Timoshenko;
  no pórtico de teste isso muda o deslocamento em ~0,7%. Kg (flambagem) continua
  a de Euler-Bernoulli. `props` passou a ter 12 colunas (… rho, Ay, Az).
- Resultado 2b (2026-11-27, Karamba3D 3.1.60921, licença student): com as áreas
  de cisalhamento do Karamba (Ay = Az = 0,637·A no tubo RO114.3/4) o nosso FEM
  bate com erro ~1e-13 em deslocamento máximo, translações e rotações nodais,
  energia e esforços máximos por barra (N, Mt, M) nos dois casos; flambagem:
  treliça igual, pórtico 12,974 (Karamba) × 12,972 (nós), 0,015% (a Kg nossa é
  de Euler-Bernoulli). Sem cisalhamento (Euler-Bernoulli) o pórtico desloca
  0,5% menos. Massa do Karamba sai em t (kN/(m/s²)); seção A e Iyy em m², m⁴;
  E em kN/m²; resultados em m, kN, kN·m, rad. Nós do Karamba na mesma ordem
  dos nossos (1ª aparição nas barras). Gabarito versionado em
  `testes/referencias/karamba/karamba_<caso>.json`.
