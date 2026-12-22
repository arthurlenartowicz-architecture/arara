"""Mapas de P/O nos termistores dos casos C, D e E do AIJ (CPU).

Exemplo: python ferramentas/aij/mapa_erro.py D-0 D-22.5 D-45 E-ac-225
    --arara resultados/vento --eddy resultados/eddy
Uma saída por JSON, sem misturar malhas. --arara também aceita um arquivo.
Origem dos pares e dos gabaritos: Eddy3D-Dev/AIJ-Data-Validation, CC BY 4.0,
c5f33b5bdb7da5000f20af3c481603b5149224b5 (ver testes/referencias/aij/eddy3d/LEIAME.md).
"""
import argparse
import csv
import json
import re
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull

PASTA = Path(__file__).resolve().parent
AIJ = PASTA.parents[1] / "testes/referencias/aij"
GRUPOS = ("Rua alinhada ao vento", "Rua transversal", "Cruzamento", "Atrás da torre", "Fora da quadra")
# b em metros dos dados de origem, Uref do Arara e distância de visada para reconhecer um cruzamento.
PARAMETROS = {"C": (0.1, 3.654, 0.20), "D": (0.125, 6.632, 0.10), "E": (30, 1, 25)}


def ler_csv(arq):
    with arq.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def direcao(caso):
    letra, *arranjo, angulo = caso.split("-")
    pasta = AIJ / f"caso_{letra.lower()}/limpo"
    config = arranjo[0] if arranjo else "default"
    for d in ler_csv(pasta / "directions.csv"):
        if (d["instrument"] == "thermistor" and d["config"] == config
                and float(d["wind_direction_deg"]) == float(angulo)):
            x, y = float(d["flow_dir_x"]), float(d["flow_dir_y"])
            # Vetores linha, como _girar_xy em aij_casos.py.
            return pasta, d, np.array([[x, -y], [y, x]]) / np.hypot(x, y)
    raise ValueError(f"Sem termistores para {caso}")


def bordas(poligonos):
    """Remove as diagonais internas dos triângulos coplanares da base do STL."""
    lados = np.stack([poligonos, np.roll(poligonos, 1, axis=1)], axis=2).reshape(-1, 2, 2)
    chaves = [tuple(sorted(map(tuple, s))) for s in lados]
    _, idx, n = np.unique(chaves, axis=0, return_index=True, return_counts=True)
    return lados[idx[n == 1]]


def geometria(pasta, d, giro):
    arquivos = json.loads((pasta / "geometry.json").read_text(encoding="utf-8"))["files"]
    config = d["config"]
    if d["case_id"] == "E":
        # Niigata não tem caixas. O motor usa o STL 3dm em escala real.
        f = next(f for f in arquivos if f["configuration"] == config + "_3dm")
        with (pasta / Path(f["file"]).name).open(encoding="utf-8") as arq:
            t = np.array([l.split()[1:4] for l in arq if l.strip().startswith("vertex")], float).reshape(-1, 3, 3)
        plantas = t[(t[:, :, 2] == 0).all(axis=1), :, :2]
        # O topo da torre nova é um retângulo com as mesmas quinas da base.
        topo = np.unique(t[t[:, :, 2] == t[:, :, 2].max(), :2], axis=0)
        torre = topo[ConvexHull(topo).vertices] if config == "ac" else None
    else:
        caixas = next(f["boxes"] for f in arquivos if f["configuration"] == config)
        plantas = np.array([[[c[a][0], c[b][1]] for a, b in
                             (("min", "min"), ("max", "min"), ("max", "max"), ("min", "max"))] for c in caixas])
        h = np.array([c["max"][2] for c in caixas])
        torre = plantas[h.argmax()] if h.max() > np.median(h) else None
    return plantas @ giro, torre @ giro if torre is not None else None


