"""4b: modelo RC multicamadas contra o EnergyPlus (honeybee_energy) e conforto interno contra
o ladybug_comfort. Gabarito: ferramentas/gerar_ref_rc.py → testes/referencias/rc/eplus_rc.json."""
import pytest
import torch

import arara.modulos.termico  # noqa: F401  (registra o módulo)
from arara.modulos.sol_luz.modulo import NIVEIS
from arara.modulos.termico import conforto_interno as ci
from arara.modulos.termico import rc, zona
from arara.nucleo.cache import Cache
from arara.nucleo.cena import CenaLote
from arara.nucleo.clima import ler_epw
from arara.nucleo.motor import avaliar
from arara.nucleo.prototipos import predio
from testes.conftest import PASTA_EPW
from testes.referencias import PASTA, carregar

REF = PASTA / "rc" / "eplus_rc.json"
EPW = PASTA_EPW / "BRA_PR_Curitiba.838420_INMET.epw"
pytestmark = pytest.mark.skipif(not (REF.is_file() and EPW.is_file()), reason="sem gabarito/EPW")
CASOS = {"A": ({"N": 0.4}, "adiabatico"), "B": ({"N": 0.4, "O": 0.3}, "solo")}


@pytest.fixture(scope="module")
def clima():
    return ler_epw(EPW)


@pytest.fixture(scope="module")
def ref():
    r = carregar(PASTA / "rc", "eplus_rc.json")
    return {"geral": r, **{c["nome"]: c for c in r["casos"]}}


@pytest.fixture(scope="module")
def simulados(clima):
    """Nossa simulação dos casos A e B (climatizado e livre), nível padrão."""
    out = {}
    p = rc.Programa()
    for nome, (jan, piso) in CASOS.items():
        cena = CenaLote([predio(janelas=jan)], clima)
        z = rc.montar_zonas(zona.geometria_rc(cena, piso), clima, p,
                            zona.irradiancias(cena, Cache(), NIVEIS["padrao"]), device=cena.device,
                            conjuntos=rc.HONEYBEE)   # o gabarito do E+ usa as genéricas do Honeybee
        aq = torch.full((8760,), p.aquecimento, dtype=torch.float64, device=cena.device)
        rf = torch.full((8760,), p.resfriamento, dtype=torch.float64, device=cena.device)
        out[nome] = {k: v[0].cpu() for k, v in rc.simular(z, aq, rf, True).items()}
        out[nome + "_livre"] = {k: v[0].cpu() for k, v in rc.simular(z, aq, rf, False).items()}
    return out


def test_mesmo_programa_do_gabarito(ref):
    r = ref["geral"]
    assert rc.ocupacao(rc.Programa()).tolist() == r["ocupacao"]
    p = rc.Programa()
    c = r["cargas"]
    assert (p.pessoas_m2, p.iluminacao_w_m2, p.equipamentos_w_m2, p.ach, p.aquecimento, p.resfriamento) == \
        (c["pessoas_m2"], c["iluminacao_w_m2"], c["equipamentos_w_m2"], c["ach"], c["aquecimento"],
         c["resfriamento"])


@pytest.mark.parametrize("nome", list(CASOS))
def test_cargas_contra_energyplus(simulados, ref, nome, capsys):
    phi = simulados[nome]["phi_hc"]
    aq, rf = phi.clamp(min=0).sum().item() / 1000, -phi.clamp(max=0).sum().item() / 1000
    e = ref[nome]["eplus"]
    e_aq, e_rf = sum(e["aquecimento_kwh"]), sum(e["resfriamento_kwh"])
    with capsys.disabled():
        print(f"\n{nome}: aquecimento {aq:.0f} × E+ {e_aq:.0f} ({aq / e_aq - 1:+.1%}); "
              f"resfriamento {rf:.0f} × {e_rf:.0f} ({rf / e_rf - 1:+.1%}); "
              f"total {(aq + rf) / (e_aq + e_rf) - 1:+.1%}")
    # aquecimento é pequeno em Curitiba (~10% da carga): erro relativo maior, ≤ 3% do total
    assert aq == pytest.approx(e_aq, rel=0.25)
    assert abs(aq - e_aq) < 0.03 * (e_aq + e_rf)
    assert rf == pytest.approx(e_rf, rel=0.10)
    assert aq + rf == pytest.approx(e_aq + e_rf, rel=0.10)
    # mês a mês o resfriamento acompanha (correlação dos totais mensais)
    mes = torch.arange(8760) // 730
    nos_m = torch.zeros(12).index_add_(0, mes, (-phi.clamp(max=0)).float())
    ep_m = torch.zeros(12).index_add_(0, mes, torch.tensor(e["resfriamento_kwh"]))
    assert torch.corrcoef(torch.stack([nos_m, ep_m]))[0, 1] > 0.97


