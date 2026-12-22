"""Módulo sol_luz: motores A (radiação, sol), B (luz natural, melanópico) e C (ofuscamento)
no contrato comum. Um valor por variante para cada métrica pedida."""
from __future__ import annotations

import torch

from arara.modulos.sol_luz import motor_a, motor_b, motor_c
from arara.nucleo.ceu import criar_ceu
from arara.nucleo.cena import CenaLote, media_por_variante, soma_por_variante
from arara.nucleo.contrato import Campo, CampoInfo, Metrica, Modulo, registrar
from arara.nucleo.geometria import sensores_de_malha, triangulos_de_sensores
from arara.nucleo import periodo as per
from arara.nucleo.matriz_ceu import eficacia_luminosa, matriz_ceu
from arara.nucleo.sol import posicao_solar, posicao_solar_clima

NIVEIS = {
    # resolução e amostragem por nível de precisão
    # grade_olho: sensores melanópicos (4 direções); grade_vista: vistas de ofuscamento
    "rapido": dict(mf=1, grade_ext=2.0, grade_int=1.0, grade_olho=2.0, grade_vista=4.0,
                   raios=512, reflexoes=2, olho_n=32, olho_amostras=8),
    "padrao": dict(mf=1, grade_ext=1.0, grade_int=0.5, grade_olho=1.5, grade_vista=3.0,
                   raios=2048, reflexoes=4, olho_n=64, olho_amostras=16),
    "validacao": dict(mf=2, grade_ext=0.5, grade_int=0.5, grade_olho=1.0, grade_vista=1.5,
                      raios=16384, reflexoes=5, olho_n=128, olho_amostras=64),
}
DESLOC_EXTERNO = 0.1   # m, sensores sobre fachadas/cobertura
HORA_PADRAO = (31 + 28 + 20) * 24 + 12   # 21/03, intervalo das 12h às 13h (iluminância numa hora)
ALTURA_TRABALHO = 0.8  # m
ALTURA_OLHO = 1.2      # m
PASSO_PLANTIO_H = 1 / 6  # h: instantes do dia nas classes de plantio (10 min)

GRUPO = {
    "radiacao_fachada": "A", "radiacao_cobertura": "A", "fv": "A", "perda_sol_entorno": "A",
    "horas_sol_fachada": "A", "horas_sol_entorno": "A", "vsc": "A", "iluminancia": "B",
    "en17037": "B", "nbr15575_luz": "B", "nbr15575_luz_lux": "B",
    "da": "B", "sda": "B", "udi": "B", "ase": "B", "df": "B",
    "medi_horas": "M", "ga": "C", "plantio_sol_pleno": "P", "plantio_sombra": "P",
}


