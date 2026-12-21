"""Módulo vistas (6b, funções do Jifto): céu visto, vista para fora e linha de visada.

Referências analíticas (as mesmas definições do LB View Percent do Ladybug):
- plano aberto: SkyView = SkyExposure = 100%; parede vertical sozinha: SkyView 50% (metade do céu na frente
  dela, pesada pelo cosseno) e SkyExposure 50%;
- cânion infinito com H/W = 0,5 (paredes de 10 m, rua de 20 m), no meio do chão: SkyView = cos(atan(2H/W)) =
  cos 45° = 70,7% (Oke 1987) e SkyExposure = 50% (as paredes tiram dois fusos de 45° do hemisfério);
- sala alta e quadrada com uma parede de vidro: de dentro, toda a faixa de ±30° bate nas paredes, e a de vidro
  ocupa 90° dos 360° de azimute → vista para fora = 25%;
- dois alvos, um atrás de um muro: 50% visíveis.
Roda na CPU."""
import math

import pytest
import torch

from arara.modulos.vistas.modulo import direcoes_banda, opcoes
from arara.nucleo.cache import Cache
from arara.nucleo.cena import CODIGO, CenaLote, Variante
from arara.nucleo.geometria import caixa, retangulo
from arara.nucleo.motor import avaliar, campos
from testes.referencias import PASTA, carregar
from testes.test_periodo_ceu import clima_de


@pytest.fixture(scope="module")
def clima():
    return clima_de(carregar(PASTA / "curitiba", "sol_ladybug.json"))


def _variante(partes):
    """partes: [(vertices, faces, rotulo)] → Variante."""
    vs, fs, rot, base = [], [], [], 0
    for v, f, r in partes:
        vs.append(v.double())
        fs.append(f + base)
        rot += [CODIGO[r]] * f.shape[0]
        base += v.shape[0]
    n = len(rot)
    return Variante(torch.cat(vs), torch.cat(fs), torch.tensor(rot), torch.full((n,), 0.2), torch.zeros(n))


def _parede(x0, y, x1, z0, z1, normal_y):
    """Parede vertical no plano y, de x0 a x1 e z0 a z1, com a normal para +y (normal_y > 0) ou −y."""
    v = torch.tensor([[x0, y, z0], [x1, y, z0], [x1, y, z1], [x0, y, z1]], dtype=torch.float64)
    f = torch.tensor([[0, 2, 1], [0, 3, 2]]) if normal_y > 0 else torch.tensor([[0, 1, 2], [0, 2, 3]])
    return v, f


def _parede_x(x, y0, y1, z0, z1, normal_x):
    v = torch.tensor([[x, y0, z0], [x, y1, z0], [x, y1, z1], [x, y0, z1]], dtype=torch.float64)
    f = torch.tensor([[0, 1, 2], [0, 2, 3]]) if normal_x > 0 else torch.tensor([[0, 2, 1], [0, 3, 2]])
    return v, f


def test_normais_das_paredes_de_teste():
    from arara.nucleo.geometria import normais_e_areas
    v, f = _parede(0, 0, 1, 0, 1, +1)
    assert normais_e_areas(v, f)[0][0, 1].item() == pytest.approx(1.0)
    v, f = _parede_x(0, 0, 1, 0, 1, -1)
    assert normais_e_areas(v, f)[0][0, 0].item() == pytest.approx(-1.0)


def test_banda_de_30_graus():
    v, w = direcoes_banda()
    el = torch.rad2deg(torch.asin(v[:, 2]))
    assert el.abs().max().item() < 30 and w.sum().item() == pytest.approx(1.0)
    assert v[:, :2].sum(0).abs().max().item() < 1e-9          # simétrica em azimute


def test_plano_aberto_e_parede_sozinha(clima):
    chao = _variante([(*retangulo(-5, -5, 5, 5), "entorno")])
    parede = _variante([(*_parede(-5, 0, 5, 0, 3, +1), "fachada")])
    cena = CenaLote([chao, parede], clima, device="cpu")
    r = avaliar(cena, ["vistas.ceu_visivel"], "rapido", Cache())["vistas.ceu_visivel"]
    assert r[0].item() == pytest.approx(100.0, abs=0.5) and math.isnan(r[1].item())
    c = campos(cena, ["vistas.ceu_visivel", "vistas.exposicao_ceu"], "rapido", Cache())
    sv, ex = c["vistas.ceu_visivel"], c["vistas.exposicao_ceu"]
    na_parede = sv.variante == 1
    assert sv.valores[~na_parede].mean().item() == pytest.approx(100.0, abs=0.5)
    assert ex.valores[~na_parede].mean().item() == pytest.approx(100.0, abs=0.5)
    # perto do meio da parede de 10 × 3 m o céu de trás some (a própria parede bloqueia)
    centro = c["vistas.ceu_visivel"].triangulos.mean(1)
    meio = na_parede & (centro[:, 0].abs() < 2) & (centro[:, 2] < 2.5)
    assert sv.valores[meio].mean().item() == pytest.approx(50.0, abs=1.5)
    assert ex.valores[meio].mean().item() == pytest.approx(50.0, abs=2.5)