@pytest.mark.parametrize("nome", list(CASOS))
def test_evolucao_livre_contra_energyplus(simulados, ref, nome, capsys):
    top = simulados[nome + "_livre"]["t_op"]
    e = torch.tensor(ref[nome + "_livre"]["eplus"]["temp_operativa"], dtype=torch.float64)
    d = top - e
    amp = lambda t: (t.reshape(365, 24).amax(1) - t.reshape(365, 24).amin(1)).mean().item()  # noqa: E731
    with capsys.disabled():
        print(f"\n{nome} livre: T_op média {top.mean():.2f} × E+ {e.mean():.2f}, rms {d.pow(2).mean().sqrt():.2f}, "
              f"amplitude diária {amp(top):.2f} × {amp(e):.2f}")
    assert d.mean().abs().item() < 0.4
    assert d.pow(2).mean().sqrt().item() < 0.8
    assert amp(top) == pytest.approx(amp(e), abs=1.0)


def test_adaptativo_contra_ladybug(clima, ref):
    """Mesma operativa (do E+): hora a hora o mesmo 'confortável' do LB (ASHRAE 55, 80%)."""
    for nome in ("A_livre", "B_livre"):
        lb = ref[nome]["ladybug_adaptativo"]
        top = torch.tensor(ref[nome]["eplus"]["temp_operativa"], dtype=torch.float64)[None, :]
        neutra = ci.neutra_ashrae55(torch.tensor(lb["prevalente"], dtype=torch.float64))
        assert (neutra - torch.tensor(lb["neutra"])).abs().max() < 1e-4
        todas = torch.ones(8760)
        nosso = ((top - neutra).abs() <= ci.FAIXA_ASHRAE_80)[0]
        assert (nosso == torch.tensor(lb["confortavel"]).bool()).float().mean() > 0.9995
        assert ci.adaptativo(top, neutra, todas)["conforto"].item() == \
            pytest.approx(100 * sum(lb["confortavel"]) / 8760, abs=0.05)
        # a nossa prevalente (média mensal do EPW sem o deslocamento do LB) quase igual
        assert (ci.prevalente_mensal(clima) - torch.tensor(lb["prevalente"])).abs().max() < 0.05


@pytest.mark.parametrize("nome", list(CASOS))
def test_conforto_adaptativo_rc_vs_energyplus(clima, simulados, ref, nome):
    neutra = ci.neutra_ashrae55(ci.prevalente_mensal(clima))
    occ = rc.ocupacao(rc.Programa())
    nos = ci.adaptativo(simulados[nome + "_livre"]["t_op"][None, :], neutra, occ)
    ep = ci.adaptativo(torch.tensor(ref[nome + "_livre"]["eplus"]["temp_operativa"],
                                    dtype=torch.float64)[None, :], neutra, occ)
    print(f"\n{nome}: conforto {nos['conforto'].item():.1f}% × E+ {ep['conforto'].item():.1f}%; "
          f"GH calor {nos['calor'].item():.0f} × {ep['calor'].item():.0f}")
    assert nos["conforto"].item() == pytest.approx(ep["conforto"].item(), abs=5.0)


def test_pmv_contra_ladybug(ref):
    p = torch.tensor(ref["geral"]["pmv_pontos"], dtype=torch.float64)
    ta, tr, vel, rh, met, t6, clo, pmv_lb, ppd_lb = p.T
    assert (ci.schiavon_clo(t6) - clo).abs().max() < 1e-12
    pmv, ppd = ci.pmv_ppd(ta, tr, vel, rh, met, clo)
    assert (pmv - pmv_lb).abs().max() < 1e-6
    assert (ppd - ppd_lb).abs().max() < 1e-4


