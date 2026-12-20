"""Roda tarefas do Arara numa sessão do Kaggle (GPU T4 x2). Este arquivo é o "notebook" enviado.

Não rode este arquivo no seu PC: quem o usa é o `ferramentas/kaggle/kaggle_rodar.py`, que troca a linha
`TAREFA = None` pela tarefa escolhida e envia tudo ao Kaggle.

O que ele faz, em ordem:
1. mostra as GPUs (nvidia-smi);
2. acha o código do Arara no dataset privado (`arara_codigo.zip`) e o extrai em /tmp/arara;
3. instala torch 2.15 cu132 e warp-lang 1.20 com o `constraints.txt` do projeto;
4. roda as listas de comandos, uma lista por GPU, as duas GPUs ao mesmo tempo
   (cada lista vê só a sua GPU, como `cuda:0`);
5. grava tudo em /kaggle/working: `resultados/` (o que os scripts gravam), `logs/` e `resumo.json`.
   O Kaggle guarda essa pasta com a versão; o `kaggle_rodar.py baixar` traz para o seu PC.
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

TAREFA = None  # <<TAREFA>> (o kaggle_rodar.py troca esta linha)

ENTRADA = Path("/kaggle/input")
SAIDA = Path("/kaggle/working")
CODIGO = Path("/tmp/arara")
LOGS = SAIDA / "logs"
MARGEM_S = 15 * 60          # para os comandos 15 min antes do limite, para dar tempo de salvar
MARGEM_CHECKPOINT_S = 15 * 60   # e avisa os scripts (ARARA_PRAZO) mais 15 min antes, para gravarem o
                                # checkpoint (b/20: ~11 GB) e saírem sozinhos
PAUSOU = 75                 # código de saída de um script que gravou o checkpoint (tunel_warp.PAUSOU)
T0 = time.time()


def log(msg: str) -> None:
    print(f"[{time.time() - T0:7.0f} s] {msg}", flush=True)


def rodar(cmd: list[str], **kw) -> int:
    log("$ " + " ".join(cmd))
    return subprocess.call(cmd, **kw)


def achar_codigo() -> Path:
    """Extrai o zip do dataset (ou copia a pasta, se o Kaggle já o descompactou)."""
    zips = sorted(ENTRADA.rglob("arara_codigo.zip"))
    if zips:
        with zipfile.ZipFile(zips[0]) as z:
            z.extractall(CODIGO)
        origem = zips[0]
    else:                                          # o Kaggle costuma descompactar o zip sozinho
        for p in ENTRADA.rglob("pyproject.toml"):
            if (p.parent / "motor" / "arara").is_dir():
                shutil.copytree(p.parent, CODIGO, dirs_exist_ok=True)
                origem = p.parent
                break
        else:
            raise SystemExit("Não achei o código do Arara em /kaggle/input (dataset arara-codigo anexado?)")
    envio = CODIGO / "arara_envio.json"
    tem = json.loads(envio.read_text(encoding="utf-8"))["conteudo"] if envio.exists() else "?"
    if TAREFA.get("conteudo") and tem != TAREFA["conteudo"]:
        raise SystemExit(f"O Kaggle montou outra versão do código ({tem}), não a deste envio "
                         f"({TAREFA['conteudo']}). Nada rodou; envie de novo daqui a alguns minutos.")
    return origem


def instalar() -> None:
    pip = [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check"]
    restr = ["-c", str(CODIGO / "constraints.txt")]
    if rodar(pip + ["torch==2.15.0+cu132", "--index-url", "https://download.pytorch.org/whl/cu132"]):
        raise SystemExit("Falhou a instalação do torch (internet ligada? telefone verificado?)")
    if rodar(pip + restr + ["warp-lang", "numpy", "scipy", "pytest", "pymoo"]):
        raise SystemExit("Falhou a instalação do warp-lang/numpy/scipy/pytest")
    # XLB como no PC (5.0): sem checar dependências, porque ele pede warp < 1.20. O túnel do núcleo
    # próprio também precisa dele: tunel_warp → entrada → lbm importa o xlb.
    # O pacote xlb importa jax, matplotlib (já na imagem), nvtx, trimesh e pyvista logo no import.
    rodar(pip + ["--no-deps", "xlb==0.3.2"])
    rodar(pip + restr + ["nvtx", "trimesh", "pyvista"])
    rodar([sys.executable, "-c",
           "import torch, warp as wp; wp.init(); "
           "print('torch', torch.__version__, '| cuda', torch.version.cuda, '|', "
           "[torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]); "
           "print('warp', wp.config.version)"], cwd=CODIGO)


def montar(cmd: str) -> list[str]:
    """'ferramentas/x.py a b' -> python ferramentas/x.py a b; 'pytest ...' -> python -m pytest ...."""
    partes = shlex.split(cmd)
    if partes[0].endswith(".py"):
        return [sys.executable, "-u"] + partes
    if partes[0] in ("pytest", "pip"):
        return [sys.executable, "-m"] + partes
    if partes[0] == "python":
        return [sys.executable] + partes[1:]
    return partes


FEITOS: set = set()        # (gpu, comando) que já terminaram na rodada anterior (--continuar)


def fila_da_gpu(gpu: int, comandos: list[str], limite: float, resumo: list) -> None:
    amb = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu), PYTHONPATH="motor",
               PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1",
               ARARA_PRAZO=str(limite - MARGEM_CHECKPOINT_S),     # salvar e retomar (checkpoint)
               ARARA_MAX_CELULAS="90000000")                     # T4 de 15 GiB: cabe o b/20
    for k, cmd in enumerate(comandos):
        reg = {"gpu": gpu, "comando": cmd, "log": f"logs/gpu{gpu}_{k}.log"}
        resumo.append(reg)
        if (gpu, cmd) in FEITOS:
            reg.update(situacao="ok", log=None, obs="já feito na rodada anterior")
            continue
        resta = limite - time.time()
        if resta <= 60:
            reg["situacao"] = "não rodou (sem tempo)"
            continue
        t = time.time()
        log(f"GPU {gpu}: começa '{cmd}' (restam {resta / 3600:.1f} h)")
        with open(SAIDA / reg["log"], "w", encoding="utf-8") as f:
            p = subprocess.Popen(montar(cmd), cwd=CODIGO, env=amb, stdout=f, stderr=subprocess.STDOUT)
            try:
                reg["codigo_saida"] = p.wait(timeout=resta)
                reg["situacao"] = {0: "ok", PAUSOU: "pausado (checkpoint salvo; continue com --continuar)"
                                   }.get(reg["codigo_saida"], "falhou")
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
                reg["situacao"] = "interrompido (limite de tempo)"
        reg["minutos"] = round((time.time() - t) / 60, 1)
        log(f"GPU {gpu}: '{cmd}' -> {reg['situacao']} em {reg['minutos']} min")
        if reg["situacao"] != "ok":
            for resto in comandos[k + 1:]:
                resumo.append({"gpu": gpu, "comando": resto, "situacao": "não rodou (anterior não terminou)"})
            return


def main() -> None:
    if TAREFA is None:
        raise SystemExit("Este arquivo é enviado pelo ferramentas/kaggle/kaggle_rodar.py; não rode direto.")
    LOGS.mkdir(parents=True, exist_ok=True)
    limite = T0 + TAREFA["horas"] * 3600 - MARGEM_S
    rodar(["nvidia-smi"])
    origem = achar_codigo()
    log(f"código de {origem} em {CODIGO}")
    (SAIDA / "resultados").mkdir(exist_ok=True)
    if (CODIGO / "resultados").exists():       # .json levados do PC (ex.: a calibração)
        shutil.copytree(CODIGO / "resultados", SAIDA / "resultados", dirs_exist_ok=True)
        shutil.rmtree(CODIGO / "resultados")
    for anterior in ENTRADA.rglob("resumo.json"):  # --continuar: saída da rodada anterior (checkpoint)
        if (anterior.parent / "resultados").is_dir():
            log(f"continuando: copio {anterior.parent / 'resultados'}")
            shutil.copytree(anterior.parent / "resultados", SAIDA / "resultados", dirs_exist_ok=True)
            for c in json.loads(anterior.read_text(encoding="utf-8")).get("comandos", []):
                if c.get("situacao") == "ok":
                    FEITOS.add((c["gpu"], c["comando"]))
    (CODIGO / "resultados").symlink_to(SAIDA / "resultados")   # o que os scripts gravam já fica salvo
    instalar()

    uso = open(LOGS / "gpu_uso.csv", "w")
    monitor = subprocess.Popen(
        ["nvidia-smi", "--query-gpu=timestamp,index,utilization.gpu,memory.used,temperature.gpu,"
         "clocks.sm,power.draw", "--format=csv", "-l", "300"], stdout=uso, stderr=subprocess.DEVNULL)

    resumo: list = []
    filas = [threading.Thread(target=fila_da_gpu, args=(g, cmds, limite, resumo))
             for g, cmds in enumerate(TAREFA["gpus"]) if cmds]
    for f in filas:
        f.start()
    for f in filas:
        f.join()
    monitor.terminate()
    uso.close()

    final = {"tarefa": TAREFA, "comandos": resumo, "horas_total": round((time.time() - T0) / 3600, 2)}
    (SAIDA / "resumo.json").write_text(json.dumps(final, indent=2, ensure_ascii=False), encoding="utf-8")
    log("resumo: " + "; ".join(f"GPU {r['gpu']} {r['comando']} -> {r['situacao']}" for r in resumo))


if __name__ == "__main__":
    main()
