"""Túnel de vento sobre o núcleo LBM próprio (`nucleo.py`), 5a2 opção B.

Mesma grade do `dominio.py` (camada 0 = chão fantasma, x = 0 na entrada) e o mesmo gerador de
turbulência do `entrada.py` (Xie & Castro 2008 + Lund), que agora entra por uma zona de força gaussiana.
Contornos: entrada com o perfil U(z); chão log (iMEM) com z0 e u* do ajuste da entrada; topo com a
tensão −u'w' do alvo no topo; esponja de 3H antes da saída. Constantes em `docs/decisoes/5-vento-ia.md`.
"""
from __future__ import annotations

import math
import os
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
import warp as wp

from arara.modulos.vento import aij, dominio
from arara.modulos.vento.nucleo import KAPPA, Contornos, Simulacao

RE_H = 1e5
CS = 0.10
# C_s nas células de borda junto só ao prédio (faces, quinas, beirais), onde nasce a camada cisalhante que se
# separa; None = CS, como até 2026-12-17 (frente das quinas, 5-vento-ia.md). Só no túnel do AIJ.
CS_QUINA: float | None = None
# camada de amostra do chão log (iMEM) no túnel do AIJ: 2 = a 2ª célula (como até 2026-12-18); 3+ amostra mais
# alto, contra o descasamento da camada log (Kawai & Larsson 2012). Frente do chão, 5-vento-ia.md.
AMOSTRA_CHAO = 2
# comprimento de mistura κ(z + z0) só junto ao chão no túnel do AIJ: até MISTURA_CHAO células, caindo ao C_s no dobro
# dessa altura (ruas de 2 a 3 células, onde a LES não resolve a mistura; 5-vento-ia.md, "Ruas estreitas").
# None = desligado.
MISTURA_CHAO: float | None = None
ZONA_SIGMA_H, ZONA_SIGMA_MIN = 0.3, 2.0   # σ da zona de força: 0,3H, no mínimo 2 células; centro em 4σ
                                          # (antes 2 células fixas; mais larga = menos ruído de ρ) [sem fonte]
ESPONJA_H = 3.0                       # comprimento da esponja, em H [sem fonte]
V_SEM_MEDIA_Y = True                  # tira o modo uniforme em y de v' (5-vento-ia.md, falhas aceitas)
# entrada sem eco (5-vento-ia.md, "vento mais realista", item 1): ρ_ref com constante de 20 000 passos
SEM_ECO = 5e-5
# modelo de submalha do túnel (item 2, "vento mais realista"): "smagorinsky" | "wale". Com o comprimento de
# mistura (módulo) fica sempre o Smagorinsky.
SGS = "smagorinsky"
# escalas da turbulência de entrada no túnel do AIJ: a fórmula do AIJ (L_x = 100·(z/30)^0,5 m) é de escala
# real; o b = 10 m do túnel virtual equivale a b ≈ 32 m no protótipo (1:400, b = 0,08 m no túnel). Em
# semelhança geométrica, L/b no túnel virtual = L_real(z·3,2)/(3,2·b) = 0,56 × o que a fórmula dá em metros
# do túnel virtual. 1,0 = como até 2026-12-11. (5-vento-ia.md, "turbulência de entrada")
ESCALA_ENTRADA_AIJ = 1.0
# forma do espectro da entrada no túnel do AIJ (5-vento-ia.md, "turbulência de entrada: espectro"):
# FILTRO_ENTRADA_AIJ "gauss" (como sempre) | "vk" (correlação de von Kármán em y e z); T_VW_ENTRADA_AIJ: escala
# no tempo de v e w ÷ a de u (1,0 = a mesma, como até 2026-12-17; 0,5 = turbulência isotrópica). Só no túnel
# do AIJ. Padrão desde 2026-12-17 ("vk", 0,5, zona congelada e GANHOS_ENTRADA_AIJ): em b/16, Gousseau U/V/W
# 75/47/41 → 78/61/53 e X_w/b 1,83 → 1,68 (5-vento-ia.md, "B2 em b/16"). `entrada_antiga()` volta ao de antes.
FILTRO_ENTRADA_AIJ = "vk"
T_VW_ENTRADA_AIJ = 0.5
# zona de força "congelada" no túnel do AIJ: cada coluna x da zona recebe o sinal do gerador com o atraso do
# transporte (x − x0)/U(z), e a zona deixa de filtrar a turbulência em x (com d igual em toda a zona, um
# turbilhão de comprimento λ perde a amplitude exp(−(2πσ/λ)²/2): ~0,17 em λ = 2b com σ = 0,6b). Custa um
# buffer de ~(6σ/2U_min) pares × 3·ny·nz (b/10 ~0,2 GB, b/16 ~0,7 GB, b/20 ~1,4 GB). False = como até 2026-12-17.
ZONA_CONGELADA = True
# ganhos de σu, σv, σw da entrada nova (B2: 2ª iteração em b/10, ganho_k ÷ razão_k do incidente; em b/16 deram
# razões 0,94 / 1,08 / 1,05 sem recalibrar). Valem só com a entrada nova inteira (`ganhos_fixos_aij`); fora dela a
# etapa `calibrar` mede σv e σw como antes (marco 3).
GANHOS_ENTRADA_AIJ = (1.1740, 1.5508, 1.9893)
FACHADA = True                        # lei de parede de Reichardt nas fachadas e no teto (item 3; padrão
                                      # desde 2026-12-10, escolha do usuário). True = só faces planas; "toda" =
                                      # também beirais, quinas e a fileira do chão (ruas estreitas, 5-vento-ia.md)
MAX_CELULAS = int(os.environ.get("ARARA_MAX_CELULAS", 60_000_000))
                                      # núcleo: 110 B/célula + médias (12 GB na RTX 5070); o kernel do
                                      # Kaggle sobe para 90 M (T4 de 15 GiB: b/20 = 84 M células)
BLOCO = 2000                          # passos do transiente entre conferências do prazo (checkpoint)
PAUSOU = 75                           # código de saída dos scripts quando param para retomar depois


