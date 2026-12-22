"""Cliente C# (plugin/Arara.Cliente) contra o servidor Python real, sem Rhino.

Compila e roda o plugin/Arara.Testes, que faz o papel do Rhino com caixas
paramétricas em mm (base64 float32/int32 por rótulo, contexto em `fixas`): /metricas,
/avaliar e uma otimização com 1 principal + 2 trabalhadores (um para no meio e devolve
tarefas). Confere volume, área e compacidade contra a conta analítica.
"""
import base64
import json
import shutil
import subprocess
import threading
from pathlib import Path

import numpy as np
import pytest

from arara.servidor import protocolo as pr
from arara.servidor.rede import criar
from testes.conftest import EPWS_REAIS

RAIZ = Path(__file__).resolve().parents[1]
REFS = Path(__file__).parent / "referencias"
PROJETO = RAIZ / "plugin" / "Arara.Testes"
DLL = RAIZ / "plugin" / "bin" / "testes" / "Arara.Testes.dll"


def _tem_sdk():
    if shutil.which("dotnet") is None:
        return False
    r = subprocess.run(["dotnet", "--list-sdks"], capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() != ""


pytestmark = [pytest.mark.skipif(not _tem_sdk(), reason="sem o .NET SDK"),
              pytest.mark.skipif(not EPWS_REAIS, reason="sem EPW em dados/epw")]


@pytest.fixture(scope="module")
def programa():
    r = subprocess.run(["dotnet", "build", str(PROJETO), "-c", "Release", "-nologo", "-v", "q"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return DLL


@pytest.fixture
def servidor():
    srv = criar(porta=0)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", srv
    srv.shutdown()
    srv.server_close()


def caixa(W, D, H, vidro_sul):
    """Conta analítica da caixa sem base (a base entra na envoltória pela divergência)."""
    paredes = 2 * (W + D) * H
    vol = W * D * H
    area = paredes + 2 * W * D
    wwr = 100 * W * H / paredes if vidro_sul else 0.0
    return dict(compacidade=area / vol, volume=vol, area_envoltoria=area, wwr=wwr,
                wwr_S=100.0 if vidro_sul else 0.0)


def test_cliente_cs_contra_servidor(programa, servidor, tmp_path):
    url, srv = servidor
    rel_arq = tmp_path / "relatorio.json"
    r = subprocess.run(["dotnet", str(programa), url, str(rel_arq), str(tmp_path / "saida"),
                        str(EPWS_REAIS[0])], capture_output=True, text=True, timeout=400)
    assert r.returncode == 0, r.stdout + r.stderr
    rel = json.loads(rel_arq.read_text(encoding="utf-8"))

    # base64 float32 / int32 little-endian, igual ao do Python
    assert np.array_equal(pr.array(rel["b64_f4"], "f4", 1).ravel(),
                          np.array([0, 1.5, -2.25, 1e6, 3.14159], dtype=np.float32))
    assert np.frombuffer(base64.b64decode(rel["b64_i4"]), "<i4").tolist() == [0, 1, 2, -1, 2**31 - 1]
    assert rel["tem_compacidade"]

    # /avaliar: duas caixas em mm, contexto em fixas
    for k, (W, D, H, v) in enumerate([(6, 8, 3, False), (10, 5, 4.5, True)]):
        ref = caixa(W, D, H, v)
        for m, x in ref.items():
            assert rel["avaliar"][f"termico.{m}"][k] == pytest.approx(x, rel=1e-5, abs=1e-6), m

    # programa (4e): JSON dos componentes Lote/Programa e /avaliar com pisos com ambiente
    pg = rel["programa"]
    assert pg["lote"] == {"lote": [[-5, -10, 0], [15, -10, 0], [15, 20, 0], [-5, 20, 0]]}
    assert pg["prog"]["areas"] == {"sala": 20, "quarto": 12}
    assert pg["prog"]["adjacencias"] == [["sala", "quarto", 2], ["sala", "cozinha", 1]]
    assert pg["juntos"]["arquivo"] == "C:/x/p.json" and pg["juntos"]["lote"] == pg["lote"]["lote"]
    assert pg["juntos"]["adjacencia"] == {"parede_max": 0.3, "comprimento_min": 1}
    assert pg["resumo"].startswith("lote 600 m² (4 pontos) · 2 usos, 32 m² de meta · 2 adjacências")
    assert pg["erros"] == 8
    assert pg["necessidades"] == "C:/x/p.json" and pg["sem_necessidades"]
    from arara.modulos.programa.necessidades import programa_de
    programa_de(pg["juntos"] | {"arquivo": None})          # o servidor aceita o que o C# monta
    val = pg["valores"]
    assert val["programa.ca"][0] == pytest.approx((20 + 4 * 2.85) / 600, rel=1e-5)
    assert val["programa.taxa_ocupacao"][0] == pytest.approx(8.0, rel=1e-6)
    assert val["programa.recuo_min"][0] == pytest.approx(5.0, rel=1e-5)
    assert val["programa.altura"][0] == pytest.approx(3.0, rel=1e-5)
    assert val["programa.atendimento_programa"][0] == pytest.approx(100 * (20 + 4 * 2.85) / 32, rel=1e-5)
    assert val["programa.adjacencia"][0] == pytest.approx(100 * 2 / 3, rel=1e-6)

    # cena e análise (4f3): local do EPW = 1ª linha; métricas do componente; campos (4f3b)
    an = rel["analise"]
    loc = Path(EPWS_REAIS[0]).read_text(encoding="latin-1").splitlines()[0].split(",")
    assert an["local"]["cidade"] == loc[1].strip() and an["local"]["pais"] == loc[3].strip()
    assert [an["local"][k] for k in ("lat", "lon", "fuso", "altitude")] == pytest.approx(
        [float(x) for x in loc[6:10]])
    assert an["erros"] == 4
    from arara.servidor.servico import campos, metricas
    todas = sorted(f"sol_luz.{m}" for m in metricas()["sol_luz"])
    assert an["padrao_sol_luz"] == [m for m in todas if m not in ("sol_luz.ga", "sol_luz.medi_horas")]
    assert an["padrao_termico"] and not any(m.endswith("_local") for m in an["padrao_termico"])   # 5a4: lentas
    assert an["padrao_vazio"] == an["padrao_sol_luz"]
    assert an["curtas"] == ["sol_luz.da", "sol_luz.udi"]
    assert an["campos_sol_luz"] == list(campos()["sol_luz"]) and an["campos_programa"] == []
    assert an["pedido_campos"] == ["termico.utci_conforto"]
    vs, vt = an["valores_sol"], an["valores_ter"]
    assert set(vs) == {"sol_luz.radiacao_fachada", "sol_luz.radiacao_cobertura"}
    assert an["texto_sol"][0].startswith("sol_luz.radiacao_cobertura = ") and an["texto_sol"][0].endswith(" kWh/m²·ano")
    # Σ campo × área ÷ Σ área (feito no C#) = a métrica do servidor
    rad = an["rad"]
    assert rad["unidade"] == "kWh/m²·ano" and rad["n"] > 0
    assert rad["media_fachada"] == pytest.approx(vs["sol_luz.radiacao_fachada"][0], rel=1e-5)
    assert rad["media_cobertura"] == pytest.approx(vs["sol_luz.radiacao_cobertura"][0], rel=1e-5)
    assert rad["z_max"] == pytest.approx(3100, abs=0.5)            # mm: cobertura a 3 m + 0,1 m
    assert an["utci"]["n"] > 0
    assert an["utci"]["media"] == pytest.approx(vt["termico.utci_conforto"][0], abs=1e-3)
    assert an["utci"]["media_entorno"] == an["utci"]["media"]
    # paleta: as cores do ladybug.color.ColorRange (domínio 10–30), conferidas no Ladybug Tools
    assert an["cores"] == [[75, 107, 169], [75, 107, 169], [122, 154, 208], [219, 226, 156], [248, 234, 88],
                           [234, 40, 0], [234, 38, 0], [234, 38, 0]]
    assert an["cor_nan"] == [160, 160, 160]
    assert an["faixa_auto"] == [-1, 7] and an["faixa_dada"] == [0, 100]
    assert an["rotulos"][0] == "0" and an["rotulos"][-1] == "1500" and len(an["rotulos"]) == 11

    # modificador de cor: as 294 paletas do jifto + Ladybug; cores = GetInterpolatedColor do jifto
    pl = rel["paletas"]
    assert pl["n"] == 295 and pl["ids_unicos"] == 295 and pl["primeira"] == "Arara / Ladybug"
    assert pl["vazio_padrao"] and pl["magma"] == "Naturais / Magma" and pl["por_id"] == "Sol · vivas / Electric Light"
    assert pl["erros"] == 2 and "Analíticas / Sunlight" in pl["msg"]
    ref = json.loads((REFS / "jifto" / "amostras_jifto.json").read_text(encoding="utf-8"))["amostras"]
    assert len(ref) == 27
    for a in ref:
        assert pl["amostras"][f"{a['grupo']} / {a['nome']}"] == a["cores"], a["nome"]
    # n faixas: paleta em degraus = GenerateSteppedColors(n) do jifto; contínua = o gradiente em k/(n−1)
    fj = json.loads((REFS / "jifto" / "faixas_jifto.json").read_text(encoding="utf-8"))
    assert sum(f["degraus"] for f in fj) == 14
    for f in fj:
        ida = f"{f['grupo']} / {f['nome']}"
        for n in ("2", "4", "7", "11"):
            if f["degraus"]:
                assert pl["faixas"][ida][n] == f[n], (ida, n)
            else:
                assert pl["faixas"][ida][n][0] == f[n][0] and len(pl["faixas"][ida][n]) == int(n)
    # Sunlight em degraus (12 paradas = 11 faixas de 1/11): cor da parada de baixo; a última (#FFFFFF) só fecha
    assert pl["sol_degraus"]
    assert pl["sol"] == ["#5F7A92", "#5F7A92", "#739082", "#BFD352", "#FDFACE", "#FDFACE", "#FDFACE"]
    assert pl["sol_inv"] == ["#FDFACE", "#FDFACE", "#BFD352", "#5F7A92", "#5F7A92"]
    for inv, orig in pl["magma_inv"]:
        assert all(abs(x - y) <= 1 for x, y in zip(inv, orig))          # float32: ±1 no corte
    assert not pl["sol_continua"]["degraus"] and pl["sol_continua"]["meio"] not in pl["sol"]
    assert pl["lb5_cores"] == pl["lb5_esperado"]
    assert pl["lb5_legenda"] == ["0", "20", "40", "60", "80", "100 (sem cor)"]
    assert pl["legenda_continua"] == an["rotulos"]
    assert pl["pessoal"] == [127, 127, 127] and pl["pessoal_degraus"] == [[255, 0, 0], [0, 0, 255]]
    assert pl["assinatura_muda"] and pl["nan"] == [160, 160, 160]

    # trabalhador com genoma diferente recusou entrar
    assert rel["w3"]["estado"] == "erro"
    assert any("não tem no genoma" in x for x in rel["w3"]["log"])

    # otimização: terminou, com os três clientes gerando
    p, w1, w2 = rel["principal"], rel["w1"], rel["w2"]
    print("\nprincipal", p["gerados"], "w1", w1["gerados"], "(devolveu", w1["devolvidas"], ") w2",
          w2["gerados"])
    assert p["terminou"] == "fim" and p["estado"] == "fim", p["log"]
    assert w1["estado"] == "parado" and w1["devolvidas"] > 0
    assert w2["esperou"] and w2["estado"] == "parado"
    assert w1["gerados"] > 0 and w2["gerados"] > 0 and p["gerados"] > 0
    otim = srv.servico.otim
    res = otim.sessao.resultado()
    assert len(res.parametros) == 16 * 4 == p["ultimo"]["avaliacoes"]
    # cada projeto gerado uma vez só (cache), e nenhum perdido no /devolver
    gerados = p["gerados"] + w1["gerados"] + w2["gerados"]
    unicos = {tuple(sorted(q.items())) for q in res.parametros}
    ok = {k for k in unicos if dict(k)["largura"] <= 11.5}
    assert len(ok) <= gerados <= len(unicos)
    obj = res.objetivos
    for q, f, viol in zip(res.parametros, obj, res.violacao):
        if q["largura"] > 11.5:                  # erro de propósito do cliente → inviável
            assert viol >= 1e6
            continue
        ref = caixa(q["largura"], q["profundidade"], q["altura"], q["vidro_sul"] == "sim")
        assert f[0] == pytest.approx(ref["compacidade"], rel=1e-5)
        assert f[1] == pytest.approx(ref["volume"], rel=1e-5)
        assert (viol > 0) == (ref["wwr"] > 30 + 1e-6)
        assert q["largura"] == round(q["largura"], 2) and q["altura"] == round(q["altura"], 1)
    dados = json.loads((tmp_path / "saida" / "resultado.json").read_text(encoding="utf-8"))
    assert dados["info"]["cliente"]["genoma"][0] == {"nome": "largura", "guid": "guid-largura",
                                                     "tipo": "x"}
    assert dados["info"]["tempo_cliente_s_por_variante"] is not None

    # ---- janela de Otimização (4f2): modelo sem tela, /progresso e resultado.json
    j = rel["janela"]
    cat = {m["chave"]: m for m in j["catalogo"]}
    assert cat["sol_luz.da"]["sentido"] == "max" and cat["sol_luz.da"]["unidade"] == "%"
    assert cat["termico.compacidade"]["unidade"] == "1/m"
    assert j["problema"] == ["min termico.compacidade", "max termico.volume", "termico.wwr <= 30"]
    assert pr.problema_de(j["problema"]).restricoes == [("termico.wwr", "<=", 30.0)]
    assert j["ida_volta"]
    # do painel: sem sentido = o padrão do catálogo; comentário ignorado; restrição
    assert j["de_texto"]["objetivos"] == [{"chave": "sol_luz.da", "sentido": "max"},
                                          {"chave": "sol_luz.ase", "sentido": "min"}]
    assert j["de_texto"]["restricoes"] == [{"chave": "sol_luz.udi", "operador": ">=", "valor": 50}]
    assert any("pelo menos um objetivo" in e for e in j["erros_vazia"])
    assert any("ga é para 1 objetivo" in e for e in j["erros_ga_dois"])
    assert j["auto"] == ["ga", "nsga2", "nsga3"]
    assert j["opcoes_populacao"] == 99 and j["opcoes_nivel"] == "rapido"     # o painel manda
    assert cat["carbono_custo.carbono_total"]["unidade"] == "kgCO2e"           # 4d no catálogo
    assert json.loads(j["fatores"]) == {"arquivo": "C:/x/meus.json"} and j["sem_fatores"]
    pg = rel["progresso"]
    assert pg["estado"] == "fim" and pg["geracoes_registradas"] == 4 and len(pg["historico"]) == 4
    hv = [h["hipervolume"] for h in pg["historico"]]
    assert all(b >= a - 1e-12 for a, b in zip(hv, hv[1:]))
    assert [p_["nome"] for p_ in pg["parametros_espaco"]] == ["largura", "profundidade", "altura", "vidro_sul"]
    arq = rel["arquivo"]
    chave = lambda p_: json.dumps(p_, sort_keys=True)          # noqa: E731
    assert arq["estado"] == "arquivo" and arq["n_frente"] == len(dados["solucoes"])
    assert {chave(s["parametros"]) for s in arq["frente"]} == {chave(s["parametros"]) for s in pg["frente"]}
    for s, d in zip(arq["frente"], dados["solucoes"]):         # objetivos na ordem do problema
        assert s["objetivos"] == [d["objetivos"]["termico.compacidade"], d["objetivos"]["termico.volume"]]

    # ---- painel do Rhino (4f4): configuração da página → o mesmo pedido dos componentes da 4f3
    pn = rel["painel"]
    assert pn["ida_volta"]
    assert pn["linhas_sol"] == ["porta = 8765", "caso = x", "rho_fachada = 0.3", "tau_vidro = 0.5",
                                "rho_piso = 0.25", "rho_fachada = 0.35"]
    assert json.loads(pn["pedido_painel"]) == json.loads(pn["pedido_gh"])     # igual ao componente Sol e luz
    assert json.loads(pn["pedido_painel"])["materiais"] == {"fachada": {"rho": 0.35}, "vidro": {"tau": 0.5},
                                                           "piso": {"rho": 0.25}}
    assert pn["metricas_sol"] == ["sol_luz.da", "sol_luz.udi"]
    todas_t = sorted(f"termico.{m}" for m in metricas()["termico"] if not m.endswith("_local"))   # 5a4: lentas
    assert pn["metricas_padrao"] == todas_t                                     # nada marcado = padrão
    assert pn["paleta"] and pn["paleta_sem_faixas"] and pn["paleta_padrao"]    # = componente Cores
    assert pn["campo_nenhum"] and pn["campo_padrao"] == "radiacao"
    assert pn["estrutura"] == {"trelica": True, "forca": [0, 0, -5], "gravidade": 0, "secao": "RO88.9/4",
                               "apoio": "engastado"}
    assert pn["programa_painel"] == pn["programa_gh"]                           # = Lote → Programa → Otimizar
    assert pn["pedido_programa"]["detalhes"] == ["programa"] and "epw" not in pn["pedido_programa"]
    vp_ = pn["valores_programa"]
    assert vp_["programa.adjacencia"][0] == pytest.approx(100 * 2 / 3, rel=1e-6)
    det = pn["detalhes_programa"]["programa"][0]
    assert det["areas"] == pytest.approx({"sala": 20.0, "quarto": 4 * 2.85}, rel=1e-5)
    assert [(p_["a"], p_["b"], p_["peso"], p_["atendido"]) for p_ in det["pares"]] == [
        ("sala", "quarto", 2, True), ("sala", "cozinha", 1, False)]
    assert det["pares"][1]["distancia"] is None
    # peso dos pares atendidos ÷ peso total = a métrica
    assert 100 * sum(p_["peso"] for p_ in det["pares"] if p_["atendido"]) / sum(
        p_["peso"] for p_ in det["pares"]) == pytest.approx(vp_["programa.adjacencia"][0], rel=1e-9)
    assert pn["carbono"] == {"arquivo": "C:/x/f.json"} and pn["carbono_epw"] == str(EPWS_REAIS[0])
    # vento (5a5): aba Vento = componente Vento
    pv = json.loads(pn["pedido_vento_painel"])
    assert pv == json.loads(pn["pedido_vento_gh"])
    assert pv["vento"] == {"terreno": "campo", "setores": 8, "fracao_operavel": 0.3, "visual_direcao": 200,
                          "corte_z": 2.5, "instantaneo": True, "linhas_espessura": 0.4}
    assert pv["detalhes"] == ["vento"] and pv["campos"] == ["vento.velocidade_pedestre"] and pv["nivel"] == "rapido"
    assert pn["linhas_vento"] == ["porta = 8765", "caso = x", "terreno = campo", "setores = 8", "fracao_operavel = 0.3",
                                 "visual_direcao = 200", "corte_z = 2.5", "instantaneo = sim",
                                 "linhas_espessura = 0.4"]
    assert pn["vento_texto"] == {"terreno": "cidade", "setores": "x", "fracao_operavel": 0.25,
                                 "instantaneo": "talvez"}
    assert pn["vento_vazio"]
    # 6a/6b: opções das funções do Jifto e os validadores do servidor
    from arara.modulos.vistas.modulo import opcoes as opcoes_vistas
    from arara.nucleo.periodo import opcoes as opcoes_sol
    assert pn["jifto_sol"] == {"sol_luz": {"periodo": "12-21/03-19", "horas": [8, 18], "ceu": "limpo", "hora": 1908,
                                           "ceu_luz": "cie_encoberto", "e_horiz": 10000}}
    assert opcoes_sol(pn["jifto_sol"]["sol_luz"])["horas"] == [8.0, 18.0]
    assert pn["jifto_termico"] == {"termico": {"utci_hora": 8220}}
    assert pn["jifto_vistas"] == {"vistas": {"alvos": [[0, 30, 5], [1, 2, 3]], "distancia": 50}}
    assert opcoes_vistas(pn["jifto_vistas"]["vistas"]) == {"alvos": [[0.0, 30.0, 5.0], [1.0, 2.0, 3.0]], "distancia": 50.0}
    assert pn["jifto_vazio"]
    assert pn["hora_do_ano"] == [0, 8220, 8759, 8220, "30/02 1"]
    assert pn["importado"] == {"usos": ["a=1", "b=2"], "adjacencias": ["a, b, 3", "b, c, 2"], "parede_max": 0.5}
    assert pn["classificacao"] == ["cobertura", "cobertura", "fachada", "fachada", "fachada", "piso", "piso"]
    assert pn["etiquetas"] == {"validos": True, "invalido": False, "tipos": ["curva", "curva", "ponto", "superficie"]}
    o_ = pn["otimizacao"]
    assert o_["semente"] == 7 and o_["modo"] == "trabalhador" and o_["fora"] == ["guid-1"]
    assert o_["opcoes"][-3:] == ["semente = 7", "modo = trabalhador", "gerador = gh"]
    assert o_["opcoes_antigas"][-3:] == ["semente = 0", "modo = principal", "gerador = gh"]   # .gh antigos: como antes

    # ---- 4f5 · nativo
    nt = rel["nativo"]
    assert nt["catalogo"]["geradores"].keys() == {"predio", "trelica"}
    g = {x["nome"]: x for x in nt["genes"]}
    assert [n for n, x in g.items() if x["usar"]] == ["janela_N", "janela_S", "janela_O", "rotacao_graus", "largura"]
    assert (g["largura"]["min"], g["largura"]["max"]) == (4.0, 9.0) and g["janela_N"]["max"] == 0.8
    par = {x["nome"]: x for x in nt["parametros"]}
    assert par["rotacao_graus"] == {"nome": "rotacao_graus", "tipo": "inteiro", "minimo": -45, "maximo": 45}
    assert par["janela_N"] == {"nome": "janela_N", "tipo": "continuo", "minimo": 0.0, "maximo": 0.8, "casas": 2}
    assert nt["fixos"]["profundidade"] == 11.0 and nt["fixos"]["janela_L"] == 0.25 and "largura" not in nt["fixos"]
    assert nt["fixos"]["altura"] == 3.0 and nt["fixos"]["origem_x"] == 0.0
    pr.espaco_de(nt["parametros"])                                 # o servidor aceita as faixas
    assert nt["erros"] == 3 and nt["gh_sem_gerador"]
    pt = nt["pedido_trelica"]
    assert pt["gerador"] == "trelica" and pt["fixos"] == {"vao": 14, "carga": 8}
    ci = nt["ciclo"]
    assert ci["estado"] == "fim", ci["log"]
    assert ci["gerados"] == 0 and ci["chamadas"] == 0                 # o cliente não gerou nada
    assert ci["ultimo"]["gerador"] == "trelica" and ci["ultimo"]["avaliacoes"] == 16 * 5
    assert any("nativo" in x for x in ci["log"])
    # mesma otimização direto no Python (otimizar_problema, mesma semente)
    import arara.modulos.estrutura  # noqa: F401
    from arara.modulos.estrutura.prototipos import trelica_pratt_de
    from arara.otimizacao import otimizar_problema
    direto = otimizar_problema(pr.espaco_de(pt["parametros"]), lambda p_: trelica_pratt_de(p_, vao=14.0, carga=8.0),
                               pr.problema_de(pt["problema"]), "padrao", populacao=16, geracoes=5, semente=3)
    dn = json.loads((tmp_path / "saida_nativo" / "resultado.json").read_text(encoding="utf-8"))
    assert dn["info"]["gerador"] == "trelica"
    assert {chave(s["parametros"]) for s in dn["solucoes"]} ==         {chave(direto.parametros[i]) for i in direto.frente()}
    assert nt["ida_volta"]["gerador"] == "predio" and len(nt["ida_volta"]["nativo"]) == 3
    assert nt["antiga"] == "gh"
    assert any("trabalhador" in x for x in nt["trabalhador_nativo"])

    # ---- 4g6 · biblioteca na interface (aba Materiais e componente Construção)
    from arara.nucleo.materiais import Biblioteca
    from arara.servidor.geradores import CATALOGO, Gerador
    bib = Biblioteca.carregar()
    mt = rel["materiais"]
    assert mt["padrao_parede"] == "parede_bloco_ceramico_9"
    u_conc = bib.construcao("parede_concreto_10").transmitancia()
    assert mt["u_catalogo"] == pytest.approx(u_conc, rel=1e-12)
    assert mt["linhas"] == ["construcao_parede = parede_concreto_10", "acabamento_entorno = grama"]
    assert mt["linhas_estrutura"] == []
    assert mt["pedido_materiais"] == {"construcoes": {"parede": "parede_concreto_10"}, "entorno": {"acabamento": "grama"}}
    # o servidor usou a construção escolhida no painel: U da parede = o do catálogo; cobertura = o padrão
    assert mt["valores"]["termico.u_parede"][0] == pytest.approx(u_conc, rel=1e-5)
    assert mt["valores"]["termico.u_cobertura"][0] == pytest.approx(bib.padrao("cobertura").transmitancia(), rel=1e-5)
    assert mt["opcoes"] == {"construcoes": {"parede": "parede_concreto_10", "vidro": "vidro_simples_incolor_6"},
                            "entorno": {"acabamento": "grama"}}
    todas = next(p_ for p_ in CATALOGO["predio"]["parametros"] if p_["nome"] == "construcao_parede")["opcoes"]
    assert mt["gene_opcoes"] == ["padrao", "parede_concreto_10"] and mt["gene_todas"] == len(todas)
    assert mt["gene_parametro"] == {"nome": "construcao_parede", "tipo": "categorico",
                                    "opcoes": ["padrao", "parede_concreto_10"]}
    Gerador("predio", espaco=pr.espaco_de([mt["gene_parametro"]]))        # o servidor aceita a escolha
    assert mt["erros"] == 2
    assert mt["resumo"][0] == "Parede de concreto maciço 10 cm" and any(x.startswith("U = ") for x in mt["resumo"])
    assert mt["achar_nada"] and mt["acabamento"] == 0.25
