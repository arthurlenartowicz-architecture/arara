"""Casca fina sobre o XLB (Lattice Boltzmann na GPU, backend Warp).

O LBM troca as equações de Navier-Stokes por "pacotes" de partículas que andam numa grade
(D2Q9 = 2D com 9 direções; D3Q19/D3Q27 = 3D com 19/27). A cada passo eles andam para a célula
vizinha (streaming) e se misturam na célula (colisão). Tudo em unidades da grade ("lattice"):
dx = dt = 1, viscosidade ν = (1/ω − 1/2)/3, e a velocidade precisa ficar bem abaixo de ~0,1–0,15
(o método é levemente compressível; Mach = u·√3).

O XLB guarda a configuração num estado global (`xlb.init`), então uma `Simulacao` por vez.
Sem contorno numa borda, o escoamento é periódico ali (sai de um lado, entra do outro).

**Cuidado achado na 5a1 (XLB 0.3.2, igual com Warp 1.19 e 1.20):** o XLB monta os kernels como
funções internas que "capturam" os parâmetros dos contornos (velocidade da tampa, número de cada
contorno…), e o Warp não põe esses valores no hash do kernel. Resultado: uma 2ª simulação com
outros contornos no mesmo processo roda o kernel da 1ª, e o cache em disco do Warp entrega o
binário de uma configuração antiga (tampa a 0,05 m/s rodando como 0,1). Proteção:
  1. `assinatura` = conjunto, colisão, precisão, força e tipo + parâmetros de cada contorno;
  2. cada assinatura tem a sua pasta de cache de kernels (o cache padrão do Warp não é usado);
  3. um processo só aceita simulações com a mesma assinatura (a numeração dos contornos é zerada a
     cada simulação, então o kernel é o mesmo); outra assinatura = erro → use `rodar_isolado`,
     que roda a função num processo novo.
"""
from __future__ import annotations

import hashlib
import inspect
import os
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from multiprocessing import get_context

import numpy as np
import torch
import warp as wp
import xlb
from xlb.compute_backend import ComputeBackend
from xlb.grid import grid_factory
from xlb.operator.boundary_condition.boundary_condition_registry import \
    boundary_condition_registry as _REGISTRO_BC
from xlb.operator.macroscopic import Macroscopic
from xlb.operator.stepper import IncompressibleNavierStokesStepper
from xlb.precision_policy import PrecisionPolicy

BACKEND = ComputeBackend.WARP
CONJUNTOS = {"D2Q9": xlb.velocity_set.D2Q9, "D3Q19": xlb.velocity_set.D3Q19,
             "D3Q27": xlb.velocity_set.D3Q27}
COLISOES = ("BGK", "KBC", "SmagorinskyLESBGK")
PRECISOES = {"FP32FP32": PrecisionPolicy.FP32FP32, "FP64FP64": PrecisionPolicy.FP64FP64,
             "FP64FP32": PrecisionPolicy.FP64FP32}


_CACHE_PADRAO: str | None = None     # pasta de cache do Warp antes de trocarmos
_ASSINATURA_PROCESSO: str | None = None
_TIPOS_SIMPLES = (int, float, str, bool, np.integer, np.floating, type(None))


class OutraConfiguracao(RuntimeError):
    """Uma 2ª configuração de contornos no mesmo processo (ver o aviso no topo do arquivo)."""


def _valor_assinatura(v):
    if isinstance(v, _TIPOS_SIMPLES):
        return repr(v)
    if isinstance(v, (tuple, list)) and all(isinstance(x, _TIPOS_SIMPLES) for x in v):
        return repr(tuple(v))
    if isinstance(v, np.ndarray) and v.size <= 256:
        return repr(v.tolist())
    if isinstance(v, wp.Function) and v.func is not None:   # perfil do usuário: código + valores capturados
        f = v.func
        celulas = [c.cell_contents for c in (f.__closure__ or ())]
        return f"{v.key}:{hashlib.sha256(inspect.getsource(f).encode()).hexdigest()[:12]}:" \
               f"{[_valor_assinatura(c) for c in celulas]}"
    return None


def assinatura(conjunto: str, colisao: str, precisao: str, forca, contornos) -> str:
    """Tudo o que muda o código dos kernels do XLB (o que muda só em tempo de execução, como ω,
    a forma da grade e onde ficam os contornos, fica de fora)."""
    partes = [conjunto, colisao, precisao, _valor_assinatura(None if forca is None else np.asarray(forca))]
    for bc in contornos:
        itens = []
        for k, v in sorted(vars(bc).items()):
            if k in ("indices", "mesh_vertices"):
                continue
            r = _valor_assinatura(v)
            if r is not None:
                itens.append(f"{k}={r}")
        partes.append(f"{type(bc).__name__}({', '.join(itens)})")
    return hashlib.sha256("|".join(map(str, partes)).encode()).hexdigest()[:16]


def _preparar_processo(assin: str) -> None:
    """Fixa a assinatura do processo e aponta o cache de kernels do Warp para a pasta dela."""
    global _CACHE_PADRAO, _ASSINATURA_PROCESSO
    if _ASSINATURA_PROCESSO is not None:
        if assin != _ASSINATURA_PROCESSO:
            raise OutraConfiguracao(
                "o XLB reaproveita os kernels da 1ª configuração do processo (contornos "
                "diferentes rodariam errado); rode esta simulação com lbm.rodar_isolado")
        return
    if _CACHE_PADRAO is None:
        _CACHE_PADRAO = str(wp.config.kernel_cache_dir)
    pasta = os.path.join(_CACHE_PADRAO, "otimiza_xlb", assin)
    os.makedirs(pasta, exist_ok=True)
    wp.config.kernel_cache_dir = pasta
    from warp._src.context import user_modules   # o que o Warp já carregou do XLB volta a ler o cache
    for nome, m in list(user_modules.items()):
        if nome.startswith("xlb"):
            m.unload()
    _ASSINATURA_PROCESSO = assin


