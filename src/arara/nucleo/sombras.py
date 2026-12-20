"""Sombras e trajetória solar para desenhar (onda 1 das funções do Jifto). Sem métrica: é o que o painel e
o GH desenham, como o Ladybug (sunpath) e as sombras animadas do Jifto.

- `trajetoria(local, ...)`: arcos diários (dia 21 de cada mês, ou os dias pedidos) e analemas (uma por hora
  cheia), em pontos sobre uma cúpula de raio `raio` em volta de `centro`. Usa a mesma posição solar do
  motor (nucleo/sol.py, validada contra o Ladybug).
- `sombra_contornos(variante, vetor_sol, ...)`: a sombra do projeto no plano z = `z` numa hora. Os
  triângulos são projetados no plano ao longo do raio de sol, rasterizados numa grade de passo `passo` e o
  contorno sai pelo marching squares (segmentos [[x, y, z], [x, y, z]]). O contorno das várias horas, com uma
  cor por hora, dá as sombras animadas.
"""
from __future__ import annotations

import math

import torch

from arara.nucleo.cena import CODIGO
from arara.nucleo.sol import posicao_solar

DIAS_MES = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _vetor(alt, az):
    a, z = torch.deg2rad(alt), torch.deg2rad(az)
    return torch.stack([torch.cos(a) * torch.sin(z), torch.cos(a) * torch.cos(z), torch.sin(a)], -1)


def trajetoria(local, dias=None, raio: float = 50.0, centro=(0.0, 0.0, 0.0), passo_min: int = 10) -> dict:
    """{"arcos": [{"mes", "dia", "pontos"}], "analemas": [{"hora", "pontos"}], "raio", "centro"}.
    `dias` = [(mês, dia), ...]; padrão: dia 21 de cada mês. Hora local padrão (sem horário de verão)."""
    dias = dias or [(m, 21) for m in range(1, 13)]
    c = torch.tensor(centro, dtype=torch.float64)
    arcos = []
    h = torch.arange(0, 24 * 60 + 1, passo_min, dtype=torch.float64) / 60.0
    for mes, dia in dias:
        s = posicao_solar(local.latitude, local.longitude, local.fuso, mes, dia, h)
        acima = s.altitude > 0
        if not bool(acima.any()):
            continue
        p = c + raio * _vetor(s.altitude[acima], s.azimute[acima])
        arcos.append({"mes": int(mes), "dia": int(dia), "pontos": p.tolist()})
    mes = torch.tensor([m + 1 for m, n in enumerate(DIAS_MES) for _ in range(n)], dtype=torch.float64)
    dia = torch.tensor([d + 1 for n in DIAS_MES for d in range(n)], dtype=torch.float64)
    analemas = []
    for hora in range(24):
        s = posicao_solar(local.latitude, local.longitude, local.fuso, mes, dia, torch.full_like(mes, hora))
        acima = s.altitude > 0
        if int(acima.sum()) < 2:
            continue
        analemas.append({"hora": hora, "pontos": (c + raio * _vetor(s.altitude[acima], s.azimute[acima])).tolist()})
    return {"arcos": arcos, "analemas": analemas, "raio": raio, "centro": list(centro)}


def _projetar(tri: torch.Tensor, sol: torch.Tensor, z: float) -> torch.Tensor:
    """Projeta (T, 3, 3) no plano z ao longo do raio de sol (o ponto anda para longe do sol)."""
    t = (tri[..., 2] - z) / sol[2]
    return tri[..., :2] - t[..., None] * sol[:2]


def sombra_mascara(tri2d: torch.Tensor, x0: float, y0: float, nx: int, ny: int, passo: float) -> torch.Tensor:
    """(ny, nx) bool: centros de célula dentro de algum triângulo (2D)."""
    xs = x0 + (torch.arange(nx, dtype=torch.float64) + 0.5) * passo
    ys = y0 + (torch.arange(ny, dtype=torch.float64) + 0.5) * passo
    P = torch.stack(torch.meshgrid(ys, xs, indexing="ij")[::-1], -1).reshape(-1, 2)     # (N, 2) x, y
    m = torch.zeros(P.shape[0], dtype=torch.bool)
    for i in range(0, tri2d.shape[0], 256):
        t = tri2d[i:i + 256]
        a, b, c = t[:, 0], t[:, 1], t[:, 2]

        def lado(p, q, r):   # sinal do produto vetorial (q − p) × (r − p), para cada ponto r
            return (q[:, None, 0] - p[:, None, 0]) * (r[None, :, 1] - p[:, None, 1]) - \
                   (q[:, None, 1] - p[:, None, 1]) * (r[None, :, 0] - p[:, None, 0])
        d1, d2, d3 = lado(a, b, P), lado(b, c, P), lado(c, a, P)
        neg = (d1 < 0) | (d2 < 0) | (d3 < 0)
        pos = (d1 > 0) | (d2 > 0) | (d3 > 0)
        m |= (~(neg & pos)).any(0)
    return m.reshape(ny, nx)


