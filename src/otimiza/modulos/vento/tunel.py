"""Simulação de uma direção de vento no túnel (5a2): contornos, máscaras, perfil e média no tempo.

Contornos (sempre os mesmos, na mesma ordem e com os mesmos valores fixos → a mesma assinatura do
XLB para todas as direções, variantes e perfis; ver o aviso em `lbm.py`):
  1. entrada (x = 0): velocidade normal regularizada; o perfil u(z) vai como **dado** em cada nó
     (`lbm.impor_dado_contorno`), não como parâmetro;
  2. saída (x = fim): "DoNothing" do XLB — o nó não recebe nada de fora e fica no estado inicial
     (ρ = 1 e o perfil de entrada), a 15H depois da geometria. As saídas "livres" do XLB 0.3.2
     (extrapolação) acumulam massa e as de pressão divergem (testes da 5a2 em `docs/decisoes`).
     Os cantos da entrada no chão e no topo também ficam presos no perfil;
  3. prédios: bounce-back "halfway" (parede na face da célula), pela máscara de
     `lbm.marcar_solido`. Chão: camada fantasma em z = 0 com reflexão espelhada (deslizamento livre,
     `lbm.chao_deslizante`); com `Tunel.chao = "rugoso"`, mais o atrito da lei log
     (`lbm.chao_rugoso`) e a entrada em perfil log (ver `docs/decisoes/5-vento-ia.md`);
  4. topo: parede que corre a U_TOPO (bounce-back com parede móvel): não deixa ar entrar nem sair
     e arrasta o ar na velocidade do perfil lá em cima (no lugar do deslizamento livre do plano,
     que o XLB 0.3.2 não tem).
Lados (y): periódicos (também no lugar do deslizamento livre); com bloqueio ≤ 3% e 5H de cada
lado equivale a uma fileira de prédios iguais bem afastados.

Colisão: BGK com LES de Smagorinsky (D3Q27). O escoamento real (Re ~ 10⁶–10⁷) fica fora do
alcance de qualquer grade, e com quinas vivas o resultado quase não depende de Re: usa-se Re_H alto
(1e5) e a viscosidade de submalha da LES segura a estabilidade (o KBC criava picos espúrios na
saída).
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np
import torch
import warp as wp
from xlb.operator.boundary_condition import DoNothingBC, HalfwayBounceBackBC, RegularizedBC

from otimiza.modulos.vento import lbm
from otimiza.modulos.vento.dominio import U_TOPO, Tunel

RE_H = 1e5
CAMADA_AMOSTRA = 3   # camada de ar de onde o atrito tira a velocidade (Kawai & Larsson 2012)
CAMADAS_ATRITO = 3   # atrito distribuído: camadas de ar que perdem a tensão (amostra na seguinte)
COLISAO = "SmagorinskyLESBGK"   # LES; o KBC criava picos na saída com Re alto (ver docs)


def _face(forma, eixo: int, pos: int, z_de: int = 0, z_ate: int | None = None) -> list:
    """Índices (3, n) de uma face da grade (eixo x ou z), opcionalmente só z_de ≤ z < z_ate."""
    nx, ny, nz = forma
    z_ate = nz if z_ate is None else z_ate
    if eixo == 0:
        j, k = np.meshgrid(np.arange(ny), np.arange(z_de, z_ate), indexing="ij")
        i = np.full_like(j, pos)
    else:
        i, j = np.meshgrid(np.arange(nx), np.arange(ny), indexing="ij")
        k = np.full_like(i, pos)
    return [i.reshape(-1).tolist(), j.reshape(-1).tolist(), k.reshape(-1).tolist()]


def contornos(forma):
    nx, ny, nz = forma
    entrada = _face(forma, 0, 0, 1, nz - 1)

    def sem_pontas(idx):   # tira as linhas x = 0 e x = fim de uma face horizontal
        i = np.asarray(idx[0])
        m = (i != 0) & (i != nx - 1)
        return [np.asarray(idx[d])[m].tolist() for d in range(3)]

    def pontas(k):         # linhas (x = 0, z = k) e (x = fim, z = k)
        j = np.arange(ny)
        return [[0] * ny + [nx - 1] * ny, j.tolist() * 2, [k] * (2 * ny)]

    # Camada z = 0 = "fantasma" do chão deslizante (`lbm.chao_deslizante`); o ar começa em z = 1.
    # Saída (DoNothing) = a coluna de ar em x = fim e, na entrada, a linha do topo: esses nós ficam
    # presos no estado inicial (ρ = 1, perfil); no topo, a parede móvel nas pontas empurraria ar em x.
    # O bounce-back "parede" é criado na camada fantasma só para ter o número (id) usado nas paredes
    # dos prédios (`lbm.marcar_solido`); a fantasma vira BC_SOLID depois.
    saida = _face(forma, 0, nx - 1, 1, nz)
    presos = [saida[d] + pontas(nz - 1)[d][:ny] for d in range(3)]
    parede = _face(forma, 2, 0)
    topo = sem_pontas(_face(forma, 2, nz - 1))

    def fabrica(grade):
        return [RegularizedBC("velocity", prescribed_value=(U_TOPO, 0.0, 0.0), indices=entrada),
                DoNothingBC(indices=presos),
                HalfwayBounceBackBC(indices=parede),
                HalfwayBounceBackBC(prescribed_value=(U_TOPO, 0.0, 0.0), indices=topo)]
    return fabrica


def viscosidade(tunel: Tunel, re_h: float = RE_H) -> float:
    """ν da grade para Re_H = u(H)·(H/passo)/ν."""
    return float(tunel.perfil(tunel.altura)) * (tunel.altura / tunel.passo) / re_h


def preparar(tunel: Tunel, re_h: float = RE_H, colisao: str = COLISAO,
             precisao: str = "FP32FP32", amostra: int = CAMADA_AMOSTRA,
             distribuido: bool = True) -> lbm.Simulacao:
    sim = lbm.Simulacao(tunel.forma, lbm.omega_de(viscosidade(tunel, re_h)), contornos(tunel.forma),
                        conjunto="D3Q27", colisao=colisao, precisao=precisao)
    entrada, _, parede, _ = sim.contornos
    lbm.limpar_periodicos(sim, (1,))
    lbm.marcar_solido(sim, tunel.solido, parede, periodicos=(1,))
    u = tunel.perfil(tunel.z()).to(device=tunel.solido.device, dtype=torch.float32)
    campo = torch.zeros((3, *tunel.forma), device=u.device)
    campo[0] = torch.where(tunel.solido, 0.0, u.view(1, 1, -1))   # começa com o perfil em todo o túnel
    lbm.iniciar_equilibrio(sim, campo)
    lbm.impor_dado_contorno(sim, entrada, u.view(1, 1, -1).expand(*tunel.forma))
    lbm.chao_deslizante(sim)
    if tunel.chao == "rugoso":
        mascara = wp.to_torch(sim.bc_mask)[0][:, :, 1]
        from otimiza.modulos.vento import entrada
        if distribuido:
            n = CAMADAS_ATRITO
            m3 = wp.to_torch(sim.bc_mask)[0][:, :, 1:n + 2]
            ar = ((m3 == 0) | (m3 == parede.id)).permute(2, 0, 1).contiguous()
            filtro = (n + 0.5) / entrada.u_estrela(tunel)          # T_f = z_s/u*, amostra na camada N+1
            lbm.chao_rugoso_distribuido(sim, ar, tunel.fator_atrito(n + 1), filtro, tunel.fator_atrito(1))
        else:
            filtro = (amostra - 0.5) / entrada.u_estrela(tunel)   # T_f = z_s/u* (passos)
            lbm.chao_rugoso(sim, tunel.fator_atrito(1), (mascara == 0) | (mascara == parede.id),
                            amostra, tunel.fator_atrito(amostra), filtro)
    if tunel.chao == "rugoso" or tunel.turbulenta:
        from otimiza.modulos.vento import entrada as gerador
        sim.turbulencia = gerador.instalar(sim, tunel)
    return sim


@dataclass
class Resultado:
    u_media: torch.Tensor          # (3, nx, ny, nz) velocidade média (vetor), unidades da grade
    velocidade_media: torch.Tensor  # (nx, ny, nz) média do módulo |u|
    rho_media: torch.Tensor        # (nx, ny, nz) densidade média (pressão = ρ/3)
    passos: int
    amostras: int
    segundos: float
    tunel: Tunel

    @property
    def k(self) -> torch.Tensor:
        """Razão de velocidade K = |u| médio ÷ velocidade do perfil a 10 m (0 dentro do sólido)."""
        return torch.where(self.tunel.fluido, self.velocidade_media / self.tunel.u_ref,
                           torch.zeros_like(self.velocidade_media))

    @property
    def mlups(self) -> float:
        return self.tunel.celulas * self.passos / self.segundos / 1e6


def passagem(tunel: Tunel) -> int:
    """Passos para o ar atravessar o túnel na velocidade do perfil à altura H."""
    return int(np.ceil(tunel.forma[0] / float(tunel.perfil(tunel.altura))))


def simular(tunel: Tunel, passagens: float = 3.0, transiente: float = 1.0, re_h: float = RE_H,
            colisao: str = COLISAO, intervalo: int = 20, sim: lbm.Simulacao | None = None) -> Resultado:
    """Roda `transiente` passagens para o escoamento se formar e tira a média nas
    `passagens − transiente` seguintes (uma amostra a cada `intervalo` passos)."""
    sim = preparar(tunel, re_h, colisao) if sim is None else sim
    t0 = time.perf_counter()
    n_trans = int(passagem(tunel) * transiente)
    n_media = max(intervalo, int(passagem(tunel) * (passagens - transiente)))
    bloco = max(intervalo, 2000 // intervalo * intervalo)
    feitos = 0
    while feitos < n_trans:
        n = min(bloco, n_trans - feitos)
        sim.avancar(n)
        feitos += n
        if not torch.isfinite(sim.velocidade()[0, :, :, -2]).all():
            raise FloatingPointError(f"o LBM divergiu depois de {sim.passos} passos")
    soma_u = torch.zeros((3, *tunel.forma), device=tunel.solido.device)
    soma_v = torch.zeros(tunel.forma, device=tunel.solido.device)
    soma_r = torch.zeros(tunel.forma, device=tunel.solido.device)
    amostras = 0
    for _ in range(n_media // intervalo):
        sim.avancar(intervalo)
        u = sim.velocidade()
        soma_u += u
        soma_v += u.norm(dim=0)
        soma_r += sim.densidade()
        amostras += 1
    torch.cuda.synchronize()
    if not torch.isfinite(soma_v).all():
        raise FloatingPointError(f"o LBM divergiu depois de {sim.passos} passos")
    return Resultado(soma_u / amostras, soma_v / amostras, soma_r / amostras, sim.passos, amostras,
                     time.perf_counter() - t0, tunel)