class Retomada:
    """Salvar e retomar uma rodada longa (checkpoint), para caber em sessões de 12 h (Kaggle).
    `arq`: arquivo do checkpoint (se existir, a rodada continua dele); `prazo`: hora (time.time()) em que
    a rodada para e grava o checkpoint. Retomar dá o mesmo resultado que rodar direto (mesma sequência de
    passos e de sorteios; teste em test_vento_nucleo.py)."""

    def __init__(self, arq=None, prazo: float | None = None, cada: float | None = None):
        self.arq = Path(arq) if arq is not None else None
        self.prazo = prazo
        # `cada` (s): também grava um checkpoint a cada tanto, sem parar (PC que pode reiniciar sozinho)
        self.cada = cada if cada is not None else _cada_do_ambiente()
        self._ultimo = time.time()
        if prazo is not None and self.arq is None:
            raise ValueError("prazo sem arquivo de checkpoint")

    def carregar(self, sim: Simulacao) -> dict | None:
        if self.arq is None or not self.arq.exists():
            return None
        c = torch.load(self.arq, map_location="cpu", mmap=True, weights_only=False)
        sim.restaurar(c["sim"])
        sim.gerador.restaurar(c["gerador"])
        print(f"retomando de {self.arq.name}: passo {sim.passos}", flush=True)
        return c

    def esgotado(self) -> bool:
        return self.prazo is not None and time.time() > self.prazo

    def periodico(self) -> bool:
        """Hora de gravar um checkpoint de segurança (e seguir rodando)."""
        if self.arq is None or not self.cada or time.time() - self._ultimo < self.cada:
            return False
        self._ultimo = time.time()
        return True

    def salvar(self, sim: Simulacao, **extra):
        tmp = self.arq.with_name(self.arq.name + ".tmp")
        torch.save({"sim": sim.estado(), "gerador": sim.gerador.estado(), **extra}, tmp)
        os.replace(tmp, self.arq)                  # troca só depois de gravar tudo
        print(f"checkpoint gravado no passo {sim.passos}: {self.arq}", flush=True)

    def apagar(self):
        if self.arq is not None and self.arq.exists():
            self.arq.unlink()


def _cada_do_ambiente() -> float | None:
    """ARARA_SALVAR_CADA (s): checkpoint de segurança periódico nas rodadas longas do PC."""
    v = os.environ.get("ARARA_SALVAR_CADA")
    return float(v) if v else None


def prazo_do_ambiente() -> float | None:
    """ARARA_PRAZO (segundos desde 1970), que o kernel do Kaggle define antes do fim da sessão."""
    v = os.environ.get("ARARA_PRAZO")
    return float(v) if v else None


def ganhos_fixos_aij():
    """Os ganhos fixos da entrada nova (GANHOS_ENTRADA_AIJ) se o túnel do AIJ está exatamente como foi validado
    (von Kármán, t_vw 0,5, zona congelada com σ = 0,3H, escalas ×1); senão None (calibrar como antes)."""
    nova = (FILTRO_ENTRADA_AIJ == "vk" and T_VW_ENTRADA_AIJ == 0.5 and ZONA_CONGELADA
            and ESCALA_ENTRADA_AIJ == 1.0 and ZONA_SIGMA_H == 0.3)
    return tuple(GANHOS_ENTRADA_AIJ) if nova and GANHOS_ENTRADA_AIJ is not None else None


def entrada_antiga():
    """Volta a entrada do túnel do AIJ ao que era até 2026-12-17 (filtro gaussiano, v e w com a escala no tempo
    de u, zona de força sem atraso, ganhos pela calibração de σv e σw), para refazer rodadas antigas."""
    global FILTRO_ENTRADA_AIJ, T_VW_ENTRADA_AIJ, ZONA_CONGELADA, GANHOS_ENTRADA_AIJ
    FILTRO_ENTRADA_AIJ, T_VW_ENTRADA_AIJ, ZONA_CONGELADA, GANHOS_ENTRADA_AIJ = "gauss", 1.0, False, None


class _Congelado:
    """Gerador + buffer circular para a zona congelada: `passo()` devolve d (nzona, 3, ny, nz), a coluna xi da
    zona com o valor do gerador de xi/(2U(z)) pares atrás (o ar que entra na zona leva o mesmo sinal até a
    saída). `estado`/`restaurar` incluem o buffer (retomada exata)."""

    def __init__(self, ger, u_z: torch.Tensor, nzona: int):
        self.ger = ger
        u = u_z.float().clamp(min=0.25 * float(u_z.max()))                   # células por passo
        xi = torch.arange(nzona, device=u.device, dtype=torch.float32).view(-1, 1)
        self.atraso = torch.round(xi / (2.0 * u.view(1, -1))).long()         # (nzona, nz), em pares
        self.D = int(self.atraso.max()) + 1
        _, ny, nz = ger.psi.shape
        self.buf = torch.zeros((self.D, 3, ny, nz), device=u.device)
        self.cab = 0
        self.zr = torch.arange(nz, device=u.device).view(1, -1)
        self.escala = u_z.float().view(1, 1, -1)

    def passo(self) -> torch.Tensor:
        self.cab = (self.cab + 1) % self.D
        self.buf[self.cab] = self.ger.passo() * self.escala
        idx = (self.cab - self.atraso) % self.D                               # (nzona, nz)
        return self.buf[idx, :, :, self.zr].permute(0, 2, 3, 1)               # (nzona, 3, ny, nz)

    def estado(self) -> dict:
        return {**self.ger.estado(), "buf": self.buf.cpu(), "cab": self.cab}

    def restaurar(self, e: dict):
        self.ger.restaurar(e)
        if "buf" in e:
            self.buf.copy_(e["buf"].to(self.buf.device))
            self.cab = int(e["cab"])


