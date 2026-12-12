"""4g5: verificação simplificada da NBR 15575 (envoltória) a partir da biblioteca de materiais.

Só a parte "por propriedades" do procedimento simplificado (sem simulação):
  - parede externa (NBR 15575-4, Tab. 13 e 14 da versão 2021): U por zona e absortância, CT ≥ 130;
  - cobertura (NBR 15575-5, Tab. 5 da versão 2021): U por zona e absortância (FT nas zonas 7–8).

Valores (iguais na Emenda 1 de 2021 e no projeto da emenda de 2025, que só troca as zonas):
  parede     zonas 1–2: U ≤ 2,7          zonas 3–8: U ≤ 3,7 (α ≤ 0,6) ou 2,5 (α > 0,6)
             CT ≥ 130 kJ/m²K nas zonas 1–7; sem exigência na 8
  cobertura  zonas 1–2: U ≤ 2,3          zonas 3–6: U ≤ 2,3 (α ≤ 0,6) ou 1,5 (α > 0,6)
             zonas 7–8: U ≤ 2,3·FT (α ≤ 0,4) ou 1,5·FT (α > 0,4); FT = 1,17 − 1,07·h^−1,04
             (h em cm = abertura de ventilação do ático; FT = 1 sem forro ou com ático fechado)
Zoneamento novo (NBR 15220-3:2024, 12 zonas) segundo o projeto da emenda de 2025 à NBR 15575:
  parede U: 1R/1M/2R/2M como as antigas 1–2; 3A…6B como as 3–8. CT ≥ 130 nas zonas 1–4.
  cobertura: 1–2 = 2,3; 3–4 por absortância (0,6); 5–6 com FT (0,4).
Fontes: projetos de emenda da NBR 15575-4/-5 (LabEEE/UFSC, 2020–2021) e resumo da emenda de
12/2025 (UGREEN, CBIC). Conferido em 12/12/2026 (linha a linha, docs/decisoes/4g-materiais.md §13)
contra o texto pós-consulta nacional da Emenda 1 (mar/2021, o que virou a NBR 15575-4/-5:2021) e
o projeto da emenda de 2025 (seção 11, zonas da NBR 15220-3:2024): todos os valores batem. O texto
final da ABNT é pago e não foi lido; cite a norma pelo número e confira o exemplar da biblioteca.

CT da parede com isolante (NBR 15575-4, nota da Tab. 14): se houver uma camada com λ ≤ 0,065 e
R > 0,5, desconsidera-se o que fica dela para fora (inclusive ela).
"""
from __future__ import annotations

from dataclasses import dataclass

ZONAS_2005 = ("1", "2", "3", "4", "5", "6", "7", "8")
ZONAS_2024 = ("1R", "1M", "2R", "2M", "3A", "3B", "4A", "4B", "5A", "5B", "6A", "6B")
ZONA_PADRAO = "1"          # Curitiba: zona 1 (NBR 15220-3:2005) = 1M (NBR 15220-3:2024)
CT_MIN = 130.0


def _grupo(zona: str) -> tuple[str, int]:
    """(versão do zoneamento, número da zona)."""
    z = str(zona).strip().upper()
    if z in ZONAS_2005:
        return "2005", int(z)
    if z in ZONAS_2024:
        return "2024", int(z[0])
    raise ValueError(f"zona bioclimática {zona!r}: use 1–8 (NBR 15220-3:2005) ou {ZONAS_2024} (2024)")


def u_max_parede(zona: str, alfa: float) -> float:
    _, n = _grupo(zona)
    if n <= 2:
        return 2.7
    return 3.7 if alfa <= 0.6 else 2.5


def ct_min_parede(zona: str) -> float | None:
    versao, n = _grupo(zona)
    if (versao == "2005" and n == 8) or (versao == "2024" and n >= 5):
        return None
    return CT_MIN


def fator_ventilacao(h_cm: float | None) -> float:
    """FT da NBR 15575-5 (ático ventilado por aberturas de altura h em cm); None/0 → 1."""
    if not h_cm:
        return 1.0
    return 1.17 - 1.07 * float(h_cm) ** -1.04


