"""Módulo vistas (etapa 6b, função do Jifto "Views"): quanto se vê do céu, de fora e de alvos escolhidos.

Definições do Ladybug (LB View Percent, ladybug.viewsphere), com os raios na GPU:
- ceu_visivel (SkyView): fator de visão do céu em %, o céu ponderado pelo cosseno com a normal da
  superfície (plano aberto 100%, parede vertical sem obstrução 50%). Campo no entorno, cobertura e
  fachadas; métrica = média no entorno (abertura das ruas e pátios para o céu).
- exposicao_ceu (SkyExposure): % do ângulo sólido do céu visto, sem peso (o céu inteiro = 100%, qualquer
  que seja a superfície). Campo.
- vista_externa: % da faixa horizontal de ±30° (LB Horizontal30DegreeOffset, o limite da visão periférica)
  que, dos olhos (1,2 m sobre o piso), sai do prédio pelos vidros sem bater em nada até `distancia`
  (padrão: sem limite, como o Ladybug). Os vidros contam como transparentes e o chão do entorno não bloqueia
  (é paisagem); paredes, pisos, coberturas e o contexto bloqueiam. Métrica = média no piso; campo no piso (desenhado a 0,8 m, como a luz natural).
- alvo_visivel: % dos alvos (`cena.opcoes["vistas"]["alvos"]`, lista de pontos [x, y, z] em metros) vistos de
  cada sensor sem obstrução (LB "Visibility Percent"; a linha de visada do Jifto). Os vidros contam como
  transparentes. Métricas: média no entorno, a 1,5 m (alvo_visivel_entorno), e nos olhos dentro do prédio
  (alvo_visivel_interno). Sem alvos, NaN.

Direções: os patches do céu de Tregenza (rápido e padrão, 145) ou Reinhart (validação, 577), as mesmas
quantidades do Ladybug com resolução 1 e 2; a faixa de ±30° com azimute a cada 5° (2,5° na validação) e
elevação a cada 7,5° (3,75°), cada direção com o seu ângulo sólido (cos da elevação).
"""
from __future__ import annotations

import torch

from arara.modulos.sol_luz.motor_a import ceu_visivel as svf
from arara.nucleo.ceu import criar_ceu
from arara.nucleo.cena import CODIGO, CenaLote, media_por_variante
from arara.nucleo.contrato import Campo, CampoInfo, Metrica, Modulo, registrar
from arara.nucleo.geometria import sensores_de_malha, triangulos_de_sensores
from arara.nucleo.raios import T_MAX, Cena

NIVEIS = {
    "rapido": dict(mf=1, grade_ext=2.0, grade_int=1.0, d_az=5.0, d_el=7.5),
    "padrao": dict(mf=1, grade_ext=1.0, grade_int=0.5, d_az=5.0, d_el=7.5),
    "validacao": dict(mf=2, grade_ext=0.5, grade_int=0.5, d_az=2.5, d_el=3.75),
}
DESLOC = 0.1           # m sobre a superfície
ALTURA_OLHO = 1.2      # m sobre o piso
ALTURA_PEDESTRE = 1.5  # m sobre o entorno
ALTURA_DESENHO = 0.8   # m: o campo interno é desenhado na altura do plano de trabalho
BANDA = 30.0           # graus acima e abaixo do horizonte
LOTE = 50_000


def direcoes_banda(d_az: float = 5.0, d_el: float = 7.5, banda: float = BANDA):
    """(D, 3) direções e (D,) pesos (ângulo sólido relativo) da faixa horizontal de ±banda graus."""
    n_el = max(1, round(2 * banda / d_el))
    el = torch.linspace(-banda, banda, n_el + 1, dtype=torch.float64)
    el = (el[:-1] + el[1:]) / 2                                   # centros das faixas
    az = torch.arange(0, 360, d_az, dtype=torch.float64) + d_az / 2
    E, A = torch.meshgrid(torch.deg2rad(el), torch.deg2rad(az), indexing="ij")
    v = torch.stack([torch.cos(E) * torch.sin(A), torch.cos(E) * torch.cos(A), torch.sin(E)], -1).reshape(-1, 3)
    w = torch.cos(E).reshape(-1)
    return v, w / w.sum()


