"""Envia rodadas do Arara para a GPU grátis do Kaggle (T4 x2) e traz os resultados.

Rode da raiz do projeto, com o Python do .venv (precisa do pacote `kaggle` e do login; ver LEIAME.md):

    .venv\\Scripts\\python.exe ferramentas\\kaggle\\kaggle_rodar.py enviar --preset verificar --esperar
    .venv\\Scripts\\python.exe ferramentas\\kaggle\\kaggle_rodar.py enviar --preset b16-predio --esperar
    .venv\\Scripts\\python.exe ferramentas\\kaggle\\kaggle_rodar.py enviar ^
        --gpu0 "ferramentas/validar_vento_nucleo_aij.py calibrar --passo 0.625" ^
        --gpu0 "ferramentas/validar_vento_nucleo_aij.py predio --passo 0.625" ^
        --gpu1 "pytest testes/test_vento_nucleo.py -q"
    .venv\\Scripts\\python.exe ferramentas\\kaggle\\kaggle_rodar.py enviar --preset b20-predio --esperar
    .venv\\Scripts\\python.exe ferramentas\\kaggle\\kaggle_rodar.py enviar --continuar --esperar
    .venv\\Scripts\\python.exe ferramentas\\kaggle\\kaggle_rodar.py status
    .venv\\Scripts\\python.exe ferramentas\\kaggle\\kaggle_rodar.py baixar
    .venv\\Scripts\\python.exe ferramentas\\kaggle\\kaggle_rodar.py cota

Cada `--gpu0`/`--gpu1` acrescenta um comando à fila daquela GPU. Os comandos de uma fila rodam em
sequência (o seguinte só roda se o anterior der certo); as duas filas rodam ao mesmo tempo.
Comandos: `ferramentas/x.py ...` (roda com o Python), `pytest ...`, ou qualquer comando de shell.

O que o `enviar` faz:
1. empacota o código local (motor, ferramentas, testes, dados, pyproject, constraints) em `arara_codigo.zip`;
2. sobe como dataset PRIVADO `<usuario>/arara-codigo` (só uma versão nova se o código mudou);
3. envia o kernel PRIVADO `<usuario>/arara-vento` (o `kernel_arara.py` com a tarefa dentro),
   com GPU T4 x2 e internet ligada (precisa para instalar o torch).
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
AQUI = Path(__file__).resolve().parent
TRABALHO = RAIZ / "resultados" / "kaggle"
ESTADO = TRABALHO / "ultimo_envio.json"
DATASET = "arara-codigo"
KERNELS = ("arara-vento", "arara-vento-b")   # alternam: a rodada que continua lê a saída da outra
ULTIMO = TRABALHO / "ultimo_kernel.json"
ACELERADOR = "NvidiaTeslaT4"
INCLUIR = ["motor", "ferramentas", "testes", "dados", "pyproject.toml", "constraints.txt",
           "requirements-lock.txt"]
PULAR = {"__pycache__", ".pytest_cache", "cache"}

PRESETS = {
    # ~15 min: confere GPU, torch, Warp, os testes do núcleo e o checkpoint; mede MLUPS na outra T4.
    "verificar": [["pytest testes/test_vento_nucleo.py testes/test_vento_checkpoint.py -q"],
                  ["ferramentas/medir_vento_nucleo.py"]],
    # Medido em 2026-12-09: uma T4 faz ~450-470 MLUPS (a 5070 ~2000), ~4,4x mais lenta.
    # b/16: só o prédio (99 min na 5070 -> ~7,5 h), usando a calibração que já está no PC
    # (resultados/vento/nucleo_aij_vazio_calibrar_b16.json, levada junto com o código).
    "b16-predio": [["ferramentas/validar_vento_nucleo_aij.py predio --passo 0.625"], []],
    # Calibração b/16 sozinha (56 min na 5070 -> ~4 h). As duas juntas (~11,5 h) não cabem em 12 h.
    "b16-calibrar": [["ferramentas/validar_vento_nucleo_aij.py calibrar --passo 0.625"], []],
    # b/20 (84 M células, ~13 GB numa T4): calibrar ~6 h; prédio ~11 h, ou seja 2 sessões: a 1ª para antes
    # do limite e grava o checkpoint (~11 GB na saída); continue com `enviar --continuar`.
    "b20-calibrar": [["ferramentas/validar_vento_nucleo_aij.py calibrar --passo 0.5"], []],
    "b20-predio": [["ferramentas/validar_vento_nucleo_aij.py predio --passo 0.5"], []],
}


def kaggle(*args: str, checar: bool = True, capturar: bool = False) -> subprocess.CompletedProcess:
    cmd = [sys.executable, "-m", "kaggle", *args]
    print("$ kaggle " + " ".join(args), flush=True)
    r = subprocess.run(cmd, text=True, capture_output=capturar, encoding="utf-8", errors="replace")
    if checar and r.returncode:
        if capturar:
            print(r.stdout, r.stderr)
        sys.exit(f"O comando do Kaggle falhou (código {r.returncode}).")
    return r


def usuario(arg: str | None) -> str:
    if arg:
        return arg
    r = kaggle("config", "view", checar=False, capturar=True)
    m = re.search(r"username:\s*(\S+)", r.stdout + r.stderr)
    if not m:
        print(r.stdout, r.stderr)
        sys.exit("Não achei o usuário do Kaggle. Faça o login (LEIAME.md) ou passe --usuario.")
    return m.group(1)


def empacotar(destino: Path) -> str:
    """Zip do código local (inclui o que ainda não foi para o git). Devolve o hash do conteúdo."""
    destino.mkdir(parents=True, exist_ok=True)
    arq = destino / "arara_codigo.zip"
    h = hashlib.sha256()
    arquivos = []
    for nome in INCLUIR:
        p = RAIZ / nome
        if p.is_file():
            arquivos.append(p)
        elif p.is_dir():
            arquivos += [f for f in sorted(p.rglob("*"))
                         if f.is_file() and not PULAR & set(f.relative_to(RAIZ).parts)
                         and f.suffix not in (".pyc", ".pt")]
    # resultados pequenos de que os scripts dependem (calibrações do túnel vazio)
    arquivos += sorted((RAIZ / "resultados" / "vento").glob("nucleo_aij_vazio_*.json"))
    with zipfile.ZipFile(arq, "w", zipfile.ZIP_DEFLATED) as z:
        for f in arquivos:
            rel = f.relative_to(RAIZ).as_posix()
            z.write(f, rel)
            h.update(rel.encode())
            h.update(f.read_bytes())
        conteudo = h.hexdigest()[:16]
        z.writestr("arara_envio.json", json.dumps({"conteudo": conteudo}))   # o kernel confere a versão
    print(f"código: {len(arquivos)} arquivos, {arq.stat().st_size / 1e6:.1f} MB")
    return conteudo


def versao_dataset(u: str) -> tuple[str, int]:
    r = kaggle("datasets", "status", f"{u}/{DATASET}", "--format", "json(status,current_version_number)",
               checar=False, capturar=True)
    try:
        d = json.loads(r.stdout)
        return str(d.get("status", "")).lower(), int(d.get("current_version_number") or 0)
    except (ValueError, TypeError):
        return "", 0


def subir_codigo(u: str, pasta: Path) -> str:
    """Sobe o código (se mudou) e espera o Kaggle terminar de processar a versão NOVA. Devolve o hash do
    conteúdo, que o kernel confere (em 2026-12-10 o Kaggle montou a versão antiga: o status já dizia
    "ready" antes de a nova existir)."""
    conteudo = empacotar(pasta)
    estado = json.loads(ESTADO.read_text(encoding="utf-8")) if ESTADO.exists() else {}
    (pasta / "dataset-metadata.json").write_text(json.dumps(
        {"title": "Arara codigo", "id": f"{u}/{DATASET}", "licenses": [{"name": "unknown"}]}),
        encoding="utf-8")
    existe = kaggle("datasets", "status", f"{u}/{DATASET}", checar=False, capturar=True).returncode == 0
    if existe and estado.get("conteudo") == conteudo:
        print("o código não mudou desde o último envio: uso o dataset que já está lá")
        return conteudo
    _, antes = versao_dataset(u) if existe else ("", 0)
    if existe:
        kaggle("datasets", "version", "-p", str(pasta), "-m",
               f"envio {datetime.now():%Y-%m-%d %H:%M}", "-r", "skip", "-q")
    else:
        kaggle("datasets", "create", "-p", str(pasta), "-r", "skip", "-q")   # privado por padrão
    for _ in range(90):                                                       # até ~15 min
        situacao, versao = versao_dataset(u)
        if versao > antes and "ready" in situacao:
            print(f"dataset pronto: versão {versao}")
            break
        print(f"  dataset processando... (versão {versao}, {situacao or '?'})")
        time.sleep(10)
    else:
        sys.exit("A versão nova do dataset não ficou pronta em 15 min; rode o enviar de novo daqui a pouco.")
    time.sleep(30)                                     # folga para a versão nova chegar aos notebooks
    TRABALHO.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps({"conteudo": conteudo}), encoding="utf-8")
    return conteudo


def ultimo() -> dict:
    return json.loads(ULTIMO.read_text(encoding="utf-8")) if ULTIMO.exists() else {}


def enviar(a) -> None:
    u = usuario(a.usuario)
    anterior = ultimo()
    if a.continuar:
        if not anterior:
            sys.exit("Nada para continuar: nenhum envio anterior registrado.")
        if not (a.preset or a.gpu0 or a.gpu1):
            a.gpu0, a.gpu1 = anterior["gpus"]                    # a mesma tarefa
        kernel = KERNELS[1 - KERNELS.index(anterior["kernel"])]
        fontes = [f"{u}/{anterior['kernel']}"]
    else:
        kernel = anterior.get("kernel", KERNELS[0])
        fontes = []
    if a.preset:
        gpus = [list(f) for f in PRESETS[a.preset]]
    else:
        gpus = [[], []]
    gpus[0] += a.gpu0 or []
    gpus[1] += a.gpu1 or []
    if not any(gpus):
        sys.exit("Nada para rodar: use --preset ou --gpu0/--gpu1.")
    if a.horas > 12:
        sys.exit("O Kaggle limita a sessão de GPU a 12 h.")

    envio = TRABALHO / "envio"
    conteudo = subir_codigo(u, envio / "dataset")

    pk = envio / "kernel"
    pk.mkdir(parents=True, exist_ok=True)
    tarefa = {"gpus": gpus, "horas": a.horas, "conteudo": conteudo, "enviado": f"{datetime.now():%Y-%m-%d %H:%M}"}
    fonte = (AQUI / "kernel_arara.py").read_text(encoding="utf-8")
    linha = "TAREFA = None  # <<TAREFA>> (o kaggle_rodar.py troca esta linha)"
    assert linha in fonte
    (pk / "kernel_arara.py").write_text(
        fonte.replace(linha, "TAREFA = " + json.dumps(tarefa, ensure_ascii=False)), encoding="utf-8")
    (pk / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{u}/{kernel}", "title": "Arara vento" + (" b" if kernel.endswith("-b") else ""),
        "code_file": "kernel_arara.py",
        "language": "python", "kernel_type": "script", "is_private": "true",
        "enable_gpu": "true", "enable_internet": "true", "machine_shape": ACELERADOR,
        "dataset_sources": [f"{u}/{DATASET}"], "competition_sources": [],
        "kernel_sources": fontes, "model_sources": []}, indent=2), encoding="utf-8")
    print("tarefa:", json.dumps(gpus, ensure_ascii=False))
    if fontes:
        print("continua da saída de", fontes[0])
    kaggle("kernels", "push", "-p", str(pk), "-t", str(int(a.horas * 3600)), "--accelerator", ACELERADOR)
    TRABALHO.mkdir(parents=True, exist_ok=True)
    ULTIMO.write_text(json.dumps({"kernel": kernel, "gpus": gpus}), encoding="utf-8")
    print(f"Enviado. Acompanhe em https://www.kaggle.com/code/{u}/{kernel} ou com o comando status.")
    if a.esperar:
        esperar(u)
        baixar(u, a.tudo)


def kernel_atual() -> str:
    return ultimo().get("kernel", KERNELS[0])


def esperar(u: str) -> None:
    pausa = 60
    while True:
        r = kaggle("kernels", "status", f"{u}/{kernel_atual()}", checar=False, capturar=True)
        s = (r.stdout + r.stderr).strip()
        print(f"{datetime.now():%H:%M} {s}", flush=True)
        if any(p in s.lower() for p in ("complete", "error", "cancel")):
            return
        time.sleep(pausa)
        pausa = min(pausa * 2, 600)


def baixar(u: str, tudo: bool = False) -> None:
    destino = TRABALHO / f"{datetime.now():%Y%m%d-%H%M}"
    filtro = [] if tudo else ["--file-pattern", r"^(?!.*checkpoint).*$"]   # o checkpoint fica lá (~11 GB)
    kaggle("kernels", "output", f"{u}/{kernel_atual()}", "-p", str(destino), "-o", *filtro)
    resumo = destino / "resumo.json"
    if resumo.exists():
        for c in json.loads(resumo.read_text(encoding="utf-8"))["comandos"]:
            print(f"  GPU {c['gpu']}: {c['comando']} -> {c['situacao']} ({c.get('minutos', '-')} min)")
            if c["situacao"].startswith("pausado"):
                print("  -> para continuar: kaggle_rodar.py enviar --continuar --esperar")
    print(f"Resultados em {destino}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("acao", choices=["enviar", "status", "esperar", "baixar", "cota", "log"])
    ap.add_argument("--preset", choices=sorted(PRESETS))
    ap.add_argument("--gpu0", action="append", help="comando para a 1ª T4 (repita para enfileirar)")
    ap.add_argument("--gpu1", action="append", help="comando para a 2ª T4 (repita para enfileirar)")
    ap.add_argument("--horas", type=float, default=11.5, help="limite da sessão (máx. 12)")
    ap.add_argument("--esperar", action="store_true", help="enviar: espera terminar e baixa")
    ap.add_argument("--usuario", help="usuário do Kaggle (padrão: o do login)")
    ap.add_argument("--continuar", action="store_true",
                    help="enviar: continua a última rodada do checkpoint dela (mesma tarefa, se não der outra)")
    ap.add_argument("--tudo", action="store_true", help="baixar: inclui o checkpoint (grande)")
    a = ap.parse_args()
    if a.acao == "enviar":
        enviar(a)
    elif a.acao == "cota":
        kaggle("quota")
    else:
        u = usuario(a.usuario)
        if a.acao == "status":
            kaggle("kernels", "status", f"{u}/{kernel_atual()}")
        elif a.acao == "esperar":
            esperar(u)
        elif a.acao == "log":
            kaggle("kernels", "logs", f"{u}/{kernel_atual()}")
        else:
            baixar(u, a.tudo)


if __name__ == "__main__":
    main()
