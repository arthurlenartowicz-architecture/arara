"""Compara Jifto × Arara × ensaio nos casos B a E do AIJ (rodada do `rodar_jifto.py` com SO_CASOS_AIJ).

    $env:PYTHONPATH="motor"; .venv\\Scripts\\python.exe ferramentas\\jifto\\comparar_aij_casos.py [PASTA_DO_JIFTO]
        [--arara resultados\\vento]

Sem PASTA usa a última rodada do Jifto (resultados/jifto/ultimo.txt). Escreve em <pasta>/comparacao_aij_casos/:
resumo.md e pontos.csv (um ponto por linha: ensaio, Arara b/10 e b/16, Jifto em cada resolução).

- Jifto: velocidade a 1,5 m (o caso foi escalado para os pontos do ensaio ficarem a 1,5 m; ver
  `preparar_aij_casos.py`), interpolada em planta nos pontos (4 vizinhos até 2 células), ÷ mediana do vento livre
  a barlavento (x < borda da geometria − H) × U(z do ponto)/U_ref do perfil de entrada do ensaio.
- Arara: |ū| (3D) nos termistores e razões; |U,V| nas fibras do B; os JSON `nucleo_aij_predio_b<N>_caso<nome>_p6.json`.
- Acerto: |P − O| ≤ 25 % de |O| ou ≤ 0,08 (o critério da validação do Arara). R e viés médio (P − O).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
from comparar import fmt, interpolar_xy, ler_jifto_csv, taxa  # noqa: E402
import casos  # noqa: E402

RAIZ = Path(casos.RAIZ)


def notas(p: np.ndarray, o: np.ndarray) -> dict:
    ok = np.isfinite(p) & np.isfinite(o)
    if not ok.any():
        return {"acerto": float("nan"), "R": float("nan"), "vies": float("nan"), "n": 0}
    pp, oo = p[ok], o[ok]
    r = float(np.corrcoef(pp, oo)[0, 1]) if ok.sum() > 2 and pp.std() > 0 and oo.std() > 0 else float("nan")
    return {"acerto": taxa(pp, oo), "R": r, "vies": float(np.mean(pp - oo)), "n": int(ok.sum())}


def jifto(csv_j: Path, d: dict, resolucao: float) -> tuple[np.ndarray, float]:
    xyz, val, _ = ler_jifto_csv(csv_j)
    livre = (xyz[:, 0] <= d["livre"]["x_max"]) & (np.abs(xyz[:, 1]) <= d["livre"]["y_abs_max"])
    if not livre.any():                               # domínio curto: os 10 % mais a barlavento
        livre = xyz[:, 0] <= np.quantile(xyz[:, 0], 0.1)
    v_ref = float(np.median(val[livre]))
    alvos = np.array([[p["x"], p["y"]] for p in d["pontos"]])
    fator = np.array([p["fator_entrada"] for p in d["pontos"]])
    return interpolar_xy(xyz, val, alvos, 2.0 * resolucao) / v_ref * fator, v_ref


def arara(pasta: Path, d: dict, b: int) -> np.ndarray | None:
    arq = pasta / f"nucleo_aij_predio_b{b}_caso{d['nome']}_p6.json"
    if not arq.is_file():
        return None
    r = json.loads(arq.read_text(encoding="utf-8"))
    if "divergiu" in r:
        return None
    p = r["pontos"][d["conjunto"]]
    t = np.asarray(p["total"], dtype=float)
    idx = [q["i"] for q in d["pontos"]]
    return (np.linalg.norm(t, axis=0) if d["tipo"] == "escalar" else np.hypot(t[0], t[1]))[idx]


def main(pasta: Path, pasta_arara: Path) -> Path:
    destino = pasta / "comparacao_aij_casos"
    destino.mkdir(exist_ok=True)
    md = ["# AIJ casos B a E: ensaio × Arara × Jifto", "",
          "Acerto = |P − O| ≤ 25 % de |O| ou ≤ 0,08. Viés = média de P − O (velocidades ÷ U_ref). "
          "Jifto a 1,5 m com o caso escalado para os pontos do ensaio ficarem a 1,5 m; Arara no túnel do AIJ.", "",
          "| caso | pontos | modelo | resolução | acerto | R | viés | tempo (s) |", "|" + " --- |" * 8]
    linhas_csv = []
    resumos = {r.name.replace("_resumo.json", ""): json.loads(r.read_text(encoding="utf-8"))
               for r in pasta.glob("aijcaso_*_resumo.json")}
    por_caso: dict[str, list[tuple[str, dict]]] = {}
    for nome_run, res in sorted(resumos.items()):
        arq = (res.get("opcoes") or {}).get("arquivo_caso") or res.get("parametros", {}).get("arquivo")
        if not arq or not Path(arq).is_file():
            continue
        por_caso.setdefault(arq, []).append((nome_run, res))
    for arq, runs in por_caso.items():
        d = json.loads(Path(arq).read_text(encoding="utf-8"))
        o = np.array([p["medido"] for p in d["pontos"]])
        colunas = {"ensaio": o}
        for b in (10, 16):
            a = arara(pasta_arara, d, b)
            if a is not None:
                colunas[f"Arara b/{b}"] = a
                n = notas(a, o)
                md.append(f"| {d['nome']} | {d['conjunto']} | Arara | b/{b} | {fmt(100 * n['acerto'], 0)}% | "
                          f"{fmt(n['R'])} | {fmt(n['vies'])} | – |")
        for nome_run, res in runs:
            csv_j = pasta / f"{nome_run}_pontos.csv"
            if not csv_j.is_file() or res.get("erro"):
                md.append(f"| {d['nome']} | {d['conjunto']} | Jifto | {nome_run.rsplit('_', 1)[-1]} | falhou: "
                          f"{res.get('erro', 'sem pontos')} | | | |")
                continue
            r_m = float((res.get("opcoes") or {}).get("wind.slider.resolution") or res["parametros"]["resolucao"])
            pj, v_ref = jifto(csv_j, d, r_m)
            rotulo = nome_run.rsplit("_", 1)[-1]
            colunas[f"Jifto {rotulo}"] = pj
            n = notas(pj, o)
            md.append(f"| {d['nome']} | {d['conjunto']} | Jifto | {rotulo} ({fmt(r_m)} m = "
                      f"{fmt(r_m / d['escala'] / 10.0 * 100, 1)} % de b) | {fmt(100 * n['acerto'], 0)}% | {fmt(n['R'])} | "
                      f"{fmt(n['vies'])} | {fmt(res.get('tempo_job_s'), 0)} |")
        for k, p in enumerate(d["pontos"]):
            linhas_csv.append({"caso": d["nome"], "ponto": p["id"], "x_m": p["x"], "y_m": p["y"],
                               **{c: f"{v[k]:.4f}" for c, v in colunas.items()}})
    md += ["", "Resolução do Jifto: rel16 = a b/16 do Arara na mesma escala (comparação justa), rel10 = a b/10."]
    (destino / "resumo.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    if linhas_csv:
        campos = list(dict.fromkeys(k for r in linhas_csv for k in r))
        with open(destino / "pontos.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, campos)
            w.writeheader()
            w.writerows(linhas_csv)
    print("\n".join(md))
    return destino


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("pasta", nargs="?", type=Path)
    ap.add_argument("--arara", type=Path, default=RAIZ / "resultados" / "vento")
    a = ap.parse_args()
    pasta = a.pasta or Path((RAIZ / "resultados" / "jifto" / "ultimo.txt").read_text(encoding="utf-8").strip())
    main(pasta, a.arara)
