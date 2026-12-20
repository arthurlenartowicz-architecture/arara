"""Métricas de vento de pedestre (5a3) a partir de K por setor e do vento horário:
v(p, h) = K[setor(h), p]·V₁₀(h); calmaria (setor −1) = 0. Critério LDDC de Lawson:
sentar P(v > 4) < 5%; desconforto P(v > 10) ≥ 5%; inseguro P(v > 15) > 0,025% (P = fração das horas).

Onda 1 das funções do Jifto: mais dois critérios sobre as mesmas velocidades horárias (média horária, sem
rajada; o Arara avalia a 1,5 m):
- LDDC/City of London (Lawson): classe A–E pelo primeiro limiar 2,5 / 4 / 6 / 8 m/s excedido em ≤ 5% das
  horas (A sentar sempre, B sentar às vezes, C ficar em pé, D caminhar, E desconfortável); segurança: P(v > 15)
  > 0,022% = inseguro. Sem a GEM (velocidade equivalente de rajada): o EPW não tem rajada.
- NEN 8100 (2006): classe A–E pela fração das horas com v > 5 m/s (< 2,5 / 5 / 10 / 20% / acima); passeio
  "bom" nas classes A e B; perigo: P(v > 15) ≥ 0,05% = risco limitado, ≥ 0,3% = perigoso. A norma usa 1,75 m.
Cada classe vira um número 1 (A) a 5 (E); a métrica é a média ponderada pela área."""
from __future__ import annotations

import torch

LDDC_LIMIARES = (2.5, 4.0, 6.0, 8.0)       # m/s, classes A–D (E = acima de 8 m/s em mais de 5%)
LDDC_EXCEDENCIA = 0.05
LDDC_SEGURANCA = (15.0, 0.00022)           # m/s, fração das horas (City of London)
NEN_LIMIAR = 5.0                           # m/s
NEN_FAIXAS = (0.025, 0.05, 0.10, 0.20)     # fração das horas com v > 5 m/s: limites de A–D
NEN_PERIGO = (15.0, 0.0005, 0.003)         # m/s; risco limitado ≥ 0,05%, perigoso ≥ 0,3%


def classe_lddc(v: torch.Tensor) -> torch.Tensor:
    """(P,) classe 1 (A) a 5 (E) do LDDC/City Lawson. v (H, P) m/s."""
    c = torch.full((v.shape[1],), 5.0, dtype=v.dtype, device=v.device)
    for i, lim in reversed(list(enumerate(LDDC_LIMIARES))):     # a menor classe que passa vence
        ok = (v > lim).to(v.dtype).mean(0) <= LDDC_EXCEDENCIA
        c = torch.where(ok, torch.full_like(c, i + 1.0), c)
    return c


def classe_nen8100(v: torch.Tensor) -> torch.Tensor:
    """(P,) classe 1 (A) a 5 (E) da NEN 8100 pela fração das horas com v > 5 m/s."""
    p = (v > NEN_LIMIAR).to(v.dtype).mean(0)
    return 1.0 + sum((p >= f).to(v.dtype) for f in NEN_FAIXAS)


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
        **criterios(v),
    }


def criterios(v: torch.Tensor) -> dict[str, torch.Tensor]:
    """LDDC/City Lawson e NEN 8100 por ponto (P,) a partir de v (H, P)."""
    lddc = classe_lddc(v)
    nen = classe_nen8100(v)
    p15 = (v > NEN_PERIGO[0]).to(v.dtype).mean(0)
    return {
        "lddc_classe": lddc,
        "lddc_desconforto": 100.0 * (lddc >= 5).to(v.dtype),
        "lddc_inseguro": 100.0 * ((v > LDDC_SEGURANCA[0]).to(v.dtype).mean(0) > LDDC_SEGURANCA[1]).to(v.dtype),
        "nen8100_classe": nen,
        "nen8100_passeio_bom": 100.0 * (nen <= 2).to(v.dtype),
        "nen8100_risco": 100.0 * (p15 >= NEN_PERIGO[1]).to(v.dtype),
        "nen8100_perigoso": 100.0 * (p15 >= NEN_PERIGO[2]).to(v.dtype),
    }


def metricas(K: torch.Tensor, setor: torch.Tensor, v10: torch.Tensor) -> dict[str, float]:
    return {k: float(x.mean()) for k, x in pontos(K, setor, v10).items()}