def ajuste_log(d: dict) -> tuple[float, float]:
    """(u*, z0) da lei log ajustada aos pontos z ≤ b da tabela (mesma conta de `aij.entrada_medida`):
    U = (u*/κ)·ln(z/z0). Unidades da tabela (m/s, m)."""
    z, u = np.asarray(d["z"]), np.asarray(d["U"])
    m = z <= aij.B_PADRAO * (1 + 1e-9)                     # z em m (z_b·b)
    a, c = np.polyfit(np.log(z[m]), u[m], 1)
    return KAPPA * a, float(np.exp(-c / a))


def preparar(t: dominio.Tunel, ganhos=(1.0, 1.0, 1.0), semente: int = 0, re_h: float = RE_H,
             cs: float | None = None, mistura: float | None = None,
             sem_eco: float | None = None) -> tuple[Simulacao, dict]:
    """Simulação pronta (perfil em todo o túnel, gerador ligado). `ganhos` multiplicam σu, σv, σw do
    alvo (u'w' não muda). `cs` None = `CS` (lido na hora, para os scripts poderem trocar)."""
    from arara.modulos.vento import entrada

    cs = CS if cs is None else cs
    nx, ny, nz = t.forma
    z = t.z()
    u = t.perfil(z).float()                                      # (nz,), unidades da grade
    nu = float(t.perfil(t.altura)) * (t.altura / t.passo) / re_h
    d = t.entrada_dados
    alvo = entrada.alvo(t)
    if d is not None:                                            # perfil medido (AIJ)
        esc = dominio.U_TOPO / float(d["U"][-1])                 # m/s do túnel → grade
        u_est, z0_m = d["chao"] if "chao" in d else ajuste_log(d)   # o chão é sempre o da tabela
        u_est *= esc
        tau_topo = (-float(alvo["uw"][-1]), 0.0)                 # −u'w' na última camada de ar
    else:                                                        # lei log do terreno (5a3)
        u_est = entrada.u_estrela(t)
        z0_m = dominio.RUGOSIDADE[t.terreno]                     # o mesmo z0 da entrada, em todo nível
        tau_topo = (u_est * u_est, 0.0)
    cont = Contornos(x="tunel", chao="log", z0=z0_m / t.passo, u_estrela_ref=u_est,
                     amostra_chao=AMOSTRA_CHAO if mistura is None else 2,       # só no túnel do AIJ
                     topo="tensao", tau_topo=tau_topo)
    L = ESPONJA_H * t.altura / t.passo
    chao_rans = mistura is None and MISTURA_CHAO is not None               # só no túnel do AIJ
    sim = Simulacao(t.forma, nu, solido=t.solido.cpu().numpy(), contornos=cont, cs=cs,
                    esponja=(nx - L, L), mistura=math.inf if chao_rans else mistura,
                    mistura_ate=MISTURA_CHAO if chao_rans else None, sgs="smagorinsky" if mistura is not None else SGS,
                    fachada=FACHADA if mistura is None else False,       # só no túnel do AIJ; o módulo fica como antes
                    sem_eco=SEM_ECO if sem_eco is None else sem_eco,
                    cs_quina=CS_QUINA if mistura is None else None)
    perfil = np.zeros((3, nz), dtype=np.float32)
    perfil[0] = u.numpy()
    sim.impor_entrada(np.broadcast_to(perfil[:, None, :], (3, ny, nz)))
    sim.iniciar(u=perfil)

    dev = "cuda"
    sig = [torch.as_tensor(s, dtype=torch.float32).to(dev) * g for s, g in zip(alvo["sig"], ganhos)]
    fe = ESCALA_ENTRADA_AIJ if d is not None else 1.0               # só no túnel do AIJ
    uw = torch.as_tensor(alvo["uw"], dtype=torch.float32).to(dev)
    ger = entrada.Gerador(ny, nz, sig, uw, fe * alvo["T"].to(dev) / 2.0,   # atualiza por par
                          fe * alvo["l_yz"], fe * alvo["l_yz"], alvo["janela"].to(dev), semente, dev,
                          v_sem_media_y=V_SEM_MEDIA_Y,
                          filtro=FILTRO_ENTRADA_AIJ if d is not None else "gauss",
                          t_vw=T_VW_ENTRADA_AIJ if d is not None else 1.0)
    escala = u.to(dev).view(1, 1, -1)
    sigma = max(ZONA_SIGMA_MIN, ZONA_SIGMA_H * t.altura / t.passo)
    congelada = ZONA_CONGELADA and d is not None                 # só no túnel do AIJ
    sim.zona_forca(4.0 * sigma, sigma, congelada=congelada)
    vista = sim.du_torch()
    fonte = _Congelado(ger, u.to(dev), sim.nzona) if congelada else ger

    def forcar():
        vista.copy_(fonte.passo() if congelada else ger.passo() * escala)

    sim.ganchos.append(forcar)
    sim.gerador = fonte                                          # para salvar e retomar
    info = {"nu": nu, "tau0": 0.5 + 3 * nu, "u_estrela": u_est, "z0_celulas": z0_m / t.passo,
            "tau_topo": tau_topo, "esponja": (nx - L, L), "ganhos": list(ganhos), "forma": t.forma,
            "passo_m": t.passo}
    return sim, info


def tunel_aij(nivel: str = "padrao", predio: bool = False, passo: float | None = None,
              correcao=None, caso=None, device: str = "cuda") -> dominio.Tunel:
    """Túnel de um caso do AIJ (`caso`: nome ou `aij.CasoAIJ`; None = caso A); vazio por padrão (o mesmo domínio do caso com o prédio). `passo` em m
    (None = o do nível; 0,625 = b/16). `correcao` (um fator por ponto da tabela): perfil de ENTRADA
    U_in = U_tabela·correcao, para o perfil INCIDENTE no prédio bater com a tabela; o topo e o chão (u*, z0
    do ajuste log da tabela) não mudam (5-vento-ia.md, correção pelo perfil incidente)."""
    b = aij.B_PADRAO
    c = aij.caso(caso)
    v, f = c.geometria(b)
    t = dominio.montar_tunel(v, f, c.direcao, nivel, terreno="campo", passo=passo, max_celulas=MAX_CELULAS,
                             altura=None if c.altura_dominio_b is None else c.altura_dominio_b * b, device=device)
    d = c.entrada(b)
    if correcao is not None:
        d["chao"] = ajuste_log(d)
        fc = np.asarray(correcao, dtype=np.float64)
        d["U"] = d["U"].copy()
        d["U"][:-1] = d["U"][:-1] * fc[:-1]
    t.entrada_dados = d
    if not predio:
        t.solido = torch.zeros_like(t.solido)
    return t


