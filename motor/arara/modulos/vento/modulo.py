"""Módulo vento (5a3; regras em docs/decisoes/5-vento-ia.md): K a 1,5 m por setor da rosa dos ventos no
núcleo LBM (`tunel_warp.k_pedestre`), vezes o vento horário do EPW levado ao terreno do local, dá a
velocidade de pedestre e as classes de Lawson. A mesma simulação dá o Cp das janelas, o ΔCp entre
barlavento e sotavento e a ventilação cruzada pelo orifício (BS 5925). Uma simulação por variante e setor
(sem lote na GPU: cada túnel tem a sua grade). Opções em `cena.opcoes["vento"]`: terreno, setores,
fracao_operavel."""
from __future__ import annotations

import math

import numpy as np
import torch

from arara.modulos.vento import dominio, lawson, rosa, visual, voxel
from arara.modulos.vento.tunel_warp import Z_PEDESTRE, simular_media
from arara.nucleo.cena import CODIGO
from arara.nucleo.geometria import normais_e_areas
from arara.nucleo.cache import impressao
from arara.nucleo.contrato import Campo, CampoInfo, Metrica, Modulo, registrar

PASSAGENS = {"rapido": (2.0, 1.0), "padrao": (3.0, 2.0), "validacao": (3.0, 2.0)}   # (média, transiente)
# simulação só da visualização: 8 passagens de média em todo nível (escolha do usuário, 2026-12-09). Com 2, as
# setas do rápido ainda desviavam ~4° por ruído de amostra; com 8, ≤ 1,2°. O corte deixa de ser igual ao K.
PASSAGENS_VISUAL = {n: (max(8.0, m), tr) for n, (m, tr) in PASSAGENS.items()}
_PROJETO = ("fachada", "vidro", "cobertura")
CD = 0.6                       # coeficiente de descarga das aberturas
FRACAO_OPERAVEL = 0.5          # fração do vidro que abre (padrão)
_LADO = 0.1                    # |n·(contra o vento)| mínimo para a face contar como barlavento/sotavento
_CP = {"delta_cp", "ventilacao_cruzada"}


def _envoltoria(v) -> tuple[np.ndarray, np.ndarray]:
    m = voxel.faces_envoltoria(v.rotulos)
    return v.vertices.detach().cpu().double().numpy(), v.faces[m].cpu().numpy()


def _simular(t: dominio.Tunel, nivel: str) -> dict:
    """{"K": (nx, ny), "rho": (nx, ny, nz)} médios no túnel `t` (ponto de troca nos testes)."""
    total, trans = PASSAGENS[nivel]
    r = simular_media(t, passagens=total + trans, transiente=trans)
    return {k: v.cpu().numpy() for k, v in r.items()}


def _vidros(v):
    """Centroides (G, 3), normais para fora (G, 3) e áreas (G,) das faces de vidro (mundo, m)."""
    m = v.rotulos == CODIGO["vidro"]
    vert = v.vertices.detach().cpu().double()
    f = v.faces[m].cpu()
    if not f.numel():
        z = np.zeros((0, 3))
        return z, z, np.zeros(0)
    n, a = normais_e_areas(vert, f)
    return vert[f].mean(1).numpy(), n.numpy(), a.numpy()


def _celula(t: dominio.Tunel, p: np.ndarray) -> np.ndarray:
    """(N, 3) índice inteiro da célula de cada ponto do mundo (girado para o túnel)."""
    g = dominio.girar(p, t.direcao)
    f = np.stack([(g[:, 0] - t.origem[0]) / t.passo - 0.5, (g[:, 1] - t.origem[1]) / t.passo - 0.5,
                  (g[:, 2] - t.origem[2]) / t.passo + 0.5], 1)
    return np.clip(np.rint(f).astype(int), 0, np.array(t.forma) - 1)


