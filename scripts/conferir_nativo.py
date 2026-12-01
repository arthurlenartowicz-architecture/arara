"""Confere a 4f5 (parâmetros nativos) depois do rhino/grasshopper/conferir_nativo.py.

Uso (no terminal, depois do script no Rhino):
    .venv\\Scripts\\python.exe scripts\\conferir_nativo.py

Lê resultados/nativo_conf/conferencia.json (gravado pelo script do Rhino) e confere:
  1. nada da geometria do usuário mudou: otimizar, mostrar a solução e "Criar no Rhino" (só objetos novos,
     numa layer nova, com a etiqueta do rótulo);
  2. o pedido do painel: gerador prédio, genoma = sliders da sala de exemplo (mesmas faixas), fixos = a sala
     6 × 12 × 3 m, contexto = a torre marcada na aba Cena (o edifício marcado não entra);
  3. a otimização do painel: 960 avaliações, gerador no resultado.json, tempo;
  4. mesmo genoma → mesma geometria: a sala gerada pelo Grasshopper (sliders) × o gerador nativo, para as
     6 primeiras soluções da frente (áreas e normais por rótulo), e a torre do GH × a do painel;
  5. o componente Otimizar nos dois modos (GH e nativo) e a tabela de tempos (via GH 20,3 s na 4c).
"""
import json
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(RAIZ / "src"))
PASTA = RAIZ / "resultados" / "nativo_conf"
ok = True
SALA = {f"janela_{f}": ("continuo", 0.0, 0.8, 2) for f in "NLSO"}
SALA["rotacao_graus"] = ("inteiro", -45, 45, None)


def conferir(nome, certo, detalhe=""):
    global ok
    ok &= bool(certo)
    print(f"  {'ok       ' if certo else 'DIFERENTE'} {nome}{('  (' + detalhe + ')') if detalhe else ''}")


def area_normal(v, rotulo):
    import torch
    from otimiza.nucleo.cena import CODIGO
    f = v.faces[v.rotulos == CODIGO[rotulo]]
    p = v.vertices.double()
    c = torch.linalg.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]) / 2
    return float(c.norm(dim=1).sum()), c.sum(0).numpy()


