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

import enum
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


def _ignorar(v) -> bool:
    """Objetos que não mudam o código por contorno (já estão na assinatura ou são só infraestrutura)."""
    from xlb.compute_backend import ComputeBackend as _CB
    from xlb.precision_policy import Precision, PrecisionPolicy as _PP
    from xlb.velocity_set.velocity_set import VelocitySet
    return isinstance(v, (VelocitySet, _PP, Precision, _CB, wp.Kernel)) or inspect.ismodule(v) \
        or inspect.isbuiltin(v)


def _valor_assinatura(v, vistos: set | None = None, onde: str = "?") -> str:
    """Texto estável que muda quando `v` muda. Estrito: um tipo desconhecido é erro (deixar passar
    em silêncio é justamente o que faria um kernel velho rodar com outro valor)."""
    vistos = set() if vistos is None else vistos
    if isinstance(v, _TIPOS_SIMPLES):
        return repr(v)
    if isinstance(v, enum.Enum):
        return f"{type(v).__name__}.{v.name}"
    if isinstance(v, type):                               # classes (ex.: tipos de vetor do Warp)
        return f"<tipo {v.__module__}.{v.__qualname__}>"
    if wp.types.type_is_scalar(type(v)) and hasattr(v, "value"):   # escalar do Warp (ex.: wp.float32(0.05))
        return repr(v.value)
    if wp.types.type_is_vector(type(v)) or wp.types.type_is_matrix(type(v)):
        return repr(np.asarray(v).tolist())
    if isinstance(v, np.ndarray):
        if v.size <= 4096:
            return repr(v.tolist())
        return f"<array {v.shape} {hashlib.sha256(np.ascontiguousarray(v).tobytes()).hexdigest()[:16]}>"
    if isinstance(v, (tuple, list)):
        return "(" + ", ".join(_valor_assinatura(x, vistos, onde) for x in v) + ")"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k!r}: {_valor_assinatura(x, vistos, onde)}" for k, x in sorted(v.items())) + "}"
    if _ignorar(v):
        return f"<{type(v).__name__}>"
    if id(v) in vistos:                                   # ciclo (ex.: a função captura o próprio contorno)
        return "<ciclo>"
    vistos.add(id(v))
    if isinstance(v, wp.Function):
        return f"wp:{v.key}:{_valor_assinatura(v.func, vistos, onde)}" if v.func is not None else f"wp:{v.key}"
    if inspect.isfunction(v):                             # código + valores capturados
        try:
            codigo = inspect.getsource(v)
        except (OSError, TypeError):
            codigo = repr(v.__code__.co_code) + repr(v.__code__.co_consts)
        celulas = [c.cell_contents for c in (v.__closure__ or ()) if _tem_conteudo(c)]
        return f"fn:{v.__qualname__}:{hashlib.sha256(codigo.encode()).hexdigest()[:12]}:" \
               f"{_valor_assinatura(celulas, vistos, onde)}"
    if type(v).__module__.startswith("xlb."):             # operadores e contornos do XLB: os atributos
        return f"{type(v).__name__}{_valor_assinatura(dict(vars(v)), vistos, onde)}"
    raise TypeError(f"assinatura do XLB: não sei classificar {type(v).__module__}.{type(v).__name__} "
                    f"em {onde}; acrescente o tipo em lbm._valor_assinatura")


def _tem_conteudo(celula) -> bool:
    try:
        celula.cell_contents
        return True
    except ValueError:                                    # célula ainda vazia
        return False


def assinatura(conjunto: str, colisao: str, precisao: str, forca, contornos) -> str:
    """Tudo o que muda o código dos kernels do XLB (o que muda só em tempo de execução, como ω,
    a forma da grade e onde ficam os contornos, fica de fora)."""
    partes = [conjunto, colisao, precisao, _valor_assinatura(None if forca is None else np.asarray(forca))]
    for bc in contornos:
        itens = []
        for k, v in sorted(vars(bc).items()):
            if k in ("indices", "mesh_vertices"):        # onde fica = máscara (dado, não código)
                continue
            itens.append(f"{k}={_valor_assinatura(v, {id(bc)}, f'{type(bc).__name__}.{k}')}")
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


