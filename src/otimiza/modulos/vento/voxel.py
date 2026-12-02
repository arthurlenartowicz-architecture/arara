"""Voxelização: a malha da cena vira uma grade de células sólidas para o túnel de vento (5a2).

Como decide se uma célula é sólida (o centro dela está dentro da geometria):
- Só as faces da **envoltória** contam (`ENVOLTORIA`): pisos e superfícies internas ficam dentro do
  prédio e atrapalhariam o "dentro/fora".
- A malha é separada em **peças** (componentes conectados, com os vértices soldados a 1 mm).
  Uma peça **fechada** (ou aberta só embaixo, no chão) vira volume; uma peça com borda solta acima
  do chão (marquise, muro de um plano só, malha furada) vira só uma **casca** de células.
- Volumes: a malha é **espelhada no plano do chão** (fecha os prédios sem a face de baixo) e o
  teste é o número de enrolamento do Warp (winding number: quantas vezes a superfície "dá a volta"
  no ponto; ≈ 1 dentro, ≈ 0 fora). Ele aguenta caixas empilhadas, sobrepostas, faces duplicadas e
  pequenos furos, onde a paridade de raios erra. A orientação de cada peça é acertada pelo volume
  com sinal (normal para dentro também funciona).
- O chão é plano, na menor altura da geometria (`z_chao`); nada fica abaixo dele.

Grade: célula (i, j, k) com centro em origem + (i + ½, j + ½, k + ½)·passo; z começa no chão.
"""
from __future__ import annotations

import numpy as np
import torch
import warp as wp
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from otimiza.nucleo.cena import CODIGO

ENVOLTORIA = ("fachada", "vidro", "cobertura", "contexto", "entorno")
SOLDA = 1e-3  # m: vértices mais perto que isto viram um só (para achar as peças e as bordas)


def faces_envoltoria(rotulos: torch.Tensor) -> torch.Tensor:
    """Máscara (F,) das faces que entram no túnel."""
    m = torch.zeros(rotulos.shape[0], dtype=torch.bool)
    for r in ENVOLTORIA:
        m |= rotulos.cpu() == CODIGO[r]
    return m


