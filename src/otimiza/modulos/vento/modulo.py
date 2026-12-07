"""Módulo vento (5a3; regras em docs/decisoes/5-vento-ia.md): K a 1,5 m por setor da rosa dos ventos no
núcleo LBM (`tunel_warp.k_pedestre`), vezes o vento horário do EPW levado ao terreno do local, dá a
velocidade de pedestre e as classes de Lawson. Uma simulação por variante e setor (sem lote na GPU:
cada túnel tem a sua grade). Opções em `cena.opcoes["vento"]`: terreno, setores."""
from __future__ import annotations

import math

import numpy as np
import torch

from otimiza.modulos.vento import dominio, lawson, rosa, voxel
from otimiza.modulos.vento.tunel_warp import Z_PEDESTRE, k_pedestre
from otimiza.nucleo.cena import CODIGO
from otimiza.nucleo.contrato import Metrica, Modulo, registrar

PASSAGENS = {"rapido": (2.0, 1.0), "padrao": (3.0, 2.0), "validacao": (3.0, 2.0)}   # (média, transiente)
_PROJETO = ("fachada", "vidro", "cobertura")


def _envoltoria(v) -> tuple[np.ndarray, np.ndarray]:
    m = voxel.faces_envoltoria(v.rotulos)
    return v.vertices.detach().cpu().double().numpy(), v.faces[m].cpu().numpy()


def _k_plano(t: dominio.Tunel, nivel: str) -> torch.Tensor:
    """(nx, ny) K a 1,5 m no túnel `t` (ponto de troca nos testes)."""
    total, trans = PASSAGENS[nivel]
    return k_pedestre(t, passagens=total + trans, transiente=trans)


def _pontos(v, passo: float) -> np.ndarray:
    """(P, 3) grade a 1,5 m sobre a caixa do projeto ampliada em H (coordenadas do mundo)."""
    proj = torch.zeros_like(v.rotulos, dtype=torch.bool)
    for r in _PROJETO:
        proj |= v.rotulos == CODIGO[r]
    vs = v.vertices[v.faces[proj].reshape(-1)].detach().cpu().double().numpy()
    lo, hi = vs.min(0), vs.max(0)
    h = float(hi[2] - lo[2])
    xs = np.arange(lo[0] - h, hi[0] + h + 1e-9, passo)
    ys = np.arange(lo[1] - h, hi[1] + h + 1e-9, passo)
    gx, gy = np.meshgrid(xs, ys, indexing="ij")
    return np.stack([gx.ravel(), gy.ravel(), np.full(gx.size, lo[2] + Z_PEDESTRE)], 1)


def _no_tunel(t: dominio.Tunel, pontos: np.ndarray) -> np.ndarray:
    """(P, 2) coordenadas fracionárias de célula (i, j) dos pontos no túnel girado."""
    g = dominio.girar(pontos, t.direcao)
    return np.stack([(g[:, 0] - t.origem[0]) / t.passo - 0.5, (g[:, 1] - t.origem[1]) / t.passo - 0.5], 1)


def _bilinear(campo: np.ndarray, f: np.ndarray) -> np.ndarray:
    i0 = np.clip(np.floor(f).astype(int), 0, np.array(campo.shape) - 2)
    a = np.clip(f - i0, 0.0, 1.0)
    c = campo
    return ((1 - a[:, 0]) * (1 - a[:, 1]) * c[i0[:, 0], i0[:, 1]] + a[:, 0] * (1 - a[:, 1]) * c[i0[:, 0] + 1, i0[:, 1]]
            + (1 - a[:, 0]) * a[:, 1] * c[i0[:, 0], i0[:, 1] + 1] + a[:, 0] * a[:, 1] * c[i0[:, 0] + 1, i0[:, 1] + 1])


def _perto_de_solido(t: dominio.Tunel, f: np.ndarray) -> np.ndarray:
    """(P,) o ponto cai numa célula sólida ou vizinha (8 no plano) na camada de 1,5 m."""
    k = max(1, int(math.floor(Z_PEDESTRE / t.passo + 0.5)))
    s = t.solido[:, :, k].cpu().numpy()
    nx, ny = s.shape
    c = np.rint(f).astype(int)
    fora = (c[:, 0] < 1) | (c[:, 0] > nx - 2) | (c[:, 1] < 1) | (c[:, 1] > ny - 2)
    c = np.clip(c, 1, [nx - 2, ny - 2])
    perto = np.zeros(len(f), bool)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            perto |= s[c[:, 0] + di, c[:, 1] + dj]
    return perto | fora


def k_variante(v, rs: rosa.Rosa, nivel: str, terreno: str) -> torch.Tensor:
    """(S, P) K de cada setor nos pontos de pedestre válidos da variante `v`."""
    vert, faces = _envoltoria(v)
    tuneis, campos = [], []
    for s, d in enumerate(rs.centros.tolist()):
        t = dominio.montar_tunel(vert, faces, d, nivel, terreno=terreno)
        tuneis.append(t)
        campos.append(_k_plano(t, nivel).cpu().numpy() if float(rs.frequencia[s]) > 0 else None)
    pontos = _pontos(v, tuneis[0].passo)
    fs = [_no_tunel(t, pontos) for t in tuneis]
    ok = ~np.any([_perto_de_solido(t, f) for t, f in zip(tuneis, fs)], axis=0)
    K = np.zeros((len(tuneis), int(ok.sum())))
    for s, (c, f) in enumerate(zip(campos, fs)):
        if c is not None:
            K[s] = _bilinear(c, f[ok])
    return torch.as_tensor(K, dtype=torch.float64)


class Vento(Modulo):
    nome = "vento"
    depende_de = ()
    metricas = {
        "velocidade_pedestre": Metrica("m/s", "min", "velocidade média anual a 1,5 m em volta do projeto"),
        "razao_velocidade": Metrica("–", "min", "K médio a 1,5 m, ponderado pela frequência das direções"),
        "lawson_sentar": Metrica("%", "max", "% da área com P(v > 4 m/s) < 5% (LDDC de Lawson)"),
        "lawson_desconforto": Metrica("%", "min", "% da área com P(v > 10 m/s) ≥ 5%"),
        "lawson_inseguro": Metrica("%", "min", "% da área com P(v > 15 m/s) > 0,025%"),
    }

    def avaliar(self, cena, cache, metricas: set[str], nivel: str = "padrao") -> dict[str, torch.Tensor]:
        from otimiza.modulos.termico.rc import vento_local

        op = cena.opcoes.get("vento", {}) or {}
        terreno = op.get("terreno", "cidade")
        rs = rosa.rosa(cena.clima, int(op.get("setores", rosa.SETORES[nivel])))
        v10 = vento_local(rs.v10, torch.tensor([10.0], dtype=torch.float64), terreno)[0]
        res = {m: [] for m in metricas}
        for v in cena.variantes:
            r = lawson.metricas(k_variante(v, rs, nivel, terreno), rs.setor, v10)
            for m in metricas:
                res[m].append(r[m])
        return {m: torch.tensor(x, dtype=torch.float64, device=cena.device) for m, x in res.items()}


VENTO = registrar(Vento())