class SolLuz(Modulo):
    nome = "sol_luz"
    depende_de = ()
    metricas = {
        "radiacao_fachada": Metrica("kWh/m²·ano", "min", "radiação média em fachadas e vidros"),
        "radiacao_cobertura": Metrica("kWh/m²·ano", "max", "radiação média na cobertura"),
        "fv": Metrica("kWh/ano", "max", "geração FV na cobertura inteira (modelo simples)"),
        "perda_sol_entorno": Metrica("h/ano", "min", "horas de sol perdidas no entorno sensível"),
        "horas_sol_fachada": Metrica("h", "max", "horas de sol direto médias em fachadas e vidros no período "
                                     "(sol_luz.periodo; padrão: o ano)"),
        "horas_sol_entorno": Metrica("h", "max", "horas de sol direto médias no entorno sensível no período"),
        "vsc": Metrica("%", "max", "componente de céu vertical (BRE 209) médio nos vidros; máximo 39,6%"),
        "en17037": Metrica("0–3", "max", "nível da EN 17037 (iluminância): 0 não atende, 1 mínimo, 2 médio, 3 alto"),
        "nbr15575_luz": Metrica("0–3", "max", "nível da NBR 15575-1 (luz natural): 0 não atende, 1 M, 2 I, 3 S"),
        "nbr15575_luz_lux": Metrica("lux", "max", "menor iluminância no centro do piso a 0,75 m em 23/04 e 23/10, "
                                    "9h30 e 15h30 (horas do EPW)"),
        "iluminancia": Metrica("lux", "max", "iluminância média no plano de trabalho numa hora (sol_luz.hora) "
                               "com o céu sol_luz.ceu_luz (hora do EPW ou CIE encoberto)"),
        "da": Metrica("%", "max", "DA300 médio no piso (horas ocupadas)"),
        "sda": Metrica("%", "max", "% da área com DA300 ≥ 50%"),
        "udi": Metrica("%", "max", "UDI 100–3000 lux médio"),
        "ase": Metrica("%", "min", "% da área com sol direto > 1000 lux por > 250 h"),
        "df": Metrica("%", "max", "fator de luz diurna médio (CIE encoberto)"),
        "medi_horas": Metrica("%", "max", "% das horas ocupadas com m-EDI ≥ 250 lux nos olhos"),
        "ga": Metrica("%", "max", "autonomia de ofuscamento média (DGP < 0,4)"),
        "plantio_sol_pleno": Metrica("%", "max", "% da área do entorno em sol pleno para plantas (6 h ou mais de "
                                     "sol em volta do meio-dia) no dia de sol_luz.periodo (padrão: solstício de verão)"),
        "plantio_sombra": Metrica("%", "min", "% da área do entorno em sombra ou sombra aberta (menos de 3 h de sol "
                                  "no dia)"),
    }

    campos_info = {
        "radiacao": CampoInfo("kWh/m²·ano", "radiação incidente em fachadas, vidros e cobertura"),
        "horas_sol": CampoInfo("h/ano", "horas de sol direto em fachadas, vidros, cobertura e entorno"),
        "da": CampoInfo("%", "DA300 no plano de trabalho (0,8 m sobre o piso)"),
        "vsc": CampoInfo("%", "componente de céu vertical (BRE 209) em fachadas e vidros"),
        "iluminancia": CampoInfo("lux", "iluminância no plano de trabalho na hora sol_luz.hora"),
        "plantio": CampoInfo("classe", "classe de plantio no entorno e na cobertura: 1 sol pleno, 2 sol misto, "
                             "3 meia-sombra, 4 sombra aberta, 5 sombra (motor_a.PLANTIO)"),
    }

    # ------------------------------------------------------------------ comum
    def _clima(self, cena: CenaLote, cache, mf):
        c = cena.clima
        chave = id(c)
        sol = cache.obter(("sol", chave), lambda: posicao_solar_clima(c))
        ceu = cache.obter(("ceu", mf), lambda: criar_ceu(mf))
        return sol, ceu

    def _matriz(self, cena, cache, mf, luz, tipo="epw"):
        """Matriz de céu do ano; `tipo` (onda 1): "epw", "limpo" ou "difuso" (ver nucleo/periodo.py).
        O térmico chama sempre com o EPW."""
        sol, ceu = self._clima(cena, cache, mf)
        return cache.obter(("matriz", id(cena.clima), mf, luz, tipo),
                           lambda: matriz_ceu(per.clima_com_ceu(cena.clima, tipo, sol), ceu, sol, luz=luz))

    def _ceu_dir(self, cena, cache, mf):
        """Céu direcional da radiação, só com as horas do período (sol_luz.periodo/horas)."""
        op = per.de_cena(cena)
        m = self._matriz(cena, cache, mf, False, op.get("ceu", "epw"))
        chave = ("ceu_dir", id(cena.clima), mf, op.get("ceu", "epw"), op.get("periodo"), str(op.get("horas")))
        mascara = per.mascara(cena.clima, op.get("periodo"), op.get("horas"))
        horas = None if bool(mascara.all()) else mascara
        return cache.obter(chave, lambda: motor_a.ceu_direcional(m, horas=horas))

    def _vetores_sol(self, cena, cache, mf):
        """Vetores do sol acima do horizonte nas horas do período."""
        sol, _ = self._clima(cena, cache, mf)
        op = per.de_cena(cena)
        return sol.vetores[(sol.altitude > 0) & per.mascara(cena.clima, op.get("periodo"), op.get("horas"))]

    def _sensores(self, cena: CenaLote, rotulos, grade, desloc=0.0, forcar_cima=False, altura=None,
                  extras=False, com_face=False):
        """(pontos, normais, áreas, variante); com extras também (triângulos, rótulos) do campo;
        com_face (4g3): mais o índice da face de cada sensor na sua variante (por último)."""
        pts, nrm, area, var, tri, rot, face = [], [], [], [], [], [], []
        for i, v in enumerate(cena.variantes):
            fs = cena.faces_com(i, *rotulos)
            if fs.numel() == 0:
                continue
            s = sensores_de_malha(v.vertices, v.faces[fs], grade, desloc)
            p, n = s.pontos, s.normais
            if forcar_cima:  # sensores internos olhando para cima, acima do piso
                n = torch.tensor([[0, 0, 1.0]], dtype=p.dtype).expand_as(p).clone()
                p = p.clone()
                p[:, 2] = p[:, 2] + altura
            pts.append(p)
            nrm.append(n)
            area.append(s.areas)
            var.append(torch.full((s.n,), i))
            if com_face:
                face.append(fs[s.face])
            if extras:
                t = triangulos_de_sensores(v.vertices, v.faces[fs], grade, desloc)
                if forcar_cima:
                    t = t.clone()
                    t[..., 2] += altura
                tri.append(t)
                rot.append(v.rotulos[fs][s.face])
        if not pts:
            return None
        r = (torch.cat(pts), torch.cat(nrm), torch.cat(area), torch.cat(var))
        if extras:
            r = r + (torch.cat(tri), torch.cat(rot))
        return r + (torch.cat(face),) if com_face else r

    # ------------------------------------------------------------------ avaliação
    def avaliar(self, cena: CenaLote, cache, metricas: set[str], nivel: str = "padrao"):
        cfg = NIVEIS[nivel]
        grupos = {GRUPO[m] for m in metricas}
        r = {}
        if "A" in grupos:
            r.update(self._grupo_a(cena, cache, metricas, cfg))
        if "B" in grupos:
            r.update(self._grupo_b(cena, cache, metricas, cfg))
        if "M" in grupos:
            r.update(self._grupo_m(cena, cache, cfg))
        if "C" in grupos:
            r.update(self._grupo_c(cena, cache, cfg))
        if "P" in grupos:
            r.update(self._grupo_p(cena, cache, cfg))
        return {m: r[m] for m in metricas}

    # ------------------------------------------------------------------ plantio (onda 2)
    def _plantio(self, cena, cache, cfg, rotulos=("entorno",), extras=False):
        """(classes de motor_a.classes_plantio, sensores) no dia de per.dia_unico, sol a cada 10 min."""
        s = self._sensores(cena, rotulos, cfg["grade_ext"], DESLOC_EXTERNO, extras=extras)
        if s is None:
            return None, None
        op = per.de_cena(cena)
        loc = cena.clima.local
        mes, dia = per.dia_unico(op.get("periodo"), loc.latitude)
        t = torch.arange(0, 24, PASSO_PLANTIO_H, dtype=torch.float64) + PASSO_PLANTIO_H / 2
        if op.get("horas") is not None:
            h0, h1 = op["horas"]
            t = t[(t >= h0) & (t <= h1)]
        pos = posicao_solar(loc.latitude, loc.longitude, loc.fuso, mes, dia, t)
        acima = pos.altitude > 0
        vet = pos.vetores[acima]
        i_meio = int(torch.argmax(pos.altitude[acima])) if bool(acima.any()) else 0
        raios = cena.raios()
        _, ceu = self._clima(cena, cache, cfg["mf"])
        vis = motor_a.visibilidade_sol(raios, s[0], s[1], vet, variante=s[3])
        cv = motor_a.ceu_visivel(raios, s[0], s[1], ceu, variante=s[3])
        return motor_a.classes_plantio(vis, PASSO_PLANTIO_H, i_meio, cv), s

    def _grupo_p(self, cena, cache, cfg):
        n = cena.n
        c, s = self._plantio(cena, cache, cfg)
        if c is None:
            nan = torch.full((n,), float("nan"), device=cena.device)
            return {"plantio_sol_pleno": nan, "plantio_sombra": nan.clone()}
        k = c["classe"].to(s[2].device)
        return {"plantio_sol_pleno": media_por_variante((k == 1).float() * 100, s[3], n, s[2]),
                "plantio_sombra": media_por_variante((k >= 4).float() * 100, s[3], n, s[2])}

    def campos(self, cena: CenaLote, cache, nomes: set[str], nivel: str = "padrao"):
        """Valor por sensor, com os mesmos sensores e motores das métricas (média ponderada pela
        área por variante = radiacao_fachada / radiacao_cobertura / da)."""
        cfg = NIVEIS[nivel]
        r = {}
        if "radiacao" in nomes:
            ceu_dir = self._ceu_dir(cena, cache, cfg["mf"])
            partes = []
            for rot in (("fachada", "vidro"), ("cobertura",)):
                s = self._sensores(cena, rot, cfg["grade_ext"], DESLOC_EXTERNO, extras=True)
                if s:
                    partes.append((motor_a.radiacao_incidente(cena.raios(), s[0], s[1], ceu_dir,
                                                              variante=s[3]),) + s)
            r["radiacao"] = _campo("kWh/m²·ano", partes, cena)
        if "horas_sol" in nomes:
            vs = self._vetores_sol(cena, cache, cfg["mf"])
            s = self._sensores(cena, ("fachada", "vidro", "cobertura", "entorno"), cfg["grade_ext"],
                               DESLOC_EXTERNO, extras=True)
            partes = [(motor_a.horas_de_sol(cena.raios(), s[0], s[1], vs, variante=s[3]),) + s] if s else []
            r["horas_sol"] = _campo("h/ano", partes, cena)
        if "vsc" in nomes:
            _, ceu = self._clima(cena, cache, cfg["mf"])
            s = self._sensores(cena, ("fachada", "vidro"), cfg["grade_ext"], DESLOC_EXTERNO, extras=True)
            partes = [(motor_a.vsc(cena.raios(), s[0], s[1], ceu, variante=s[3]),) + s] if s else []
            r["vsc"] = _campo("%", partes, cena)
        if "iluminancia" in nomes:
            s = self._sensores(cena, ("piso",), cfg["grade_int"], forcar_cima=True,
                               altura=ALTURA_TRABALHO, extras=True)
            partes = [(self._iluminancia_hora(cena, cache, cfg, s[:4]),) + s] if s else []
            r["iluminancia"] = _campo("lux", partes, cena)
        if "plantio" in nomes:
            c, s = self._plantio(cena, cache, cfg, ("entorno", "cobertura"), extras=True)
            r["plantio"] = _campo("classe", [(c["classe"].double(),) + s] if c is not None else [], cena)
        if "da" in nomes:
            sol, ceu, m, e_sol, horas = self._luz_comum(cena, cache, cfg)
            s = self._sensores(cena, ("piso",), cfg["grade_int"], forcar_cima=True,
                               altura=ALTURA_TRABALHO, extras=True)
            partes = []
            if s:
                raios, mat = cena.raios(), cena.materiais()
                coef = motor_b.coeficientes_luz(raios, mat, ceu, s[0], s[1], variante=s[3],
                                                n_raios=cfg["raios"], max_reflexoes=cfg["reflexoes"])
                fs = motor_b.fator_sol_direto(raios, mat, s[0], s[1], sol.vetores[horas], variante=s[3])
                e = motor_b.iluminancia_anual(coef, m, fs, e_sol, horas)
                partes.append((motor_b.metricas_anuais(e, motor_b.horas_ocupadas(cena.clima))["da"],) + s)
            r["da"] = _campo("%", partes, cena)
        return r

    def _grupo_a(self, cena, cache, metricas, cfg):
        n = cena.n
        dev = cena.device
        nan = torch.full((n,), float("nan"), device=dev)
        r = {k: nan.clone() for k in ("radiacao_fachada", "radiacao_cobertura", "fv", "perda_sol_entorno",
                                      "horas_sol_fachada", "horas_sol_entorno", "vsc")}
        ceu_dir = self._ceu_dir(cena, cache, cfg["mf"])
        raios = cena.raios()
        if metricas & {"radiacao_fachada"}:
            s = self._sensores(cena, ("fachada", "vidro"), cfg["grade_ext"], DESLOC_EXTERNO)
            if s:
                rad = motor_a.radiacao_incidente(raios, s[0], s[1], ceu_dir, variante=s[3])
                r["radiacao_fachada"] = media_por_variante(rad, s[3], n, s[2])
        if metricas & {"radiacao_cobertura", "fv"}:
            s = self._sensores(cena, ("cobertura",), cfg["grade_ext"], DESLOC_EXTERNO)
            if s:
                rad = motor_a.radiacao_incidente(raios, s[0], s[1], ceu_dir, variante=s[3])
                r["radiacao_cobertura"] = media_por_variante(rad, s[3], n, s[2])
                r["fv"] = soma_por_variante(motor_a.fotovoltaico(rad, s[2]), s[3], n)
        if "vsc" in metricas:
            s = self._sensores(cena, ("vidro",), cfg["grade_ext"], DESLOC_EXTERNO)
            if s:
                _, ceu = self._clima(cena, cache, cfg["mf"])
                r["vsc"] = media_por_variante(motor_a.vsc(raios, s[0], s[1], ceu, variante=s[3]), s[3], n, s[2])
        if "horas_sol_fachada" in metricas:
            s = self._sensores(cena, ("fachada", "vidro"), cfg["grade_ext"], DESLOC_EXTERNO)
            if s:
                h = motor_a.horas_de_sol(raios, s[0], s[1], self._vetores_sol(cena, cache, cfg["mf"]), variante=s[3])
                r["horas_sol_fachada"] = media_por_variante(h, s[3], n, s[2])
        if "horas_sol_entorno" in metricas:
            s = self._sensores(cena, ("entorno",), cfg["grade_ext"], DESLOC_EXTERNO)
            if s:
                h = motor_a.horas_de_sol(raios, s[0], s[1], self._vetores_sol(cena, cache, cfg["mf"]), variante=s[3])
                r["horas_sol_entorno"] = media_por_variante(h, s[3], n, s[2])
        if "perda_sol_entorno" in metricas:
            s = self._sensores(cena, ("entorno",), cfg["grade_ext"], DESLOC_EXTERNO)
            if s:
                vs = self._vetores_sol(cena, cache, cfg["mf"])
                perda = motor_a.perda_de_sol(cena.raios_sem_projeto(), raios, s[0], s[1], vs,
                                             variante=s[3])
                r["perda_sol_entorno"] = media_por_variante(perda, s[3], n, s[2])
        return r

    def _luz_comum(self, cena, cache, cfg):
        sol, ceu = self._clima(cena, cache, cfg["mf"])
        m = self._matriz(cena, cache, cfg["mf"], True)
        k_dir = cache.obter(("k_dir", id(cena.clima)), lambda: eficacia_luminosa(cena.clima, sol)[1])
        horas = ((sol.altitude > 0) & (cena.clima["dni"] > 0)).nonzero().flatten()
        return sol, ceu, m, cena.clima["dni"] * k_dir, horas

    def _grupo_b(self, cena, cache, metricas, cfg):
        n = cena.n
        sol, ceu, m, e_sol, horas = self._luz_comum(cena, cache, cfg)
        s = self._sensores(cena, ("piso",), cfg["grade_int"], forcar_cima=True, altura=ALTURA_TRABALHO)
        dev = cena.device
        if s is None:
            return {k: torch.full((n,), float("nan"), device=dev)
                    for k in ("da", "sda", "udi", "ase", "df", "iluminancia", "en17037", "nbr15575_luz",
                              "nbr15575_luz_lux")}
        p, nrm, area, var = s
        raios, mat = cena.raios(), cena.materiais()
        coef = motor_b.coeficientes_luz(raios, mat, ceu, p, nrm, variante=var,
                                        n_raios=cfg["raios"], max_reflexoes=cfg["reflexoes"])
        fs = motor_b.fator_sol_direto(raios, mat, p, nrm, sol.vetores[horas], variante=var)
        occ = motor_b.horas_ocupadas(cena.clima)
        r = {}
        if metricas & {"da", "sda", "udi", "en17037"}:
            e = motor_b.iluminancia_anual(coef, m, fs, e_sol, horas)
        if "en17037" in metricas:
            luz = cache.obter(("horas_en17037", id(cena.clima)), lambda: motor_b.horas_de_luz_en17037(cena.clima))
            r["en17037"] = motor_b.nivel_en17037(e, luz, var, n, area).to(dev)
        if metricas & {"da", "sda", "udi"}:
            met = motor_b.metricas_anuais(e, occ)
            r["da"] = media_por_variante(met["da"], var, n, area)
            r["sda"] = media_por_variante((met["da"] >= 50).float() * 100, var, n, area)
            r["udi"] = media_por_variante(met["udi"], var, n, area)
        if "ase" in metricas:
            e_sol_dir = motor_b.iluminancia_anual(coef, m, fs, e_sol, horas, so_sol_direto=True)
            horas_acima = (e_sol_dir[:, occ.to(e_sol_dir.device)] > 1000).sum(1)
            r["ase"] = media_por_variante((horas_acima > 250).float() * 100, var, n, area)
        if "df" in metricas:
            r["df"] = media_por_variante(motor_b.fator_luz_diurna(coef, ceu), var, n, area)
        if "iluminancia" in metricas:
            r["iluminancia"] = media_por_variante(self._iluminancia_hora(cena, cache, cfg, s, coef), var, n, area)
        if metricas & {"nbr15575_luz", "nbr15575_luz_lux"}:
            lux = self._lux_centro_nbr(cena, cache, cfg, s, coef)
            r["nbr15575_luz_lux"] = lux.to(dev)
            r["nbr15575_luz"] = torch.where(torch.isnan(lux), lux, motor_b.nivel_nbr15575(lux)).to(dev)
        return r

    def _lux_centro_nbr(self, cena, cache, cfg, s, coef):
        """(n,) menor iluminância dos 4 instantes da NBR 15575-1 no sensor mais perto do centro do piso de
        cada variante (os sensores do plano de trabalho ficam a 0,8 m, perto dos 0,75 m da norma). Usa o céu e
        o sol daquelas horas do EPW (a norma pede céu parcialmente nublado). Um ambiente por variante."""
        p, _, area, var = s
        n = cena.n
        var = var.to(p.device).long()
        w = area.to(p).double()
        soma = torch.zeros(n, 3, dtype=torch.float64, device=p.device).index_add_(0, var, p.double() * w[:, None])
        peso = torch.zeros(n, dtype=torch.float64, device=p.device).index_add_(0, var, w)
        centro = soma / peso.clamp(min=1e-30)[:, None]
        d = (p.double()[:, :2] - centro[var, :2]).norm(dim=1)
        lux = torch.full((n,), float("nan"), dtype=torch.float64)
        horas = motor_b.horas_nbr15575(cena.clima)
        e = torch.stack([self._iluminancia_hora(cena, cache, cfg, s, coef, hora=h) for h in horas], 1)
        for i in range(n):
            m = (var == i).nonzero().flatten()
            if m.numel():
                j = m[torch.argmin(d[m])]
                lux[i] = float(e[j].min())
        return lux

    def _iluminancia_hora(self, cena, cache, cfg, s, coef=None, hora=None):
        """(S,) lux numa hora (onda 1): sol_luz.hora (0–8759; padrão: 21/03 às 12h30) com sol_luz.ceu_luz =
        "epw" (céu de Perez e sol daquela hora do EPW) ou "cie_encoberto" (sem sol; horizontal externa
        sol_luz.e_horiz, padrão 10 000 lux; o mesmo céu do DF)."""
        p, nrm, _, var = s
        op = per.de_cena(cena)
        raios, mat = cena.raios(), cena.materiais()
        _, ceu = self._clima(cena, cache, cfg["mf"])
        if coef is None:
            coef = motor_b.coeficientes_luz(raios, mat, ceu, p, nrm, variante=var,
                                            n_raios=cfg["raios"], max_reflexoes=cfg["reflexoes"])
        if hora is None and op.get("ceu_luz", "epw") == "cie_encoberto":
            e_h = float(op.get("e_horiz", 10_000.0))
            return motor_b.fator_luz_diurna(coef, ceu) * e_h / 100
        h = int(op.get("hora", HORA_PADRAO)) if hora is None else int(hora)
        sol, ceu, m, e_sol, _ = self._luz_comum(cena, cache, cfg)
        m_h = type(m)(m.difusa[:, h:h + 1], m.direta[:, h:h + 1], m.ceu, m.unidade)
        if bool(sol.altitude[h] > 0) and float(cena.clima["dni"][h]) > 0:
            fs = motor_b.fator_sol_direto(raios, mat, p, nrm, sol.vetores[h:h + 1], variante=var)
            return motor_b.iluminancia_anual(coef, m_h, fs, e_sol[h:h + 1], torch.tensor([0]))[:, 0]
        fs = torch.zeros(p.shape[0], 0, device=coef.direto.device)
        return motor_b.iluminancia_anual(coef, m_h, fs, e_sol[h:h + 1], torch.tensor([], dtype=torch.long))[:, 0]

    def _olhos(self, cena, cfg, chave_grade="grade_olho"):
        s = self._sensores(cena, ("piso",), cfg[chave_grade], forcar_cima=True, altura=ALTURA_OLHO)
        if s is None:
            return None
        p, _, _, var = s
        pts, nrm, orig = motor_b.sensores_olho(p, altura=ALTURA_OLHO)
        pts[:, 2] = p[orig, 2]  # mantém a altura absoluta (piso + 1,2 m)
        return pts, nrm, var[orig]

    def _grupo_m(self, cena, cache, cfg):
        n = cena.n
        sol, ceu, m, e_sol, horas = self._luz_comum(cena, cache, cfg)
        o = self._olhos(cena, cfg)
        if o is None:
            return {"medi_horas": torch.full((n,), float("nan"), device=cena.device)}
        pts, nrm, var = o
        raios, mat = cena.raios(), cena.materiais().melanopico()
        coef = motor_b.coeficientes_luz(raios, mat, ceu, pts, nrm, variante=var,
                                        n_raios=cfg["raios"], max_reflexoes=cfg["reflexoes"])
        fs = motor_b.fator_sol_direto(raios, mat, pts, nrm, sol.vetores[horas], variante=var)
        medi = motor_b.iluminancia_melanopica_anual(coef, m, fs, e_sol, horas)
        h = motor_b.metricas_circadianas(medi, cena.clima)["horas_pct"]
        return {"medi_horas": media_por_variante(h, var, n)}

    def _grupo_c(self, cena, cache, cfg, lote_vistas: int = 64):
        n = cena.n
        sol, ceu, m, e_sol, _ = self._luz_comum(cena, cache, cfg)
        o = self._olhos(cena, cfg, "grade_vista")
        if o is None:
            return {"ga": torch.full((n,), float("nan"), device=cena.device)}
        pts, frente, var = o
        raios, mat = cena.raios(), cena.materiais()
        occ = motor_b.horas_ocupadas(cena.clima).nonzero().flatten()
        ga = []
        for i in range(0, pts.shape[0], lote_vistas):
            sl = slice(i, i + lote_vistas)
            v = motor_c.coeficientes_vistas(raios, mat, ceu, pts[sl], frente[sl], variante=var[sl],
                                            n=cfg["olho_n"], amostras=cfg["olho_amostras"],
                                            max_reflexoes=cfg["reflexoes"])
            _, g = motor_c.dgp_anual(raios, mat, v, m, sol.vetores, e_sol, occ)
            ga.append(motor_c.autonomia_ofuscamento(g))
        return {"ga": media_por_variante(torch.cat(ga), var, n)}


def _campo(unidade, partes, cena) -> Campo:
    """Junta (valores, pontos, normais, áreas, variante, triângulos, rótulos) num Campo (vazio se
    não houver sensores)."""
    if not partes:
        z = torch.zeros(0)
        return Campo(unidade, torch.zeros(0, 3, 3), z, z, z.long(), z.long())
    cat = lambda k: torch.cat([p[k].detach().cpu() for p in partes])   # noqa: E731
    return Campo(unidade, cat(5).double(), cat(0).double(), cat(3).double(), cat(4).long(), cat(6).long())


SOL_LUZ = registrar(SolLuz())