def rodar_isolado(funcao, *args, **kwargs):
    """Roda `funcao(*args, **kwargs)` num processo Python novo (o resultado precisa ser
    serializável: números, listas, arrays do numpy). Custa ~5 s de partida."""
    with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as ex:
        return ex.submit(funcao, *args, **kwargs).result()


def omega_de(nu: float) -> float:
    """Frequência de relaxação para a viscosidade ν (unidades da grade)."""
    return 1.0 / (3.0 * nu + 0.5)


def nu_de(omega: float) -> float:
    return (1.0 / omega - 0.5) / 3.0


@dataclass
class Medida:
    passos: int
    segundos: float
    celulas: int

    @property
    def mlups(self) -> float:
        """Milhões de células atualizadas por segundo (a medida usual de LBM)."""
        return self.celulas * self.passos / max(self.segundos, 1e-12) / 1e6


class Simulacao:
    """Uma grade, um conjunto de velocidades, uma colisão e as condições de contorno.

    `contornos` é uma função (grade) -> lista de condições do XLB, chamada depois do
    `xlb.init` (as condições leem a configuração global ao serem criadas).
    """

    def __init__(self, forma: tuple[int, ...], omega: float, contornos=None, conjunto: str = "D2Q9",
                 colisao: str = "BGK", precisao: str = "FP32FP32", forca=None):
        if conjunto not in CONJUNTOS:
            raise ValueError(f"conjunto deve ser um de {sorted(CONJUNTOS)}")
        if colisao not in COLISOES:
            raise ValueError(f"colisão deve ser uma de {COLISOES}")
        if colisao == "KBC" and conjunto != "D3Q27" and conjunto != "D2Q9":
            raise ValueError("a colisão KBC em 3D precisa do D3Q27")
        pp = PRECISOES[precisao]
        self.vs = CONJUNTOS[conjunto](precision_policy=pp, compute_backend=BACKEND)
        xlb.init(velocity_set=self.vs, default_backend=BACKEND, default_precision_policy=pp)
        self.forma = tuple(int(n) for n in forma)
        self.d = len(self.forma)
        self.omega = float(omega)
        self.grade = grid_factory(self.forma, compute_backend=BACKEND)
        # numeração dos contornos sempre 1, 2, 3… na ordem dada: mesma configuração = mesmo kernel
        _REGISTRO_BC.id_to_bc.clear()
        _REGISTRO_BC.bc_to_id.clear()
        _REGISTRO_BC.next_id = 1
        self.contornos = list(contornos(self.grade)) if contornos else []
        self.assinatura = assinatura(conjunto, colisao, precisao, forca, self.contornos)
        _preparar_processo(self.assinatura)
        self.passo_op = IncompressibleNavierStokesStepper(
            grid=self.grade, boundary_conditions=self.contornos, collision_type=colisao,
            force_vector=None if forca is None else np.asarray(forca, dtype=np.float64))
        self.f0, self.f1, self.bc_mask, self.missing = self.passo_op.prepare_fields()
        self._macro = Macroscopic(compute_backend=BACKEND, precision_policy=pp, velocity_set=self.vs)
        self._rho = self.grade.create_field(1)
        self._u = self.grade.create_field(self.d)
        self.passos = 0

    @property
    def celulas(self) -> int:
        return int(np.prod(self.forma))

    def avancar(self, n: int) -> Medida:
        wp.synchronize()
        t = time.perf_counter()
        for _ in range(n):
            self.f0, self.f1 = self.passo_op(self.f0, self.f1, self.bc_mask, self.missing,
                                             self.omega, self.passos)
            self.f0, self.f1 = self.f1, self.f0
            self.passos += 1
        wp.synchronize()
        return Medida(n, time.perf_counter() - t, self.celulas)

    def velocidade(self) -> torch.Tensor:
        """(d, *forma) velocidade em unidades da grade (tensor do torch na GPU, sem cópia)."""
        _, u = self._macro(self.f0, self._rho, self._u)
        u = wp.to_torch(u)
        return u[..., 0] if self.d == 2 else u   # o Warp guarda o 2D com um eixo z de tamanho 1

    def densidade(self) -> torch.Tensor:
        rho, _ = self._macro(self.f0, self._rho, self._u)
        rho = wp.to_torch(rho)[0]
        return rho[..., 0] if self.d == 2 else rho

    def ate_estacionar(self, max_passos: int, intervalo: int = 1000, tol: float = 1e-6,
                       escala: float = 1.0) -> int:
        """Avança até a maior mudança de velocidade em `intervalo` passos, relativa a `escala`,
        ficar abaixo de `tol` (por passo). Devolve os passos dados."""
        antes = self.velocidade().clone()
        inicio = self.passos
        while self.passos - inicio < max_passos:
            self.avancar(intervalo)
            agora = self.velocidade()
            if not torch.isfinite(agora).all():
                raise FloatingPointError(f"o LBM divergiu (NaN/inf) depois de {self.passos} passos")
            mudanca = (agora - antes).abs().max().item() / escala / intervalo
            if mudanca < tol:
                break
            antes = agora.clone()
        return self.passos - inicio
