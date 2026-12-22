"""Curva acerto × tempo do vento (AIJ; caso A por padrão, `--caso B..G` para os outros): quanto acerto se perde ao
baratear a conta. Nos outros casos os arquivos levam _casoB etc. e a saída vai para resultados/vento/curva_casoB/;
o acerto principal é o do conjunto do pedestre do caso (`CasoAIJ.pedestre`).

Alavancas testadas (uma grade pequena, ~1 h numa A100):
- malha: b/10, b/12, b/16 (passo 1,0 / 0,833 / 0,625 m; o tempo cai com ~passo⁴);
- domínio: o padrão do COST/AIJ (margens 5/15/5/6 H) e um reduzido (3/8/3/4 H; ~7× menos conta);
- tempo de média: 26, 14 ou 6 passagens (2 de transiente + o resto de média). Cada rodada também dá a nota
  da primeira metade da média ("metade1"), que entra na curva como um ponto a mais, sem custo.

Cada combinação de malha e domínio roda uma vez o `incidente` (correção do perfil de entrada, propriedade do
túnel e não do prédio: num nível "rápido" seria feita uma vez só) e depois o `predio`. O tempo por caso é o do
`predio`; o do `incidente` fica à parte. No caso A, o acerto da comparação com o Jifto usa |U,V| a 1,25 m nos 60
pontos, |P − O| ≤ 25 % de |O| ou ≤ 0,08. Também guarda as notas de Gousseau (U, V, W) e o X_w/b.

Uso (Colab ou PC; retoma de onde parou, pulando o que já tem resultado):
    PYTHONPATH=motor python ferramentas/curva_acerto_tempo.py rodar      # a grade toda, da mais barata à mais cara
    PYTHONPATH=motor python ferramentas/curva_acerto_tempo.py rodar --caso D-0 --sementes 0 1
    PYTHONPATH=motor python ferramentas/curva_acerto_tempo.py resumir    # só refaz tabela e gráfico
Saída em resultados/vento/curva/: curva.csv, curva.md, curva.png e logs/.
`--espelho PASTA` (o notebook do Colab usa uma pasta do Google Drive): traz de lá o que já rodou antes de começar
e copia para lá os JSON, a tabela, o gráfico e os logs depois de cada rodada; se a sessão cair, nada se perde.
"""
import argparse
import csv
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
SAIDA = VENTO / "curva"
SCRIPT = RAIZ / "ferramentas" / "validar_vento_nucleo_aij.py"

PADRAO = (5.0, 15.0, 5.0, 6.0)        # margens em H: antes, depois, lados, altura (dominio.MARGENS)
REDUZIDO = (3.0, 8.0, 3.0, 4.0)       # depois ≥ caixa das médias (3 H) + esponja (3 H) + folga
# RTX 5070 no caso inteiro do AIJ (entrada turbulenta, médias, contornos): 1028 MLUPS na b/16 de 17/12. O núcleo
# puro chega a ~2000 (09/12), mas o caso real é o que conta para estimar o tempo no PC.
MLUPS_5070 = 1028.5
CASO = "A"                            # caso do AIJ (--caso); `usar_caso` troca também a pasta de saída

# da mais barata à mais cara: se a sessão cair, o que já rodou serve
GRADE = [
    {"id": "b10_red_p14", "passo": 1.0, "margens": REDUZIDO, "passagens": 14},
    {"id": "b10_red_p6", "passo": 1.0, "margens": REDUZIDO, "passagens": 6},
    {"id": "b12_red_p14", "passo": 0.8333, "margens": REDUZIDO, "passagens": 14},
    {"id": "b16_red_p6", "passo": 0.625, "margens": REDUZIDO, "passagens": 6},
    {"id": "b16_red_p14", "passo": 0.625, "margens": REDUZIDO, "passagens": 14},
    {"id": "b10_pad_p26", "passo": 1.0, "margens": PADRAO, "passagens": 26},
    {"id": "b12_pad_p14", "passo": 0.8333, "margens": PADRAO, "passagens": 14},
]
# rodadas que já existem (feitas no PC), se o JSON estiver em resultados/vento: entram na curva sem rodar
REFERENCIAS = {"b16_pad_p26 (PC, 17/12)": "nucleo_aij_predio_b16_ent_b2.json"}
# Jifto 1.6.3 no mesmo caso (comparação de 18/12, /mnt/project-files/jifto/rodada-20261218/resumo.md)
JIFTO = [("Jifto 1,0 m uniforme", 12.0, 0.73), ("Jifto 0,625 m uniforme", 71.0, 0.73),
         ("Jifto 0,625 m adaptativa", 2.0, 0.63)]


