# Índice por etapa e subetapa

Tudo o que foi feito, separado por etapa: a conversa (sessão do Claude) em que foi feito, o arquivo de
decisões, o código principal, os testes, a conferência no Rhino e os commits. Cada subetapa tem uma
**etiqueta git** (`git tag`) no commit que a fechou. Para ver o código exatamente como estava ao fim de
uma subetapa, sem mexer no seu trabalho:

```powershell
git show etapa-2b --stat          # o que mudou no commit que fechou a 2b
git worktree add ..\ver-2b etapa-2b   # cópia do projeto naquele ponto, numa pasta ao lado
```

Os links `claude://` abrem a conversa no app do Claude. Os caminhos de código são relativos à raiz.
Atalhos usados abaixo: `vento/` = `motor/arara/modulos/vento/`, `plugin/` = `plugin/`,
`gh/` = `plugin/grasshopper/`.

## Etapa 0 · Ambiente
- Conversa: [Etapa 0–1 · Ambiente GPU e sol/luz](claude://claude.ai/epitaxy/local_98fecc7d-262a-4890-9c40-51bd4342a21c)
- Decisões: `docs/decisoes/0-ambiente.md`

| sub | o quê | código | testes | etiqueta |
|---|---|---|---|---|
| 0 | GPU, estrutura de pastas | `ferramentas/check_gpu.py`, `motor/arara/*/__init__.py` | `check_gpu.py` | `etapa-0` (0232977) |

## Etapa 1 · Sol e luz
- Conversa: [Etapa 0–1 · Ambiente GPU e sol/luz](claude://claude.ai/epitaxy/local_98fecc7d-262a-4890-9c40-51bd4342a21c)
- Decisões: `docs/decisoes/1-sol-luz.md` · Referência: Ladybug e Honeybee (`gh/exportar_referencias.py`, `montar_definicao.py`)

| sub | o quê | código | testes | etiqueta |
|---|---|---|---|---|
| 1a | EPW, sol (NOAA), céu Tregenza/Reinhart, matriz de Perez, sensores e raios no Warp | `nucleo/clima.py`, `sol.py`, `ceu.py`, `matriz_ceu.py`, `geometria.py`, `raios.py` | `test_clima`, `test_sol`, `test_ceu`, `test_matriz_ceu`, `test_geometria`, `test_raios`, `test_ladybug` | `etapa-1a` (651581e) |
| 1b | motor A: radiação, horas de sol, FV | `modulos/sol_luz/motor_a.py` | `test_motor_a`, `test_ladybug_1b` | `etapa-1b` (48c208a) |
| 1c | motor B: path tracing, DF, DA, UDI | `modulos/sol_luz/motor_b.py` | `test_motor_b`, `test_honeybee_1c` | `etapa-1c` (30d0b7d) |
| 1d | canal melanópico (m-EDI/EML) | `motor_b.py` | `test_melanopico` | `etapa-1d` (7937c5c) |
| 1e | motor C: olho-de-peixe, DGP | `modulos/sol_luz/motor_c.py` | `test_motor_c`, `test_honeybee_1e` | `etapa-1e` (a58675c) |
| 1f | contrato de módulo, CenaLote, cache, motor, módulo sol_luz | `nucleo/contrato.py`, `cena.py`, `cache.py`, `motor.py`, `prototipos.py`, `sol_luz/modulo.py` | `test_modulo_sol_luz` | `etapa-1f` (a842f64) |

## Etapa 2 · Estrutura
- Conversa: [Etapa 2 · FEM de barras](claude://claude.ai/epitaxy/local_cbec4dac-96e8-4e07-bdf1-520e1c05ed89)
- Decisões: `docs/decisoes/2-estrutura.md` · Referência: Karamba

| sub | o quê | código | testes / Rhino | etiqueta |
|---|---|---|---|---|
| 2a | FEM de barras em lote, módulo estrutura | `modulos/estrutura/fem.py`, `modulo.py`, `prototipos.py`, `arquivo.py` | `test_fem`, `test_modulo_estrutura` | `etapa-2a` (2b3ce21) |
| 2b | validação contra o Karamba (erro ~1e-13) | `gh/karamba_validar.py`, `montar_karamba.py`, `validar_karamba.gh` | `test_karamba` | `etapa-2b` (fac5503) |

## Etapa 3 · Otimizador e Grasshopper
- Conversas: [Etapa 3 · Otimizador e Pareto](claude://claude.ai/epitaxy/local_e6d02aaa-607e-4213-9784-28a858879f81) · [Etapa 3b · Ponte Grasshopper ↔ servidor](claude://claude.ai/epitaxy/local_d3ae58ca-30e2-48ae-a0ad-a852fbaf2a98)
- Decisões: `docs/decisoes/3-otimizador-e-gh.md`

| sub | o quê | código | testes / Rhino | etiqueta |
|---|---|---|---|---|
| 3 | NSGA-II/III, RVEA (pymoo), parâmetros, Pareto | `otimizacao/otimizador.py`, `pareto.py`, `nucleo/parametros.py`, `gh/pareto_rhino.py`, `pareto.gh` | `test_otimizacao` | `etapa-3` (7799e59) |
| 3b | servidor local (protocolo v1), Otimizar no GH, modo trabalhador | `servidor/protocolo.py`, `servico.py`, `rede.py`, `gh/otimizar_gh.py`, `montar_otimizar.py`, `otimizar.gh` | `test_servidor`, `test_gh` | `etapa-3b` (d3105f1) |

## Etapa 4 · Plugin C#, térmico, carbono/custo, programa
| sub | o quê | conversa | decisões | código | testes / Rhino | etiqueta |
|---|---|---|---|---|---|---|
| 4a | térmico: compacidade, WWR, ganho solar, UTCI | [4a–4b](claude://claude.ai/epitaxy/local_97652dd0-a6a2-4f03-9197-c9eec9d738fa) | `4ab-termico.md` | `modulos/termico/envoltoria.py`, `conforto_externo.py`, `modulo.py` | `test_termico` (`ferramentas/gerar_ref_termico.py`) | `etapa-4a` (fc6d89c) |
| 4b | modelo RC (EnergyPlus) | idem | idem | `termico/rc.py`, `zona.py`, `conforto_interno.py` | `test_termico_rc` (`gerar_ref_rc.py`) | `etapa-4b` (5ff119a) |
| 4c | plugin C# do GH (`Arara.gha`) | [4c](claude://claude.ai/epitaxy/local_2e612f1d-fb10-4374-8c6d-64a331a5e3fa) | `4c-plugin-csharp.md` | `plugin/Arara.Cliente/`, `Arara.GH/`, `Arara.Testes/`, `gh/otimizar_cs.gh` | `test_cliente_cs` | `etapa-4c` (0094744) |
| 4f1 | 1 objetivo: GA e CMA-ES | [4f1–4f2](claude://claude.ai/epitaxy/local_461c76ee-fe6b-4c28-a60d-9e052e8f8761) · [extra CMA-ES](claude://claude.ai/epitaxy/local_dacd9eb0-4edf-4a90-90f0-098728eed2c1) | `4f1-4f2-otimizacao.md` | `otimizacao/otimizador.py` | `test_mono_objetivo`, `test_semente_lote`; `gh/conferir_1objetivo.py` | `etapa-4f1` (6492496); correção 8c85b1d |
| 4f2 | janela de Otimização (gráficos ao vivo) | idem | idem | `plugin/Arara.UI/`, `web/janela.html`, `graficos.js`, `otimizacao/progresso.py` | `test_progresso`; `gh/conferir_janela.py` | `etapa-4f2` (48a56fc) |
| 4d | carbono e custo | [4d–4e](claude://claude.ai/epitaxy/local_9e94ee54-4d6f-412b-9762-93e709a0c44e) | `4d-carbono-custo.md` | `modulos/carbono_custo/` | `test_carbono_custo` | `etapa-4d` (37e417a) |
| 4e | programa (CA, TO, áreas, adjacências) | idem | `4e-programa.md` | `modulos/programa/`, `Arara.GH/ComponentesPrograma.cs` | `test_programa`; `gh/conferir_programa.py` | `etapa-4e` (02ce93c) |
| 4f3 | componentes de cena e análise, campos, Cores | [4f3](claude://claude.ai/epitaxy/local_adbf30ec-bc04-4371-a93c-d6aa87c239ff) | `4f3-cena-analise.md` | `Arara.GH/ComponentesCena.cs`, `ComponentesAnalise.cs`, `ComponentesCores.cs`, `Arara.Cliente/Analise.cs`, `Paletas.cs` | `test_campos`; `gh/conferir_cena.py` | `etapa-4f3` (39ef589) |
| 4f4 | painel no Rhino (`.rhp`) | [4f4](claude://claude.ai/epitaxy/local_f72d3f91-1e4d-41e8-a204-e4fe8fb4a5eb) | `4f4-painel.md` | `plugin/Arara.Rhino/`, `web/painel.*`, `maquete.*`, `ConfigPainel.cs` | `gh/conferir_painel.py` | `etapa-4f4` (60dc9e7) |
| 4f5 | parâmetros nativos (o servidor gera) | [4f5](claude://claude.ai/epitaxy/local_c77dcd77-fbbe-462e-889c-ca618a23e0b8) | `4f5-nativos.md` | `servidor/geradores.py`, `Arara.Cliente/Nativo.cs`, `Arara.Rhino/Nativo.cs` | `test_nativo`; `gh/conferir_nativo.py` | `etapa-4f5` (bff96a8) |

Plano original de toda a etapa 4f: `docs/decisoes/plano-interface-e-etapas.md`.

## Etapa 5 · Vento (e IA substituta, ainda por fazer)
- Conversa: [Etapa 5 · Vento 5.0–5a6](claude://claude.ai/epitaxy/local_86b8ab06-87da-4735-9402-a5354b3575a2)
- Decisões: `docs/decisoes/5-vento-ia.md`

| sub | o quê | código | testes / Rhino | etiqueta |
|---|---|---|---|---|
| 5.0 | ambiente novo (Python 3.14, PyTorch 2.15, Warp 1.20) | `constraints.txt`, `requirements-lock.txt` | suíte inteira | `etapa-5.0` (a14e66c) |
| 5a1 | LBM com o XLB (cavidade de Ghia, Poiseuille) | `vento/lbm.py`, `casos.py` | `test_vento_lbm` | `etapa-5a1` (f879330) |
| 5a2 | túnel de vento: voxelização, entrada, chão; AIJ caso A; núcleo LBM próprio em Warp (b/16) | `vento/voxel.py`, `dominio.py`, `tunel.py`, `entrada.py`, `aij.py`, `nucleo.py`, `tunel_warp.py`; `ferramentas/validar_vento_nucleo_aij.py` | `test_vento_tunel`, `test_vento_nucleo` | `etapa-5a2` (fd5a25b); chão rugoso 0a80080 |
| 5a3 | módulo vento: rosa, Lawson, K a 1,5 m, Cp, ventilação cruzada, campos | `vento/rosa.py`, `lawson.py`, `modulo.py` | `test_vento_modulo` | `etapa-5a3` (86e655a) |
| 5a5 | vento no servidor, aba Vento no painel, componente Vento no GH | `servidor/servico.py`, `ConfigPainel.cs`, `Opcoes.cs`, `web/painel.js` | `test_vento_servidor`; `gh/conferir_vento.py` | `etapa-5a5` (be9152b) |
| 5a6 | visualização: setas, linhas de corrente, cortes, espessura | `vento/visual.py` | `test_vento_visual` | `etapa-5a6` (0991922) |
| 5a4 | UTCI com vento local | `termico/conforto_externo.py`, `termico/modulo.py`, `Vento.vento_pessoas` | `test_utci_local` (`ferramentas/gerar_ref_utci_vento.py`) | `etapa-5a4` (4052774); painel 73ff126 |
| 5b | IA substituta | — | — | ainda não começou |

A ordem de execução foi 5.0 → 5a1 → 5a2 → 5a3 → 5a5 → 5a6 → 5a4.

## Etapa 6 · Funções do Jifto
- Decisões: `docs/decisoes/6-funcoes-jifto.md` · Plano: Claude Doc "Funções do Jifto para o Arara: plano priorizado" (19/12)

| sub | o quê | código | testes | etiqueta |
|---|---|---|---|---|
| 6a | onda 1: LDDC/NEN 8100, UTCI numa hora, horas de sol por período, céu limpo/difuso, VSC, iluminância numa hora, EN 17037 e NBR 15575 (luz), superfícies (C e G), exportar, sombras e trajetória, MCP | `vento/lawson.py`, `termico/modulo.py`, `nucleo/periodo.py`, `sol_luz/`, `nucleo/exportar.py`, `nucleo/sombras.py`, `servidor/mcp.py` | `test_criterios_vento`, `test_utci_hora`, `test_periodo_ceu`, `test_vsc_iluminancia`, `test_superficies_jifto`, `test_exportar`, `test_sombras`, `test_mcp` | — (falta o C#) |