def u_max_cobertura(zona: str, alfa: float, h_ventilacao_cm: float | None = None) -> float:
    versao, n = _grupo(zona)
    if n <= 2:
        return 2.3
    com_ft = (versao == "2005" and n >= 7) or (versao == "2024" and n >= 5)
    if not com_ft:
        return 2.3 if alfa <= 0.6 else 1.5
    ft = fator_ventilacao(h_ventilacao_cm)
    return (2.3 if alfa <= 0.4 else 1.5) * ft


def ct_parede_15575(con) -> float:
    """CT da parede pela NBR 15575-4: sem as camadas do isolante para fora, se houver um isolante
    (λ ≤ 0,065 W/mK e R > 0,5 m²K/W). Camadas de fora para dentro (convenção da biblioteca)."""
    if len(con.secoes) != 1:
        return con.capacidade_termica()
    camadas = con.secoes[0].camadas
    corte = None
    for i, c in enumerate(camadas):
        if not c.camara and c.lam and c.lam <= 0.065 and c.resistencia > 0.5:
            corte = i
    if corte is None:
        return con.capacidade_termica()
    return sum(c.capacidade for c in camadas[corte + 1:])


@dataclass
class Verificacao:
    u_parede: float
    ct_parede: float
    alfa_parede: float
    u_cobertura: float
    alfa_cobertura: float
    u_max_parede: float
    ct_min_parede: float | None
    u_max_cobertura: float

    @property
    def parede_ok(self) -> bool:
        return self.u_parede <= self.u_max_parede + 1e-9 and (
            self.ct_min_parede is None or self.ct_parede >= self.ct_min_parede - 1e-9)

    @property
    def cobertura_ok(self) -> bool:
        return self.u_cobertura <= self.u_max_cobertura + 1e-9

    @property
    def ok(self) -> bool:
        return self.parede_ok and self.cobertura_ok

    def folga(self) -> float:
        """Menor folga relativa entre os critérios (> 0 atende; < 0 não atende): mín(1 − U/Umax,
        CT/CTmin − 1). Útil como restrição contínua no otimizador."""
        f = [1 - self.u_parede / self.u_max_parede, 1 - self.u_cobertura / self.u_max_cobertura]
        if self.ct_min_parede:
            f.append(self.ct_parede / self.ct_min_parede - 1)
        return min(f)


def verificar(parede, cobertura, zona: str = ZONA_PADRAO, alfa_padrao: float = 0.65,
              h_ventilacao_cm: float | None = None) -> Verificacao:
    """parede, cobertura: `materiais.Construcao`. α ausente na construção (ASHRAE) = alfa_padrao."""
    ap = parede.alfa_ext if parede.alfa_ext is not None else alfa_padrao
    ac = cobertura.alfa_ext if cobertura.alfa_ext is not None else alfa_padrao
    return Verificacao(parede.transmitancia(), ct_parede_15575(parede), ap,
                       cobertura.transmitancia(), ac,
                       u_max_parede(zona, ap), ct_min_parede(zona),
                       u_max_cobertura(zona, ac, h_ventilacao_cm))


def verificar_grupos(paredes, coberturas, zona: str = ZONA_PADRAO, alfa_padrao: float = 0.65,
                     h_ventilacao_cm: float | None = None) -> Verificacao:
    """4g3: várias construções no mesmo prédio. paredes, coberturas: [(Construcao, área m²)].
    U e α ponderados pela área (NBR 15575-4, paredes com características distintas); CT = a
    menor entre as paredes (cada parede precisa atender). Área total 0 → pesos iguais."""
    def media(itens, f):
        a = sum(x for _, x in itens)
        if a <= 0:
            return sum(f(c) for c, _ in itens) / len(itens)
        return sum(f(c) * x for c, x in itens) / a

    def alfa(c):
        return c.alfa_ext if c.alfa_ext is not None else alfa_padrao

    paredes = [p for p in paredes if p[1] > 0] or paredes[:1]
    coberturas = [p for p in coberturas if p[1] > 0] or coberturas[:1]
    up, ap = media(paredes, lambda c: c.transmitancia()), media(paredes, alfa)
    uc, ac = media(coberturas, lambda c: c.transmitancia()), media(coberturas, alfa)
    ct = min(ct_parede_15575(c) for c, _ in paredes)
    return Verificacao(up, ct, ap, uc, ac, u_max_parede(zona, ap), ct_min_parede(zona),
                       u_max_cobertura(zona, ac, h_ventilacao_cm))