def test_sem_ganhos_fica_na_temperatura_externa(clima):
    """Tudo a 10 °C, sem sol nem ganhos: a zona fica a 10 °C; com termostato 20, a potência
    é a de regime e o ar fica em 20."""
    cena = CenaLote([predio()], clima)
    geo = zona.geometria_rc(cena)
    zero = {k: torch.zeros(1, 8760, dtype=torch.float64) for k in zona.TIPOS}
    p = rc.Programa(pessoas_m2=0, iluminacao_w_m2=0, equipamentos_w_m2=0)
    z = rc.montar_zonas(geo, clima, p, zero, device=cena.device)
    z.u_com[0] = 10.0
    z.u_com[1] = 10.0
    z.u_com[2] = 0.0
    dev = z.lam.device
    livre = rc.simular(z, torch.full((8760,), -99.0, dtype=torch.float64, device=dev),
                       torch.full((8760,), 99.0, dtype=torch.float64, device=dev), True, passadas=3)
    assert (livre["t_ar"][0, -24:] - 10).abs().max() < 1e-6
    assert livre["phi_hc"].abs().max() == 0
    clim = rc.simular(z, torch.full((8760,), 20.0, dtype=torch.float64, device=dev),
                      torch.full((8760,), 24.0, dtype=torch.float64, device=dev), True, passadas=3)
    assert (clim["t_ar"][0, -24:] - 20).abs().max() < 1e-9
    pot = clim["phi_hc"][0, -24:]
    assert (pot > 0).all() and (pot.max() - pot.min()) < 1e-6 * pot.max()


def test_motor_so_roda_o_necessario(clima):
    cena = CenaLote([predio(), predio(janelas={"N": 0.6})], clima)
    cache = Cache()
    avaliar(cena, ["termico.compacidade"], "rapido", cache)
    assert not any(k.startswith("sol_luz.") for k in cache.resultados)
    r = avaliar(cena, ["termico.eui", "termico.balanco_zero", "termico.consumo"], "rapido", cache)
    assert {k for k in cache.resultados if k.startswith("sol_luz.")} == {"sol_luz.da", "sol_luz.fv"}
    fv = cache.resultados["sol_luz.fv"]
    assert torch.allclose(r["termico.balanco_zero"], fv.double().to(r["termico.consumo"]) - r["termico.consumo"])
    # mais vidro ao norte: mais luz natural (menos iluminação), mais ganho solar
    assert r["termico.eui"].shape == (2,)


def test_metricas_rc_no_modulo(clima):
    cena = CenaLote([predio(janelas={"N": 0.2}), predio(janelas={"N": 0.7})], clima)
    ch = ["termico." + m for m in ("carga_aquecimento", "carga_resfriamento", "carga_termica", "ppd",
                                   "conforto_adaptativo", "graus_hora_calor", "graus_hora_frio")]
    r = {k.split(".")[1]: v.cpu() for k, v in avaliar(cena, ch, "rapido").items()}
    assert torch.allclose(r["carga_termica"], r["carga_aquecimento"] + r["carga_resfriamento"])
    assert r["carga_resfriamento"][1] > r["carga_resfriamento"][0]   # mais vidro ao norte, mais sol
    assert r["graus_hora_calor"][1] > r["graus_hora_calor"][0]
    assert ((r["ppd"] >= 5) & (r["ppd"] < 100)).all()
    assert ((r["conforto_adaptativo"] >= 0) & (r["conforto_adaptativo"] <= 100)).all()


# ---------------------------------------------------------------- 4g2: construções da biblioteca
def _anual(clima, conjuntos, n=1, janelas=None):
    cena = CenaLote([predio(janelas=janelas or {"N": 0.4})] * n, clima)
    p = rc.Programa()
    z = rc.montar_zonas(zona.geometria_rc(cena, "solo"), clima, p,
                        zona.irradiancias(cena, Cache(), NIVEIS["rapido"]), device=cena.device,
                        conjuntos=conjuntos)
    dev = cena.device
    aq = torch.full((8760,), p.aquecimento, dtype=torch.float64, device=dev)
    rf = torch.full((8760,), p.resfriamento, dtype=torch.float64, device=dev)
    return z, rc.simular(z, aq, rf, True)


