"""Motor A do sol_luz: radiação incidente, horas de sol, sombra no entorno, FV.

Mesmo método do Ladybug (LB Incident Radiation / LB Direct Sun Hours):
- o céu é um conjunto de direções (centros dos patches) com energia acumulada
  E_p (kWh/m², já inclui o sol direto repartido nos patches);
- radiação no sensor s = Σ_p visível(s, p) · max(0, n_s · v_p) · E_p
- horas de sol no sensor s = Σ_t visível(s, sol_t) · [n_s · sol_t > 0] · Δt

O solo entra como patches espelhados (abaixo do horizonte) com radiância
uniforme L_solo = ρ · G_horiz / π (Lambertiano), onde G_horiz é a global
horizontal do próprio céu. Sem reflexões entre edifícios (isso é o motor B).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import torch

from arara.nucleo.matriz_ceu import MatrizCeu
from arara.nucleo.raios import Cena

LOTE_SENSORES = 100_000  # limita a memória da matriz sensores × direções


@dataclass
class CeuDirecional:
    vetores: torch.Tensor  # (D, 3) direções (céu e, se houver, solo)
    energia: torch.Tensor  # (D,) kWh/m² acumulado no período, por direção
    n_ceu: int             # as primeiras n_ceu direções são do céu


def ceu_direcional(matriz: MatrizCeu, refletancia_solo: float = 0.2, horas=None,
                   modelo_solo: str = "lambertiano") -> CeuDirecional:
    """Transforma a matriz de céu em direções + energia acumulada.

    horas: máscara ou índices das horas a somar (padrão: o ano todo).
    modelo_solo:
      "lambertiano" — solo difuso uniforme, E_p = ρ · G_horiz · Ω_p / π (físico)
      "ladybug"     — como o LB Incident Radiation: cada patch de solo recebe
                      ρ · (Σ energia do céu) / n_patches. Dá ~15% menos nas
                      fachadas; usar só para comparar com o Ladybug.
    """
    L = matriz.total if horas is None else matriz.total[:, horas]
    ceu = matriz.ceu
    om = ceu.angulo_solido.to(L)
    v = ceu.vetores_raio.to(L)  # direções dos raios (centro de área), como o Ladybug
    energia_ceu = (L * om[:, None]).sum(dim=1) / 1000.0  # kWh/m²
    if refletancia_solo <= 0:
        return CeuDirecional(v, energia_ceu, ceu.n_patches)

    v_solo = v * torch.tensor([1.0, 1.0, -1.0], dtype=v.dtype, device=v.device)
    if modelo_solo == "lambertiano":
        g_horiz = (energia_ceu * v[:, 2]).sum()  # global horizontal acumulada, kWh/m²
        energia_solo = refletancia_solo * g_horiz / math.pi * om
    elif modelo_solo == "ladybug":
        energia_solo = torch.full_like(energia_ceu, refletancia_solo * energia_ceu.sum().item()
                                       / ceu.n_patches)
    else:
        raise ValueError(f"modelo_solo desconhecido: {modelo_solo}")
    return CeuDirecional(torch.cat([v, v_solo]), torch.cat([energia_ceu, energia_solo]), ceu.n_patches)


def radiacao_incidente(cena: Cena, pontos, normais, ceu: CeuDirecional, variante=None) -> torch.Tensor:
    """(S,) kWh/m² recebido por cada sensor no período."""
    dev = cena.device
    v = ceu.vetores.to(device=dev, dtype=torch.float32)
    e = ceu.energia.to(device=dev, dtype=torch.float32)
    saida = []
    for i in range(0, pontos.shape[0], LOTE_SENSORES):
        sl = slice(i, i + LOTE_SENSORES)
        var = variante[sl] if isinstance(variante, torch.Tensor) else variante
        n = normais[sl].to(device=dev, dtype=torch.float32)
        vis = cena.visibilidade(pontos[sl], v, variante=var)
        peso = (n @ v.T).clamp(min=0) * vis
        saida.append(peso @ e)
    return torch.cat(saida)


def horas_de_sol(cena: Cena, pontos, normais, vetores_sol, variante=None, horas_por_vetor=1.0):
    """(S,) horas de sol direto em cada sensor. vetores_sol (T, 3) apontam para o sol."""
    dev = cena.device
    vs = vetores_sol.to(device=dev, dtype=torch.float32)
    saida = []
    for i in range(0, pontos.shape[0], LOTE_SENSORES):
        sl = slice(i, i + LOTE_SENSORES)
        var = variante[sl] if isinstance(variante, torch.Tensor) else variante
        vis = cena.visibilidade(pontos[sl], vs, variante=var, normais=normais[sl])
        saida.append(vis.sum(dim=1).float() * horas_por_vetor)
    return torch.cat(saida)


def vsc(cena: Cena, pontos, normais, ceu, variante=None) -> torch.Tensor:
    """(S,) componente de céu vertical (VSC, BRE 209) em %: iluminância direta do céu CIE encoberto no
    plano do sensor ÷ iluminância horizontal do céu inteiro sem obstrução × 100. Só o céu (sem solo e sem
    reflexões); o máximo numa parede vertical sem obstrução é 39,6%. `ceu` = patches (nucleo/ceu.py)."""
    dev = cena.device
    v = ceu.vetores_raio.to(device=dev, dtype=torch.float32)
    alt = torch.deg2rad(ceu.altitude.to(device=dev, dtype=torch.float64))
    L = ((1 + 2 * torch.sin(alt)) / 3 * ceu.angulo_solido.to(device=dev, dtype=torch.float64)).float()
    e_h = float((L.double() * v[:, 2].double().clamp(min=0)).sum())
    saida = []
    for i in range(0, pontos.shape[0], LOTE_SENSORES):
        sl = slice(i, i + LOTE_SENSORES)
        var = variante[sl] if isinstance(variante, torch.Tensor) else variante
        n = normais[sl].to(device=dev, dtype=torch.float32)
        vis = cena.visibilidade(pontos[sl], v, variante=var)
        saida.append(((n @ v.T).clamp(min=0) * vis) @ L)
    return torch.cat(saida) / e_h * 100.0


def visibilidade_sol(cena: Cena, pontos, normais, vetores_sol, variante=None) -> torch.Tensor:
    """(S, T) bool: o sensor vê o sol t (vetores na ordem do tempo), em lotes de sensores."""
    vs = vetores_sol.to(device=cena.device, dtype=torch.float32)
    saida = []
    for i in range(0, pontos.shape[0], LOTE_SENSORES):
        sl = slice(i, i + LOTE_SENSORES)
        var = variante[sl] if isinstance(variante, torch.Tensor) else variante
        saida.append(cena.visibilidade(pontos[sl], vs, variante=var, normais=normais[sl]))
    return torch.cat(saida)


def ceu_visivel(cena: Cena, pontos, normais, ceu, variante=None) -> torch.Tensor:
    """(S,) fator de visão do céu (SVF, 0–1): Σ vis·cos·Ω / π sobre os patches do céu, com o π da própria
    discretização (Σ sen h·Ω), para o plano aberto dar 1. Parede vertical sem obstrução: 0,5 (o SkyView do
    Ladybug)."""
    dev = cena.device
    v = ceu.vetores_raio.to(device=dev, dtype=torch.float32)
    w = ceu.angulo_solido.to(device=dev, dtype=torch.float32)
    saida = []
    for i in range(0, pontos.shape[0], LOTE_SENSORES):
        sl = slice(i, i + LOTE_SENSORES)
        var = variante[sl] if isinstance(variante, torch.Tensor) else variante
        cos = (normais[sl].to(device=dev, dtype=torch.float32) @ v.T).clamp(min=0) * w
        vis = cena.visibilidade(pontos[sl], v, variante=var)
        saida.append((cos * vis).sum(1))
    return torch.cat(saida) / (v[:, 2].clamp(min=0) * w).sum()


# Classes de plantio pela luz do sol num dia (função do Jifto; limiares da horticultura, RHS: sol pleno
# = 6 h ou mais de sol direto, meia-sombra = 3 a 6 h, sombra = menos de 3 h).
PLANTIO = {1: "sol pleno", 2: "sol misto", 3: "meia-sombra", 4: "sombra aberta", 5: "sombra"}
SOL_PLENO_H = 6.0     # h de sol direto no dia
MEIA_SOMBRA_H = 3.0   # h
CEU_ABERTO = 0.5      # fração do céu vista (cosseno) para a sombra sem sol ser "aberta"
LACUNA_H = 0.5        # h: sombras mais curtas que isso (um poste, um galho) não partem a janela de sol


def classes_plantio(vis: torch.Tensor, passo_h: float, i_meio_dia: int, ceu: torch.Tensor) -> dict:
    """Classe de plantio (1–5, ver PLANTIO) de cada sensor a partir do sol visto ao longo do dia.

    vis (S, T) bool: sol visto em T instantes igualmente espaçados (passo_h horas, ordem do tempo, só com o
    sol acima do horizonte); i_meio_dia: o instante do meio-dia solar (maior altura do sol); ceu (S,): fração
    do céu vista (`ceu_visivel`). Regras, na ordem em que uma sobrepõe a outra:
      5 sombra         menos de 3 h de sol e pouco céu (ou algum sol, mas breve)
      4 sombra aberta  nenhum sol direto, mas céu aberto (≥ CEU_ABERTO), como ao sul de um prédio no hemisfério sul
      3 meia-sombra    3 h ou mais de sol (ou 6 h ou mais numa janela só, longe do meio-dia)
      2 sol misto      6 h ou mais, em duas ou mais janelas separadas
      1 sol pleno      a janela de sol que contém o meio-dia solar tem 6 h ou mais
    Janelas separadas por menos de LACUNA_H contam como uma. Devolve {"classe", "horas", "janelas",
    "janela_meio_dia"} (horas em h)."""
    vis = vis.bool()
    S, T = vis.shape
    dev = vis.device
    horas = vis.sum(1).double() * passo_h
    if T == 0:
        z = torch.zeros(S, dtype=torch.float64, device=dev)
        classe = torch.where(ceu.to(dev) >= CEU_ABERTO, 4, 5).long()
        return {"classe": classe, "horas": z, "janelas": z.long(), "janela_meio_dia": z}
    idx = torch.arange(T, device=dev).expand(S, T)
    ant = torch.where(vis, idx, torch.full_like(idx, -1)).cummax(dim=1).values
    prox = torch.where(vis, idx, torch.full_like(idx, T)).flip(1).cummin(dim=1).values.flip(1)
    lacuna = (prox - ant - 1).double() * passo_h
    cheio = vis | ((ant >= 0) & (prox < T) & (lacuna < LACUNA_H - 1e-9))
    inicio = cheio & ~torch.cat([torch.zeros(S, 1, dtype=torch.bool, device=dev), cheio[:, :-1]], 1)
    janelas = inicio.sum(1)
    rotulo = torch.cumsum(inicio.long(), 1) * cheio.long()            # 0 fora das janelas
    r_meio = rotulo[:, int(i_meio_dia)]
    na_meio = (rotulo == r_meio[:, None]) & (r_meio[:, None] > 0) & vis
    h_meio = na_meio.sum(1).double() * passo_h
    classe = torch.full((S,), 5, dtype=torch.long, device=dev)
    classe[(horas == 0) & (ceu.to(dev) >= CEU_ABERTO)] = 4
    classe[horas >= MEIA_SOMBRA_H - 1e-9] = 3
    classe[(horas >= SOL_PLENO_H - 1e-9) & (janelas >= 2)] = 2
    classe[(horas >= SOL_PLENO_H - 1e-9) & (h_meio >= SOL_PLENO_H - 1e-9)] = 1
    return {"classe": classe, "horas": horas, "janelas": janelas, "janela_meio_dia": h_meio}


def perda_de_sol(cena_sem: Cena, cena_com: Cena, pontos, normais, vetores_sol, **kw):
    """Sombra no entorno: horas de sol que os sensores perdem com o projeto."""
    return horas_de_sol(cena_sem, pontos, normais, vetores_sol, **kw) - \
        horas_de_sol(cena_com, pontos, normais, vetores_sol, **kw)


def fotovoltaico(radiacao_kwh_m2, areas_m2, eficiencia: float = 0.20, perdas: float = 0.14):
    """Geração FV simples (kWh): radiação × área × eficiência do módulo × (1 − perdas).

    Sem temperatura nem ângulo de incidência; serve para comparar variantes.
    """
    return radiacao_kwh_m2 * areas_m2.to(radiacao_kwh_m2) * eficiencia * (1 - perdas)


@dataclass
class CeuHorario:
    vetores: torch.Tensor  # (D, 3) direções (céu e solo)
    energia: torch.Tensor  # (D, H) W/m² médio na hora vindo de cada direção (L · Ω)


def ceu_direcional_horario(matriz: MatrizCeu, refletancia_solo: float = 0.2,
                           componente: str = "total") -> CeuHorario:
    """Como `ceu_direcional`, mas hora a hora (para o modelo térmico). Solo lambertiano:
    E_p(h) = ρ · G_horiz(h) · Ω_p / π. componente="direta": só o sol (sem céu difuso nem solo)."""
    if componente == "direta":
        L, refletancia_solo = matriz.direta, 0.0
    else:
        L = matriz.total
    ceu = matriz.ceu
    om = ceu.angulo_solido.to(L)
    v = ceu.vetores_raio.to(L)
    e_ceu = L * om[:, None]                        # (P, H) W/m²
    if refletancia_solo <= 0:
        return CeuHorario(v, e_ceu)
    g = (e_ceu * v[:, 2:3]).sum(dim=0)             # (H,) global horizontal
    e_solo = refletancia_solo * g[None, :] * om[:, None] / math.pi
    v_solo = v * torch.tensor([1.0, 1.0, -1.0], dtype=v.dtype, device=v.device)
    return CeuHorario(torch.cat([v, v_solo]), torch.cat([e_ceu, e_solo]))


def irradiancia_agregada(cena: Cena, pontos, normais, pesos, grupo, n_grupos: int, ceu: CeuHorario,
                         variante=None, fator_angular=None) -> torch.Tensor:
    """(G, H) Σ_s peso_s · E_s(h) por grupo (ex.: variante × tipo de superfície), em W se o
    peso for a área. E_s(h) = Σ_d visível · cos⁺ · f(cos) · E_d(h). Agrega antes de multiplicar
    pelas horas, então o custo não cresce com sensores × horas.
    fator_angular: (S,) bool — sensores em que se aplica f(cos) = `fs_relativo` (vidros)."""
    dev = cena.device
    v = ceu.vetores.to(device=dev, dtype=torch.float32)
    w = torch.zeros(n_grupos, v.shape[0], dtype=torch.float64, device=dev)
    for i in range(0, pontos.shape[0], LOTE_SENSORES):
        sl = slice(i, i + LOTE_SENSORES)
        var = variante[sl] if isinstance(variante, torch.Tensor) else variante
        n = normais[sl].to(device=dev, dtype=torch.float32)
        vis = cena.visibilidade(pontos[sl], v, variante=var)
        c = (n @ v.T).clamp(min=0)
        peso = c * vis
        if fator_angular is not None:
            fa = fator_angular[sl].to(dev)
            peso = torch.where(fa[:, None], peso * fs_relativo(c), peso)
        w.index_add_(0, grupo[sl].to(dev).long(), peso.double() * pesos[sl].to(device=dev, dtype=torch.float64)[:, None])
    return w @ ceu.energia.to(device=dev, dtype=torch.float64)


def fs_relativo(cos_i: torch.Tensor, n: float = 1.52) -> torch.Tensor:
    """Transmitância relativa de um vidro duplo (sem absorção) com o ângulo: Fresnel
    não polarizado com reflexões múltiplas, normalizada para 1 na incidência normal."""
    def duplo(c):
        c = c.clamp(1e-6, 1.0)
        s = torch.sqrt((1 - c ** 2).clamp(min=0)) / n
        ct = torch.sqrt(1 - s ** 2)
        t = 0.0
        for r in (((c - n * ct) / (c + n * ct)) ** 2, ((ct - n * c) / (ct + n * c)) ** 2):
            tp, rp = (1 - r) / (1 + r), 2 * r / (1 + r)   # placa
            t = t + 0.5 * tp ** 2 / (1 - rp ** 2)          # duas placas
        return t
    return duplo(cos_i) / duplo(torch.ones_like(cos_i))
