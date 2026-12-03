"""Casos clássicos para validar o LBM (5a1): cavidade com tampa móvel e Poiseuille.

Posição das paredes (medida na 5a1, ver `docs/decisoes/5-vento-ia.md`): o XLB trata a célula
marcada com bounce-back "halfway" como **fluido** e devolve só as direções que viriam de fora do
domínio; a parede fica meia célula **para fora** dela. A tampa (EquilibriumBC) fica na própria
linha de células do topo. Para N células por lado (convenção "fora", a padrão):
  x: paredes em −0,5 e N − 0,5 → largura N
  y: fundo em −0,5, tampa em N − 1 → altura N − 0,5
A convenção "dentro" (paredes em 0,5 e N − 1,5, como no LBM de livro) fica para comparar.
"""
from __future__ import annotations

import time

import numpy as np
import torch
from xlb.operator.boundary_condition import EquilibriumBC, HalfwayBounceBackBC, RegularizedBC, ZouHeBC

from otimiza.modulos.vento.lbm import Simulacao, omega_de


def _paredes_cavidade(grade):
    caixa = grade.bounding_box_indices()
    sem_cantos = grade.bounding_box_indices(remove_edges=True)
    paredes = [caixa["bottom"][i] + caixa["left"][i] + caixa["right"][i] for i in range(2)]
    paredes = np.unique(np.array(paredes), axis=-1).tolist()
    return paredes, sem_cantos["top"]


def cavidade_2d(re: float, n: int = 129, u_tampa: float = 0.1, colisao: str = "BGK",
                max_passos: int = 400_000, tol: float = 1e-7, precisao: str = "FP32FP32",
                parede: str = "fora", tampa: str = "equilibrio") -> dict:
    """Cavidade quadrada com tampa móvel. Devolve os perfis normalizados nas linhas centrais.

    u_tampa = 0,1 (Mach ≈ 0,17): o erro de compressibilidade fica bem abaixo do de discretização.
    """
    x0 = {"fora": -0.5, "dentro": 0.5}[parede]          # parede esquerda e fundo
    largura = (n - 1 - x0) - x0
    altura = (n - 1) - x0
    nu = u_tampa * largura / re
    omega = omega_de(nu)

    def contornos(grade):
        paredes, indices_tampa = _paredes_cavidade(grade)
        if tipo_tampa == "equilibrio":
            bc_tampa = EquilibriumBC(rho=1.0, u=(u_tampa, 0.0), indices=indices_tampa)
        elif tipo_tampa == "regularizada":
            bc_tampa = RegularizedBC("velocity", prescribed_value=(u_tampa, 0.0), indices=indices_tampa)
        else:
            bc_tampa = ZouHeBC("velocity", prescribed_value=(u_tampa, 0.0), indices=indices_tampa)
        return [HalfwayBounceBackBC(indices=paredes), bc_tampa]

    tipo_tampa = tampa
    sim = Simulacao((n, n), omega, contornos, conjunto="D2Q9", colisao=colisao, precisao=precisao)
    passos = sim.ate_estacionar(max_passos, intervalo=2000, tol=tol, escala=u_tampa)
    u = sim.velocidade().double().cpu() / u_tampa       # (2, n, n), índice [comp, i(x), j(y)]
    medida = sim.avancar(200)
    idx = torch.arange(n, dtype=torch.float64)
    x = (idx - x0) / largura
    y = (idx - x0) / altura
    meio = (n - 1) // 2                                  # coluna com x = 0,5 (n ímpar)
    jm = x0 + 0.5 * altura                               # y = 0,5 pode cair entre duas linhas
    j0, a = int(jm), jm - int(jm)
    v_meio = (1 - a) * u[1, :, j0] + a * u[1, :, j0 + 1]
    so_fluido = slice(0, n) if parede == "fora" else slice(1, n - 1)
    return {
        "re": re, "n": n, "omega": omega, "passos": passos, "mlups": medida.mlups, "parede": parede, "tampa": tampa,
        "y": y[so_fluido.start:].numpy(), "u_vertical": u[0, meio, so_fluido.start:].numpy(),
        "x": x[so_fluido].numpy(), "v_horizontal": v_meio[so_fluido].numpy(),
        "x_meio": float(x[meio]),
    }


def cavidades(res=(100, 400, 1000), n: int = 129, **kw) -> list[dict]:
    """Várias cavidades no mesmo processo (mesma tampa = mesma configuração de contornos)."""
    return [cavidade_2d(re, n=n, **kw) for re in res]


def ghia_e_convergencia() -> list[dict]:
    """O conjunto dos testes: Re 100/400/1000 com n = 129 e Re 1000 com n = 257 (um processo só:
    a forma da grade não muda o kernel)."""
    return cavidades(n=129) + [cavidade_2d(1000, n=257)]


def velocidade_apos(u_tampa: float, passos: int = 2000, n: int = 65) -> float:
    """|u| máximo no interior da cavidade depois de `passos` (teste do defeito de cache do XLB:
    tem que ser proporcional à tampa)."""
    def contornos(grade):
        paredes, tampa = _paredes_cavidade(grade)
        return [HalfwayBounceBackBC(indices=paredes),
                EquilibriumBC(rho=1.0, u=(u_tampa, 0.0), indices=tampa)]

    sim = Simulacao((n, n), 1.5, contornos, conjunto="D2Q9")
    sim.avancar(passos)
    return float(sim.velocidade()[:, 1:-1, 1:-2].abs().max())


