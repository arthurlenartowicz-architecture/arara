"""4f5 · Parâmetros nativos: o servidor gera a geometria (sem o Grasshopper) e avalia.

Validação:
- nativo = `otimizar_problema` direto, mesma semente (mesmos projetos e mesmos F);
- POST /gerar = protótipo (`predio_de`, `trelica_pratt_de`) nas unidades do modelo;
- mesmo genoma → mesma geometria nos dois modos: o gerador nativo contra a sala exportada
  pelo Grasshopper (testes/referencias/gh/variante_sala_gh.json, a mesma do test_gh.py).
"""
import json
import time
import urllib.request
from pathlib import Path

import numpy as np
import pytest
import torch

from arara.modulos.estrutura.prototipos import TUBOS, trelica_pratt_de
from arara.nucleo.cena import CODIGO, ROTULOS
from arara.nucleo.geometria import caixa
from arara.nucleo.parametros import Categorico, Continuo, Espaco, Inteiro
from arara.nucleo.prototipos import predio_de
from arara.servidor import protocolo as pr
from arara.servidor.geradores import CATALOGO, Gerador
from arara.servidor.servico import Config, Servico, esperar
from testes.conftest import EPWS_REAIS
from testes.test_servidor import ESPACO_TRELICA, PROBLEMA_TRELICA, _post, servidor  # noqa: F401

REF_GH = Path(__file__).parent / "referencias" / "gh" / "variante_sala_gh.json"
TORRE = caixa(-10, 14, 0, 16, 24, 30)
SALA = [dict(nome=f"janela_{f}", tipo="continuo", minimo=0.0, maximo=0.8, casas=2) for f in "NLSO"] \
    + [dict(nome="rotacao_graus", tipo="inteiro", minimo=-45, maximo=45)]


def _rodar(otim, limite_s=600):
    """Espera a otimização nativa acabar (a avaliação de cada geração encadeia a próxima)."""
    t0 = time.perf_counter()
    while otim.estado in ("gerando", "avaliando"):
        assert otim.tarefas()["tarefas"] == []          # nenhum cliente gera no modo nativo
        esperar(otim)
        time.sleep(0.005)
        assert time.perf_counter() - t0 < limite_s
    assert otim.estado == "fim", otim.erro


def _em(m, fator):
    """Malhas por rótulo (de malhas_de_variante) com os vértices × fator, em float32 base64."""
    return {r: {"vertices": pr.para_b64(pr.array(d["vertices"], "f8", 3) * fator, "f4"),
                "faces": d["faces"]} for r, d in m.items()}


# ---------------------------------------------------------------- catálogo e erros
def test_catalogo_e_erros():
    assert set(CATALOGO) == {"predio", "trelica"}
    for g in CATALOGO.values():                       # o genoma padrão existe no catálogo
        nomes = [p["nome"] for p in g["parametros"]]
        assert set(g["genoma_padrao"]) <= set(nomes)
        pr.espaco_de([p for p in g["parametros"]])    # as faixas formam um Espaco válido
    with pytest.raises(pr.ErroProtocolo, match="gerador desconhecido"):
        Gerador("casa")
    with pytest.raises(pr.ErroProtocolo, match="não tem o parâmetro"):
        Gerador("predio", {"janela_X": 0.3})
    with pytest.raises(pr.ErroProtocolo, match="não tem o parâmetro"):
        Gerador("trelica", espaco=Espaco([Continuo("largura", 1, 2)]))
    with pytest.raises(pr.ErroProtocolo, match="opções"):
        Gerador("trelica", {"secao": "RO1/1"})
    with pytest.raises(pr.ErroProtocolo, match="aceita"):
        Gerador("trelica", fixas={"contexto": []})
    # padrões do prédio = sala de exemplo do GH
    v = Gerador("predio")({})
    ref = predio_de({"janela_N": 0.4}, largura=6.0, profundidade=12.0, altura=3.0)
    assert torch.equal(v.vertices, ref.vertices) and torch.equal(v.rotulos, ref.rotulos)


# ---------------------------------------------------------------- nativo = otimizar_problema
@pytest.mark.parametrize("problema,alg", [
    (PROBLEMA_TRELICA, "nsga2"),
    (["estrutura.massa", "estrutura.utilizacao <= 100"], "ga")])