def _mesmo_fluxo_que_o_torch():
    """Warp e torch na mesma fila (stream) da GPU. Por padrão cada um tem a sua, e uma operação do
    torch num campo do Warp (máscaras, saída do túnel, médias) pode rodar ao mesmo tempo que um
    passo do Warp (condição de corrida: valores misturados, massa sumindo ou NaN)."""
    wp.init()
    wp.set_stream(wp.stream_from_torch(torch.cuda.current_stream()), device="cuda:0")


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
        _mesmo_fluxo_que_o_torch()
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
        self.pos_passo: list = []   # funções (sim) chamadas depois de cada passo (ex.: saída do túnel)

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
            for f in self.pos_passo:
                f(self)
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


# ---------------------------------------------------------------------------------------------
# Máscaras e dados de contorno feitos por nós (5a2). Mexem só em dados (campos), nunca no kernel:
# a assinatura não muda, então prédios, direções e perfis diferentes cabem no mesmo processo.

def _deslocar(t: torch.Tensor, c, periodicos: tuple[int, ...]) -> torch.Tensor:
    """saída[x] = t[x − c]; dá a volta só nos eixos periódicos (nos outros entra False: o que vem
    de fora do domínio é tratado pelo contorno daquela borda)."""
    out = torch.roll(t, shifts=tuple(int(v) for v in c), dims=tuple(range(len(c))))
    for e, ce in enumerate(c):
        if ce and e not in periodicos:
            idx = [slice(None)] * t.dim()
            idx[e] = slice(0, int(ce)) if ce > 0 else slice(t.shape[e] + int(ce), t.shape[e])
            out[tuple(idx)] = False
    return out


def _direcoes(sim: "Simulacao") -> np.ndarray:
    """(q, d) vetores c de cada direção do conjunto."""
    return np.asarray(sim.vs._c).T.reshape(sim.vs.q, -1)[:, :sim.d]


def limpar_periodicos(sim: "Simulacao", eixos: tuple[int, ...]) -> int:
    """Desmarca as direções "que faltam" que o XLB marcou só porque a origem cai fora da grade num
    eixo periódico (ele não sabe que ali o escoamento dá a volta). Sem isso, o chão e a entrada nas
    bordas laterais viram parede e a normal da entrada fica ambígua nos cantos. Devolve quantas
    marcas tirou."""
    falta = wp.to_torch(sim.missing)
    forma = sim.forma
    tirou = 0
    for l, c in enumerate(_direcoes(sim)):
        fora = torch.zeros(forma, dtype=torch.bool, device=falta.device)  # origem fora num eixo periódico
        dentro = torch.ones(forma, dtype=torch.bool, device=falta.device)  # origem dentro nos outros
        for e, ce in enumerate(c):
            if ce == 0:
                continue
            idx = [slice(None)] * len(forma)
            idx[e] = slice(0, int(ce)) if ce > 0 else slice(forma[e] + int(ce), forma[e])
            m = torch.zeros(forma, dtype=torch.bool, device=falta.device)
            m[tuple(idx)] = True
            if e in eixos:
                fora |= m
            else:
                dentro &= ~m
        alvo = fora & dentro & (falta[l].reshape(forma) != 0)
        tirou += int(alvo.sum())
        falta[l].reshape(forma)[alvo] = 0
    return tirou


