"""Núcleo LBM próprio em NVIDIA Warp (5a2, opção B): D3Q27, um buffer só, contornos no kernel.

Por que existe (detalhes em `docs/decisoes/5-vento-ia.md`): o XLB 0.3.2 não tem chão com tensão
imposta (modelo de parede), esponja nem C_s ajustável. Este núcleo faz só o que o vento precisa:

- **Padrão AA** (um buffer, Bailey et al. 2009): no passo par cada célula lê e escreve as próprias 27
  posições (com as direções trocadas); no ímpar lê dos vizinhos e escreve nos vizinhos. Cada posição é
  lida e escrita pela mesma thread, então não há corrida. A memória cai à metade (27 valores/célula).
- **f − w guardado em 32 bits** (FluidX3D). Os 16 bits (FP16S e FP16C) foram testados e retirados:
  perdem os incrementos pequenos de cada passo (`5-vento-ia.md`, marco 1).
- **BGK + Smagorinsky na forma padrão** (Hou et al. 1996): τ = ½(τ0 + √(τ0² + 18√2·C_s²·|Π_neq|/ρ)).
- **Força pela diferença exata** (Kupershtokh): f* += f_eq(ρ, u + g) − f_eq(ρ, u).
- **Contornos** (sem ramos de Python, tudo argumento do kernel: sem o defeito de cache do XLB):
  prédios por máscara (bounce-back no meio do caminho); camada 0 = chão fantasma (mesma grade do
  `dominio.py`); chão e topo como parede com velocidade (Ladd) ou com **tensão imposta** pela velocidade
  de deslizamento u_w = 3(F − τ)/ρ_w, onde F é o fluxo de quantidade de movimento que chega à parede
  pelos 9 elos (Σ w c_x² nesses elos = 1/18); tensão 0 = deslizamento exato. Em x: periódico ou túnel
  (entrada com velocidade dada e densidade de Zou–He; saída com ρ = 1; as duas saem em equilíbrio).

Índice da célula: n = x + nx·(y + ny·z). Os campos devolvidos ao Python são [comp, x, y, z].
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp

wp.config.quiet = True
wp.set_module_options({"max_unroll": 32})        # os laços de 27 direções são desenrolados

# ---------- reticulado D3Q27 ----------
_BASE = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, -1, 0), (1, 0, 1), (1, 0, -1), (0, 1, 1),
         (0, 1, -1), (1, 1, 1), (1, 1, -1), (1, -1, 1), (1, -1, -1)]
C = np.array([(0, 0, 0)] + [v for b in _BASE for v in (b, tuple(-a for a in b))], dtype=np.int32)
OPOSTO = np.array([0] + [i + 1 if i % 2 == 1 else i - 1 for i in range(1, 27)], dtype=np.int32)
W = np.array([{0: 8 / 27, 1: 2 / 27, 2: 1 / 54, 3: 1 / 216}[int((c * c).sum())] for c in C])

V27 = wp.types.vector(length=27, dtype=wp.float32)
V27i = wp.types.vector(length=27, dtype=wp.int32)
_CX = wp.constant(V27i(*C[:, 0].tolist()))
_CY = wp.constant(V27i(*C[:, 1].tolist()))
_CZ = wp.constant(V27i(*C[:, 2].tolist()))
_OP = wp.constant(V27i(*OPOSTO.tolist()))
_W = wp.constant(V27(*W.tolist()))


def _indice_link(c) -> int:
    return int(np.flatnonzero((C == np.asarray(c)).all(1))[0])


# por link i e eixo a: o link com c_a de sinal trocado e o link com c_a = 0
V81i = wp.types.vector(length=81, dtype=wp.int32)
_ESPELHO = wp.constant(V81i(*[_indice_link([-v if e == a else v for e, v in enumerate(c)])
                              for c in C.tolist() for a in range(3)]))
_MEIO = wp.constant(V81i(*[_indice_link([0 if e == a else v for e, v in enumerate(c)])
                           for c in C.tolist() for a in range(3)]))

AR, SOLIDO, ENTRADA, SAIDA = 0, 1, 2, 3
_FORA_X, _CHAO, _TOPO, _MURO = -1, -2, -3, -4
_TIPOS_CHAO = {"parede": 0, "tensao": 1, "log": 2}
KAPPA = 0.41
NU_ESPONJA = 1.0 / 6.0              # ν_max da esponja (τ até ~1) [sem fonte; ver 5-vento-ia.md]
_TIPOS_TOPO = {"parede": 0, "tensao": 1}


# ---------- leitura e escrita (f − w em 32 bits) ----------
@wp.func
def _ler(A: wp.array2d(dtype=wp.float32), i: int, n: int) -> float:
    return A[i, n]


@wp.func
def _gravar(A: wp.array2d(dtype=wp.float32), i: int, n: int, v: float):
    A[i, n] = v


# ---------- física ----------
@wp.func
def _h3(i: int, axxy: float, axxz: float, axyy: float, ayyz: float, axzz: float, ayzz: float,
        axyz: float) -> float:
    """(27/2)·Σ_{a≠b} H_aab,i·a_aab + 27·H_xyz,i·a_xyz (Hermite de 3ª ordem, c_s² = 1/3)."""
    cx = float(_CX[i])
    cy = float(_CY[i])
    cz = float(_CZ[i])
    hx = cx * cx - 1.0 / 3.0
    hy = cy * cy - 1.0 / 3.0
    hz = cz * cz - 1.0 / 3.0
    return 13.5 * (hx * cy * axxy + hx * cz * axxz + cx * hy * axyy + hy * cz * ayyz
                   + cx * hz * axzz + cy * hz * ayzz) + 27.0 * cx * cy * cz * axyz


@wp.func
def _feq(drho: float, rho: float, u: wp.vec3) -> V27:
    """f_eq − w (forma deslocada), Hermite até a 3ª ordem (os 7 termos que o D3Q27 suporta)."""
    uu = wp.dot(u, u)
    ux = u[0]
    uy = u[1]
    uz = u[2]
    r = V27()
    for i in range(27):
        cu = float(_CX[i]) * ux + float(_CY[i]) * uy + float(_CZ[i]) * uz
        r[i] = _W[i] * (drho + rho * (3.0 * cu + 4.5 * cu * cu - 1.5 * uu
                                      + _h3(i, ux * ux * uy, ux * ux * uz, ux * uy * uy, uy * uy * uz,
                                            ux * uz * uz, uy * uz * uz, ux * uy * uz)))
    return r


@wp.func
def _colidir(ft: V27, tipo: int, tau0: float, cs2c: float, g: wp.vec3, com_forca: int, uin: wp.vec3,
             borda: int, nr: float, rref: wp.array(dtype=wp.float32), iyz: int,
             nut: float, fq: float) -> V27:
    """Miolo: regularizada recursiva até a 3ª ordem. Borda (algum link para parede/sólido): BGK.
    `nr` > 0: entrada sem eco (característica 1D): u_x = u_in − c_s(ρ − ρ_ref), o que deixa sair a onda
    acústica que chega à entrada; ρ_ref = média lenta de ρ na célula (filtro com ε = nr por passo), para a
    vazão média não mudar. `fq`: fator de C_s² nas células de borda junto só ao prédio (borda = 2; quinas)."""
    fs = V27()
    if tipo == 2:                                     # entrada: u dada, ρ de Zou–He
        s = float(0.0)
        for i in range(27):
            if _CX[i] == 0:
                s += ft[i]
            elif _CX[i] == -1:
                s += 2.0 * ft[i]
        ue = uin
        if nr > 0.0:
            c = 0.57735026919
            rr = rref[iyz]
            bq = 1.0 - uin[0] - c * rr
            rho = (-bq + wp.sqrt(bq * bq + 4.0 * c * (1.0 + s))) / (2.0 * c)
            ue = wp.vec3(uin[0] - c * (rho - rr), uin[1], uin[2])
            rref[iyz] = rr + nr * (rho - rr)
        else:
            rho = (1.0 + s) / (1.0 - uin[0])
        fs = _feq(rho - 1.0, rho, ue)
    elif tipo == 3:                                   # saída: ρ = 1
        s = float(0.0)
        for i in range(27):
            if _CX[i] == 0:
                s += ft[i]
            elif _CX[i] == 1:
                s += 2.0 * ft[i]
        fs = _feq(0.0, 1.0, wp.vec3(s, 0.0, 0.0))
    else:
        drho = float(0.0)
        j = wp.vec3(0.0)
        for i in range(27):
            drho += ft[i]
            j += ft[i] * wp.vec3(float(_CX[i]), float(_CY[i]), float(_CZ[i]))
        rho = 1.0 + drho
        u = j / rho
        feq = _feq(drho, rho, u)
        pxx = float(0.0)
        pyy = float(0.0)
        pzz = float(0.0)
        pxy = float(0.0)
        pxz = float(0.0)
        pyz = float(0.0)
        for i in range(27):
            d = ft[i] - feq[i]
            cx = float(_CX[i])
            cy = float(_CY[i])
            cz = float(_CZ[i])
            pxx += cx * cx * d
            pyy += cy * cy * d
            pzz += cz * cz * d
            pxy += cx * cy * d
            pxz += cx * cz * d
            pyz += cy * cz * d
        tau = tau0
        if cs2c > 0.0 and (nut < 0.0 or borda != 0):
            q = wp.sqrt(pxx * pxx + pyy * pyy + pzz * pzz + 2.0 * (pxy * pxy + pxz * pxz + pyz * pyz))
            c2 = cs2c
            if borda == 2:
                c2 = cs2c * fq
            tau = 0.5 * (tau0 + wp.sqrt(tau0 * tau0 + c2 * q / rho))
        if nut >= 0.0:                                # ν_t explícito (WALE), τ = τ0 + 3ν_t; nas células de
            tau = wp.max(tau, tau0 + 3.0 * nut)       # borda (BGK, chão log) o maior entre WALE e Smagorinsky
        # regularizada recursiva (Malaspinas 2015): f1 reconstruído de Π_neq e dos a1 de 3ª ordem
        ux = u[0]
        uy = u[1]
        uz = u[2]
        axxy = 2.0 * ux * pxy + uy * pxx
        axxz = 2.0 * ux * pxz + uz * pxx
        axyy = 2.0 * uy * pxy + ux * pyy
        ayyz = 2.0 * uy * pyz + uz * pyy
        axzz = 2.0 * uz * pxz + ux * pzz
        ayzz = 2.0 * uz * pyz + uy * pzz
        axyz = ux * pyz + uy * pxz + uz * pxy
        k = 1.0 - 1.0 / tau
        for i in range(27):
            cx = float(_CX[i])
            cy = float(_CY[i])
            cz = float(_CZ[i])
            h2 = ((cx * cx - 1.0 / 3.0) * pxx + (cy * cy - 1.0 / 3.0) * pyy + (cz * cz - 1.0 / 3.0) * pzz
                  + 2.0 * (cx * cy * pxy + cx * cz * pxz + cy * cz * pyz))
            f1 = _W[i] * (4.5 * h2 + _h3(i, axxy, axxz, axyy, ayyz, axzz, ayzz, axyz))
            if borda != 0:
                fs[i] = ft[i] + (feq[i] - ft[i]) * (1.0 / tau)
            else:
                fs[i] = feq[i] + k * f1
        if com_forca != 0:
            fs = fs + _feq(drho, rho, u + g) - feq
    return fs


@wp.func
def _vizinho(flag: wp.array(dtype=wp.uint8), x: int, y: int, z: int, dx: int, dy: int, dz: int,
             nx: int, ny: int, nz: int, periodico_x: int) -> int:
    """Índice do vizinho, ou um código negativo: fora em x (túnel), chão, topo, muro (máscara)."""
    zn = z + dz
    xn = x + dx
    r = int(0)
    if zn < 1:
        r = -2
    elif zn >= nz:
        r = -3
    elif (xn < 0 or xn >= nx) and periodico_x == 0:
        r = -1
    else:
        xn = (xn + nx) % nx
        yn = (y + dy + ny) % ny
        m = xn + nx * (yn + ny * zn)
        if int(flag[m]) == 1:
            r = -4
        else:
            r = m
    return r


@wp.func
def _du(ug: wp.array(dtype=wp.vec3), flag: wp.array(dtype=wp.uint8), x: int, y: int, z: int, dx: int, dy: int,
        dz: int, nx: int, ny: int, nz: int, periodico_x: int, u0: wp.vec3) -> wp.vec3:
    """∂u/∂x_j por diferença central (unilateral junto a parede, sólido ou fora do túnel; 0 se os dois lados
    faltam)."""
    p = _vizinho(flag, x, y, z, dx, dy, dz, nx, ny, nz, periodico_x)
    m = _vizinho(flag, x, y, z, -dx, -dy, -dz, nx, ny, nz, periodico_x)
    r = wp.vec3(0.0)
    if p >= 0 and m >= 0:
        r = 0.5 * (ug[p] - ug[m])
    elif p >= 0:
        r = ug[p] - u0
    elif m >= 0:
        r = u0 - ug[m]
    return r


@wp.func
def _nut_wale(ug: wp.array(dtype=wp.vec3), flag: wp.array(dtype=wp.uint8), n: int, x: int, y: int, z: int,
              nx: int, ny: int, nz: int, periodico_x: int, cw2: float) -> float:
    """WALE (Nicoud & Ducros 1999): ν_t = (C_wΔ)²(Sd:Sd)^{3/2}/((S:S)^{5/2} + (Sd:Sd)^{5/4}), Δ = 1 célula,
    gradiente pelas diferenças finitas da velocidade do passo anterior."""
    u0 = ug[n]
    a = _du(ug, flag, x, y, z, 1, 0, 0, nx, ny, nz, periodico_x, u0)
    b = _du(ug, flag, x, y, z, 0, 1, 0, nx, ny, nz, periodico_x, u0)
    c = _du(ug, flag, x, y, z, 0, 0, 1, nx, ny, nz, periodico_x, u0)
    g = wp.mat33(a[0], b[0], c[0], a[1], b[1], c[1], a[2], b[2], c[2])     # g_ij = ∂u_i/∂x_j
    S = 0.5 * (g + wp.transpose(g))
    g2 = g * g
    tr = (g2[0, 0] + g2[1, 1] + g2[2, 2]) / 3.0
    Sd = 0.5 * (g2 + wp.transpose(g2)) - wp.mat33(tr, 0.0, 0.0, 0.0, tr, 0.0, 0.0, 0.0, tr)
    ss = wp.ddot(S, S)
    sd = wp.ddot(Sd, Sd)
    return cw2 * wp.pow(sd, 1.5) / (wp.pow(ss, 2.5) + wp.pow(sd, 1.25) + 1.0e-30)


@wp.func
def _dir_fachada(cod: int) -> wp.vec3:
    """Normal da fachada, apontando para o sólido: 1 −x, 2 +x, 3 −y, 4 +y, 5 −z, 6 +z."""
    d = wp.vec3(0.0)
    if cod == 1:
        d = wp.vec3(-1.0, 0.0, 0.0)
    elif cod == 2:
        d = wp.vec3(1.0, 0.0, 0.0)
    elif cod == 3:
        d = wp.vec3(0.0, -1.0, 0.0)
    elif cod == 4:
        d = wp.vec3(0.0, 1.0, 0.0)
    elif cod == 5:
        d = wp.vec3(0.0, 0.0, -1.0)
    elif cod == 6:
        d = wp.vec3(0.0, 0.0, 1.0)
    return d


@wp.func
def _achar(lista: wp.array(dtype=wp.int32), n: int) -> int:
    """Posição de n na lista ordenada das células de fachada (busca binária)."""
    a = int(0)
    b = lista.shape[0] - 1
    while a < b:
        m = (a + b) / 2
        if lista[m] < n:
            a = m + 1
        else:
            b = m
    return a


@wp.func
def _cd(i: int, d: wp.vec3) -> float:
    return float(_CX[i]) * d[0] + float(_CY[i]) * d[1] + float(_CZ[i]) * d[2]


@wp.func
def _reichardt_utau(U: float, y: float, nu: float) -> float:
    """u_τ da lei de Reichardt (1951), parede lisa: U/u_τ = ln(1 + κy⁺)/κ + 7,8(1 − e^{−y⁺/11} − (y⁺/11)e^{−y⁺/3}).
    Newton a partir do limite viscoso (u_τ = √(νU/y), por baixo)."""
    ut = wp.sqrt(nu * U / y)
    for _ in range(12):
        yp = y * ut / nu
        e11 = wp.exp(-yp / 11.0)
        e3 = wp.exp(-yp / 3.0)
        up = wp.log(1.0 + 0.41 * yp) / 0.41 + 7.8 * (1.0 - e11 - (yp / 11.0) * e3)
        dup = 1.0 / (1.0 + 0.41 * yp) + 7.8 * (e11 / 11.0 - e3 / 11.0 + (yp / 33.0) * e3)
        ut = ut - (ut * up - U) / (up + yp * dup)
        ut = wp.max(ut, 1.0e-12)
    return ut


@wp.func
def _uc(i: int, u: wp.vec3) -> float:
    return 6.0 * _W[i] * (float(_CX[i]) * u[0] + float(_CY[i]) * u[1] + float(_CZ[i]) * u[2])


@wp.func
def _dono_muro(flag: wp.array(dtype=wp.uint8), faces: int, x: int, y: int, z: int, nx: int, ny: int, nz: int,
               periodico_x: int) -> V27i:
    """Lei em todas as faces: a face (1 a 6, `_dir_fachada`) que responde por cada link que sai da célula e bate
    no sólido; 0 = o link não bate; 7 = bate só numa aresta ou num canto (nenhuma face da célula nesse lado).
    `faces` = máscara de bits (o bit 6 só marca que a célula tem algum link para o sólido)."""
    r = V27i()
    for i in range(27):
        o = int(0)
        if i > 0 and _vizinho(flag, x, y, z, _CX[i], _CY[i], _CZ[i], nx, ny, nz, periodico_x) == -4:
            if _CX[i] == -1 and (faces & 1) != 0:
                o = 1
            elif _CX[i] == 1 and (faces & 2) != 0:
                o = 2
            elif _CY[i] == -1 and (faces & 4) != 0:
                o = 3
            elif _CY[i] == 1 and (faces & 8) != 0:
                o = 4
            elif _CZ[i] == -1 and (faces & 16) != 0:
                o = 5
            elif _CZ[i] == 1 and (faces & 32) != 0:
                o = 6
            else:
                o = 7
        r[i] = o
    return r


@wp.func
def _corrigir_muro(h: V27, dono: V27i, faces: int, tauf: wp.array(dtype=wp.vec3), base: int) -> V27:
    """Correção (por link que sai) a somar ao bounce-back para cada face impor a sua tensão τ, também nas quinas,
    beirais e na fileira do chão, onde só parte dos 9 links da face bate no sólido. Com s = Σ w c e W = Σ w nos
    links da face: correção = −6 w (c − s/W)·u_w e M u_w = F − τ, com F = Σ 2 h (c − s/W) e M = 6 Σ w c (c − s/W)
    (só as componentes tangenciais). A soma das correções é zero (não cria massa) e a pressão não entra em F; na
    face plana inteira M = 1/3 e volta u_w = 3(F − τ), a conta da lei só nas faces planas. Os links que batem só numa
    aresta (área zero) deslizam ao longo dela: o par simétrico no eixo da aresta troca de lugar (reflexão especular)."""
    r = V27()
    k = int(1)
    while k <= 6:
        if (faces & (1 << (k - 1))) != 0:
            e1 = wp.vec3(0.0, 1.0, 0.0)
            e2 = wp.vec3(0.0, 0.0, 1.0)
            if k == 3 or k == 4:
                e1 = wp.vec3(1.0, 0.0, 0.0)
            elif k >= 5:
                e1 = wp.vec3(1.0, 0.0, 0.0)
                e2 = wp.vec3(0.0, 1.0, 0.0)
            sw = float(0.0)
            s1 = float(0.0)
            s2 = float(0.0)
            for i in range(27):
                if dono[i] == k:
                    sw += _W[i]
                    s1 += _W[i] * _cd(i, e1)
                    s2 += _W[i] * _cd(i, e2)
            s1 = s1 / sw                               # o link da normal é sempre desta face ou de outra já dona
            s2 = s2 / sw
            f1 = float(0.0)
            f2 = float(0.0)
            m11 = float(0.0)
            m12 = float(0.0)
            m22 = float(0.0)
            for i in range(27):
                if dono[i] == k:
                    a = _cd(i, e1) - s1
                    b = _cd(i, e2) - s2
                    f1 += 2.0 * h[i] * a
                    f2 += 2.0 * h[i] * b
                    m11 += 6.0 * _W[i] * a * a
                    m12 += 6.0 * _W[i] * a * b
                    m22 += 6.0 * _W[i] * b * b
            t = tauf[base + k - 1]
            f1 -= wp.dot(t, e1)
            f2 -= wp.dot(t, e2)
            det = m11 * m22 - m12 * m12
            u1 = float(0.0)
            u2 = float(0.0)
            if det > 1.0e-4:
                u1 = (m22 * f1 - m12 * f2) / det
                u2 = (m11 * f2 - m12 * f1) / det
            else:                                      # links demais faltando: só o eixo que ainda se resolve
                if m11 > 1.0e-2:
                    u1 = f1 / m11
                elif m22 > 1.0e-2:
                    u2 = f2 / m22
            for i in range(27):
                if dono[i] == k:
                    r[i] = -6.0 * _W[i] * ((_cd(i, e1) - s1) * u1 + (_cd(i, e2) - s2) * u2)
        k += 1
    par = V27i()                                       # o par na aresta; 0 = nenhum, ou mais de um eixo (canto)
    for i in range(1, 27):
        if dono[i] == 7:
            n = int(0)
            for eixo in range(3):
                p = _ESPELHO[3 * i + eixo]
                if p != i and dono[p] == 7 and dono[_MEIO[3 * i + eixo]] == 7:
                    n += 1
                    par[i] = p
            if n != 1:
                par[i] = 0
    for i in range(1, 27):
        if par[i] > 0 and par[par[i]] == i:            # troca só se os dois concordam: não cria massa
            r[i] = h[par[i]] - h[i]
    return r


@wp.kernel
def _passo(A: wp.array2d(dtype=wp.float32), flag: wp.array(dtype=wp.uint8), nx: int, ny: int, nz: int,
           impar: int, periodico_x: int, tau0_x: wp.array(dtype=wp.float32), cs2c_z: wp.array(dtype=wp.float32),
           g: wp.vec3, com_forca: int, chao_tipo: int, u_chao: wp.vec3,
           tau_chao: wp.array(dtype=wp.vec2), topo_tipo: int, u_topo: wp.vec3, tau_topo: wp.vec2,
           u_in: wp.array(dtype=wp.vec3), zona: int, G_x: wp.array(dtype=wp.float32),
           du: wp.array(dtype=wp.vec3), zx0: int, nzona: int, borda: wp.array(dtype=wp.uint8), nr: float,
           rref: wp.array(dtype=wp.float32), wale: int, cw2: float, ug_le: wp.array(dtype=wp.vec3),
           ug_es: wp.array(dtype=wp.vec3), fachada: int, fcod: wp.array(dtype=wp.uint8),
           flista: wp.array(dtype=wp.int32), tauf: wp.array(dtype=wp.vec3), fq: float):
    n = wp.tid()
    tipo = int(flag[n])
    if tipo == 1:
        return
    x = n % nx
    y = (n / nx) % ny
    z = n / (nx * ny)
    ft = V27()
    uwc = u_chao                                   # velocidade da parede do chão (e do topo)
    uwt = u_topo
    if impar == 0:
        for i in range(27):
            ft[i] = _ler(A, i, n)
    else:
        # quem vem do chão/topo é o pós-colisão do passo par desta célula, refletido
        if z == 1 and chao_tipo != 0:
            fx = float(0.0)
            fy = float(0.0)
            for i in range(27):
                if _CZ[i] == 1:
                    a = _ler(A, i, n)
                    fx -= 2.0 * a * float(_CX[i])
                    fy -= 2.0 * a * float(_CY[i])
            t = tau_chao[x + nx * y]
            uwc = wp.vec3(3.0 * (fx - t[0]), 3.0 * (fy - t[1]), 0.0)
        if z == nz - 1 and topo_tipo != 0:
            fx = float(0.0)
            fy = float(0.0)
            for i in range(27):
                if _CZ[i] == -1:
                    a = _ler(A, i, n)
                    fx -= 2.0 * a * float(_CX[i])
                    fy -= 2.0 * a * float(_CY[i])
            uwt = wp.vec3(3.0 * (fx + tau_topo[0]), 3.0 * (fy + tau_topo[1]), 0.0)
        cod = int(0)
        dfa = wp.vec3(0.0)
        uwf = wp.vec3(0.0)
        tw = wp.vec3(0.0)
        faces = int(0)
        base = int(0)
        dono = V27i()
        corr = V27()
        if fachada == 2:                              # lei em todas as faces (quinas e pé inclusive)
            faces = int(fcod[n])
            if faces != 0:
                base = 6 * _achar(flista, n)
                dono = _dono_muro(flag, faces, x, y, z, nx, ny, nz, periodico_x)
                h = V27()
                for i in range(27):
                    h[i] = _ler(A, _OP[i], n)
                corr = _corrigir_muro(h, dono, faces, tauf, base)
        elif fachada != 0:
            cod = int(fcod[n])
            if cod != 0:                              # lei de parede na fachada: parede móvel que impõe τ
                tw = tauf[_achar(flista, n)]
                dfa = _dir_fachada(cod)
                F = wp.vec3(0.0)
                for i in range(27):
                    if _cd(i, dfa) == -1.0:
                        F -= 2.0 * _ler(A, i, n) * wp.vec3(float(_CX[i]), float(_CY[i]), float(_CZ[i]))
                F = F - wp.dot(F, dfa) * dfa
                uwf = 3.0 * (F - tw)
        for i in range(27):
            m = _vizinho(flag, x, y, z, -_CX[i], -_CY[i], -_CZ[i], nx, ny, nz, periodico_x)
            if m >= 0:
                ft[i] = _ler(A, _OP[i], m)
            elif m == -2:
                ft[i] = _ler(A, i, n) + _uc(i, uwc)
            elif m == -3:
                ft[i] = _ler(A, i, n) + _uc(i, uwt)
            elif m == -4 and cod != 0 and _cd(i, dfa) == -1.0:
                ft[i] = _ler(A, i, n) + _uc(i, uwf)
            else:
                ft[i] = _ler(A, i, n) + corr[_OP[i]]

    uin = wp.vec3(0.0)
    if tipo == 2:
        uin = u_in[y + ny * z]
    dU = g
    if zona == 1:
        dU = g + G_x[x] * du[y + ny * z]
    elif zona == 2:                                  # zona congelada: um d(y, z) por coluna x da zona
        xi = x - zx0
        if xi >= 0 and xi < nzona:
            dU = g + G_x[x] * du[xi * ny * nz + y + ny * z]
    nut = float(-1.0)
    if wale != 0:
        rr = float(1.0)
        jj = wp.vec3(0.0)
        for i in range(27):
            rr += ft[i]
            jj += ft[i] * wp.vec3(float(_CX[i]), float(_CY[i]), float(_CZ[i]))
        ug_es[n] = jj / rr                            # velocidade deste passo, para o gradiente do próximo
        if tipo == 0:
            nut = _nut_wale(ug_le, flag, n, x, y, z, nx, ny, nz, periodico_x, cw2)
    fs = _colidir(ft, tipo, tau0_x[x], cs2c_z[z], dU, com_forca, uin, int(borda[n]), nr, rref, y + ny * z, nut, fq)

    if impar == 0:
        for i in range(27):
            _gravar(A, _OP[i], n, fs[i])
    else:
        # o pós-colisão deste passo que vai para o chão/topo volta refletido para a própria célula
        if z == 1 and chao_tipo != 0:
            fx = float(0.0)
            fy = float(0.0)
            for i in range(27):
                if _CZ[i] == -1:
                    fx += 2.0 * fs[i] * float(_CX[i])
                    fy += 2.0 * fs[i] * float(_CY[i])
            t = tau_chao[x + nx * y]
            uwc = wp.vec3(3.0 * (fx - t[0]), 3.0 * (fy - t[1]), 0.0)
        if z == nz - 1 and topo_tipo != 0:
            fx = float(0.0)
            fy = float(0.0)
            for i in range(27):
                if _CZ[i] == 1:
                    fx += 2.0 * fs[i] * float(_CX[i])
                    fy += 2.0 * fs[i] * float(_CY[i])
            uwt = wp.vec3(3.0 * (fx + tau_topo[0]), 3.0 * (fy + tau_topo[1]), 0.0)
        if cod != 0:
            F = wp.vec3(0.0)
            for i in range(27):
                if _cd(i, dfa) == 1.0:
                    F += 2.0 * fs[i] * wp.vec3(float(_CX[i]), float(_CY[i]), float(_CZ[i]))
            F = F - wp.dot(F, dfa) * dfa
            uwf = 3.0 * (F - tw)
        if faces != 0:
            corr = _corrigir_muro(fs, dono, faces, tauf, base)
        for i in range(27):
            m = _vizinho(flag, x, y, z, _CX[i], _CY[i], _CZ[i], nx, ny, nz, periodico_x)
            if m >= 0:
                _gravar(A, i, m, fs[i])
            elif m == -2:
                _gravar(A, _OP[i], n, fs[i] - _uc(i, uwc))
            elif m == -3:
                _gravar(A, _OP[i], n, fs[i] - _uc(i, uwt))
            elif m == -4:
                if cod != 0 and _cd(i, dfa) == 1.0:
                    _gravar(A, _OP[i], n, fs[i] - _uc(i, uwf))
                else:
                    _gravar(A, _OP[i], n, fs[i] + corr[i])


@wp.kernel
def _marcar_borda(flag: wp.array(dtype=wp.uint8), nx: int, ny: int, nz: int, periodico_x: int,
                  borda: wp.array(dtype=wp.uint8)):
    """Células de fluido com algum link para fora em x, chão, topo ou sólido (colidem com BGK): 2 se todos esses
    links vão para o sólido da máscara (prédio: faces, quinas, beirais), 1 nas outras (chão, topo, entrada e
    saída, e a fileira do prédio junto ao chão)."""
    n = wp.tid()
    if int(flag[n]) == 1:
        return
    x = n % nx
    y = (n / nx) % ny
    z = n / (nx * ny)
    muro = int(0)
    outro = int(0)
    for i in range(27):
        m = _vizinho(flag, x, y, z, _CX[i], _CY[i], _CZ[i], nx, ny, nz, periodico_x)
        if m == -4:
            muro = 1
        elif m < 0:
            outro = 1
    b = int(0)
    if outro != 0:
        b = 1
    elif muro != 0:
        b = 2
    borda[n] = wp.uint8(b)


@wp.func
def _macro_no(A: wp.array2d(dtype=wp.float32), n: int, tipo: int, uin: wp.vec3, g: wp.vec3) -> wp.vec4:
    """(ρ, u_x, u_y, u_z) físicos (u + g/2) de uma célula, depois de um número par de passos."""
    rho = float(1.0)
    u = wp.vec3(0.0)
    if tipo != 1:
        s0 = float(0.0)
        sm = float(0.0)
        sp = float(0.0)
        j = wp.vec3(0.0)
        for i in range(27):
            a = _ler(A, i, n)
            j += a * wp.vec3(float(_CX[i]), float(_CY[i]), float(_CZ[i]))
            if _CX[i] == 0:
                s0 += a
            elif _CX[i] == -1:
                sm += a
            else:
                sp += a
        if tipo == 2:
            u = uin
            rho = (1.0 + s0 + 2.0 * sm) / (1.0 - u[0])
        elif tipo == 3:
            u = wp.vec3(s0 + 2.0 * sp, 0.0, 0.0)
        else:
            rho = 1.0 + s0 + sm + sp
            u = j / rho + 0.5 * g
    return wp.vec4(rho, u[0], u[1], u[2])


@wp.kernel
def _macro(A: wp.array2d(dtype=wp.float32), flag: wp.array(dtype=wp.uint8), nx: int, ny: int, g: wp.vec3,
           u_in: wp.array(dtype=wp.vec3), zona: int, G_x: wp.array(dtype=wp.float32),
           du: wp.array(dtype=wp.vec3), zx0: int, nzona: int, nyz: int,
           rho_out: wp.array(dtype=wp.float32), u_out: wp.array(dtype=wp.vec3)):
    """Densidade e velocidade física (u + Δu/2, Δu = g + força da zona). Válido depois de um número
    par de passos."""
    n = wp.tid()
    yz = (n / nx) % ny + ny * (n / (nx * ny))
    dU = g
    if zona == 1:
        dU = g + G_x[n % nx] * du[yz]
    elif zona == 2:
        xi = n % nx - zx0
        if xi >= 0 and xi < nzona:
            dU = g + G_x[n % nx] * du[xi * nyz + yz]
    m = _macro_no(A, n, int(flag[n]), u_in[yz], dU)
    rho_out[n] = m[0]
    u_out[n] = wp.vec3(m[1], m[2], m[3])


@wp.kernel
def _chao_log(A: wp.array2d(dtype=wp.float32), flag: wp.array(dtype=wp.uint8), nx: int, ny: int, nz: int,
              g: wp.vec3, u_in: wp.array(dtype=wp.vec3), eps: float, z0: float,
              filt1: wp.array(dtype=wp.vec2), filts: wp.array(dtype=wp.vec2), tau_chao: wp.array(dtype=wp.vec2),
              ks: int):
    """iMEM (Asmuth et al. 2021): uma thread por coluna, depois do passo ímpar. Filtra no tempo a
    velocidade da camada 1 (direção) e a da camada de amostra (`ks`, padrão 2; a mais alta até `ks` com o ar
    livre desde o chão, 1 sob um beiral) e impõe
    τ = u*²·Ū1/|Ū1|, com u* = κ|Ū_s|/ln((z_s + z0)/z0) (ρ_w = 1; forma de parede rugosa, a mesma da
    entrada; 5-vento-ia.md, diagnóstico rápido × padrão)."""
    c = wp.tid()
    y = c / nx
    n1 = c + nx * ny
    if int(flag[n1]) == 1:
        tau_chao[c] = wp.vec2(0.0)
        return
    m1 = _macro_no(A, n1, int(flag[n1]), u_in[y + ny], g)
    u1 = wp.vec2(m1[1], m1[2])
    us = u1
    zs = float(0.5)
    k = int(2)
    livre = int(1)
    while k <= ks and k < nz - 1 and livre != 0:
        nk = n1 + (k - 1) * nx * ny
        if int(flag[nk]) == 1:
            livre = 0
        else:
            mk = _macro_no(A, nk, int(flag[nk]), u_in[y + k * ny], g)
            us = wp.vec2(mk[1], mk[2])
            zs = float(k) - 0.5
        k += 1
    f1 = (1.0 - eps) * filt1[c] + eps * u1
    fs = (1.0 - eps) * filts[c] + eps * us
    filt1[c] = f1
    filts[c] = fs
    t = wp.vec2(0.0)
    l1 = wp.length(f1)
    if l1 > 0.0:
        ue = 0.41 * wp.length(fs) / wp.log((zs + z0) / z0)
        t = (ue * ue / l1) * f1
    tau_chao[c] = t


@wp.kernel
def _fachada_lei(A: wp.array2d(dtype=wp.float32), flag: wp.array(dtype=wp.uint8), nx: int, ny: int,
                 g: wp.vec3, u_in: wp.array(dtype=wp.vec3), nu: float, fcod: wp.array(dtype=wp.uint8),
                 flista: wp.array(dtype=wp.int32), tauf: wp.array(dtype=wp.vec3)):
    """Depois do passo ímpar: τ = u_τ²·û_t1 em cada célula de fachada, u_τ da lei de Reichardt com a
    velocidade tangencial instantânea da 2ª célula (y = 1,5) e a direção da 1ª (y = 0,5)."""
    j = wp.tid()
    n = flista[j]
    cod = int(fcod[n])
    d = _dir_fachada(cod)
    yz = (n / nx) % ny + ny * (n / (nx * ny))
    m1 = _macro_no(A, n, int(flag[n]), u_in[yz], g)
    u1 = wp.vec3(m1[1], m1[2], m1[3])
    u1 = u1 - wp.dot(u1, d) * d
    ns = n - (int(d[0]) + nx * (int(d[1]) + ny * int(d[2])))      # um passo para longe da parede
    us = u1
    ys = float(0.5)
    if ns >= 0 and ns < flag.shape[0] and int(flag[ns]) == 0:
        ms = _macro_no(A, ns, 0, u_in[yz], g)
        us = wp.vec3(ms[1], ms[2], ms[3])
        us = us - wp.dot(us, d) * d
        ys = 1.5
    t = wp.vec3(0.0)
    l1 = wp.length(u1)
    ls = wp.length(us)
    if l1 > 0.0 and ls > 0.0:
        ut = _reichardt_utau(ls, ys, nu)
        t = (ut * ut / l1) * u1
    tauf[j] = t


@wp.kernel
def _fachada_lei_toda(A: wp.array2d(dtype=wp.float32), flag: wp.array(dtype=wp.uint8), nx: int, ny: int,
                      g: wp.vec3, u_in: wp.array(dtype=wp.vec3), nu: float, fcod: wp.array(dtype=wp.uint8),
                      flista: wp.array(dtype=wp.int32), tauf: wp.array(dtype=wp.vec3)):
    """Como `_fachada_lei`, para cada face sólida da célula (tauf[6j + face − 1])."""
    j = wp.tid()
    n = flista[j]
    faces = int(fcod[n])
    yz = (n / nx) % ny + ny * (n / (nx * ny))
    m1 = _macro_no(A, n, int(flag[n]), u_in[yz], g)
    ua = wp.vec3(m1[1], m1[2], m1[3])
    k = int(1)
    while k <= 6:
        t = wp.vec3(0.0)
        if (faces & (1 << (k - 1))) != 0:
            d = _dir_fachada(k)
            u1 = ua - wp.dot(ua, d) * d
            us = u1
            ys = float(0.5)
            ns = n - (int(d[0]) + nx * (int(d[1]) + ny * int(d[2])))
            oposta = k + 1                             # parede dos dois lados (rua de 1 célula): amostra a própria
            if k % 2 == 0:
                oposta = k - 1
            if ns >= nx * ny and ns < flag.shape[0] and (faces & (1 << (oposta - 1))) == 0 and int(flag[ns]) == 0:
                ms = _macro_no(A, ns, 0, u_in[yz], g)
                us = wp.vec3(ms[1], ms[2], ms[3])
                us = us - wp.dot(us, d) * d
                ys = 1.5
            l1 = wp.length(u1)
            ls = wp.length(us)
            if l1 > 0.0 and ls > 0.0:
                ut = _reichardt_utau(ls, ys, nu)
                t = (ut * ut / l1) * u1
        tauf[6 * j + k - 1] = t
        k += 1


@wp.kernel
def _iniciar(A: wp.array2d(dtype=wp.float32), flag: wp.array(dtype=wp.uint8), nxy: int,
             u_z: wp.array(dtype=wp.vec3), drho: float):
    n = wp.tid()
    f = V27()
    if int(flag[n]) != 1:
        f = _feq(drho, 1.0 + drho, u_z[n / nxy])
    for i in range(27):
        _gravar(A, i, n, f[i])


# ---------- interface em Python ----------
@dataclass
class Contornos:
    """x: "periodico" | "tunel" (entrada em x = 0, saída em x = nx − 1). Chão e topo: "parede"
    (velocidade dada) | "tensao" (tensão imposta τ = (τ_x, τ_y), em unidades de rede; 0 = deslizante).
    Chão "log": modelo de parede iMEM com rugosidade z0 (células); o filtro no tempo usa
    T_f = 1,5/(κ·u_estrela_ref) passos (u* de referência, o da entrada)."""
    x: str = "periodico"
    chao: str = "parede"
    u_chao: tuple = (0.0, 0.0, 0.0)
    tau_chao: tuple = (0.0, 0.0)
    z0: float = 0.0
    u_estrela_ref: float = 0.0
    amostra_chao: int = 2               # camada de amostra do chão log (2 = como sempre; 3+ contra o
                                        # descasamento da camada log, Kawai & Larsson 2012)
    topo: str = "parede"
    u_topo: tuple = (0.0, 0.0, 0.0)
    tau_topo: tuple = (0.0, 0.0)


class Simulacao:
    """LBM D3Q27 numa grade (nx, ny, nz). `solido` [x, y, z] marca prédios; a camada z = 0 é sempre o
    chão fantasma. `nu` em unidades de rede; `forca` = aceleração g por passo; `esponja` = (x_s, L) em
    células: ν += ν_max·((x − x_s)/L)² a partir de x_s."""

    GRUPO = 50                                     # pares de passos por grafo CUDA

    def __init__(self, forma, nu: float, solido=None, contornos: Contornos | None = None, cs: float = 0.10,
                 forca=(0.0, 0.0, 0.0), esponja=None, dispositivo: str = "cuda:0",
                 mistura: float | None = None, sem_eco: float = 0.0, sgs: str = "smagorinsky",
                 cw: float = 0.325, fachada: bool | str = False, cs_quina: float | None = None,
                 mistura_ate: float | None = None):
        """`mistura`: λ (células) do comprimento de mistura de Blackadar junto ao chão,
        l(z) = max(C_s, κ(z + z₀)/(1 + κ(z + z₀)/λ)), z₀ do chão log (0 nos outros); None = Smagorinsky
        puro (5-vento-ia.md, 5a3 e diagnóstico rápido × padrão). `sem_eco` > 0: entrada sem eco
        (ver `_colidir`), com ε = sem_eco por passo no filtro de ρ_ref. `cs_quina`: C_s do Smagorinsky nas
        células de borda junto só ao prédio (faces, quinas e beirais; com WALE, o piso de estabilidade delas);
        None = o mesmo `cs` (como até 2026-12-17). Frente das quinas, 5-vento-ia.md.
        `mistura_ate` (células, com `mistura`): o comprimento de mistura só vale até essa altura e cai linear até o
        C_s no dobro dela (camada junto ao chão mal resolvida; o resto segue LES). None = em toda a altura.
        `fachada`: lei de parede nos prédios: False (bounce-back) | True ou "plana" (só onde os 9 vizinhos do lado da
        parede são sólido) | "toda" (todas as faces, com beirais, quinas e a fileira do chão; frente das ruas
        estreitas, 5-vento-ia.md)."""
        if fachada not in (False, True, "plana", "toda"):
            raise ValueError(f"fachada: {fachada}")
        self.sem_eco = float(sem_eco)
        # modelo de submalha: "smagorinsky" (C_s, ou o comprimento de mistura) | "wale" (C_w; C_w² ≈ 10,6·C_s²,
        # 0,325 para C_s = 0,10). O WALE pede o gradiente inteiro da velocidade: dois campos a mais (24 B/célula)
        if sgs not in ("smagorinsky", "wale"):
            raise ValueError(f"sgs: {sgs}")
        if sgs == "wale" and mistura is not None:
            raise ValueError("WALE e comprimento de mistura juntos ainda não foram implementados")
        self.sgs, self.cw2 = sgs, float(cw) ** 2              # ε do filtro de ρ_ref da entrada sem eco (0 = Zou–He puro)
        self.forma = nx, ny, nz = tuple(int(v) for v in forma)
        self.celulas = nx * ny * nz
        self.contornos = c = contornos or Contornos()
        self.disp = wp.get_device(dispositivo)
        bandeira = np.zeros((nx, ny, nz), dtype=np.uint8)
        if solido is not None:
            bandeira[np.asarray(solido, dtype=bool)] = SOLIDO
        bandeira[:, :, 0] = SOLIDO
        if c.x == "tunel":
            for xx, t in ((0, ENTRADA), (nx - 1, SAIDA)):
                fatia = bandeira[xx, :, 1:]
                fatia[fatia != SOLIDO] = t
        elif c.x != "periodico":
            raise ValueError(f"x: {c.x}")
        self._bandeira = bandeira
        # lei de parede nas fachadas (item 3): só nas células cujos 9 vizinhos do lado da parede são sólido
        # (a face plana); quinas, beirais e a fileira junto ao chão ficam com o bounce-back de sempre
        self.fachada = {False: 0, True: 1, "plana": 1, "toda": 2}[fachada]
        self.nu = float(nu)
        cod = np.zeros((nx, ny, nz), dtype=np.uint8)
        if self.fachada:
            sol = bandeira == SOLIDO
            sol[:, :, 0] = False                    # o chão fantasma é do chão, não da fachada
            flu = bandeira == 0
            for k, (eixo, s_) in enumerate(((0, -1), (0, 1), (1, -1), (1, 1), (2, -1), (2, 1)), start=1):
                viz = np.roll(sol, -s_, axis=eixo)  # sólido na célula vizinha na direção s_
                if self.fachada == 2:               # máscara de bits das faces sólidas
                    cod[flu & viz] |= np.uint8(1 << (k - 1))
                    continue
                plano = np.ones_like(sol)
                outros = [e for e in (0, 1, 2) if e != eixo]
                for a_ in (-1, 0, 1):
                    for b_ in (-1, 0, 1):
                        plano &= np.roll(np.roll(viz, -a_, axis=outros[0]), -b_, axis=outros[1])
                cod[flu & plano & (cod == 0)] = k
            if c.x == "tunel":
                cod[0], cod[-1] = 0, 0
        if self.fachada == 2:                       # bit 6: qualquer link para o sólido (arestas e cantos)
            perto = np.zeros_like(sol)
            for dx, dy, dz in C[1:]:
                perto |= np.roll(sol, (dx, dy, dz), axis=(0, 1, 2))
            cod[flu & perto] |= np.uint8(64)
            if c.x == "tunel":
                cod[0], cod[-1] = 0, 0
        cod_n = cod.ravel(order="F")
        lista = np.flatnonzero(cod_n).astype(np.int32)                # ordenada: busca binária no kernel
        self.n_fachada = len(lista)
        if not self.fachada or self.n_fachada == 0:
            self.fachada, cod_n, lista = 0, np.zeros(1, np.uint8), np.zeros(1, np.int32)
        self.fcod = wp.array(cod_n, dtype=wp.uint8, device=self.disp)
        self.flista = wp.array(lista, dtype=wp.int32, device=self.disp)
        self.tauf = wp.zeros(len(lista) * (6 if self.fachada == 2 else 1), dtype=wp.vec3, device=self.disp)    # τ só nas células de fachada
        self.flag = wp.array(bandeira.ravel(order="F"), dtype=wp.uint8, device=self.disp)
        self.borda = wp.zeros(self.celulas, dtype=wp.uint8, device=self.disp)
        wp.launch(_marcar_borda, dim=self.celulas, inputs=[self.flag, nx, ny, nz, int(c.x == "periodico"), self.borda],
                  device=self.disp)
        self.A = wp.zeros((27, self.celulas), dtype=wp.float32, device=self.disp)
        self.tau0 = 3.0 * nu + 0.5
        nu_x = np.full(nx, nu, dtype=np.float64)
        if esponja is not None:
            x_s, comp = esponja
            x = np.arange(nx)
            nu_x += np.where(x >= x_s, NU_ESPONJA * ((x - x_s) / comp) ** 2, 0.0)
        self.tau0_x = wp.array((0.5 + 3.0 * nu_x).astype(np.float32), device=self.disp)
        self.cs2c = 18.0 * math.sqrt(2.0) * cs * cs
        self.fq = 1.0 if cs_quina is None or cs <= 0.0 else float(cs_quina / cs) ** 2
        l2 = np.full(nz, cs * cs)                  # comprimento do modelo² por camada (células²)
        if mistura is not None:                    # comprimento de mistura de Blackadar junto ao chão
            z0c = float(c.z0) if c.chao == "log" else 0.0
            kz = KAPPA * (np.arange(nz) - 0.5 + z0c)
            l2 = np.maximum(l2, (kz / (1.0 + kz / mistura)) ** 2)
            if mistura_ate is not None:
                peso = np.clip(2.0 - (np.arange(nz) - 0.5) / float(mistura_ate), 0.0, 1.0)
                l2 = (cs + peso * (np.sqrt(l2) - cs)) ** 2
            l2[0] = cs * cs
        self.cs2c_z = wp.array((18.0 * math.sqrt(2.0) * l2).astype(np.float32), device=self.disp)
        self.g = wp.vec3(*(float(v) for v in forca))
        self.tau_chao = wp.array(np.tile(np.asarray(c.tau_chao, dtype=np.float32), (nx * ny, 1)),
                                 dtype=wp.vec2, device=self.disp)
        self.u_in = wp.zeros(ny * nz, dtype=wp.vec3, device=self.disp)
        self.rho_ref = wp.array(np.ones(ny * nz, dtype=np.float32), device=self.disp)
        self.zona = 0
        self.zx0, self.nzona = 0, 1
        self.G_x = wp.zeros(nx, dtype=wp.float32, device=self.disp)
        self.du = wp.zeros(ny * nz, dtype=wp.vec3, device=self.disp)
        self.ganchos: list = []                    # funções chamadas antes de cada par de passos
        if c.chao == "log":
            if not (c.z0 > 0.0 and c.u_estrela_ref > 0.0):
                raise ValueError("chão log precisa de z0 > 0 e u_estrela_ref > 0")
            self.eps_filtro = min(1.0, 2.0 * KAPPA * c.u_estrela_ref / 1.5)   # ε = 2/T_f por par
            self.filt1 = wp.zeros(nx * ny, dtype=wp.vec2, device=self.disp)
            self.filts = wp.zeros(nx * ny, dtype=wp.vec2, device=self.disp)
        self._rho = wp.zeros(self.celulas, dtype=wp.float32, device=self.disp)
        self._u = wp.zeros(self.celulas, dtype=wp.vec3, device=self.disp)
        nug = self.celulas if self.sgs == "wale" else 1                 # velocidades do passo anterior (WALE)
        self.ug0 = wp.zeros(nug, dtype=wp.vec3, device=self.disp)
        self.ug1 = wp.zeros(nug, dtype=wp.vec3, device=self.disp)
        self.passos = 0
        self._grafos: dict[int, Any] = {}

    # ----- estado -----
    def bytes_por_celula(self) -> float:
        return (self.A.capacity + self.flag.capacity + self.borda.capacity + self.ug0.capacity
                + self.ug1.capacity + self.fcod.capacity + self.flista.capacity + self.tauf.capacity) / self.celulas

    def iniciar(self, u=(0.0, 0.0, 0.0), rho: float = 1.0):
        """Equilíbrio com velocidade u: (3,) uniforme ou (3, nz) por camada."""
        nx, ny, nz = self.forma
        u = np.asarray(u, dtype=np.float32)
        u_z = np.broadcast_to(u.reshape(3, -1), (3, nz)).T.copy()
        wp.launch(_iniciar, dim=self.celulas,
                  inputs=[self.A, self.flag, nx * ny, wp.array(u_z, dtype=wp.vec3, device=self.disp),
                          float(rho - 1.0)], device=self.disp)
        self.passos = 0
        if self.contornos.chao == "log":
            self._chao_log(1.0)                    # filtros partem do estado inicial
        if self.fachada:
            self._fachada_lei()

    def _fachada_lei(self):
        nx, ny, _ = self.forma
        wp.launch(_fachada_lei_toda if self.fachada == 2 else _fachada_lei, dim=self.n_fachada, inputs=[self.A, self.flag, nx, ny, self.g, self.u_in,
                                                           self.nu, self.fcod, self.flista, self.tauf],
                  device=self.disp)

    def _chao_log(self, eps: float):
        nx, ny, nz = self.forma
        wp.launch(_chao_log, dim=nx * ny, inputs=[self.A, self.flag, nx, ny, nz, self.g, self.u_in, eps,
                                                  float(self.contornos.z0), self.filt1, self.filts, self.tau_chao,
                                                  int(self.contornos.amostra_chao)],
                  device=self.disp)

    def impor_entrada(self, u_in):
        """Velocidade na entrada do túnel, (3, ny, nz) em unidades de rede."""
        u_in = np.asarray(u_in, dtype=np.float32)
        self.u_in.assign(np.ascontiguousarray(u_in.transpose(2, 1, 0).reshape(-1, 3)))

    def zona_forca(self, x_c: float, sigma: float, congelada: bool = False):
        """Zona de força: Δu(x, y, z) = G(x)·d(y, z), G gaussiana com Σ_x G = 1 (d por `impor_zona`
        ou escrito em `du_torch()` por um gancho). `congelada`: G só em x_c ± 3σ e um d(x, y, z) por coluna
        da zona (`du_torch()` (nzona, 3, ny, nz)), para quem escreve d com o atraso do transporte
        (turbulência congelada: a zona não filtra o sinal em x; 5-vento-ia.md, "turbulência de entrada")."""
        nx, ny, nz = self.forma
        x = np.arange(nx, dtype=np.float64)
        g = np.exp(-0.5 * ((x - x_c) / sigma) ** 2)
        if congelada:
            x0, x1 = max(0, int(math.floor(x_c - 3 * sigma))), min(nx, int(math.ceil(x_c + 3 * sigma)) + 1)
            g[:x0] = 0.0
            g[x1:] = 0.0
            self.zx0, self.nzona = x0, x1 - x0
            self.du = wp.zeros(self.nzona * ny * nz, dtype=wp.vec3, device=self.disp)
        self.G_x.assign((g / g.sum()).astype(np.float32))
        self.zona = 2 if congelada else 1
        self._grafos.clear()

    def impor_zona(self, d):
        """d (3, ny, nz): incremento de velocidade por passo, somado com o peso G(x) (na zona congelada, o
        mesmo d em todas as colunas)."""
        d = np.asarray(d, dtype=np.float32)
        d = np.ascontiguousarray(d.transpose(2, 1, 0).reshape(-1, 3))
        self.du.assign(np.tile(d, (self.nzona, 1)) if self.zona == 2 else d)

    def du_torch(self):
        """Vista torch (3, ny, nz) de d, sem cópia (escrever nela muda a força); (nzona, 3, ny, nz) na zona
        congelada."""
        import torch
        nx, ny, nz = self.forma
        t = torch.utils.dlpack.from_dlpack(wp.to_dlpack(self.du))
        if self.zona == 2:
            return t.view(self.nzona, nz, ny, 3).permute(0, 3, 2, 1)
        return t.view(nz, ny, 3).permute(2, 1, 0)

    # ----- passos -----
    def _argumentos(self, impar: int) -> list:
        c, (nx, ny, nz) = self.contornos, self.forma
        return [self.A, self.flag, nx, ny, nz, impar, int(c.x == "periodico"), self.tau0_x, self.cs2c_z,
                self.g, int(self.zona != 0 or any(v != 0 for v in self.g)), _TIPOS_CHAO[c.chao], wp.vec3(*c.u_chao),
                self.tau_chao, _TIPOS_TOPO[c.topo], wp.vec3(*c.u_topo), wp.vec2(*c.tau_topo), self.u_in,
                self.zona, self.G_x, self.du, self.zx0, self.nzona, self.borda, self.sem_eco, self.rho_ref,
                int(self.sgs == "wale"), self.cw2, (self.ug0, self.ug1)[1 - impar], (self.ug0, self.ug1)[impar],
                int(self.fachada), self.fcod, self.flista, self.tauf, self.fq]

    def _par(self):
        for impar in (0, 1):
            wp.launch(_passo, dim=self.celulas, inputs=self._argumentos(impar), device=self.disp)
        if self.contornos.chao == "log":
            self._chao_log(self.eps_filtro)        # a tensão nova vale a partir do próximo passo ímpar
        if self.fachada:
            self._fachada_lei()

    def _grafo(self, pares: int):
        if pares not in self._grafos:
            with wp.ScopedCapture(device=self.disp) as cap:
                for _ in range(pares):
                    self._par()
            self._grafos[pares] = cap.graph
        return self._grafos[pares]

    def avancar(self, passos: int):
        pares, sobra = divmod(int(passos), 2)
        if self.ganchos:                           # gerador em torch: sem grafo, no fluxo do torch
            import torch
            with wp.ScopedStream(wp.stream_from_torch(torch.cuda.current_stream())):
                for _ in range(pares):
                    for f in self.ganchos:
                        f()
                    self._par()
        elif self.disp.is_cuda:
            grupos, resto = divmod(pares, self.GRUPO)
            for _ in range(grupos):
                wp.capture_launch(self._grafo(self.GRUPO))
            for _ in range(resto):
                wp.capture_launch(self._grafo(1))
        else:
            for _ in range(pares):
                self._par()
        if sobra:
            if self.contornos.chao == "log" or self.fachada:
                raise ValueError("chão log ou lei de parede nas fachadas: avance um número par de passos")
            wp.launch(_passo, dim=self.celulas, inputs=self._argumentos(self.passos % 2), device=self.disp)
        self.passos += int(passos)

    def ate_estacionar(self, max_passos: int, intervalo: int = 2000, tol: float = 1e-7, escala: float = 1.0) -> int:
        anterior = self.velocidade()
        while self.passos < max_passos:
            self.avancar(intervalo)
            atual = self.velocidade()
            if np.abs(atual - anterior).max() / escala < tol:
                break
            anterior = atual
        return self.passos

    # ----- salvar e retomar (checkpoint) -----
    _ESTADO = ("A", "rho_ref", "tau_chao", "filt1", "filts", "ug0", "ug1", "tauf")   # tudo o que os passos mudam

    def estado(self) -> dict:
        """Cópia em CPU (tensores torch) do que muda com os passos: populações, ρ_ref da entrada sem eco,
        filtros e tensão do chão log, contador. A configuração (forma, ν, contornos, zona, entrada) não
        entra: quem retoma monta a simulação do mesmo jeito e chama `restaurar`."""
        e = {n: wp.to_torch(getattr(self, n)).cpu() for n in self._ESTADO if hasattr(self, n)}
        return {**e, "passos": self.passos, "forma": self.forma}

    def restaurar(self, e: dict):
        if tuple(e["forma"]) != self.forma:
            raise ValueError(f"checkpoint de outra grade: {tuple(e['forma'])} ≠ {self.forma}")
        for n in self._ESTADO:
            if n in e:
                wp.to_torch(getattr(self, n)).copy_(e[n])
        self.passos = int(e["passos"])

    # ----- saídas -----
    def _macros(self):
        if self.passos % 2:
            raise RuntimeError("velocidade e densidade só depois de um número par de passos")
        wp.launch(_macro, dim=self.celulas, inputs=[self.A, self.flag, self.forma[0], self.forma[1], self.g,
                                                    self.u_in, self.zona, self.G_x, self.du, self.zx0,
                                                    self.nzona, self.forma[1] * self.forma[2], self._rho, self._u],
                  device=self.disp)

    def _campo(self, a: np.ndarray) -> np.ndarray:
        nx, ny, nz = self.forma
        return a.reshape(nz, ny, nx, -1).transpose(3, 2, 1, 0)

    def velocidade(self) -> np.ndarray:
        """(3, nx, ny, nz), unidades de rede."""
        self._macros()
        return self._campo(self._u.numpy())

    def tensao_chao(self) -> np.ndarray:
        """(nx, ny, 2): tensão imposta no chão (unidades de rede, ρ_w = 1)."""
        nx, ny, _ = self.forma
        return self.tau_chao.numpy().reshape(ny, nx, 2).transpose(1, 0, 2)

    def densidade(self) -> np.ndarray:
        """(nx, ny, nz)."""
        self._macros()
        return self._campo(self._rho.numpy())[0]