def main():
    arq = PASTA / "conferencia.json"
    if not arq.is_file():
        print(f"Falta {arq}: rode rhino/grasshopper/conferir_nativo.py no Rhino.")
        return 1
    r = json.loads(arq.read_text(encoding="utf-8"))
    if r.get("tipos_convertidos"):
        print("  (objetos .NET convertidos ao gravar: " + ", ".join(r["tipos_convertidos"]) + ")")
    if not r.get("completo"):
        print("O roteiro do Rhino não terminou:\n" + (r.get("erro") or "(sem mensagem)"))
        return 1
    from otimiza.servidor import protocolo as pr
    from otimiza.servidor.geradores import Gerador
    from otimiza.servidor.servico import Config, Servico

    print("1. Geometria do usuário")
    conferir("otimizar no modo nativo não muda nada", r["hash_otimizar"])
    conferir("mostrar a solução (DisplayConduit) não muda nada", r["hash_mostrar"])
    cr = r["criar"]
    conferir("Criar no Rhino: objetos antigos iguais", r["criar_antigos_iguais"])
    conferir("Criar no Rhino: uma layer nova, com todos os objetos novos nela",
             len(cr["camadas_novas"]) == 1 and cr["na_layer_nova"] and cr["n"] > 0,
             f"{cr['n']} objetos em {cr['camadas_novas']}")
    conferir("Criar no Rhino: cada objeto com a etiqueta do rótulo",
             set(cr["rotulos"]) <= {"fachada", "vidro", "cobertura", "piso"} and "vidro" in cr["rotulos"],
             ", ".join(cr["rotulos"]))
    conferir("depois de apagar o que o script criou, tudo igual", r["hash_depois_de_apagar"])
    conferir("no fim (depois do Grasshopper), tudo igual", r["hash_fim"])

    print("2. Pedido do painel (/iniciar)")
    p = r["painel_pedido_painel"]
    conferir("gerador = predio", p.get("gerador") == "predio")
    par = {x["nome"]: (x["tipo"], x.get("minimo"), x.get("maximo"), x.get("casas")) for x in p["parametros"]}
    conferir("genoma = sliders da sala de exemplo (nomes, tipos e faixas)", par == SALA, str(par))
    fx = p["fixos"]
    conferir("fixos = sala 6 × 12 × 3 m na origem",
             (fx.get("largura"), fx.get("profundidade"), fx.get("altura"), fx.get("origem_x"), fx.get("origem_y"))
             == (6.0, 12.0, 3.0, 0.0, 0.0), str(fx))
    fixas = (p.get("fixas") or {}).get("malhas", {})
    conferir("fixas = só o contexto (o edifício marcado não entra)", set(fixas) == {"contexto"}, str(sorted(fixas)))
    ctx = pr.variante_de({"contexto": fixas["contexto"]}, p["escala"]) if "contexto" in fixas else None
    a_ctx = area_normal(ctx, "contexto")[0] if ctx is not None else 0
    conferir("contexto = a torre 26 × 10 × 30 m", abs(a_ctx - 2680) < 1e-3, f"{a_ctx:.3f} m²")
    conferir("problema DA × UDI × ASE, 48 × 20, rápido, semente 0",
             p["problema"] == ["max sol_luz.da", "max sol_luz.udi", "min sol_luz.ase"] and
             (p["populacao"], p["geracoes"], p["nivel"], p["semente"]) == (48, 20, "rapido", 0))

    print("3. Otimização pelo painel")
    est, res = r["painel_estado_painel"], r["painel_resultado"]
    conferir("terminou com 960 avaliações", est["estado"] == "fim" and est["avaliacoes"] == 960,
             f"{est['estado']}, {est['avaliacoes']}")
    conferir("resultado.json do gerador nativo", res["info"].get("gerador") == "predio" and res["solucoes"])
    conferir("o cliente não gerou nada (geradas = no servidor)", est.get("gerador") == "predio")

    print("4. Mesmo genoma → mesma geometria (Grasshopper × nativo)")
    cfg = Config(dict(gerador="predio", parametros=p["parametros"], fixos=fx, escala=p["escala"],
                      materiais=p.get("materiais"), fixas=p.get("fixas")), Servico.__new__(Servico))
    for k, g in enumerate(r["gh_genomas"]):
        conferir(f"solução {k + 1}: sliders com o genoma", all(abs(g["slider"][n] - float(v)) < 1e-9
                                                               for n, v in g["genoma"].items()), str(g["genoma"]))
        gh = pr.variante_de({rt: m for rt, m in g["malhas"].items() if m}, r["escala"])
        nat = cfg.gerador.exportar(g["genoma"])
        piores = []
        for rt in ("fachada", "vidro", "cobertura", "piso"):
            (a1, n1), (a2, n2) = area_normal(gh, rt), area_normal(nat, rt)
            if abs(a1 - a2) > 1e-4 * max(1, a1) or not np.allclose(n1, n2, atol=1e-3):
                piores.append(f"{rt}: área GH {a1:.4f} × {a2:.4f}")
        conferir(f"solução {k + 1}: áreas e normais por rótulo iguais", not piores, "; ".join(piores))
    gctx = pr.variante_de({"contexto": r["gh_fixas_contexto"]}, r["escala"])
    conferir("torre do GH = torre marcada no Rhino", abs(area_normal(gctx, "contexto")[0] - a_ctx) < 1e-3)

    print("5. Tempos (sala 48 × 20, DA × UDI × ASE, rápido, NSGA-III)")
    cg, cn = r["componente_gh"], r["componente_nativo"]
    conferir("componente Otimizar, modo GH: terminou", cg["info"].get("avaliacoes") == 960 and not cg["info"].get("gerador"))
    conferir("componente Otimizar, modo nativo: terminou, gerador = predio",
             cn["info"].get("avaliacoes") == 960 and cn["info"].get("gerador") == "predio")
    linhas = [("Otimizar, modo GH (o GH gera)", cg["tempo_rhino_s"], cg["info"].get("tempo_total_s")),
              ("Otimizar, modo nativo (janela)", cn["tempo_rhino_s"], cn["info"].get("tempo_total_s")),
              ("painel, modo nativo", est.get("tempo_rhino_s"), est.get("tempo_total_s"))]
    print(f"     {'':34s} {'no Rhino':>9s} {'servidor':>9s}")
    for nome, a, b in linhas:
        print(f"     {nome:34s} {a:8.2f}s {b:8.2f}s")
    print(f"     (4c, conferido à mão: via GH 20,3 s)  →  nativo {cg['tempo_rhino_s'] / cn['tempo_rhino_s']:.1f}× "
          f"mais rápido que o GH aqui")
    conferir("nativo mais rápido que o GH", cn["tempo_rhino_s"] < cg["tempo_rhino_s"])
    print("\nTUDO CERTO" if ok else "\nHÁ DIFERENÇAS (veja acima)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