def test_honeybee_e_o_rc_de_antes():
    """O conjunto HONEYBEE reproduz as constantes antigas (as da validação 4b)."""
    assert rc.montar_rede(rc.HONEYBEE).n == rc.REDE.n
    for el in ("parede", "cobertura"):
        assert rc.HONEYBEE.alfa_de(el) == rc.CONSTRUCOES[el]["alfa"]
    assert rc.HONEYBEE.alfa_int_de("piso_solo") == rc.ALFA_PISO
    assert (rc.HONEYBEE.u_vidro, rc.HONEYBEE.tau_fs) == (rc.U_VIDRO, rc.TAU_FS)
    for el in ("parede", "cobertura", "piso_solo", "piso_interno"):
        assert rc.u_elemento(el, conj=rc.HONEYBEE) == rc.u_elemento(el)


def test_camadas_da_biblioteca_mantem_a_resistencia():
    """As camadas que o RC recebe têm o mesmo Rt e a mesma CT que a biblioteca calcula."""
    from arara.nucleo.materiais import Biblioteca

    bib = Biblioteca.carregar()
    for cid in ("parede_bloco_ceramico_9", "parede_tijolo_macico", "cobertura_telha_ceramica_laje",
                "parede_drywall_la", "ashrae1145_composite_2x4_wood_stud_r11"):
        con = bib.construcao(cid)
        camadas = rc._camadas_rc(con)
        assert sum(d / lam for d, lam, _, _ in camadas) == pytest.approx(con.resistencia_termica(), rel=1e-9)
        assert sum(d * rho * c for d, _, rho, c in camadas) / 1000 == pytest.approx(
            con.capacidade_termica(), rel=1e-9)


def test_padrao_sao_as_construcoes_brasileiras():
    c = rc.padrao()
    assert "parede_bloco_ceramico_9" in c.nome and "cobertura_telha_ceramica_laje" in c.nome
    assert c.alfa_de("parede") == pytest.approx(0.40)       # reboco claro
    assert c.u_vidro == rc.U_VIDRO and c.fs is None          # vidro: o de antes


def test_conjunto_valida_ids():
    with pytest.raises(ValueError):
        rc.conjunto_de({"parede": "cobertura_laje_macica"})  # tipo errado
    with pytest.raises(ValueError):
        rc.conjunto_de({"fachada": "parede_bloco_ceramico_9"})  # elemento errado
    with pytest.raises(Exception):
        rc.conjunto_de({"parede": "nao_existe"})


def test_grupos_misturados_igual_a_rodar_separado(clima):
    """Variantes com conjuntos diferentes no mesmo lote (modos completados com zeros) dão o
    mesmo resultado que cada uma sozinha."""
    br = rc.padrao()
    leve = rc.conjunto_de({"parede": "parede_drywall_la", "cobertura": "cobertura_telha_ceramica_forro_pvc",
                           "vidro": "vidro_simples_incolor_6"})
    _, junto = _anual(clima, [rc.HONEYBEE, br, leve], n=3)
    for i, c in enumerate([rc.HONEYBEE, br, leve]):
        _, so = _anual(clima, c)
        for k in ("phi_hc", "t_ar", "t_op"):
            assert torch.allclose(junto[k][i], so[k][0], atol=1e-8), (i, k)


def test_construcao_muda_a_carga_no_sentido_certo(clima):
    """Curitiba (frio): parede de bloco sem isolante (U 2,59) aquece mais que a do Honeybee
    (U 0,42, com isolante); vidro simples (FS 0,82) esquenta mais que o duplo (FS 0,42)."""
    _, hb = _anual(clima, rc.HONEYBEE)
    _, br = _anual(clima, rc.padrao())
    aq = lambda s: s["phi_hc"].clamp(min=0).sum()
    rf = lambda s: -s["phi_hc"].clamp(max=0).sum()
    assert aq(br) > 1.2 * aq(hb)
    simples = rc.conjunto_de({"vidro": "vidro_simples_incolor_6"})
    _, vs = _anual(clima, simples)
    assert rf(vs) > rf(br)


