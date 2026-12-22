"""Período e tipo de céu das análises de sol (onda 1 das funções do Jifto).

Período (`cena.opcoes["sol_luz"]["periodo"]`):
  "ano" ou None   o ano inteiro (padrão)
  "MM-DD"         um dia (ex.: "06-21")
  "MM-DD/MM-DD"   um intervalo de dias, inclusive; pode virar o ano ("11-01/02-28")
  "verao" | "outono" | "inverno" | "primavera"
                  estações astronômicas (solstícios e equinócios de 2017, o ano fixo do Arara),
                  trocadas pelo hemisfério: no sul o verão vai de 21/12 a 20/03.
Opcionalmente `"horas": [h_ini, h_fim]` limita as horas do dia (hora local, 0–24, o meio da hora conta).
As classes de plantio olham um dia só: o do período, se for um dia, ou o solstício de verão (`dia_unico`).

Iluminância numa hora (motor B): "hora" (0–8759), "ceu_luz" ("epw" = Perez e sol da hora do EPW, ou
"cie_encoberto") e "e_horiz" (lux na horizontal externa do CIE encoberto, padrão 10 000).

Céu (`cena.opcoes["sol_luz"]["ceu"]`), só para a radiação (motor A):
  "epw"     o clima histórico do arquivo (padrão)
  "limpo"   céu limpo ASHRAE original (Handbook of Fundamentals 2005, cap. 31), o mesmo do Ladybug
            (`ladybug.skymodel.ashrae_clear_sky`): DNI = A·exp(−B/sen h), DHI = 0,17·DNI·sen h
  "difuso"  só a parte difusa do EPW, sem sol direto (dia encoberto)
"""
from __future__ import annotations

from dataclasses import replace

import torch

ESTACOES_NORTE = {                 # (início, fim) inclusive, 2017
    "primavera": ("03-20", "06-20"),
    "verao": ("06-21", "09-21"),
    "outono": ("09-22", "12-20"),
    "inverno": ("12-21", "03-19"),
}
TROCA_SUL = {"primavera": "outono", "verao": "inverno", "outono": "primavera", "inverno": "verao"}
CEUS = ("epw", "limpo", "difuso")
CEUS_LUZ = ("epw", "cie_encoberto")
CHAVES = ("periodo", "horas", "ceu", "hora", "ceu_luz", "e_horiz")

# ASHRAE 2005 (cap. 31), por mês: irradiância aparente A (W/m²) e extinção B
ASHRAE_A = (1202, 1187, 1164, 1130, 1106, 1092, 1093, 1107, 1136, 1166, 1190, 1204)
ASHRAE_B = (0.141, 0.142, 0.149, 0.164, 0.177, 0.185, 0.186, 0.182, 0.165, 0.152, 0.144, 0.141)
ASHRAE_C = 0.17


def _md(texto: str) -> int:
    """'MM-DD' → MM·100 + DD (para comparar datas no ano)."""
    try:
        m, d = (int(x) for x in str(texto).split("-"))
    except ValueError:
        raise ValueError(f"data deve ser 'MM-DD', não {texto!r}") from None
    dias = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    if not (1 <= m <= 12 and 1 <= d <= dias[m - 1]):
        raise ValueError(f"data inexistente {texto!r} (ano de 365 dias)")
    return m * 100 + d


def intervalo(periodo, latitude: float = -25.0) -> tuple[int, int] | None:
    """(início, fim) em MM·100 + DD, ou None para o ano inteiro."""
    if periodo is None or periodo == "ano":
        return None
    p = str(periodo)
    if p in ESTACOES_NORTE:
        nome = TROCA_SUL[p] if latitude < 0 else p
        a, b = ESTACOES_NORTE[nome]
        return _md(a), _md(b)
    a, _, b = p.partition("/")
    return _md(a), _md(b or a)


def dia_unico(periodo, latitude: float = -25.0) -> tuple[int, int]:
    """(mês, dia) das análises de um dia só (classes de plantio): o período, se for um dia; senão o solstício
    de verão do hemisfério (21/12 no sul, 21/06 no norte)."""
    iv = intervalo(periodo, latitude)
    if iv is not None and iv[0] == iv[1]:
        return divmod(iv[0], 100)
    return (12, 21) if latitude < 0 else (6, 21)


def mascara(clima, periodo=None, horas=None) -> torch.Tensor:
    """(8760,) bool: as horas do EPW dentro do período (e da faixa de horas do dia)."""
    md = clima.mes * 100 + clima.dia
    iv = intervalo(periodo, clima.local.latitude)
    if iv is None:
        m = torch.ones_like(md, dtype=torch.bool)
    elif iv[0] <= iv[1]:
        m = (md >= iv[0]) & (md <= iv[1])
    else:                                   # vira o ano
        m = (md >= iv[0]) | (md <= iv[1])
    if horas is not None:
        h0, h1 = (float(x) for x in horas)
        meio = clima.hora_meio
        m = m & (meio >= h0) & (meio <= h1)
    return m


