"""Turbulência sintética na entrada do túnel (5a2, chão rugoso).

Sem turbulência chegando, o atrito da lei log no chão para a 1ª camada de ar: no vento real quem
repõe a quantidade de movimento perto do chão é o fluxo turbulento u'w' < 0 (ar rápido descendo,
lento subindo). Aqui se gera esse fluxo na entrada:

- **gerador de filtro digital** (Klein et al. 2003 no espaço; Xie & Castro 2008 no tempo): ruído gaussiano
  filtrado em y (periódico) e z (com o chão), filtro b_k ∝ exp(−π k²/(2n²)) → correlação gaussiana e escala
  integral n células (`filtro="vk"`: filtro cuja correlação é a de von Kármán, com a mesma escala integral e
  ~20× mais energia abaixo de 2n; 5-vento-ia.md, "turbulência de entrada: espectro"); no tempo, processo
  autorregressivo Ψ(t) = a·Ψ(t−1) + √(1−a²)·ψ(t), a = exp(−1/T), autocorrelação exp(−τ/T) e
  escala integral T passos (T = L_x/U(z), "turbulência congelada");
- **transformação de Lund** com o tensor da camada superficial neutra: σu, σv, σw = 2,39 / 1,92 /
  1,25·u* (Panofsky & Dutton 1984) e u'w' = −u*²; u* = o mesmo da lei log da entrada e do atrito;
- **escala integral** L_x = 100·(z/30)^0,5 m (AIJ, cargas de vento); em y e z, L_x(10 m)/3;
- entra como **força** num plano perto da entrada (`instalar`): Δu = U(z)·u'(t) a cada passo, isto
  é, o ar que leva 1/U passos para atravessar a célula sai dela com +u'. A entrada do XLB só impõe a
  velocidade normal, por isso a força e não o contorno.
"""
from __future__ import annotations

import math

import numpy as np
import torch
import torch.nn.functional as F
import warp as wp

from arara.modulos.vento import lbm
from arara.modulos.vento.dominio import KAPPA, RUGOSIDADE, U_TOPO, Z_REF, Tunel

SIGMAS = (2.39, 1.92, 1.25)    # σu, σv, σw em u* (camada superficial neutra; Panofsky & Dutton 1984)
X_PLANO = 2                    # plano da força, em células depois da entrada
TOPO_SEM = 0.8                 # acima de 0,8·z_topo a turbulência cai a zero (parede móvel no topo)


VK_C2 = 70.8 / (2 * math.pi) ** 2   # von Kármán 1D: S ∝ (1 + 70,8·(f·L/U)²)^(−5/6) = (1 + 1,793·(kL)²)^(−5/6)


