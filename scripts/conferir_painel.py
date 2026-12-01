"""Confere a 4f4 (painel Otimiza no Rhino) depois do rhino/grasshopper/conferir_painel.py.

Uso (depois que as duas análises do Grasshopper calcularam):
    .venv\\Scripts\\python.exe scripts\\conferir_painel.py

Lê resultados/painel/:
  conferir_painel_rhino.json  hashes de todos os objetos (vértices, CRC e atributos, sem UserText) antes e
                              depois de marcar, desfazer, esconder/trancar, automático, calcular e limpar;
  cena_base.json, cena_escondida.json  a cena lida pelo painel com tudo visível × com layers
                              escondidas/trancadas/desligadas e um objeto escondido;
  cena_auto.json              a cena com a caixa marcada como 'automatico';
  painel_sol_luz.json, painel_termico.json    -_OtimizaCalcular (painel);
  analise_sol_luz.json, analise_termico.json  componentes de análise da 4f3 com os mesmos objetos;
e confere:
  1. nenhuma geometria nem atributo mudou (só o UserText);
  2. Ctrl+Z desfaz a marcação; os rótulos ficaram como pedido;
  3. esconder/trancar/desligar layer não muda a cena (mesmos objetos e mesmas malhas);
  4. automático: a caixa fechada vira fachada (4 paredes), cobertura e piso com as áreas certas;
  5. pedido do painel = pedido do componente (geometria, fixas, EPW, nível, campo) e os valores iguais
     (rtol 1e-6), inclusive Σ campo × área.
"""
import json
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")       # acentos e setas no console do Windows
sys.path.insert(0, str(RAIZ / "src"))
PASTA = RAIZ / "resultados" / "painel"
ok = True


def conferir(nome, certo, detalhe=""):
    global ok
    ok &= bool(certo)
    print(f"  {'ok       ' if certo else 'DIFERENTE'} {nome}{('  (' + detalhe + ')') if detalhe else ''}")


def ler(nome):
    arq = PASTA / f"{nome}.json"
    if not arq.is_file():
        print(f"Falta {arq}: rode rhino/grasshopper/conferir_painel.py no Rhino e espere as análises.")
        sys.exit(1)
    return json.loads(arq.read_text(encoding="utf-8"))


def area_malhas(malhas, escala):
    """Área (m²) de cada rótulo de um {"fachada": malha ou [malhas], ...} do protocolo."""
    from otimiza.servidor import protocolo as pr
    saida = {}
    for r, x in malhas.items():
        tot = 0.0
        for m in (x if isinstance(x, list) else [x]):
            v = pr.array(m["vertices"], m.get("tipo_vertices", "f4"), 3).astype(float) * escala
            f = pr.array(m["faces"], "i4", 3)
            tot += 0.5 * np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1).sum()
        saida[r] = tot
    return saida


def media_campo(resp):
    from otimiza.servidor import protocolo as pr
    saida = {}
    for nome, c in (resp.get("campos") or {}).items():
        v = c["variantes"][0]
        val = pr.array(v["valores"], "f4", 1)[:, 0].astype(float)
        a = pr.array(v["areas"], "f4", 1)[:, 0].astype(float)
        saida[nome] = (int(v["n"]), float((val * a).sum() / a.sum()))
    return saida


def main():
    rh = ler("conferir_painel_rhino")
    print("1. A geometria do usuário não muda (hash de vértices, CRC e atributos, sem o UserText)")
    for etapa, certo in rh["etapas"].items():
        conferir(etapa, certo)
    conferir("nenhum objeto diferente no fim", not rh["diferentes"], ", ".join(rh["diferentes"]))
    conferir("layers restauradas", all(rh["layers_restauradas"]))

    print("2. Rótulos e Ctrl+Z")
    for r, lista in rh["rotulos"].items():
        if r != "automatico":
            conferir(f"rótulo {r}", lista == [r] * len(lista), str(lista))
    d = rh["remarcar"]
    conferir("remarcar o piso como interno e de volta", d == {"interno": "interno", "de_volta": "piso"}, str(d))
    print("  (Ctrl+Z: confira à mão no painel; dentro de um script o _Undo não desfaz os comandos dele)")
    conferir("tirar o rótulo (nenhum)", rh["auto_sem_rotulo"])

    print("3. Esconder/trancar/desligar layer não muda a cena")
    base, esc = ler("cena_base"), ler("cena_escondida")
    for k in ("objetos", "resumo", "projeto", "fixas", "lote"):
        conferir(k, base.get(k) == esc.get(k))
    conferir("8 objetos do edifício + contexto + entorno", len(base["objetos"]) == 10, str(len(base["objetos"])))

    print("4. Rótulo automático (caixa fechada: paredes, cobertura e piso pela normal)")
    auto = ler("cena_auto")
    esc_m = float(base["escala"])
    a0, a1 = area_malhas(base["projeto"], esc_m), area_malhas(auto["projeto"], esc_m)
    _, _, _, W, D, H = rh["caixa_auto"]
    esperado = {"fachada": 2 * (W + D) * H, "cobertura": W * D, "piso": W * D}
    for r, x in esperado.items():
        dif = a1.get(r, 0) - a0.get(r, 0)
        conferir(f"automático → {r}", abs(dif - x) < 1e-3 * x, f"{dif:.4f} × {x:.4f} m²")
    conferir("vidro e interno sem mudança", abs(a1.get("vidro", 0) - a0.get("vidro", 0)) < 1e-9
             and abs(a1.get("interno", 0) - a0.get("interno", 0)) < 1e-9)

    print("5. Painel = componentes de análise da 4f3 (mesmos objetos)")
    for m in ("sol_luz", "termico"):
        p, c = ler(f"painel_{m}"), ler(f"analise_{m}")
        pp, pc = p["pedido"], c["pedido"]
        for k in ("geometrias", "fixas", "nivel", "escala", "materiais", "campos", "metricas"):
            conferir(f"{m}: pedido.{k}", pp.get(k) == pc.get(k))
        conferir(f"{m}: pedido.epw (mesmo arquivo)", Path(pp.get("epw", "")).resolve() == Path(pc.get("epw", "")).resolve(),
                 f"{pp.get('epw')} × {pc.get('epw')}")
        vp, vc = p["resposta"]["valores"], c["resposta"]["valores"]
        conferir(f"{m}: mesmas métricas", sorted(vp) == sorted(vc), f"{len(vp)}")
        dif = [k for k in vp if not np.allclose(np.array(vp[k], float), np.array(vc.get(k, [np.nan]), float),
                                                rtol=1e-6, atol=1e-9, equal_nan=True)]
        conferir(f"{m}: valores iguais (rtol 1e-6)", not dif, ", ".join(f"{k} {vp[k]} × {vc.get(k)}" for k in dif))
        mp, mc = media_campo(p["resposta"]), media_campo(c["resposta"])
        conferir(f"{m}: campo igual", mp.keys() == mc.keys() and all(
            mp[k][0] == mc[k][0] and abs(mp[k][1] - mc[k][1]) <= 1e-6 * max(1, abs(mc[k][1])) for k in mp), str(mp))
        print(f"     {m}: " + ", ".join(f"{k.split('.')[1]} = " + ("—" if vp[k][0] is None else f"{vp[k][0]:.4g}")
                                          for k in sorted(vp)))
    print("\nTUDO CERTO" if ok else "\nHÁ DIFERENÇAS (veja acima)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
