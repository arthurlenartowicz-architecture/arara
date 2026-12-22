"""5a2, opção B, marco 1: o núcleo LBM próprio em Warp (`modulos/vento/nucleo.py`).

Critérios fixados em `docs/decisoes/5-vento-ia.md` antes de rodar. Ghia e Poiseuille usam as mesmas
tolerâncias do XLB (`test_vento_lbm.py`); os contornos novos (tensão imposta, chão deslizante, entrada
e saída) são conferidos contra soluções analíticas e contra o balanço exato de quantidade de movimento.
"""
import numpy as np
import pytest

from arara.modulos.vento import casos
from arara.modulos.vento.nucleo import Contornos, Simulacao
from testes.conftest import precisa_gpu
from testes.referencias import PASTA, carregar
from testes.test_vento_lbm import CRITERIOS


def _nu(tau: float) -> float:
    return (tau - 0.5) / 3.0


def _canal(chao: str, topo: str, g: float, nz: int = 33,
           passos: int = 60_000, tau: float = 0.8, solido_topo: bool = False) -> np.ndarray:
    """Canal periódico em x e y puxado por g no x. Devolve u_x(k) numa coluna (k = camada)."""
    forma = (4, 1, nz)
    solido = None
    if solido_topo:
        solido = np.zeros(forma, dtype=bool)
        solido[:, :, -1] = True
    sim = Simulacao(forma, _nu(tau), solido=solido, contornos=Contornos(chao=chao, topo=topo),
                    cs=0.0, forca=(g, 0.0, 0.0))
    sim.iniciar()
    sim.avancar(passos)
    return sim.velocidade()[0, 2, 0, :].astype(np.float64)


def _parabola(u: np.ndarray, miolo: slice):
    k = np.arange(len(u), dtype=np.float64)
    c = np.polyfit(k[miolo], u[miolo], 2)
    rms = np.sqrt(((np.polyval(c, k[miolo]) - u[miolo]) ** 2).mean()) / u.max()
    return float(-2 * c[0]), float(rms)


@precisa_gpu
def test_repouso_fica_em_repouso():
    sim = Simulacao((8, 4, 8), 0.05, contornos=Contornos(), cs=0.10)
    sim.iniciar()
    sim.avancar(100)
    assert np.abs(sim.velocidade()).max() < 1e-7
    assert np.abs(sim.densidade()[:, :, 1:] - 1).max() < 1e-6


@precisa_gpu
def test_poiseuille_viscosidade():
    g, tau = 1e-6, 0.8
    u = _canal("parede", "parede", g, tau=tau)
    curv, rms = _parabola(u, slice(5, 30))
    assert curv == pytest.approx(g / _nu(tau), rel=0.015)
    assert rms < 1e-3


@precisa_gpu
def test_wale_repouso_e_cisalhamento_puro():
    """WALE (Nicoud & Ducros 1999): ν_t = 0 em repouso e em cisalhamento puro (o tensor Sd some). Logo o
    Poiseuille com WALE dá a viscosidade molecular, com a mesma tolerância do teste sem modelo."""
    sim = Simulacao((8, 4, 8), 0.05, contornos=Contornos(), cs=0.10, sgs="wale")
    sim.iniciar()
    sim.avancar(100)
    assert np.abs(sim.velocidade()).max() < 1e-7
    g, tau = 1e-6, 0.8
    sim = Simulacao((4, 1, 33), _nu(tau), contornos=Contornos(chao="parede", topo="parede"), cs=0.10,
                    forca=(g, 0.0, 0.0), sgs="wale")
    sim.iniciar()
    sim.avancar(60_000)
    curv, rms = _parabola(sim.velocidade()[0, 2, 0, :].astype(np.float64), slice(5, 30))
    assert curv == pytest.approx(g / _nu(tau), rel=0.015)
    assert rms < 1e-3


@precisa_gpu
def test_paredes_por_mascara_iguais_as_do_dominio():
    a = _canal("parede", "parede", 1e-6, nz=33, passos=4000)
    b = _canal("parede", "parede", 1e-6, nz=34, passos=4000, solido_topo=True)
    assert np.abs(a[1:33] - b[1:33]).max() < 1e-6 * np.abs(a).max()


@precisa_gpu
def test_chao_deslizante_e_metade_do_canal():
    """Tensão nula no chão = plano de simetria: u = g/(2ν)·(H² − z²), z a partir da face do chão."""
    g, tau = 1e-6, 0.8
    u = _canal("tensao", "parede", g, tau=tau)
    z = np.arange(len(u)) - 0.5
    alt = 32.0
    analitico = g / (2 * _nu(tau)) * (alt ** 2 - z ** 2)
    assert np.abs(u[1:] - analitico[1:]).max() < 0.02 * analitico[1]