def test_nativo_igual_otimizar_problema_trelica(tmp_path, problema, alg):
    import arara.modulos.estrutura  # noqa: F401
    from arara.otimizacao import otimizar_problema
    esp = Espaco([Continuo("altura", 0.6, 3.0, 2), Inteiro("n_paineis", 4, 10),
                  Categorico("secao", tuple(TUBOS))])
    pb = pr.problema_de(problema)
    direto = otimizar_problema(esp, lambda p: trelica_pratt_de(p, vao=14.0, carga=8.0), pb, "padrao",
                               populacao=16, geracoes=5, semente=3)
    sv = Servico()
    sv.iniciar(dict(gerador="trelica", fixos={"vao": 14, "carga": 8}, parametros=ESPACO_TRELICA,
                    problema=problema, nivel="padrao", populacao=16, geracoes=5, semente=3,
                    saida=str(tmp_path)))
    otim = sv.otim
    assert otim.sessao.nome_alg == alg and otim.estado_dict()["gerador"] == "trelica"
    _rodar(otim)
    via = otim.sessao.resultado()
    assert via.parametros == direto.parametros
    assert np.allclose(via.F, direto.F, rtol=1e-9)
    assert np.array_equal(via.violacao > 0, direto.violacao > 0)
    dados = json.loads((tmp_path / "resultado.json").read_text(encoding="utf-8"))
    assert dados["solucoes"][0]["geometria"]["tipo"] == "barras"
    assert dados["info"]["gerador"] == "trelica" and dados["info"]["fixos"] == {"vao": 14, "carga": 8}
    # cache: cada projeto distinto foi gerado uma vez só
    distintos = {tuple(sorted((k, str(v)) for k, v in p.items())) for p in via.parametros}
    assert dados["info"]["variantes_geradas"] == len(distintos)
    sv.encerrar()


@pytest.mark.skipif(not EPWS_REAIS, reason="sem EPW em dados/epw")
def test_nativo_igual_otimizar_problema_predio(tmp_path):
    """Sala com a torre em 'fixas' (em mm), métricas determinísticas do sol_luz (motor A)."""
    import arara.modulos.sol_luz  # noqa: F401
    from arara.nucleo.clima import ler_epw
    from arara.otimizacao import otimizar_problema
    problema = ["max sol_luz.radiacao_cobertura", "sol_luz.ase", "sol_luz.radiacao_fachada <= 900"]
    esp = pr.espaco_de(SALA)
    pb = pr.problema_de(problema)
    clima = ler_epw(EPWS_REAIS[0])
    direto = otimizar_problema(esp, lambda p: predio_de(p, profundidade=11.0, contexto=[TORRE]), pb,
                               "rapido", clima, populacao=12, geracoes=3, semente=5)
    ctx = pr.malhas_de_variante(predio_de({}, contexto=[TORRE]))["contexto"]
    sv = Servico()
    sv.iniciar(dict(gerador="predio", fixos={"profundidade": 11, "janela_N": 0.1}, parametros=SALA,
                    problema=problema, nivel="rapido", populacao=12, geracoes=3, semente=5,
                    epw=str(EPWS_REAIS[0]), escala=0.001, fixas={"malhas": _em({"contexto": ctx}, 1000)},
                    saida=str(tmp_path)))
    _rodar(sv.otim)
    via = sv.otim.sessao.resultado()
    assert via.parametros == direto.parametros
    assert np.allclose(via.F, direto.F, rtol=1e-6)
    # o resultado.json leva o prédio sem a torre (como no modo GH)
    dados = json.loads((tmp_path / "resultado.json").read_text(encoding="utf-8"))
    rot = dados["solucoes"][0]["geometria"]["rotulos"]
    assert CODIGO["contexto"] not in rot and CODIGO["vidro"] in rot
    sv.encerrar()


def test_fim_so_depois_de_gravar_o_resultado(tmp_path, monkeypatch):
    """O estado só vira "fim" com o resultado.json já gravado: quem espera o "fim" sem a trava acha o arquivo."""
    import arara.modulos.estrutura  # noqa: F401
    from arara.servidor.servico import Otimizacao
    original, vistos = Otimizacao._exportar, []

    def espiao(self):
        vistos.append(self.estado)
        original(self)
    monkeypatch.setattr(Otimizacao, "_exportar", espiao)
    sv = Servico()
    sv.iniciar(dict(gerador="trelica", parametros=ESPACO_TRELICA, problema=["estrutura.massa"],
                    populacao=8, geracoes=1, semente=0, saida=str(tmp_path)))
    _rodar(sv.otim)
    sv.encerrar()
    assert vistos and "fim" not in vistos and (tmp_path / "resultado.json").exists()