def marcar_solido(sim: "Simulacao", solido: torch.Tensor, parede,
                  periodicos: tuple[int, ...] = ()) -> dict:
    """Põe obstáculos (prédios) na grade como paredes de bounce-back "halfway" na face dos voxels.

    `solido` (forma da grade, bool): células dentro da geometria. Elas viram BC_SOLID (o XLB nem
    calcula); toda célula de fluido com uma vizinha sólida (em qualquer das q direções) vira nó do
    contorno `parede` (um HalfwayBounceBackBC já na lista, ex.: o do chão) e recebe "falta" nas
    direções que vêm do sólido. Assim a parede fica no meio entre o nó de fluido e o sólido = na
    face do voxel (o marcador interno do XLB no Warp poria a parede meia célula para DENTRO da
    camada externa do sólido: o prédio encolheria uma célula de cada lado e o 1º andar viraria
    fresta). As marcas do XLB (bordas do domínio) são mantidas (OU). `periodicos`: eixos onde o
    escoamento dá a volta (o sólido de um lado é vizinho do outro)."""
    from xlb.cell_type import BC_SOLID

    mascara = wp.to_torch(sim.bc_mask)[0].reshape(sim.forma)
    falta = wp.to_torch(sim.missing)
    solido = solido.to(device=mascara.device, dtype=torch.bool).reshape(sim.forma)
    vizinho = torch.zeros_like(solido)
    for l, c in enumerate(_direcoes(sim)):
        if not any(c):
            continue
        vem_do_solido = _deslocar(solido, c, periodicos) & ~solido
        falta[l].reshape(sim.forma)[vem_do_solido] = 1
        vizinho |= vem_do_solido
    conflito = vizinho & (mascara != 0) & (mascara != parede.id)
    if conflito.any():
        raise ValueError("a geometria encosta numa borda do túnel (entrada, saída ou topo): "
                         "aumente as margens do domínio")
    mascara[vizinho] = parede.id
    mascara[solido] = BC_SOLID
    falta.reshape(falta.shape[0], *sim.forma)[:, solido] = 1
    return {"solido": int(solido.sum()), "parede": int(vizinho.sum())}


def iniciar_equilibrio(sim: "Simulacao", u: torch.Tensor, rho: float = 1.0):
    """Começa a simulação com o campo de velocidade `u` (d, *forma) em equilíbrio, em vez do ar
    parado (uma partida brusca manda uma onda de pressão que estoura na saída).

    Grava o f_0 inteiro e o f_1 nos nós sem contorno (fluido e sólido): nos nós de contorno o f_1
    guarda os valores prescritos (pressão, parede móvel, perfil) e não pode ser tocado. O f_1 dos
    sólidos importa: o XLB nunca calcula esses nós, e a `prepare_fields` deixa o f_1 zerado
    (ρ = 0 → velocidade 0/0 = NaN nos passos ímpares). Chame depois de `marcar_solido`."""
    from xlb.cell_type import BC_SOLID

    c = torch.as_tensor(_direcoes(sim), dtype=torch.float32, device=u.device)       # (q, d)
    w = torch.as_tensor(np.asarray(sim.vs._w), dtype=torch.float32, device=u.device)  # (q,)
    u = u.to(torch.float32).reshape(sim.d, -1)
    cu = c @ u                                                                     # (q, n)
    feq = w[:, None] * rho * (1 + 3 * cu + 4.5 * cu * cu - 1.5 * (u * u).sum(0)[None])
    f0 = wp.to_torch(sim.f0)
    f0.reshape(f0.shape[0], -1).copy_(feq.to(f0.dtype))
    mascara = wp.to_torch(sim.bc_mask)[0].reshape(-1)
    livre = (mascara == 0) | (mascara == BC_SOLID)
    f1 = wp.to_torch(sim.f1).reshape(f0.shape[0], -1)
    f1[:, livre] = feq[:, livre].to(f1.dtype)


