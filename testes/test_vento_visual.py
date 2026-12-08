"""5a6: visualização do vento (setas, linhas de corrente, cortes). Critérios em docs/decisoes/5-vento-ia.md."""
from __future__ import annotations

import math

import numpy as np
import pytest
import torch

from otimiza.modulos.vento import dominio, visual


# ---------------------------------------------------------------- sem GPU: matemática pura
def test_integrador_em_campo_uniforme_da_reta():
    d = np.array([1.0, 0.5, 0.2])
    sementes = np.array([[0.0, 0.0, 0.0], [3.0, -1.0, 2.0]])
    linhas = visual.integrar(lambda p: np.tile(d, (len(p), 1)), sementes, 0.5, 100,
                             lambda p: np.zeros(len(p), bool))
    u = d / np.linalg.norm(d)
    for s, l in zip(sementes, linhas):
        assert len(l) == 101
        esperado = s + np.arange(101)[:, None] * 0.5 * u
        assert np.abs(l - esperado).max() < 1e-6


def test_integrador_fecha_a_volta_na_rotacao_de_corpo_rigido():
    r, n = 10.0, 126
    h = 2 * math.pi * r / n                                         # ~0,5 célula; uma volta em n passos
    linhas = visual.integrar(lambda p: np.stack([-p[:, 1], p[:, 0], np.zeros(len(p))], 1),
                             np.array([[r, 0.0, 0.0]]), h, n, lambda p: np.zeros(len(p), bool))
    assert len(linhas[0]) == n + 1
    assert np.linalg.norm(linhas[0][-1] - [r, 0.0, 0.0]) < 0.01 * r


def test_integrador_para_onde_mandam_e_onde_o_vento_some():
    linhas = visual.integrar(lambda p: np.stack([np.where(p[:, 0] < 5, 1.0, 0.0), 0 * p[:, 0], 0 * p[:, 0]], 1),
                             np.array([[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]]), 0.5, 4000,
                             lambda p: p[:, 1] > 100)
    assert all(l[:, 0].max() <= 5.5 for l in linhas)              # parou ao chegar onde |u| = 0
    assert all(len(l) < 20 for l in linhas)
    linhas = visual.integrar(lambda p: np.tile([0.0, 1.0, 0.0], (len(p), 1)), np.zeros((1, 3)), 0.5, 4000,
                             lambda p: p[:, 1] > 3)
    assert linhas[0][:, 1].max() <= 3 and len(linhas[0]) == 7     # o ponto que cruza não entra


@pytest.mark.parametrize("direcao", [0.0, 45.0, 200.0, 270.0])
def test_para_mundo_desfaz_o_giro(direcao):
    p = np.random.default_rng(1).normal(size=(20, 3)) * 30
    assert np.allclose(visual.para_mundo(dominio.girar(p, direcao), direcao), p, atol=1e-12)
    # +x no túnel = para onde o vento vai (vem de `direcao`)
    vai = visual.para_mundo(np.array([[1.0, 0.0, 0.0]]), direcao)[0]
    t = math.radians(direcao)
    assert np.allclose(vai[:2], [-math.sin(t), -math.cos(t)], atol=1e-12)


def test_tubos_seis_triangulos_por_trecho_e_teto():
    l = [np.stack([np.linspace(0, 10, 21), np.zeros(21), np.ones(21)], 1)]
    v = [np.linspace(0, 1, 21)]
    tri, val = visual.tubos(l, v, 0.2, passo_pontos=1, limite=10_000)
    assert tri.shape == (6 * 20, 3, 3) and val.shape == (120,)
    assert np.allclose(np.linalg.norm(tri[:, :, 1:] - [0.0, 1.0], axis=-1), 0.2)   # no raio, em volta do eixo
    tri, _ = visual.tubos(l * 100, v * 100, 0.2, passo_pontos=1, limite=3000)
    assert len(tri) <= 3000


def test_setas_apontam_e_medem():
    tri = visual.seta(np.array([[0.0, 0.0, 0.15]]), np.array([[0.0, 1.0]]), np.array([2.0]))
    assert tri.shape == (3, 3, 3)
    pts = tri.reshape(-1, 3)
    assert np.isclose(pts[:, 1].max() - pts[:, 1].min(), 2.0)       # comprimento no sentido +y
    assert np.allclose(pts[:, 2], 0.15)
    ponta = pts[np.argmax(pts[:, 1])]
    assert np.allclose(ponta[:2], [0.0, 1.0])                       # centrada no ponto


# ---------------------------------------------------------------- GPU: túnel de verdade
cuda = pytest.mark.skipif(not torch.cuda.is_available(), reason="precisa de GPU")


