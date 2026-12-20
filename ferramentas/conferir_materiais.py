"""Confere a 4g6 (aba Materiais do painel) depois do plugin/grasshopper/conferir_materiais.py.

Uso:
    .venv\\Scripts\\python.exe ferramentas\\conferir_materiais.py

Lê resultados/materiais/:
  conferir_materiais_rhino.json   hash dos objetos antes × depois e as etiquetas no fim;
  cena_materiais.json, cena_tirada.json   a cena como vai ao servidor (com e sem a parede L em drywall);
  painel_termico.json, painel_carbono_custo.json   -_AraraCalcular (pedido + resposta);
e confere:
  1. a geometria não mudou (só o UserText) e as etiquetas ficaram como pedido;
  2. cada objeto com construção/acabamento próprio vira um item da malha com o id (áreas à mão);
  3. o pedido leva as escolhas do edifício todo (materiais.construcoes e o acabamento do entorno);
  4. U, α e CT da parede = média pela área das três construções (NBR 15575-4) e U da cobertura = o da
     escolhida (conta à mão com a nucleo/materiais.py);
  5. o mesmo pedido avaliado aqui dá os mesmos valores, e o UTCI muda se o chão oeste não for asfalto
     (o acabamento por objeto chega ao UTCI).
"""
import copy
import json
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(RAIZ / "motor"))
PASTA = RAIZ / "resultados" / "materiais"
ok = True


def conferir(nome, certo, detalhe=""):
    global ok
    ok &= bool(certo)
    print(f"  {'ok       ' if certo else 'DIFERENTE'} {nome}{('  (' + detalhe + ')') if detalhe else ''}")


def ler(nome):
    arq = PASTA / f"{nome}.json"
    if not arq.is_file():
        print(f"Falta {arq}: rode plugin/grasshopper/conferir_materiais.py no Rhino.")
        sys.exit(1)
    return json.loads(arq.read_text(encoding="utf-8"))


def itens(malhas, rotulo, escala, campo):
    """{valor do campo (ou None): área m²} dos itens da malha de um rótulo."""
    from arara.servidor import protocolo as pr
    x = malhas.get(rotulo)
    saida = {}
    for m in (x if isinstance(x, list) else [x] if x else []):
        v = pr.array(m["vertices"], m.get("tipo_vertices", "f4"), 3).astype(float) * escala
        f = pr.array(m["faces"], "i4", 3)
        a = 0.5 * np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1).sum()
        saida[m.get(campo)] = saida.get(m.get(campo), 0.0) + a
    return saida


def perto(d, esperado, tol=1e-3):
    return d.keys() == esperado.keys() and all(abs(d[k] - x) <= tol * max(1, x) for k, x in esperado.items())


def main():
    from arara.modulos.termico import rc
    from arara.nucleo import normas
    from arara.nucleo.materiais import Biblioteca

    rh = ler("conferir_materiais_rhino")
    e = rh["escolhas"]
    print("1. Geometria intacta e etiquetas")
    conferir(f"hash igual ({rh['n_objetos']} objetos; só o UserText muda)", rh["hash_igual"])
    conferir("parede L sem construção depois de 'Tirar'", rh["etiquetas_L"] is None, str(rh["etiquetas_L"]))
    conferir("parede O em concreto", rh["etiquetas_O"] == e["parede_O"], str(rh["etiquetas_O"]))
    conferir("chão oeste em asfalto", rh["etiqueta_chao_O"] == e["chao_O"], str(rh["etiqueta_chao_O"]))

    print("2. Um item da malha por construção/acabamento (áreas à mão)")
    cm, ct = ler("cena_materiais"), ler("cena_tirada")
    esc = float(cm["escala"])
    fa = itens(cm["projeto"], "fachada", esc, "construcao")
    conferir("fachada: L drywall 24, O concreto 24, N+S padrão 28 m²",
             perto(fa, {e["parede_L"]: 24.0, e["parede_O"]: 24.0, None: 28.0}), str(fa))
    ch = itens(cm["fixas"], "entorno", esc, "acabamento")
    conferir("entorno: oeste asfalto 450, leste sem etiqueta 702 m²", perto(ch, {e["chao_O"]: 450.0, None: 702.0}), str(ch))
    ft = itens(ct["projeto"], "fachada", esc, "construcao")
    conferir("depois de 'Tirar': L volta ao padrão", perto(ft, {e["parede_O"]: 24.0, None: 52.0}), str(ft))

    print("3. Pedido do painel")
    pt = ler("painel_termico")
    ped, val = pt["pedido"], pt["resposta"]["valores"]
    conferir("materiais = escolhas do edifício todo", ped.get("materiais") == {
        "construcoes": {"cobertura": e["cobertura"]}, "entorno": {"acabamento": e["entorno"]}}, str(ped.get("materiais")))

    print("4. Propriedades contra a conta à mão (nucleo/materiais.py)")
    bib = Biblioteca.carregar()
    par = [(bib.padrao("parede"), 28.0), (bib.construcao(e["parede_L"]), 24.0), (bib.construcao(e["parede_O"]), 24.0)]
    a = sum(x for _, x in par)
    u = sum(c.transmitancia() * x for c, x in par) / a
    alfa = sum((c.alfa_ext if c.alfa_ext is not None else rc.ALFA_PADRAO) * x for c, x in par) / a
    ctm = min(normas.ct_parede_15575(c) for c, _ in par)
    uc = bib.construcao(e["cobertura"]).transmitancia()
    for nome, x in (("u_parede", u), ("alfa_parede", alfa), ("ct_parede", ctm), ("u_cobertura", uc)):
        y = val[f"termico.{nome}"][0]
        conferir(f"{nome} = {x:.4f}", abs(y - x) <= 1e-4 * max(1, abs(x)), f"painel {y:.6f}")

    print("5. O mesmo pedido avaliado aqui; o acabamento por objeto chega ao UTCI")
    from arara.servidor.servico import Servico
    s = Servico()
    aqui = s.avaliar(copy.deepcopy(ped))["valores"]
    dif = [k for k in val if not np.allclose(np.array(val[k], float), np.array(aqui[k], float), rtol=1e-6, atol=1e-9)]
    conferir("valores iguais (rtol 1e-6)", not dif, ", ".join(dif))
    sem = copy.deepcopy(ped)
    for m in (sem["fixas"]["malhas"]["entorno"] if isinstance(sem["fixas"]["malhas"]["entorno"], list)
              else [sem["fixas"]["malhas"]["entorno"]]):
        m.pop("acabamento", None)
    u_sem = s.avaliar(sem)["valores"]["termico.utci_conforto"][0]
    u_com = val["termico.utci_conforto"][0]
    conferir("UTCI muda com o chão oeste em asfalto", abs(u_com - u_sem) > 1e-6, f"com {u_com:.4f} × sem {u_sem:.4f} %")
    pc = ler("painel_carbono_custo")
    conferir("carbono: o pedido leva as construções por objeto",
             any(isinstance(x, dict) and x.get("construcao") for x in
                 (pc["pedido"]["geometrias"][0]["malhas"].get("fachada") or [])), "")
    print("     térmico: " + ", ".join(f"{k.split('.')[1]} = {v[0]:.4g}" for k, v in sorted(val.items())))
    print("     carbono: " + ", ".join(f"{k.split('.')[1]} = {v[0]:.4g}" for k, v in sorted(pc["resposta"]["valores"].items())))
    print("\nTUDO CERTO" if ok else "\nHÁ DIFERENÇAS (veja acima)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
