"""Compara os casos A–E do AIJ na CPU, sem importar o simulador.

Na raiz do worktree, rode com Python:
    ferramentas/aij/comparar_solvers.py --baixar
    ferramentas/aij/comparar_solvers.py --arara resultados/vento --eddy resultados/eddy

--baixar obtém apenas os CSV de CFD do commit fixado. Sem a opção, usa arquivos locais
na estrutura de AIJ-Data-Validation. Origem e atribuição em testes/referencias/aij/eddy3d/LEIAME.md.
"""
import argparse
import csv
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from statistics import correlation, fmean
from urllib.request import urlopen

RAIZ = Path(__file__).resolve().parents[2]
AIJ = RAIZ / "testes/referencias/aij"
COMMIT = "c5f33b5bdb7da5000f20af3c481603b5149224b5"
ORIGEM = "https://github.com/Eddy3D-Dev/AIJ-Data-Validation"
# Comprimento em metros correspondente a b e velocidade de referência do Arara.
# Em D, o perfil interpolado a 0,25 m dá 6,632 m/s. Eddy3D usa 6,65 m/s.
ESCALAS = {"A": (0.08, 4.491), "B": (0.1, 5.133), "C": (0.1, 3.654),
           "D": (0.125, 6.632), "E": (30, 1)}
VALIDACAO = {"openfoam12_realizableKE": "ABCDE", "openlb": "AB", "fluidx3d": "AB"}
# Somente submissões normalizadas, CC BY 4.0. example-openfoam12 duplica a validação.
SUBMISSOES = {"measured-inlet": "AB", "mesh2x-measured-inlet": "A", "nutcap-lifted": "ABCDE",
              "sst-urans": "A", "casee-refined-mesh": "E"}


def arquivos():
    for solver, letras in VALIDACAO.items():
        for le in letras:
            yield le, solver, f"validation/results/case{le}_{solver}_pairs.csv"
    for nome, letras in SUBMISSOES.items():
        for le in letras:
            yield le, f"OpenFOAM 12 · {nome}", f"submissions/eddy3d-of12-{nome}/cases/{le}/probes.csv"


def baixar(pasta):
    for _, _, rel in arquivos():
        arq = pasta / rel
        if not arq.exists():
            url = f"https://raw.githubusercontent.com/Eddy3D-Dev/AIJ-Data-Validation/{COMMIT}/{rel}"
            with urlopen(url, timeout=60) as resposta:
                dados = resposta.read()
            arq.parent.mkdir(parents=True, exist_ok=True)
            arq.write_bytes(dados)


def linhas(arq):
    with arq.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def nome(le, d):
    if le in "AB":
        return le
    wd = d.get("wind_direction_deg")
    if not wd:  # Os pares de E usam a rosa dos ventos em vez de graus.
        wd = "N NNE NE ENE E ESE SE SSE S SSW SW WSW W WNW NW NNW".split().index(d["wind_direction"]) * 22.5
    arranjo = f"-{d['config']}" if le in "CE" else ""
    return f"{le}{arranjo}-{float(wd):g}"


def posicao(xyz):
    return tuple(round(float(v), 6) for v in xyz)


def referencias():
    """Liga os IDs da origem às coordenadas em b do JSON. Em A há cortes coincidentes."""
    obs, indice = {}, defaultdict(list)
    for le, (b, u) in ESCALAS.items():
        pasta = AIJ / f"caso_{le.lower()}/limpo"
        fluxo = {nome(le, d): (float(d["flow_dir_x"]), float(d["flow_dir_y"]))
                 for d in linhas(pasta / "directions.csv")}
        for d in linhas(pasta / "points.csv"):
            caso, inst, pid = nome(le, d), d["instrument"], d["point_id"]
            grupo = inst
            if le == "A":
                grupo = "vertical" if int(pid) <= 66 else "z0125" if int(pid) <= 126 else "z125"
            x, y, z = (float(d[k]) / b for k in "xyz")
            fx, fy = fluxo[caso]
            norma = math.hypot(fx, fy)
            xyz = posicao(((fx * x + fy * y) / norma, (fx * y - fy * x) / norma, z))
            chave = caso, inst, pid
            indice[caso, grupo, xyz].append(chave)
            if inst == "split_fibre":
                obs[chave] = tuple(float(d[k]) / u for k in "UVW")
            elif d["Vs"] or d["velocity_ratio"]:
                obs[chave] = (float(d["Vs"] or d["velocity_ratio"]) / u,)
    return obs, indice


