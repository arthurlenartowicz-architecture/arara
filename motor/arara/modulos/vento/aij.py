"""Validação contra os casos do AIJ: gabarito, geometria, entrada medida, interpolação nos pontos e taxa de
acerto. Cada caso é um `CasoAIJ` (geometria, entrada, pontos, direção, simetria, caixa das médias, regiões);
`caso("A")` devolve o caso A (prédio isolado b × b × 2b; Meng & Hibi 1998). As funções soltas (`pontos`,
`entrada_medida`, `predio`, `regiao`) são as do caso A, como antes. Regras em `docs/decisoes/5-vento-ia.md`
(5a2, AIJ caso A; "como acrescentar um caso do AIJ"); gabaritos em `testes/referencias/aij/`.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import torch

from arara.caminhos import REFERENCIAS

KAPPA = 0.41
B_PADRAO = 10.0                 # m: b no túnel virtual (H = 2b = 20 m)
U_H_TUNEL = 4.491               # m/s: U da entrada em z = 2b (aba Inflow)
PASTA = REFERENCIAS / "aij"
ABAS = {"vertical": "caso_a_corte_vertical.csv", "z0125": "caso_a_z0125.csv", "z125": "caso_a_z125.csv"}
D_REL, W_ABS = 0.25, 0.08       # taxa de acerto (resumo secundário da VDI 3783-9; ver docs)


def _ler(nome: str, pasta: Path = PASTA) -> dict[str, np.ndarray]:
    with open(pasta / nome, encoding="utf-8") as f:
        linhas = list(csv.DictReader(f))
    return {k: np.array([float(r[k]) for r in linhas]) for k in linhas[0]}


def entrada_medida(b: float = B_PADRAO, pasta: Path = PASTA) -> dict:
    """Perfil da aba Inflow para `Tunel.entrada_dados` (z em m, velocidades em m/s do túnel).
    u'w' (não medido) = −u*², u* da lei log ajustada aos pontos z ≤ b, constante até 2b e caindo
    linear a zero em 7,5b."""
    d = _ler("caso_a_entrada.csv", pasta)
    zb = d["z_b"]
    baixo = zb <= 1.0
    inclinacao, _ = np.polyfit(np.log(zb[baixo]), d["U"][baixo], 1)
    u_estrela = KAPPA * inclinacao
    queda = np.clip((7.5 - zb) / (7.5 - 2.0), 0.0, 1.0)
    return {"z": zb * b, "U": d["U"], "su": d["su"], "sv": d["sv"], "sw": d["sw"],
            "uw": -u_estrela ** 2 * queda, "u_estrela": u_estrela, "ganho": 1.0}


def predio(b: float = B_PADRAO):
    """Caixa b × b × 2b centrada em x = y = 0, no chão (vértices, faces)."""
    h = 0.5 * b
    v = np.array([[x, y, z] for z in (0.0, 2 * b) for y in (-h, h) for x in (-h, h)], float)
    f = np.array([[0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4],
                  [2, 6, 3], [3, 6, 7], [0, 4, 2], [2, 4, 6], [1, 3, 5], [3, 7, 5]])
    return v, f


def pontos(pasta: Path = PASTA) -> dict[str, dict[str, np.ndarray]]:
    """Os três conjuntos medidos (coordenadas em b; U, V, W em m/s)."""
    return {k: _ler(n, pasta) for k, n in ABAS.items()}


def _indices(tunel, xyz_m: np.ndarray) -> np.ndarray:
    """Coordenadas fracionárias de célula (N, 3) para pontos em m (x, y no sistema do túnel, sem
    giro para direção 270°; z acima do chão). Centros: x = origem + (i + ½)·passo, z = (k − ½)·passo."""
    p = tunel.passo
    fi = (xyz_m[:, 0] - tunel.origem[0]) / p - 0.5
    fj = (xyz_m[:, 1] - tunel.origem[1]) / p - 0.5
    fk = xyz_m[:, 2] / p + 0.5
    return np.stack([fi, fj, fk], 1)


def em_ar(tunel, xyz_m: np.ndarray) -> np.ndarray:
    """(N,) bool: as 8 células da interpolação trilinear de cada ponto são ar (nem sólido, nem a
    camada fantasma, nem fora da grade)."""
    f = _indices(tunel, xyz_m)
    i0 = np.floor(f).astype(int)
    ar = tunel.fluido.cpu().numpy()
    ok = np.ones(len(f), bool)
    for d in np.ndindex(2, 2, 2):
        idx = i0 + np.array(d)
        dentro = np.all((idx >= 0) & (idx < np.array(tunel.forma)), axis=1)
        ok &= dentro
        idx = np.clip(idx, 0, np.array(tunel.forma) - 1)
        ok &= ar[idx[:, 0], idx[:, 1], idx[:, 2]]
    return ok


def interpolar(campo: torch.Tensor, tunel, xyz_m: np.ndarray) -> np.ndarray:
    """Interpolação trilinear de `campo` (C, nx, ny, nz) nos pontos (N, 3) em m → (C, N)."""
    f = _indices(tunel, xyz_m)
    i0 = np.floor(f).astype(int)
    t = f - i0
    c = campo.detach().double().cpu().numpy()
    out = np.zeros((c.shape[0], len(f)))
    for d in np.ndindex(2, 2, 2):
        idx = i0 + np.array(d)
        w = np.prod(np.where(np.array(d) == 1, t, 1 - t), axis=1)
        out += w * c[:, idx[:, 0], idx[:, 1], idx[:, 2]]
    return out


def interpolar_ar(campo: torch.Tensor, tunel, xyz_m: np.ndarray, ar: np.ndarray) -> np.ndarray:
    """Como `interpolar`, mas só com as células de ar do estêncil (`ar`: (nx, ny, nz) bool na mesma grade), com os
    pesos renormalizados; NaN se nenhuma das 8 é ar. Para pontos junto às paredes numa malha grossa."""
    f = _indices(tunel, xyz_m)
    i0 = np.floor(f).astype(int)
    t = f - i0
    c = campo.detach().double().cpu().numpy()
    forma = np.array(ar.shape)
    out = np.zeros((c.shape[0], len(f)))
    soma = np.zeros(len(f))
    for d in np.ndindex(2, 2, 2):
        idx = np.clip(i0 + np.array(d), 0, forma - 1)
        w = np.prod(np.where(np.array(d) == 1, t, 1 - t), axis=1) * ar[idx[:, 0], idx[:, 1], idx[:, 2]]
        out += w * c[:, idx[:, 0], idx[:, 1], idx[:, 2]]
        soma += w
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(soma > 0, out / soma, np.nan)


def taxa_acerto(p: np.ndarray, o: np.ndarray, d: float = D_REL, w: float = W_ABS) -> float:
    """Fração dos pontos com |P − O| ≤ d·|O| ou |P − O| ≤ w (valores normalizados)."""
    e = np.abs(p - o)
    return float(np.mean((e <= d * np.abs(o)) | (e <= w)))


def regiao(x_b: np.ndarray, y_b: np.ndarray, z_b: np.ndarray) -> np.ndarray:
    """Rótulo de cada ponto: frente (x < −0,5b), telhado (sobre a planta, z > 2b), lados
    (−0,5b ≤ x ≤ 0,5b fora da planta) ou esteira (x > 0,5b)."""
    r = np.full(len(x_b), "lados", dtype=object)
    r[x_b < -0.5] = "frente"
    r[x_b > 0.5] = "esteira"
    r[(np.abs(x_b) <= 0.5) & (np.abs(y_b) <= 0.5) & (z_b > 2.0)] = "telhado"
    return r


# ---------------------------------------------------------------------------------------------------------
# Casos do AIJ (issue #21): um `CasoAIJ` por caso; o túnel (`tunel_warp`) e as ferramentas recebem o caso.


@dataclass(frozen=True)
class CasoAIJ:
    """Tudo o que muda de um caso do AIJ para outro. Coordenadas dos pontos em b; velocidades do gabarito em m/s
    do túnel (÷ `u_h_tunel` = U da entrada na altura de referência `z_ref_b`, 2b no caso A).

    - `geometria(b)` → (vértices, faces) em m, vento em +x (o túnel gira por `direcao`, 270° = de oeste);
    - `entrada(b)` → perfil para `Tunel.entrada_dados` (z em m; U, σu, σv, σw, u'w', u_estrela);
    - `conjuntos`: nome → CSV dos pontos medidos (colunas x_b, y_b, z_b, U, V, W) na `pasta`;
    - `verticais`: conjuntos de corte vertical (entram no W da nota de Gousseau; os outros no V);
    - `pedestre`: conjunto à altura do pedestre (acerto de |U,V| da curva acerto × tempo e do Jifto);
    - `simetria_y`: o prédio é simétrico em y = 0, então cada ponto é a média dele com o espelho (V troca de sinal);
    - `caixa_b`: ((x0, x1), |y|, z) em b, onde se guardam as médias no tempo (tem de cobrir todos os pontos);
    - `regioes(x_b, y_b, z_b)` → rótulo por ponto (frente, telhado, lados, esteira) para os diagnósticos.
    """
    nome: str
    descricao: str
    geometria: Callable[[float], tuple[np.ndarray, np.ndarray]]
    entrada: Callable[[float], dict]
    conjuntos: dict[str, str]
    arquivo_entrada: str
    u_h_tunel: float
    z_ref_b: float = 2.0
    verticais: tuple[str, ...] = ("vertical",)
    pedestre: str = "z0125"
    direcao: float = 270.0
    simetria_y: bool = True
    caixa_b: tuple = ((-1.75, 6.0), 3.0, 4.5)
    regioes: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray] = field(default=regiao)
    pasta: Path = PASTA
    # casos lidos dos dados limpos (`aij_casos`): funções no lugar dos CSV. `leitor_pontos()` → {conjunto: {x_b, y_b,
    # z_b e U, V, W (vetor, m/s) ou S (velocidade escalar: termistor ou razão)}}; `leitor_tabela()` → como o CSV
    # da entrada. `s_normalizado`: S já vem dividido pela velocidade de referência (razões do E e do F).
    leitor_pontos: Callable[[], dict] | None = None
    leitor_tabela: Callable[[], dict] | None = None
    s_normalizado: bool = False
    # altura (em b) que dimensiona as margens do domínio; None = a do prédio mais alto (como no A). No C com o
    # bloco central 2× mais alto (2D), 2,0 = a altura dos blocos, para o domínio não dobrar (65 M células em b/10).
    altura_dominio_b: float | None = None
    # x (em b) da face de sotavento do prédio, de onde se mede o recolamento X_w no eixo; None = não se aplica
    # (arranjos e bairros: C, D, E)
    face_sotavento_b: float | None = 0.5
    info: dict = field(default_factory=dict)

    def pontos(self) -> dict[str, dict[str, np.ndarray]]:
        if self.leitor_pontos is not None:
            return self.leitor_pontos()
        return {k: _ler(n, self.pasta) for k, n in self.conjuntos.items()}

    def tabela_entrada(self) -> dict[str, np.ndarray]:
        """A tabela do perfil de entrada como está no CSV (z_b, U, su, sv, sw em m/s do túnel)."""
        if self.leitor_tabela is not None:
            return self.leitor_tabela()
        return _ler(self.arquivo_entrada, self.pasta)

    def sufixo(self) -> str:
        """Sufixo dos arquivos de resultado: vazio no caso A (os nomes de antes), "_casoB" etc. nos outros."""
        return "" if self.nome == "A" else f"_caso{self.nome}"



CASO_A = CasoAIJ(
    nome="A", descricao="prédio isolado b × b × 2b (1:1:2), vento perpendicular; Meng & Hibi 1998",
    geometria=predio, entrada=entrada_medida, conjuntos=dict(ABAS), arquivo_entrada="caso_a_entrada.csv",
    u_h_tunel=U_H_TUNEL)

CASOS: dict[str, CasoAIJ] = {"A": CASO_A}
PLANEJADOS = "ABCDEFG"          # casos de vento do guia (H a L são de dispersão; M sem dados)


def caso(nome: str | CasoAIJ | None = None) -> CasoAIJ:
    """O `CasoAIJ` pelo nome ("A", "B", "C-0D-22.5", ...; `aij_casos.nomes()` lista); None = caso A; um `CasoAIJ`
    volta como está."""
    if nome is None:
        return CASO_A
    if isinstance(nome, CasoAIJ):
        return nome
    n = str(nome).strip().upper()
    if n not in CASOS:
        from arara.modulos.vento import aij_casos        # B a E, dos dados limpos (registra em CASOS)
        aij_casos.registrar()
    if n in CASOS:
        if not isinstance(CASOS[n], CasoAIJ):            # montado na primeira vez que é pedido
            CASOS[n] = CASOS[n].montar()
        return CASOS[n]
    parecidos = [k for k in CASOS if k.split("-")[0] == n]
    if parecidos:
        raise KeyError(f"o caso {n} tem vários arranjos/direções; escolha um: {', '.join(parecidos)}")
    if n[:1] in PLANEJADOS:
        raise NotImplementedError(f"caso {n} do AIJ ainda não acrescentado (ver 'como acrescentar um caso do AIJ' "
                                  "em docs/decisoes/5-vento-ia.md)")
    raise KeyError(f"caso do AIJ desconhecido: {nome!r} (casos de vento: {', '.join(PLANEJADOS)})")