def distancia(p, eixo, segmentos):
    """Distância ao primeiro segmento que o raio a partir de p encontra."""
    normal = np.array([-eixo[1], eixo[0]])
    y = (segmentos - p) @ normal
    cruza = (y[:, 0] > 0) != (y[:, 1] > 0)
    a, b = y[cruza].T
    x, z = ((segmentos[cruza] - p) @ eixo).T
    t = x + a / (a - b) * (z - x)
    return t[t > 1e-8].min(initial=np.inf)


def classificar(xy, plantas, torre, alcance, eixo_quadras=None):
    """Heurística em planta. Prioridade: exterior, sombra direta, cruzamento, rua.

    No E, a fachada mais próxima fornece a orientação local. Nos demais, os eixos
    vêm das caixas. Três ou quatro braços livres até o alcance formam um cruzamento.
    A rua segue o eixo com mais espaço livre, limitado ao alcance em cada sentido.
    A 45° os dois eixos empatam em alinhamento e o x original desempata.
    """
    faces = bordas(plantas)
    casco = ConvexHull(plantas.reshape(-1, 2)).equations
    sombra = bordas(torre[None]) if torre is not None else None
    a, b = faces.transpose(1, 0, 2)
    delta = b - a
    grupos = []
    for p in xy:
        if np.any(casco[:, :2] @ p + casco[:, 2] > 1e-8):
            grupos.append(GRUPOS[4])
            continue
        if sombra is not None:
            contra = np.array([-1., 0.])
            dt = distancia(p, contra, sombra)
            if np.isfinite(dt) and dt <= distancia(p, contra, faces) + 1e-6:
                grupos.append(GRUPOS[3])
                continue
        eixo = eixo_quadras
        if eixo is None:
            t = np.clip(((p - a) * delta).sum(1) / (delta * delta).sum(1), 0, 1)
            perto = np.linalg.norm(p - a - t[:, None] * delta, axis=1).argmin()
            eixo = delta[perto] / np.linalg.norm(delta[perto])
        eixos = np.array([eixo, [-eixo[1], eixo[0]]])
        livre = np.array([[distancia(p, v, faces), distancia(p, -v, faces)] for v in eixos])
        if (livre >= alcance - 1e-9).sum() >= 3:
            grupos.append(GRUPOS[2])
        else:
            rua = np.minimum(livre, alcance).sum(axis=1).round(9).argmax()
            alinhada = int(abs(eixo[1]) > abs(eixo[0]) + 1e-8)
            grupos.append(GRUPOS[0 if rua == alinhada else 1])
    return np.array(grupos)


def chave(xyz):
    return tuple(np.round(xyz, 6))


def comparar(caso, dados, eddy, pasta, d, giro):
    """Une JSON, pares de validação e gabarito por coordenadas em b e ID."""
    le = caso[0]
    escala, u, _ = PARAMETROS[le]
    if dados.get("caso", caso) != caso:
        raise ValueError(f"JSON incompatível com {caso}")
    p = dados["pontos"]["thermistor"]
    pred = np.linalg.norm(np.asarray(p["total"], float), axis=0)
    arara = {}
    for xyz, v, ref in zip(np.array(p["xyz_b"]).T, pred, p["ref_s"], strict=True):
        if chave(xyz) in arara:
            raise ValueError(f"Coordenada repetida no JSON de {caso}")
        arara[chave(xyz)] = v, ref
    arq = eddy / "validation/results" / f"case{le}_openfoam12_realizableKE_pairs.csv"
    pares = {}
    for r in ler_csv(arq):
        if r.get("instrument", "thermistor") != "thermistor" or r.get("config", "default") != d["config"]:
            continue
        if le == "E":
            if r["wind_direction"] != d["wind_direction"]:
                continue
            valores = r["vector_ratio"], r["measured_ratio"]
        else:
            if float(r["wind_direction_deg"]) != float(d["wind_direction_deg"]):
                continue
            valores = r["vector_over_UH"], r["measured_over_UH"]
        if r["point_id"] in pares:
            raise ValueError(f"ID repetido em {arq}")
        # OpenFOAM usa 6,65 m/s no D. O Arara interpola 6,632 a 0,25 m.
        pares[r["point_id"]] = np.array(valores, float) * (6.65 / u if le == "D" else 1)

    if not pares:
        raise ValueError(f"OpenFOAM sem pares para {caso}")
    linhas = []
    for r in ler_csv(pasta / "points.csv"):
        if any(r[k] != d[k] for k in ("config", "instrument", "wind_direction_deg")):
            continue
        if not (r["Vs"] or r["velocity_ratio"]):
            continue
        obs = float(r["Vs"] or r["velocity_ratio"]) / u
        x, y = np.array([r["x"], r["y"]], float) @ giro
        xyz = chave(np.array([x, y, float(r["z"])]) / escala)
        pid = r["point_id"]
        if xyz not in arara or pid not in pares:
            raise ValueError(f"{caso} sem previsão para o termistor {pid}")
        va, ref = arara[xyz]
        vf, med = pares[pid]
        if not np.isclose(med, obs) or (ref is not None and np.isfinite(ref) and not np.isclose(ref, obs)):
            raise ValueError(f"{caso} referência incompatível no ponto {pid}")
        if not np.isfinite([va, vf, obs]).all() or obs <= 0:
            raise ValueError(f"{caso} P/O indefinido no ponto {pid}")
        linhas.append((pid, x, y, obs, va, vf))
    return linhas