def impor_dado_contorno(sim: "Simulacao", contorno, valores: torch.Tensor):
    """Grava o valor prescrito (dado auxiliar) de um contorno com perfil (RegularizedBC/ZouHeBC de
    velocidade normal) nó a nó, em tempo de execução.

    O XLB guarda esse valor no próprio campo f_1, na direção central dos nós do contorno, e o
    recupera a cada troca de buffer; o kernel só lê o número dali. Por isso o perfil não entra na
    assinatura: crie o contorno com um valor fixo qualquer (sempre o mesmo) e chame esta função
    depois de criar a `Simulacao`, antes do 1º passo. `valores` tem a forma da grade (só os nós do
    contorno são lidos)."""
    m = wp.to_torch(sim.bc_mask)[0].reshape(sim.forma) == contorno.id
    f1 = wp.to_torch(sim.f1)
    centro = sim.vs.center_index
    alvo = f1[centro].reshape(sim.forma)
    alvo[m] = valores.to(device=alvo.device, dtype=alvo.dtype).reshape(sim.forma)[m]


def chao_deslizante(sim: "Simulacao") -> None:
    """Chão com deslizamento livre (reflexão espelhada) numa camada "fantasma" em z = 0.

    A camada z = 0 vira BC_SOLID (o XLB não calcula) e, depois de cada passo, recebe nas direções
    que sobem (c_z = +1) as populações da camada z = 1 que descem com o mesmo (c_x, c_y). No
    streaming, o nó (x, 1) puxa de (x − c, 0) exatamente o que saiu de (x − c, 1) para baixo:
    reflexão no meio entre as camadas 0 e 1 (o chão fica em z = ½ célula abaixo do nó 1). Sem
    atrito: o atrito do chão (lei log) é outra coisa. Chame depois de `marcar_solido` e de
    `iniciar_equilibrio`; o fantasma sob os prédios deve estar no sólido passado a `marcar_solido`
    (senão o fluido vizinho puxaria pela diagonal o espelho de um nó sólido)."""
    from xlb.cell_type import BC_SOLID

    if sim.d != 3:
        raise ValueError("o chão deslizante é para 3D")
    c = [tuple(int(a) for a in v) for v in _direcoes(sim)]
    sobe = [l for l, v in enumerate(c) if v[2] == 1]
    espelho = [c.index((c[l][0], c[l][1], -1)) for l in sobe]
    dev = wp.to_torch(sim.f0).device
    sobe_t = torch.tensor(sobe, device=dev)
    esp_t = torch.tensor(espelho, device=dev)
    wp.to_torch(sim.bc_mask)[0][:, :, 0] = BC_SOLID

    def refletir(s: "Simulacao"):
        f = wp.to_torch(s.f0)
        f[sobe_t, :, :, 0] = f[esp_t, :, :, 1]

    refletir(sim)
    # o f_1 da camada fantasma nunca é escrito pelo XLB (BC_SOLID): começa igual ao f_0, para a
    # fantasma não ter populações velhas/zeradas no buffer que alterna (só importa para ler ρ e u)
    f1 = wp.to_torch(sim.f1)
    f1[:, :, :, 0] = wp.to_torch(sim.f0)[:, :, :, 0]
    sim.pos_passo.append(refletir)


def _equilibrio(c: torch.Tensor, w: torch.Tensor, rho: torch.Tensor, u: torch.Tensor) -> torch.Tensor:
    """f_eq (q, *s) para ρ (*s) e u (d, *s)."""
    cu = torch.tensordot(c, u, dims=([1], [0]))
    wv = w.view(-1, *[1] * rho.dim())
    return wv * rho[None] * (1 + 3 * cu + 4.5 * cu * cu - 1.5 * (u * u).sum(0)[None])


class _Momentos:
    """Pesos e direções do conjunto de velocidades em torch, para mexer nas populações."""

    def __init__(self, sim: "Simulacao", device):
        self.c = torch.as_tensor(_direcoes(sim), dtype=torch.float32, device=device)   # (q, d)
        self.w = torch.as_tensor(np.asarray(sim.vs._w), dtype=torch.float32, device=device)

    def rho_u(self, f: torch.Tensor):
        """ρ (*s) e u (d, *s) de populações f (q, *s)."""
        rho = f.sum(0)
        return rho, torch.tensordot(self.c.T, f, dims=([1], [0])) / rho

    def somar_velocidade(self, f: torch.Tensor, rho, u, du):
        """f += f_eq(ρ, u + Δu) − f_eq(ρ, u), no lugar (f pode ser uma vista do f_0): ρ não muda e
        a quantidade de movimento muda exatamente ρ·Δu ("diferença exata", Kupershtokh)."""
        f += (_equilibrio(self.c, self.w, rho, u + du) - _equilibrio(self.c, self.w, rho, u)).to(f.dtype)