def cp_vidros(t: dominio.Tunel, rho: np.ndarray, centros, normais) -> np.ndarray:
    """(G,) Cp no ar junto a cada vidro: (ρ̄ − ρ_ref)/3 ÷ ½U_H²; ρ_ref a 3H antes da face de barlavento,
    no eixo, na altura H."""
    sol = t.solido.cpu().numpy()
    cols = np.nonzero(sol.any(2))
    i_ref = max(1, int(cols[0].min() - round(3 * t.altura / t.passo)))
    j_ref = int(round(cols[1].mean()))
    k_ref = min(t.forma[2] - 2, int(round(t.altura / t.passo + 0.5)))
    rho_ref = float(rho[i_ref, j_ref, k_ref])
    u_h = float(t.perfil(t.altura))
    cp = np.zeros(len(centros))
    for g in range(len(centros)):
        for passo in np.arange(0.75, 3.01, 0.5):
            c = _celula(t, (centros[g] + normais[g] * passo * t.passo)[None])[0]
            if not sol[c[0], c[1], c[2]]:
                break
        cp[g] = (float(rho[c[0], c[1], c[2]]) - rho_ref) / 3.0 / (0.5 * u_h * u_h)
    return cp


def _lados(normais: np.ndarray, direcao: float) -> tuple[np.ndarray, np.ndarray]:
    """Máscaras (G,) dos vidros a barlavento e a sotavento do vento que vem de `direcao`."""
    r = math.radians(direcao)
    contra = normais[:, 0] * math.sin(r) + normais[:, 1] * math.cos(r)   # componente para a origem do vento
    return contra > _LADO, contra < -_LADO


def _dcp(cp: np.ndarray, areas: np.ndarray, bar: np.ndarray, sot: np.ndarray) -> float:
    if not (bar.any() and sot.any()):
        return 0.0
    return float((cp[bar] * areas[bar]).sum() / areas[bar].sum() - (cp[sot] * areas[sot]).sum() / areas[sot].sum())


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


def por_setor(v, rs: rosa.Rosa, nivel: str, terreno: str, fracao: float = FRACAO_OPERAVEL) -> dict:
    """Por setor da variante `v`: K (S, P) nos pontos de pedestre válidos (`pontos` (P, 3), grade de lado
    `passo`), Cp de cada vidro (S, G), ΔCp (S,) e área efetiva das aberturas em série A_ef (S,)."""
    vert, faces = _envoltoria(v)
    centros, normais, areas = _vidros(v)
    tuneis, campos = [], []
    S = len(rs.centros)
    dcp = np.zeros(S)
    aef = np.zeros(S)
    cp = np.zeros((S, len(areas)))
    for s, d in enumerate(rs.centros.tolist()):
        t = dominio.montar_tunel(vert, faces, d, nivel, terreno=terreno)
        tuneis.append(t)
        bar, sot = _lados(normais, d)
        ab, as_ = fracao * areas[bar].sum(), fracao * areas[sot].sum()
        aef[s] = (1.0 / ab ** 2 + 1.0 / as_ ** 2) ** -0.5 if ab > 0 and as_ > 0 else 0.0
        if float(rs.frequencia[s]) > 0:
            r = _simular(t, nivel)
            campos.append(r["K"])
            if r.get("rho") is not None and len(areas):
                cp[s] = cp_vidros(t, r["rho"], centros, normais)
                dcp[s] = _dcp(cp[s], areas, bar, sot)
        else:
            campos.append(None)
    pontos = _pontos(v, tuneis[0].passo)
    fs = [_no_tunel(t, pontos) for t in tuneis]
    ok = ~np.any([_perto_de_solido(t, f) for t, f in zip(tuneis, fs)], axis=0)
    K = np.zeros((S, int(ok.sum())))
    for s, (c, f) in enumerate(zip(campos, fs)):
        if c is not None:
            K[s] = _bilinear(c, f[ok])
    return {"K": torch.as_tensor(K, dtype=torch.float64), "dcp": torch.as_tensor(dcp), "aef": torch.as_tensor(aef),
            "cp": torch.as_tensor(cp), "pontos": torch.as_tensor(pontos[ok]), "passo": tuneis[0].passo,
            "altura": tuneis[0].altura, "K_campos": campos, "tuneis": tuneis}


def _quadrados(pontos: torch.Tensor, passo: float) -> torch.Tensor:
    """(2P, 3, 3) dois triângulos por ponto: quadrado de lado `passo` no chão (+ 0,1 m)."""
    h = passo / 2
    x, y = pontos[:, 0], pontos[:, 1]
    z = pontos[:, 2] - Z_PEDESTRE + 0.1
    c = [torch.stack([x + dx, y + dy, z], 1) for dx, dy in ((-h, -h), (h, -h), (h, h), (-h, h))]
    t1 = torch.stack([c[0], c[1], c[2]], 1)
    t2 = torch.stack([c[0], c[2], c[3]], 1)
    return torch.stack([t1, t2], 1).reshape(-1, 3, 3)