@precisa_gpu
def test_couette_por_tensao_no_topo():
    t, tau = 1e-6, 0.8
    sim = Simulacao((4, 1, 33), _nu(tau), contornos=Contornos(chao="parede", topo="tensao", tau_topo=(t, 0.0)),
                    cs=0.0)
    sim.iniciar()
    sim.avancar(60_000)
    u = sim.velocidade()[0, 2, 0, :].astype(np.float64)
    k = np.arange(len(u), dtype=np.float64)
    inclinacao = np.polyfit(k[2:-2], u[2:-2], 1)[0]
    assert inclinacao == pytest.approx(t / _nu(tau), rel=0.01)


@precisa_gpu
def test_fluxo_de_quantidade_de_movimento_exato():
    """Chão e topo com tensão imposta: a quantidade de movimento total muda exatamente
    (τ_topo − τ_chão)·A por passo, e a massa não muda."""
    tc, tt = np.array([2e-6, -1e-6]), np.array([5e-6, 3e-6])
    forma = (16, 12, 18)
    sim = Simulacao(forma, _nu(0.7), contornos=Contornos(chao="tensao", tau_chao=tuple(tc), topo="tensao",
                                                         tau_topo=tuple(tt)), cs=0.10)
    sim.iniciar()
    m0 = sim.densidade()[:, :, 1:].astype(np.float64).sum()
    n = 400
    sim.avancar(n)
    rho = sim.densidade()[:, :, 1:].astype(np.float64)
    qdm = (rho * sim.velocidade()[:2, :, :, 1:].astype(np.float64)).sum(axis=(1, 2, 3))
    esperado = n * (tt - tc) * forma[0] * forma[1]
    assert qdm == pytest.approx(esperado, rel=1e-3)
    assert rho.sum() == pytest.approx(m0, rel=1e-6)


@precisa_gpu
def test_tunel_laminar_entrada_e_saida():
    """Entrada com velocidade dada, saída com ρ = 1, chão e topo deslizantes: o escoamento uniforme
    atravessa o túnel sem mudar."""
    forma, U = (64, 4, 18), 0.05
    sim = Simulacao(forma, _nu(0.6), contornos=Contornos(x="tunel", chao="tensao", topo="tensao"), cs=0.0)
    u_in = np.zeros((3, forma[1], forma[2]), dtype=np.float32)
    u_in[0] = U
    sim.impor_entrada(u_in)
    sim.iniciar(u=(U, 0.0, 0.0))
    sim.avancar(4000)
    u, rho = sim.velocidade()[:, :, :, 1:], sim.densidade()[:, :, 1:]
    assert np.abs(u[0, 1:-1] / U - 1).max() < 0.01
    assert np.abs(rho - 1).max() < 1e-3
    fluxo = (rho * u[0]).sum(axis=(1, 2))
    assert fluxo[-2] / fluxo[1] == pytest.approx(1.0, abs=1e-3)


@precisa_gpu
def test_memoria_por_celula():
    assert Simulacao((32, 32, 32), 0.01).bytes_por_celula() <= 112


# ---------- cavidade de Ghia (quase 2D: plano x–z, ny = 1 periódico) ----------

def cavidade(re: float, n: int = 129, u_tampa: float = 0.1, max_passos: int = 400_000,
             tol: float = 1e-7) -> dict:
    """n células de fluido por lado; paredes laterais por máscara, chão fantasma, tampa = topo móvel.
    Paredes no meio do caminho: x = (i + ½)/n, y = (j + ½)/n."""
    forma = (n + 2, 1, n + 1)
    solido = np.zeros(forma, dtype=bool)
    solido[0], solido[-1] = True, True
    sim = Simulacao(forma, u_tampa * n / re, solido=solido, cs=0.0,
                    contornos=Contornos(chao="parede", topo="parede", u_topo=(u_tampa, 0.0, 0.0)))
    sim.iniciar()
    passos = sim.ate_estacionar(max_passos, intervalo=2000, tol=tol, escala=u_tampa)
    u = sim.velocidade()[:, 1:-1, 0, 1:].astype(np.float64) / u_tampa   # (3, n, n): [comp, i, j]
    pos = (np.arange(n) + 0.5) / n
    meio = n // 2
    return {"re": re, "n": n, "passos": passos,
            "y": np.append(pos, 1.0), "u_vertical": np.append(u[0, meio, :], 1.0),
            "x": pos, "v_horizontal": u[2, :, meio]}


@pytest.fixture(scope="module")
def ghia():
    return carregar(PASTA / "vento", "ghia1982.json")


@pytest.fixture(scope="module")
def cavidades():
    return [cavidade(re) for re in (100, 400, 1000)] + [cavidade(1000, n=257, max_passos=800_000)]


