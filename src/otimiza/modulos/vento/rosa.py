"""Rosa dos ventos do EPW (5a3): setores de 360/n graus centrados no norte (o setor 0 vai de
−180/n a +180/n). Horas com vento < `CALMARIA` m/s são calmaria (setor −1, sem direção)."""
from __future__ import annotations

from dataclasses import dataclass

import torch

CALMARIA = 0.5      # m/s
SETORES = {"rapido": 4, "padrao": 8, "validacao": 16}


@dataclass
class Rosa:
    centros: torch.Tensor      # (n,) graus a partir do norte, de onde o vento vem
    setor: torch.Tensor        # (8760,) índice do setor de cada hora; −1 = calmaria
    frequencia: torch.Tensor   # (n,) horas do setor ÷ total de horas
    v10: torch.Tensor          # (8760,) vento do EPW a 10 m (m/s)


def rosa(clima, n: int) -> Rosa:
    d = clima["vento_direcao"].double()
    v = clima["vento_velocidade"].double()
    largura = 360.0 / n
    s = (torch.remainder(d + largura / 2, 360.0) // largura).long()
    s[v < CALMARIA] = -1
    freq = torch.stack([(s == i).sum() for i in range(n)]).double() / len(s)
    return Rosa(torch.arange(n, dtype=torch.float64) * largura, s, freq, v)
