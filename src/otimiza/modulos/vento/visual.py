"""Visualização do vento (5a6; regras em docs/decisoes/5-vento-ia.md): setas a 1,5 m, linhas de corrente e
cortes (horizontal e vertical) de UMA direção da rosa, a partir do campo médio 3D (`simular_media(...,
campo3d=True)`). Tudo sai como triângulos (mundo, m) e um valor por triângulo = |u| ÷ u_ref (o módulo
multiplica pelo vento local do setor para dar m/s).

Coordenadas: o túnel é girado (o vento corre em +x); `celulas` leva metros do túnel a células fracionárias
(centro da célula i em origem + (i + ½)·passo; camada k em z_chão + (k − ½)·passo), `para_mundo` desfaz o
giro de posições E de vetores."""
from __future__ import annotations

import math

import numpy as np
import torch

from otimiza.modulos.vento import dominio
from otimiza.modulos.vento.tunel_warp import Z_PEDESTRE
from otimiza.nucleo.cena import CODIGO

NOMES = ("setas", "linhas_corrente", "corte_horizontal", "corte_vertical")
LIMITE_TRIANGULOS = 200_000
SEMENTES = (15, 8)              # linhas: na largura × na altura
PASSO_LINHA = 0.5               # células
MAX_PASSOS = 4000
U_MIN = 1e-3                    # |u|/u_ref abaixo disso: a linha para
Z_SETAS = 0.15                  # m acima do chão
_PROJETO = ("fachada", "vidro", "cobertura")


# ---------------------------------------------------------------- coordenadas
def para_mundo(p, direcao: float) -> np.ndarray:
    """Desfaz `dominio.girar` em posições ou vetores (..., ≥ 2): só x e y giram."""
    t = math.radians(direcao)
    phi = -math.atan2(-math.cos(t), -math.sin(t))
    c, s = math.cos(phi), math.sin(phi)
    p = np.asarray(p, dtype=np.float64)
    out = p.copy()
    out[..., 0] = c * p[..., 0] + s * p[..., 1]
    out[..., 1] = -s * p[..., 0] + c * p[..., 1]
    return out


def celulas(t: dominio.Tunel, g: np.ndarray) -> np.ndarray:
    """(N, 3) metros do túnel (z absoluto) → célula fracionária."""
    return np.stack([(g[:, 0] - t.origem[0]) / t.passo - 0.5, (g[:, 1] - t.origem[1]) / t.passo - 0.5,
                     (g[:, 2] - t.origem[2]) / t.passo + 0.5], 1)


def metros(t: dominio.Tunel, f: np.ndarray) -> np.ndarray:
    return np.stack([t.origem[0] + (f[:, 0] + 0.5) * t.passo, t.origem[1] + (f[:, 1] + 0.5) * t.passo,
                     t.origem[2] + (f[:, 2] - 0.5) * t.passo], 1)


def vertices_projeto(v) -> np.ndarray:
    """(n, 3) vértices das faces do projeto (fachada, vidro, cobertura; sem elas, todas), mundo."""
    proj = torch.zeros_like(v.rotulos, dtype=torch.bool)
    for r in _PROJETO:
        proj |= v.rotulos == CODIGO[r]
    if not bool(proj.any()):
        proj[:] = True
    return v.vertices[v.faces[proj].reshape(-1)].detach().cpu().double().numpy()