@pytest.mark.parametrize("re", [100, 400, 1000])
@precisa_gpu
def test_cavidade_contra_ghia(cavidades, ghia, re, capsys):
    c = next(c for c in cavidades if c["re"] == re and c["n"] == 129)
    e = casos.comparar_ghia(c, ghia)
    with capsys.disabled():
        print(f"\nnúcleo, cavidade Re {re} (n 129, {c['passos']} passos): "
              f"u máx {e['u_max']:.4f} rms {e['u_rms']:.4f} | v máx {e['v_max']:.4f} rms {e['v_rms']:.4f}")
    for k, lim in CRITERIOS[re].items():
        assert e[k] < lim, (k, e[k], lim)


@precisa_gpu
def test_cavidade_converge_com_a_grade(cavidades, capsys):
    """Contra a solução espectral de Botella & Peyret 1998 (Re 1000), e não contra Ghia: com o núcleo
    novo, o erro em n 129 já chega perto do da própria tabela de Ghia junto à parede de jusante."""
    ref = carregar(PASTA / "vento", "botella1998.json")
    grossa = casos.comparar_ghia(next(c for c in cavidades if c["re"] == 1000 and c["n"] == 129), ref)
    fina = casos.comparar_ghia(next(c for c in cavidades if c["re"] == 1000 and c["n"] == 257), ref)
    with capsys.disabled():
        print("\nnúcleo x Botella, Re 1000, n 129 -> 257: " +
              ", ".join(f"{k} {grossa[k]:.4f} -> {fina[k]:.4f}" for k in ("u_max", "u_rms", "v_max", "v_rms")))
    for k in ("u_rms", "v_rms", "u_max", "v_max"):
        assert fina[k] < 0.65 * grossa[k], (k, fina[k], grossa[k])


# ---------- marco 2: chão log (iMEM), esponja ----------

def _canal_log(tau_topo, z0: float, solido=None, forma=(4, 4, 33), passos: int = 80_000, u0=(0.0, 0.0, 0.0),
               amostra: int = 2):
    t = np.hypot(*tau_topo)
    sim = Simulacao(forma, _nu(0.8), solido=solido, cs=0.0,
                    contornos=Contornos(chao="log", z0=z0, u_estrela_ref=np.sqrt(t),
                                        topo="tensao", tau_topo=tuple(tau_topo), amostra_chao=amostra))
    sim.iniciar(u=u0)
    sim.avancar(passos)
    return sim


@pytest.mark.parametrize("amostra", [2, 3])
@precisa_gpu
def test_chao_log_equilibra_a_tensao_do_topo(amostra):
    """Regime permanente: a tensão do chão = a do topo, e a amostra (camada 2, ou 3 com `amostra_chao`) segue
    a lei log. Parte do perfil permanente (lei log na amostra + parte linear τ/ν) e roda ~3 tempos de relaxação
    (H·U_s/2τ ≈ 1e5 passos): um chão errado teria tempo de levar a amostra para longe. Do repouso,
    o canal leva ~600 mil passos para acelerar."""
    tau, z0, nz = np.array([0.6e-6, 0.8e-6]), 0.1, 33
    zs = amostra - 0.5
    esperado = np.sqrt(np.hypot(*tau)) / 0.41 * np.log((zs + z0) / z0)      # parede rugosa, como a entrada
    z = np.arange(nz) - 0.5
    perfil = esperado + np.hypot(*tau) / _nu(0.8) * (z - zs)
    u0 = np.stack([perfil * tau[0] / np.hypot(*tau), perfil * tau[1] / np.hypot(*tau), 0 * z])
    sim = _canal_log(tau, z0, u0=u0, passos=300_000, amostra=amostra)
    t_chao = sim.tensao_chao().reshape(-1, 2).mean(axis=0)
    assert t_chao == pytest.approx(tau, rel=0.01)
    us = sim.velocidade()[:2, :, :, amostra].reshape(2, -1).mean(axis=1).astype(np.float64)
    assert np.hypot(*us) == pytest.approx(esperado, rel=0.01)
    angulo = np.degrees(np.arctan2(us[1], us[0]) - np.arctan2(tau[1], tau[0]))
    assert abs(angulo) < 1.0


@precisa_gpu
def test_chao_log_sob_beiral_usa_a_camada_1():
    tau, z0 = np.array([1e-6, 0.0]), 0.05
    forma = (8, 4, 33)
    solido = np.zeros(forma, dtype=bool)
    solido[2, :, 2] = True                            # beiral: camada 2 sólida, camada 1 livre
    sim = _canal_log(tau, z0, solido=solido, forma=forma, passos=20_000)
    # a tensão sai da velocidade FILTRADA no tempo da camada 1 (sob o beiral a amostra é ela), na forma
    # de parede rugosa ln((z + z0)/z0); abs=0: as tensões são ~1e-13 (o abs padrão do approx engoliria tudo)
    nx = forma[0]
    fs = sim.filts.numpy().astype(np.float64)[2 + nx * np.arange(forma[1])]
    esperado = (0.41 * np.linalg.norm(fs, axis=1) / np.log((0.5 + z0) / z0)) ** 2
    assert sim.tensao_chao()[2, :, 0] == pytest.approx(esperado, rel=1e-4, abs=0)


