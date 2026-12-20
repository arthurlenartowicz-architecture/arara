"""Contrato comum dos módulos.

Todo módulo declara:
  nome        — ex.: "sol_luz"
  depende_de  — nomes de outros módulos cujas métricas ele usa
  metricas    — {nome: Metrica(unidade, sentido, descrição)}
e implementa
  avaliar(cena, cache, metricas, nivel) -> {nome_metrica: Tensor (V,)}
com um valor por variante. Só as métricas pedidas precisam ser calculadas.
Métricas de outros módulos chegam em `cache.resultados["modulo.metrica"]`; `precisa` diz
quais (o padrão é todas as das dependências).

Campos (4f3b, opcional): `campos_info` = {nome: CampoInfo} e `campos(cena, cache, nomes, nivel)`
-> {nome: Campo}, o valor de cada sensor (com o sub-triângulo que ele representa) para desenhar
uma malha colorida como no Ladybug. Média de valor × área por variante = a métrica de mesmo nome.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import torch

NIVEIS = ("rapido", "padrao", "validacao")


@dataclass(frozen=True)
class Metrica:
    unidade: str
    sentido: str          # "min" ou "max" (padrão sugerido; o problema pode trocar)
    descricao: str = ""

    def __post_init__(self):
        if self.sentido not in ("min", "max"):
            raise ValueError(f"sentido deve ser 'min' ou 'max', não {self.sentido!r}")


@dataclass(frozen=True)
class CampoInfo:
    unidade: str
    descricao: str = ""


@dataclass
class Campo:
    """Valor por sensor de todas as variantes (S sensores no total)."""
    unidade: str
    triangulos: torch.Tensor   # (S, 3, 3) cantos do sub-triângulo de cada sensor, metros
    valores: torch.Tensor      # (S,)
    areas: torch.Tensor        # (S,) m²
    variante: torch.Tensor     # (S,) índice da variante
    rotulos: torch.Tensor      # (S,) código do rótulo da face (cena.ROTULOS)


class Modulo(ABC):
    nome: str = ""
    depende_de: tuple[str, ...] = ()
    metricas: dict[str, Metrica] = {}
    campos_info: dict[str, CampoInfo] = {}

    @abstractmethod
    def avaliar(self, cena, cache, metricas: set[str], nivel: str = "padrao") -> dict[str, torch.Tensor]:
        ...

    def precisa(self, metricas: set[str]) -> dict[str, set[str]] | None:
        """Métricas das dependências que as `metricas` pedidas usam ({módulo: {métricas}}).
        None = todas as métricas de cada módulo em `depende_de` (o padrão)."""
        return None

    def campos(self, cena, cache, nomes: set[str], nivel: str = "padrao") -> dict[str, Campo]:
        """Campos por sensor (só os módulos que declaram `campos_info`)."""
        raise NotImplementedError(f"{self.nome} não tem campos")


_REGISTRO: dict[str, Modulo] = {}


def registrar(modulo: Modulo) -> Modulo:
    if not modulo.nome:
        raise ValueError("módulo sem nome")
    _REGISTRO[modulo.nome] = modulo
    return modulo


def modulo(nome: str) -> Modulo:
    if nome not in _REGISTRO:
        raise KeyError(f"módulo {nome!r} não registrado (registrados: {sorted(_REGISTRO)})")
    return _REGISTRO[nome]


def registrados() -> dict[str, Modulo]:
    return dict(_REGISTRO)