def test_canion_contra_oke(clima):
    L, H, W = 400.0, 10.0, 20.0
    v = _variante([(*retangulo(-1, -1, 1, 1), "entorno"),
                   (*_parede(-L / 2, -W / 2, L / 2, 0, H, +1), "contexto"),
                   (*_parede(-L / 2, W / 2, L / 2, 0, H, -1), "contexto")])
    cena = CenaLote([v], clima, device="cpu")
    c = campos(cena, ["vistas.ceu_visivel", "vistas.exposicao_ceu"], "validacao", Cache())
    ref_svf = math.cos(math.atan(2 * H / W)) * 100
    assert c["vistas.ceu_visivel"].valores.mean().item() == pytest.approx(ref_svf, abs=1.5)
    assert c["vistas.exposicao_ceu"].valores.mean().item() == pytest.approx(50.0, abs=2.0)


def _sala_alta(com_vidro=True, contexto=False):
    """Sala 4 × 4 m de paredes muito altas (−20 a 20 m) e piso pequeno no meio: a faixa de ±30° dos olhos bate
    só nas paredes. Parede norte de vidro."""
    a, z0, z1 = 2.0, -20.0, 20.0
    partes = [(*_parede(-a, -a, a, z0, z1, -1), "fachada"),
              (*_parede_x(a, -a, a, z0, z1, +1), "fachada"),
              (*_parede_x(-a, -a, a, z0, z1, -1), "fachada"),
              (*_parede(-a, a, a, z0, z1, +1), "vidro" if com_vidro else "fachada"),
              (*retangulo(-0.2, -0.2, 0.2, 0.2), "piso"),
              (*retangulo(-30, -30, 30, 30, z=-25.0), "entorno")]
    if contexto:
        partes.append((*_parede(-200, 30, 200, -60, 60, -1), "contexto"))
    return _variante(partes)


def test_vista_externa(clima):
    cena = CenaLote([_sala_alta(), _sala_alta(False), _sala_alta(contexto=True)], clima, device="cpu")
    r = avaliar(cena, ["vistas.vista_externa"], "padrao", Cache())["vistas.vista_externa"]
    assert r[0].item() == pytest.approx(25.0, abs=2.0)      # 90° de 360° pelo vidro
    assert r[1].item() == pytest.approx(0.0, abs=1e-6)      # sem vidro
    assert r[2].item() == pytest.approx(0.0, abs=1e-6)      # vidro dando para um muro
    perto = CenaLote([_sala_alta(contexto=True)], clima, device="cpu", opcoes={"vistas": {"distancia": 10.0}})
    r = avaliar(perto, ["vistas.vista_externa"], "padrao", Cache())["vistas.vista_externa"]
    assert r[0].item() == pytest.approx(25.0, abs=2.0)      # o muro a 30 m fica além da distância


def test_alvos_atras_de_muro(clima):
    v = _variante([(*retangulo(-5, -5, 5, 5), "entorno"),
                   (*_parede(-100, -10, 100, 0, 10, +1), "contexto")])
    op = {"vistas": {"alvos": [[0.0, 20.0, 1.5], [0.0, -20.0, 1.5]]}}
    cena = CenaLote([v], clima, device="cpu", opcoes=op)
    r = avaliar(cena, ["vistas.alvo_visivel_entorno", "vistas.alvo_visivel_interno"], "rapido", Cache())
    assert r["vistas.alvo_visivel_entorno"].item() == pytest.approx(50.0)
    assert math.isnan(r["vistas.alvo_visivel_interno"].item())     # sem piso
    c = campos(cena, ["vistas.alvo_visivel"], "rapido", Cache())["vistas.alvo_visivel"]
    assert set(c.valores.tolist()) == {50.0}
    sem = avaliar(CenaLote([v], clima, device="cpu"), ["vistas.alvo_visivel_entorno"], "rapido", Cache())
    assert math.isnan(sem["vistas.alvo_visivel_entorno"].item())


def test_opcoes_do_protocolo():
    assert opcoes({"alvos": [[1, 2, 3]], "distancia": 50}) == {"alvos": [[1.0, 2.0, 3.0]], "distancia": 50.0}
    for ruim in ({"alvos": [[1, 2]]}, {"distancia": 0}, {"x": 1}):
        with pytest.raises(ValueError):
            opcoes(ruim)
