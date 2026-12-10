"""5a2: túnel de vento — voxelização, giro pela direção do vento, domínio, máscaras de parede,
perfil de entrada como dado e túnel vazio. A validação contra o AIJ (caso A) vem depois.

As rodadas do LBM vão para processos isolados (`lbm.rodar_isolado`): cada configuração de
contornos do XLB precisa do seu processo (ver `modulos/vento/lbm.py`).
"""
import math

import numpy as np
import pytest
import torch

from arara.modulos.vento import casos, dominio, lbm
from arara.modulos.vento.voxel import faces_envoltoria, voxelizar
from arara.nucleo.cena import CODIGO

pytestmark = pytest.mark.skipif(not torch.cuda.is_available(), reason="precisa de GPU")


def caixa(x0, y0, z0, x1, y1, z1, fundo=True, inverter=False):
    v = np.array([[x, y, z] for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)], float)
    f = [[0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4],
         [2, 6, 3], [3, 6, 7], [0, 4, 2], [2, 4, 6], [1, 3, 5], [3, 7, 5]]
    f = np.array(f if fundo else f[2:])
    return v, (f[:, ::-1] if inverter else f)


def juntar(*malhas):
    vs, fs, n = [], [], 0
    for v, f in malhas:
        vs.append(v)
        fs.append(f + n)
        n += len(v)
    return np.concatenate(vs), np.concatenate(fs)


GRADE = dict(origem=(-10, -10, 0), passo=1.0, forma=(20, 20, 15), z_chao=0.0)


@pytest.mark.parametrize("nome, malha, celulas", [
    ("caixa", caixa(-3, -2, 0, 3, 2, 8), 192),
    ("sem fundo (fechada pelo chão)", caixa(-3, -2, 0, 3, 2, 8, fundo=False), 192),
    ("normais para dentro", caixa(-3, -2, 0, 3, 2, 8, inverter=True), 192),
    ("empilhadas (face comum duplicada)", juntar(caixa(-3, -2, 0, 3, 2, 4), caixa(-3, -2, 4, 3, 2, 8)), 192),
    ("sobrepostas (união)", juntar(caixa(-3, -2, 0, 3, 2, 8), caixa(0, -2, 0, 5, 2, 6)), 192 + 120 - 72),
])
def test_voxelizacao_volumes(nome, malha, celulas):
    s = voxelizar(*malha, **GRADE)
    assert int(s.sum()) == celulas, nome
    assert s[10, 10].nonzero().flatten().tolist() == list(range(8)), nome   # coluna cheia até 8 m


def test_voxelizacao_superficie_solta_vira_casca():
    """Marquise (um plano a 5 m): só uma camada de células, nada embaixo."""
    v = np.array([[-3, -2, 5], [3, -2, 5], [3, 2, 5], [-3, 2, 5.0]])
    s = voxelizar(v, np.array([[0, 1, 2], [0, 2, 3]]), **GRADE)
    assert s[10, 10].nonzero().flatten().tolist() == [5]
    assert s[:, :, :5].sum() == 0 and s[:, :, 6:].sum() == 0
    assert 24 <= int(s.sum()) <= 40


def test_voxelizacao_caixa_girada():
    v, f = caixa(-3, -2, 0, 3, 2, 8)
    a = math.radians(30)
    giro = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    for passo in (1.0, 0.5, 0.25):
        forma = tuple(int(n / passo) for n in (20, 20, 15))
        s = voxelizar(v @ giro.T, f, (-10, -10, 0), passo, forma, z_chao=0.0)
        assert float(s.sum()) * passo ** 3 == pytest.approx(192, rel=0.03)


def test_so_a_envoltoria_entra_no_tunel():
    rot = torch.tensor([CODIGO[r] for r in ("fachada", "vidro", "cobertura", "piso", "interno",
                                             "contexto", "entorno")])
    assert faces_envoltoria(rot).tolist() == [True, True, True, False, False, True, True]


@pytest.mark.parametrize("direcao, barlavento", [(0, (0, 10)), (90, (10, 0)), (180, (0, -10)),
                                                 (270, (-10, 0)), (45, (7, 7))])
def test_giro_pela_direcao_do_vento(direcao, barlavento):
    """A face voltada para de onde o vento vem fica a barlavento (menor x no túnel)."""
    pontos = np.array([[0, 10, 0], [10, 0, 0], [0, -10, 0], [-10, 0, 0], [7, 7, 0.0]], float)
    girados = dominio.girar(pontos, direcao)
    i = [tuple(p[:2]) for p in pontos].index(barlavento)
    assert girados[:, 0].argmin() == i
    assert np.allclose(np.linalg.norm(girados[:, :2], axis=1), np.linalg.norm(pontos[:, :2], axis=1))


