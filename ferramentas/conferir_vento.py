"""Confere a 5a5 (vento no painel e no Grasshopper) depois do plugin/grasshopper/conferir_vento.py.

Uso (depois que o componente Vento do Grasshopper calculou):
    .venv\\Scripts\\python.exe ferramentas\\conferir_vento.py

Lê resultados/vento/:
  conferir_vento_rhino.json  hashes antes e depois de marcar, calcular e limpar;
  painel_vento.json          -_AraraCalcular vento (aba Vento do painel);
  analise_vento.json         componente Vento com os mesmos objetos e opções;
e confere:
  1. a geometria do usuário não muda (só o UserText);
  2. pedido do painel = pedido do componente (geometria, fixas, EPW, nível, campo, vento, detalhes) e os
     valores, o campo e a rosa iguais (rtol 1e-6);
  3. o mesmo pedido avaliado direto no Python (processo novo, sem cache) dá os mesmos valores (rtol 1e-6).
"""
import json
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(RAIZ / "motor"))
sys.path.insert(0, str(RAIZ / "ferramentas"))
PASTA = RAIZ / "resultados" / "vento"
ok = True


def conferir(nome, certo, detalhe=""):
    global ok
    ok &= bool(certo)
    print(f"  {'ok       ' if certo else 'DIFERENTE'} {nome}{('  (' + detalhe + ')') if detalhe else ''}")


def ler(nome):
    arq = PASTA / f"{nome}.json"
    if not arq.is_file():
        print(f"Falta {arq}: rode plugin/grasshopper/conferir_vento.py no Rhino e espere o componente Vento.")
        sys.exit(1)
    return json.loads(arq.read_text(encoding="utf-8"))


def iguais(a: dict, b: dict) -> list[str]:
    return [k for k in a if not np.allclose(np.array(a[k], float), np.array(b.get(k, [np.nan]), float),
                                            rtol=1e-6, atol=1e-9, equal_nan=True)]


def main():
    from conferir_painel import media_campo
    rh = ler("conferir_vento_rhino")
    print("1. A geometria do usuário não muda (hash de vértices, CRC e atributos, sem o UserText)")
    for etapa, certo in rh["etapas"].items():
        conferir(etapa, certo)
    conferir("nenhum objeto diferente no fim", not rh["diferentes"], ", ".join(rh["diferentes"]))

    print("2. Aba Vento do painel = componente Vento")
    p, c = ler("painel_vento"), ler("analise_vento")
    pp, pc = p["pedido"], c["pedido"]
    for k in ("geometrias", "fixas", "nivel", "escala", "materiais", "campos", "vento", "detalhes"):
        conferir(f"pedido.{k}", pp.get(k) == pc.get(k), f"{pp.get(k)!r:.80} × {pc.get(k)!r:.80}" if k in ("vento", "detalhes", "campos", "nivel") else "")
    conferir("pedido.epw (mesmo arquivo)", Path(pp.get("epw", "")).resolve() == Path(pc.get("epw", "")).resolve())
    conferir("vento = campo, 4 direções", pp.get("vento") == {"terreno": "campo", "setores": 4}, str(pp.get("vento")))
    vp, vc = p["resposta"]["valores"], c["resposta"]["valores"]
    conferir("as 7 métricas do vento", sorted(vp) == sorted(vc) and len(vp) == 7, f"{len(vp)}")
    dif = iguais(vp, vc)
    conferir("valores iguais (rtol 1e-6)", not dif, ", ".join(f"{k} {vp[k]} × {vc.get(k)}" for k in dif))
    mp, mc = media_campo(p["resposta"]), media_campo(c["resposta"])
    conferir("campo igual", mp.keys() == mc.keys() and all(
        mp[k][0] == mc[k][0] and abs(mp[k][1] - mc[k][1]) <= 1e-6 * max(1, abs(mc[k][1])) for k in mp), str(mp))
    k_campo = next(iter(mp), None)
    if k_campo:
        conferir("média do campo = métrica", abs(mp[k_campo][1] - vp[k_campo][0]) <= 1e-5 * max(1, abs(vp[k_campo][0])),
                 f"{mp[k_campo][1]:.6g} × {vp[k_campo][0]:.6g}")
    rp, rc = (p["resposta"].get("detalhes") or {}).get("vento"), (c["resposta"].get("detalhes") or {}).get("vento")
    conferir("rosa dos ventos igual", rp is not None and rp == rc)
    print("     " + ", ".join(f"{k.split('.')[1]} = " + ("—" if vp[k][0] is None else f"{vp[k][0]:.4g}") for k in sorted(vp)))

    print("3. O mesmo pedido direto no Python (processo novo, sem cache; alguns minutos)")
    from arara.servidor.servico import Servico
    sv = Servico()
    try:
        ped = dict(pp)
        ped["metricas"] = sorted(vp)
        r = sv.avaliar(ped)
    finally:
        sv.encerrar()
    dif = iguais(vp, r["valores"])
    conferir("Python = Rhino (rtol 1e-6)", not dif, ", ".join(f"{k} {vp[k]} × {r['valores'].get(k)}" for k in dif))
    conferir("rosa Python = Rhino", (r.get("detalhes") or {}).get("vento") == rp)
    print("\nTUDO CERTO" if ok else "\nHÁ DIFERENÇAS (veja acima)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
