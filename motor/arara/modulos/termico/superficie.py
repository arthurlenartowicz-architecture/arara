"""Temperatura da superfície externa do chão (etapa 6b, função do Jifto "surface temperature").

Balanço de energia na face de cima de um chão semi-infinito (solo ou pavimento), hora a hora, com o calor
guardado desde os dias anteriores (aquecimento de 7 dias antes da hora pedida):

    C₀ dT₀/dt = α·G_abs + ε·L↓ − ε·σ·T₀⁴ − h_c·(T₀ − T_ar) − (k/Δz)(T₀ − T₁)

- G_abs: sol direto (DNI·sen h, só quando o ponto vê o sol) + céu difuso isotrópico (DHI × SVF) + o reflexo
  das obstruções (ρ_obst × GH × (1 − SVF));
- L↓ = SVF × IR do céu (EPW, "Horizontal Infrared Radiation") + (1 − SVF) × σ·T_ar⁴ (obstruções à
  temperatura do ar);
- h_c = 5,7 + 3,8·v (McAdams, W/m²K), com v = vento do EPW a 10 m levado a 1 m pela lei de potência (expoente
  0,25 de terreno suburbano: × 0,56);
- condução 1D em 25 nós até 2 m de profundidade (malha que engrossa para baixo), fundo adiabático;
  Euler implícito com sub-passos de 10 min e a radiação linearizada no passo (estável, sem limite de passo).

Material padrão: concreto/solo compactado, k = 1,3 W/mK, ρc = 1,9 MJ/m³K, α = 1 − 0,25 (o ρ do chão do UTCI)
e ε = 0,9; com acabamento (4g4), α e ε da biblioteca (NBR 15220-2).
"""
from __future__ import annotations

import math

import torch

SIGMA = 5.6697e-8
K_PADRAO = 1.3           # W/mK
RHO_C_PADRAO = 1.9e6     # J/m³K
EPS_PADRAO = 0.9
RHO_OBST = 0.2           # refletância solar média das obstruções (paredes vizinhas)
FATOR_VENTO = (1.0 / 10.0) ** 0.25   # 10 m → 1 m
DIAS_AQUECIMENTO = 7
SUB_PASSOS = 6           # por hora (10 min)
PROFUNDIDADE = 2.0       # m
N_NOS = 25


def malha(profundidade: float = PROFUNDIDADE, n: int = N_NOS, dz0: float = 0.005) -> torch.Tensor:
    """(n,) profundidades dos nós (0 = a superfície), com passos que crescem em razão geométrica."""
    # razão r com dz0·(rⁿ⁻¹ − 1)/(r − 1) = profundidade
    lo, hi = 1.0 + 1e-9, 2.0
    for _ in range(100):
        r = (lo + hi) / 2
        if dz0 * (r ** (n - 1) - 1) / (r - 1) > profundidade:
            hi = r
        else:
            lo = r
    dz = dz0 * r ** torch.arange(n - 1, dtype=torch.float64)
    return torch.cat([torch.zeros(1, dtype=torch.float64), torch.cumsum(dz, 0)])