@precisa_gpu
def test_esponja_perfil_de_viscosidade():
    nu, x_s, L = 0.01, 40, 20
    sim = Simulacao((64, 2, 6), nu, esponja=(x_s, L))
    x = np.arange(64)
    nu_s = np.where(x >= x_s, (1 / 6) * ((x - x_s) / L) ** 2, 0.0)
    assert sim.tau0_x.numpy() == pytest.approx(0.5 + 3 * (nu + nu_s), rel=1e-6)


@precisa_gpu
def test_esponja_nao_perturba_escoamento_uniforme():
    forma, U = (64, 4, 18), 0.05
    sim = Simulacao(forma, _nu(0.6), contornos=Contornos(x="tunel", chao="tensao", topo="tensao"), cs=0.10,
                    esponja=(40, 20))
    u_in = np.zeros((3, forma[1], forma[2]), dtype=np.float32)
    u_in[0] = U
    sim.impor_entrada(u_in)
    sim.iniciar(u=(U, 0.0, 0.0))
    sim.avancar(4000)
    u = sim.velocidade()[:, :, :, 1:]
    assert np.abs(u[0, 1:-1] / U - 1).max() < 0.01


# ---------- marco 3: zona de força gaussiana ----------

@precisa_gpu
def test_zona_gaussiana_soma_um_e_centrada():
    sim = Simulacao((40, 2, 6), 0.01)
    sim.zona_forca(x_c=8.0, sigma=2.0)
    g = sim.G_x.numpy().astype(np.float64)
    assert g.sum() == pytest.approx(1.0, abs=1e-6)
    assert (g * np.arange(40)).sum() == pytest.approx(8.0, abs=1e-3)


@precisa_gpu
def test_zona_impulso_exato():
    """d constante na zona, domínio periódico, chão e topo deslizantes: Σρu cresce d·(ny·nz_ar) por passo."""
    forma = (32, 6, 10)
    sim = Simulacao(forma, _nu(0.7), contornos=Contornos(chao="tensao", topo="tensao"), cs=0.10)
    sim.zona_forca(x_c=12.0, sigma=2.0)
    d = np.zeros((3, forma[1], forma[2]), dtype=np.float32)
    d[0, :, 1:] = 1e-5
    d[2, :, 1:] = -4e-6
    sim.impor_zona(d)
    sim.iniciar()
    n = 200
    sim.avancar(n)
    rho = sim.densidade()[:, :, 1:].astype(np.float64)
    qdm = (rho * sim.velocidade()[:, :, :, 1:].astype(np.float64)).sum(axis=(1, 2, 3))
    ar = forma[1] * (forma[2] - 1)
    # a velocidade física soma Δu/2 (meio passo de força): esperado (n + ½)·d·A
    assert qdm[0] == pytest.approx((n + 0.5) * 1e-5 * ar, rel=1e-3)
    # em z, chão e topo devolvem a quantidade de movimento: só confere que não explode
    assert np.isfinite(qdm).all()


# ---------- estabilidade com τ0 → 0,5 (colisão híbrida: RR3 no miolo, BGK nas bordas) ----------

@precisa_gpu
def test_perturbacao_decai_sem_fonte_com_tau_perto_de_meio():
    """Ruído injetado por 200 passos e desligado, ν = 1e-5 (τ0 = 0,50003), chão e topo deslizantes:
    sem fonte, a energia das flutuações não pode crescer. O BGK cresce (0,003 → 0,02, ρ até 5%)."""
    forma = (48, 48, 40)
    rng = np.random.default_rng(0)
    sim = Simulacao(forma, 1e-5, contornos=Contornos(chao="tensao", topo="tensao"), cs=0.10)
    sim.iniciar(u=(0.06, 0.0, 0.0))
    sim.zona_forca(x_c=10.0, sigma=2.0)
    d = (rng.standard_normal((3, forma[1], forma[2])) * 1e-3).astype(np.float32)
    d[:, :, 0] = 0
    sim.impor_zona(d)
    sim.avancar(200)
    sim.impor_zona(np.zeros_like(d))

    def rms():
        u = sim.velocidade()[:, :, :, 1:]
        f = u - u.mean(axis=(1, 2), keepdims=True)
        return float(np.sqrt((f ** 2).sum(0).mean()))

    sim.avancar(1000)
    r0 = rms()
    sim.avancar(5000)
    assert rms() <= r0
    assert np.abs(sim.densidade()[:, :, 1:] - 1).max() < 1e-2


# ---------- notas do AIJ (marco 4) ----------