def _caso():
    from arara.modulos.vento import aij
    return aij.caso(CASO)


def usar_caso(nome: str) -> None:
    """Troca o caso do AIJ da curva; fora do A a saída vai para resultados/vento/curva_caso<X>/."""
    global CASO, SAIDA
    from arara.modulos.vento import aij
    CASO = aij.caso(nome).nome
    SAIDA = VENTO / f"curva{aij.caso(CASO).sufixo()}"


def _id(item: dict, semente: int) -> str:
    return item["id"] if semente == 0 else f"{item['id']}_s{semente}"


def sufixo(item: dict, semente: int = 0) -> str:
    """O mesmo sufixo que o validar_vento_nucleo_aij.py dá aos arquivos (malha, caso, rótulo)."""
    return f"_b{round(10.0 / item['passo'])}{_caso().sufixo()}_curva_{_id(item, semente)}"


def _args(item: dict, etapa: str, semente: int = 0) -> list[str]:
    if etapa == "incidente":
        semente = 0
    a = [sys.executable, "-u", str(SCRIPT), etapa, "--passo", str(item["passo"]),
         "--rotulo", f"_curva_{_id(item, semente)}", "--margens", *map(str, item["margens"])]
    if CASO != "A":
        a += ["--caso", CASO]
    if etapa == "predio":
        a += ["--passagens", str(item["passagens"])]
        if semente:
            a += ["--semente", str(semente)]
    return a


