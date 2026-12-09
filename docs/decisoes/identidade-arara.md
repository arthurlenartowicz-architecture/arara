# Identidade: o projeto passa a se chamar Arara (dez/2026)

## O que mudou
- Nome oficial: **Arara**. Não é mais "um plugin de otimização", e sim um framework de otimização
  evolutiva multiobjetivo; o `.rhp` e o `.gha` são a integração dele com o Rhino e o Grasshopper.
- Nome completo (técnico, em inglês, usado no README, no `pyproject.toml`, no GitHub e na descrição do `.gha`):
  > A GPU-accelerated, massively parallel, simulation-based and surrogate-assisted multi-objective
  > evolutionary optimization framework for performance-driven architectural design, integrated into
  > Rhino and Grasshopper
- Repositório: `github.com/arthurlenartowicz-architecture/arara` (o endereço antigo `plugin-otimizacao`
  redireciona). A pasta local passou a ser `C:\Users\PC\Documents\arara_framework` (os caminhos `RAIZ_PADRAO`
  dos roteiros e do C# apontam para ela).

## Renomeação no código (tudo "Otimiza" → "Arara")
| antes | depois |
|---|---|
| pacote Python `src/otimiza/` (`python -m otimiza.servidor`) | `src/arara/` (`python -m arara.servidor`) |
| projetos C# `Otimiza.Cliente/GH/Rhino/Testes/UI`, namespaces `Otimiza.*` | `Arara.*` |
| `Otimiza.Rhino.rhp`, `Otimiza.gha` | `Arara.Rhino.rhp`, `Arara.gha` |
| comandos `Otimiza`, `OtimizaCalcular`, `OtimizaRotulo`… | `Arara`, `AraraCalcular`, `AraraRotulo`… |
| aba do Grasshopper e painel "Otimiza" | "Arara" |
| UserText `otimiza.rotulo`, `otimiza.ambiente` | `arara.rotulo`, `arara.ambiente` |
| chaves salvas no `.gh`: `otimiza.janela`, `otimiza.paleta`; paleta "Otimiza / Ladybug" | `arara.*`; "Arara / Ladybug" |

Palavras do português (`otimizar`, `otimização`, `otimizador`, o componente **Otimizar**, o subpacote
`otimizacao/`) não mudaram. A troca foi por script com contagem de cada palavra antes e depois.

## Compatibilidade com arquivos antigos
- GUIDs iguais (plugin, `.gha`, componentes, painel): definições `.gh` salvas abrem normalmente.
- `.3dm` com etiquetas `otimiza.*`: lidas como antes (`LeitorCena.Ler` tenta a chave nova e depois a antiga);
  ao reetiquetar um objeto, a chave antiga é apagada e a nova gravada (`LeitorCena.Etiquetar`).
- `.gh` com `otimiza.janela`/`otimiza.paleta` e paleta "Otimiza / …": lidos (`Paleta.Achar` e `achaPaleta`
  traduzem o grupo antigo).
- Instalação: arrastar o `Arara.Rhino.rhp` novo para o Rhino uma vez e apagar `Otimiza.gha`/`Otimiza.Rhino.rhp`
  de qualquer pasta de componentes do Grasshopper (dois `.gha` com o mesmo GUID dão conflito).
- O cache de kernels do XLB mudou de pasta (`arara_xlb`): recompila uma vez.