def test_recolamento_pela_troca_de_sinal():
    from arara.modulos.vento.tunel_warp import recolamento
    x = np.linspace(-3, 6, 901)
    u = np.where(x < 0.5, 0.5, x - 2.1)            # atrás do prédio: U < 0 até x = 2,1b
    assert recolamento(x, u) == pytest.approx(1.6, abs=1e-6)
    assert np.isnan(recolamento(x, np.ones_like(x)))


def test_notas_perfeitas_e_regras_de_cada_protocolo():
    from arara.modulos.vento import aij
    from arara.modulos.vento.tunel_warp import notas
    pts = {}
    for k, p in aij.pontos().items():
        ref = np.stack([p["U"], p["V"], p["W"]]) / aij.U_H_TUNEL
        pts[k] = {"total": ref.copy(), "ref": ref, "xyz_b": np.stack([p["x_b"], p["y_b"], p["z_b"]])}
    n = notas(pts)
    assert all(v == 1.0 for d in n.values() for v in d.values())
    pts["vertical"]["total"][1] += 1.0             # V do corte vertical errado: Gousseau não usa
    pts["z0125"]["total"][2] += 1.0                # W de plano horizontal errado: Gousseau não usa
    n = notas(pts)
    assert n["gousseau"]["V"] == 1.0 and n["gousseau"]["W"] == 1.0
    assert n["vdi"]["V"] < 1.0 and n["vdi"]["W"] < 1.0


@precisa_gpu
def test_wale_formula_contra_numpy():
    """ν_t do kernel num campo linear u = G·x (diferença central exata) contra a fórmula de Nicoud & Ducros
    (1999) escrita em numpy, para gradientes sorteados."""
    import warp as wp

    from arara.modulos.vento import nucleo

    @wp.kernel
    def _k(ug: wp.array(dtype=wp.vec3), flag: wp.array(dtype=wp.uint8), saida: wp.array(dtype=wp.float32)):
        saida[0] = nucleo._nut_wale(ug, flag, 2 + 5 * (2 + 5 * 2), 2, 2, 2, 5, 5, 5, 0, 0.325 * 0.325)

    rng = np.random.default_rng(1)
    x, y, z = np.meshgrid(np.arange(5), np.arange(5), np.arange(5), indexing="ij")
    pos = np.stack([x, y, z], -1).astype(np.float64)
    for _ in range(5):
        G = rng.normal(size=(3, 3)) * 1e-3
        u = np.einsum("ij,xyzj->xyzi", G, pos)
        ug = wp.array(u.transpose(2, 1, 0, 3).reshape(-1, 3).astype(np.float32), dtype=wp.vec3, device="cuda")
        flag = wp.zeros(125, dtype=wp.uint8, device="cuda")
        saida = wp.zeros(1, dtype=wp.float32, device="cuda")
        wp.launch(_k, dim=1, inputs=[ug, flag, saida], device="cuda")
        S = 0.5 * (G + G.T)
        g2 = G @ G
        Sd = 0.5 * (g2 + g2.T) - np.trace(g2) / 3 * np.eye(3)
        ss, sd = (S * S).sum(), (Sd * Sd).sum()
        ref = 0.325 ** 2 * sd ** 1.5 / (ss ** 2.5 + sd ** 1.25)
        assert saida.numpy()[0] == pytest.approx(ref, rel=1e-3)


def _reichardt(yp: float) -> float:
    import math
    return math.log(1 + 0.41 * yp) / 0.41 + 7.8 * (1 - math.exp(-yp / 11) - yp / 11 * math.exp(-yp / 3))


@precisa_gpu
def test_fachada_canal_com_piso_mascara_segue_a_lei():
    """Lei de parede nas fachadas (item 3): canal entre piso e teto-máscara (faces normais a z), puxado por g.
    No regime permanente a tensão em cada parede é g·L/2 (balanço exato) e a velocidade da 2ª célula tem de
    cair na lei de Reichardt com esse u_τ (y = 1,5 célula)."""
    import math
    nu, g, nz = 1e-3, 2.25e-6, 12
    sol = np.zeros((4, 4, nz), bool)
    sol[:, :, 1] = sol[:, :, -1] = True
    sim = Simulacao((4, 4, nz), nu, solido=sol, contornos=Contornos(), cs=0.0, forca=(g, 0.0, 0.0), fachada=True)
    assert sim.n_fachada == 2 * 16
    sim.iniciar()
    sim.avancar(400_000)
    u = sim.velocidade()[0, 2, 2, :]
    tw = g * (nz - 3) / 2
    ut = math.sqrt(tw)
    assert u[3] == pytest.approx(ut * _reichardt(1.5 * ut / nu), rel=0.01)
    assert u[-3] == pytest.approx(u[3], rel=1e-3)                     # simétrico
    assert np.abs(sim.tauf.numpy()).max() == pytest.approx(tw, rel=0.01)


