"""Confere o 'avaliar' da definição plugin/grasshopper/conferir_programa.py (4e) contra a conta à mão.

Uso (depois de apertar 'avaliar' no Otimizar):
    .venv\\Scripts\\python.exe ferramentas\\conferir_programa.py

Lê testes/referencias/gh/variante_programa_gh.json (genoma = sliders e valores do servidor),
refaz a planta da casa_programa.py com os mesmos sliders e calcula cada métrica à mão.
"""
import json
import math
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ARQ = RAIZ / "testes" / "referencias" / "gh" / "variante_programa_gh.json"
CASA = RAIZ / "plugin" / "grasshopper" / "casa_programa.py"
METAS = {"sala": 30, "cozinha": 12, "quarto": 14, "banheiro": 5}
PARES = [("sala", "cozinha", 2), ("quarto", "banheiro", 1), ("sala", "quarto", 1)]
PAREDE_MAX, COMPRIMENTO_MIN = 0.4, 0.8


def esperado(g: dict) -> dict:
    ns = {"__name__": "casa_programa"}
    exec(compile(CASA.read_text(encoding="utf-8"), str(CASA), "exec"), ns)
    W, f, x0, rot = g["largura"], g["divisao"], g["x0"], g["rotacao"]
    D, H, lote = ns["PROFUNDIDADE"], ns["ALTURA"], ns["LOTE"]
    P = ns["planta"](W, f)
    area = {k: (c - a) * (d - b) for k, (a, b, c, d) in P.items()}
    centro = {k: ((a + c) / 2, (b + d) / 2) for k, (a, b, c, d) in P.items()}
    ac = sum(area.values())
    L = lote[1][0] * lote[2][1]
    # recuo: o lote é retangular; cantos da casa já girados e movidos
    cantos = [ns["posicionar"](x, y, x0, rot) for x, y in ((0, 0), (W, 0), (W, D), (0, D))]
    X, Y = lote[1][0], lote[2][1]
    fora = [math.hypot(max(0, -x, x - X), max(0, -y, y - Y)) for x, y in cantos]
    recuo = -max(fora) if max(fora) > 0 else min(min(x, X - x, y, Y - y) for x, y in cantos)

    def adjacentes(u, v):   # retângulos alinhados: vão entre eles e comprimento em comum
        a, b = P[u], P[v]
        gx, gy = max(a[0], b[0]) - min(a[2], b[2]), max(a[1], b[1]) - min(a[3], b[3])
        sx, sy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
        return ((0 <= gx <= PAREDE_MAX and sy >= COMPRIMENTO_MIN) or
                (0 <= gy <= PAREDE_MAX and sx >= COMPRIMENTO_MIN))

    soma_meta = sum(METAS.values())
    peso = sum(w for *_, w in PARES)
    return {
        "area_construida": ac, "ca": ac / L, "taxa_ocupacao": 100 * W * D / L, "altura": H,
        "recuo_min": recuo,
        "atendimento_programa": 100 * sum(min(area[u], m) for u, m in METAS.items()) / soma_meta,
        "desvio_programa": 100 * sum(abs(area[u] - m) for u, m in METAS.items()) / soma_meta,
        "eficiencia_planta": 100 * sum(area[u] for u in METAS) / ac,
        "adjacencia": 100 * sum(w for u, v, w in PARES if adjacentes(u, v)) / peso,
        "distancia_ponderada": sum(w * math.dist(centro[u], centro[v]) for u, v, w in PARES) / peso,
    }


def main() -> int:
    if not ARQ.is_file():
        print(f"Não achei {ARQ}: aperte 'avaliar' no Otimizar da definição conferir_programa.gh.")
        return 1
    d = json.loads(ARQ.read_text(encoding="utf-8"))
    g, val = d["genoma"], d.get("valores_gh") or {}
    print("sliders:", ", ".join(f"{k} = {v}" for k, v in g.items()))
    pisos = d["geometrias"][0]["malhas"].get("piso")
    nomes = sorted(p.get("ambiente") or "(sem nome)" for p in (pisos if isinstance(pisos, list) else [pisos]))
    print("pisos recebidos:", ", ".join(nomes))
    exp = esperado(g)
    # TO pela grade (célula 0,25 m no nível padrão; 0,1 no validação): até ~1% com a casa girada
    tol = {"taxa_ocupacao": (2e-2, 0.0), "recuo_min": (0.0, 1e-3)}
    ok = True
    print(f"\n{'métrica':24s} {'Rhino/servidor':>15s} {'à mão':>12s}  ")
    for m, e in exp.items():
        v = (val.get("programa." + m) or [None])[0]
        rel, ab = tol.get(m, (1e-4, 1e-6))
        certo = v is not None and abs(v - e) <= max(rel * abs(e), ab)
        ok &= certo
        print(f"{m:24s} {('—' if v is None else f'{v:15.4f}'):>15s} {e:12.4f}  {'ok' if certo else 'DIFERENTE'}")
    if nomes != sorted(["banheiro", "cozinha", "quarto", "sala", "(sem nome)"]):
        print("Os pisos não chegaram com os nomes esperados.")
        ok = False
    print("\nTUDO CERTO" if ok else "\nHÁ DIFERENÇAS (veja acima)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
