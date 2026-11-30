"""Confere a definição rhino/grasshopper/conferir_cena.py (4f3: componentes de cena e análise).

Uso (depois que as análises calcularam e você apertou 'avaliar' nos DOIS Otimizar):
    .venv\\Scripts\\python.exe scripts\\conferir_cena.py

Lê
  testes/referencias/gh/variante_cena_gh.json          ('avaliar' do Otimizar cena: cena + clima + genes)
  testes/referencias/gh/variante_cena_rotulos_gh.json  ('avaliar' do Otimizar rotulos: o jeito antigo)
  resultados/cena_gh/analise_sol_luz.json e analise_termico.json  (componentes de análise)
e confere:
  1. mesmo genoma (parâmetros e valores) e mesma geometria/EPW nos dois Otimizar, mesmos valores;
  2. a geometria das análises = a do Otimizar; os valores das análises = os do 'avaliar';
  3. a sala montada com os componentes = protótipo em Python (predio_de) no nível validação,
     com as tolerâncias do testes/test_gh.py;
  4. Σ campo × área ÷ Σ área = métrica (radiação na fachada e na cobertura; UTCI).
"""
import ast
import json
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(RAIZ))
GH = RAIZ / "testes" / "referencias" / "gh"
ARQ_CENA, ARQ_ROT = GH / "variante_cena_gh.json", GH / "variante_cena_rotulos_gh.json"
ANALISE = RAIZ / "resultados" / "cena_gh"
PRACA_PY = RAIZ / "rhino" / "grasshopper" / "praca_exemplo.py"

ok = True


def conferir(nome, certo, detalhe=""):
    global ok
    ok &= bool(certo)
    print(f"  {'ok       ' if certo else 'DIFERENTE'} {nome}{('  (' + detalhe + ')') if detalhe else ''}")


def praca():
    for no in ast.parse(PRACA_PY.read_text(encoding="utf-8")).body:
        if isinstance(no, ast.Assign) and getattr(no.targets[0], "id", "") == "PRACA":
            return ast.literal_eval(no.value)
    raise RuntimeError("PRACA não encontrada em praca_exemplo.py")


def media(campo, i, rotulos=None):
    from otimiza.servidor import protocolo as pr
    v = campo["variantes"][i]
    val = pr.array(v["valores"], "f4", 1)[:, 0].astype(float)
    a = pr.array(v["areas"], "f4", 1)[:, 0].astype(float)
    rot = pr.array(v["rotulos"], "i4", 1)[:, 0]
    s = np.ones(val.size, bool) if not rotulos else np.isin(
        rot, [campo["nomes_rotulos"].index(r) for r in rotulos])
    return float((val[s] * a[s]).sum() / a[s].sum())


def _piso(v):
    """(cantos ordenados, área) do piso de uma Variante."""
    from otimiza.nucleo.cena import CODIGO
    from otimiza.nucleo.geometria import normais_e_areas
    s = v.rotulos == CODIGO["piso"]
    cantos = np.unique(v.vertices[v.faces[s].unique()].numpy().round(4), axis=0)
    return cantos, float(normais_e_areas(v.vertices, v.faces)[1][s].sum())


def _com_piso(base, outro):
    """`base` com as faces de piso trocadas pelas de `outro` (mesmos materiais por rótulo)."""
    import torch
    from otimiza.nucleo.cena import CODIGO, Variante
    sb, so = base.rotulos != CODIGO["piso"], outro.rotulos == CODIGO["piso"]
    fo = outro.faces[so]
    usados = torch.unique(fo)
    mapa = torch.full((len(outro.vertices),), -1, dtype=torch.long)
    mapa[usados] = torch.arange(len(usados)) + len(base.vertices)
    return Variante(torch.cat([base.vertices, outro.vertices[usados]]), torch.cat([base.faces[sb], mapa[fo]]),
                    torch.cat([base.rotulos[sb], outro.rotulos[so]]),
                    torch.cat([base.refletancia[sb], outro.refletancia[so]]),
                    torch.cat([base.transmitancia[sb], outro.transmitancia[so]]), base.fator_solar)