@pytest.mark.parametrize("eixo", ["x", "y"])
@precisa_gpu
def test_fachada_vertical_tensao_pela_lei_e_simetria(eixo):
    """Faces normais a x e a y: a tensão imposta numa célula do meio é a da lei de Reichardt com a velocidade
    tangencial da 2ª célula e vai no sentido do escoamento; x e y dão o mesmo (só gira)."""
    import math
    nu, g = 1e-3, 2.25e-6
    forma = (4, 10, 24) if eixo == "y" else (10, 4, 24)
    sol = np.zeros(forma, bool)
    if eixo == "y":
        sol[:, 0] = sol[:, -1] = True
    else:
        sol[0] = sol[-1] = True
    f = (g, 0.0, 0.0) if eixo == "y" else (0.0, g, 0.0)
    sim = Simulacao(forma, nu, solido=sol, contornos=Contornos(chao="tensao", topo="tensao"), cs=0.0, forca=f,
                    fachada=True)
    sim.iniciar()
    sim.avancar(100_000)
    c = 0 if eixo == "y" else 1
    u = sim.velocidade()
    us = u[c, 2, 2, 12] if eixo == "y" else u[c, 2, 2, 12]           # 2ª célula a partir da parede em 0
    nx, ny, _ = forma
    i, j = (2, 1) if eixo == "y" else (1, 2)                           # célula de fachada (x, y), z = 12
    n = i + nx * (j + ny * 12)
    lista = sim.flista.numpy()
    assert sim.tauf.shape[0] == len(lista) == sim.n_fachada            # τ guardada só nas células de fachada
    tau = sim.tauf.numpy()[int(np.searchsorted(lista, n))]
    ut = math.sqrt(tau[c])
    assert tau[c] > 0 and abs(tau[1 - c]) < 1e-3 * tau[c] and abs(tau[2]) < 1e-3 * tau[c]
    assert us == pytest.approx(ut * _reichardt(1.5 * ut / nu), rel=1e-3)
    test_fachada_vertical_tensao_pela_lei_e_simetria.res = getattr(test_fachada_vertical_tensao_pela_lei_e_simetria,
                                                                  "res", {}) | {eixo: float(tau[c])}
    if len(test_fachada_vertical_tensao_pela_lei_e_simetria.res) == 2:
        r = test_fachada_vertical_tensao_pela_lei_e_simetria.res
        assert r["x"] == pytest.approx(r["y"], rel=1e-4)


@precisa_gpu
def test_fachada_desligada_nao_muda_nada():
    """Sem `fachada` o passo é o de antes: um prédio no túnel dá o mesmo campo com e sem os campos novos."""
    forma = (24, 12, 12)
    sol = np.zeros(forma, bool)
    sol[8:12, 4:8, 1:6] = True
    r = []
    for fach in (False, True):
        sim = Simulacao(forma, 1e-3, solido=sol, contornos=Contornos(), cs=0.1, forca=(1e-6, 0, 0), fachada=fach)
        sim.iniciar(u=(0.02, 0, 0))
        sim.avancar(200)
        r.append(sim.velocidade())
    assert np.isfinite(r[1]).all()
    assert not np.array_equal(r[0], r[1])                               # ligada muda as faces
    sim = Simulacao(forma, 1e-3, solido=sol, contornos=Contornos(), cs=0.1, forca=(1e-6, 0, 0))
    sim.iniciar(u=(0.02, 0, 0))
    sim.avancar(200)
    assert np.array_equal(sim.velocidade(), r[0])


def _disp() -> str:
    import warp as wp
    return "cuda:0" if wp.is_cuda_available() else "cpu"


@pytest.mark.parametrize("largura", [1, 2, 6])
@pytest.mark.parametrize("eixo", ["x", "y"])
def test_fachada_toda_sem_tensao_desliza_na_rua(largura, eixo):
    """Lei em todas as faces com τ = 0: o vento uniforme ao longo de uma rua entre quadras de 2 células (com
    beirais, a fileira do chão e o encontro com o teto) não perde nada. Com a lei só nas faces planas, a rua freia."""
    forma = (4, largura + 4, 9) if eixo == "x" else (largura + 4, 4, 9)
    sol = np.zeros(forma, bool)
    (sol if eixo == "x" else sol.transpose(1, 0, 2))[:, :4, 1:3] = True
    u0 = (0.03, 0.0, 0.0) if eixo == "x" else (0.0, 0.03, 0.0)
    r = {}
    for modo in ("plana", "toda"):
        sim = Simulacao(forma, 1e-3, solido=sol, contornos=Contornos(chao="tensao", topo="tensao"), cs=0.1,
                        fachada=modo, dispositivo=_disp())
        sim._fachada_lei = lambda: None                                 # τ = 0 em todas as faces
        sim.iniciar(u=u0)
        sim.avancar(400)
        r[modo] = sim.velocidade()[0 if eixo == "x" else 1][~sim._bandeira.astype(bool)]
    assert np.abs(r["toda"] / 0.03 - 1).max() < 1e-4
    assert r["plana"].min() < 0.5 * 0.03