@pytest.fixture(scope="module")
def predio():
    """Prédio 10 × 10 × 10 m, campo, 270°: a mesma simulação com e sem o campo 3D."""
    from otimiza.modulos.vento import modulo as mv, tunel_warp
    from otimiza.nucleo.prototipos import predio as proto
    from otimiza.nucleo.cena import CenaLote
    from otimiza.nucleo.clima import ler_epw
    from testes.referencias import PASTA

    epw = next((PASTA.parents[1] / "data" / "epw").glob("*.epw"))
    v = CenaLote([proto(10.0, 10.0, 10.0)], ler_epw(epw)).variantes[0]
    vert, faces = mv._envoltoria(v)
    t = dominio.montar_tunel(vert, faces, 270.0, "rapido", terreno="campo")
    total, trans = mv.PASSAGENS["rapido"]
    a = tunel_warp.simular_media(t, passagens=total + trans, transiente=trans)
    b = tunel_warp.simular_media(t, passagens=total + trans, transiente=trans, campo3d=True)
    return v, t, a, b


@cuda
def test_campo3d_nao_muda_as_metricas(predio):
    _, _, a, b = predio
    assert torch.equal(a["K"], b["K"]) and torch.equal(a["rho"], b["rho"])
    assert "u" not in a and b["u"].shape == (*b["rho"].shape, 3)


@cuda
def test_corte_horizontal_a_1_5_m_e_o_k(predio):
    from otimiza.modulos.vento import modulo as mv
    v, t, a, b = predio
    pontos = mv._pontos(v, t.passo)
    f = mv._no_tunel(t, pontos)
    ok = ~mv._perto_de_solido(t, f)
    k = mv._bilinear(a["K"].cpu().numpy(), f[ok])
    val = visual.valores_horizontais(t, b["u"].cpu().numpy(), 1.5, pontos[ok])
    np.testing.assert_allclose(val, k, rtol=1e-6)


@cuda
def test_linhas_nao_entram_no_predio_e_respeitam_o_teto(predio):
    v, t, _, b = predio
    caixa = visual.caixa(t, visual.vertices_projeto(v))
    linhas, _ = visual.linhas_corrente(t, b["u"].cpu().numpy(), caixa)
    assert len(linhas) == 15 * 8
    sol = t.solido.cpu().numpy()
    for l in linhas:
        c = np.rint(l).astype(int)
        assert not sol[c[:, 0], c[:, 1], c[:, 2]].any()
    fim = (caixa[1][0] - t.origem[0]) / t.passo - 0.5                # fim do prédio, em células
    assert sum(l[:, 0].max() > fim + 10 for l in linhas) >= len(linhas) // 2   # a maioria contorna e segue
    for nome in ("setas", "linhas_corrente", "corte_horizontal", "corte_vertical"):
        tri, val = visual.campo(nome, t, b, v, z_corte=1.5, instantaneo=False)
        assert 0 < len(tri) <= visual.LIMITE_TRIANGULOS and tri.shape[1:] == (3, 3) and len(val) == len(tri)
        assert np.isfinite(tri).all() and np.isfinite(val).all()


@pytest.fixture(scope="module", params=[45.0, 200.0])
def vazio(request):
    from otimiza.modulos.vento import modulo as mv, tunel_warp
    t = dominio.montar_tunel(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), request.param, "rapido",
                             terreno="campo", altura=10.0)
    total, trans = mv.PASSAGENS["rapido"]
    return t, tunel_warp.simular_media(t, passagens=total + trans, transiente=trans, campo3d=True)


def _caixa_no_meio(t):
    """Caixa fictícia de 10 m no meio do túnel vazio (depois do forçamento, antes da esponja)."""
    nx, ny, _ = t.forma
    xm = t.origem[0] + (3 * nx / 8) * t.passo
    ym = t.origem[1] + (ny / 2) * t.passo
    return np.array([xm - 5, ym - 5, 0.0]), np.array([xm + 5, ym + 5, 10.0])


@cuda
def test_corte_vertical_segue_a_lei_log(vazio):
    t, r = vazio
    z, val = visual.perfil_vertical(t, r["u"].cpu().numpy(), _caixa_no_meio(t))
    z0 = dominio.RUGOSIDADE["campo"]
    lei = np.log((z + z0) / z0) / math.log((10 + z0) / z0)
    m = (z >= 1.5) & (z <= 10.0)
    assert m.sum() >= 5
    assert np.abs(val[m] / lei[m] - 1).max() <= 0.15


@cuda
@pytest.mark.xfail(reason="o vento médio do rápido (2 passagens) desvia até ~7° de lado no túnel vazio (com 8 passagens, "
                          "2,5°); aceito pelo usuário em 2026-12-08, ver 5-vento-ia.md (5a6)", strict=False)
def test_setas_no_vazio_vao_para_onde_o_vento_vai(vazio):
    t, r = vazio
    lo, hi = _caixa_no_meio(t)
    g = np.stack(np.meshgrid(np.linspace(lo[0], hi[0], 5), np.linspace(lo[1], hi[1], 5), [0.0]), -1).reshape(-1, 3)
    pontos = visual.para_mundo(g, t.direcao)
    vetor, mod = visual.vetores_horizontais(t, r["u"].cpu().numpy(), 1.5, pontos)
    d = math.radians(t.direcao)
    vai = np.array([-math.sin(d), -math.cos(d)])
    ang = np.degrees(np.arccos(np.clip((vetor @ vai) / np.linalg.norm(vetor, axis=1), -1, 1)))
    assert ang.max() <= 2.0
    k = visual.valores_horizontais(t, r["u"].cpu().numpy(), 1.5, pontos)
    np.testing.assert_allclose(mod, k, rtol=1e-12)