def opcoes(d) -> dict:
    """Valida `opcoes["sol_luz"]` (protocolo): periodo, horas [ini, fim] e ceu."""
    if not isinstance(d, dict):
        raise ValueError("'sol_luz' deve ser um objeto {periodo, horas, ceu}")
    extra = set(d) - set(CHAVES)
    if extra:
        raise ValueError(f"'sol_luz' com chaves desconhecidas {sorted(extra)} (há: {', '.join(CHAVES)})")
    r = {}
    if d.get("periodo") is not None:
        intervalo(d["periodo"])               # valida
        r["periodo"] = str(d["periodo"])
    if d.get("horas") is not None:
        h = d["horas"]
        try:
            h0, h1 = (float(x) for x in h)
        except (TypeError, ValueError):
            raise ValueError(f"sol_luz.horas deve ser [início, fim], não {h!r}") from None
        if not 0 <= h0 < h1 <= 24:
            raise ValueError(f"sol_luz.horas deve ter 0 ≤ início < fim ≤ 24, não {h!r}")
        r["horas"] = [h0, h1]
    if d.get("ceu") is not None:
        if d["ceu"] not in CEUS:
            raise ValueError(f"sol_luz.ceu deve ser um de {list(CEUS)}, não {d['ceu']!r}")
        r["ceu"] = d["ceu"]
    if d.get("hora") is not None:
        h = d["hora"]
        if isinstance(h, bool) or not isinstance(h, (int, float)) or int(h) != h or not 0 <= int(h) < 8760:
            raise ValueError(f"sol_luz.hora deve ser inteiro de 0 a 8759, não {h!r}")
        r["hora"] = int(h)
    if d.get("ceu_luz") is not None:
        if d["ceu_luz"] not in CEUS_LUZ:
            raise ValueError(f"sol_luz.ceu_luz deve ser um de {list(CEUS_LUZ)}, não {d['ceu_luz']!r}")
        r["ceu_luz"] = d["ceu_luz"]
    if d.get("e_horiz") is not None:
        try:
            e = float(d["e_horiz"])
        except (TypeError, ValueError):
            raise ValueError(f"sol_luz.e_horiz deve ser número (lux), não {d['e_horiz']!r}") from None
        if not e > 0:
            raise ValueError(f"sol_luz.e_horiz deve ser > 0 lux, não {e}")
        r["e_horiz"] = e
    return r


def de_cena(cena) -> dict:
    return dict((getattr(cena, "opcoes", None) or {}).get("sol_luz") or {})


def ceu_limpo_ashrae(altitude: torch.Tensor, mes: torch.Tensor, clareza: float = 1.0):
    """(DNI, DHI) em W/m² do céu limpo ASHRAE original para cada hora (altitude em graus)."""
    a = torch.tensor(ASHRAE_A, dtype=torch.float64)[mes.long() - 1]
    b = torch.tensor(ASHRAE_B, dtype=torch.float64)[mes.long() - 1]
    s = torch.sin(torch.deg2rad(altitude.double()))
    dia = altitude > 0
    dni = torch.where(dia, a * torch.exp(-b / s.clamp(min=1e-9)), torch.zeros_like(s)) * clareza
    dni = torch.where(dni > 1e-3, dni, torch.zeros_like(dni))   # sol rente ao horizonte: zero (evita 0/0 no Perez)
    dhi = ASHRAE_C * dni * s.clamp(min=0)
    return dni, dhi


def clima_com_ceu(clima, ceu: str, sol=None):
    """Cópia do clima com DNI e DHI trocados pelo céu pedido ("epw" devolve o próprio clima)."""
    if ceu in (None, "epw"):
        return clima
    dados = dict(clima.dados)
    if ceu == "limpo":
        if sol is None:
            from arara.nucleo.sol import posicao_solar_clima
            sol = posicao_solar_clima(clima)
        dni, dhi = ceu_limpo_ashrae(sol.altitude, clima.mes)
        dados["dni"], dados["dhi"] = dni, dhi
    elif ceu == "difuso":
        dados["dni"] = torch.zeros_like(clima["dni"])
    else:
        raise ValueError(f"céu desconhecido {ceu!r} (há: {', '.join(CEUS)})")
    if "ghi" in dados:       # global horizontal coerente com o céu novo
        alt = sol.altitude if ceu == "limpo" else torch.zeros_like(dados["dhi"])
        dados["ghi"] = dados["dhi"] + dados["dni"] * torch.sin(torch.deg2rad(alt)).clamp(min=0)
    return replace(clima, dados=dados)