def _soldar(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    chave = np.round(vertices / SOLDA).astype(np.int64)
    _, inv = np.unique(chave, axis=0, return_inverse=True)
    return inv.reshape(-1)[faces]


def pecas(vertices: np.ndarray, faces: np.ndarray, z_chao: float, tol: float):
    """(peça de cada face, peça é aberta?) — aberta = tem aresta de borda acima do chão + tol."""
    fs = _soldar(vertices, faces)
    nv = int(fs.max()) + 1 if fs.size else 0
    nf = fs.shape[0]
    # grafo face–vértice: faces ligadas por um vértice comum são da mesma peça
    lin = np.repeat(np.arange(nf), 3)
    g = coo_matrix((np.ones(3 * nf), (lin, fs.reshape(-1) + nf)), shape=(nf + nv, nf + nv))
    _, rot = connected_components(g, directed=False)
    peca = np.unique(rot[:nf], return_inverse=True)[1].reshape(-1)
    n = int(peca.max()) + 1 if nf else 0
    # arestas de borda: usadas por uma face só
    arestas = np.sort(np.concatenate([fs[:, [0, 1]], fs[:, [1, 2]], fs[:, [2, 0]]]), axis=1)
    dono = np.tile(np.arange(nf), 3)
    uniq, inv, cont = np.unique(arestas, axis=0, return_inverse=True, return_counts=True)
    borda = cont[inv.reshape(-1)] == 1
    # altura de cada vértice soldado
    z = np.zeros(nv)
    z[fs.reshape(-1)] = vertices[faces.reshape(-1), 2]
    alta = (z[arestas[:, 0]] > z_chao + tol) | (z[arestas[:, 1]] > z_chao + tol)
    aberta = np.zeros(n, dtype=bool)
    aberta[np.unique(peca[dono[borda & alta]])] = True
    return peca, aberta


def _volume_com_sinal(v: np.ndarray, f: np.ndarray) -> float:
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


@wp.kernel
def _k_dentro(malha: wp.uint64, origem: wp.vec3, passo: float, ny: int, nz: int,
              solido: wp.array(dtype=wp.uint8)):
    t = wp.tid()
    i = t // (ny * nz)
    j = (t // nz) % ny
    k = t % nz
    p = origem + wp.vec3(float(i) + 0.5, float(j) + 0.5, float(k) + 0.5) * passo
    q = wp.mesh_query_point_sign_winding_number(malha, p, 1.0e7, 2.0, 0.5)
    if q.result and q.sign < 0.0:
        solido[t] = wp.uint8(1)


def _volumes(v: np.ndarray, f: np.ndarray, peca: np.ndarray, z_chao: float, origem, passo, forma,
             device) -> torch.Tensor:
    f = f.copy()
    for p in np.unique(peca):  # orientação: normais para fora em cada peça (fechada pelo espelho)
        m = peca == p
        fm = f[m]
        vm = np.concatenate([v, v * [1, 1, -1] + [0, 0, 2 * z_chao]])
        espelho = fm[:, ::-1] + v.shape[0]
        if _volume_com_sinal(vm, np.concatenate([fm, espelho])) < 0:
            f[m] = fm[:, ::-1]
    v2 = np.concatenate([v, v * [1, 1, -1] + [0, 0, 2 * z_chao]])
    f2 = np.concatenate([f, f[:, ::-1] + v.shape[0]])
    malha = wp.Mesh(points=wp.array(v2.astype(np.float32), dtype=wp.vec3, device=device),
                    indices=wp.array(f2.astype(np.int32).reshape(-1), dtype=wp.int32, device=device),
                    support_winding_number=True)
    n = int(np.prod(forma))
    s = wp.zeros(n, dtype=wp.uint8, device=device)
    wp.launch(_k_dentro, dim=n, inputs=[malha.id, wp.vec3(*map(float, origem)), float(passo),
                                        int(forma[1]), int(forma[2]), s], device=device)
    return wp.to_torch(s).reshape(forma).bool()


def _casca(v: np.ndarray, f: np.ndarray, origem, passo, forma, device) -> torch.Tensor:
    """Células atravessadas por superfícies soltas: subdivide os triângulos até lado ≤ passo/4 e
    marca as células dos vértices e centros."""
    t = torch.as_tensor(v[f], dtype=torch.float64, device=device)  # (F, 3, 3)
    pontos = []
    while t.shape[0]:
        lado = (t - t.roll(1, 1)).norm(dim=2).amax(1)
        ok = lado <= passo / 4
        pontos += [t[ok].reshape(-1, 3), t[ok].mean(1)]
        t = t[~ok]
        if not t.shape[0]:
            break
        a, b, c = t[:, 0], t[:, 1], t[:, 2]
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        t = torch.cat([torch.stack(x, 1) for x in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))])
    s = torch.zeros(forma, dtype=torch.bool, device=device)
    if pontos:
        p = torch.cat(pontos)
        ijk = torch.floor((p - torch.as_tensor(origem, dtype=p.dtype, device=device)) / passo).long()
        lim = torch.as_tensor(forma, device=device)
        ok = ((ijk >= 0) & (ijk < lim)).all(1)
        ijk = ijk[ok]
        s[ijk[:, 0], ijk[:, 1], ijk[:, 2]] = True
    return s


def voxelizar(vertices, faces, origem, passo: float, forma, z_chao: float | None = None,
              device: str = "cuda") -> torch.Tensor:
    """(nx, ny, nz) bool: células sólidas. `vertices` (V, 3) m e `faces` (F, 3) só da envoltória
    (ver `faces_envoltoria`); `origem` = canto (x, y, z) da grade, com z = chão."""
    v = np.asarray(vertices.cpu() if torch.is_tensor(vertices) else vertices, dtype=np.float64)
    f = np.asarray(faces.cpu() if torch.is_tensor(faces) else faces, dtype=np.int64).reshape(-1, 3)
    forma = tuple(int(n) for n in forma)
    if f.shape[0] == 0:
        return torch.zeros(forma, dtype=torch.bool, device=device)
    z_chao = float(v[f.reshape(-1), 2].min()) if z_chao is None else float(z_chao)
    peca, aberta = pecas(v, f, z_chao, tol=max(passo * 0.05, 2 * SOLDA))
    solta = aberta[peca]
    s = torch.zeros(forma, dtype=torch.bool, device=device)
    if (~solta).any():
        s |= _volumes(v, f[~solta], peca[~solta], z_chao, origem, passo, forma, device)
    if solta.any():
        s |= _casca(v, f[solta], origem, passo, forma, device)
    return s