def test_dominio_margens_bloqueio_e_limite():
    v, f = caixa(-5, -5, 0, 5, 5, 10)
    t = dominio.montar_tunel(v, f, 270.0, "rapido")
    assert t.passo == 1.0 and t.altura == 10.0
    nx, ny, nz = t.forma
    assert nx >= 200 and ny >= 110 and nz >= 61          # 5H + 10 + 15H, 10 + 2·5H, 6H + fantasma
    assert int(t.solido[:, :, 1:].sum()) == 1000 and t.bloqueio <= dominio.BLOQUEIO_MAX
    assert int(t.solido[:, :, 0].sum()) == 100           # fantasma sob a planta
    assert float(t.z()[1]) == 0.5 and not bool(t.fluido[:, :, 0].any())
    largo = caixa(-60, -5, 0, 60, 5, 10)                 # 120 m de frente: bloqueio > 3% → cresce
    t2 = dominio.montar_tunel(*largo, 0.0, "rapido")
    assert t2.bloqueio <= dominio.BLOQUEIO_MAX + 1e-9
    assert dominio.montar_tunel(v, f, 270.0, "padrao").passo == 0.5
    with pytest.raises(ValueError, match="milhões de células"):
        dominio.montar_tunel(v, f, 270.0, "validacao", max_celulas=1_000_000)


def test_perfil_de_entrada():
    t = dominio.Tunel(2.0, (0, 0, 0), (10, 4, 30), torch.zeros((10, 4, 30), dtype=torch.bool), 20.0,
                      0.0, "cidade", "teste", 0.0)
    assert float(t.perfil(t.z_topo)) == pytest.approx(dominio.U_TOPO)
    assert t.z_topo == pytest.approx(float(t.z()[-1]))
    a = dominio.expoente("cidade")
    assert float(t.perfil(40.0) / t.perfil(10.0)) == pytest.approx(4 ** a)
    assert t.u_ref == pytest.approx(float(t.perfil(10.0)))


# ------------------------------------------------------------------ com o LBM (processos isolados)

def test_parede_da_mascara_igual_a_da_borda():
    """Canal com força em D3Q27: paredes feitas pela máscara (1 e 3 camadas de sólido) dão o mesmo
    perfil que as paredes da borda do domínio, incluindo as direções diagonais."""
    r = lbm.rodar_isolado(casos.faixa_contra_borda)
    assert len(r["assinaturas"]) == 1
    assert r["borda"].max() > 1e-4
    np.testing.assert_allclose(r["mascara1"], r["borda"], rtol=0, atol=1e-12)
    np.testing.assert_allclose(r["mascara3"], r["borda"], rtol=0, atol=1e-12)


def test_perfil_e_dado_no_mesmo_processo():
    """Dois túneis (formas, terrenos e escala do perfil diferentes) no mesmo processo: mesma
    assinatura, e a entrada segue o perfil de cada um; as bordas laterais (periódicas) têm as
    mesmas direções "faltando" que o meio."""
    r = lbm.rodar_isolado(casos.perfis_no_mesmo_processo)
    assert r["a"]["assinatura"] == r["b"]["assinatura"]
    for k in ("a", "b"):
        np.testing.assert_allclose(r[k]["entrada"], r[k]["perfil"], rtol=1e-4)
        # x = 1: o campo instantâneo da LES flutua (e no "b" o topo corre mais rápido que o perfil
        # escalado); confere a média na altura, longe do topo e do chão
        assert r[k]["x1"][2:-4].mean() == pytest.approx(r[k]["perfil"][2:-4].mean(), rel=0.05)
        for onde, (borda, meio) in r[k + "_faltas"].items():
            assert borda == meio, onde
    assert r["b"]["perfil"].max() < 0.5 * dominio.U_TOPO + 1e-6


@pytest.fixture(scope="module")
def tunel_vazio():
    return lbm.rodar_isolado(casos.tunel_vazio_estreito, 1.0)


def test_tunel_vazio_mantem_o_perfil_acima_do_pedestre(tunel_vazio):
    """Critério fixado antes de rodar: na posição do prédio (5H) a velocidade a 10 m e em H fica a
    ±10% da entrada; a massa se conserva (ρ médio ≈ 1)."""
    rel = tunel_vazio["relativo"][5]
    assert abs(rel[10.0]) <= 0.10 and abs(rel[20.0]) <= 0.10
    assert tunel_vazio["rho_medio"] == pytest.approx(1.0, abs=0.01)


def test_tunel_vazio_mantem_o_perfil_no_pedestre(tunel_vazio):
    """Mesmo critério a 1,5 m: ±20% a 5H (com o chão sem atrito; ver `docs/decisoes/5-vento-ia.md`)."""
    assert abs(tunel_vazio["relativo"][5][1.5]) <= 0.20
    assert tunel_vazio["max_u"] < 1.5 * dominio.U_TOPO          # sem picos espúrios no ar