def ventilacao(dcp: torch.Tensor, aef: torch.Tensor, setor: torch.Tensor, u_h: torch.Tensor,
               volume: float, ocupado: torch.Tensor) -> float:
    """Trocas/h médias nas horas ocupadas: Q = C_d·A_ef·U_H·√max(ΔCp, 0) do setor de cada hora."""
    s = setor.clamp(min=0)
    ativo = (setor >= 0).double()
    q = CD * aef[s] * u_h * torch.sqrt(dcp[s].clamp(min=0)) * ativo
    occ = ocupado.bool()
    return float((q[occ] * 3600.0 / volume).mean()) if occ.any() and volume > 0 else 0.0


class Vento(Modulo):
    nome = "vento"
    depende_de = ()
    metricas = {
        "velocidade_pedestre": Metrica("m/s", "min", "velocidade média anual a 1,5 m em volta do projeto"),
        "razao_velocidade": Metrica("–", "min", "K médio a 1,5 m, ponderado pela frequência das direções"),
        "lawson_sentar": Metrica("%", "max", "% da área com P(v > 4 m/s) < 5% (LDDC de Lawson)"),
        "lawson_desconforto": Metrica("%", "min", "% da área com P(v > 10 m/s) ≥ 5%"),
        "lawson_inseguro": Metrica("%", "min", "% da área com P(v > 15 m/s) > 0,025%"),
        "lddc_classe": Metrica("1–5", "min", "classe LDDC/City Lawson média (1 = A sentar sempre … 5 = E desconfortável)"),
        "lddc_desconforto": Metrica("%", "min", "% da área na classe E do LDDC (v > 8 m/s em mais de 5% das horas)"),
        "lddc_inseguro": Metrica("%", "min", "% da área com P(v > 15 m/s) > 0,022% (segurança do City Lawson)"),
        "nen8100_classe": Metrica("1–5", "min", "classe NEN 8100 média (1 = A … 5 = E; horas com v > 5 m/s)"),
        "nen8100_passeio_bom": Metrica("%", "max", "% da área com passeio bom na NEN 8100 (classes A e B)"),
        "nen8100_risco": Metrica("%", "min", "% da área com P(v > 15 m/s) ≥ 0,05% (risco limitado ou pior)"),
        "nen8100_perigoso": Metrica("%", "min", "% da área com P(v > 15 m/s) ≥ 0,3% (perigoso na NEN 8100)"),
        "delta_cp": Metrica("–", "max", "Cp médio das janelas a barlavento − a sotavento (média da rosa)"),
        "ventilacao_cruzada": Metrica("trocas/h", "max", "orifício Q = C_d·A_ef·U_H·√ΔCp, horas ocupadas"),
    }

    campos_info = {
        "velocidade_pedestre": CampoInfo("m/s", "velocidade média anual a 1,5 m (desenhada no chão + 0,1 m)"),
        "razao_velocidade": CampoInfo("–", "K a 1,5 m, ponderado pela frequência das direções"),
        "lawson_sentar": CampoInfo("%", "100 onde P(v > 4 m/s) < 5% (LDDC de Lawson)"),
        "lawson_desconforto": CampoInfo("%", "100 onde P(v > 10 m/s) ≥ 5%"),
        "lawson_inseguro": CampoInfo("%", "100 onde P(v > 15 m/s) > 0,025%"),
        "lddc_classe": CampoInfo("1–5", "classe LDDC/City Lawson: 1 = A sentar sempre, 2 = B sentar às vezes, "
                                 "3 = C em pé, 4 = D caminhar, 5 = E desconfortável"),
        "lddc_desconforto": CampoInfo("%", "100 na classe E do LDDC"),
        "lddc_inseguro": CampoInfo("%", "100 onde P(v > 15 m/s) > 0,022%"),
        "nen8100_classe": CampoInfo("1–5", "classe NEN 8100: 1 = A … 5 = E (horas com v > 5 m/s)"),
        "nen8100_passeio_bom": CampoInfo("%", "100 onde o passeio é bom (classes A e B)"),
        "nen8100_risco": CampoInfo("%", "100 onde P(v > 15 m/s) ≥ 0,05%"),
        "nen8100_perigoso": CampoInfo("%", "100 onde P(v > 15 m/s) ≥ 0,3%"),
        "cp": CampoInfo("–", "Cp de cada vidro, média dos setores pesada pela frequência"),
        # 5a6: visualização de UMA direção (vento.visual_direcao; padrão: a mais frequente), m/s com o vento
        # local médio do setor; simulação própria, só quando pedidos
        "setas": CampoInfo("m/s", "setas a 1,5 m no sentido do vento médio (desenhadas no chão + 0,15 m)"),
        "linhas_corrente": CampoInfo("m/s", "linhas de corrente do vento médio, tubos coloridos por |u|"),
        "corte_horizontal": CampoInfo("m/s", "corte horizontal na altura vento.corte_z (padrão 1,5 m)"),
        "corte_vertical": CampoInfo("m/s", "corte vertical no sentido do vento, pelo centro do projeto"),
    }

    def _setup(self, cena, nivel):
        from arara.modulos.termico import rc

        op = cena.opcoes.get("vento", {}) or {}
        terreno = op.get("terreno", "cidade")
        fracao = float(op.get("fracao_operavel", FRACAO_OPERAVEL))
        rs = rosa.rosa(cena.clima, rosa.setores(op, nivel))
        v10 = rc.vento_local(rs.v10, torch.tensor([10.0], dtype=torch.float64), terreno)[0]
        return terreno, fracao, rs, v10

    @staticmethod
    def _por_setor(cache, v, rs, nivel, terreno, fracao):
        chave = ("vento_setor", impressao(v.vertices, v.faces, v.rotulos, rs.centros, rs.frequencia > 0),
                 nivel, terreno, fracao)
        return cache.obter(chave, lambda: por_setor(v, rs, nivel, terreno, fracao))

    def vento_pessoas(self, cena, cache, nivel, pts, var):
        """5a4 (UTCI local): (rosa, K (S, P) no (x, y) de cada ponto, V₁₀,local (H,)). K bilinear no campo de
        1,5 m de cada setor, com a mesma simulação e o mesmo cache das métricas; fora do túnel, o da borda."""
        terreno, fracao, rs, v10 = self._setup(cena, nivel)
        p = torch.as_tensor(pts).detach().cpu().double().numpy()
        var = torch.as_tensor(var).cpu().numpy()
        K = np.zeros((len(rs.centros), len(p)))
        for iv, v in enumerate(cena.variantes):
            sel = var == iv
            if not sel.any():
                continue
            ps = self._por_setor(cache, v, rs, nivel, terreno, fracao)
            for s, (c, t) in enumerate(zip(ps["K_campos"], ps["tuneis"])):
                if c is not None:
                    K[s, sel] = _bilinear(c, _no_tunel(t, p[sel]))
        return rs, torch.as_tensor(K), v10

    @staticmethod
    def _visual(cache, v, direcao, nivel, terreno):
        """Simulação só da visualização (5a6): campo médio 3D e último instante, numa direção."""
        def rodar():
            vert, faces = _envoltoria(v)
            t = dominio.montar_tunel(vert, faces, direcao, nivel, terreno=terreno)
            total, trans = PASSAGENS_VISUAL[nivel]
            r = simular_media(t, passagens=total + trans, transiente=trans, campo3d=True)
            return {"t": t, "u": r["u"].cpu().numpy(), "u_inst": r["u_inst"].cpu().numpy()}
        chave = ("vento_visual", impressao(v.vertices, v.faces, v.rotulos), float(direcao), nivel, terreno)
        return cache.obter(chave, rodar)

    def avaliar(self, cena, cache, metricas: set[str], nivel: str = "padrao") -> dict[str, torch.Tensor]:
        from arara.modulos.termico import rc
        from arara.modulos.termico.zona import geometria_rc

        terreno, fracao, rs, v10 = self._setup(cena, nivel)
        com_cp = bool(metricas & _CP)
        if com_cp:
            volumes = geometria_rc(cena)["volume"].double().cpu()
            ocupado = rc.ocupacao(rc.Programa())
        res = {m: [] for m in metricas}
        for iv, v in enumerate(cena.variantes):
            ps = self._por_setor(cache, v, rs, nivel, terreno, fracao)
            r = lawson.metricas(ps["K"], rs.setor, v10)
            if com_cp:
                freq = rs.frequencia
                r["delta_cp"] = float((freq * ps["dcp"]).sum() / freq.sum().clamp(min=1e-30))
                u_h = rc.vento_local(rs.v10, torch.tensor([ps["altura"]], dtype=torch.float64), terreno)[0]
                r["ventilacao_cruzada"] = ventilacao(ps["dcp"], ps["aef"], rs.setor, u_h,
                                                     float(volumes[iv]), ocupado)
            for m in metricas:
                res[m].append(r[m])
        return {m: torch.tensor(x, dtype=torch.float64, device=cena.device) for m, x in res.items()}

    def campos(self, cena, cache, nomes: set[str], nivel: str = "padrao") -> dict[str, Campo]:
        """Pedestre: um quadrado (2 triângulos) por ponto, no chão + 0,1 m; `cp`: os triângulos de vidro."""
        terreno, fracao, rs, v10 = self._setup(cena, nivel)
        partes = {n: ([], [], [], [], []) for n in nomes}   # triângulos, valores, áreas, variante, rótulos
        visuais = nomes & set(visual.NOMES)
        ped = nomes - {"cp"} - visuais
        if visuais:
            op = cena.opcoes.get("vento", {}) or {}
            s = visual.setor(rs, op)
            no_setor = rs.setor == s
            escala = float(v10[no_setor].mean() if bool(no_setor.any()) else v10.mean())
        for iv, v in enumerate(cena.variantes):
            for nome in sorted(visuais):
                sim = self._visual(cache, v, float(rs.centros[s]), nivel, terreno)
                tri, val = visual.campo(nome, sim["t"], sim, v, z_corte=float(op.get("corte_z", Z_PEDESTRE)),
                                        instantaneo=bool(op.get("instantaneo", False)),
                                        espessura=op.get("linhas_espessura"))
                tri = torch.as_tensor(tri, dtype=torch.float64)
                n = tri.shape[0]
                area = 0.5 * torch.linalg.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]).norm(dim=1)
                for lst, x in zip(partes[nome], (tri, torch.as_tensor(val, dtype=torch.float64) * escala, area,
                                                 torch.full((n,), iv), torch.full((n,), CODIGO["entorno"]))):
                    lst.append(x)
            if not (ped or "cp" in nomes):
                continue
            ps = self._por_setor(cache, v, rs, nivel, terreno, fracao)
            if ped:
                val = lawson.pontos(ps["K"], rs.setor, v10)
                tri = _quadrados(ps["pontos"], ps["passo"])
                n = tri.shape[0]
                for nome in ped:
                    for lst, x in zip(partes[nome], (tri, val[nome].repeat_interleave(2),
                                                     torch.full((n,), ps["passo"] ** 2 / 2, dtype=torch.float64),
                                                     torch.full((n,), iv), torch.full((n,), CODIGO["entorno"]))):
                        lst.append(x)
            if "cp" in nomes:
                m = v.rotulos == CODIGO["vidro"]
                vert = v.vertices.detach().cpu().double()
                f = v.faces[m].cpu()
                _, a = normais_e_areas(vert, f)
                freq = rs.frequencia.double()
                cp = (freq[:, None] * ps["cp"]).sum(0) / freq.sum().clamp(min=1e-30)
                n = f.shape[0]
                for lst, x in zip(partes["cp"], (vert[f], cp, a.double(), torch.full((n,), iv),
                                                 torch.full((n,), CODIGO["vidro"]))):
                    lst.append(x)
        r = {}
        for nome, (tri, val, area, var, rot) in partes.items():
            if not tri:
                z = torch.zeros(0, dtype=torch.float64)
                r[nome] = Campo(self.campos_info[nome].unidade, torch.zeros(0, 3, 3, dtype=torch.float64),
                                z, z, z.long(), z.long())
                continue
            r[nome] = Campo(self.campos_info[nome].unidade, torch.cat(tri).double(), torch.cat(val).double(),
                            torch.cat(area).double(), torch.cat(var).long(), torch.cat(rot).long())
        return r


VENTO = registrar(Vento())