def poiseuille(altura: int = 32, comprimento: int = 8, forca: float = 1e-6, omega: float = 1.25,
               colisao: str = "BGK", precisao: str = "FP64FP64", passos: int = 60_000) -> dict:
    """Canal entre duas placas, periódico no x, puxado por uma força de corpo g.

    Solução analítica: parábola com curvatura −d²u/dy² = g/ν. O que este caso confere é a
    viscosidade (ν = (1/ω − 1/2)/3) e a força: a curvatura ajustada nos nós do meio do canal.
    A posição da parede com força fica a ~0,2–0,26 célula para fora da célula de contorno (e não
    0,5 como na cavidade, sem força): registrado em `5-vento-ia.md`; o vento não usa força de corpo.
    `altura` + 2 células na vertical (as duas de contorno são fluido no XLB).
    """
    n_y = altura + 2

    def contornos(grade):
        caixa = grade.bounding_box_indices()
        paredes = [caixa["bottom"][i] + caixa["top"][i] for i in range(2)]
        paredes = np.unique(np.array(paredes), axis=-1).tolist()
        return [HalfwayBounceBackBC(indices=paredes)]

    sim = Simulacao((comprimento, n_y), omega, contornos, conjunto="D2Q9", colisao=colisao,
                    precisao=precisao, forca=(forca, 0.0))
    sim.avancar(passos)
    vel = sim.velocidade().double().cpu()
    u = vel[0, comprimento // 2].numpy()
    j = np.arange(n_y, dtype=np.float64)
    miolo = slice(4, n_y - 4)                       # longe das paredes
    c = np.polyfit(j[miolo], u[miolo], 2)
    raizes = np.sort(np.roots(c).real)
    nu = (1.0 / omega - 0.5) / 3.0
    return {"u": u, "j": j, "curvatura": float(-2 * c[0]), "g_sobre_nu": forca / nu,
            "raizes": raizes, "u_max": float(u.max()), "v_max": float(vel[1].abs().max()),
            "ajuste_rms": float(np.sqrt(((np.polyval(c, j[miolo]) - u[miolo]) ** 2).mean()) / u.max())}


def duas_configuracoes() -> str:
    """2ª configuração de contornos no mesmo processo: tem que dar OutraConfiguracao."""
    velocidade_apos(0.1, passos=10)
    try:
        velocidade_apos(0.05, passos=10)
    except Exception as e:   # noqa: BLE001
        return type(e).__name__
    return "nenhum erro"


def comparar_ghia(c: dict, ref: dict) -> dict:
    """Diferença LBM − Ghia nas estações da tabela (velocidades ÷ tampa). Os pontos de parede
    (u = 0 no fundo, v = 0 nas laterais) entram no perfil do LBM antes de interpolar; os pontos
    da lista `excluir` do gabarito ficam fora."""
    re = str(int(c["re"]))
    yg = np.array(ref["u_linha_vertical"]["y"])
    xg = np.array(ref["v_linha_horizontal"]["x"])
    y = np.concatenate([[0.0], c["y"][c["y"] > 0]])
    u = np.concatenate([[0.0], c["u_vertical"][c["y"] > 0]])
    m = (c["x"] > 0) & (c["x"] < 1)
    x = np.concatenate([[0.0], c["x"][m], [1.0]])
    v = np.concatenate([[0.0], c["v_horizontal"][m], [0.0]])
    du = np.interp(yg, y, u) - np.array(ref["u_linha_vertical"]["u"][re])
    dv = np.interp(xg, x, v) - np.array(ref["v_linha_horizontal"]["v"][re])
    fora = ref.get("excluir", {}).get("v_linha_horizontal", {}).get(re, [])
    dv = dv[~np.isin(np.round(xg, 4), np.round(fora, 4))]
    return {"u_max": float(np.abs(du).max()), "u_rms": float(np.sqrt((du ** 2).mean())),
            "v_max": float(np.abs(dv).max()), "v_rms": float(np.sqrt((dv ** 2).mean())),
            "du": du, "dv": dv}


def medir_mlups(conjunto: str = "D3Q27", colisao: str = "KBC", forma=(200, 110, 60),
                passos: int = 300, precisao: str = "FP32FP32") -> dict:
    """Velocidade do LBM numa caixa periódica (sem contornos): milhões de células por segundo e
    memória da GPU usada."""
    import torch as _t
    _t.cuda.reset_peak_memory_stats()
    sim = Simulacao(forma, 1.9, None, conjunto=conjunto, colisao=colisao, precisao=precisao)
    sim.avancar(20)                                        # aquece (compila)
    m = sim.avancar(passos)
    import warp as _wp
    livre, total = _wp.get_device().free_memory, _wp.get_device().total_memory
    return {"conjunto": conjunto, "colisao": colisao, "forma": forma, "celulas": sim.celulas,
            "mlups": m.mlups, "gpu_usada_gb": (total - livre) / 2**30}


def assinaturas_reais() -> dict:
    """Contornos reais do XLB com valores diferentes têm que ter assinaturas diferentes (e iguais
    com valores iguais). Roda num processo isolado (precisa do `xlb.init`)."""
    import xlb
    from xlb.operator.boundary_condition import ExtrapolationOutflowBC
    from otimiza.modulos.vento.lbm import BACKEND, PRECISOES, assinatura
    pp = PRECISOES["FP32FP32"]
    xlb.init(velocity_set=xlb.velocity_set.D3Q27(precision_policy=pp, compute_backend=BACKEND),
             default_backend=BACKEND, default_precision_policy=pp)
    ind = [[0, 0], [1, 2], [0, 0]]

    from otimiza.modulos.vento.lbm import _REGISTRO_BC

    def a(*fabricas):
        # como na Simulacao: numeração zerada e contornos criados na ordem
        _REGISTRO_BC.id_to_bc.clear(); _REGISTRO_BC.bc_to_id.clear(); _REGISTRO_BC.next_id = 1
        return assinatura("D3Q27", "KBC", "FP32FP32", None, [f() for f in fabricas])

    fab = {
        "equilibrio": lambda u: EquilibriumBC(rho=1.0, u=(u, 0.0, 0.0), indices=ind),
        "regularizada_velocidade": lambda u: RegularizedBC("velocity", prescribed_value=(u, 0.0, 0.0), indices=ind),
        "zouhe_velocidade": lambda u: ZouHeBC("velocity", prescribed_value=(u, 0.0, 0.0), indices=ind),
        "regularizada_pressao": lambda r: RegularizedBC("pressure", prescribed_value=r, indices=ind),
    }
    out = {}
    for nome, f in fab.items():
        out[nome] = {"iguais": a(lambda: f(0.05)) == a(lambda: f(0.05)),
                     "diferentes": a(lambda: f(0.05)) != a(lambda: f(0.02))}
    entrada, saida = (lambda: fab["equilibrio"](0.05)), (lambda: ExtrapolationOutflowBC(indices=ind))
    out["ordem"] = {"iguais": a(entrada, saida) == a(entrada, saida),
                    "diferentes": a(entrada, saida) != a(saida, entrada)}

    # mesma lista final, mas criados em outra ordem (o número de cada contorno muda o kernel):
    # foi o que fez a cavidade rodar com o binário do teste da tampa na 5a1
    def lista_criando(primeiro_a_tampa):
        _REGISTRO_BC.id_to_bc.clear(); _REGISTRO_BC.bc_to_id.clear(); _REGISTRO_BC.next_id = 1
        if primeiro_a_tampa:
            tampa = fab["equilibrio"](0.05)
            parede = HalfwayBounceBackBC(indices=ind)
        else:
            parede = HalfwayBounceBackBC(indices=ind)
            tampa = fab["equilibrio"](0.05)
        return assinatura("D3Q27", "KBC", "FP32FP32", None, [parede, tampa])
    out["ordem_de_criacao"] = {"iguais": lista_criando(True) == lista_criando(True),
                               "diferentes": lista_criando(True) != lista_criando(False)}
    return out


def canal_com_entrada(u_entrada: float, n_x: int = 64, n_y: int = 16, passos: int = 3000) -> float:
    """Canal 2D periódico no y, entrada de velocidade (regularizada) à esquerda e saída por
    extrapolação à direita: a velocidade média no meio tem que ser a da entrada (teste do defeito
    de cache com o contorno que o túnel de vento vai usar)."""
    from xlb.operator.boundary_condition import ExtrapolationOutflowBC

    def contornos(grade):
        caixa = grade.bounding_box_indices()
        return [RegularizedBC("velocity", prescribed_value=(u_entrada, 0.0), indices=caixa["left"]),
                ExtrapolationOutflowBC(indices=caixa["right"])]

    sim = Simulacao((n_x, n_y), omega_de(0.05), contornos, conjunto="D2Q9")
    sim.avancar(passos)
    return float(sim.velocidade()[0, n_x // 2, :].mean())


# ---------------------------------------------------------------------------------------------
# 5a2: túnel de vento. Cada função roda num processo isolado (`lbm.rodar_isolado`) nos testes.

def _indices(forma, sel):
    g = np.stack(np.meshgrid(*[np.arange(n) for n in forma], indexing="ij"), 0).reshape(len(forma), -1)
    return g[:, sel(g)].tolist()


def faixa_contra_borda(nz: int = 18, passos: int = 20_000) -> dict:
    """Canal com força (D3Q27, FP64, x e y periódicos): paredes na borda do domínio × paredes
    feitas por `lbm.marcar_solido` (1 e 3 camadas de sólido). Os perfis têm de ser iguais: a
    parede da máscara fica no mesmo lugar que a da borda (meia célula para fora do nó)."""
    from otimiza.modulos.vento import lbm

    g = 1e-6

    def rodar(extra):
        forma = (4, 4, nz + 2 * extra)
        if extra == 0:
            def sel(q):
                return (q[2] == 0) | (q[2] == nz - 1)
        else:
            def sel(q):
                return q[2] == 0
        sim = Simulacao(forma, 1.0, lambda gr: [HalfwayBounceBackBC(indices=_indices(forma, sel))],
                        conjunto="D3Q27", colisao="BGK", precisao="FP64FP64", forca=(g, 0, 0))
        lbm.limpar_periodicos(sim, (0, 1))
        if extra:
            s = torch.zeros(forma, dtype=torch.bool, device="cuda")
            s[:, :, :extra] = True
            s[:, :, -extra:] = True
            lbm.marcar_solido(sim, s, sim.contornos[0], periodicos=(0, 1))
        sim.avancar(passos)
        u = sim.velocidade()[0, 1, 1, :].cpu().numpy()
        return (u[extra:-extra] if extra else u), sim.assinatura

    (a, sa), (b, sb), (c, sc) = rodar(0), rodar(1), rodar(3)
    return {"borda": a, "mascara1": b, "mascara3": c, "assinaturas": {sa, sb, sc}}


def tunel_vazio_estreito(passo: float = 2.0, altura: float = 20.0, terreno: str = "cidade",
                         ny: int = 8, colisao: str | None = None, re_h: float | None = None,
                         chao: str = "liso") -> dict:
    """Túnel vazio (x 20H, z 6H, y estreito: o escoamento não depende de y): velocidade média em
    x/H = 2, 5 e 10 nas alturas 1,5 m, 10 m e H, relativa ao perfil de entrada."""
    from otimiza.modulos.vento import dominio, tunel

    nx, nz = int(round(20 * altura / passo)), int(round(6 * altura / passo)) + 1   # + fantasma
    t = dominio.Tunel(passo, (0.0, 0.0, 0.0), (nx, ny, nz), torch.zeros((nx, ny, nz), dtype=torch.bool,
                      device="cuda"), altura, 0.0, terreno, "teste", 0.0, chao=chao)
    kw = {k: v for k, v in (("colisao", colisao), ("re_h", re_h)) if v is not None}
    try:
        r = tunel.simular(t, **kw)
    except FloatingPointError as e:
        return {"divergiu": str(e)}
    z = t.z().cpu().numpy()
    ux = r.u_media[0].mean(1).cpu().numpy()
    ent = t.perfil(t.z()).numpy()
    rel = {}
    for xh in (2, 5, 10):
        i = int(round(xh * altura / passo))
        rel[xh] = {zz: float(np.interp(zz, z, ux[i]) / np.interp(zz, z, ent) - 1) for zz in (1.5, 10.0, altura)}
    f = t.fluido
    return {"relativo": rel, "rho_medio": float(r.rho_media[f].mean()), "passos": r.passos,
            "segundos": r.segundos, "mlups": r.mlups, "max_u": float(r.velocidade_media[f].max())}


def perfis_no_mesmo_processo(passos: int = 3000) -> dict:
    """Dois túneis (formas, terrenos e escalas de perfil diferentes) no MESMO processo: mesma
    assinatura, e a entrada segue o perfil de cada um nó a nó (o perfil é dado, não parâmetro).
    Também conta as direções "faltando" nos nós da borda lateral (periódica) × do meio."""
    import warp as wp

    from otimiza.modulos.vento import dominio, lbm, tunel

    out = {}
    for nome, forma, terreno, escala in (("a", (48, 6, 24), "cidade", 1.0), ("b", (40, 8, 30), "campo", 0.5)):
        t = dominio.Tunel(1.0, (0.0, 0.0, 0.0), forma, torch.zeros(forma, dtype=torch.bool, device="cuda"),
                          8.0, 0.0, terreno, "teste", 0.0)
        sim = tunel.preparar(t)
        falta = wp.to_torch(sim.missing).sum(0)
        nx, ny, nz = forma
        out[nome + "_faltas"] = {"entrada": (int(falta[0, 0, 5]), int(falta[0, 2, 5])),
                                 "saida": (int(falta[nx - 1, 0, 5]), int(falta[nx - 1, 2, 5])),
                                 "topo": (int(falta[5, 0, nz - 1]), int(falta[5, 2, nz - 1]))}
        perfil = t.perfil(t.z()).to(torch.float32).cuda() * escala
        if escala != 1.0:   # reescreve só o dado da entrada: o kernel não muda
            lbm.impor_dado_contorno(sim, sim.contornos[0], perfil.view(1, 1, -1).expand(*forma))
        sim.avancar(passos)
        u = sim.velocidade()
        out[nome] = {"assinatura": sim.assinatura, "entrada": u[0, 0, ny // 2, 1:nz - 1].cpu().numpy(),
                     "perfil": perfil[1:nz - 1].cpu().numpy(), "x1": u[0, 1, :, 1:nz - 1].mean(0).cpu().numpy()}
    return out


def cubo_no_tunel(altura: float = 10.0, nivel: str = "rapido", direcao: float = 270.0) -> dict:
    """Cubo de lado H no túnel (vento de oeste = +x): roda sem NaN e mostra o que um prédio faz
    com o vento (zona de estagnação na frente, recirculação atrás)."""
    from otimiza.modulos.vento import dominio, tunel

    h = altura
    v = np.array([[x, y, z] for z in (0, h) for y in (-h / 2, h / 2) for x in (-h / 2, h / 2)], float)
    f = np.array([[0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4],
                  [2, 6, 3], [3, 6, 7], [0, 4, 2], [2, 4, 6], [1, 3, 5], [3, 7, 5]])
    t = dominio.montar_tunel(v, f, direcao, nivel)
    r = tunel.simular(t)
    x, y, z = (a.cpu().numpy() for a in (t.x(), t.y(), t.z()))
    j = int(np.argmin(np.abs(y)))
    k = int(np.argmin(np.abs(z - 0.25 * h)))
    i_atras = int(np.argmin(np.abs(x - 1.0 * h)))      # meia aresta atrás da face de sotavento
    i_frente = int(np.argmin(np.abs(x + 0.75 * h)))    # um quarto de aresta antes da face de barlavento
    u = r.u_media[0]
    return {"forma": t.forma, "passo": t.passo, "bloqueio": t.bloqueio, "solido": int(t.solido[:, :, 1:].sum()),
            "fantasma_sob_o_cubo": int(t.solido[:, :, 0].sum()),
            "finito": bool(torch.isfinite(r.velocidade_media).all()),
            "u_atras": float(u[i_atras, j, k]), "u_frente": float(u[i_frente, j, k]),
            "u_ref": t.u_ref, "u_livre": float(t.perfil(z[k])), "passos": r.passos, "mlups": r.mlups}


def deslizante_contra_simetria(m: int = 9, passos: int = 20_000) -> dict:
    """Canal com força (D3Q27, FP64, x e y periódicos): chão deslizante (camada fantasma) + teto sem
    deslizamento, com m nós de fluido, × canal sem deslizamento com 2m nós (cuja linha de simetria
    fica numa face de célula). A metade de cima do canal largo tem de ser igual ao canal com chão
    deslizante (prova a reflexão, diagonais incluídas)."""
    from otimiza.modulos.vento import lbm

    g = 1e-6

    def canal(nz, sel, fantasma):
        forma = (4, 4, nz)
        sim = Simulacao(forma, 1.0, lambda gr: [HalfwayBounceBackBC(indices=_indices(forma, sel))],
                        conjunto="D3Q27", colisao="BGK", precisao="FP64FP64", forca=(g, 0, 0))
        lbm.limpar_periodicos(sim, (0, 1))
        if fantasma:
            lbm.chao_deslizante(sim)
        sim.avancar(passos)
        return sim.velocidade()[0, 1, 1, :].cpu().numpy(), sim.assinatura

    largo, sa = canal(2 * m, lambda q: (q[2] == 0) | (q[2] == 2 * m - 1), False)
    meio, sb = canal(m + 1, lambda q: (q[2] == 0) | (q[2] == m), True)
    return {"largo_cima": largo[m:], "deslizante": meio[1:], "assinaturas": {sa, sb}}


def atrito_exato(fator: float = 0.3, fator_amostra: float = 0.1, amostra: int = 3,
                 filtro: float | None = 50.0) -> dict:
    """Uma chamada do atrito da lei log (`lbm.chao_rugoso`) à mão, sem o LBM andar, com a tensão
    tirada da camada `amostra`: ρ não muda; a quantidade de movimento horizontal da camada 1 cai
    exatamente ρ·fator_s·|U_s|·U_s (U_s da amostra); na coluna x = 1 a amostra é sólida e vale a
    própria camada 1 com `fator`; a camada da amostra fica intacta; x = 0 fica sem atrito."""
    import warp as wp
    from xlb.cell_type import BC_SOLID

    from otimiza.modulos.vento import lbm

    forma = (6, 5, 6)
    sim = Simulacao(forma, 1.0, lambda gr: [HalfwayBounceBackBC(indices=_indices(forma, lambda q: q[2] == 5))],
                    conjunto="D3Q27", colisao="BGK", precisao="FP32FP32")
    g = torch.Generator(device="cuda").manual_seed(1)
    u = 0.05 * torch.rand((3, *forma), device="cuda", generator=g) - 0.01
    lbm.iniciar_equilibrio(sim, u)
    f = wp.to_torch(sim.f0)
    f[:, :, :, 1] += 1e-3 * torch.rand(f[:, :, :, 1].shape, device="cuda", generator=g)
    wp.to_torch(sim.bc_mask)[0][1, :, amostra] = BC_SOLID
    c = torch.as_tensor(lbm._direcoes(sim), dtype=torch.float32, device="cuda")

    def momentos(k):
        fk = wp.to_torch(sim.f0)[:, :, :, k].float()
        return fk.sum(0).clone(), torch.einsum("qd,qxy->dxy", c, fk).clone()

    nos = torch.ones(forma[:2], dtype=torch.bool, device="cuda")
    nos[0] = False
    lbm.chao_rugoso(sim, fator, nos, amostra, fator_amostra, filtro)   # filtro começa na amostra atual
    rho0, m0 = momentos(1)
    rs, ms = momentos(amostra)
    sim.pos_passo[0](sim)
    rho1, m1 = momentos(1)
    _, ms1 = momentos(amostra)
    u1 = m0 / rho0
    us = ms / rs
    u1[2] = 0
    us[2] = 0
    us[:, 1] = u1[:, 1]
    fa = torch.full(forma[:2], fator_amostra, device="cuda")
    fa[1] = fator
    s_ = us / us.norm(dim=0)
    tau = torch.minimum(fa * us.norm(dim=0) ** 2, (u1 * s_).sum(0).clamp(min=0)) * nos
    esperado = m0 - rho0 * tau * s_
    return {"drho": float((rho1 - rho0).abs().max()), "dm": float((m1 - esperado).abs().max()),
            "queda": float((m0 - m1)[0].abs().max()), "amostra_mexeu": float((ms1 - ms).abs().max()),
            "cortes": int(sim.atrito["cortes"])}


def estatisticas_do_gerador(passos: int = 6000, intervalo: int = 10) -> dict:
    """Gerador de turbulência sozinho (sem LBM): variâncias, u'w', média, correlação no tempo (lag
    T) e em y (lag n) medidas × pedidas."""
    from otimiza.modulos.vento.entrada import Gerador

    ny, nz, t, n = 256, 48, 20, 4.0
    g = Gerador(ny, nz, (2.0, 1.5, 1.0), -1.0, t, n, n, 1.0, semente=3)
    amostras, anterior, corr_t = [], {}, []
    for k in range(passos):
        u = g.passo()
        if k % intervalo == 0:
            amostras.append(u.clone())
        if k % 200 == 0:
            anterior[k + t] = u[0].clone()
        if k in anterior:
            a = anterior.pop(k)
            corr_t.append(float((a * u[0]).mean() / (a.std() * u[0].std())))
    s = torch.stack(amostras)                     # (N, 3, ny, nz)
    uu = s[:, 0]
    corr_y = float((uu * torch.roll(uu, int(n), dims=1)).mean() / uu.var())
    return {"var": [float(s[:, i].var()) for i in range(3)], "uw": float((s[:, 0] * s[:, 2]).mean()),
            "media": [float(s[:, i].mean()) for i in range(3)],
            "var_chao": float(s[:, 0, :, 0].var()), "corr_t": sum(corr_t) / len(corr_t), "corr_y": corr_y}


def tunel_vazio_turbulento(passo: float = 1.0, altura: float = 20.0, terreno: str = "cidade",
                           largura: float = 8.0, passagens: float = 8.0, transiente: float = 2.0,
                           intervalo: int = 10, amostra: int | None = None) -> dict:
    """Túnel vazio com chão rugoso e turbulência sintética (20H × `largura`·H × 6H): média e Iu nas
    alturas 1,5 m, 10 m e H em x/H = 0,5 (logo depois da força), 2, 5 e 10; cada estatística também
    nas duas metades da janela de média (convergência)."""
    from otimiza.modulos.vento import dominio, entrada, tunel

    nx, ny = int(round(20 * altura / passo)), int(round(largura * altura / passo))
    nz = int(round(6 * altura / passo)) + 1
    t = dominio.Tunel(passo, (0.0, 0.0, 0.0), (nx, ny, nz), torch.zeros((nx, ny, nz), dtype=torch.bool,
                      device="cuda"), altura, 0.0, terreno, "teste", 0.0, chao="rugoso")
    sim = tunel.preparar(t, **({} if amostra is None else {"amostra": amostra}))
    estacoes = {xh: int(round(xh * altura / passo)) for xh in (0.5, 2, 5, 10)}
    ix = torch.tensor(list(estacoes.values()), device="cuda")
    n_trans = int(tunel.passagem(t) * transiente)
    n_media = int(tunel.passagem(t) * (passagens - transiente)) // intervalo
    t0 = time.perf_counter()
    sim.avancar(n_trans)
    if not torch.isfinite(sim.velocidade()).all():
        return {"divergiu": f"no transiente ({sim.passos} passos)"}
    sim.atrito["tau"].zero_()
    sim.atrito["cortes"].zero_()
    sim.atrito["passos"] = 0
    if "camadas" in sim.atrito:
        sim.atrito["camadas"].zero_()
    somas = [[torch.zeros((len(ix), nz), device="cuda", dtype=torch.float64) for _ in range(4)]
             for _ in range(2)]                 # por metade: Σu, Σu², Σw, Σuw (média em y)
    cont = [0, 0]
    max_u = 0.0
    for k in range(n_media):
        sim.avancar(intervalo)
        u = sim.velocidade()[:, ix].double()    # (3, est, ny, nz)
        h = 0 if k < n_media // 2 else 1
        for s, v in zip(somas[h], (u[0], u[0] ** 2, u[2], u[0] * u[2])):
            s += v.mean(1)
        cont[h] += 1
        if k % 200 == 0:
            v = sim.velocidade()
            v = v.norm(dim=0)[t.fluido]
            if not torch.isfinite(v).all():
                return {"divergiu": f"{sim.passos} passos"}
            max_u = max(max_u, float(v.max()))
    torch.cuda.synchronize()
    seg = time.perf_counter() - t0
    a = entrada.alvo(t)
    z = t.z().numpy()

    def stats(h):
        su, su2, sw, suw = (x / cont[h] for x in somas[h])
        return su, (su2 - su * su).clamp(min=0).sqrt(), su * 0 + suw - su * sw

    metades = [stats(0), stats(1)]
    soma_tot = [sum(x) for x in zip(*somas)]
    n = cont[0] + cont[1]
    su, su2, sw, suw = (x / n for x in soma_tot)
    media, sigma, uw = su, (su2 - su * su).clamp(min=0).sqrt(), suw - su * sw
    U = a["U"].double().cpu().numpy()
    out = {}
    for e, (xh, _) in enumerate(estacoes.items()):
        d = {}
        for zz in (1.5, 10.0, altura):
            def em(v):
                return float(np.interp(zz, z, v[e].cpu().numpy()))
            u_alvo = float(np.interp(zz, z, U))
            d[zz] = {"rel": em(media) / u_alvo - 1,
                     "rel_metades": [em(m[0]) / u_alvo - 1 for m in metades],
                     "iu": em(sigma) / u_alvo, "iu_alvo": entrada.SIGMAS[0] * a["u_estrela"] / u_alvo,
                     "iu_metades": [em(m[1]) / u_alvo for m in metades],
                     "uw_rel": em(uw) / a["uw"]}
        out[xh] = d
    ar = slice(1, nz - 1)
    perfis = {xh: (media[e, ar].cpu().numpy() / U[ar]).tolist() for e, xh in enumerate(estacoes)}
    vazao = {xh: float(media[e, ar].sum().cpu()) / float(U[ar].sum()) for e, xh in enumerate(estacoes)}
    faixa = slice(int(round(4 * altura / passo)), int(round(6 * altura / passo)))
    tau = float(sim.atrito["tau"][faixa].mean()) / max(sim.atrito["passos"], 1)
    camadas = (sim.atrito["camadas"] / max(sim.atrito["passos"], 1) / a["u_estrela"] ** 2).tolist()         if "camadas" in sim.atrito else []
    return {"tau_rel": tau / a["u_estrela"] ** 2, "camadas_rel": camadas,
            "cortes": int(sim.atrito["cortes"]) / max(sim.atrito["passos"], 1) / sim.atrito["nos"],
            "estacoes": out, "perfis": perfis, "z": z[ar].tolist(), "vazao": vazao,
            "max_u": max_u, "rho_medio": float(sim.densidade()[t.fluido].mean()),
            "passos": sim.passos, "segundos": seg, "mlups": t.celulas * sim.passos / seg / 1e6,
            "forma": t.forma}


def forca_da_entrada(chamadas: int = 50) -> dict:
    """Gancho da turbulência (`entrada.instalar`) aplicado à mão, sem o LBM andar: ρ não muda e a
    quantidade de movimento do plano muda exatamente ρ·U(z)·u'(t) por chamada, só no ar comum
    (zero na fantasma, no topo e fora do plano)."""
    import warp as wp

    from otimiza.modulos.vento import dominio, entrada, lbm

    forma = (6, 32, 24)
    t = dominio.Tunel(1.0, (0.0, 0.0, 0.0), forma, torch.zeros(forma, dtype=torch.bool, device="cuda"),
                      4.0, 0.0, "cidade", "teste", 0.0, chao="rugoso")
    sim = Simulacao(forma, 1.0, None, conjunto="D3Q27", colisao="BGK", precisao="FP32FP32")
    lbm.iniciar_equilibrio(sim, torch.zeros((3, *forma), device="cuda"))
    g = entrada.instalar(sim, t)
    pedidos = []
    passo_original = g.passo

    def registrar():
        u = passo_original()
        pedidos.append(u.clone())
        return u

    g.passo = registrar
    c = torch.as_tensor(lbm._direcoes(sim), dtype=torch.float32, device="cuda")

    def momentos():
        f = wp.to_torch(sim.f0).float()
        return f.sum(0).clone(), torch.einsum("qd,q...->d...", c, f).clone()

    rho0, m0 = momentos()
    for _ in range(chamadas):
        sim.pos_passo[0](sim)
    rho1, m1 = momentos()
    U = entrada.alvo(t)["U"].cuda().view(1, -1)
    esperado = torch.zeros_like(m0)
    esperado[:, entrada.X_PLANO] = sum(pedidos) * U * rho0[entrada.X_PLANO]
    return {"drho": float((rho1 - rho0).abs().max()), "dm": float((m1 - m0 - esperado).abs().max()),
            "escala": float(esperado.abs().max()),
            "fantasma_topo": float((m1 - m0)[:, :, :, [0, -1]].abs().max())}


def atrito_distribuido_exato(fator_amostra: float = 0.1, fator_chao: float = 0.3) -> dict:
    """Uma chamada do atrito distribuído (`lbm.chao_rugoso_distribuido`, 3 camadas, amostra na 4ª)
    à mão: ρ igual em toda camada; cada camada k perde exatamente ρ·min(c·|U_k|, 1)·U_k com
    c = u*²/Σ|U_k|²; a camada da amostra e as colunas fora do ar ficam intactas. Colunas: x = 0 fora
    do ar; x = 1 com a amostra fora do ar (u*² da 1ª camada); x = 2 sem a 2ª camada."""
    import warp as wp

    from otimiza.modulos.vento import lbm

    forma = (6, 5, 7)
    sim = Simulacao(forma, 1.0, lambda gr: [HalfwayBounceBackBC(indices=_indices(forma, lambda q: q[2] == 6))],
                    conjunto="D3Q27", colisao="BGK", precisao="FP32FP32")
    g = torch.Generator(device="cuda").manual_seed(2)
    u = 0.05 * torch.rand((3, *forma), device="cuda", generator=g) - 0.01
    lbm.iniciar_equilibrio(sim, u)
    f = wp.to_torch(sim.f0)
    f[:, :, :, 1:4] += 1e-3 * torch.rand(f[:, :, :, 1:4].shape, device="cuda", generator=g)
    ar = torch.ones((4, *forma[:2]), dtype=torch.bool, device="cuda")
    ar[:, 0] = False
    ar[3, 1] = False
    ar[1, 2] = False
    c = torch.as_tensor(lbm._direcoes(sim), dtype=torch.float32, device="cuda")

    def momentos():
        fk = wp.to_torch(sim.f0).float()
        return fk.sum(0).clone(), torch.einsum("qd,qxyz->dxyz", c, fk).clone()

    lbm.chao_rugoso_distribuido(sim, ar, fator_amostra, 50.0, fator_chao)
    rho0, m0 = momentos()
    sim.pos_passo[0](sim)
    rho1, m1 = momentos()
    uh = m0 / rho0
    uh[2] = 0
    us2 = uh[:, :, :, 4].square().sum(0)
    u1 = uh[:, :, :, 1].norm(dim=0)
    valido = ar[3] & ar[0]
    ue2 = torch.where(valido, fator_amostra * us2, fator_chao * u1 * u1)
    soma = sum(ar[k].float() * uh[:, :, :, k + 1].square().sum(0) for k in range(3))
    coef = ue2 / soma.clamp(min=1e-20)
    esperado = m0.clone()
    for k in range(3):
        uk = uh[:, :, :, k + 1]
        ck = (coef * uk.norm(dim=0)).clamp(max=1.0) * ar[k]
        esperado[:, :, :, k + 1] -= rho0[:, :, k + 1] * ck * uk
    removido = (m0 - m1)[0, :, :, 1:4].sum(-1)
    return {"drho": float((rho1 - rho0).abs().max()), "dm": float((m1 - esperado).abs().max()),
            "queda": float(removido.abs().max()), "cortes": int(sim.atrito["cortes"]),
            "fora": float((m1 - m0)[:, 0].abs().max()), "amostra": float((m1 - m0)[:, :, :, 4:].abs().max()),
            "coluna_total": float(((m0 - m1)[:2, 3:, :, 1:4].norm(dim=0).sum(-1)
                                   / (rho0[3:, :, 1:4].mean(-1) * ue2[3:])).mean())}


def aij_caso_a(etapa: str = "vazio", passagens: float = 8.0, transiente: float = 2.0, ganho: float = 1.0,
               intervalo: int = 10) -> dict:
    """AIJ caso A no túnel (regras em docs/decisoes/5-vento-ia.md): chão deslizante + turbulência
    sintética com a entrada medida, nível padrão, b = 10 m. `etapa`: "vazio" (mesmo domínio sem o
    prédio; perfil e σu no lugar do prédio × aba Inflow) ou "predio" (campo médio nos 186 pontos).
    Velocidades ÷ U_H (a da entrada em z = 2b). Cada resultado também nas duas metades da janela."""
    from otimiza.modulos.vento import aij, dominio, tunel

    b = aij.B_PADRAO
    v, f = aij.predio(b)
    t = dominio.montar_tunel(v, f, 270.0, "padrao", terreno="campo")
    d = aij.entrada_medida(b)
    d["ganho"] = ganho
    t.entrada_dados = d
    t.turbulenta = True
    if etapa == "vazio":
        t.solido = torch.zeros_like(t.solido)
    pts = aij.pontos()
    xyz = {k: np.stack([p["x_b"] * b, p["y_b"] * b, p["z_b"] * b], 1) for k, p in pts.items()}
    if etapa == "predio":
        for k, x in xyz.items():
            espelho = x * np.array([1, -1, 1])
            if not (aij.em_ar(t, x).all() and aij.em_ar(t, espelho).all()):
                raise ValueError(f"pontos do AIJ ({k}) fora do ar")
    sim = tunel.preparar(t)
    u_h = float(t.perfil(2 * b))
    ix = int(round((0.0 - t.origem[0]) / t.passo - 0.5))          # coluna no centro do prédio
    n_trans = int(tunel.passagem(t) * transiente)
    n_media = int(tunel.passagem(t) * (passagens - transiente)) // intervalo
    t0 = time.perf_counter()
    sim.avancar(n_trans)
    if not torch.isfinite(sim.velocidade()).all():
        return {"divergiu": f"no transiente ({sim.passos} passos)"}
    nz = t.forma[2]
    if etapa == "vazio":
        somas = [[torch.zeros(nz, device="cuda", dtype=torch.float64) for _ in range(2)] for _ in range(2)]
    else:
        somas = [torch.zeros((3, *t.forma), device="cuda") for _ in range(2)]
    cont = [0, 0]
    max_u = 0.0
    for k in range(n_media):
        sim.avancar(intervalo)
        h = 0 if k < n_media // 2 else 1
        u = sim.velocidade()
        if etapa == "vazio":
            ux = u[0, ix].double()                                   # (ny, nz)
            somas[h][0] += ux.mean(0)
            somas[h][1] += (ux * ux).mean(0)
        else:
            somas[h] += u
        cont[h] += 1
        if k % 200 == 0:
            m = u.norm(dim=0)[t.fluido]
            if not torch.isfinite(m).all():
                return {"divergiu": f"{sim.passos} passos"}
            max_u = max(max_u, float(m.max()))
    torch.cuda.synchronize()
    seg = time.perf_counter() - t0
    info = {"forma": t.forma, "passos": sim.passos, "segundos": seg, "mlups": t.celulas * sim.passos / seg / 1e6,
            "max_u": max_u, "u_h": u_h, "rho_medio": float(sim.densidade()[t.fluido].mean())}
    if etapa == "vazio":
        z = t.z().numpy()
        tab = aij._ler("caso_a_entrada.csv")
        out = {}
        for nome, (a, c) in (("total", (sum(s[0] for s in somas) / sum(cont), sum(s[1] for s in somas) / sum(cont))),
                             ("metade1", (somas[0][0] / cont[0], somas[0][1] / cont[0])),
                             ("metade2", (somas[1][0] / cont[1], somas[1][1] / cont[1]))):
            um = a.cpu().numpy()
            su = np.sqrt(np.maximum(c.cpu().numpy() - um * um, 0))
            out[nome] = {"U": np.interp(tab["z_b"] * b, z, um) / u_h,
                         "su": np.interp(tab["z_b"] * b, z, su) / u_h}
        return {**info, "z_b": tab["z_b"], "U_ref": tab["U"] / aij.U_H_TUNEL,
                "su_ref": tab["su"] / aij.U_H_TUNEL, **out}
    medias = {"total": (somas[0] + somas[1]) / sum(cont), "metade1": somas[0] / cont[0],
              "metade2": somas[1] / cont[1]}
    res = {}
    for k, x in xyz.items():
        espelho = x * np.array([1, -1, 1])
        r = {}
        for nome, campo in medias.items():
            a = aij.interpolar(campo, t, x)
            e = aij.interpolar(campo, t, espelho)
            e[1] *= -1
            r[nome] = 0.5 * (a + e) / u_h                              # (3, N): U, V, W ÷ U_H
        p = pts[k]
        r["ref"] = np.stack([p["U"], p["V"], p["W"]]) / aij.U_H_TUNEL
        r["xyz_b"] = np.stack([p["x_b"], p["y_b"], p["z_b"]])
        res[k] = r
    return {**info, "pontos": res}