def tabela(grupos, razoes):
    md = ["| Grupo | N | Erro médio Arara | Erro médio OpenFOAM | Absoluto Arara | Absoluto OpenFOAM |",
          "|---|---:|---:|---:|---:|---:|"]
    for grupo in (*GRUPOS, "Total"):
        erros = (razoes if grupo == "Total" else razoes[grupos == grupo]) - 1
        valores = "— | — | — | —"
        if len(erros):
            valores = " | ".join(f"{x:.1%}".replace(".", ",") for x in
                                  (*erros.mean(axis=0), *np.abs(erros).mean(axis=0)))
        md.append(f"| {grupo} | {len(erros)} | {valores} |")
    return "\n".join(md)


def desenhar(destino, titulo, xy, razoes, plantas, torre, escala):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.collections import LineCollection, PolyCollection
    from matplotlib.colors import LinearSegmentedColormap
    from matplotlib.figure import Figure

    fig = Figure(figsize=(12, 7.4), dpi=170, facecolor="white")
    FigureCanvasAgg(fig)
    cor = "#1f3040"
    fig.text(.05, .93, titulo, size=17, weight="bold", color=cor)
    fig.text(.95, .93, "VENTO   ⟶", ha="right", weight="bold", size=13, color=cor)
    fig.text(.05, .885, f"{len(xy)} termistores   /   P = velocidade prevista    O = velocidade observada",
             size=10, color=cor)
    mapa = LinearSegmentedColormap.from_list("razao", ["#12336c", "#1782ba", "#89d0df", "#fff8dc",
                                                       "#fcba64", "#e25d35", "#931f39"], N=301)
    centro = (xy.max(axis=0) + xy.min(axis=0)) / 2
    raio = np.ptp(xy, axis=0).max() * .59
    for i, nome in enumerate(("Arara", "OpenFOAM 12 · realizable k-ε")):
        ax = fig.add_axes([.04 + .48*i, .17, .44, .62])
        ax.set_aspect("equal")
        ax.set_title(nome, loc="left", fontsize=12, weight="bold", color=cor, pad=9)
        ax.add_collection(PolyCollection(plantas, facecolor="#d6dde1", edgecolor="none"))
        ax.add_collection(LineCollection(bordas(plantas), colors="#85959f", linewidths=.55))
        if torre is not None:
            ax.fill(*torre.T, color="#667986", edgecolor=cor)
        sc = ax.scatter(*xy.T, c=razoes[:, i], cmap=mapa, vmin=0, vmax=2,
                        s=65 if len(xy) < 100 else 44, edgecolors="#142936", linewidths=.55, zorder=3)
        ax.set(xlim=centro[0] + np.array([-raio, raio]), ylim=centro[1] + np.array([-raio, raio]),
               xticks=[], yticks=[])
        for borda in ax.spines.values():
            borda.set_color("#bcc8ce")
        ax.plot([.04, .04 + escala / (2*raio)], [.04, .04], transform=ax.transAxes, lw=2, color=cor)
        ax.text(.04, .06, f"{escala:g} m".replace(".", ","), transform=ax.transAxes, color=cor,
                fontsize=8, bbox=dict(facecolor="white", edgecolor="none", pad=1))
    bar = fig.colorbar(sc, cax=fig.add_axes([.27, .09, .46, .022]), orientation="horizontal", extend="max")
    bar.set_ticks([0, .5, 1, 1.5, 2], labels=["0", "0,5", "1", "1,5", "2"])
    bar.outline.set_visible(False)
    fig.text(.24, .093, "P/O abaixo de 1", ha="right", color=cor)
    fig.text(.76, .093, "P/O acima de 1", color=cor)
    fig.savefig(destino)


