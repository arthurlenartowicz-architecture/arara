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


FAIXAS = (0.0, 2.0, 4.0, 6.0, 8.0)   # m/s: limites inferiores das faixas da rosa (a última vai ao infinito)
TERRENOS = ("campo", "suburbio", "cidade")
CHAVES = ("terreno", "setores", "fracao_operavel", "visual_direcao", "corte_z", "instantaneo", "linhas_espessura")


def opcoes(d) -> dict:
    """Valida `cena.opcoes["vento"]` (protocolo, 5a5): terreno, setores (1–36), fracao_operavel (]0, 1]); 5a6
    (visualização): visual_direcao (graus, de onde o vento vem), corte_z (m acima do chão, > 0), instantaneo,
    linhas_espessura (m, diâmetro dos tubos das linhas de corrente, > 0)."""
    if not isinstance(d, dict):
        raise ValueError("'vento' deve ser um objeto {terreno, setores, fracao_operavel, ...}")
    extra = set(d) - set(CHAVES)
    if extra:
        raise ValueError(f"'vento' com chaves desconhecidas {sorted(extra)} (há: {', '.join(CHAVES)})")
    r = {}
    if d.get("terreno") is not None:
        if d["terreno"] not in TERRENOS:
            raise ValueError(f"vento.terreno deve ser um de {list(TERRENOS)}, não {d['terreno']!r}")
        r["terreno"] = d["terreno"]
    if d.get("setores") is not None:
        try:
            n = int(d["setores"])
        except (TypeError, ValueError):
            raise ValueError(f"vento.setores deve ser inteiro, não {d['setores']!r}") from None
        if not 1 <= n <= 36 or n != float(d["setores"]):
            raise ValueError(f"vento.setores deve ser inteiro de 1 a 36, não {d['setores']!r}")
        r["setores"] = n
    if d.get("fracao_operavel") is not None:
        try:
            f = float(d["fracao_operavel"])
        except (TypeError, ValueError):
            raise ValueError(f"vento.fracao_operavel deve ser número, não {d['fracao_operavel']!r}") from None
        if not 0 < f <= 1:
            raise ValueError(f"vento.fracao_operavel deve estar em ]0, 1], não {f}")
        r["fracao_operavel"] = f
    for k in ("visual_direcao", "corte_z", "linhas_espessura"):
        if d.get(k) is None:
            continue
        try:
            x = float(d[k])
        except (TypeError, ValueError):
            raise ValueError(f"vento.{k} deve ser número, não {d[k]!r}") from None
        if k != "visual_direcao" and not x > 0:
            raise ValueError(f"vento.{k} deve ser > 0 (m), não {x}")
        r[k] = x % 360.0 if k == "visual_direcao" else x
    if d.get("instantaneo") is not None:
        x = d["instantaneo"]
        if not isinstance(x, bool):
            raise ValueError(f"vento.instantaneo deve ser true ou false, não {x!r}")
        r["instantaneo"] = x
    return r


def setores(op: dict | None, nivel: str) -> int:
    return int((op or {}).get("setores") or SETORES[nivel])


def resumo(clima, n: int) -> dict:
    """Rosa do EPW para desenhar (detalhes "vento"): centros, frequência, vento médio a 10 m e
    frequência por faixa de velocidade (fração das horas do ano) em cada setor."""
    rs = rosa(clima, n)
    v = rs.v10
    lim = list(FAIXAS) + [float("inf")]
    ff = [[float(((rs.setor == s) & (v >= lim[k]) & (v < lim[k + 1])).sum()) / len(v)
           for k in range(len(FAIXAS))] for s in range(n)]
    media = [float(v[rs.setor == s].mean()) if bool((rs.setor == s).any()) else 0.0 for s in range(n)]
    return dict(centros=rs.centros.tolist(), frequencia=rs.frequencia.tolist(), v10_media=media,
                faixas=list(FAIXAS), frequencia_faixas=ff, calmaria=float((rs.setor < 0).double().mean()))