def simular(q_abs: torch.Tensor, l_in: torch.Tensor, t_ar: torch.Tensor, h_c: torch.Tensor,
            eps: torch.Tensor, k=K_PADRAO, rho_c=RHO_C_PADRAO, t0: torch.Tensor | None = None,
            sub: int = SUB_PASSOS, z: torch.Tensor | None = None, radiacao: bool = True) -> torch.Tensor:
    """(S, H) temperatura da superfície (°C) no fim de cada hora.

    q_abs (S, H): sol absorvido (W/m², já × α); l_in (S, H): onda longa que chega (W/m²; só se `radiacao`);
    t_ar (H,) °C; h_c (H,) W/m²K; eps (S,). k e rho_c: números ou (S,). t0 (S,): temperatura inicial do chão
    inteiro (padrão: a média do ar). `radiacao=False` tira a troca de onda longa (para o teste analítico)."""
    dev = q_abs.device
    S, H = q_abs.shape
    z = malha().to(dev) if z is None else z.to(dev)
    n = z.numel()
    k = torch.as_tensor(k, dtype=torch.float64, device=dev).expand(S)[:, None]
    rc = torch.as_tensor(rho_c, dtype=torch.float64, device=dev).expand(S)[:, None]
    dz = z[1:] - z[:-1]                                         # (n−1,)
    g = k / dz[None, :]                                         # (S, n−1) condutâncias W/m²K
    vol = torch.zeros(n, dtype=torch.float64, device=dev)
    vol[:-1] += dz / 2
    vol[1:] += dz / 2
    cap = rc * vol[None, :]                                     # (S, n) J/m²K
    dt = 3600.0 / sub
    t = (t_ar.double().mean() if t0 is None else t0.double()).to(dev) * torch.ones(S, n, dtype=torch.float64,
                                                                                     device=dev)
    eps = eps.double().to(dev)
    # coeficientes fixos da tridiagonal (a: abaixo, c: acima da diagonal)
    a = torch.zeros(S, n, dtype=torch.float64, device=dev)
    c = torch.zeros(S, n, dtype=torch.float64, device=dev)
    a[:, 1:] = -g
    c[:, :-1] = -g
    b_fixo = cap / dt
    b_fixo[:, :-1] += g
    b_fixo[:, 1:] += g
    saida = torch.empty(S, H, dtype=torch.float64, device=dev)
    for h in range(H):
        ta, hc = float(t_ar[h]), float(h_c[h])
        q = q_abs[:, h].double()
        li = l_in[:, h].double() if radiacao else torch.zeros_like(q)
        for _ in range(sub):
            b = b_fixo.clone()
            d = cap / dt * t
            tk = t[:, 0] + 273.15
            if radiacao:
                hr = 4 * eps * SIGMA * tk ** 3
                d[:, 0] += q + eps * li - eps * SIGMA * tk ** 4 + hr * t[:, 0] + hc * ta
                b[:, 0] += hr + hc
            else:
                d[:, 0] += q + hc * ta
                b[:, 0] += hc
            t = _thomas(a, b, c, d)
        saida[:, h] = t[:, 0]
    return saida


def _thomas(a, b, c, d):
    """Resolve as tridiagonais (S, n) de uma vez (a[:, 0] e c[:, −1] não são usados)."""
    n = b.shape[1]
    cp = torch.empty_like(b)
    dp = torch.empty_like(b)
    cp[:, 0] = c[:, 0] / b[:, 0]
    dp[:, 0] = d[:, 0] / b[:, 0]
    for i in range(1, n):
        m = b[:, i] - a[:, i] * cp[:, i - 1]
        cp[:, i] = c[:, i] / m
        dp[:, i] = (d[:, i] - a[:, i] * dp[:, i - 1]) / m
    x = torch.empty_like(b)
    x[:, -1] = dp[:, -1]
    for i in range(n - 2, -1, -1):
        x[:, i] = dp[:, i] - cp[:, i] * x[:, i + 1]
    return x


def amplitude_periodica(q0: float, h: float, k: float, rho_c: float, periodo_s: float = 86400.0) -> float:
    """Amplitude (K) da temperatura da superfície de um sólido semi-infinito sob um fluxo q0·cos(ωt), com troca
    convectiva h para um ar a temperatura constante: |q0 / (h + √(ωkρc)·e^{iπ/4})| (Carslaw & Jaeger)."""
    w = 2 * math.pi / periodo_s
    y = math.sqrt(w * k * rho_c)
    return q0 / math.hypot(h + y / math.sqrt(2), y / math.sqrt(2))


def forcantes(clima, altitude, horas: torch.Tensor, vis_sol: torch.Tensor, svf: torch.Tensor,
              alfa: torch.Tensor):
    """(q_abs (S, H), l_in (S, H), t_ar (H,), h_c (H,)) nas horas pedidas (índices do EPW)."""
    dev = vis_sol.device
    sel = lambda nome: clima[nome].double()[horas].to(dev)   # noqa: E731
    dni, dhi, ir, ta, v = sel("dni"), sel("dhi"), sel("rad_infravermelha_horiz"), sel("temp_bulbo_seco"), \
        sel("vento_velocidade")
    sen_h = torch.sin(torch.deg2rad(altitude.double()[horas].to(dev))).clamp(min=0)
    gh = dhi + dni * sen_h
    svf = svf.double().to(dev)[:, None]
    q = alfa.double().to(dev)[:, None] * (dni * sen_h * vis_sol.double() + dhi * svf + RHO_OBST * gh * (1 - svf))
    l_in = svf * ir + (1 - svf) * SIGMA * (ta + 273.15) ** 4
    return q, l_in, ta, 5.7 + 3.8 * v * FATOR_VENTO