def alvos_de(cena) -> torch.Tensor | None:
    a = ((getattr(cena, "opcoes", None) or {}).get("vistas") or {}).get("alvos")
    if not a:
        return None
    t = torch.as_tensor(a, dtype=torch.float64)
    if t.ndim != 2 or t.shape[1] != 3:
        raise ValueError("vistas.alvos deve ser uma lista de pontos [x, y, z]")
    return t


def opcoes(d) -> dict:
    """Valida `opcoes["vistas"]` (protocolo): alvos [[x, y, z], ...] e distancia (m)."""
    if not isinstance(d, dict):
        raise ValueError("'vistas' deve ser um objeto {alvos, distancia}")
    extra = set(d) - {"alvos", "distancia"}
    if extra:
        raise ValueError(f"'vistas' com chaves desconhecidas {sorted(extra)} (há: alvos, distancia)")
    r = {}
    if d.get("alvos") is not None:
        t = torch.as_tensor(d["alvos"], dtype=torch.float64)
        if t.ndim != 2 or t.shape[1] != 3 or not bool(torch.isfinite(t).all()):
            raise ValueError("vistas.alvos deve ser uma lista de pontos [x, y, z]")
        r["alvos"] = t.tolist()
    if d.get("distancia") is not None:
        x = float(d["distancia"])
        if not x > 0:
            raise ValueError(f"vistas.distancia deve ser > 0 m, não {x}")
        r["distancia"] = x
    return r


