"""Junta os resultados do Jifto (`rodar_jifto.py`) e do Arara (`rodar_arara.py`) numa comparação.

    .venv\\Scripts\\python.exe ferramentas\\jifto\\comparar.py [PASTA_DO_JIFTO]

Sem argumento usa a última rodada do Jifto (resultados/jifto/ultimo.txt). Escreve em
<pasta do Jifto>/comparacao/: resumo.md (as tabelas), aij_pontos.csv, salas_pares.csv e os gráficos.

Como compara:
- AIJ: velocidade do Jifto a 1,5 m (a altura do pedestre dele) interpolada nos 60 pontos do ensaio
  (a 1,25 m), normalizada pelo vento livre a barlavento na mesma altura × U(0,125b)/U_H do perfil
  de entrada do ensaio (0,654). O Arara já vem normalizado por U_H. Taxa de acerto com o mesmo
  critério da validação do Arara (|P − O| ≤ 25% de |O| ou ≤ 0,08).
- Salas: cada ponto do Jifto é casado com o sensor do Arara mais próximo (até 0,6 m); as
  estatísticas saem por superfície (fachada, cobertura, chão). DF: só a média (o Arara não tem o
  DF por ponto). UTCI: o Jifto calcula uma hora e o Arara o ano inteiro, então só vai o resumo.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import casos  # noqa: E402

RAIZ = Path(casos.RAIZ)

D_REL, W_ABS = 0.25, 0.08          # = arara.modulos.vento.aij (taxa de acerto)
TOL_PAR = 0.6                      # m: distância máxima para casar um ponto do Jifto com um do Arara
ARARA = RAIZ / "resultados" / "jifto" / "arara"
GRANDEZAS = {"horas_sol": ("horas_sol", "h/ano"), "radiacao": ("radiacao", "kWh/m²·ano"), "da": ("da", "%")}
NOMES_ROTULO = {"fachada": "fachadas", "vidro": "janela", "cobertura": "cobertura", "entorno": "chão externo",
                "piso": "plano de trabalho"}


# ------------------------------------------------------------------ leitura
def ler_jifto_csv(caminho: Path, mapa=None):
    """(xyz (N, 3) em metros, valores (N,), nome da coluna) de um *_pontos.csv do rodar_jifto; `mapa`: rótulos
    de classe em texto → número."""
    with open(caminho, newline="", encoding="utf-8") as arq:
        linhas = list(csv.reader(arq))
    cab = [c.strip().lower() for c in linhas[0]]
    ix, iy, iz = cab.index("x"), cab.index("y"), cab.index("z")
    iv = max(ix, iy, iz) + 1
    xyz, val = [], []
    for linha in linhas[1:]:
        try:
            p = [float(linha[ix]), float(linha[iy]), float(linha[iz])]
            v = _numero_ou_classe(linha[iv], mapa)
        except (ValueError, IndexError):
            continue
        xyz.append(p)
        val.append(v)
    return np.array(xyz).reshape(-1, 3), np.array(val), linhas[0][iv]


def _numero_ou_classe(texto: str, mapa=None) -> float:
    """Valor do CSV do Jifto; uma classe em texto vira o número da classe do Arara (pelo `mapa` do caso, ou a letra
    A–E sozinha)."""
    try:
        return float(texto)
    except ValueError:
        t = texto.strip().lower()
        for chave, classe in (mapa or ()):
            if chave in t:
                return float(classe)
        for letra, classe in casos.LETRAS:
            if t == letra or t.startswith(letra + " ") or t.startswith(letra + ":"):
                return float(classe)
        raise


def rotulos_jifto(caminho_csv: Path, n: int):
    """Rótulo do Arara de cada ponto do Jifto, pela coluna receptor e o mapa id → rótulo do resumo."""
    resumo = caminho_csv.with_name(caminho_csv.name.replace("_pontos.csv", "_resumo.json"))
    mapa = {}
    if resumo.is_file():
        mapa = json.loads(resumo.read_text(encoding="utf-8")).get("rotulos_por_receptor") or {}
    if not mapa:
        return None
    with open(caminho_csv, newline="", encoding="utf-8") as arq:
        r = [mapa.get(x.get("receptor", ""), "") for x in csv.DictReader(arq)]
    return np.array(r) if len(r) == n else None


# rótulo do ponto do Jifto -> rótulos do Arara com que ele pode ser casado
EQUIVALENTES = {"fachada": {"fachada", "vidro"}, "plano": {"piso", "plano"}}


def ler_arara_csv(caminho: Path):
    with open(caminho, newline="", encoding="utf-8") as arq:
        r = list(csv.DictReader(arq))
    xyz = np.array([[float(x["x"]), float(x["y"]), float(x["z"])] for x in r]).reshape(-1, 3)
    return xyz, np.array([float(x["valor"]) for x in r]), np.array([x["rotulo"] for x in r])


def taxa(p, o):
    ok = np.isfinite(p) & np.isfinite(o)
    e = np.abs(p[ok] - o[ok])
    return float(np.mean((e <= D_REL * np.abs(o[ok])) | (e <= W_ABS))) if ok.any() else float("nan")


def fmt(v, casas=2):
    return "–" if v is None or (isinstance(v, float) and not np.isfinite(v)) else f"{v:.{casas}f}".replace(".", ",")


# ------------------------------------------------------------------ AIJ
def interpolar_xy(xyz, val, alvos, raio):
    """Média ponderada pelo inverso da distância (4 vizinhos em planta, até `raio`)."""
    out = np.full(len(alvos), np.nan)
    for i, (x, y) in enumerate(alvos):
        d = np.hypot(xyz[:, 0] - x, xyz[:, 1] - y)
        idx = np.argsort(d)[:4]
        idx = idx[d[idx] <= raio]
        if idx.size:
            w = 1.0 / np.maximum(d[idx], 1e-6)
            out[i] = float(np.sum(w * val[idx]) / np.sum(w))
    return out


def comparar_aij(pasta: Path, destino: Path, linhas_md: list[str]):
    pts = casos.pontos_aij()
    alvos = np.array([[p["x"], p["y"]] for p in pts])
    ensaio = np.array([p["razao_ensaio"] for p in pts])
    x_b = np.array([p["x_b"] for p in pts])
    arara = np.full(len(pts), np.nan)
    if (ARARA / "aij_arara.csv").is_file():
        with open(ARARA / "aij_arara.csv", newline="", encoding="utf-8") as arq:
            for i, r in enumerate(csv.DictReader(arq)):
                arara[i] = float(r["razao_arara"]) if r["razao_arara"] else np.nan
    regioes = {"frente": x_b < -0.5, "lados": (x_b >= -0.5) & (x_b <= 0.5), "esteira": x_b > 0.5}
    colunas = {"ensaio": ensaio, "Arara b/16": arara}
    info = {}
    for csv_j in sorted(pasta.glob("aij_*_pontos.csv")):
        nome = csv_j.name.replace("_pontos.csv", "")
        xyz, val, col = ler_jifto_csv(csv_j)
        livre = (xyz[:, 0] <= -60) & (np.abs(xyz[:, 1]) <= 30)
        v_ref = float(np.median(val[livre])) if livre.any() else float("nan")
        resolucao = float(nome.split("_r")[1].split("_")[0]) if "_r" in nome else 1.0
        razao = interpolar_xy(xyz, val, alvos, 2.0 * resolucao) / v_ref * casos.RAZAO_ENTRADA_PEDESTRE
        colunas[f"Jifto {nome[4:]}"] = razao
        info[nome] = {"coluna": col, "v_ref_mps": v_ref, "z_medio_m": float(np.mean(xyz[:, 2])) if len(xyz) else None}
    if len(colunas) == 2 and not np.isfinite(arara).any():
        return
    with open(destino / "aij_pontos.csv", "w", newline="", encoding="utf-8") as arq:
        w = csv.writer(arq)
        w.writerow(["ponto", "x_m", "y_m"] + list(colunas))
        for i, p in enumerate(pts):
            w.writerow([p["ponto"], p["x"], p["y"]] + [f"{c[i]:.4f}" for c in colunas.values()])
    linhas_md += ["## Caso 1: prédio do AIJ (vento a 1,25 m)", "",
                  "Taxa de acerto = pontos com |P − O| ≤ 25% de |O| ou ≤ 0,08 (o critério da validação do Arara).", "",
                  "| Modelo | Acerto total | Frente | Lados | Esteira | Erro médio (razão) |",
                  "| --- | --- | --- | --- | --- | --- |"]
    for nome, c in colunas.items():
        if nome == "ensaio":
            continue
        partes = [fmt(100 * taxa(c[m], ensaio[m]), 0) + "%" for m in regioes.values()]
        erro = np.nanmean(np.abs(c - ensaio))
        linhas_md.append(f"| {nome} | {fmt(100 * taxa(c, ensaio), 0)}% | " + " | ".join(partes) + f" | {fmt(erro, 3)} |")
    linhas_md += ["", "Normalização do Jifto: " + "; ".join(
        f"{n}: coluna '{i['coluna']}', vento livre {fmt(i['v_ref_mps'])} m/s, altura média {fmt(i['z_medio_m'])} m"
        for n, i in info.items()) if info else "Sem rodada do Jifto para o AIJ.", ""]
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(12, 4.5))
        xs = np.arange(len(pts))
        for nome, c in colunas.items():
            ax.plot(xs, c, "o-" if nome == "ensaio" else ".", label=nome, lw=1.5 if nome == "ensaio" else 0)
        ax.set_xticks(xs[::5], [pts[i]["ponto"] for i in range(0, len(pts), 5)])
        ax.set_ylabel("|U,V| / U_H a 1,25 m")
        ax.set_title("AIJ caso A: ensaio × Arara × Jifto nos 60 pontos")
        ax.legend()
        fig.tight_layout()
        fig.savefig(destino / "aij_pontos.png", dpi=150)
        plt.close(fig)
    except ImportError:
        pass


# ------------------------------------------------------------------ salas
def casar(xyz_j, xyz_a):
    """Índice do sensor do Arara mais próximo de cada ponto do Jifto e a distância."""
    idx = np.empty(len(xyz_j), dtype=int)
    dist = np.empty(len(xyz_j))
    for i0 in range(0, len(xyz_j), 2048):
        d = np.linalg.norm(xyz_j[i0:i0 + 2048, None, :] - xyz_a[None, :, :], axis=2)
        idx[i0:i0 + 2048] = d.argmin(1)
        dist[i0:i0 + 2048] = d.min(1)
    return idx, dist


def comparar_salas(pasta: Path, destino: Path, linhas_md: list[str]):
    pares = []
    tabela = ["## Caso 2: sala simples, ponto a ponto", "",
              ("Pares = pontos do Jifto com um sensor do Arara da mesma superfície a até 0,6 m. "
               "Diferença = Jifto − Arara."), "",
              "| Caso | Grandeza | Superfície | Pares | Média Jifto | Média Arara | Diferença média | Erro médio absoluto | Correlação |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    graficos = []
    for variante in casos.CASOS_SALA:
        for tipo, (campo, unidade) in GRANDEZAS.items():
            cj = pasta / f"{variante}_{tipo}_pontos.csv"
            ca = ARARA / f"{variante}_{campo}.csv"
            if not (cj.is_file() and ca.is_file()):
                continue
            xyz_j, val_j, _ = ler_jifto_csv(cj)
            xyz_a, val_a, rot_a = ler_arara_csv(ca)
            if not len(xyz_j) or not len(xyz_a):
                continue
            fora = np.array([not casos.dentro_do_bloco(x, y) or casos.CASOS_SALA[variante] is False
                             for x, y, _ in xyz_j])
            rot_j = rotulos_jifto(cj, len(xyz_j))
            idx, dist = casar(xyz_j, xyz_a)
            if rot_j is not None:   # casa só com sensores da mesma superfície (fachada com fachada...)
                for r in set(rot_j.tolist()):
                    mj = rot_j == r
                    ma = np.isin(rot_a, list(EQUIVALENTES.get(r, {r})))
                    if mj.any() and ma.any():
                        i_a = np.nonzero(ma)[0]
                        ii, dd = casar(xyz_j[mj], xyz_a[ma])
                        idx[mj], dist[mj] = i_a[ii], dd
            ok = (dist <= TOL_PAR) & fora
            for rot in sorted(set(rot_a[idx[ok]])):
                m = ok & (rot_a[idx] == rot)
                j, a = val_j[m], val_a[idx[m]]
                corr = float(np.corrcoef(j, a)[0, 1]) if m.sum() > 2 and np.std(j) > 0 and np.std(a) > 0 else float("nan")
                tabela.append(f"| {variante} | {tipo} ({unidade}) | {NOMES_ROTULO.get(rot, rot)} | {int(m.sum())} | "
                              f"{fmt(j.mean(), 1)} | {fmt(a.mean(), 1)} | {fmt((j - a).mean(), 1)} | "
                              f"{fmt(np.abs(j - a).mean(), 1)} | {fmt(corr)} |")
                for k in np.nonzero(m)[0]:
                    pares.append([variante, tipo, rot, *xyz_j[k], val_j[k], val_a[idx[k]], dist[k]])
            graficos.append((f"{variante} · {tipo} ({unidade})", val_a[idx[ok]], val_j[ok]))
    if not pares:
        return
    with open(destino / "salas_pares.csv", "w", newline="", encoding="utf-8") as arq:
        w = csv.writer(arq)
        w.writerow(["caso", "grandeza", "rotulo_arara", "x", "y", "z", "jifto", "arara", "distancia_m"])
        w.writerows(pares)
    linhas_md += tabela + [""]
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        n = len(graficos)
        fig, axs = plt.subplots(1, n, figsize=(4 * n, 4), squeeze=False)
        for ax, (titulo, a, j) in zip(axs[0], graficos):
            ax.scatter(a, j, s=4, alpha=0.5)
            lim = [min(a.min(), j.min()), max(a.max(), j.max())] if len(a) else [0, 1]
            ax.plot(lim, lim, "k--", lw=0.8)
            ax.set_xlabel("Arara")
            ax.set_ylabel("Jifto")
            ax.set_title(titulo, fontsize=9)
        fig.tight_layout()
        fig.savefig(destino / "salas_dispersao.png", dpi=150)
        plt.close(fig)
    except ImportError:
        pass


def comparar_medias(pasta: Path, linhas_md: list[str]):
    """DF (só a média nos dois) e o resumo do UTCI."""
    met = json.loads((ARARA / "metricas.json").read_text(encoding="utf-8")) if (ARARA / "metricas.json").is_file() else {}
    salas = met.get("salas", {})
    linhas = ["## Caso 2: médias", "", "| Caso | Medida | Jifto | Arara |", "| --- | --- | --- | --- |"]
    for nome_j, nome_a, rot in (("sala_A_df", "sala_A", "DF médio (%)"), ("sala_B_df", "sala_B", "DF médio (%)"),
                                ("sala_A_df_sem_reflexao", "sala_A_sem_reflexao", "DF sem reflexões (%)")):
        cj = pasta / f"{nome_j}_pontos.csv"
        j = float(np.mean(ler_jifto_csv(cj)[1])) if cj.is_file() else None
        a = salas.get(nome_a, {}).get("sol_luz.df")
        if j is not None or a is not None:
            linhas.append(f"| {nome_a} | {rot} | {fmt(j)} | {fmt(a)} |")
    for v in casos.CASOS_SALA:
        cj = pasta / f"{v}_da_pontos.csv"
        if cj.is_file():
            val = ler_jifto_csv(cj)[1]
            linhas.append(f"| {v} | sDA (% da área com DA300 ≥ 50%) | {fmt(100 * np.mean(val >= 50), 0)} | "
                          f"{fmt(salas.get(v, {}).get('sol_luz.sda'), 0)} |")
        cu = pasta / f"{v}_utci_pontos.csv"
        if cu.is_file():
            val = ler_jifto_csv(cu)[1]
            linhas.append(f"| {v} | UTCI numa hora (Jifto, °C: mín / média / máx) × % do ano em conforto (Arara) | "
                          f"{fmt(val.min(), 1)} / {fmt(val.mean(), 1)} / {fmt(val.max(), 1)} | "
                          f"{fmt(salas.get(v, {}).get('termico.utci_conforto'), 0)}% |")
    if len(linhas) > 4:
        linhas_md += linhas + [""]


def casar_por_rotulo(xyz_j, rot_j, xyz_a, rot_a, so_xy=False):
    """Sensor do Arara mais próximo de cada ponto do Jifto, da mesma superfície quando o Jifto diz qual é."""
    pj = xyz_j[:, :2] if so_xy else xyz_j
    pa = xyz_a[:, :2] if so_xy else xyz_a
    idx, dist = casar(pj, pa)
    if rot_j is not None:
        for r in set(rot_j.tolist()):
            mj = rot_j == r
            ma = np.isin(rot_a, list(EQUIVALENTES.get(r, {r})))
            if r and mj.any() and ma.any():
                i_a = np.nonzero(ma)[0]
                ii, dd = casar(pj[mj], pa[ma])
                idx[mj], dist[mj] = i_a[ii], dd
    return idx, dist


def comparar_onda1(pasta: Path, destino: Path, linhas_md: list[str]):
    """Rodada 2: um caso de casos.ONDA1 por linha (e por superfície), ponto a ponto."""
    linhas = ["## Rodada 2: funções da onda 1, ponto a ponto", "",
              ("Pares = pontos do Jifto com um sensor do Arara da mesma superfície a até 0,6 m (UTCI: em planta, "
               "até 1 m). Diferença = Jifto − Arara. Médias simples dos pares."), "",
              "| Caso | Grandeza | Superfície | Pares | Média Jifto | Média Arara | Diferença média | "
              "Erro médio absoluto | Correlação |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    pares, graficos, linhas_extra = [], [], []
    for variante, caso in casos.CASOS_ONDA1:
        d = casos.ONDA1[caso]
        nome = casos.nome_onda1(variante, caso)
        cj, ca = pasta / f"{nome}_pontos.csv", ARARA / f"{nome}.csv"
        if not (cj.is_file() and ca.is_file()):
            continue
        xyz_j, val_j, _ = ler_jifto_csv(cj, d.get("mapa"))
        xyz_a, val_a, rot_a = ler_arara_csv(ca)
        if not len(xyz_j) or not len(xyz_a):
            continue
        if d.get("indice_jifto"):   # índice de categoria do Jifto (de 0) → classe do Arara (de 1)
            val_j = np.array([d["indice_jifto"].get(int(round(v)), np.nan) for v in val_j])
        if d.get("binario") and np.nanmax(val_j) <= 1.0:   # visível/não visível em 0–1 → %
            val_j = val_j * 100
        so_xy = bool(d.get("casar_xy"))
        idx, dist = casar_por_rotulo(xyz_j, rotulos_jifto(cj, len(xyz_j)), xyz_a, rot_a, so_xy)
        fora = np.array([not (casos.CASOS_SALA[variante] and casos.dentro_do_bloco(x, y)) for x, y, _ in xyz_j])
        ok = (dist <= (1.0 if so_xy else TOL_PAR)) & fora & np.isfinite(val_j) & np.isfinite(val_a[idx])
        for rot in sorted(set(rot_a[idx[ok]])):
            m = ok & (rot_a[idx] == rot)
            j, a = val_j[m], val_a[idx[m]]
            corr = float(np.corrcoef(j, a)[0, 1]) if m.sum() > 2 and np.std(j) > 0 and np.std(a) > 0 else float("nan")
            linhas.append(f"| {variante} | {d['rotulo']} | {NOMES_ROTULO.get(rot, rot)} | {int(m.sum())} | "
                          f"{fmt(j.mean(), 1)} | {fmt(a.mean(), 1)} | {fmt((j - a).mean(), 1)} | "
                          f"{fmt(np.abs(j - a).mean(), 1)} | {fmt(corr)} |")
            for k in np.nonzero(m)[0]:
                pares.append([nome, rot, *xyz_j[k], val_j[k], val_a[idx[k]], dist[k]])
        if d.get("binario") and ok.any():   # % dos pares em que os dois concordam (vê × não vê)
            j, a = val_j[ok] >= 50, val_a[idx[ok]] >= 50
            linhas.append(f"| {variante} | {d['rotulo']}: mesma resposta | todas | {int(ok.sum())} | – | – | – | "
                          f"{fmt(100 * float(np.mean(j == a)), 0)}% | – |")
        if d.get("classes") and ok.any():   # classes: % dos pares na mesma classe e a matriz de confusão
            j, a = val_j[ok].round().astype(int), val_a[idx[ok]].round().astype(int)
            conf = {(x, y): int(np.sum((a == x) & (j == y))) for x in range(1, 6) for y in range(1, 6)}
            linhas.append(f"| {variante} | {d['rotulo']}: mesma classe | todas | {int(ok.sum())} | – | – | – | "
                          f"{fmt(100 * float(np.mean(j == a)), 0)}% | – |")
            linhas_extra.append(f"{caso} {variante}, pares (Arara → Jifto) fora da diagonal: " + "; ".join(
                f"{x}→{y}: {n}" for (x, y), n in conf.items() if n and x != y) + ".")
        graficos.append((f"{variante} · {d['rotulo']}", val_a[idx[ok]], val_j[ok]))
    if not pares:
        return
    with open(destino / "onda1_pares.csv", "w", newline="", encoding="utf-8") as arq:
        w = csv.writer(arq)
        w.writerow(["caso", "rotulo_arara", "x", "y", "z", "jifto", "arara", "distancia_m"])
        w.writerows(pares)
    linhas_md += linhas + [""] + ([*linhas_extra, ""] if linhas_extra else [])
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        n = len(graficos)
        col = 4
        fig, axs = plt.subplots((n + col - 1) // col, col, figsize=(4 * col, 4 * ((n + col - 1) // col)), squeeze=False)
        for ax in axs.flat[n:]:
            ax.axis("off")
        for ax, (titulo, a, j) in zip(axs.flat, graficos):
            ax.scatter(a, j, s=4, alpha=0.5)
            lim = [min(a.min(), j.min()), max(a.max(), j.max())] if len(a) else [0, 1]
            ax.plot(lim, lim, "k--", lw=0.8)
            ax.set_xlabel("Arara")
            ax.set_ylabel("Jifto")
            ax.set_title(titulo, fontsize=8)
        fig.tight_layout()
        fig.savefig(destino / "onda1_dispersao.png", dpi=150)
        plt.close(fig)
    except ImportError:
        pass


def comparar_tempos(pasta: Path, linhas_md: list[str]):
    ex = json.loads((pasta / "execucao.json").read_text(encoding="utf-8")) if (pasta / "execucao.json").is_file() else {}
    tempos_a = json.loads((ARARA / "tempos.json").read_text(encoding="utf-8")) if (ARARA / "tempos.json").is_file() else {}
    if (ARARA / "onda1_tempos.json").is_file():
        tempos_a.update(json.loads((ARARA / "onda1_tempos.json").read_text(encoding="utf-8")))
    met = json.loads((ARARA / "metricas.json").read_text(encoding="utf-8")) if (ARARA / "metricas.json").is_file() else {}
    mapa = {"horas_sol": ["sol_luz.horas_sol"], "radiacao": ["sol_luz.radiacao"], "da": ["sol_luz.da"],
            "df": ["sol_luz.df"], "utci": ["termico.utci_conforto"]}
    linhas = ["## Tempo de cálculo", "",
              ("Jifto: do início do job ao resultado (inclui montar a análise). Arara: a conta pedida, "
               "na 1ª chamada (fria) e na 2ª (aquecida)."), "",
              "| Caso | Jifto (s) | Arara frio (s) | Arara aquecido (s) |", "| --- | --- | --- | --- |"]
    for nome, c in ex.get("casos", {}).items():
        tj = c.get("tempo_parede_s") if c.get("ok") else None
        if nome.startswith("aij"):
            seg = (met.get("aij") or {}).get("segundos")
            linhas.append(f"| {nome} | {fmt(tj, 0)} | – | {fmt(seg, 0)} (b/16, rodada inteira de 17/12) |")
            continue
        if "_o1_" in nome:   # rodada 2: o tempo do Arara tem o nome do caso
            t = tempos_a.get(nome, {})
            linhas.append(f"| {nome} | {fmt(tj, 1)} | {fmt(t.get('frio'), 2)} | {fmt(t.get('aquecido'), 2)} |")
            continue
        partes = nome.split("_")
        variante = "_".join(partes[:2]) + ("_sem_reflexao" if "sem_reflexao" in nome else "")
        tipo = partes[2] if partes[2] != "horas" else "horas_sol"
        chaves = mapa.get(tipo, [])
        fr = sum(tempos_a.get(f"{variante}_{k}", {}).get("frio", 0) for k in chaves) or None
        aq = sum(tempos_a.get(f"{variante}_{k}", {}).get("aquecido", 0) for k in chaves) or None
        linhas.append(f"| {nome} | {fmt(tj, 1)} | {fmt(fr, 2)} | {fmt(aq, 2)} |")
    if len(linhas) > 6:
        linhas_md += linhas + [""]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) > 1:
        pasta = Path(sys.argv[1])
    else:
        ultimo = RAIZ / "resultados" / "jifto" / "ultimo.txt"
        if not ultimo.is_file():
            raise SystemExit("rode primeiro o rodar_jifto.py no Rhino (ou passe a pasta)")
        pasta = Path(ultimo.read_text(encoding="utf-8").strip())
    destino = pasta / "comparacao"
    destino.mkdir(parents=True, exist_ok=True)
    ex = json.loads((pasta / "execucao.json").read_text(encoding="utf-8")) if (pasta / "execucao.json").is_file() else {}
    md = ["# Comparação Arara × Jifto", "",
          f"Jifto {ex.get('versao_jifto', '?')}, rodada {pasta.name}. Arara: resultados/jifto/arara.", ""]
    falhas = {n: c.get("erro") for n, c in ex.get("casos", {}).items() if not c.get("ok")}
    if falhas:
        md += ["Casos do Jifto que falharam: " + "; ".join(f"{n} ({e})" for n, e in falhas.items()), ""]
    comparar_aij(pasta, destino, md)
    comparar_salas(pasta, destino, md)
    comparar_onda1(pasta, destino, md)
    comparar_medias(pasta, md)
    comparar_tempos(pasta, md)
    (destino / "resumo.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\nSalvo em {destino}")


if __name__ == "__main__":
    main()
