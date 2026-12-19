"""Medição da turbulência de entrada (ferramentas/medir_entrada_aij.py) e opções do gerador (filtro de von
Kármán, escala no tempo de v e w). 5-vento-ia.md, "turbulência de entrada: espectro"."""
import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

_ARQ = Path(__file__).resolve().parents[1] / "ferramentas" / "medir_entrada_aij.py"
_spec = importlib.util.spec_from_file_location("medir_entrada_aij", _ARQ)
me = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(me)


def _ar1(T, n, series, rng):
    a = math.exp(-1.0 / T)
    x = np.zeros((series, n))
    x[:, 0] = rng.standard_normal(series)
    e = rng.standard_normal((series, n)) * math.sqrt(1 - a * a)
    for i in range(1, n):
        x[:, i] = a * x[:, i - 1] + e[:, i]
    return x


def test_escala_tempo_de_um_ar1():
    rng = np.random.default_rng(0)
    x = _ar1(20.0, 20000, 16, rng)
    assert me.escala_tempo(x, 2.0) == pytest.approx(40.0, rel=0.1)      # T = 20 amostras × dt = 2


def test_welch_soma_a_variancia_e_vk_normalizado():
    rng = np.random.default_rng(1)
    x = _ar1(10.0, 8192, 8, rng)
    f, p = me.welch(x, 2.0)
    assert (p.sum() * (f[1] - f[0])) == pytest.approx(x.var(), rel=0.05)
    f = np.geomspace(1e-6, 1e3, 200000)
    for c in "uvw":                                                       # ∫ f·S/σ² dln f = 1
        assert np.trapezoid(me.vk(f, 1.0, 1.0, c), np.log(f)) == pytest.approx(1.0, rel=0.01)


def test_fracoes_somam_um():
    f = np.linspace(1e-3, 0.25, 500)
    fr = me.fracoes(f, me.vk(f, 50.0, 0.05, "u"), 0.05, 10.0)
    assert sum(fr) == pytest.approx(1.0)
    assert fr[0] > fr[-1]


def test_escala_periodica():
    rng = np.random.default_rng(2)
    x = np.fft.irfft(np.fft.rfft(rng.standard_normal((64, 1024)), axis=-1)
                     * np.exp(-0.5 * (np.fft.rfftfreq(1024) * 2 * np.pi * 8.0) ** 2), 1024, axis=-1)
    L = me.escala_periodica(x, 1)
    assert L == pytest.approx(8.0 * math.sqrt(math.pi), rel=0.1)          # ∫exp(−r²/(4·8²)) = 8√π


@pytest.mark.parametrize("n", [4.0, 10.0, 19.0])
def test_filtro_vk_variancia_e_escala(n):
    torch = pytest.importorskip("torch")
    from arara.modulos.vento.entrada import _filtro

    ny = 4096
    for tipo, energia_min in (("gauss", 0.0), ("vk", 0.15)):
        b = _filtro(n, "cpu", tipo).double().numpy()
        assert (b * b).sum() == pytest.approx(1.0)
        B = np.zeros(ny)
        m = len(b) // 2
        B[: m + 1], B[-m:] = b[m:], b[:m]
        x = np.random.default_rng(3).standard_normal((100, ny))
        y = np.real(np.fft.ifft(np.fft.fft(x, axis=1) * np.fft.fft(B), axis=1))
        assert y.var() == pytest.approx(1.0, rel=0.03)
        assert me.escala_periodica(y, 1) == pytest.approx(n, rel=0.1)
        P = (np.abs(np.fft.fft(y, axis=1)) ** 2).mean(0)
        k = 2 * np.pi * np.abs(np.fft.fftfreq(ny))
        frac = P[k > np.pi / n].sum() / P.sum()                          # energia em λ < 2n
        assert frac >= energia_min and (tipo == "vk" or frac < 0.02)
    del torch