def contorno(mascara: torch.Tensor, x0: float, y0: float, passo: float, z: float = 0.0) -> list:
    """Marching squares sobre a máscara (1 dentro): segmentos do contorno em coordenadas do mundo."""
    m = torch.nn.functional.pad(mascara.to(torch.int64), (1, 1, 1, 1))
    ny, nx = m.shape
    seg = []
    # cantos da célula (i, j) da grade acolchoada: v0 (j, i), v1 (j, i+1), v2 (j+1, i+1), v3 (j+1, i)
    for j in range(ny - 1):
        for i in range(nx - 1):
            k = int(m[j, i]) | int(m[j, i + 1]) << 1 | int(m[j + 1, i + 1]) << 2 | int(m[j + 1, i]) << 3
            if k in (0, 15):
                continue
            # pontos médios das arestas: b (baixo), r (direita), t (cima), l (esquerda), em índices de centro
            b, r, t, l = (i + 0.5, j), (i + 1, j + 0.5), (i + 0.5, j + 1), (i, j + 0.5)
            pares = {1: [(l, b)], 2: [(b, r)], 3: [(l, r)], 4: [(r, t)], 5: [(l, t), (b, r)], 6: [(b, t)],
                     7: [(l, t)], 8: [(t, l)], 9: [(b, t)], 10: [(b, l), (t, r)], 11: [(t, r)], 12: [(r, l)],
                     13: [(r, b)], 14: [(b, l)]}[k]
            for p, q in pares:
                seg.append([[x0 + (p[0] - 0.5) * passo, y0 + (p[1] - 0.5) * passo, z],
                            [x0 + (q[0] - 0.5) * passo, y0 + (q[1] - 0.5) * passo, z]])
    return seg


def sombra_contornos(variante, vetor_sol, passo: float = 0.5, z: float = 0.0, rotulos=None) -> dict:
    """{"segmentos", "area"} da sombra do projeto (fachada, vidro, cobertura por padrão) no plano z."""
    sol = torch.as_tensor(vetor_sol, dtype=torch.float64)
    if float(sol[2]) <= 0:
        return {"segmentos": [], "area": 0.0}
    rot = rotulos or ("fachada", "vidro", "cobertura")
    sel = torch.zeros(variante.faces.shape[0], dtype=torch.bool)
    for r in rot:
        sel |= variante.rotulos == CODIGO[r]
    if not bool(sel.any()):
        return {"segmentos": [], "area": 0.0}
    tri = variante.vertices.double()[variante.faces[sel]]
    t2 = _projetar(tri, sol / sol.norm(), z)
    x0, y0 = float(t2[..., 0].min()) - passo, float(t2[..., 1].min()) - passo
    nx = math.ceil((float(t2[..., 0].max()) + passo - x0) / passo)
    ny = math.ceil((float(t2[..., 1].max()) + passo - y0) / passo)
    m = sombra_mascara(t2, x0, y0, nx, ny, passo)
    return {"segmentos": contorno(m, x0, y0, passo, z), "area": float(m.sum()) * passo ** 2}


def sombras_da_cena(cena, horas, passo: float = 0.5, z: float = 0.0) -> list:
    """Para cada variante, os contornos nas horas pedidas (índices do EPW, sol acima do horizonte)."""
    from arara.nucleo.sol import posicao_solar_clima
    sol = posicao_solar_clima(cena.clima)
    vs = sol.vetores
    saida = []
    for v in cena.variantes:
        por_hora = []
        for h in horas:
            if float(sol.altitude[h]) <= 0:
                continue
            r = sombra_contornos(v, vs[h], passo, z)
            por_hora.append({"hora": int(h), "mes": int(cena.clima.mes[h]), "dia": int(cena.clima.dia[h]),
                             "hora_local": float(cena.clima.hora_meio[h]), **r})
        saida.append(por_hora)
    return saida