def test_chao_deslizante_igual_a_simetria():
    """Chão deslizante (camada fantasma, reflexão especular) = metade de um canal com o dobro da
    altura, cuja linha do meio é um plano de simetria; inclui as direções diagonais do D3Q27."""
    r = lbm.rodar_isolado(casos.deslizante_contra_simetria)
    assert len(r["assinaturas"]) == 1
    assert r["deslizante"].max() > 1e-4
    np.testing.assert_allclose(r["deslizante"], r["largo_cima"], rtol=0, atol=1e-12)


def test_cubo_no_tunel():
    """Sanidade (não é validação): o cubo vira 1000 células e roda sem NaN. As velocidades perto
    do chão ainda não dizem nada (o chão liso já freia o ar ali; ver o túnel vazio)."""
    r = lbm.rodar_isolado(casos.cubo_no_tunel)
    assert r["finito"] and r["solido"] == 1000 and r["fantasma_sob_o_cubo"] == 100
    assert r["bloqueio"] <= 0.03


def test_atrito_da_lei_log_exato():
    """O atrito do chão rugoso (diferença exata) não muda ρ e tira de cada nó exatamente
    ρ·fator·|U|·U de quantidade de movimento horizontal; os nós fora da lista ficam iguais."""
    r = lbm.rodar_isolado(casos.atrito_exato)
    assert r["drho"] < 1e-6 and r["dm"] < 1e-6 and r["queda"] > 1e-4


def test_gerador_de_turbulencia():
    """Filtro digital + Lund, sem o LBM: variâncias e u'w' pedidos (±5%), média ≈ 0, variância certa
    junto ao chão (filtro cortado), correlação exp(−1) no lag T e exp(−π/4) no lag n em y."""
    r = casos.estatisticas_do_gerador()
    for medido, pedido in zip(r["var"], (4.0, 2.25, 1.0)):
        assert medido == pytest.approx(pedido, rel=0.05)
    assert r["uw"] == pytest.approx(-1.0, rel=0.05)
    assert max(abs(m) for m in r["media"]) < 0.05
    assert r["var_chao"] == pytest.approx(4.0, rel=0.05)
    assert r["corr_t"] == pytest.approx(math.exp(-1), abs=0.04)
    assert r["corr_y"] == pytest.approx(math.exp(-math.pi / 4), abs=0.03)


def test_gerador_sem_o_modo_uniforme_de_v():
    """`v_sem_media_y`: a média em y de v' é zero em cada camada e cada passo; σv, σu, σw e u'w' continuam
    os pedidos (±5%). Túnel estreito (128 células, escala 16: o modo uniforme leva ~25% da variância)."""
    from arara.modulos.vento.entrada import Gerador

    ny, nz = 128, 24
    g = Gerador(ny, nz, (2.0, 1.5, 1.0), -1.0, 20, 16.0, 4.0, 1.0, semente=5, device="cpu", v_sem_media_y=True)
    soma = torch.zeros(4, dtype=torch.float64)
    n = 0
    for k in range(8000):
        u = g.passo().double()
        assert float(u[1].mean(0).abs().max()) < 1e-5
        if k % 10 == 0:
            soma += torch.stack([u[0].square().mean(), u[1].square().mean(), u[2].square().mean(),
                                 (u[0] * u[2]).mean()])
            n += 1
    var_u, var_v, var_w, uw = (soma / n).tolist()
    assert var_v == pytest.approx(2.25, rel=0.05)
    assert var_u == pytest.approx(4.0, rel=0.05) and var_w == pytest.approx(1.0, rel=0.05)
    assert uw == pytest.approx(-1.0, rel=0.05)


def test_forca_da_turbulencia_exata():
    """A força da turbulência no plano: ρ igual e quantidade de movimento + ρ·U·u' exata; nada na
    camada fantasma nem no topo (a média de u' no tempo é zero: teste do gerador)."""
    r = lbm.rodar_isolado(casos.forca_da_entrada)
    assert r["escala"] > 1e-4
    assert r["drho"] < 1e-5 and r["dm"] < 1e-3 * r["escala"] and r["fantasma_topo"] == 0.0


def test_atrito_distribuido_exato():
    """Atrito repartido nas 3 primeiras camadas: ρ igual; cada camada perde exatamente
    ρ·c·|U_k|·U_k; a soma na coluna é ρ·u*²; a amostra e as colunas fora do ar ficam intactas."""
    r = lbm.rodar_isolado(casos.atrito_distribuido_exato)
    assert r["drho"] < 1e-6 and r["dm"] < 1e-6 and r["queda"] > 1e-5
    assert r["fora"] == 0.0 and r["amostra"] == 0.0 and r["cortes"] == 0
    assert r["coluna_total"] == pytest.approx(1.0, rel=5e-3)   # ρ varia ~1% entre as camadas