def test_erro_de_geracao_vira_inviavel(tmp_path):
    """Variante que o gerador não consegue montar (treliça com 1 painel) = inviável, sem parar."""
    import arara.modulos.estrutura  # noqa: F401
    sv = Servico()
    sv.iniciar(dict(gerador="trelica", parametros=[dict(nome="n_paineis", tipo="inteiro", minimo=0,
                                                         maximo=9)],
                    problema=["estrutura.massa"], populacao=8, geracoes=1, semente=0,
                    saida=str(tmp_path)))
    _rodar(sv.otim)
    r = sv.otim.sessao.resultado()
    ruins = [p["n_paineis"] for p, v in zip(r.parametros, r.violacao) if v >= 1e6]
    assert ruins and set(ruins) <= {0, 1} and sv.otim.erro
    sv.encerrar()


# ---------------------------------------------------------------- /gerar e /geradores
def test_gerar_igual_prototipo(servidor):  # noqa: F811
    url, _ = servidor
    with urllib.request.urlopen(url + "/geradores") as r:
        cat = json.loads(r.read())
    assert cat["geradores"]["predio"]["genoma_padrao"][0] == "janela_N"
    p = {"janela_S": 0.35, "rotacao_graus": 12, "origem_x": 3.0}
    r = _post(url, "/gerar", dict(gerador="predio", fixos={"altura": 3.5}, parametros=[p, {}],
                                  escala=0.001))
    assert len(r["geometrias"]) == 2
    v = pr.variante_de(r["geometrias"][0]["malhas"], escala=0.001)   # volta para metros
    ref = predio_de({"janela_N": 0.4, "janela_S": 0.35, "rotacao_graus": 12}, largura=6.0, profundidade=12.0,
                    altura=3.5, origem=(3.0, 0.0))
    for rot in ROTULOS:
        a, b = v.rotulos == CODIGO[rot], ref.rotulos == CODIGO[rot]
        assert a.sum() == b.sum(), rot
    assert torch.allclose(v.vertices.double().sort(0).values, ref.vertices.double().sort(0).values,
                          atol=1e-9)
    t = _post(url, "/gerar", dict(gerador="trelica", parametros={"n_paineis": 8, "secao": "RO60.3/3.2"},
                                  escala=0.01))["geometrias"][0]["estrutura"]
    assert t["secao"] == "RO60.3/3.2"
    s = pr.estrutura_de(t, escala=0.01)
    ref = trelica_pratt_de({"n_paineis": 8, "secao": "RO60.3/3.2"})
    assert torch.allclose(s.nos.double(), ref.nos.double(), atol=1e-9)
    assert torch.equal(s.barras, ref.barras)
    with pytest.raises(urllib.error.HTTPError):
        _post(url, "/gerar", dict(gerador="predio", parametros=[{"vao": 3}]))


# ---------------------------------------------------------------- mesmo genoma, mesma geometria
@pytest.mark.skipif(not REF_GH.is_file(), reason="rode 'avaliar' no otimizar.gh (caso = sala_gh)")
def test_mesmo_genoma_mesma_geometria_que_o_gh():
    """A sala que o Grasshopper exportou (Breps da sala_exemplo.py malhados pelo Otimizar) e o
    gerador nativo com o mesmo genoma e o mesmo contexto ('fixas' do GH): áreas e normais por
    rótulo iguais (a triangulação é outra: parede com furo × faixas)."""
    d = json.loads(REF_GH.read_text(encoding="utf-8"))
    nomes = [p["nome"] for p in SALA]
    cfg = Config(dict(gerador="predio", parametros=SALA, escala=d["escala"], fixas=d["fixas"],
                      materiais=d.get("materiais")), Servico.__new__(Servico))
    nativo = cfg.gerador({k: d["genoma"][k] for k in nomes})
    gh = pr.variante_de(d["geometrias"][0]["malhas"], d["escala"], d.get("materiais"),
                        fixas={r: x for r, x in d["fixas"]["malhas"].items()})

    def area_normal(v, r):
        f = v.faces[v.rotulos == CODIGO[r]]
        p = v.vertices.double()
        c = torch.linalg.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]) / 2
        return float(c.norm(dim=1).sum()), c.sum(0)

    print("\ngenoma", {k: d["genoma"][k] for k in nomes})
    for r in ROTULOS:
        (a1, n1), (a2, n2) = area_normal(gh, r), area_normal(nativo, r)
        print(f"{r:10s} área GH {a1:9.3f}  nativo {a2:9.3f}")
        assert a2 == pytest.approx(a1, rel=1e-4, abs=1e-6), r
        assert torch.allclose(n1, n2, atol=1e-3), f"normais de {r}"
    assert nativo.transmitancia.max() == pytest.approx(gh.transmitancia.max())
    assert nativo.fator_solar == pytest.approx(gh.fator_solar)