class Vistas(Modulo):
    nome = "vistas"
    depende_de = ()
    metricas = {
        "ceu_visivel": Metrica("%", "max", "fator de visão do céu médio no entorno (SkyView do Ladybug)"),
        "vista_externa": Metrica("%", "max", "% da faixa de ±30° vista para fora pelos vidros, dos olhos (1,2 m), "
                                 "média no piso"),
        "alvo_visivel_entorno": Metrica("%", "max", "% dos alvos (vistas.alvos) vistos a 1,5 m sobre o entorno"),
        "alvo_visivel_interno": Metrica("%", "max", "% dos alvos (vistas.alvos) vistos dos olhos dentro do prédio"),
    }
    campos_info = {
        "ceu_visivel": CampoInfo("%", "fator de visão do céu (entorno, cobertura, fachadas e vidros)"),
        "exposicao_ceu": CampoInfo("%", "% do ângulo sólido do céu visto (entorno, cobertura, fachadas e vidros)"),
        "vista_externa": CampoInfo("%", "% da faixa de ±30° vista para fora pelos vidros, dos olhos (no piso)"),
        "alvo_visivel": CampoInfo("%", "% dos alvos vistos (entorno a 1,5 m e olhos no piso)"),
    }

    # ------------------------------------------------------------------ apoio
    def _sensores(self, cena: CenaLote, rotulos, grade, altura=None, extras=False):
        """(pontos, normais, áreas, variante[, triângulos, rótulos]). Sem `altura`: sensores a DESLOC da
        superfície, na sua normal. Com `altura`: sensores de pessoa, `altura` acima da superfície e olhando para
        cima; o desenho fica a 0,8 m dentro do prédio (piso) ou a DESLOC no entorno."""
        desloc = DESLOC if altura is None else 0.0
        pts, nrm, area, var, tri, rot = [], [], [], [], [], []
        for i, v in enumerate(cena.variantes):
            fs = cena.faces_com(i, *rotulos)
            if fs.numel() == 0:
                continue
            s = sensores_de_malha(v.vertices, v.faces[fs], grade, desloc)
            p, n = s.pontos, s.normais
            if altura is not None:
                p = p.clone()
                p[:, 2] += altura
                n = torch.tensor([[0, 0, 1.0]], dtype=p.dtype).expand_as(p).clone()
            pts.append(p)
            nrm.append(n)
            area.append(s.areas)
            var.append(torch.full((s.n,), i))
            if extras:
                t = triangulos_de_sensores(v.vertices, v.faces[fs], grade, desloc)
                if altura is not None:
                    t = t.clone()
                    t[..., 2] += ALTURA_DESENHO if "piso" in rotulos else DESLOC
                tri.append(t)
                rot.append(v.rotulos[fs][s.face])
        if not pts:
            return None
        r = (torch.cat(pts), torch.cat(nrm), torch.cat(area), torch.cat(var))
        return r + (torch.cat(tri), torch.cat(rot)) if extras else r

    def _sem_vidro(self, cena: CenaLote, cache, sem_entorno: bool = False) -> Cena:
        """Cena de raios sem os vidros (transparentes para a vista); `sem_entorno` tira também o chão (na
        vista para fora o chão é paisagem, não obstrução)."""
        tirar = [CODIGO["vidro"]] + ([CODIGO["entorno"]] if sem_entorno else [])

        def montar():
            malhas = []
            for v in cena.variantes:
                f = v.faces[~torch.isin(v.rotulos, torch.tensor(tirar))]
                if f.shape[0] == 0:
                    malhas.append((torch.tensor([[1e6, 1e6, 0], [1e6 + 1, 1e6, 0], [1e6, 1e6 + 1, 0.0]]),
                                   torch.tensor([[0, 1, 2]])))
                else:
                    malhas.append((v.vertices, f))
            return Cena(malhas, cena.device)
        return cache.obter(("vistas_sem_vidro", id(cena), sem_entorno), montar)

    @staticmethod
    def _distancia(cena) -> float:
        return float(((getattr(cena, "opcoes", None) or {}).get("vistas") or {}).get("distancia") or T_MAX)

    # ------------------------------------------------------------------ contas
    def _ceu(self, cena, cache, s, cfg):
        """(SVF %, exposição %) por sensor."""
        ceu = cache.obter(("ceu", cfg["mf"]), lambda: criar_ceu(cfg["mf"]))
        raios = cena.raios()
        sv = svf(raios, s[0], s[1], ceu, variante=s[3]) * 100
        v = ceu.vetores_raio.to(device=raios.device, dtype=torch.float32)
        w = ceu.angulo_solido.to(device=raios.device, dtype=torch.float32)
        ex = []
        for i in range(0, s[0].shape[0], LOTE):
            sl = slice(i, i + LOTE)
            vis = raios.visibilidade(s[0][sl], v, variante=s[3][sl])
            ex.append((vis.float() @ w) / w.sum() * 100)
        return sv, torch.cat(ex)

    def _vista_externa(self, cena, cache, s, cfg):
        """% (ponderado pelo ângulo sólido) das direções da faixa que saem sem bater em nada (o chão do entorno
        não bloqueia: é paisagem)."""
        raios = self._sem_vidro(cena, cache, sem_entorno=True)
        v, w = direcoes_banda(cfg["d_az"], cfg["d_el"])
        v = v.to(device=raios.device, dtype=torch.float32)
        w = w.to(device=raios.device, dtype=torch.float32)
        tmax = self._distancia(cena)
        out = []
        for i in range(0, s[0].shape[0], max(1, LOTE // 8)):
            sl = slice(i, i + max(1, LOTE // 8))
            vis = raios.visibilidade(s[0][sl], v, variante=s[3][sl], t_max=tmax)
            out.append(vis.float() @ w * 100)
        return torch.cat(out)

    def _alvos(self, cena, cache, s, alvos):
        """% dos alvos vistos de cada sensor (segmento livre até o alvo, vidros transparentes)."""
        raios = self._sem_vidro(cena, cache)
        dev = raios.device
        a = alvos.to(device=dev, dtype=torch.float32)
        p = s[0].to(device=dev, dtype=torch.float32)
        var = s[3].to(device=dev)
        out = []
        passo = max(1, LOTE // max(1, a.shape[0]))
        for i in range(0, p.shape[0], passo):
            pp = p[i:i + passo]
            d = a[None, :, :] - pp[:, None, :]                     # (B, A, 3)
            dist = d.norm(dim=-1)
            u = d / dist.clamp(min=1e-9)[..., None]
            vv = var[i:i + passo, None].expand(-1, a.shape[0])
            t, _ = raios.intersectar(pp[:, None, :].expand_as(d).reshape(-1, 3), u.reshape(-1, 3),
                                     variante=vv.reshape(-1))
            livre = (t.reshape(dist.shape) >= dist - 1e-3) | (dist < 1e-6)
            out.append(livre.float().mean(1) * 100)
        return torch.cat(out)

    # ------------------------------------------------------------------ contrato
    def avaliar(self, cena: CenaLote, cache, metricas: set[str], nivel: str = "padrao"):
        cfg = NIVEIS[nivel]
        n = cena.n
        dev = cena.device
        nan = lambda: torch.full((n,), float("nan"), device=dev)   # noqa: E731
        r = {m: nan() for m in metricas}
        if "ceu_visivel" in metricas:
            s = self._sensores(cena, ("entorno",), cfg["grade_ext"])
            if s:
                r["ceu_visivel"] = media_por_variante(self._ceu(cena, cache, s, cfg)[0].to(dev), s[3], n, s[2])
        olhos = None
        if metricas & {"vista_externa", "alvo_visivel_interno"}:
            olhos = self._sensores(cena, ("piso",), cfg["grade_int"], altura=ALTURA_OLHO)
        if "vista_externa" in metricas and olhos:
            r["vista_externa"] = media_por_variante(self._vista_externa(cena, cache, olhos, cfg).to(dev),
                                                    olhos[3], n, olhos[2])
        alvos = alvos_de(cena)
        if alvos is not None:
            if "alvo_visivel_interno" in metricas and olhos:
                r["alvo_visivel_interno"] = media_por_variante(self._alvos(cena, cache, olhos, alvos).to(dev),
                                                               olhos[3], n, olhos[2])
            if "alvo_visivel_entorno" in metricas:
                s = self._sensores(cena, ("entorno",), cfg["grade_ext"], altura=ALTURA_PEDESTRE)
                if s:
                    r["alvo_visivel_entorno"] = media_por_variante(self._alvos(cena, cache, s, alvos).to(dev),
                                                                   s[3], n, s[2])
        return r

    def campos(self, cena: CenaLote, cache, nomes: set[str], nivel: str = "padrao"):
        cfg = NIVEIS[nivel]
        r = {}
        partes = {k: [] for k in nomes}
        if nomes & {"ceu_visivel", "exposicao_ceu"}:
            s = self._sensores(cena, ("entorno", "cobertura", "fachada", "vidro"), cfg["grade_ext"], extras=True)
            if s:
                sv, ex = self._ceu(cena, cache, s, cfg)
                for k, val in (("ceu_visivel", sv), ("exposicao_ceu", ex)):
                    if k in nomes:
                        partes[k].append((val,) + s)
        if nomes & {"vista_externa", "alvo_visivel"}:
            olhos = self._sensores(cena, ("piso",), cfg["grade_int"], altura=ALTURA_OLHO, extras=True)
            if olhos and "vista_externa" in nomes:
                partes["vista_externa"].append((self._vista_externa(cena, cache, olhos, cfg),) + olhos)
            alvos = alvos_de(cena)
            if "alvo_visivel" in nomes and alvos is not None:
                if olhos:
                    partes["alvo_visivel"].append((self._alvos(cena, cache, olhos, alvos),) + olhos)
                ent = self._sensores(cena, ("entorno",), cfg["grade_ext"], altura=ALTURA_PEDESTRE, extras=True)
                if ent:
                    partes["alvo_visivel"].append((self._alvos(cena, cache, ent, alvos),) + ent)
        for k in nomes:
            r[k] = _campo(self.campos_info[k].unidade, partes[k])
        return r


def _campo(unidade, partes) -> Campo:
    """(valores, pontos, normais, áreas, variante, triângulos, rótulos) → Campo (vazio sem sensores)."""
    if not partes:
        z = torch.zeros(0)
        return Campo(unidade, torch.zeros(0, 3, 3), z, z, z.long(), z.long())
    cat = lambda k: torch.cat([p[k].detach().cpu() for p in partes])   # noqa: E731
    return Campo(unidade, cat(5).double(), cat(0).double(), cat(3).double(), cat(4).long(), cat(6).long())


VISTAS = registrar(Vistas())