def tunel_vazio_aij(ganhos=(1.0, 1.0, 1.0), passagens: float = 8.0, transiente: float = 2.0,
                    intervalo: int = 10, nivel: str = "padrao", semente: int = 0,
                    passo: float | None = None, correcao=None, checkpoint=None,
                    prazo: float | None = None, caso=None) -> dict:
    """Média e desvio de u, v, w (sobre y e tempo) na coluna do centro do prédio (x = 0), nas metades e no total.
    Velocidades ÷ U_H (a da entrada na altura de referência do caso, 2b no A). `checkpoint`/`prazo`: ver `Retomada`; ao parar, devolve
    {"interrompido": ...} e grava o checkpoint."""
    b = aij.B_PADRAO
    caso = aij.caso(caso)
    t = tunel_aij(nivel, passo=passo, correcao=correcao, caso=caso)
    sim, info = preparar(t, ganhos, semente)
    nx, ny, nz = t.forma
    ix = int(round((0.0 - t.origem[0]) / t.passo - 0.5))
    u_h = float(t.perfil(caso.z_ref_b * b))
    passagem = int(math.ceil(nx / float(t.perfil(t.altura))))
    n_trans = int(passagem * transiente) // 2 * 2
    n_media = int(passagem * (passagens - transiente)) // intervalo
    intervalo = intervalo // 2 * 2
    ret = Retomada(checkpoint, prazo)
    c = ret.carregar(sim)
    somas = ([s.cuda() for s in c["somas"]] if c else
             [torch.zeros((2, 3, nz), device="cuda", dtype=torch.float64) for _ in range(2)])
    cont, k0, seg0 = (list(c["cont"]), int(c["k"]), float(c["segundos"])) if c else ([0, 0], 0, 0.0)
    t0 = time.perf_counter()

    def pausar(k):
        ret.salvar(sim, somas=[s.cpu() for s in somas], cont=cont, k=k,
                   segundos=seg0 + time.perf_counter() - t0)
        return {**info, "interrompido": f"{sim.passos} passos", "checkpoint": str(ret.arq)}

    while sim.passos < n_trans:
        if ret.esgotado():
            return pausar(0)
        if ret.periodico():
            pausar(0)
        sim.avancar(min(BLOCO, n_trans - sim.passos))
    for k in range(k0, n_media):
        if k > k0 and k % 100 == 0 and ret.esgotado():
            return pausar(k)
        if k > k0 and k % 100 == 0 and ret.periodico():
            pausar(k)
        sim.avancar(intervalo)
        sim._macros()
        uc = wp.to_torch(sim._u).view(nz, ny, nx, 3)[:, :, ix, :].permute(2, 1, 0).double()   # (3, ny, nz)
        if k % 200 == 0 and not torch.isfinite(uc).all():
            return {**info, "divergiu": f"{sim.passos} passos"}
        h = 0 if k < n_media // 2 else 1
        somas[h][0] += uc.mean(1)
        somas[h][1] += (uc * uc).mean(1)
        cont[h] += 1
    torch.cuda.synchronize()
    seg = seg0 + time.perf_counter() - t0
    ret.apagar()
    rho = sim.densidade()[:, :, 1:]
    zz = t.z().numpy()
    tab = caso.tabela_entrada()
    zb = tab["z_b"]
    out = {}
    for nome, (s, n) in (("total", (somas[0] + somas[1], cont[0] + cont[1])),
                         ("metade1", (somas[0], cont[0])), ("metade2", (somas[1], cont[1]))):
        m = (s[0] / n).cpu().numpy()
        sd = np.sqrt(np.maximum((s[1] / n).cpu().numpy() - m * m, 0.0))
        out[nome] = {"U": np.interp(zb * b, zz, m[0]) / u_h,
                     **{f"s{c}": np.interp(zb * b, zz, sd[i]) / u_h for i, c in enumerate("uvw")}}
    return {**info, "passos": sim.passos, "segundos": seg, "mlups": t.celulas * sim.passos / seg / 1e6,
            "rho_min": float(rho.min()), "rho_max": float(rho.max()), "z_b": zb,
            "U_ref": tab["U"] / caso.u_h_tunel, "su_ref": tab["su"] / caso.u_h_tunel,
            "sv_ref": tab["sv"] / caso.u_h_tunel, "sw_ref": tab["sw"] / caso.u_h_tunel, "caso": caso.nome, **out}