def externos(pasta, obs):
    saida = defaultdict(dict)
    for le, solver, rel in arquivos():
        if not (pasta / rel).is_file():
            continue
        for d in linhas(pasta / rel):
            caso = nome(le, d)
            inst = d.get("instrument") or ("split_fibre" if le in "AB" else "thermistor")
            chave = caso, inst, d["point_id"]
            if chave not in obs:
                raise ValueError(f"{rel} sem referência para {chave}")
            # Mesmo módulo do vetor médio do Arara. scalar_* inclui energia turbulenta.
            if inst == "split_fibre":
                sufixo = "_model" if "U_model" in d else ""
                valores = [d[k + sufixo] for k in "UVW"]
            else:
                valores = [d.get("speed", d.get("vector_over_UH", d.get("vector_ratio")))]
            fator = 6.65 / ESCALAS["D"][1] if le == "D" else 1
            if rel.startswith("validation/"):
                medidos = ([d[k + "_meas"] for k in "UVW"] if inst == "split_fibre"
                           else [d.get("measured_over_UH", d.get("measured_ratio"))])
                if any(abs(float(v) * fator - o) > 1e-6 for v, o in zip(medidos, obs[chave], strict=True)):
                    raise ValueError(f"{rel} referência incompatível em {chave}")
            if any(v in (None, "") for v in valores):
                continue
            pred = tuple(float(v) * fator for v in valores)
            grupo = saida[caso, solver]
            if chave in grupo:
                raise ValueError(f"{rel} repete {chave}")
            if all(map(math.isfinite, pred)):
                grupo[chave] = pred
    return saida


def arara(pasta, obs, indice):
    saida = defaultdict(dict)
    for arq in sorted(pasta.glob("nucleo_aij_predio*.json")):
        d = json.loads(arq.read_text(encoding="utf-8-sig"))
        if "divergiu" in d or "interrompido" in d:
            continue
        m = re.search(r"_caso([^_]+)", arq.stem)
        caso = d.get("caso") or (m[1] if m else "A")
        if caso[0] not in ESCALAS:
            continue
        grupo = saida[caso, arq.stem.removeprefix("nucleo_aij_predio")]
        for conjunto, p in d["pontos"].items():
            escalar = "ref_s" in p
            coords = zip(*p["xyz_b"], strict=True)
            vetores = zip(*p["total"], strict=True)
            refs = p["ref_s"] if escalar else zip(*p["ref"], strict=True)
            for xyz, vetor, ref in zip(coords, vetores, refs, strict=True):
                candidatos = indice.get((caso, conjunto, posicao(xyz)), [])
                # B tem medições distintas na mesma posição em dois cortes.
                if not escalar:
                    candidatos = [k for k in candidatos if posicao(obs[k]) == posicao(ref)]
                if len(candidatos) != 1:
                    raise ValueError(f"{arq} ponto ausente ou ambíguo: {conjunto}, {xyz}")
                chave = candidatos[0]
                if chave not in obs:  # D tem 12 posições sem leitura de termistor por direção.
                    continue
                if escalar and ref is not None and math.isfinite(ref) and abs(ref - obs[chave][0]) > 1e-6:
                    raise ValueError(f"{arq} referência incompatível em {chave}")
                if chave in grupo or escalar != (len(obs[chave]) == 1) or len(vetor) != 3:
                    raise ValueError(f"{arq} ponto duplicado ou incompatível: {chave}")
                if all(v is not None and math.isfinite(v) for v in vetor):
                    grupo[chave] = (math.hypot(*vetor),) if escalar else tuple(vetor)
    return saida