def caixa(t: dominio.Tunel, vp: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(lo, hi) da caixa do projeto no túnel (m; z absoluto)."""
    g = dominio.girar(vp, t.direcao)
    return g.min(0), g.max(0)


# ---------------------------------------------------------------- amostragem
def trilinear(F: np.ndarray, f: np.ndarray) -> np.ndarray:
    """(N, C) campo (nx, ny, nz, C) nas células fracionárias `f`, em float64."""
    n = np.array(F.shape[:3])
    i0 = np.clip(np.floor(f).astype(int), 0, n - 2)
    a = np.clip(f - i0, 0.0, 1.0)
    out = np.zeros((len(f), F.shape[3]))
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                w = (a[:, 0] if dx else 1 - a[:, 0]) * (a[:, 1] if dy else 1 - a[:, 1]) * (a[:, 2] if dz else 1 - a[:, 2])
                out += w[:, None] * F[i0[:, 0] + dx, i0[:, 1] + dy, i0[:, 2] + dz].astype(np.float64)
    return out


def bilinear(c: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Como `modulo._bilinear`, também para campos (nx, ny, C)."""
    i0 = np.clip(np.floor(f).astype(int), 0, np.array(c.shape[:2]) - 2)
    a = np.clip(f - i0, 0.0, 1.0)
    ax, ay = (a[:, 0], a[:, 1]) if c.ndim == 2 else (a[:, :1], a[:, 1:2])
    return ((1 - ax) * (1 - ay) * c[i0[:, 0], i0[:, 1]] + ax * (1 - ay) * c[i0[:, 0] + 1, i0[:, 1]]
            + (1 - ax) * ay * c[i0[:, 0], i0[:, 1] + 1] + ax * ay * c[i0[:, 0] + 1, i0[:, 1] + 1])


def solido_em(t: dominio.Tunel, sol: np.ndarray, f: np.ndarray) -> np.ndarray:
    """(N,) a célula mais próxima é sólida, a fantasma do chão ou fora do túnel."""
    c = np.rint(f).astype(int)
    n = np.array(t.forma)
    fora = ((c < 0) | (c > n - 1)).any(1) | (c[:, 2] < 1)
    c = np.clip(c, 0, n - 1)
    return fora | sol[c[:, 0], c[:, 1], c[:, 2]]


def plano_horizontal(t: dominio.Tunel, u: np.ndarray, z: float) -> np.ndarray:
    """(nx, ny, 2) u horizontal na altura z (m acima do chão), interpolada entre camadas como o K."""
    fz = z / t.passo + 0.5
    k0 = max(1, int(math.floor(fz)))
    w1 = min(max(fz - k0, 0.0), 1.0)
    return (1 - w1) * u[:, :, k0, :2].astype(np.float64) + w1 * u[:, :, k0 + 1, :2].astype(np.float64)


def _ij(t: dominio.Tunel, pontos: np.ndarray) -> np.ndarray:
    return celulas(t, dominio.girar(pontos, t.direcao))[:, :2]


def valores_horizontais(t: dominio.Tunel, u: np.ndarray, z: float, pontos: np.ndarray) -> np.ndarray:
    """(N,) |u horizontal| ÷ u_ref nos pontos do mundo, como o K (módulo por célula, depois bilinear)."""
    return bilinear(np.linalg.norm(plano_horizontal(t, u, z), axis=-1), _ij(t, pontos))


def vetores_horizontais(t: dominio.Tunel, u: np.ndarray, z: float, pontos: np.ndarray):
    """((N, 2) u horizontal no mundo, (N,) módulo como em `valores_horizontais`)."""
    vet = bilinear(plano_horizontal(t, u, z), _ij(t, pontos))
    return para_mundo(vet, t.direcao), valores_horizontais(t, u, z, pontos)


def _perto_de_solido(t: dominio.Tunel, sol: np.ndarray, f: np.ndarray, z: float) -> np.ndarray:
    """(N,) sólido na célula mais próxima ou nas 8 vizinhas, na camada de z (como o pedestre)."""
    k = max(1, int(math.floor(z / t.passo + 0.5)))
    s = sol[:, :, k]
    nx, ny = s.shape
    c = np.rint(f).astype(int)
    fora = (c[:, 0] < 1) | (c[:, 0] > nx - 2) | (c[:, 1] < 1) | (c[:, 1] > ny - 2)
    c = np.clip(c, 1, [nx - 2, ny - 2])
    perto = np.zeros(len(f), bool)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            perto |= s[c[:, 0] + di, c[:, 1] + dj]
    return perto | fora


def _grade(vp: np.ndarray, passo: float, maximo: int, z: float) -> tuple[np.ndarray, float]:
    """Grade do mundo sobre a caixa do projeto ampliada em H (como o pedestre), com no máximo `maximo`
    pontos (o passo dobra até caber)."""
    lo, hi = vp.min(0), vp.max(0)
    h = float(hi[2] - lo[2])
    while True:
        xs = np.arange(lo[0] - h, hi[0] + h + 1e-9, passo)
        ys = np.arange(lo[1] - h, hi[1] + h + 1e-9, passo)
        if xs.size * ys.size <= maximo:
            break
        passo *= 2
    gx, gy = np.meshgrid(xs, ys, indexing="ij")
    return np.stack([gx.ravel(), gy.ravel(), np.full(gx.size, z)], 1), passo


def _quadrados(centros: np.ndarray, du: np.ndarray, dv: np.ndarray) -> np.ndarray:
    """(2N, 3, 3) dois triângulos por quadrado de centro c e semi-lados du, dv (vetores (3,))."""
    c = [centros - du - dv, centros + du - dv, centros + du + dv, centros - du + dv]
    return np.stack([np.stack([c[0], c[1], c[2]], 1), np.stack([c[0], c[2], c[3]], 1)], 1).reshape(-1, 3, 3)


# ---------------------------------------------------------------- cortes
def corte_horizontal(t: dominio.Tunel, u: np.ndarray, z: float, vp: np.ndarray):
    sol = t.solido.cpu().numpy()
    pontos, passo = _grade(vp, t.passo, LIMITE_TRIANGULOS // 2, t.origem[2] + z)
    k = max(1, int(round(z / t.passo + 0.5)))
    c = np.clip(np.rint(_ij(t, pontos)).astype(int), 0, np.array(t.forma[:2]) - 1)
    ok = ~sol[c[:, 0], c[:, 1], min(k, t.forma[2] - 1)]
    pontos = pontos[ok]
    val = valores_horizontais(t, u, z, pontos)
    h = passo / 2
    return _quadrados(pontos, np.array([h, 0, 0]), np.array([0, h, 0])), np.repeat(val, 2)


def _coluna_z(t: dominio.Tunel) -> np.ndarray:
    """Centros das camadas de ar até 2H (m acima do chão)."""
    k = np.arange(1, t.forma[2] - 1)
    z = (k - 0.5) * t.passo
    return z[z <= 2 * t.altura]


def perfil_vertical(t: dominio.Tunel, u: np.ndarray, cx) -> tuple[np.ndarray, np.ndarray]:
    """(z acima do chão, |u| ÷ u_ref) na coluna do centro da caixa `cx` (túnel)."""
    lo, hi = cx
    z = _coluna_z(t)
    g = np.stack([np.full(z.size, (lo[0] + hi[0]) / 2), np.full(z.size, (lo[1] + hi[1]) / 2), t.origem[2] + z], 1)
    return z, np.linalg.norm(trilinear(u, celulas(t, g)), axis=1)


def corte_vertical(t: dominio.Tunel, u: np.ndarray, cx):
    """Plano no sentido do vento pelo centro da caixa, de 2H antes a 4H depois, do chão a 2H."""
    lo, hi = cx
    H = t.altura
    xs = t.x().numpy()
    xs = xs[(xs >= lo[0] - 2 * H) & (xs <= hi[0] + 4 * H)]
    z = _coluna_z(t)
    gx, gz = np.meshgrid(xs, t.origem[2] + z, indexing="ij")
    g = np.stack([gx.ravel(), np.full(gx.size, (lo[1] + hi[1]) / 2), gz.ravel()], 1)
    f = celulas(t, g)
    ok = ~solido_em(t, t.solido.cpu().numpy(), f)
    g, f = g[ok], f[ok]
    val = np.linalg.norm(trilinear(u, f), axis=1)
    h = t.passo / 2
    tri = _quadrados(g, np.array([h, 0, 0]), np.array([0, 0, h]))
    return para_mundo(tri, t.direcao), np.repeat(val, 2)


# ---------------------------------------------------------------- setas
def seta(p: np.ndarray, d: np.ndarray, comp: np.ndarray) -> np.ndarray:
    """(3N, 3, 3) setas chatas (haste 2 triângulos + ponta 1) centradas em p (N, 3), sentido d (N, 2,
    unitário), comprimento `comp` (N,)."""
    d3 = np.concatenate([d, np.zeros((len(d), 1))], 1)
    n3 = np.stack([-d[:, 1], d[:, 0], np.zeros(len(d))], 1)
    L = comp[:, None]
    cauda = p - d3 * L / 2
    base = cauda + d3 * 0.65 * L
    ponta = p + d3 * L / 2
    a, b = cauda - n3 * 0.06 * L, cauda + n3 * 0.06 * L
    c, e = base + n3 * 0.06 * L, base - n3 * 0.06 * L
    h1, h2 = base - n3 * 0.2 * L, base + n3 * 0.2 * L
    return np.stack([np.stack([a, b, c], 1), np.stack([a, c, e], 1), np.stack([h1, h2, ponta], 1)], 1).reshape(-1, 3, 3)


def setas(t: dominio.Tunel, u: np.ndarray, vp: np.ndarray):
    sol = t.solido.cpu().numpy()
    pontos, espaco = _grade(vp, 2 * t.passo, LIMITE_TRIANGULOS // 3, t.origem[2] + Z_SETAS)
    pontos = pontos[~_perto_de_solido(t, sol, _ij(t, pontos), Z_PEDESTRE)]
    vet, mod = vetores_horizontais(t, u, Z_PEDESTRE, pontos)
    nv = np.linalg.norm(vet, axis=1)
    d = vet / np.maximum(nv, 1e-30)[:, None]
    comp = 0.9 * espaco * mod / max(float(mod.max(initial=0.0)), 1e-30)
    return seta(pontos, d, comp), np.repeat(mod, 3)


# ---------------------------------------------------------------- linhas de corrente
def integrar(campo, sementes: np.ndarray, h: float, n_max: int, parar, u_min: float = 0.0) -> list[np.ndarray]:
    """Linhas de corrente por RK2 (ponto médio) na DIREÇÃO do campo, passo `h` em comprimento. Uma linha
    para quando |u| ≤ `u_min` ou quando o ponto novo cumpre `parar(pontos) -> (N,) bool` (ele não entra)."""
    x = np.asarray(sementes, dtype=np.float64).copy()
    S = len(x)
    traj = np.full((n_max + 1, S, 3), np.nan)
    traj[0] = x
    n = np.ones(S, int)
    vivo = np.ones(S, bool)

    def direcao(v):
        m = np.linalg.norm(v, axis=1)
        return v / np.maximum(m, 1e-300)[:, None], m

    for passo in range(1, n_max + 1):
        idx = np.nonzero(vivo)[0]
        if not idx.size:
            break
        p = x[idx]
        d1, m1 = direcao(campo(p))
        d2, m2 = direcao(campo(p + 0.5 * h * d1))
        novo = p + h * d2
        para = (m1 <= u_min) | (m2 <= u_min) | parar(novo)
        vivo[idx[para]] = False
        seg = idx[~para]
        x[seg] = novo[~para]
        traj[passo, seg] = novo[~para]
        n[seg] += 1
    return [traj[:n[s], s] for s in range(S)]


def linhas_corrente(t: dominio.Tunel, u: np.ndarray, cx) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """Linhas (células fracionárias) e |u| ÷ u_ref em cada ponto. Sementes 15 × 8 num plano perpendicular ao
    vento 1,5H antes do projeto (largura + H, de 0,1H a 1,2H); região de 2H antes a 6H depois."""
    lo, hi = cx
    H = t.altura
    ys = np.linspace(lo[1] - H / 2, hi[1] + H / 2, SEMENTES[0])
    zs = t.origem[2] + np.linspace(0.1 * H, 1.2 * H, SEMENTES[1])
    gy, gz = np.meshgrid(ys, zs, indexing="ij")
    g = np.stack([np.full(gy.size, lo[0] - 1.5 * H), gy.ravel(), gz.ravel()], 1)
    x_min = (lo[0] - 2 * H - t.origem[0]) / t.passo - 0.5
    x_max = (hi[0] + 6 * H - t.origem[0]) / t.passo - 0.5
    sol = t.solido.cpu().numpy()
    linhas = integrar(lambda f: trilinear(u, f), celulas(t, g), PASSO_LINHA, MAX_PASSOS,
                      lambda f: solido_em(t, sol, f) | (f[:, 0] < x_min) | (f[:, 0] > x_max), U_MIN)
    return linhas, [np.linalg.norm(trilinear(u, l), axis=1) for l in linhas]


def tubos(linhas: list[np.ndarray], valores: list[np.ndarray], raio: float, passo_pontos: int = 2,
          limite: int = LIMITE_TRIANGULOS) -> tuple[np.ndarray, np.ndarray]:
    """Tubos de seção triangular (6 triângulos por trecho) ao longo das linhas (mundo, m); um ponto a cada
    `passo_pontos`, que dobra até caber em `limite` triângulos."""
    k = max(1, passo_pontos)

    def indices(n, k):
        i = list(range(0, n, k))
        if n > 1 and i[-1] != n - 1:
            i.append(n - 1)
        return i

    while sum(6 * max(len(indices(len(l), k)) - 1, 0) for l in linhas) > limite and k < 1 << 20:
        k *= 2
    tris, vals = [], []
    ang = np.radians([0.0, 120.0, 240.0])
    for l, v in zip(linhas, valores):
        i = indices(len(l), k)
        if len(i) < 2:
            continue
        P, V = l[i], v[i]
        tg = np.gradient(P, axis=0)
        tg /= np.maximum(np.linalg.norm(tg, axis=1), 1e-30)[:, None]
        nrm = np.cross(tg, [0.0, 0.0, 1.0])
        fraco = np.linalg.norm(nrm, axis=1) < 1e-6
        nrm[fraco] = np.cross(tg[fraco], [1.0, 0.0, 0.0])
        nrm /= np.linalg.norm(nrm, axis=1)[:, None]
        bn = np.cross(tg, nrm)
        R = P[:, None] + raio * (np.cos(ang)[None, :, None] * nrm[:, None] + np.sin(ang)[None, :, None] * bn[:, None])
        for j in range(3):
            a, b = R[:-1, j], R[:-1, (j + 1) % 3]
            c, d = R[1:, j], R[1:, (j + 1) % 3]
            tris += [np.stack([a, b, d], 1), np.stack([a, d, c], 1)]
            vm = (V[:-1] + V[1:]) / 2
            vals += [vm, vm]
    if not tris:
        return np.zeros((0, 3, 3)), np.zeros(0)
    return np.concatenate(tris), np.concatenate(vals)


# ---------------------------------------------------------------- um campo
def setor(rs, op: dict | None) -> int:
    """Setor da visualização: o de centro mais próximo de `visual_direcao`; sem ela, o mais frequente."""
    d = (op or {}).get("visual_direcao")
    if d is None:
        return int(torch.argmax(rs.frequencia))
    dist = torch.remainder(rs.centros.double() - float(d) + 180.0, 360.0) - 180.0
    return int(torch.argmin(dist.abs()))


def campo(nome: str, t: dominio.Tunel, sim: dict, v, z_corte: float = Z_PEDESTRE, instantaneo: bool = False,
          espessura: float | None = None):
    """(triângulos (M, 3, 3) no mundo, valores (M,) = |u| ÷ u_ref) do campo visual `nome`. `espessura`: diâmetro
    dos tubos das linhas (m; padrão 0,3 passo)."""
    um = np.asarray(sim["u"].cpu() if torch.is_tensor(sim["u"]) else sim["u"])
    vp = vertices_projeto(v)
    cx = caixa(t, vp)
    if nome == "setas":
        return setas(t, um, vp)
    if nome == "linhas_corrente":
        linhas, vals = linhas_corrente(t, um, cx)
        mundo = [para_mundo(metros(t, l), t.direcao) for l in linhas]
        return tubos(mundo, vals, (espessura if espessura else 0.3 * t.passo) / 2)
    uc = sim["u_inst"] if instantaneo else sim["u"]
    uc = np.asarray(uc.cpu() if torch.is_tensor(uc) else uc)
    if nome == "corte_horizontal":
        return corte_horizontal(t, uc, z_corte, vp)
    if nome == "corte_vertical":
        return corte_vertical(t, uc, cx)
    raise KeyError(nome)