def _ultima_linha(log: Path) -> str:
    try:
        linhas = [x.strip() for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
    except OSError:
        return ""
    return linhas[-1][:120] if len(linhas) > 1 else ""


def _rodar(args: list[str], log: Path, aviso_s: float = 300.0) -> tuple[int, float]:
    """Roda um passo do vento com a saída no log; a cada `aviso_s` diz que segue vivo (o Colab mostra)."""
    log.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONPATH": str(RAIZ / "motor"), "PYTHONIOENCODING": "utf-8"}
    t0 = time.time()
    with open(log, "w", encoding="utf-8") as f:
        f.write(" ".join(args) + "\n")
        f.flush()
        p = subprocess.Popen(args, cwd=RAIZ, env=env, stdout=f, stderr=subprocess.STDOUT)
        while True:
            try:
                cod = p.wait(timeout=aviso_s)
                break
            except subprocess.TimeoutExpired:
                print(f"   ... {(time.time() - t0) / 60:.0f} min  {_ultima_linha(log)}", flush=True)
    return cod, time.time() - t0


def _mostrar_falha(log: Path, n: int = 15) -> None:
    """Põe o fim do log na saída (no Colab, a célula mostra o erro sem abrir o arquivo)."""
    try:
        linhas = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    print("\n".join("   | " + x for x in linhas[-n:]), flush=True)


FALHA_RAPIDA_S = 120.0     # falhar antes disso é problema do ambiente (pacote faltando, sem GPU): para a grade


def espelhar(espelho: Path, volta: bool = False) -> None:
    """Copia os resultados pequenos (JSON do vento, tabela, gráfico, tempos, logs) para `espelho`; com volta=True,
    traz de lá. Os .pt (médias, checkpoint) ficam só na máquina: são grandes e a curva não precisa deles."""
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


def _incidente(item, semente=0):
    return VENTO / f"nucleo_aij_vazio_incidente{sufixo(item, semente)}.json"


def rodar(so: list[str] | None = None, espelho: Path | None = None, sementes=(0,)) -> int:
    """Roda o que falta da grade; devolve quantas rodadas falharam."""
    falhas = 0
    sementes = list(dict.fromkeys(sementes))
    SAIDA.mkdir(parents=True, exist_ok=True)
    if espelho is not None:
        espelhar(espelho, volta=True)               # retomada: o que já rodou numa sessão anterior
    tempos_arq = SAIDA / "tempos.json"
    tempos = json.loads(tempos_arq.read_text(encoding="utf-8")) if tempos_arq.exists() else {}
    for item in GRADE:
        if so and item["id"] not in so:
            continue
        pendentes = [s for s in sementes if not (VENTO / f"nucleo_aij_predio{sufixo(item, s)}.json").exists()]
        if not pendentes:
            print(f"{item['id']}: já feito", flush=True)
            continue
        inc = _incidente(item)
        # Também funciona se uma sessão anterior rodou só a grade de menos passagens.
        if not inc.exists():
            for outro in GRADE:
                if (outro["passo"], outro["margens"]) == (item["passo"], item["margens"]) and _incidente(outro).exists():
                    shutil.copyfile(_incidente(outro), inc)
                    break
        if not inc.exists():
            print(f"{item['id']}: incidente...", flush=True)
            log = SAIDA / "logs" / f"{item['id']}_incidente.log"
            cod, seg = _rodar(_args(item, "incidente"), log)
            tempos.setdefault(item["id"], {})["incidente_s"] = seg
            tempos_arq.write_text(json.dumps(tempos, indent=1), encoding="utf-8")
            if cod != 0:
                print(f"{item['id']}: incidente falhou (código {cod}); ver o log", flush=True)
                _mostrar_falha(log)
                falhas += 1
                if espelho is not None:
                    espelhar(espelho)
                if seg < FALHA_RAPIDA_S:
                    print("falhou logo no começo: parece o ambiente, não a malha; parei a grade", flush=True)
                    return falhas
                continue
        for semente in pendentes:
            rotulo = _id(item, semente)
            if semente:
                # O validador procura a correção pelo sufixo completo do prédio.
                shutil.copyfile(inc, _incidente(item, semente))
            print(f"{rotulo}: prédio ({item['passagens']} passagens)...", flush=True)
            log = SAIDA / "logs" / f"{rotulo}_predio.log"
            cod, seg = _rodar(_args(item, "predio", semente), log)
            tempos.setdefault(rotulo, {})["predio_s"] = seg
            tempos_arq.write_text(json.dumps(tempos, indent=1), encoding="utf-8")
            print(f"{rotulo}: {'ok' if cod == 0 else f'falhou (código {cod})'} em {seg / 60:.1f} min", flush=True)
            falhas += cod != 0
            if cod != 0:
                _mostrar_falha(log)
            resumir(sementes)                         # tabela parcial a cada rodada
            if espelho is not None:
                espelhar(espelho)
            if cod != 0 and seg < FALHA_RAPIDA_S:
                print("falhou logo no começo: parece o ambiente, não a malha; parei a grade", flush=True)
                return falhas
    return falhas


def acerto_pedestre(pontos: dict, nome: str = "total") -> dict:
    """Acerto total e por região. Usa |U,V| para vetores e |ū| 3D para termistores e razões."""
    from arara.modulos.vento import aij
    p = pontos[_caso().pedestre]
    P = np.asarray(p[nome], dtype=float)
    x_b = np.asarray(p["xyz_b"])[0]
    if "ref_s" in p:
        mp = np.linalg.norm(P, axis=0)
        mo = np.asarray(p["ref_s"], dtype=float)
        medidos = np.isfinite(mo)
        if not medidos.any():
            return {"total": float("nan")}
        mp, mo, x_b = mp[medidos], mo[medidos], x_b[medidos]
    else:
        O = np.asarray(p["ref"])
        mp, mo = np.hypot(P[0], P[1]), np.hypot(O[0], O[1])
    reg = {"frente": x_b < -0.5, "lados": (x_b >= -0.5) & (x_b <= 0.5), "esteira": x_b > 0.5}
    out = {"total": aij.taxa_acerto(mp, mo)}
    out.update({k: aij.taxa_acerto(mp[m], mo[m]) for k, m in reg.items() if m.any()})
    return out


def linhas_de(rotulo: str, d: dict, extra: dict | None = None) -> list[dict]:
    """Uma linha por média (total e metade1) de um JSON do `predio`."""
    extra = extra or {}
    P = float(d.get("passagens_pedidas") or extra.get("passagens") or 14.0)
    margens = d.get("margens_H") or dict(zip(("antes", "depois", "lados", "altura"), PADRAO))
    dominio = "reduzido" if float(margens["depois"]) < PADRAO[1] else "padrão"
    seg = float(d.get("segundos") or float("nan"))
    mlups = float(d.get("mlups") or float("nan"))
    out = []
    for nome, media in (("total", P - 2.0), ("metade1", (P - 2.0) / 2.0)):
        if nome not in d["pontos"][_caso().pedestre]:
            continue
        frac = (2.0 + media) / P                       # parte do tempo até o fim desta média
        ped = acerto_pedestre(d["pontos"], nome)
        g = d.get("notas", {}).get(nome, {}).get("gousseau", {})
        out.append({
            "rodada": rotulo, "semente": extra.get("semente"), "media": nome,
            "n_sementes": 0, "acerto_medio": None, "diferenca_pp": None,
            "tempo_medio_s": None, "diferenca_s": None,
            "passo_m": d.get("passo_m") or extra.get("passo"),
            "b_div": round(10.0 / float(d.get("passo_m") or extra.get("passo") or 1.0)), "dominio": dominio,
            "passagens_media": media, "segundos": seg * frac,
            "segundos_5070_est": seg * frac * mlups / MLUPS_5070 if np.isfinite(mlups) else float("nan"),
            "mlups": mlups, "acerto_pedestre": ped["total"], "frente": ped.get("frente"),
            "lados": ped.get("lados"), "esteira": ped.get("esteira"),
            "gousseau_U": g.get("U"), "gousseau_V": g.get("V"), "gousseau_W": g.get("W"),
            "X_w_b": (d.get("X_w_b") or {}).get(nome), "incidente_s": extra.get("incidente_s"),
        })
    return out


def _agrupar(linhas):
    """Cada janela de média tem a sua própria comparação entre sementes."""
    grupos = {}
    for r in linhas:
        if r["semente"] is not None:
            grupos.setdefault((r["rodada"], r["media"]), []).append(r)
    for grupo in grupos.values():
        validas = [r for r in grupo if np.isfinite(r["acerto_pedestre"])]
        notas = [r["acerto_pedestre"] for r in validas]
        tempos = [r["segundos"] for r in validas if np.isfinite(r["segundos"])]
        if not notas:
            continue
        for r in grupo:
            r["n_sementes"] = len(notas)
            r["acerto_medio"] = float(np.mean(notas))
            r["diferenca_pp"] = 100 * (max(notas) - min(notas)) if len(notas) > 1 else None
            r["tempo_medio_s"] = float(np.mean(tempos)) if tempos else None
            r["diferenca_s"] = max(tempos) - min(tempos) if len(tempos) > 1 else None
    return grupos


def resumir(sementes=(0,)) -> list[dict]:
    SAIDA.mkdir(parents=True, exist_ok=True)
    tempos_arq = SAIDA / "tempos.json"
    tempos = json.loads(tempos_arq.read_text(encoding="utf-8")) if tempos_arq.exists() else {}
    linhas = []
    for item in GRADE:
        for semente in dict.fromkeys(sementes):
            arq = VENTO / f"nucleo_aij_predio{sufixo(item, semente)}.json"
            if arq.exists():
                d = json.loads(arq.read_text(encoding="utf-8"))
                if "divergiu" not in d:
                    extra = {**item, **tempos.get(item["id"], {}), "semente": semente}
                    linhas += linhas_de(item["id"], d, extra)
    for rot, nome in (REFERENCIAS if CASO == "A" else {}).items():
        arq = VENTO / nome
        if arq.exists():
            d = json.loads(arq.read_text(encoding="utf-8"))
            linhas += linhas_de(rot, d, {"passagens": 26.0, "passo": 0.625})
    if not linhas:
        print("nenhum resultado ainda")
        return linhas
    grupos = _agrupar(linhas)
    cols = list(linhas[0])
    with open(SAIDA / "curva.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(linhas)
    pct = lambda v: "–" if v is None or not np.isfinite(v) else f"{100 * v:.0f}%"
    num = lambda v: "–" if v is None or not np.isfinite(v) else f"{v:.2f}"
    medida = "acerto 1,25 m" if CASO == "A" else "acerto do pedestre"
    md = [f"| rodada | semente | janela | malha | domínio | passagens de média | tempo (min) | 5070 est. (min) | {medida} "
          "| frente | lados | esteira | Gousseau U/V/W | X_w/b |", "|" + " --- |" * 14]
    for r in sorted(linhas, key=lambda r: r["segundos"]):
        semente = r["semente"] if r["semente"] is not None else "–"
        md.append(f"| {r['rodada']} | {semente} | {r['media']} | b/{r['b_div']} | {r['dominio']} | {r['passagens_media']:.0f} "
                  f"| {r['segundos'] / 60:.1f} | {r['segundos_5070_est'] / 60:.1f} | {pct(r['acerto_pedestre'])} "
                  f"| {pct(r['frente'])} | {pct(r['lados'])} | {pct(r['esteira'])} "
                  f"| {pct(r['gousseau_U'])}/{pct(r['gousseau_V'])}/{pct(r['gousseau_W'])} "
                  f"| {num(r['X_w_b'])} |")
    if grupos:
        md += ["", "### Comparação entre sementes", "",
               "| rodada | janela | n | acerto médio | diferença (p.p.) | tempo médio (s) | diferença (s) |",
               "|" + " --- |" * 7]
        for (rot, janela), grupo in grupos.items():
            r = grupo[0]
            md.append(f"| {rot} | {janela} | {r['n_sementes']} | {pct(r['acerto_medio'])} "
                      f"| {num(r['diferenca_pp'])} | {num(r['tempo_medio_s'])} | {num(r['diferenca_s'])} |")
    print("\n".join(md))
    md += ["", "A diferença é o maior valor menos o menor na mesma rodada e janela. "
           "A comparação exige pelo menos duas sementes válidas."]
    if CASO == "A":
        md += ["", "Jifto 1.6.3 no mesmo caso (18/12, na 5070): " +
               "; ".join(f"{n}: {100 * a:.0f}% em {s:.0f} s" for n, s, a in JIFTO)]
    md += ["", "Tempo = só a conta do prédio (sem o `incidente`, feito uma vez por malha e domínio) até o fim da "
           "média daquela linha. 5070 est. = tempo × MLUPS da rodada ÷ 1028 (a 5070 no caso inteiro, b/16 de 17/12)."]
    (SAIDA / "curva.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    try:
        grafico(linhas, grupos)
    except Exception as e:                            # o gráfico não pode derrubar a rodada
        print("gráfico falhou:", e)
    return linhas


def grafico(linhas: list[dict], grupos: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cor = {"padrão": "#257de0", "reduzido": "#f47230", "Jifto": "#00b894"}   # slots 1–3 da paleta validada
    fig, ax = plt.subplots(figsize=(9, 5), dpi=150)
    def intervalo(valores):
        media = valores.mean()
        return [[max(0, media - valores.min())], [max(0, valores.max() - media)]]

    # Um losango por combinação, com barras até os extremos das duas grandezas.
    legenda = "Média e intervalo entre sementes"
    for grupo in grupos.values():
        validas = [r for r in grupo if np.isfinite(r["acerto_pedestre"]) and np.isfinite(r["segundos_5070_est"])]
        if len(validas) < 2:
            continue
        x = np.array([r["segundos_5070_est"] for r in validas]) / 60
        y = 100 * np.array([r["acerto_pedestre"] for r in validas])
        ax.errorbar(x.mean(), y.mean(), xerr=intervalo(x), yerr=intervalo(y), fmt="D",
                    color="#333333", capsize=5, markersize=4, zorder=4, label=legenda)
        legenda = None
    sementes = sorted({r["semente"] for r in linhas if r["semente"] is not None})
    formas = "o^vP<>X"
    marcas = {s: formas[i % len(formas)] for i, s in enumerate(sementes)}
    if len(sementes) > 1:
        for s, marca in marcas.items():
            ax.scatter([], [], marker=marca, color="#555555", label=f"Semente {s}")
    for dom in ("padrão", "reduzido"):
        for media, cheio in (("total", True), ("metade1", False)):
            rs = [r for r in linhas if r["dominio"] == dom and r["media"] == media]
            if not rs:
                continue
            x = [r["segundos_5070_est"] / 60 for r in rs]
            y = [100 * r["acerto_pedestre"] for r in rs]
            label = f"Arara, domínio {dom}" + ("" if cheio else " (metade da média)")
            for xi, yi, r in zip(x, y, rs):
                ax.scatter(xi, yi, s=64, marker=marcas.get(r["semente"], "o"),
                           facecolors=cor[dom] if cheio else "white", edgecolors=cor[dom],
                           linewidths=2, zorder=3, label=label)
                label = None
            if cheio:
                postos = []                           # rótulo embaixo se colar num rótulo já posto em cima
                rotulados = set()
                for xi, yi, r in sorted(zip(x, y, rs), key=lambda t: t[0]):
                    if r["rodada"] in rotulados:
                        continue
                    rotulados.add(r["rodada"])
                    perto = any(abs(yi - yj) < 1.5 and abs(np.log10(xi / xj)) < 0.6 and dj > 0
                                for xj, yj, dj in postos)
                    dy = -15 if perto else 8
                    ax.annotate(f"b/{r['b_div']}, {r['passagens_media']:.0f} pass.", (xi, yi), xytext=(0, dy),
                                ha="center", textcoords="offset points", fontsize=8, color="#444444")
                    postos.append((xi, yi, dy))
    if CASO == "A":
        xs = [s / 60 for _, s, _ in JIFTO]
        ax.scatter(xs, [100 * a for _, _, a in JIFTO], s=64, marker="s", color=cor["Jifto"], zorder=3,
                   label="Jifto 1.6.3")
    ax.set_xscale("log")
    ax.margins(x=0.14, y=0.1)
    from matplotlib.ticker import FuncFormatter
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}".replace(".", ",")))
    ax.set_xlabel("tempo por caso na RTX 5070 (min, estimado; escala log)")
    ax.set_ylabel("acerto a 1,25 m (% dos pontos)" if CASO == "A" else "acerto do pedestre (% dos pontos)")
    ax.set_title(f"Vento no AIJ caso {CASO}: acerto × tempo", loc="left", fontsize=11)
    ax.grid(True, which="major", color="#e5e5e5", linewidth=0.8)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(1, 1))
    fig.tight_layout()
    fig.savefig(SAIDA / "curva.png")
    plt.close(fig)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("etapa", choices=["rodar", "resumir"])
    ap.add_argument("--so", nargs="*", help="só estas rodadas (ids da GRADE)")
    ap.add_argument("--espelho", type=Path, help="pasta (ex.: no Google Drive) que guarda e devolve os resultados")
    ap.add_argument("--caso", default="A", help="caso do AIJ (A..G; padrão A)")
    ap.add_argument("--sementes", nargs="+", type=int, default=[0], help="sementes dos prédios (padrão 0)")
    a = ap.parse_args()
    usar_caso(a.caso)
    SAIDA.mkdir(parents=True, exist_ok=True)
    falhas = 0
    if a.etapa == "rodar":
        falhas = rodar(a.so, a.espelho, a.sementes)
    elif a.espelho is not None:
        espelhar(a.espelho, volta=True)
    resumir(a.sementes)
    if a.espelho is not None:
        espelhar(a.espelho)
    if falhas:
        sys.exit(f"{falhas} rodada(s) falharam; ver {SAIDA / 'logs'}")