def nota(pred, obs, chaves):
    """Acerto de cada componente ou do escalar, com correlação e viés para escalares."""
    def acerto(p, o):
        return abs(p - o) <= max(0.25 * abs(o), 0.08)

    n = len(chaves)
    taxas = [sum(acerto(pred[k][i], obs[k][i]) for k in chaves) / n
             for i in range(len(obs[chaves[0]]))]
    texto = " / ".join(f"{x:.1%}" for x in taxas)
    if len(taxas) == 1:
        p, o = ([dados[k][0] for k in chaves] for dados in (pred, obs))
        variam = min(p) != max(p) and min(o) != max(o)
        r = f"{correlation(p, o):.3f}" if n > 2 and variam else "—"
        texto += f" · {r} · {fmean(x - y for x, y in zip(p, o)):+.3f}"
    return texto


def selecionar(dados, caso, base):
    return [(nome, p) for (c, nome), p in dados.items() if c == caso and base.intersection(p)] or [("—", None)]


def relatorio(pasta, eddy):
    obs, indice = referencias()
    nossos, outros = arara(pasta, obs, indice), externos(eddy, obs)
    if not outros:
        raise ValueError("Nenhum CSV de CFD encontrado. Use --baixar ou confira --eddy.")
    md = ["# Vento urbano · AIJ A–E", "",
          "Acerto se |P − O| ≤ 25% de |O| ou ≤ 0,08. Vetores em ordem U / V / W. "
          "Escalares em ordem acerto · correlação R · viés médio (P − O).",
          "", "Cada linha usa os mesmos pontos medidos para os dois programas. Sem contraparte, "
          "a nota individual usa os pontos disponíveis. N indica pontos usados / medidos. "
          "O sufixo identifica o JSON do Arara. Traço indica dado indisponível.",
          "", "Referências dos CSV limpos do AIJ. Em D, 6,65 m/s da Eddy3D foi convertido para "
          "6,632 m/s do Arara. Em E, as razões usam a referência a 15,9 m.",
          "Em D, o CSV fornece 66 termistores medidos por direção, mesmo quando ref_s vem vazio. "
          "Para C–E, usamos o módulo do vetor médio, sem somar energia turbulenta. "
          "A validação de E cobre apenas sudoeste (225°).",
          "", f"Dados [AIJ · Kikumoto et al. (2026)](https://doi.org/10.1002/2475-8876.70083) e "
          f"[Eddy3D · Karadag e Kastner (2026)]({ORIGEM}/tree/{COMMIT}) "
          f"(`{COMMIT}`, [CC BY 4.0]({ORIGEM}/blob/{COMMIT}/LICENSE-DATA), código MIT). "
          "Notas recalculadas. Inclui os CSV de CFD encontrados em validation e submissions, sem o exemplo duplicado.", ""]
    if not nossos:
        md += ["**Sem JSON válido do Arara.** Confira a pasta --arara.", ""]
    for le in ESCALAS:
        md += [f"## Caso {le}", "", "| Configuração | Medida | Rodada | Solver | N | Arara | Solver externo |",
               "|---|---|---|---|---:|---|---|"]
        for caso, inst in sorted({(c, i) for c, i, _ in obs if c[0] == le}):
            base = {k for k in obs if k[:2] == (caso, inst)}
            for rodada, a in selecionar(nossos, caso, base):
                for solver, b in selecionar(outros, caso, base):
                    presentes = [p for p in (a, b) if p is not None]
                    comuns = sorted(base.intersection(*presentes)) if presentes else []

                    def valor(p):
                        return nota(p, obs, comuns) if p and comuns else "—"

                    medida = "U/V/W" if inst == "split_fibre" else "escalar"
                    md.append(f"| {caso} | {medida} | {rodada} | {solver} | {len(comuns)}/{len(base)} "
                              f"| {valor(a)} | {valor(b)} |")
        md.append("")
    return "\n".join(md)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--arara", type=Path, default=RAIZ / "resultados/vento")
    ap.add_argument("--eddy", type=Path, default=RAIZ / "resultados/eddy")
    ap.add_argument("--baixar", action="store_true", help="baixar CSV ausentes do commit fixado")
    ap.add_argument("--saida", type=Path, default=RAIZ / "resultados/vento/comparacao_solvers.md")
    args = ap.parse_args()
    if args.baixar:
        baixar(args.eddy)
    texto = relatorio(args.arara, args.eddy)
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    args.saida.write_text(texto, encoding="utf-8")
    print(args.saida)