def test_gerador_t_vw_e_padrao_igual():
    torch = pytest.importorskip("torch")
    from arara.modulos.vento.entrada import Gerador

    ny, nz, T = 64, 24, 30.0
    args = (ny, nz, (1.0, 1.0, 1.0), 0.0, T, 3.0, 3.0, 1.0)
    g0 = Gerador(*args, semente=5, device="cpu")
    g1 = Gerador(*args, semente=5, device="cpu", t_vw=1.0, filtro="gauss")
    for _ in range(5):
        assert torch.equal(g0.passo(), g1.passo())                        # padrão: bit a bit igual
    g = Gerador(*args, semente=6, device="cpu", t_vw=0.5)
    s = torch.stack([g.passo() for _ in range(6000)]).numpy()             # (N, 3, ny, nz)
    for i, alvo in ((0, T), (1, 0.5 * T), (2, 0.5 * T)):
        serie = s[:, i, ::8, ::6].reshape(len(s), -1).T
        assert me.escala_tempo(serie, 1.0) == pytest.approx(alvo, rel=0.2)
        assert serie.std(-1).mean() == pytest.approx(1.0, rel=0.1)


def test_zona_congelada_atraso_do_transporte():
    """Coluna xi da zona = o sinal do gerador de xi/(2U) pares atrás; retomada com o buffer é exata."""
    torch = pytest.importorskip("torch")
    from arara.modulos.vento.tunel_warp import _Congelado

    class Falso:                                   # gerador cujo sinal é o número do par
        def __init__(self):
            self.psi = torch.zeros((3, 2, 3))
            self.k = 0

        def passo(self):
            self.k += 1
            return torch.full((3, 2, 3), float(self.k))

        def estado(self):
            return {"k": self.k}

        def restaurar(self, e):
            self.k = e["k"]

    u = torch.tensor([0.1, 0.2, 0.25])                  # células por passo
    z = _Congelado(Falso(), u, nzona=11)
    assert z.atraso[10].tolist() == [50, 25, 20]
    for _ in range(150):
        d = z.passo()
    k = 150
    for xi in (0, 4, 10):
        for iz in range(3):
            esperado = (k - int(z.atraso[xi, iz])) * float(u[iz])
            assert torch.allclose(d[xi, :, :, iz], torch.tensor(esperado))
    e = z.estado()
    z2 = _Congelado(Falso(), u, nzona=11)
    z2.restaurar(e)
    assert torch.equal(z.passo(), z2.passo())


def test_entrada_nova_padrao_e_ganhos_fixos(monkeypatch):
    """A entrada nova é o padrão do túnel do AIJ e só ela tem os ganhos fixos; `entrada_antiga` volta ao de antes
    (e à calibração de σv e σw)."""
    pytest.importorskip("warp")
    from arara.modulos.vento import tunel_warp as tw

    for nome in ("FILTRO_ENTRADA_AIJ", "T_VW_ENTRADA_AIJ", "ZONA_CONGELADA", "GANHOS_ENTRADA_AIJ",
                 "ESCALA_ENTRADA_AIJ", "ZONA_SIGMA_H"):
        monkeypatch.setattr(tw, nome, getattr(tw, nome))             # desfaz as mudanças no fim
    assert (tw.FILTRO_ENTRADA_AIJ, tw.T_VW_ENTRADA_AIJ, tw.ZONA_CONGELADA) == ("vk", 0.5, True)
    assert tw.ganhos_fixos_aij() == pytest.approx((1.174, 1.5508, 1.9893))
    tw.ESCALA_ENTRADA_AIJ = 0.56                                       # fora do que foi validado: calibrar
    assert tw.ganhos_fixos_aij() is None
    tw.ESCALA_ENTRADA_AIJ = 1.0
    tw.entrada_antiga()
    assert (tw.FILTRO_ENTRADA_AIJ, tw.T_VW_ENTRADA_AIJ, tw.ZONA_CONGELADA) == ("gauss", 1.0, False)
    tw.FILTRO_ENTRADA_AIJ, tw.T_VW_ENTRADA_AIJ, tw.ZONA_CONGELADA = "vk", 0.5, True
    assert tw.ganhos_fixos_aij() is None                               # a antiga não tem ganhos fixos