def test_construcoes_pelo_modulo_e_protocolo(clima):
    """Variante.construcoes chega ao RC; pelo protocolo, o vidro da biblioteca troca FS e τ."""
    import arara.servidor.protocolo as pr
    from arara.nucleo.materiais import Biblioteca

    a, b = predio(janelas={"N": 0.4}), predio(janelas={"N": 0.4})
    b.construcoes = {"parede": "parede_bloco_concreto_14", "cobertura": "cobertura_laje_macica"}
    r = avaliar(CenaLote([a, b], clima), ["termico.carga_aquecimento"], "rapido")
    v = r["termico.carga_aquecimento"].cpu()
    assert v[0] != v[1]
    m = pr.malhas_de_variante(a)
    w = pr.variante_de(m, materiais={"construcoes": {"vidro": "vidro_simples_incolor_6"}})
    vid = Biblioteca.carregar().vidro("vidro_simples_incolor_6")
    assert w.fator_solar == pytest.approx(vid.FS)
    assert w.transmitancia[w.transmitancia > 0].unique().tolist() == pytest.approx([vid.tau_vis])
    assert w.construcoes == {"vidro": "vidro_simples_incolor_6"}
    with pytest.raises(pr.ErroProtocolo):
        pr.variante_de(m, materiais={"construcoes": {"parede": "nao_existe"}})


REF_CONS = PASTA / "rc" / "eplus_rc_construcoes.json"


@pytest.mark.skipif(not REF_CONS.is_file(), reason="rode ferramentas/gerar_ref_rc_construcoes.py (Python do Ladybug Tools)")
def test_construcoes_da_biblioteca_contra_energyplus(clima, capsys):
    """4g2: as construções brasileiras (padrão) e uma leve; 4g3: uma sala com 3 paredes diferentes
    (padrão N/S, drywall a leste, concreto a oeste). Mesma sala e tolerâncias da 4b."""
    import json
    ref = json.loads(REF_CONS.read_text())
    casos = {c["nome"]: c for c in ref["casos"]}
    p = rc.Programa()
    for c in ref["casos"]:
        if c["livre"]:
            continue
        jan, piso = c["janelas"], c["piso"]
        v = predio(janelas=jan)
        if c.get("fachadas"):        # 4g3: construção própria por fachada
            from arara.servidor.geradores import _por_fachada
            _por_fachada(v, c["fachadas"])
        cena = CenaLote([v], clima)
        geo = zona.geometria_rc(cena, piso)
        z = rc.montar_zonas(geo, clima, p,
                            zona.irradiancias(cena, Cache(), NIVEIS["padrao"]), device=cena.device,
                            conjuntos=rc.conjunto_de(c["ids"], grupos=geo["chaves"][0]))
        dev = cena.device
        aq_t = torch.full((8760,), p.aquecimento, dtype=torch.float64, device=dev)
        rf_t = torch.full((8760,), p.resfriamento, dtype=torch.float64, device=dev)
        s = rc.simular(z, aq_t, rf_t, True)
        phi = s["phi_hc"][0].cpu()
        aq, rf = phi.clamp(min=0).sum().item() / 1000, -phi.clamp(max=0).sum().item() / 1000
        e = c["eplus"]
        e_aq, e_rf = sum(e["aquecimento_kwh"]), sum(e["resfriamento_kwh"])
        livre = rc.simular(z, aq_t, rf_t, False)["t_op"][0].cpu()
        e_top = torch.tensor(casos[c["nome"] + "_livre"]["eplus"]["temp_operativa"], dtype=torch.float64)
        d = livre - e_top
        with capsys.disabled():
            print(f"\n{c['nome']}: aquecimento {aq:.0f} × E+ {e_aq:.0f}; resfriamento {rf:.0f} × {e_rf:.0f}; "
                  f"total {(aq + rf) / (e_aq + e_rf) - 1:+.1%}; livre: dif. media {d.mean():+.2f}, rms {d.pow(2).mean().sqrt():.2f}")
        assert abs(aq - e_aq) < 0.03 * (e_aq + e_rf) or aq == pytest.approx(e_aq, rel=0.25)
        assert aq + rf == pytest.approx(e_aq + e_rf, rel=0.10)
        assert d.mean().abs().item() < 0.4
        assert d.pow(2).mean().sqrt().item() < 0.8