# ------------------------------------------------------------------ AIJ caso A (sem o LBM)

def test_aij_gabarito_e_pontos_no_ar():
    """O gabarito carrega (66 + 60 + 60 pontos) e, no túnel padrão do caso A (b = 10 m), todo ponto
    e seu espelho em y caem em ar: as 8 células da interpolação nem sólidas nem fantasma."""
    from arara.modulos.vento import aij
    v, f = aij.predio()
    t = dominio.montar_tunel(v, f, 270.0, "padrao", terreno="campo")
    assert int(t.solido[:, :, 1:].sum()) == 10 * 10 * 20
    pts = aij.pontos()
    assert [len(p["U"]) for p in pts.values()] == [66, 60, 60]
    for p in pts.values():
        xyz = np.stack([p["x_b"], p["y_b"], p["z_b"]], 1) * aij.B_PADRAO
        assert aij.em_ar(t, xyz).all() and aij.em_ar(t, xyz * np.array([1, -1, 1])).all()


def test_interpolacao_trilinear_exata_num_campo_linear():
    from arara.modulos.vento import aij
    forma = (12, 10, 9)
    t = dominio.Tunel(0.5, (-3.0, -2.0, 0.0), forma, torch.zeros(forma, dtype=torch.bool), 2.0, 270.0,
                      "campo", "teste", 0.0)
    x = t.x().view(-1, 1, 1).expand(forma)
    y = t.y().view(1, -1, 1).expand(forma)
    z = t.z().view(1, 1, -1).expand(forma)
    campo = torch.stack([1 + 2 * x - y + 0.5 * z, x * 0 + 3.0])
    p = np.array([[-1.3, 0.1, 1.7], [0.2, -0.9, 0.6]])
    np.testing.assert_allclose(aij.interpolar(campo, t, p)[0], 1 + 2 * p[:, 0] - p[:, 1] + 0.5 * p[:, 2], atol=1e-12)
    np.testing.assert_allclose(aij.interpolar(campo, t, p)[1], 3.0, atol=1e-12)


def test_perfil_e_turbulencia_da_entrada_medida():
    """Com `entrada_dados`, o perfil segue a tabela do AIJ (U(H)/U(topo) = 4,491/6,751) e o gerador
    pede σ e u'w' da tabela, na escala da grade."""
    from arara.modulos.vento import aij, entrada
    forma = (10, 8, 141)
    t = dominio.Tunel(1.0, (0, 0, 0), forma, torch.zeros(forma, dtype=torch.bool), 20.0, 270.0, "campo",
                      "teste", 0.0, turbulenta=True, entrada_dados=aij.entrada_medida())
    assert float(t.perfil(20.0) / t.perfil(t.z_topo)) == pytest.approx(4.491 / 6.751, rel=1e-9)
    a = entrada.alvo(t)
    k = int(np.argmin(np.abs(t.z().numpy() - 20.0)))
    esc = dominio.U_TOPO / 6.751
    assert float(a["sig"][0][k]) == pytest.approx(0.807 * esc, rel=0.02)
    assert float(a["uw"][k]) == pytest.approx(-aij.entrada_medida()["u_estrela"] ** 2 * esc ** 2, rel=1e-5)


def test_medias_so_na_caixa_dao_o_mesmo():
    """Em b/20 as médias do prédio ficam só numa caixa em volta dele (memória). Os pontos do AIJ e o eixo
    da esteira, interpolados da caixa, têm de ser iguais aos do campo todo."""
    import numpy as np
    import torch

    from arara.modulos.vento import tunel_warp

    t = tunel_warp.tunel_aij(predio=True)
    nx, ny, nz = t.forma
    campo = torch.rand((nz, ny, nx, 3), generator=torch.Generator().manual_seed(0))
    i0, i1, j0, j1, k1 = cx = tunel_warp.caixa_medias(t)
    a = tunel_warp.pos_predio(t, {"total": campo})
    b = tunel_warp.pos_predio(t, {"total": campo[:k1, j0:j1, i0:i1]}, cx)
    for k in a["pontos"]:
        assert np.array_equal(a["pontos"][k]["total"], b["pontos"][k]["total"]), k
    xa, xb = np.asarray(a["eixo_x_b"]), np.asarray(b["eixo_x_b"])
    m = (xa >= xb.min() - 1e-9) & (xa <= xb.max() + 1e-9)
    assert xb.min() < -1.5 and xb.max() > 5.9                    # frente e esteira até ~6b
    assert np.allclose(np.asarray(a["eixo_U"]["total"])[m], np.asarray(b["eixo_U"]["total"]))