def test_fachada_toda_conserva_massa_e_repouso():
    """Bloco com quinas, cantos côncavos e uma fresta de 1 célula: a massa não muda e o ar parado fica parado."""
    forma = (20, 16, 12)
    sol = np.zeros(forma, bool)
    sol[5:9, 4:8, 1:3] = sol[9:12, 4:12, 1:6] = sol[13:15, 4:12, 1:4] = True
    ar = ~sol
    ar[:, :, 0] = False
    for u in ((0.0, 0.0, 0.0), (0.04, 0.02, 0.0)):
        sim = Simulacao(forma, 1e-4, solido=sol, contornos=Contornos(chao="tensao", topo="tensao"), cs=0.1,
                        fachada="toda", dispositivo=_disp())
        sim.iniciar(u=u, rho=1.01)
        m0 = sim.densidade()[ar].astype(np.float64).sum()
        sim.avancar(1000)
        v, m1 = sim.velocidade(), sim.densidade()[ar].astype(np.float64).sum()
        assert np.isfinite(v).all() and m1 == pytest.approx(m0, rel=2e-6)
        if u[0] == 0.0:
            assert np.abs(v).max() < 1e-6


def test_fachada_toda_igual_a_plana_sem_quinas():
    """Canal entre piso e teto-máscara (sem quinas): as duas formas da lei dão o mesmo campo."""
    sol = np.zeros((4, 4, 12), bool)
    sol[:, :, 1] = sol[:, :, -1] = True
    r = []
    for modo in ("plana", "toda"):
        sim = Simulacao((4, 4, 12), 1e-3, solido=sol, contornos=Contornos(), cs=0.1, forca=(1e-5, 5e-6, 0.0),
                        fachada=modo, dispositivo=_disp())
        sim.iniciar(u=(0.03, 0.0, 0.0))
        sim.avancar(1000)
        r.append(sim.velocidade())
    assert r[0].max() > 0.03 and np.allclose(r[0], r[1], atol=1e-6)


def test_mistura_so_junto_ao_chao():
    """`mistura_ate`: κ(z + z0) até essa altura, C_s a partir do dobro dela; sem ele, em toda a altura."""
    c = Contornos(chao="log", z0=0.01, u_estrela_ref=0.003)
    z = np.arange(24) - 0.5
    l = {ate: np.sqrt(Simulacao((4, 4, 24), 1e-4, contornos=c, cs=0.1, mistura=np.inf, mistura_ate=ate,
                                dispositivo=_disp()).cs2c_z.numpy() / (18 * np.sqrt(2))) for ate in (None, 4.0)}
    kz = np.maximum(0.1, 0.41 * (z + 0.01))
    assert np.allclose(l[None][1:], kz[1:], rtol=1e-5)
    assert np.allclose(l[4.0][1:5], kz[1:5], rtol=1e-5) and np.allclose(l[4.0][9:], 0.1, rtol=1e-5)
    assert 0.1 < l[4.0][7] < kz[7]


@precisa_gpu
def test_zona_congelada_impulso_exato():
    """Zona congelada (G só em x_c ± 3σ, um d por coluna) com o mesmo d em todas as colunas: a quantidade de
    movimento injetada é a mesma da zona comum (5-vento-ia.md, "turbulência de entrada")."""
    forma = (32, 6, 10)
    sim = Simulacao(forma, _nu(0.7), contornos=Contornos(chao="tensao", topo="tensao"), cs=0.10)
    sim.zona_forca(x_c=12.0, sigma=2.0, congelada=True)
    assert (sim.zx0, sim.nzona) == (6, 13)
    g = sim.G_x.numpy()
    assert g.sum() == pytest.approx(1.0, abs=1e-6) and g[:6].sum() == 0 and g[19:].sum() == 0
    assert tuple(sim.du_torch().shape) == (13, 3, 6, 10)
    d = np.zeros((3, forma[1], forma[2]), dtype=np.float32)
    d[0, :, 1:] = 1e-5
    d[2, :, 1:] = -4e-6
    sim.impor_zona(d)
    sim.iniciar()
    n = 200
    sim.avancar(n)
    rho = sim.densidade()[:, :, 1:].astype(np.float64)
    qdm = (rho * sim.velocidade()[:, :, :, 1:].astype(np.float64)).sum(axis=(1, 2, 3))
    assert qdm[0] == pytest.approx((n + 0.5) * 1e-5 * forma[1] * (forma[2] - 1), rel=1e-3)