def gerar(caso, arq, eddy, saida):
    pasta, d, giro = direcao(caso)
    dados = json.loads(arq.read_text(encoding="utf-8-sig"))
    linhas = comparar(caso, dados, eddy, pasta, d, giro)
    plantas, torre = geometria(pasta, d, giro)
    xy = np.array([r[1:3] for r in linhas])
    razoes = np.array([[a/o, f/o] for _, _, _, o, a, f in linhas])
    b, _, alcance = PARAMETROS[caso[0]]
    grupos = classificar(xy, plantas, torre, alcance, None if caso.startswith("E") else giro[0])
    saida.mkdir(parents=True, exist_ok=True)
    prefixo = arq.stem.removeprefix("nucleo_aij_predio_")
    # Alguns JSON reprocessados perderam passo_m, mas preservam b<N> no nome.
    if dados.get("passo_m"):
        malha = round(10 / dados["passo_m"])
    elif m := re.search(r"(?:^|_)b(\d+)_", prefixo):
        malha = int(m[1])
    else:
        raise ValueError(f"Malha desconhecida em {arq}")
    titulo = f"AIJ {caso}   /   b/{malha}   /   {dados['passagens_pedidas']:g} passagens"
    desenhar(saida / f"{prefixo}.png", titulo, xy, razoes, plantas, torre, b)
    with (saida / f"{prefixo}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "x_m", "y_m", "O", "P_arara", "P_openfoam", "grupo", "PO_arara", "PO_openfoam"])
        for r, grupo, par in zip(linhas, grupos, razoes, strict=True):
            w.writerow([*r, grupo, *par])
    return f"## {titulo}\n\n![{titulo}]({prefixo}.png)\n\n" + tabela(grupos, razoes)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("casos", nargs="+", help="Ex.: D-0 D-22.5 D-45 E-ac-225")
    ap.add_argument("--arara", type=Path, required=True)
    ap.add_argument("--eddy", type=Path, required=True)
    ap.add_argument("--saida", type=Path, default=PASTA / "_saida")
    args = ap.parse_args()
    partes = ["# Erro nos termistores do AIJ", "Erro médio = média de P/O − 1. Absoluto = média de |P/O − 1|.",
              "D usa metros do modelo 1:400. E usa metros reais. A torre aparece em cinza escuro.",
              "Fontes [AIJ](https://doi.org/10.1002/2475-8876.70083) e [Eddy3D](https://github.com/"
              "Eddy3D-Dev/AIJ-Data-Validation/tree/c5f33b5bdb7da5000f20af3c481603b5149224b5), CC BY 4.0. "
              "Mapas e erros recalculados. Consulte o LEIAME para os critérios de classificação."]
    for caso in args.casos:
        arquivos = ([args.arara] if args.arara.is_file() else
                    sorted(args.arara.glob(f"nucleo_aij_predio_*_caso{caso}_*.json")))
        if not arquivos:
            ap.error(f"Sem JSON para {caso}")
        for arq in arquivos:
            partes.append(gerar(caso, arq, args.eddy, args.saida))
    (args.saida / "mapas.md").write_text("\n\n".join(partes) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