def chao_rugoso(sim: "Simulacao", fator: float, nos: torch.Tensor, amostra: int = 1,
                fator_amostra: float | None = None, filtro: float | None = None) -> None:
    """Atrito do chão pela lei log, sobre o chão deslizante: depois de cada passo, os nós `nos`
    ((nx, ny) bool) da camada z = 1 perdem a quantidade de movimento da tensão de parede
    τ = ρ·u*², com u* = κ·|U_s| / ln((z_s + z₀)/z₀), U_s = velocidade horizontal na camada
    `amostra` (z_s) → Δu = −fator_s·|U_s|·U_s, fator_s = (κ / ln((z_s + z₀)/z₀))².

    Com `amostra` = 1 a tensão sai da própria 1ª camada; com uma camada mais alta (Kawai & Larsson
    2012, Phys. Fluids 24, 015105) ela não cai quando a 1ª camada fica lenta. Onde a célula da
    amostra não é ar comum (prédio, contorno), usa a 1ª camada e `fator`. `filtro` (passos): a
    velocidade da amostra passa por um filtro exponencial no tempo antes de virar tensão
    (Ū ← (1 − 1/T)·Ū + U/T; Yang, Park & Moin 2017). O Δu fica na direção ŝ da amostra e seu módulo
    é limitado a max(U₁·ŝ, 0): a 1ª camada nunca é empurrada para trás ao longo de ŝ; quantas vezes
    o limite age fica em `sim.atrito["cortes"]`,
    e a soma de τ/ρ por nó em `sim.atrito["tau"]` (zere os dois para medir uma janela).

    Aplicada pela "diferença exata" (Kupershtokh): f += f_eq(ρ, u + Δu) − f_eq(ρ, u) → ρ não muda e
    a quantidade de movimento muda exatamente ρ·Δu. Chame depois de `chao_deslizante` (o atrito
    entra antes do espelho, para o fantasma refletir o valor já freado). Use em `nos` só fluido
    comum (nunca nós de entrada/saída: o DoNothing acumularia o atrito)."""
    m = _Momentos(sim, nos.device)
    peso = nos.to(torch.float32)
    valido = None
    if amostra != 1:
        valido = (wp.to_torch(sim.bc_mask)[0][:, :, amostra] == 0) & nos
        fa = torch.where(valido, float(fator_amostra), float(fator)).float()
    else:
        fa = float(fator)
    sim.atrito = {"tau": torch.zeros(nos.shape, device=nos.device), "passos": 0, "nos": int(nos.sum()),
                  "cortes": torch.zeros((), device=nos.device, dtype=torch.int64)}
    eps = 1.0 / max(float(filtro), 1.0) if filtro else 1.0

    def amostrar(f0):
        _, u1 = m.rho_u(f0[:, :, :, 1].float())
        u1[2] = 0
        if valido is None:
            return u1
        _, us = m.rho_u(f0[:, :, :, amostra].float())
        us[2] = 0
        return torch.where(valido, us, u1)

    media = amostrar(wp.to_torch(sim.f0))           # começa com a amostra do campo inicial

    def atritar(s: "Simulacao"):
        f0 = wp.to_torch(s.f0)
        f = f0[:, :, :, 1]                          # vista da camada 1: (q, nx, ny)
        rho, u = m.rho_u(f.float())
        uh = u.clone()
        uh[2] = 0
        media.mul_(1 - eps).add_(eps * amostrar(f0))
        mod_s = media.norm(dim=0)
        dir_s = media / mod_s.clamp(min=1e-12)
        tau = fa * mod_s * mod_s                    # u*², unidades da grade
        limite = (uh * dir_s).sum(0).clamp(min=0)   # não empurra a 1ª camada para trás ao longo de ŝ
        s.atrito["cortes"] += ((tau > limite) & nos).sum()
        tau = torch.minimum(tau, limite) * peso
        m.somar_velocidade(f, rho, u, -tau * dir_s)
        s.atrito["tau"] += tau
        s.atrito["passos"] += 1

    sim.pos_passo.insert(0, atritar)