@precisa_gpu
def test_cs_quina_marca_as_bordas_do_predio_e_padrao_igual():
    """Frente das quinas: células de borda junto só ao prédio = 2 (C_s próprio); junto ao chão = 1. Sem
    `cs_quina` (ou com o mesmo C_s) o campo é o de antes, bit a bit; com C_s menor nelas, muda e segue finito."""
    forma = (24, 12, 12)
    sol = np.zeros(forma, bool)
    sol[8:12, 4:8, 1:6] = True
    r = {}
    for cq in (None, 0.1, 0.05):
        sim = Simulacao(forma, 1e-3, solido=sol, contornos=Contornos(), cs=0.1, forca=(1e-6, 0, 0), cs_quina=cq)
        sim.iniciar(u=(0.02, 0, 0))
        sim.avancar(200)
        r[cq] = sim.velocidade()
    b = sim.borda.numpy().reshape(forma[::-1]).transpose(2, 1, 0)       # (x, y, z)
    assert b[7, 5, 3] == 2 and b[12, 5, 3] == 2 and b[9, 5, 6] == 2       # faces e teto
    assert b[7, 3, 6] == 2                                               # quina do teto (diagonal)
    assert b[7, 5, 1] == 1 and b[2, 2, 1] == 1                           # pé da fachada e chão
    assert b[2, 2, 3] == 0
    assert np.array_equal(r[None], r[0.1])
    assert np.isfinite(r[0.05]).all() and not np.array_equal(r[None], r[0.05])


@precisa_gpu
def test_momentos_nut_igual_a_conta_em_numpy():
    """Diagnóstico das quinas (`tunel_warp.Momentos`): ν_t do Smagorinsky pela Π_neq das populações, com C_s
    próprio nas bordas do prédio, igual à mesma conta feita em numpy célula a célula."""
    import torch
    import warp as wp

    from arara.modulos.vento.nucleo import C, W
    from arara.modulos.vento.tunel_warp import Momentos
    forma = (24, 12, 12)
    nx, ny, nz = forma
    sol = np.zeros(forma, bool)
    sol[8:12, 4:8, 1:6] = True
    sim = Simulacao(forma, 1e-4, solido=sol, contornos=Contornos(), cs=0.1, forca=(1e-6, 0, 0), cs_quina=0.05)
    sim.iniciar(u=(0.05, 0, 0))
    sim.avancar(100)
    sim._macros()
    u = wp.to_torch(sim._u).view(nz, ny, nx, 3)
    m = Momentos(sim, (0, nx, 0, ny, nz))
    m.somar(u)
    r = m.medias()
    f = sim.A.numpy().astype(np.float64).reshape(27, nz, ny, nx) + W.reshape(27, 1, 1, 1)
    rho = f.sum(0)
    uu = np.einsum("ia,izyx->azyx", C, f) / rho
    P = np.einsum("ia,ib,izyx->abzyx", C, C, f) - rho / 3 * np.eye(3)[:, :, None, None, None] - rho * uu[:, None] * uu[None]
    q = np.sqrt((P * P).sum((0, 1)))
    b = sim.borda.numpy().reshape(nz, ny, nx)
    c2 = 18 * np.sqrt(2) * 0.1 ** 2 * np.where(b == 2, 0.25, 1.0)
    t0 = sim.tau0
    nut = (0.5 * (t0 + np.sqrt(t0 * t0 + c2 * q / rho)) - t0) / 3
    ar = sim.flag.numpy().reshape(nz, ny, nx) != 1
    np.testing.assert_allclose(r["nut"].numpy()[ar], nut[ar], rtol=2e-3, atol=1e-9)
    assert (r["nut"].numpy()[~ar] == 0).all() and r["nut"].numpy()[ar].max() > 0
    np.testing.assert_allclose(r["u2"].numpy(), (u * u).cpu().numpy(), rtol=1e-6)
    assert isinstance(r["u2"], torch.Tensor)


@precisa_gpu
def test_chao_log_amostra_alta_sob_beiral_para_no_solido():
    """Com `amostra_chao` = 4 e um beiral na camada 3, a amostra é a camada 2 (a mais alta com ar livre desde o
    chão); fora do beiral, a camada 4."""
    tau, z0 = np.array([1e-6, 0.0]), 0.05
    forma = (8, 4, 33)
    solido = np.zeros(forma, dtype=bool)
    solido[2, :, 3] = True
    sim = _canal_log(tau, z0, solido=solido, forma=forma, passos=2_000, amostra=4)
    nx = forma[0]
    fs = sim.filts.numpy().astype(np.float64)
    for x, zs in ((2, 1.5), (5, 3.5)):
        f = fs[x + nx * np.arange(forma[1])]
        esperado = (0.41 * np.linalg.norm(f, axis=1) / np.log((zs + z0) / z0)) ** 2
        assert sim.tensao_chao()[x, :, 0] == pytest.approx(esperado, rel=1e-4, abs=0)
