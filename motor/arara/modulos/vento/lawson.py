"""Métricas de vento de pedestre (5a3) a partir de K por setor e do vento horário:
v(p, h) = K[setor(h), p]·V₁₀(h); calmaria (setor −1) = 0. Critério LDDC de Lawson:
sentar P(v > 4) < 5%; desconforto P(v > 10) ≥ 5%; inseguro P(v > 15) > 0,025% (P = fração das horas)."""
from __future__ import annotations

import torch


def velocidades(K: torch.Tensor, setor: torch.Tensor, v10: torch.Tensor) -> torch.Tensor:
    """(H, P) velocidade a 1,5 m em cada hora e ponto. K (S, P), setor (H,), v10 (H,)."""
    setor = setor.to(K.device)
    ativo = (setor >= 0).to(K.dtype)
    return K[setor.clamp(min=0)] * (ativo * v10.to(K.device, K.dtype))[:, None]


def pontos(K: torch.Tensor, setor: torch.Tensor, v10: torch.Tensor) -> dict[str, torch.Tensor]:
    """Valor (P,) de cada métrica por ponto; a média sobre os pontos é a métrica (`metricas`)."""
    v = velocidades(K, setor, v10)
    p4, p10, p15 = ((v > lim).to(v.dtype).mean(0) for lim in (4.0, 10.0, 15.0))
    setor = setor.to(K.device)
    freq = torch.stack([(setor == s).sum() for s in range(K.shape[0])]).to(K.dtype)
    return {
        "velocidade_pedestre": v.mean(0),
        "razao_velocidade": (freq[:, None] * K).sum(0) / freq.sum().clamp(min=1),
        "lawson_sentar": 100.0 * (p4 < 0.05).to(v.dtype),
        "lawson_desconforto": 100.0 * (p10 >= 0.05).to(v.dtype),
        "lawson_inseguro": 100.0 * (p15 > 0.00025).to(v.dtype),
    }


def metricas(K: torch.Tensor, setor: torch.Tensor, v10: torch.Tensor) -> dict[str, float]:
    return {k: float(x.mean()) for k, x in pontos(K, setor, v10).items()}