def main() -> int:
    try:
        sys.stdout.reconfigure(errors="replace")     # console sem Σ/× (cp1252) não quebra
    except AttributeError:
        pass
    faltam = [p for p in (ARQ_CENA, ARQ_ROT, ANALISE / "analise_sol_luz.json", ANALISE / "analise_termico.json")
              if not p.is_file()]
    if faltam:
        print("Não achei:\n  " + "\n  ".join(map(str, faltam)))
        print("Monte a definição (rhino/grasshopper/conferir_cena.py), espere as análises e aperte "
              "'avaliar' nos dois Otimizar.")
        return 1
    cena = json.loads(ARQ_CENA.read_text(encoding="utf-8"))
    rot = json.loads(ARQ_ROT.read_text(encoding="utf-8"))
    sol = json.loads((ANALISE / "analise_sol_luz.json").read_text(encoding="utf-8"))
    ter = json.loads((ANALISE / "analise_termico.json").read_text(encoding="utf-8"))
    g = cena["genoma"]
    print("sliders:", ", ".join(f"{k} = {v}" for k, v in g.items()))

    print("\n1. Otimizar cena (cena + clima + genes) × Otimizar rotulos (jeito antigo)")
    conferir("mesmos parâmetros do genoma (nomes, tipos, faixas)", cena.get("parametros") == rot.get("parametros")
             and len(cena.get("parametros") or []) == 5)
    conferir("mesmos valores dos sliders", cena["genoma"] == rot["genoma"])
    conferir("mesma geometria do edifício", cena["geometrias"] == rot["geometrias"])
    conferir("mesmo entorno/contexto (fixas)", cena.get("fixas") == rot.get("fixas")
             and set(cena["fixas"]["malhas"]) == {"contexto", "entorno"})
    conferir("mesmo EPW (componente Clima × 'epw =' no painel)",
             Path(cena["epw"]).resolve() == Path(rot["epw"]).resolve())
    vc, vr = cena["valores_gh"], rot["valores_gh"]
    # rtol 1e-6: o path tracing soma em float32 com atômicos na GPU (ordem varia: ~1e-7)
    conferir("mesmos valores no 'avaliar'", vc.keys() == vr.keys() and
             all(np.isclose(vc[k][0], vr[k][0], rtol=1e-6, atol=1e-6) for k in vc))

    print("\n2. Componentes de análise × 'avaliar' do Otimizar")
    for d, nome in ((sol, "Sol e luz"), (ter, "Térmico")):
        conferir(f"{nome}: mesma geometria", d["pedido"]["geometrias"] == cena["geometrias"]
                 and d["pedido"].get("fixas") == cena.get("fixas"))
        comuns = [k for k in d["resposta"]["valores"] if k in vc]
        conferir(f"{nome}: mesmos valores ({len(comuns)} métricas em comum)", comuns and all(
            np.isclose(d["resposta"]["valores"][k][0], vc[k][0], rtol=1e-6, atol=1e-6) for k in comuns))

    print("\n3. Sala dos componentes × protótipo em Python (nível validação)")
    import otimiza.modulos.sol_luz  # noqa: F401
    import otimiza.modulos.termico  # noqa: F401
    from otimiza.nucleo.cena import CenaLote
    from otimiza.nucleo.clima import ler_epw
    from otimiza.nucleo.geometria import caixa, retangulo
    from otimiza.nucleo.motor import avaliar
    from otimiza.nucleo.prototipos import predio_de
    from otimiza.servidor import protocolo as pr
    from otimiza.servidor.servico import Servico
    from testes.test_gh import CHAVES, NIVEL, TOL
    chaves = CHAVES + ["termico.utci_conforto"]
    sv = Servico()
    try:
        via = sv.avaliar(dict(sol["pedido"], metricas=chaves, nivel=NIVEL, campos=None))
    finally:
        sv.encerrar()
    p = {k: float(g[k]) for k in ("janela_N", "janela_L", "janela_S", "janela_O", "rotacao_graus")}
    proto = predio_de(p, largura=6.0, profundidade=12.0, altura=3.0,
                      contexto=[caixa(-10, 14, 0, 16, 24, 30)], entorno=[retangulo(*praca())])
    ped = sol["pedido"]
    gh = pr.variante_de(ped["geometrias"][0]["malhas"], ped.get("escala", 1.0), ped.get("materiais"),
                        (ped.get("fixas") or {}).get("malhas"))
    # O piso é um retângulo: o GH e o protótipo podem cortá-lo pela diagonal oposta, e os sensores
    # (centros dos sub-triângulos) mudam de lugar. ASE e sDA são frações da área em degraus de um
    # sensor, então comparam-se com o protótipo usando os triângulos do piso do GH.
    pg, pp = _piso(gh), _piso(proto)
    conferir("piso: mesmo retângulo (cantos e área)", np.allclose(pg[0], pp[0], atol=1e-4)
             and abs(pg[1] - pp[1]) < 1e-6 * pp[1], f"{pg[1]:.3f} m²")
    proto_piso_gh = _com_piso(proto, gh)
    clima = ler_epw(ped["epw"])
    ref, ref_p = (avaliar(CenaLote(variantes=[v], clima=clima), chaves, NIVEL) for v in (proto, proto_piso_gh))
    tol = dict(TOL, **{"termico.utci_conforto": 0.5})
    for k in chaves:
        a, b = via["valores"][k][0], float(ref[k][0])
        if k in ("sol_luz.ase", "sol_luz.sda"):
            bp = float(ref_p[k][0])
            conferir(f"{k:28s} componentes {a:9.3f}  protótipo c/ piso do GH {bp:9.3f}",
                     abs(a - bp) <= tol[k], f"protótipo com a outra diagonal: {b:.3f}")
            continue
        certo = abs(a - b) <= (tol[k] * abs(b) if k.startswith("sol_luz.radiacao") else tol[k])
        conferir(f"{k:28s} componentes {a:9.3f}  protótipo {b:9.3f}", certo)

    print("\n4. Campo por sensor: Σ campo × área ÷ Σ área = métrica")
    cs, vs = sol["resposta"]["campos"]["sol_luz.radiacao"], sol["resposta"]["valores"]
    for rotulos, k in ((["fachada", "vidro"], "sol_luz.radiacao_fachada"), (["cobertura"], "sol_luz.radiacao_cobertura")):
        m = media(cs, 0, rotulos)
        conferir(f"{k:28s} campo {m:9.3f}  métrica {vs[k][0]:9.3f}", np.isclose(m, vs[k][0], rtol=1e-5))
    cu, vt = ter["resposta"]["campos"]["termico.utci_conforto"], ter["resposta"]["valores"]
    m = media(cu, 0)
    conferir(f"{'termico.utci_conforto':28s} campo {m:9.3f}  métrica {vt['termico.utci_conforto'][0]:9.3f}",
             np.isclose(m, vt["termico.utci_conforto"][0], atol=1e-3))
    print("\nTUDO CERTO" if ok else "\nHÁ DIFERENÇAS (veja acima)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