# ---------------------------------------------------------------- opções e módulo
def test_opcoes_visuais_validadas():
    from otimiza.modulos.vento import rosa
    assert rosa.opcoes({"visual_direcao": 400, "corte_z": "2,5".replace(",", "."), "instantaneo": True}) == \
        {"visual_direcao": 40.0, "corte_z": 2.5, "instantaneo": True}
    for ruim in ({"visual_direcao": "norte"}, {"corte_z": 0}, {"corte_z": -1}, {"instantaneo": "talvez"}):
        with pytest.raises(ValueError):
            rosa.opcoes(ruim)


def test_setor_visual_mais_frequente_e_mais_proximo():
    from otimiza.modulos.vento import rosa
    rs = rosa.Rosa(torch.tensor([0.0, 90.0, 180.0, 270.0]), torch.zeros(4, dtype=torch.long),
                   torch.tensor([0.1, 0.2, 0.5, 0.2], dtype=torch.float64), torch.ones(4))
    assert visual.setor(rs, {}) == 2
    assert visual.setor(rs, {"visual_direcao": 80.0}) == 1
    assert visual.setor(rs, {"visual_direcao": 350.0}) == 0
    assert visual.setor(rs, {"visual_direcao": 316.0}) == 0


@cuda
def test_modulo_entrega_os_campos_visuais_em_m_s(monkeypatch):
    from otimiza.modulos.vento import modulo as mv, rosa
    from otimiza.nucleo.cache import Cache
    from otimiza.nucleo.cena import CenaLote
    from otimiza.nucleo.clima import ler_epw
    from otimiza.nucleo.prototipos import predio as proto
    from testes.referencias import PASTA

    chamadas = []

    def falso(t, passagens, transiente, campo3d=False):           # campo 3D sintético: u = (1, 0, 0)·z/10
        chamadas.append((t.direcao, campo3d))
        nx, ny, nz = t.forma
        z = ((np.arange(nz) - 0.5) * t.passo / 10.0)[None, None, :]
        u = np.zeros((nx, ny, nz, 3), np.float32)
        u[..., 0] = np.broadcast_to(z, (nx, ny, nz))
        return {"K": torch.ones(nx, ny), "rho": torch.ones(nx, ny, nz), "u": torch.as_tensor(u),
                "u_inst": torch.as_tensor(2 * u)}

    monkeypatch.setattr(mv, "simular_media", falso)
    epw = next((PASTA.parents[1] / "data" / "epw").glob("*.epw"))
    cena = CenaLote([proto(10.0, 10.0, 10.0)], ler_epw(epw), opcoes={"vento": {"terreno": "campo", "setores": 4}})
    r = mv.VENTO.campos(cena, Cache(), {"corte_horizontal", "corte_vertical"}, "rapido")
    assert chamadas == [(float(rosa.rosa(cena.clima, 4).centros[visual.setor(rosa.rosa(cena.clima, 4), {})]), True)]
    terreno, _, rs, v10 = mv.VENTO._setup(cena, "rapido")
    s = visual.setor(rs, {})
    escala = float(v10[rs.setor == s].mean())
    h = r["corte_horizontal"]
    assert h.unidade == "m/s" and len(h.valores) > 0
    np.testing.assert_allclose(h.valores.numpy(), 1.5 / 10.0 * escala, rtol=1e-6)   # |u| = z/10 a 1,5 m
    assert r["corte_vertical"].valores.max() > r["corte_vertical"].valores.min()
    # o instantâneo usa u_inst (2×) e tem cache próprio só da opção, não da simulação
    cena.opcoes["vento"]["instantaneo"] = True
    cena.opcoes["vento"]["corte_z"] = 3.0
    c = Cache()
    r2 = mv.VENTO.campos(cena, c, {"corte_horizontal"}, "rapido")
    np.testing.assert_allclose(r2["corte_horizontal"].valores.numpy(), 2 * 3.0 / 10.0 * escala, rtol=1e-5)
    assert mv.VENTO.campos_info["linhas_corrente"].unidade == "m/s"


def test_espessura_das_linhas_validada():
    from otimiza.modulos.vento import rosa
    assert rosa.opcoes({"linhas_espessura": "0.4"}) == {"linhas_espessura": 0.4}
    for ruim in ({"linhas_espessura": 0}, {"linhas_espessura": -0.1}, {"linhas_espessura": "fina"}):
        with pytest.raises(ValueError):
            rosa.opcoes(ruim)


@cuda
def test_espessura_muda_o_raio_dos_tubos(predio, monkeypatch):
    v, t, _, b = predio
    raios = []
    original = visual.tubos
    monkeypatch.setattr(visual, "tubos", lambda l, val, raio, **k: (raios.append(raio), original(l, val, raio, **k))[1])
    visual.campo("linhas_corrente", t, b, v)
    visual.campo("linhas_corrente", t, b, v, espessura=0.8)
    assert raios == [pytest.approx(0.15 * t.passo), pytest.approx(0.4)]   # padrão: 0,3 passo de diâmetro
