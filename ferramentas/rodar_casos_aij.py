"""Fila dos casos B a F do AIJ no núcleo (b/10, domínio reduzido): roda o que falta e resume.

O `incidente` (túnel vazio: correção do perfil de entrada, medida em x = 0; depende da malha, do domínio e do perfil
medido) roda uma vez por domínio: arranjos/direções da mesma letra com o túnel vazio de mesma forma e mesma origem
reaproveitam a correção (`incidentes.json` guarda qual arquivo serve para cada domínio). Depois o `predio` de cada
arranjo e direção. Os arquivos levam as passagens no rótulo (_p6, _p14); retoma de onde parou e só pula um caso cujo
JSON tem as mesmas passagens e margens pedidas. Resumo em resultados/vento/casos_aij/resumo_p<N>.md (acerto
vetorial do protocolo antigo e de Gousseau, e o escalar).

Uso (PowerShell, na raiz do worktree; a fila pode parar e retomar a qualquer momento):
    $env:PYTHONPATH="motor"; ..\\..\\arara\\.venv\\Scripts\\python.exe -u ferramentas\\rodar_casos_aij.py rodar B D C E
    ... rodar_casos_aij.py resumir
    ... rodar_casos_aij.py refazer B D        # só o pós-processamento, das médias salvas (sem GPU de simulação)
Opções: --passagens 6 (padrão: 6, o nível rápido da curva acerto × tempo), --passo 1.0 (b/10), --so NOME ... ,
--momentos, --espelho PASTA (Colab: copia os resultados pequenos para o Drive a cada caso e retoma de lá;
notebook em ferramentas/colab/casos_aij.ipynb).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
VENTO = RAIZ / "resultados" / "vento"
SAIDA = VENTO / "casos_aij"
SCRIPT = RAIZ / "ferramentas" / "validar_vento_nucleo_aij.py"
REDUZIDO = (3.0, 8.0, 3.0, 4.0)


def _nomes(letras: list[str]) -> list[str]:
    sys.path.insert(0, str(RAIZ / "motor"))
    from arara.modulos.vento import aij_casos
    disponiveis = list(aij_casos.CASOS_LIMPOS)
    ruins = [le for le in letras if le.upper() not in disponiveis]
    if ruins:
        raise SystemExit(f"caso(s) {', '.join(ruins)} não montado(s); disponíveis: {', '.join(disponiveis)}")
    return [n for le in letras for n in aij_casos.nomes(le)]


def rotulo(a) -> str:
    """Rótulo dos arquivos: as passagens + o --rotulo (rodadas com passagens diferentes não se misturam)."""
    return f"_p{a.passagens:g}{a.rotulo}"


def sufixo(nome: str, passo: float, rot: str) -> str:
    return f"_b{round(10.0 / passo)}_caso{nome}{rot}"


def conferir(d: dict, a) -> list[str]:
    """Diferenças entre um JSON do `predio` e o que foi pedido (passagens, margens); vazio = serve."""
    erros = []
    p = d.get("passagens_pedidas")
    if p is None or abs(float(p) - a.passagens) > 1e-9:
        erros.append(f"passagens {p} (pedido {a.passagens:g})")
    m = d.get("margens_H") or {}
    if [m.get(k) for k in ("antes", "depois", "lados", "altura")] != list(REDUZIDO):
        erros.append(f"margens {m} (pedido {REDUZIDO})")
    if getattr(a, "momentos", False) and not d.get("momentos") and "divergiu" not in d:
        # JSON sem a marca (antes de 21/12): os momentos estão lá se os conjuntos escalares têm total_vs
        sem = [k for k, p in d.get("pontos", {}).items() if "ref_s" in p and "total_vs" not in p]
        if sem:
            erros.append(f"sem os momentos pedidos ({', '.join(sem)})")
    return erros


def ja_feito(nome: str, a) -> bool:
    arq = VENTO / f"nucleo_aij_predio{sufixo(nome, a.passo, rotulo(a))}.json"
    if not arq.exists():
        return False
    erros = conferir(json.loads(arq.read_text(encoding="utf-8")), a)
    if erros:
        print(f"{nome}: o JSON existente não serve ({'; '.join(erros)}); rodando de novo", flush=True)
        return False
    return True


def chave_dominio(nome: str, a) -> str:
    """Forma e origem do túnel vazio do caso (malha e margens desta fila): a correção do `incidente` vale entre
    casos com a mesma chave."""
    sys.path.insert(0, str(RAIZ / "motor"))
    from arara.modulos.vento import dominio, tunel_warp
    dominio.MARGENS.update(zip(("antes", "depois", "lados", "altura"), REDUZIDO))
    t = tunel_warp.tunel_aij(passo=a.passo, caso=nome, device=a.device)
    letra = nome.split("-")[0]
    return f"{letra}|{t.forma}|{tuple(round(o, 6) for o in t.origem)}"


def _args(nome: str, etapa: str, a) -> list[str]:
    r = [sys.executable, "-u", str(SCRIPT), etapa, "--caso", nome, "--passo", str(a.passo), "--rotulo", rotulo(a),
         "--margens", *map(str, REDUZIDO)]
    extra = ["--passagens", str(a.passagens)] + (["--momentos"] if getattr(a, "momentos", False) else []) + \
        list(getattr(a, "opcoes", None) or [])
    return r + (extra if etapa == "predio" else [])


def _rodar(args: list[str], log: Path) -> tuple[int, float]:
    log.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONPATH": str(RAIZ / "motor"), "PYTHONIOENCODING": "utf-8"}
    t0 = time.time()
    with open(log, "w", encoding="utf-8") as f:
        f.write(" ".join(args) + "\n")
        f.flush()
        proc = subprocess.Popen(args, cwd=RAIZ, env=env, stdout=f, stderr=subprocess.STDOUT)
        while True:                                   # uma linha a cada 5 min: mostra que segue rodando (Colab)
            try:
                cod = proc.wait(timeout=300)
                break
            except subprocess.TimeoutExpired:
                print(f"  ... segue rodando ({(time.time() - t0) / 60:.0f} min)", flush=True)
    return cod, time.time() - t0


FALHA_RAPIDA_S = 120.0     # falhar antes disso é problema do ambiente (pacote faltando, sem GPU): para a fila


def espelhar(espelho: Path, volta: bool = False) -> None:
    """Copia os resultados pequenos (JSON do vento, resumos, índice dos incidentes, tempos, logs) para `espelho`
    (o notebook do Colab usa uma pasta do Drive); com volta=True, traz de lá antes de começar, para retomar.
    Os .pt (médias, checkpoint) ficam só na máquina: são grandes."""
    pares = [(VENTO, espelho, "nucleo_aij_*.json"), (SAIDA, espelho / SAIDA.name, "*"),
             (SAIDA / "logs", espelho / SAIDA.name / "logs", "*.log")]
    for local, remoto, padrao in pares:
        de, para = (remoto, local) if volta else (local, remoto)
        if not de.is_dir():
            continue
        para.mkdir(parents=True, exist_ok=True)
        for f in de.glob(padrao):
            if f.is_file() and f.suffix != ".pt":
                shutil.copy2(f, para / f.name)


def rodar(nomes: list[str], a) -> int:
    falhas = 0
    espelho = getattr(a, "espelho", None)
    if espelho is not None:
        espelhar(espelho, volta=True)
    tempos_arq = SAIDA / "tempos.json"
    SAIDA.mkdir(parents=True, exist_ok=True)
    tempos = json.loads(tempos_arq.read_text(encoding="utf-8")) if tempos_arq.exists() else {}
    idx_arq = SAIDA / f"incidentes_b{round(10.0 / a.passo)}.json"
    idx = json.loads(idx_arq.read_text(encoding="utf-8")) if idx_arq.exists() else {}
    for nome in nomes:
        suf = sufixo(nome, a.passo, rotulo(a))
        if ja_feito(nome, a):
            print(f"{nome}: já feito", flush=True)
            continue
        inc = VENTO / f"nucleo_aij_vazio_incidente{suf}.json"
        chave = chave_dominio(nome, a)
        outro = VENTO / idx[chave] if chave in idx else None
        if not inc.exists() and outro is not None and outro.exists():
            shutil.copyfile(outro, inc)                   # mesmo túnel vazio: mesma correção
            print(f"{nome}: incidente reaproveitado de {outro.name}", flush=True)
        if not inc.exists():
            print(f"{nome}: incidente...", flush=True)
            cod, seg = _rodar(_args(nome, "incidente", a), SAIDA / "logs" / f"{nome}_incidente.log")
            tempos.setdefault(nome, {})["incidente_s"] = seg
            tempos_arq.write_text(json.dumps(tempos, indent=1), encoding="utf-8")
            if cod != 0:
                print(f"{nome}: incidente falhou ({cod}); ver o log", flush=True)
                falhas += 1
                if espelho is not None:
                    espelhar(espelho)
                if seg < FALHA_RAPIDA_S and espelho is not None:
                    print("falhou logo no começo: parece o ambiente, não a malha; parei a fila", flush=True)
                    return falhas
                continue
            idx[chave] = inc.name
            idx_arq.write_text(json.dumps(idx, indent=1), encoding="utf-8")
        print(f"{nome}: prédio...", flush=True)
        cod, seg = _rodar(_args(nome, "predio", a), SAIDA / "logs" / f"{nome}_predio.log")
        tempos.setdefault(nome, {})["predio_s"] = seg
        tempos_arq.write_text(json.dumps(tempos, indent=1), encoding="utf-8")
        print(f"{nome}: {'ok' if cod == 0 else f'falhou ({cod})'} em {seg / 60:.1f} min", flush=True)
        falhas += cod != 0
        resumir(nomes, a)
        if espelho is not None:
            espelhar(espelho)
    return falhas


def refazer(nomes: list[str], a) -> int:
    """Refaz só o pós-processamento (pontos, notas) a partir das médias já salvas (.pt), sem simular: para quando
    muda a leitura dos pontos ou as notas. Pula quem não tem médias."""
    falhas = 0
    for nome in nomes:
        suf = sufixo(nome, a.passo, rotulo(a))
        if not (VENTO / f"nucleo_aij_predio_medias{suf}.pt").exists():
            print(f"{nome}: sem médias salvas, pulei", flush=True)
            continue
        cod, seg = _rodar(_args(nome, "predio", a) + ["--de-novo-das-medias", "--device", a.device],
                          SAIDA / "logs" / f"{nome}_refazer.log")
        print(f"{nome}: {'refeito' if cod == 0 else f'falhou ({cod})'} em {seg:.0f} s", flush=True)
        falhas += cod != 0
    return falhas


def resumir(nomes: list[str], a) -> list[dict]:
    """Tabela de todos os casos com resultado nesta malha e rótulo (não só os desta chamada: o resumo de uma fila
    por letras não apaga as outras letras)."""
    sys.path.insert(0, str(RAIZ / "motor"))
    from arara.modulos.vento import aij_casos
    nomes = list(dict.fromkeys([*nomes, *aij_casos.nomes()]))
    linhas = []
    for nome in nomes:
        arq = VENTO / f"nucleo_aij_predio{sufixo(nome, a.passo, rotulo(a))}.json"
        if not arq.exists():
            continue
        d = json.loads(arq.read_text(encoding="utf-8"))
        erros = conferir(d, a)
        if erros:
            print(f"{nome}: fora do resumo ({'; '.join(erros)})", flush=True)
            continue
        if "divergiu" in d:
            linhas.append({"caso": nome, "divergiu": d["divergiu"]})
            continue
        n = d["notas"]["total"]
        linhas.append({"caso": nome, "min": (d.get("segundos") or float("nan")) / 60, "mlups": d.get("mlups"),
                       "U": n.get("antigo", {}).get("U"), "V": n.get("antigo", {}).get("V"),
                       "W": n.get("antigo", {}).get("W"), "gU": n.get("gousseau", {}).get("U"),
                       "esc": n.get("escalar", {}).get("acerto"), "R": n.get("escalar", {}).get("R"),
                       "vies": n.get("escalar", {}).get("vies"), "n": n.get("escalar", {}).get("n")})
    pct = lambda v: "–" if v is None or not np.isfinite(v) else f"{100 * v:.0f}%"
    num = lambda v, f=".2f": "–" if v is None or not np.isfinite(v) else format(v, f)
    md = ["| caso | min | MLUPS | antigo U/V/W | Gousseau U | escalar (acerto) | R | viés | n |",
          "|" + " --- |" * 9]
    for r in linhas:
        if "divergiu" in r:
            md.append(f"| {r['caso']} | divergiu ({r['divergiu']}) |" + " |" * 7)
            continue
        md.append(f"| {r['caso']} | {num(r['min'], '.1f')} | {num(r['mlups'], '.0f')} | {pct(r['U'])}/{pct(r['V'])}/"
                  f"{pct(r['W'])} | {pct(r['gU'])} | {pct(r['esc'])} | {num(r['R'])} | {num(r['vies'])} | "
                  f"{r['n'] if r['n'] is not None else '–'} |")
    md += ["", f"b/{round(10.0 / a.passo)}, domínio reduzido {REDUZIDO} H, {a.passagens} passagens. Escalar = |ū| ÷ U_ref "
           "contra o termistor (C, D) ou a razão de velocidade (E, F): |P − O| ≤ 25 % ou ≤ 0,08. Viés = média de P − O."]
    SAIDA.mkdir(parents=True, exist_ok=True)
    if linhas:                                        # sem resultado não apaga um resumo que já existe
        (SAIDA / f"resumo{rotulo(a)}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md), flush=True)
    return linhas


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("etapa", choices=["rodar", "refazer", "resumir"])
    ap.add_argument("letras", nargs="*", default=["B", "D", "C", "E"])
    ap.add_argument("--so", nargs="*", help="só estes casos (nomes de aij_casos.nomes())")
    ap.add_argument("--passagens", type=float, default=6.0)
    ap.add_argument("--passo", type=float, default=1.0)
    ap.add_argument("--rotulo", default="", help="sufixo extra dos arquivos (depois do _p<passagens>)")
    ap.add_argument("--momentos", action="store_true",
                    help="grava u_i² e ν_t médios: os termistores também comparam √(|ū|² + 2k)")
    ap.add_argument("--device", default="cuda", help="onde montar o túnel para a chave do domínio e no `refazer` (cpu dispensa a GPU)")
    ap.add_argument("--opcoes", nargs=argparse.REMAINDER, default=[],
                    help="diagnóstico: opções a mais para o validador no `predio` (ex.: --opcoes --sgs wale); exige "
                         "--rotulo e vem por último")
    ap.add_argument("--espelho", type=Path,
                    help="pasta (do Drive, no Colab) que recebe os resultados pequenos a cada caso; retoma de lá")
    a = ap.parse_args()
    if a.opcoes and not a.rotulo:
        ap.error("--opcoes muda a física: dê um --rotulo para os arquivos não se misturarem com a rodada padrão")
    nomes = a.so or _nomes(a.letras)
    falhas = rodar(nomes, a) if a.etapa == "rodar" else refazer(nomes, a) if a.etapa == "refazer" else 0
    resumir(nomes, a)
    if a.espelho is not None:
        espelhar(a.espelho)
    if falhas:
        sys.exit(f"{falhas} caso(s) falharam; ver {SAIDA / 'logs'}")