def _filtro(n: float, device, tipo: str = "gauss", m_max: int | None = None) -> torch.Tensor:
    """Coeficientes do filtro digital para escala integral n células, soma dos quadrados = 1.
    "gauss": b_k ∝ exp(−π k²/(2n²)) (Klein et al. 2003), correlação gaussiana exp(−π r²/(4n²)).
    "vk": b = F⁻¹[√S], S(k) = (1 + 1,793·(k n)²)^(−5/6) (espectro 1D longitudinal de von Kármán, k em rad/célula),
    cortado em ±4n: a correlação do ruído filtrado é a de von Kármán, com escala integral ≈ n."""
    if tipo == "gauss":
        m = max(1, int(math.ceil(2 * n)))
        k = torch.arange(-m, m + 1, device=device, dtype=torch.float32)
        b = torch.exp(-math.pi * k * k / (2 * n * n))
        return b / b.square().sum().sqrt()
    if tipo != "vk":
        raise ValueError(f"filtro desconhecido: {tipo}")
    m = max(1, int(math.ceil(4 * n)))
    if m_max is not None:
        m = max(1, min(m, m_max))
    N = 1 << int(math.ceil(math.log2(max(64 * n, 4 * m + 4))))
    k = 2 * np.pi * np.fft.fftfreq(N)
    b = np.fft.fftshift(np.real(np.fft.ifft(np.sqrt((1 + VK_C2 * (k * n) ** 2) ** (-5 / 6)))))
    b = torch.as_tensor(b[N // 2 - m: N // 2 + m + 1], dtype=torch.float32, device=device)
    return b / b.square().sum().sqrt()


def escala_x(z) -> torch.Tensor:
    """Escala integral longitudinal (m) na altura z (m): 100·(z/30)^0,5 (AIJ)."""
    return 100.0 * (torch.as_tensor(z, dtype=torch.float64).clamp(min=0.5) / 30.0) ** 0.5


class Gerador:
    """Campo u' (3, ny, nz) que muda a cada `passo()`, com as estatísticas pedidas.

    sig: (σu, σv, σw) (nz,) ou escalares; uw: u'w' alvo (nz,) ou escalar; t_passos: escala integral
    no tempo (nz,), em passos; ny_f, nz_f: escalas integrais em y e z, em células; janela: (nz,)
    multiplica o resultado (zero na camada fantasma e no topo). `v_sem_media_y`: tira de v' a média em y
    de cada camada (o modo uniforme em y, que num túnel periódico em y não tem o que o freie e empurra o
    escoamento inteiro de lado) e reescala para manter σv (5-vento-ia.md, correções das falhas aceitas).
    `filtro`: "gauss" (como sempre) ou "vk" (correlação de von Kármán em y e z; ver `_filtro`). `t_vw`:
    escala no tempo de Ψ2 e Ψ3 (v e a parte própria de w) em relação à de u; 1,0 = a mesma (como sempre).
    Na turbulência isotrópica ^xL_v = ^xL_w = ½·^xL_u (5-vento-ia.md, "turbulência de entrada: espectro")."""

    def __init__(self, ny: int, nz: int, sig, uw, t_passos, ny_f: float, nz_f: float, janela,
                 semente: int = 0, device="cuda", v_sem_media_y: bool = False, filtro: str = "gauss",
                 t_vw: float = 1.0):
        def col(v):
            return torch.as_tensor(v, dtype=torch.float32, device=device).expand(nz).clone()

        su, sv, sw = (col(s) for s in sig)
        uw = col(uw)
        self.ny, self.nz, self.device = ny, nz, device
        # Lund: u' = a11·Ψ1; v' = a22·Ψ2; w' = a31·Ψ1 + a33·Ψ3 (só u'w' ≠ 0 fora da diagonal)
        a31 = uw / su
        self.a = torch.stack([su, sv, a31, (sw * sw - a31 * a31).clamp(min=0).sqrt()])  # (4, nz)
        t = col(t_passos).clamp(min=1.0)
        if t_vw != 1.0:                                     # (3, 1, nz): u, v, w com escalas próprias
            tv = (t * float(t_vw)).clamp(min=1.0)
            t = torch.stack([t, tv, tv]).view(3, 1, nz)
        self.decai = torch.exp(-1.0 / t)                    # (nz,) ou (3, 1, nz)
        self.novo = (1 - self.decai * self.decai).sqrt()
        self.by = _filtro(min(max(ny_f, 1.0), ny / 4), device, filtro, (ny - 1) // 2).view(1, 1, -1)
        self.bz = _filtro(min(max(nz_f, 1.0), nz / 4), device, filtro).view(1, 1, -1)
        # no chão e no topo o filtro em z fica cortado: normaliza pela soma dos quadrados que sobra
        um = torch.ones((1, 1, nz), device=device)
        self.norma_z = F.conv1d(um, self.bz.square(), padding=self.bz.shape[-1] // 2).view(nz).sqrt()
        self.janela = col(janela)
        # Var da média em y do campo filtrado (variância 1): (Σ b)²/ny (filtro circular em y)
        var_media = min(float(self.by.sum()) ** 2 / ny, 0.99)
        self.fator_v = 1.0 / math.sqrt(1.0 - var_media) if v_sem_media_y else None
        self.rng = torch.Generator(device=device).manual_seed(semente)
        self.psi = self._filtrado()                         # começa já com variância 1

    def _filtrado(self) -> torch.Tensor:
        r = torch.randn((3, self.ny, self.nz), device=self.device, generator=self.rng)
        my, mz = self.by.shape[-1] // 2, self.bz.shape[-1] // 2
        x = r.permute(0, 2, 1).reshape(-1, 1, self.ny)                  # filtra em y (periódico)
        x = F.conv1d(F.pad(x, (my, my), mode="circular"), self.by)
        x = x.view(3, self.nz, self.ny).permute(0, 2, 1).reshape(-1, 1, self.nz)   # filtra em z
        x = F.conv1d(x, self.bz, padding=mz).view(3, self.ny, self.nz)
        return x / self.norma_z

    def estado(self) -> dict:
        """Para salvar e retomar (checkpoint): o campo filtrado atual e o estado do sorteio."""
        return {"psi": self.psi.cpu(), "rng": self.rng.get_state()}

    def restaurar(self, e: dict):
        self.psi = e["psi"].to(self.device)
        self.rng.set_state(e["rng"])

    def passo(self) -> torch.Tensor:
        self.psi = self.decai * self.psi + self.novo * self._filtrado()
        p = self.psi
        p1 = p[1]
        if self.fator_v is not None:
            p1 = (p1 - p1.mean(0, keepdim=True)) * self.fator_v
        u = torch.stack([self.a[0] * p[0], self.a[1] * p1, self.a[2] * p[0] + self.a[3] * p[2]])
        return u * self.janela


def u_estrela(tunel: Tunel) -> float:
    """u* (unidades da grade) da lei log da entrada: U(z_topo) = U_TOPO."""
    z0 = RUGOSIDADE[tunel.terreno]
    return KAPPA * U_TOPO / math.log((tunel.z_topo + z0) / z0)


def alvo(tunel: Tunel) -> dict:
    """Estatísticas pedidas ao gerador, por camada (nz,): U, σu, σv, σw, u'w', T (passos), janela."""
    z = tunel.z()
    u = tunel.perfil(z).float()
    d = tunel.entrada_dados
    if d is not None:                 # perfil medido: σ e u'w' da tabela, na escala da grade
        esc = U_TOPO / float(d["U"][-1])
        zz = z.numpy()
        sig = [torch.as_tensor(np.interp(zz, d["z"], d[k]) * esc, dtype=torch.float32) for k in ("su", "sv", "sw")]
        uw = torch.as_tensor(np.interp(zz, d["z"], d["uw"]) * esc * esc, dtype=torch.float32)
        us = float(np.sqrt(max(-float(d["uw"][0]), 0.0)) * esc)
    else:
        us = u_estrela(tunel)
        sig = [s * us for s in SIGMAS]
        uw = -us * us
    lx = escala_x(z) / tunel.passo                                   # células
    t = (lx / u.double().clamp(min=1e-6)).float()
    janela = torch.ones_like(u)
    acima = z > TOPO_SEM * tunel.z_topo
    janela[acima] = torch.cos(0.5 * math.pi * ((z[acima] - TOPO_SEM * tunel.z_topo)
                                               / ((1 - TOPO_SEM) * tunel.z_topo)).clamp(max=1)).float() ** 2
    janela[0] = 0                     # fantasma
    janela[-1] = 0                    # topo (parede móvel)
    lyz = float(escala_x(Z_REF)) / 3 / tunel.passo
    return {"U": u, "sig": sig, "uw": uw, "T": t, "janela": janela, "l_yz": lyz, "u_estrela": us,
            "ganho": float(d.get("ganho", 1.0)) if d is not None else 1.0}


def instalar(sim: "lbm.Simulacao", tunel: Tunel, x: int = X_PLANO, semente: int = 0) -> Gerador:
    """Gancho depois de cada passo: no plano x, Δu = U(z)·u'(t) pela diferença exata (ρ não muda).
    Chame depois de `lbm.chao_deslizante` (o gancho entra antes do espelho do chão)."""
    _, ny, nz = tunel.forma
    a = alvo(tunel)
    dev = tunel.solido.device
    g = Gerador(ny, nz, a["sig"], a["uw"], a["T"], a["l_yz"], a["l_yz"], a["janela"], semente, dev)
    m = lbm._Momentos(sim, dev)
    mascara = wp.to_torch(sim.bc_mask)[0][x]
    escala = (a["ganho"] * a["U"].to(dev).view(1, -1) * (mascara == 0)).float()   # 0 fora do ar comum

    def forcar(s: "lbm.Simulacao"):
        f = wp.to_torch(s.f0)[:, x]                     # vista do plano: (q, ny, nz)
        rho, u = m.rho_u(f.float())
        m.somar_velocidade(f, rho, u, g.passo() * escala)

    sim.pos_passo.insert(0, forcar)
    return g