def tunel_predio_aij(ganhos=(1.0, 1.0, 1.0), passagens: float = 14.0, transiente: float = 2.0,
                     intervalo: int = 10, nivel: str = "padrao", semente: int = 0, salvar=None,
                     passo: float | None = None, correcao=None, checkpoint=None,
                     prazo: float | None = None, momentos: bool = False, caso=None) -> dict:
    """Caso do AIJ com o(s) prédio(s) (`caso`; None = A): campo médio no tempo nos pontos medidos (espelhados em y
    se o caso é simétrico), no total e nas duas metades, e U médio no eixo (y = 0) a 0,125b para o recolamento.
    Velocidades ÷ U_H.
    `salvar`: arquivo onde gravar os campos médios (nz, ny, nx, 3) antes do pós-processamento.
    `checkpoint`/`prazo`: ver `Retomada`; ao parar, devolve {"interrompido": ...} e grava o checkpoint.
    `momentos`: também as médias de u_i² e do ν_t do Smagorinsky (pela Π_neq, como no kernel) na caixa, gravadas
    em `salvar` ("u2", "nut", em unidades da grade) para o diagnóstico das quinas (uma rodada retomada fica sem eles)."""
    b = aij.B_PADRAO
    caso = aij.caso(caso)
    t = tunel_aij(nivel, predio=True, passo=passo, correcao=correcao, caso=caso)
    pts = caso.pontos()
    xyz = {k: xyz_pontos(p, t.passo) for k, p in pts.items()}
    for k, x in xyz.items():
        if not (aij.em_ar(t, x).all() and (not caso.simetria_y or aij.em_ar(t, x * np.array([1, -1, 1])).all())):
            if caso.nome == "A":
                raise ValueError(f"pontos do AIJ caso {caso.nome} ({k}) fora do ar")
            n = int((~aij.em_ar(t, x)).sum())        # junto às paredes numa malha grossa: só as células de ar
            print(f"caso {caso.nome} ({k}): {n} de {len(x)} pontos com sólido no estêncil (interpolação só no ar)",
                  flush=True)
    sim, info = preparar(t, ganhos, semente)
    nx, ny, nz = t.forma
    passagem = int(math.ceil(nx / float(t.perfil(t.altura))))
    n_trans = int(passagem * transiente) // 2 * 2
    intervalo = intervalo // 2 * 2
    n_media = int(passagem * (passagens - transiente)) // intervalo
    ret = Retomada(checkpoint, prazo)
    c = ret.carregar(sim)
    i0, i1, j0, j1, k1 = cx = caixa_medias(t, caso)                 # médias só em volta do prédio
    somas = ([s.cuda() for s in c["somas"]] if c else
             [torch.zeros((k1, j1 - j0, i1 - i0, 3), device="cuda", dtype=torch.float32) for _ in range(2)])
    cont, k0, seg0 = (list(c["cont"]), int(c["k"]), float(c["segundos"])) if c else ([0, 0], 0, 0.0)
    if momentos and c is not None:                                  # as somas dos momentos não vão no checkpoint
        print("retomada: sem momentos nesta rodada", flush=True)
        momentos = False
    del c
    mom = Momentos(sim, cx) if momentos else None
    t0 = time.perf_counter()

    def pausar(k):
        ret.salvar(sim, somas=[s.cpu() for s in somas], cont=cont, k=k,
                   segundos=seg0 + time.perf_counter() - t0)
        return {**info, "interrompido": f"{sim.passos} passos", "checkpoint": str(ret.arq)}

    while sim.passos < n_trans:
        if ret.esgotado():
            return pausar(0)
        if ret.periodico():
            pausar(0)
        sim.avancar(min(BLOCO, n_trans - sim.passos))
    for k in range(k0, n_media):
        if k > k0 and k % 100 == 0 and ret.esgotado():
            return pausar(k)
        if k > k0 and k % 100 == 0 and ret.periodico():
            pausar(k)
        sim.avancar(intervalo)
        sim._macros()
        u = wp.to_torch(sim._u).view(nz, ny, nx, 3)
        if k % 200 == 0 and not torch.isfinite(u).all():
            return {**info, "divergiu": f"{sim.passos} passos"}
        somas[0 if k < n_media // 2 else 1] += u[:k1, j0:j1, i0:i1]
        cont[0 if k < n_media // 2 else 1] += 1
        if mom is not None:
            mom.somar(u[:k1, j0:j1, i0:i1])
    torch.cuda.synchronize()
    seg = seg0 + time.perf_counter() - t0
    rho = sim.densidade()[:, :, 1:]
    total = (somas[0] + somas[1]) / sum(cont)
    medias = {"total": total, "metade1": somas[0].div_(cont[0]),    # metades no lugar: em b/20 (84 M
              "metade2": somas[1].div_(cont[1])}                    # células) cada campo tem 1 GB
    medias = {k: v.cpu() for k, v in medias.items()}                 # pós-processamento na CPU: em b/20
    del somas, total                                                 # a GPU não tem 1,9 GB livres para a
    passos, rho_ext = sim.passos, (float(rho.min()), float(rho.max()))   # cópia em float64 (2026-12-11)
    del sim, rho
    extra = mom.medias() if mom is not None else {}
    if salvar is not None:
        torch.save({**medias, **extra, "passos": passos, "segundos": seg, "rho": rho_ext, "caixa": cx}, salvar)
    ret.apagar()                                     # as médias já estão salvas
    return {**info, "passos": passos, "segundos": seg, "mlups": t.celulas * passos / seg / 1e6,
            "rho_min": rho_ext[0], "rho_max": rho_ext[1], "caso": caso.nome,
            **pos_predio(t, medias, cx, caso, u2=extra.get("u2"))}


class Momentos:
    """Somas de u_i² e do ν_t do Smagorinsky na caixa (diagnóstico das quinas). ν_t pela Π_neq das populações
    pré-colisão (o estado depois de um par de passos), com a mesma fórmula do kernel: τ = ½(τ0 + √(τ0² +
    18√2·C_s²·|Π_neq|/ρ)), C_s² × `fq` nas células de borda junto só ao prédio; ν_t = (τ − τ0)/3. Com WALE é a
    estimativa do Smagorinsky (o piso nas células de borda), não o ν_t do miolo."""

    def __init__(self, sim: Simulacao, caixa):
        from arara.modulos.vento.nucleo import C as _C, W as _W
        self.sim = sim
        i0, i1, j0, j1, k1 = caixa
        nx, ny, nz = sim.forma
        self.fatia = (slice(None), slice(0, k1), slice(j0, j1), slice(i0, i1))
        dev = "cuda"
        self.c = torch.as_tensor(_C, dtype=torch.float32, device=dev)                 # (27, 3)
        self.w = torch.as_tensor(_W, dtype=torch.float32, device=dev).view(27, 1, 1, 1)
        self.cc = (self.c[:, :, None] * self.c[:, None, :]).reshape(27, 9)
        fl = wp.to_torch(sim.flag).view(nz, ny, nx)[self.fatia[1:]]
        bo = wp.to_torch(sim.borda).view(nz, ny, nx)[self.fatia[1:]]
        cz = wp.to_torch(sim.cs2c_z)[:k1].view(-1, 1, 1)
        self.c2 = cz * torch.where(bo == 2, sim.fq, 1.0)
        self.ar = (fl != 1)
        self.tau0 = float(sim.tau0)
        forma = (k1, j1 - j0, i1 - i0)
        self.u2 = torch.zeros(forma + (3,), device=dev, dtype=torch.float32)
        self.nut = torch.zeros(forma, device=dev, dtype=torch.float64)
        self.n = 0

    def somar(self, u):
        self.u2 += u * u
        f = wp.to_torch(self.sim.A).view(27, *reversed(self.sim.forma))[self.fatia] + self.w
        forma = f.shape[1:]
        f = f.reshape(27, -1)
        rho = f.sum(0)
        uu = (self.c.T @ f) / rho                                                  # (3, N)
        P = (self.cc.T @ f).view(3, 3, -1)
        P = P - rho / 3.0 * torch.eye(3, device=f.device).view(3, 3, 1) - rho * uu[:, None] * uu[None, :]
        q = torch.sqrt((P * P).sum((0, 1))).view(forma)
        rho = rho.view(forma)
        tau = 0.5 * (self.tau0 + torch.sqrt(self.tau0 ** 2 + self.c2 * q / rho))
        self.nut += torch.where(self.ar, (tau - self.tau0) / 3.0, 0.0).double()
        self.n += 1

    def medias(self) -> dict:
        return {"u2": (self.u2 / self.n).cpu(), "nut": (self.nut / self.n).float().cpu(), "nu": (self.tau0 - 0.5) / 3}


# caixa das médias do prédio, em b (x, |y|, z): cobre os pontos do AIJ (x −0,75..3,25b, |y| ≤ 2b,
# z ≤ 3,5b) com folga de 1b, e o eixo da esteira até 6b para o recolamento. Em b/20 (84 M células) as médias
# do campo todo pediriam 2 GB na GPU; a caixa, ~40 MB.
CAIXA_B = ((-1.75, 6.0), 3.0, 4.5)


def caixa_medias(t: dominio.Tunel, caso=None) -> tuple[int, int, int, int, int]:
    """(i0, i1, j0, j1, k1) da caixa das médias do caso (`CasoAIJ.caixa_b`; no A, `CAIXA_B`) na grade (k de 0,
    com a camada fantasma)."""
    b = aij.B_PADRAO
    nx, ny, nz = t.forma
    (xa, xb), ym, zm = CAIXA_B if caso is None else aij.caso(caso).caixa_b
    i0 = max(0, int(math.floor((xa * b - t.origem[0]) / t.passo)))
    i1 = min(nx, int(math.ceil((xb * b - t.origem[0]) / t.passo)) + 1)
    j0 = max(0, int(math.floor((-ym * b - t.origem[1]) / t.passo)))
    j1 = min(ny, int(math.ceil((ym * b - t.origem[1]) / t.passo)) + 1)
    k1 = min(nz, int(math.ceil(zm * b / t.passo)) + 2)
    return i0, i1, j0, j1, k1


def pos_predio(t: dominio.Tunel, medias: dict, caixa=None, caso=None, u2=None) -> dict:
    """Pontos do caso do AIJ (espelhados em y se o caso é simétrico) e U no eixo a 0,125b, a partir dos campos
    médios {nome: (nz, ny, nx, 3)} em unidades da grade (ou só da `caixa` (i0, i1, j0, j1, k1)). Velocidades ÷ U_H.
    `u2` (as médias de u_i² na caixa, de `--momentos`): nos conjuntos escalares também "total_vs" = √(|ū|² + 2k)/U_H,
    a velocidade escalar média que um termistor omnidirecional vê (inclui a turbulência)."""
    b = aij.B_PADRAO
    caso = aij.caso(caso)
    ar = t.fluido.cpu().numpy() if hasattr(t, "fluido") else None
    if caixa is not None:                                          # sub-grade com a mesma convenção de índices
        from types import SimpleNamespace
        # a voxelização na CPU pode sair com outra forma e origem (E-ac-225: ny 269 × 267 na GPU), e os pontos
        # seriam lidos uma célula fora do lugar
        if tuple(caixa) != caixa_medias(t, caso):
            raise ValueError(f"{caso.nome}: a caixa das médias {tuple(caixa)} não é a deste túnel {caixa_medias(t, caso)} "
                             f"(forma {tuple(t.forma)}); monte o túnel no mesmo dispositivo (e margens) da rodada")
        i0, i1, j0, j1, k1 = caixa
        ar = ar[i0:i1, j0:j1, :k1] if ar is not None else None
        perfil = t.perfil
        t = SimpleNamespace(passo=t.passo, forma=(i1 - i0, j1 - j0, k1), perfil=perfil,
                            origem=(t.origem[0] + i0 * t.passo, t.origem[1] + j0 * t.passo, t.origem[2]))
    nx = t.forma[0]
    u_h = float(t.perfil(caso.z_ref_b * b))
    pts = caso.pontos()
    xyz = {k: xyz_pontos(p, t.passo) for k, p in pts.items()}
    res = {k: {} for k in xyz}
    eixo = {}
    x_m = t.origem[0] + (np.arange(nx - 1) + 0.5) * t.passo        # o último x não tem vizinho
    linha = np.stack([x_m, np.zeros_like(x_m), np.full_like(x_m, 0.125 * b)], 1)
    for nome, m in medias.items():
        campo = m.permute(3, 2, 1, 0)                                  # (3, nx, ny, nz)
        for k, x in xyz.items():
            a = _interp(campo, t, x, ar)
            if caso.simetria_y:
                e = _interp(campo, t, x * np.array([1, -1, 1]), ar)
                e[1] *= -1
                a = 0.5 * (a + e)
            res[k][nome] = a / u_h
        eixo[nome] = aij.interpolar(campo[:1], t, linha)[0] / u_h
    if u2 is not None and "total" in medias:
        m = medias["total"].double()
        kt = (0.5 * (u2.double() - m * m).sum(-1)).clamp(min=0.0)            # (nz, ny, nx)
        campo_k = kt.permute(2, 1, 0).unsqueeze(0)                          # (1, nx, ny, nz)
        for k, x in xyz.items():
            if "S" not in pts[k]:
                continue
            kp = _interp(campo_k, t, x, ar)[0]
            if caso.simetria_y:
                kp = 0.5 * (kp + _interp(campo_k, t, x * np.array([1, -1, 1]), ar)[0])
            mod = np.linalg.norm(res[k]["total"] * u_h, axis=0)
            res[k]["total_vs"] = np.sqrt(mod ** 2 + 2 * np.maximum(kp, 0.0)) / u_h
    for k, p in pts.items():
        if "S" in p:                                   # escalar (termistor, razão): o módulo de ū contra S
            res[k]["ref_s"] = np.asarray(p["S"]) / (1.0 if caso.s_normalizado else caso.u_h_tunel)
        else:
            res[k]["ref"] = np.stack([p["U"], p["V"], p["W"]]) / caso.u_h_tunel
        res[k]["xyz_b"] = np.stack([p["x_b"], p["y_b"], p["z_b"]])
        levantados = int(np.sum(xyz[k][:, 2] > p["z_b"] * b + 1e-9))
        if levantados:
            res[k]["z_levantados"] = levantados
    return {"pontos": res, "eixo_x_b": x_m / b, "eixo_U": eixo}


def _interp(campo, t, x, ar):
    """Trilinear; nos pontos com sólido no estêncil (malha grossa junto à parede), só com as células de ar."""
    a = aij.interpolar(campo, t, x)
    if ar is not None:
        ok = aij.em_ar(SimpleNamespace(passo=t.passo, origem=t.origem, forma=t.forma,
                                       fluido=torch.as_tensor(ar)), x)
        if not ok.all():
            a[:, ~ok] = aij.interpolar_ar(campo, t, x[~ok], ar)
    return a


def xyz_pontos(p: dict, passo: float) -> np.ndarray:
    """(N, 3) em m dos pontos de um conjunto (x_b, y_b, z_b em b). Um ponto abaixo do centro da 1ª camada de ar
    (z < ½ passo, ex.: o D a 0,02H em b/10) sobe para esse centro: abaixo dele não há o que interpolar (a camada 0
    é a fantasma do chão). No caso A nenhum ponto sobe (o mais baixo está a 0,125b)."""
    b = aij.B_PADRAO
    xyz = np.stack([p["x_b"] * b, p["y_b"] * b, p["z_b"] * b], 1).astype(np.float64)
    xyz[:, 2] = np.maximum(xyz[:, 2], 0.5 * passo)
    return xyz


def recolamento(x_b: np.ndarray, u: np.ndarray, face: float | None = 0.5) -> float:
    """Distância (em b) da face de sotavento (x = `face`; 0,5b no caso A) ao 1º ponto a jusante onde U passa de
    < 0 a ≥ 0; NaN se não houver recirculação ou se `face` é None."""
    if face is None:
        return float("nan")
    m = x_b > face
    xb, ub = x_b[m], u[m]
    neg = np.nonzero(ub < 0)[0]
    if len(neg) == 0:
        return float("nan")
    # a busca começa no mínimo de U (o miolo da bolha), não no 1º negativo: junto à face U ≈ 0 pode trocar
    # de sinal no vórtice do canto e dar um "recolamento" falso a ~0,1b (prédio b/10 _ent_as1, 2026-12-17)
    for i in range(int(np.argmin(ub)), len(ub) - 1):
        if ub[i] < 0 <= ub[i + 1]:
            return float(xb[i] - ub[i] * (xb[i + 1] - xb[i]) / (ub[i + 1] - ub[i]) - face)
    return float("nan")


def notas(pontos: dict, nome: str = "total", caso=None) -> dict:
    """As três notas do marco 4 (docs/decisoes/5-vento-ia.md): protocolo antigo, Gousseau 2013, VDI. Com outro
    caso do AIJ: as regiões e os conjuntos verticais (W de Gousseau) do `CasoAIJ`; o conjunto do pedestre dá U_0125."""
    caso = aij.caso(caso)
    # As medições de campo do F têm condições diferentes do ensaio em túnel.
    campo = set(caso.info.get("campo", ())).intersection(pontos)
    tunel = {k: p for k, p in pontos.items() if k not in campo}
    out = _notas_conjunto(tunel, nome, caso) if tunel else {}
    if campo:
        medidos = {k: pontos[k] for k in campo}
        out["escalar_campo"] = _notas_conjunto(medidos, nome, caso)["escalar"]
    return out


def _notas_conjunto(pontos: dict, nome: str, caso: aij.CasoAIJ) -> dict:
    escalar = {}
    esc = [k for k, p in pontos.items() if "ref_s" in p]
    if esc:                                            # termistor / razões: |ū| contra o escalar medido
        mp = np.concatenate([np.linalg.norm(np.asarray(pontos[k][nome]), axis=0) for k in esc])
        mo = np.concatenate([np.asarray(pontos[k]["ref_s"]) for k in esc])
        escalar = {"acerto": aij.taxa_acerto(mp, mo, d=0.25, w=0.08),
                   "acerto_vdi": aij.taxa_acerto(mp, mo, d=0.25, w=0.06),
                   "R": float(np.corrcoef(mp, mo)[0, 1]) if len(mp) > 2 and mp.std() > 0 and mo.std() > 0
                   else float("nan"),
                   "vies": float(np.mean(mp - mo)), "n": int(len(mp))}
        if nome == "total" and all("total_vs" in pontos[k] for k in esc):     # √(|ū|² + 2k), com --momentos
            mv = np.concatenate([np.asarray(pontos[k]["total_vs"]) for k in esc])
            escalar.update(acerto_vs=aij.taxa_acerto(mv, mo, d=0.25, w=0.08), vies_vs=float(np.mean(mv - mo)),
                           R_vs=float(np.corrcoef(mv, mo)[0, 1]) if len(mv) > 2 and mv.std() > 0 else float("nan"))
        pontos = {k: p for k, p in pontos.items() if "ref" in p}
        if not pontos:
            return {"escalar": escalar}
    P = {k: np.asarray(p[nome]) for k, p in pontos.items()}
    O = {k: np.asarray(p["ref"]) for k, p in pontos.items()}
    reg = {k: caso.regioes(*np.asarray(p["xyz_b"])) for k, p in pontos.items()}
    todos = lambda c, ks: (np.concatenate([P[k][c] for k in ks]), np.concatenate([O[k][c] for k in ks]))
    ks = list(P)
    vert = [k for k in ks if k in caso.verticais]
    horiz = [k for k in ks if k not in caso.verticais]
    q = lambda par, w: aij.taxa_acerto(*par, d=0.25, w=w)
    antigo = {c: q(todos(i, ks), 0.08) for i, c in enumerate("UVW")}
    if caso.pedestre in P:
        antigo["U_0125"] = q((P[caso.pedestre][0], O[caso.pedestre][0]), 0.08)
    est = {k: reg[k] == "esteira" for k in ks}
    if any(e.any() for e in est.values()):
        antigo["U_esteira"] = q((np.concatenate([P[k][0][est[k]] for k in ks]),
                                 np.concatenate([O[k][0][est[k]] for k in ks])), 0.08)
    gousseau = {"U": q(todos(0, ks), 0.03)}
    if horiz:
        gousseau["V"] = q(todos(1, horiz), 0.03)
    if vert:
        gousseau["W"] = q(todos(2, vert), 0.03)
    vdi = {c: q(todos(i, ks), 0.06) for i, c in enumerate("UVW")}
    out = {"antigo": antigo, "gousseau": gousseau, "vdi": vdi}
    if escalar:
        out["escalar"] = escalar
    return out


Z_PEDESTRE = 1.5
# λ do comprimento de mistura do módulo, em z_topo. Era 0,1 (Blackadar, ~0,6H). Sem teto, l = κ(z + z0) é o
# único compatível com a entrada log de tensão constante (Richards & Hoxey 1993): com o teto o perfil não
# fica em equilíbrio e a cidade perdia 17% do K a 1,5 m (5-vento-ia.md, correções das falhas aceitas).
MISTURA_LAMBDA = math.inf


def simular_media(t: dominio.Tunel, passagens: float = 3.0, transiente: float = 1.0, intervalo: int = 10,
                  semente: int = 0, campo3d: bool = False) -> dict[str, torch.Tensor]:
    """Médias no tempo de um túnel do módulo vento: "K" (nx, ny) a 1,5 m = |ū horizontal| ÷ velocidade do
    perfil de entrada a 10 m, e "rho" (nx, ny, nz) ρ médio. Chão log com o z0 do terreno (forma de
    parede rugosa, ln((z + z0)/z0)), entrada log com turbulência sintética, comprimento de mistura
    l = κ(z + z0) sem o teto de Blackadar (`MISTURA_LAMBDA`). Com `campo3d` (5a6, visualização) também "u" (nx, ny, nz, 3) ū ÷ u_ref e "u_inst" (o
    último instante ÷ u_ref), em float32; a simulação e as outras saídas não mudam."""
    t.chao = "rugoso"
    sim, _ = preparar(t, (1.0, 1.0, 1.0), semente, mistura=MISTURA_LAMBDA * t.z_topo / t.passo)
    nx, ny, nz = t.forma
    passagem = int(math.ceil(nx / float(t.perfil(t.altura))))
    sim.avancar(int(passagem * transiente) // 2 * 2)
    intervalo = intervalo // 2 * 2
    fz = Z_PEDESTRE / t.passo + 0.5                              # camada fracionária (centro k: (k − ½)·passo)
    k0 = max(1, int(math.floor(fz)))
    w1 = min(max(fz - k0, 0.0), 1.0)
    soma = torch.zeros((2, ny, nx, 2), device="cuda", dtype=torch.float64)
    soma_rho = torch.zeros((nz, ny, nx), device="cuda", dtype=torch.float64)
    soma_u = torch.zeros((nz, ny, nx, 3), device="cuda", dtype=torch.float64) if campo3d else None
    n = 0
    for _ in range(max(1, int(passagem * (passagens - transiente)) // intervalo)):
        sim.avancar(intervalo)
        sim._macros()
        soma += wp.to_torch(sim._u).view(nz, ny, nx, 3)[k0: k0 + 2, :, :, :2].double()
        soma_rho += wp.to_torch(sim._rho).view(nz, ny, nx).double()
        if campo3d:
            soma_u += wp.to_torch(sim._u).view(nz, ny, nx, 3).double()
        n += 1
    m = soma / n
    uh = (1 - w1) * m[0] + w1 * m[1]                             # (ny, nx, 2)
    r = {"K": (uh.norm(dim=-1) / t.u_ref).T.contiguous(), "rho": (soma_rho / n).permute(2, 1, 0).contiguous()}
    if campo3d:
        r["u"] = (soma_u / (n * t.u_ref)).permute(2, 1, 0, 3).float().contiguous()
        r["u_inst"] = (wp.to_torch(sim._u).view(nz, ny, nx, 3).double() / t.u_ref).permute(2, 1, 0, 3).float() \
            .contiguous()
    return r


def k_pedestre(t: dominio.Tunel, passagens: float = 3.0, transiente: float = 1.0, intervalo: int = 10,
               semente: int = 0) -> torch.Tensor:
    """(nx, ny) K a 1,5 m (ver `simular_media`)."""
    return simular_media(t, passagens, transiente, intervalo, semente)["K"]