def chao_rugoso_distribuido(sim: "Simulacao", ar: torch.Tensor, fator_amostra: float, filtro: float,
                            fator_chao: float) -> None:
    """Atrito da lei log repartido nas N primeiras camadas de ar (esquema próprio, no espírito do
    arrasto de dossel). `ar`: (N + 1, nx, ny) bool — ar comum nas camadas 1..N (onde o atrito age) e
    na camada N + 1 (a amostra). Depois de cada passo:

    - Ū_s = velocidade horizontal da camada N + 1, filtrada no tempo (Ū ← (1 − 1/T)·Ū + U/T);
      u*² = fator_amostra·|Ū_s|² (onde a amostra não é ar comum: u*² = fator_chao·|U₁|²);
    - Δu_k = −c·|U_k|·U_k nas camadas k = 1..N, c = u*² / Σ_k |U_k|² (horizontal): a soma de ρ·Δu
      na coluna é ρ·u*² e cada camada perde ∝ |U_k|²; limite c·|U_k| ≤ 1 (nunca inverte).

    Diagnóstico em `sim.atrito`: "tau" (nx, ny) soma de u*² aplicado, "camadas" (N,) soma por camada,
    "cortes" (quantas vezes o limite agiu), "passos", "nos". Chame depois de `chao_deslizante`."""
    n = ar.shape[0] - 1
    m = _Momentos(sim, ar.device)
    pesos = ar[:n].float()                           # (N, nx, ny)
    valido = ar[n] & ar[0]
    eps = 1.0 / max(float(filtro), 1.0)
    sim.atrito = {"tau": torch.zeros(ar.shape[1:], device=ar.device), "passos": 0,
                  "nos": int(ar[0].sum()), "camadas": torch.zeros(n, device=ar.device),
                  "cortes": torch.zeros((), device=ar.device, dtype=torch.int64)}

    def horizontal(f0, k):
        _, u = m.rho_u(f0[:, :, :, k].float())
        u[2] = 0
        return u

    media = horizontal(wp.to_torch(sim.f0), n + 1)

    def atritar(s: "Simulacao"):
        f0 = wp.to_torch(s.f0)
        media.mul_(1 - eps).add_(eps * horizontal(f0, n + 1))
        camadas = []
        for k in range(1, n + 1):
            f = f0[:, :, :, k]
            rho, u = m.rho_u(f.float())
            uh = u.clone()
            uh[2] = 0
            camadas.append((f, rho, u, uh))
        u1 = camadas[0][3].norm(dim=0)
        u_estrela2 = torch.where(valido, fator_amostra * media.square().sum(0), fator_chao * u1 * u1)
        soma = sum(pesos[k] * c[3].square().sum(0) for k, c in enumerate(camadas))
        coef = u_estrela2 / soma.clamp(min=1e-20)
        for k, (f, rho, u, uh) in enumerate(camadas):
            mod = uh.norm(dim=0)
            ck = coef * mod
            corta = (ck > 1) & ar[k]
            s.atrito["cortes"] += corta.sum()
            ck = ck.clamp(max=1.0) * pesos[k]
            m.somar_velocidade(f, rho, u, -ck * uh)
            s.atrito["camadas"][k] += (ck * mod)[ar[0]].mean()
            s.atrito["tau"] += ck * mod
        s.atrito["passos"] += 1

    sim.pos_passo.insert(0, atritar)
