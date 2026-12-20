"""Roda no Arara os mesmos casos que o `rodar_jifto.py` roda no Jifto, e cronometra.

    .venv\\Scripts\\python.exe ferramentas\\jifto\\rodar_arara.py [--aij CAMINHO.json] [--forcar]

Sala A e B (`casos.sala`): horas de sol e radiação anuais por ponto (fachadas, cobertura, chão),
DA300 por ponto no plano de trabalho, DF médio (com e sem reflexões), sDA, UTCI anual. Cada
conta roda duas vezes: a 1ª inclui carregar a GPU e as matrizes do céu; a 2ª é o tempo "aquecido".

AIJ: não roda de novo (leva ~3,7 h em b/16); lê o resultado da validação b/16 de 17/12
(`nucleo_aij_predio_b16_ent_b2.json`) nos 60 pontos a 1,25 m.

Saída em resultados/jifto/arara/: <caso>_<campo>.csv (x, y, z em metros, rótulo, valor),
metricas.json, tempos.json e aij_arara.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import casos  # noqa: E402

RAIZ = Path(casos.RAIZ)
sys.path.insert(0, str(RAIZ / "motor"))

SAIDA = RAIZ / "resultados" / "jifto" / "arara"
AIJ_PADRAO = ["resultados/vento/nucleo_aij_predio_b16_ent_b2.json",
              ".wale/resultados/vento/nucleo_aij_predio_b16_ent_b2.json"]
CAMPOS = ["sol_luz.horas_sol", "sol_luz.radiacao", "sol_luz.da"]
METRICAS = ["sol_luz.df", "sol_luz.da", "sol_luz.sda", "sol_luz.radiacao_fachada", "sol_luz.radiacao_cobertura",
            "termico.utci_conforto", "termico.utci_calor", "termico.utci_frio"]
NIVEL = "padrao"


def gpu_ocupada() -> list[str]:
    try:
        saida = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
                                "--format=csv,noheader"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return []
    # no Windows o nvidia-smi lista todo programa com janela (explorer, navegador...): o que pesa aqui é
    # outro Python (XLB/Arara rodando)
    import os
    return [linha.strip() for linha in saida.splitlines()
            if "python" in linha.lower() and not linha.strip().startswith(f"{os.getpid()},")]


def variante(malhas, sem_reflexao=False):
    """Variante do Arara a partir das malhas de `casos` (a janela vira vidro de τ = 1: um vão)."""
    import torch

    from arara.nucleo.cena import CODIGO, Variante
    from arara.nucleo.prototipos import RHO

    vs, fs, rot, base = [], [], [], 0
    for v, f, r in malhas:
        vs.append(torch.tensor(v, dtype=torch.float64))
        fs.append(torch.tensor(f, dtype=torch.int64) + base)
        rot += [r] * len(f)
        base += len(v)
    refl = torch.tensor([0.0 if sem_reflexao else RHO[r] for r in rot], dtype=torch.float32)
    tau = torch.tensor([1.0 if r == "vidro" else 0.0 for r in rot], dtype=torch.float32)
    return Variante(torch.cat(vs), torch.cat(fs), torch.tensor([CODIGO[r] for r in rot]), refl, tau)


def sincronizar():
    import torch
    if torch.cuda.is_available():
        torch.cuda.synchronize()


def salvar_campo(caminho: Path, campo):
    from arara.nucleo.cena import ROTULOS

    centros = campo.triangulos.mean(dim=1)
    with open(caminho, "w", newline="", encoding="utf-8") as arq:
        w = csv.writer(arq)
        w.writerow(["x", "y", "z", "rotulo", "valor", "area_m2"])
        for (x, y, z), r, v, a in zip(centros.tolist(), campo.rotulos.tolist(), campo.valores.tolist(),
                                      campo.areas.tolist()):
            w.writerow([f"{x:.4f}", f"{y:.4f}", f"{z:.4f}", ROTULOS[r], f"{v:.6g}", f"{a:.5g}"])


def rodar_salas(clima):
    import arara.modulos.sol_luz  # noqa: F401  (registra os módulos)
    import arara.modulos.termico  # noqa: F401
    from arara.nucleo.cache import Cache
    from arara.nucleo.cena import CenaLote
    from arara.nucleo.motor import avaliar, campos

    tempos, metricas = {}, {}
    cenas = {nome: CenaLote([variante(casos.sala(bloco))], clima) for nome, bloco in casos.CASOS_SALA.items()}
    cenas["sala_A_sem_reflexao"] = CenaLote([variante(casos.sala(False), sem_reflexao=True)], clima)
    def do_zero(cena):
        # cada conta sozinha, como um job do Jifto: cena de raios (BVH) e cache refeitos
        cena._cena = cena._sem_projeto = None
        return Cache()

    for rodada in ("frio", "aquecido"):
        for nome, cena in cenas.items():
            lista = CAMPOS if nome in casos.CASOS_SALA else []
            for chave in lista:
                cache = do_zero(cena)
                sincronizar()
                t0 = time.perf_counter()
                campo = campos(cena, [chave], NIVEL, cache)[chave]
                sincronizar()
                tempos.setdefault(f"{nome}_{chave}", {})[rodada] = round(time.perf_counter() - t0, 3)
                if rodada == "aquecido":
                    salvar_campo(SAIDA / f"{nome}_{chave.split('.')[1]}.csv", campo)
            chaves = METRICAS if nome in casos.CASOS_SALA else ["sol_luz.df"]
            for chave in chaves:
                cache = do_zero(cena)
                sincronizar()
                t0 = time.perf_counter()
                valor = avaliar(cena, [chave], NIVEL, cache)[chave]
                sincronizar()
                tempos.setdefault(f"{nome}_{chave}", {})[rodada] = round(time.perf_counter() - t0, 3)
                metricas.setdefault(nome, {})[chave] = float(valor[0])
            print(f"  {nome} ({rodada}) ok")
    return tempos, metricas


def aij(caminho: Path):
    """Os 60 pontos a 1,25 m da validação b/16: |U, V| / U_H (o JSON já vem normalizado)."""
    d = json.loads(caminho.read_text(encoding="utf-8"))
    p = d["pontos"]["z0125"]
    (xs, ys, _zs), (u, v, _w) = p["xyz_b"], p["total"]
    por_xy = {(round(x, 4), round(y, 4)): (ui * ui + vi * vi) ** 0.5 for x, y, ui, vi in zip(xs, ys, u, v)}
    with open(SAIDA / "aij_arara.csv", "w", newline="", encoding="utf-8") as arq:
        w = csv.writer(arq)
        w.writerow(["ponto", "x", "y", "z", "razao_ensaio", "razao_arara"])
        for q in casos.pontos_aij():
            r = por_xy.get((round(q["x_b"], 4), round(q["y_b"], 4)))
            w.writerow([q["ponto"], q["x"], q["y"], q["z"], f"{q['razao_ensaio']:.4f}",
                        "" if r is None else f"{r:.4f}"])
    return {"arquivo": str(caminho), "passo_m": d.get("passo_m"), "segundos": d.get("segundos"),
            "mlups": d.get("mlups"), "X_w_b": d.get("X_w_b", {}).get("total"),
            "gousseau": d.get("notas", {}).get("total", {}).get("gousseau")}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--aij", help="JSON da validação do AIJ (padrão: b/16 de 17/12)")
    ap.add_argument("--forcar", action="store_true", help="roda mesmo com a GPU ocupada")
    ap.add_argument("--so-aij", action="store_true", help="só lê o AIJ (não usa a GPU)")
    a = ap.parse_args()
    SAIDA.mkdir(parents=True, exist_ok=True)
    tempos, metricas = {}, {}
    candidatos = [Path(a.aij)] if a.aij else [RAIZ / c for c in AIJ_PADRAO]
    achado = next((c for c in candidatos if c.is_file()), None)
    info_aij = aij(achado) if achado else None
    print("AIJ:", info_aij["arquivo"] if info_aij else "JSON não encontrado (use --aij)")
    if not a.so_aij:
        ocupada = gpu_ocupada()
        if ocupada and not a.forcar:
            raise SystemExit("A GPU está sendo usada (os tempos sairiam errados); pare o outro programa "
                             "ou use --forcar:\n  " + "\n  ".join(ocupada))
        from arara.nucleo.clima import ler_epw
        epws = sorted((RAIZ / "dados" / "epw").glob("*.epw"))
        if not epws:
            raise SystemExit("coloque o EPW de Curitiba em dados/epw")
        tempos, metricas = rodar_salas(ler_epw(epws[0]))
    (SAIDA / "tempos.json").write_text(json.dumps(tempos, ensure_ascii=False, indent=1), encoding="utf-8")
    (SAIDA / "metricas.json").write_text(json.dumps({"salas": metricas, "aij": info_aij, "nivel": NIVEL},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Resultados em {SAIDA}")


if __name__ == "__main__":
    main()
