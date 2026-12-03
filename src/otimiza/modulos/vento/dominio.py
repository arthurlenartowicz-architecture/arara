"""Túnel de vento virtual (5a2): gira a cena para a direção do vento, escolhe o passo da grade,
monta o domínio com as margens e voxeliza.

- Direção: a do EPW, de onde o vento **vem**, em graus a partir do norte, sentido horário. Gira-se a
  geometria (não o túnel) para o vento correr em +x no túnel; a face voltada para a direção de onde
  ele vem fica a barlavento (x pequeno).
- Domínio (COST 732 / AIJ; H = maior altura acima do chão): 5H antes, 15H depois, 5H de cada lado,
  6H de altura; se o bloqueio (área frontal ÷ seção do túnel) passar de 3%, os lados e o topo
  crescem até 3%.
- Passo: `rapido` H/10 (no mínimo 1 m), `padrao` H/20, `validacao` H/40.
- Perfil de entrada: lei de potência do EnergyPlus para o terreno (o mesmo do RC do `termico`):
  u(z) = u_topo·(z/z_topo)^a, com a velocidade do topo fixa na grade (`U_TOPO`): é ela que fica
  no contorno do topo, e um valor fixo deixa a assinatura do XLB sempre igual. Com o chão rugoso
  (`Tunel.chao = "rugoso"`), lei log com o z₀ do terreno (`RUGOSIDADE`).
- Camada 0 = fantasma do chão deslizante (abaixo do chão); o ar começa na camada 1.
- K (razão de velocidade) usa como referência a velocidade do perfil a 10 m (`u_ref`).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import torch

from otimiza.modulos.termico.rc import TERRENOS
from otimiza.modulos.vento.voxel import voxelizar

NIVEIS = {"rapido": 10, "padrao": 20, "validacao": 40}   # células por H
PASSO_MIN_RAPIDO = 1.0                                   # m
MARGENS = {"antes": 5.0, "depois": 15.0, "lados": 5.0, "altura": 6.0}  # em H
BLOQUEIO_MAX = 0.03
U_TOPO = 0.08          # velocidade no topo do túnel, unidades da grade (Mach ≈ 0,14)
Z_REF = 10.0           # m, altura da velocidade de referência (a do EPW)
MAX_CELULAS = 30_000_000   # ~7,5 GB em D3Q27 FP32 (≈ 250 B por célula)
KAPPA = 0.41               # constante de von Kármán
# rugosidade z₀ (m) de cada terreno, classes de Davenport revistas por Wieringa (Davenport et al.
# 2000; Wieringa et al. 2001, WMO-No. 8): campo = "aberto" 0,03; subúrbio = "muito rugoso" 0,5;
# cidade = "rasante" (skimming) 1,0
RUGOSIDADE = {"campo": 0.03, "suburbio": 0.5, "cidade": 1.0}


def girar(vertices: torch.Tensor | np.ndarray, direcao: float) -> np.ndarray:
    """Vértices girados em torno de z para o vento que vem de `direcao` (graus, do norte, horário)
    correr em +x."""
    v = np.asarray(vertices.cpu() if torch.is_tensor(vertices) else vertices, dtype=np.float64)
    t = math.radians(direcao)
    vai = (-math.sin(t), -math.cos(t))           # para onde o vento vai (x leste, y norte)
    phi = -math.atan2(vai[1], vai[0])            # giro que leva `vai` para +x
    c, s = math.cos(phi), math.sin(phi)
    out = v.copy()
    out[:, 0] = c * v[:, 0] - s * v[:, 1]
    out[:, 1] = s * v[:, 0] + c * v[:, 1]
    return out


def expoente(terreno: str) -> float:
    if terreno not in TERRENOS:
        raise ValueError(f"terreno deve ser um de {sorted(TERRENOS)}")
    return TERRENOS[terreno][0]


@dataclass
class Tunel:
    passo: float                 # m por célula
    origem: tuple[float, float, float]   # canto (x, y, z_chao) da grade, no sistema girado
    forma: tuple[int, int, int]
    solido: torch.Tensor         # (nx, ny, nz) bool
    altura: float                # H (m)
    direcao: float
    terreno: str
    nivel: str
    bloqueio: float
    info: dict = field(default_factory=dict)
    chao: str = "liso"           # "liso" (sem atrito, perfil de potência) | "rugoso" (lei log)
    turbulenta: bool = False     # turbulência sintética na entrada também no chão liso
    # perfil medido (ex.: AIJ): {"z": m, "U", "su", "sv", "sw": mesma unidade, "uw": unidade², "ganho"}
    entrada_dados: dict | None = None

    @property
    def celulas(self) -> int:
        return int(np.prod(self.forma))

    def z(self, device=None) -> torch.Tensor:
        """(nz,) altura de cada camada acima do chão (m). A camada 0 é o "fantasma" abaixo do chão
        (chão deslizante, ver `lbm.chao_deslizante`), em −½ passo; o ar começa na camada 1."""
        return (torch.arange(self.forma[2], device=device, dtype=torch.float64) - 0.5) * self.passo

    @property
    def fluido(self) -> torch.Tensor:
        """(nx, ny, nz) bool: células de ar (nem sólido, nem a camada fantasma)."""
        f = ~self.solido
        f[:, :, 0] = False
        return f

    def x(self, device=None) -> torch.Tensor:
        return self.origem[0] + (torch.arange(self.forma[0], device=device, dtype=torch.float64) + 0.5) * self.passo

    def y(self, device=None) -> torch.Tensor:
        return self.origem[1] + (torch.arange(self.forma[1], device=device, dtype=torch.float64) + 0.5) * self.passo

    @property
    def z_topo(self) -> float:
        return (self.forma[2] - 1.5) * self.passo   # centro da última camada (onde fica o topo)

    def perfil(self, z) -> torch.Tensor:
        """Velocidade do perfil de entrada (unidades da grade) na altura z (m acima do chão): lei de
        potência no chão liso, lei log (z₀ do terreno) no rugoso."""
        z = torch.as_tensor(z, dtype=torch.float64).clamp(min=1e-9)
        if self.entrada_dados is not None:
            d = self.entrada_dados
            u = np.interp(z.cpu().numpy(), d["z"], d["U"])      # constante fora da tabela
            return torch.as_tensor(U_TOPO * u / d["U"][-1], dtype=torch.float64)
        if self.chao == "rugoso":
            z0 = RUGOSIDADE[self.terreno]
            return U_TOPO * torch.log((z + z0) / z0) / math.log((self.z_topo + z0) / z0)
        return U_TOPO * (z / self.z_topo) ** expoente(self.terreno)

    def fator_atrito(self, camada: int = 1) -> float:
        """(κ / ln((z + z₀)/z₀))² no centro da `camada` (1 = 1ª de ar, z = ½ passo); ver
        `lbm.chao_rugoso`."""
        z0 = RUGOSIDADE[self.terreno]
        return (KAPPA / math.log(((camada - 0.5) * self.passo + z0) / z0)) ** 2

    @property
    def u_ref(self) -> float:
        """Velocidade do perfil a 10 m (referência de K), unidades da grade."""
        return float(self.perfil(Z_REF))


def montar_tunel(vertices, faces, direcao: float, nivel: str = "rapido", terreno: str = "cidade",
                 altura: float | None = None, z_chao: float | None = None, passo: float | None = None,
                 max_celulas: int = MAX_CELULAS, device: str = "cuda") -> Tunel:
    """Gira, dimensiona e voxeliza. `vertices`/`faces` = só a envoltória (ver
    `voxel.faces_envoltoria`). `altura` só é preciso sem geometria (túnel vazio, para testes)."""
    if nivel not in NIVEIS:
        raise ValueError(f"nível deve ser um de {sorted(NIVEIS)}")
    expoente(terreno)
    v = girar(vertices, direcao) if len(vertices) else np.zeros((0, 3))
    f = np.asarray(faces.cpu() if torch.is_tensor(faces) else faces, dtype=np.int64).reshape(-1, 3)
    usados = v[np.unique(f)] if f.size else np.zeros((0, 3))
    if z_chao is None:
        z_chao = float(usados[:, 2].min()) if len(usados) else 0.0
    if len(usados):
        lo, hi = usados.min(0), usados.max(0)
        h = float(hi[2] - z_chao)
    else:
        lo = hi = np.zeros(3)
        h = 0.0
    if altura is not None:
        h = float(altura)
    if h <= 0:
        raise ValueError("altura da geometria ≤ 0: informe `altura`")
    if passo is None:
        passo = h / NIVEIS[nivel]
        if nivel == "rapido":
            passo = max(passo, PASSO_MIN_RAPIDO)

    # voxeliza só a caixa da geometria (+1 célula) e depois cerca com as margens
    n_cx = [0, 0, 0]
    sol = None
    if len(usados):
        o_cx = (math.floor(lo[0] / passo) - 1) * passo, (math.floor(lo[1] / passo) - 1) * passo
        n_cx = [int(math.ceil((hi[0] - o_cx[0]) / passo)) + 1, int(math.ceil((hi[1] - o_cx[1]) / passo)) + 1,
                int(math.ceil(h / passo)) + 1]
        sol = voxelizar(v, f, (o_cx[0], o_cx[1], z_chao), passo, n_cx, z_chao=z_chao, device=device)
        frontal = float(sol.any(0).sum()) * passo * passo
    else:
        o_cx = (0.0, 0.0)
        frontal = 0.0

    def cel(m):  # margem em células
        return int(math.ceil(m * h / passo))

    antes, depois, lados, topo = cel(MARGENS["antes"]), cel(MARGENS["depois"]), cel(MARGENS["lados"]), \
        cel(MARGENS["altura"])
    ny = n_cx[1] + 2 * lados
    nz = max(topo, n_cx[2] + 2)      # camadas de ar (a fantasma entra depois)
    # bloqueio: cresce lados e topo na mesma proporção até ≤ 3%
    bloq = frontal / (ny * nz * passo * passo)
    if bloq > BLOQUEIO_MAX:
        k = math.sqrt(bloq / BLOQUEIO_MAX)
        ny_novo = int(math.ceil(ny * k))
        ny_novo += (ny_novo - n_cx[1]) % 2       # margens laterais iguais
        lados = (ny_novo - n_cx[1]) // 2
        ny = n_cx[1] + 2 * lados
        nz = int(math.ceil(nz * k))
        bloq = frontal / (ny * nz * passo * passo)
    nx = antes + n_cx[0] + depois
    nz += 1                          # camada fantasma do chão deslizante (z = 0)
    forma = (nx, ny, nz)
    celulas = nx * ny * nz
    if celulas > max_celulas:
        raise ValueError(f"túnel com {celulas / 1e6:.1f} milhões de células (limite {max_celulas / 1e6:.0f} M, "
                         f"~250 B/célula na GPU): use um nível mais grosso ou um entorno menor")
    solido = torch.zeros(forma, dtype=torch.bool, device=device)
    if sol is not None:
        nzc = min(n_cx[2], nz - 1)
        bloco = solido[antes:antes + n_cx[0], lados:lados + n_cx[1]]
        bloco[:, :, 1:1 + nzc] = sol[:, :, :nzc]
        bloco[:, :, 0] = sol[:, :, 0]   # fantasma sob a planta do prédio também é sólido
    origem = (o_cx[0] - antes * passo, o_cx[1] - lados * passo, z_chao)
    return Tunel(passo, origem, forma, solido, h, float(direcao), terreno, nivel, bloq,
                 {"frontal_m2": frontal, "celulas": celulas})
