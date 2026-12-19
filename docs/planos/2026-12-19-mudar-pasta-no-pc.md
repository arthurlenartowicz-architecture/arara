# Mudar a pasta do Arara no PC (estrutura de 19/12/2026)

De `C:\Users\PC\Documents\arara_framework` para `C:\Users\PC\Documents\Arara\arara`, com as pastas de fora
do código ao lado. Faça **depois** que o PR da reorganização estiver no `main`, com a GPU parada (nada
rodando no PC nem sendo enviado ao Kaggle) e o **Rhino fechado**. Leva uns 20 minutos, mais os testes.

```
Documents\Arara\
  arara\        o repositório (código, testes, regras, docs)
  trabalho\     uma cópia de trabalho (git worktree) por IA ou tarefa
  divulgacao\   vídeos e arquivos pesados (Drive); o que é leve fica em arara\divulgacao
  tcc\          monografia, artigos, apresentações (Drive)
```

## 1. Conferir que nada se perde

No PowerShell:

```powershell
cd C:\Users\PC\Documents\arara_framework
git status            # precisa dizer "nothing to commit"; se não, avise o Claude antes
git worktree list     # anote as cópias de trabalho (ex.: .wale, .mat4g)
```

## 2. Mover a pasta

```powershell
New-Item -ItemType Directory C:\Users\PC\Documents\Arara\trabalho, C:\Users\PC\Documents\Arara\tcc, C:\Users\PC\Documents\Arara\divulgacao
Move-Item C:\Users\PC\Documents\arara_framework C:\Users\PC\Documents\Arara\arara
cd C:\Users\PC\Documents\Arara\arara
git worktree repair .wale .mat4g    # use os nomes que o "git worktree list" mostrou
git worktree prune
```

As cópias de trabalho antigas cujas branches já estão no `main` podem ser apagadas com
`git worktree remove .wale` (o git recusa se houver algo não salvo).

## 3. Trazer a estrutura nova

```powershell
git checkout main
git pull
```

O git move tudo o que está versionado. O que fica fora do git precisa ir à mão:

```powershell
New-Item -ItemType Directory -Force dados\epw | Out-Null
Move-Item data\epw\*.epw dados\epw\
if (Test-Path data\cache) { Move-Item data\cache dados\cache }
Get-ChildItem data, src, rhino -Recurse -File -ErrorAction SilentlyContinue | Select-Object FullName
```

A última linha lista o que sobrou nas pastas antigas: devem ser só `__pycache__`, `bin` e `obj` (restos de
compilação). Se for isso, apague: `Remove-Item -Recurse -Force data, src, rhino`.

## 4. Conferir o Python

O `.venv` costuma continuar funcionando depois de mudar de pasta, desde que seja chamado como
`.venv\Scripts\python.exe -m ...` (é o que todos os comandos do projeto fazem):

```powershell
.venv\Scripts\python.exe ferramentas\check_gpu.py
```

Se der erro, recrie o ambiente com os comandos do `README.md` (seção Ambiente).

## 5. Recompilar e recarregar o plugin

```powershell
dotnet build plugin\Arara.GH -c Release
```

No Rhino 8:
1. `GrasshopperDeveloperSettings`: remova a pasta antiga (`...\arara_framework\rhino\plugin\bin`) e adicione
   `C:\Users\PC\Documents\Arara\arara\plugin\bin`.
2. Arraste `plugin\bin\Arara.Rhino.rhp` para o Rhino uma vez (o Rhino guarda o caminho do plugin).
3. Reinicie o Rhino. O painel e os componentes acham a pasta sozinhos.

Os `.gh` antigos feitos com GhPython (`otimizar.gh`, `pareto.gh`, `validar_karamba.gh`,
`exportar_referencias.gh`) guardam o código dentro do arquivo, com os caminhos antigos. Se ainda usar algum,
gere de novo com o `montar_*.py` correspondente (ver `plugin/grasshopper/LEIAME.md`). O Otimizar em C#
(`otimizar_cs.gh`) não precisa.

## 6. Testes (usa a GPU, ~8 min)

```powershell
.venv\Scripts\python.exe -m pytest
```

## 7. Depois

- No Claude: aprovar a pasta nova (`C:\Users\PC\Documents\Arara\arara`) quando ele pedir acesso.
- Google Drive para computador: sincronizar `Documents\Arara\tcc` e `Documents\Arara\divulgacao`. **Nunca**
  `arara\` (a sincronização estraga a pasta `.git` e o `.venv`) nem `arara\resultados` (checkpoints de ~9 GB).
- Nova tarefa de uma IA no PC: `git worktree add ..\trabalho\<nome> -b <branch>` a partir de `arara\`.
  Ela roda os scripts com o Python principal: `..\..\arara\.venv\Scripts\python.exe`.
