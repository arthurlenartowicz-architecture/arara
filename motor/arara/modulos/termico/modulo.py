"""Módulo termico (Etapa 4a: objetivos 🟢, direto da geometria e do motor A).

- compacidade, área da envoltória, volume (envoltoria.py)
- WWR total e por orientação (N, L, S, O)
- ganho solar pelos vidros: radiação do motor A nos vidros × fator solar (FS) da variante
- conforto externo (UTCI) em pessoas sobre o entorno (conforto_externo.py)

- modelo RC multicamadas (rc.py, 4b): cargas de aquecimento/resfriamento, EUI, consumo,
  balanço energético zero (com sol_luz.fv), PPD (climatizado) e conforto adaptativo e
  graus-hora (evolução livre). A iluminação desliga nas horas ocupadas na fração do DA
  médio do sol_luz (sensor de luz natural liga/desliga).
"""
from __future__ import annotations

import torch

from arara.modulos.sol_luz import motor_a
from arara.modulos.sol_luz.modulo import DESLOC_EXTERNO, NIVEIS, SOL_LUZ
from arara.modulos.termico import conforto_externo as ce
from arara.modulos.termico import conforto_interno as ci
from arara.modulos.termico import rc, superficie, zona
from arara.modulos.termico.envoltoria import ORIENTACOES, envoltoria, orientacao
from arara.nucleo.cena import CenaLote, media_por_variante, soma_por_variante
from arara.nucleo.ceu import criar_ceu
from arara.nucleo.contrato import Campo, CampoInfo, Metrica, Modulo, registrar
from arara.nucleo.geometria import sensores_de_malha, triangulos_de_sensores

ALTURA_PESSOA = 0.018 + 0.9   # m: meio de uma pessoa de 1,8 m (LB Human to Sky Relation, 1 ponto)
LOTE_PESSOAS = 2048

_GEO = {"compacidade", "area_envoltoria", "volume", "wwr"} | {f"wwr_{o}" for o in ORIENTACOES}
_GANHO = {"ganho_solar", "ganho_solar_piso"} | {f"ganho_solar_{o}" for o in ORIENTACOES}
_UTCI_FAIXAS = {"utci_conforto", "utci_calor", "utci_frio"}
_UTCI_HORAS = {"utci_hora", "utci_hora_quente", "utci_hora_fria"}   # onda 1 (Jifto): °C numa hora
_UTCI = _UTCI_FAIXAS | _UTCI_HORAS
_UTCI_LOCAL = {f"{m}_local" for m in _UTCI}       # 5a4: com o vento local do módulo vento
_SUPERFICIE = {"temp_superficie"}                  # 6b (Jifto): temperatura do chão numa hora
_RC_CLIM = {"carga_aquecimento", "carga_resfriamento", "carga_termica", "eui", "consumo",
            "balanco_zero", "ppd"}
_RC_LIVRE = {"conforto_adaptativo", "graus_hora_calor", "graus_hora_frio"}
_CONSTR = {"u_parede", "ct_parede", "atraso_parede", "alfa_parede", "u_cobertura", "alfa_cobertura",
           "u_vidro", "nbr15575_simplificado", "nbr15575_folga"}
PROGRAMA = rc.Programa()


class Termico(Modulo):
    nome = "termico"
    depende_de = ("sol_luz",)
    metricas = {
        "compacidade": Metrica("1/m", "min", "área da envoltória ÷ volume"),
        "area_envoltoria": Metrica("m²", "min", "fachadas + vidros + cobertura + base"),
        "volume": Metrica("m³", "max", "volume fechado pela envoltória"),
        "wwr": Metrica("%", "min", "área de vidro ÷ área de parede (todas as orientações)"),
        **{f"wwr_{o}": Metrica("%", "min", f"área de vidro ÷ área de parede ao {o}") for o in ORIENTACOES},
        "ganho_solar": Metrica("kWh/ano", "min", "radiação solar que entra pelos vidros (× FS)"),
        "ganho_solar_piso": Metrica("kWh/m²·ano", "min", "ganho solar ÷ área de piso"),
        **{f"ganho_solar_{o}": Metrica("kWh/m²·ano", "min",
                                       f"ganho solar por m² de vidro ao {o} (0 sem vidro)")
           for o in ORIENTACOES},
        "utci_conforto": Metrica("%", "max", "% das horas do ano com UTCI 9–26 °C no entorno"),
        "utci_calor": Metrica("%", "min", "% das horas do ano com UTCI > 26 °C no entorno"),
        "utci_frio": Metrica("%", "min", "% das horas do ano com UTCI < 9 °C no entorno"),
        "utci_hora": Metrica("°C", "min", "UTCI médio no entorno na hora termico.utci_hora (padrão: a mais quente)"),
        "utci_hora_quente": Metrica("°C", "min", "UTCI médio no entorno na hora mais quente do EPW"),
        "utci_hora_fria": Metrica("°C", "max", "UTCI médio no entorno na hora mais fria do EPW"),
        "utci_conforto_local": Metrica("%", "max", "como utci_conforto, com o vento local (módulo vento, LBM)"),
        "utci_calor_local": Metrica("%", "min", "como utci_calor, com o vento local (módulo vento, LBM)"),
        "utci_frio_local": Metrica("%", "min", "como utci_frio, com o vento local (módulo vento, LBM)"),
        "utci_hora_local": Metrica("°C", "min", "como utci_hora, com o vento local (módulo vento, LBM)"),
        "utci_hora_quente_local": Metrica("°C", "min", "como utci_hora_quente, com o vento local"),
        "utci_hora_fria_local": Metrica("°C", "max", "como utci_hora_fria, com o vento local"),
        "temp_superficie": Metrica("°C", "min", "temperatura média da superfície do chão do entorno na hora "
                                   "termico.utci_hora (padrão: a mais quente), com o calor guardado nos 7 dias antes"),
        "carga_aquecimento": Metrica("kWh/m²·ano", "min", "carga térmica de aquecimento (ideal, sensível)"),
        "carga_resfriamento": Metrica("kWh/m²·ano", "min", "carga térmica de resfriamento (ideal, sensível)"),
        "carga_termica": Metrica("kWh/m²·ano", "min", "aquecimento + resfriamento"),
        "eui": Metrica("kWh/m²·ano", "min", "consumo: cargas ÷ COP + iluminação + equipamentos"),
        "consumo": Metrica("kWh/ano", "min", "consumo total (EUI × área de piso)"),
        "balanco_zero": Metrica("kWh/ano", "max", "geração FV (sol_luz.fv) − consumo"),
        "ppd": Metrica("%", "min", "PPD médio nas horas ocupadas (climatizado)"),
        "conforto_adaptativo": Metrica("%", "max", "% das horas ocupadas no conforto adaptativo "
                                       "ASHRAE 55 (80%), sem climatização"),
        "graus_hora_calor": Metrica("°C·h", "min", "graus-hora acima da faixa adaptativa (ocupadas)"),
        "graus_hora_frio": Metrica("°C·h", "min", "graus-hora abaixo da faixa adaptativa (ocupadas)"),
        # 4g5: propriedades das construções escolhidas (biblioteca de materiais) e NBR 15575
        "u_parede": Metrica("W/m²K", "min", "transmitância da parede externa (NBR 15220-2; média pela área)"),
        "ct_parede": Metrica("kJ/m²K", "max", "capacidade térmica da parede (NBR 15575-4: sem o lado de fora do isolante; a menor, se houver várias)"),
        "atraso_parede": Metrica("h", "max", "atraso térmico da parede (NBR 15220-2)"),
        "alfa_parede": Metrica("-", "min", "absortância solar externa da parede"),
        "u_cobertura": Metrica("W/m²K", "min", "transmitância da cobertura (fluxo descendente)"),
        "alfa_cobertura": Metrica("-", "min", "absortância solar externa da cobertura"),
        "u_vidro": Metrica("W/m²K", "min", "transmitância do vidro"),
        "nbr15575_simplificado": Metrica("-", "max", "1 = parede e cobertura atendem ao procedimento "
                                         "simplificado da NBR 15575 (U, CT, α) na zona; 0 = não"),
        "nbr15575_folga": Metrica("-", "max", "menor folga relativa dos critérios da NBR 15575 "
                                  "(≥ 0 atende; use como restrição ≥ 0)"),
    }

    campos_info = {
        "utci_conforto": CampoInfo("%", "% das horas do ano com UTCI 9–26 °C (pessoas sobre o entorno)"),
        "utci_calor": CampoInfo("%", "% das horas do ano com UTCI > 26 °C"),
        "utci_frio": CampoInfo("%", "% das horas do ano com UTCI < 9 °C"),
        "utci_hora": CampoInfo("°C", "UTCI na hora termico.utci_hora (padrão: a mais quente do EPW)"),
        "utci_hora_quente": CampoInfo("°C", "UTCI na hora mais quente do EPW"),
        "utci_hora_fria": CampoInfo("°C", "UTCI na hora mais fria do EPW"),
        "utci_conforto_local": CampoInfo("%", "utci_conforto com o vento local (módulo vento)"),
        "utci_calor_local": CampoInfo("%", "utci_calor com o vento local (módulo vento)"),
        "utci_frio_local": CampoInfo("%", "utci_frio com o vento local (módulo vento)"),
        "utci_hora_local": CampoInfo("°C", "utci_hora com o vento local (módulo vento)"),
        "utci_hora_quente_local": CampoInfo("°C", "utci_hora_quente com o vento local"),
        "utci_hora_fria_local": CampoInfo("°C", "utci_hora_fria com o vento local"),
        "temp_superficie": CampoInfo("°C", "temperatura da superfície do chão do entorno na hora termico.utci_hora"),
    }

    def campos(self, cena: CenaLote, cache, nomes: set[str], nivel: str = "padrao"):
        """UTCI por pessoa; o sub-triângulo é desenhado no chão (+ 0,1 m), não na altura da pessoa."""
        cfg = NIVEIS[nivel]
        r = {}
        if "temp_superficie" in nomes:
            nomes = set(nomes) - {"temp_superficie"}
            t, s = self._superficie(cena, cache, cfg, extras=True)
            if s is None:
                z = torch.zeros(0)
                r["temp_superficie"] = Campo("°C", torch.zeros(0, 3, 3), z, z, z.long(), z.long())
            else:
                r["temp_superficie"] = Campo("°C", s[4].double().cpu(), t.double().cpu(), s[2].double().cpu(),
                                             s[3].long().cpu(), s[5].long().cpu())
        ss = {loc: self._utci_sensores(cena, cache, cfg, extras=True, local=loc, nivel=nivel)
              for loc in {n.endswith("_local") for n in nomes}}
        for nome in nomes:
            s = ss[nome.endswith("_local")]
            unid = self.campos_info[nome].unidade
            if s is None:
                z = torch.zeros(0)
                r[nome] = Campo(unid, torch.zeros(0, 3, 3), z, z, z.long(), z.long())
                continue
            faixas, area, var, tri, rot = s
            chave = nome[len("utci_"):].removesuffix("_local")
            r[nome] = Campo(unid, tri.double().cpu(), faixas[chave].double(),
                            area.double().cpu(), var.long().cpu(), rot.long().cpu())
        return r

    def precisa(self, metricas):
        r = {}
        if metricas & (_RC_CLIM | _RC_LIVRE):
            r["sol_luz"] = {"da"}
        if "balanco_zero" in metricas:
            r.setdefault("sol_luz", set()).add("fv")
        return r

    def avaliar(self, cena: CenaLote, cache, metricas: set[str], nivel: str = "padrao"):
        cfg = NIVEIS[nivel]
        r = {}
        if metricas & (_GEO | {"ganho_solar_piso"}):
            r.update(self._geometria(cena))
        if metricas & _GANHO:
            r.update(self._ganho(cena, cache, cfg, r))
        if metricas & _UTCI:
            r.update(self._utci(cena, cache, cfg))
        if metricas & _UTCI_LOCAL:
            r.update(self._utci(cena, cache, cfg, local=True, nivel=nivel))
        if metricas & _SUPERFICIE:
            t, s = self._superficie(cena, cache, cfg)
            r["temp_superficie"] = (torch.full((cena.n,), float("nan"), dtype=torch.float64) if s is None
                                    else media_por_variante(t.double().cpu(), s[3], cena.n, s[2].double()))
        if metricas & (_RC_CLIM | _RC_LIVRE):
            r.update(self._rc(cena, cache, cfg, metricas))
        if metricas & _CONSTR:
            r.update(self._construcoes(cena))
        return {m: r[m].to(cena.device) for m in metricas}

    # ------------------------------------------------------------------ modelo RC
    def _rc(self, cena, cache, cfg, metricas, programa: rc.Programa = PROGRAMA):
        dev = cena.device
        geo = zona.geometria_rc(cena)
        irr = zona.irradiancias(cena, cache, cfg)
        da = cache.resultados.get("sol_luz.da")
        fator_luz = None if da is None else torch.nan_to_num(da.double().cpu(), nan=0.0) / 100
        memo = {}
        conjuntos = []
        for v, grupos in zip(cena.variantes, geo["chaves"]):
            # 4g2: construções de cada variante (padrão = brasileiras); 4g3: + grupos de faces
            chave = (tuple(sorted((v.construcoes or {}).items())), tuple(grupos))
            if chave not in memo:
                memo[chave] = rc.conjunto_de(dict(chave[0]), grupos=chave[1])
            conjuntos.append(memo[chave])
        z = rc.montar_zonas(geo, cena.clima, programa, irr, fator_luz, device=dev, conjuntos=conjuntos)
        h = z.u_com.shape[1]
        aq = torch.full((h,), programa.aquecimento, dtype=torch.float64, device=dev)
        rf = torch.full((h,), programa.resfriamento, dtype=torch.float64, device=dev)
        af = z.area_piso.clamp(min=1e-9)
        r = {}
        if metricas & _RC_CLIM:
            s = rc.simular(z, aq, rf, True)
            e_aq = s["phi_hc"].clamp(min=0).sum(1) / 1000      # kWh/ano
            e_rf = -s["phi_hc"].clamp(max=0).sum(1) / 1000
            luz = z.info["luz_w"].sum(1) / 1000
            equip = z.info["equip_w"].sum(1) / 1000
            consumo = e_aq / programa.cop_aquecimento + e_rf / programa.cop_resfriamento + luz + equip
            r.update(carga_aquecimento=e_aq / af, carga_resfriamento=e_rf / af,
                     carga_termica=(e_aq + e_rf) / af, eui=consumo / af, consumo=consumo)
            if "balanco_zero" in metricas:
                fv = torch.nan_to_num(cache.resultados["sol_luz.fv"].double().to(dev), nan=0.0)
                r["balanco_zero"] = fv - consumo
            if "ppd" in metricas:
                occ = rc.ocupacao(programa).bool().to(dev)
                ta = s["t_ar"][:, occ]
                tr = 2 * s["t_op"][:, occ] - ta
                rh = ci.umidade_interna(cena.clima, s["t_ar"])[:, occ]
                clo = ci.clo_horario(cena.clima).to(dev)[occ][None, :]
                _, ppd = ci.pmv_ppd(ta, tr, 0.1, rh, 1.1, clo)
                r["ppd"] = ppd.mean(1)
        if metricas & _RC_LIVRE:
            s = rc.simular(z, aq, rf, False)
            neutra = ci.neutra_ashrae55(ci.prevalente_mensal(cena.clima))
            a = ci.adaptativo(s["t_op"], neutra, rc.ocupacao(programa))
            r.update(conforto_adaptativo=a["conforto"], graus_hora_calor=a["calor"],
                     graus_hora_frio=a["frio"])
        return r

    # ------------------------------------------------------------------ 4g5: construções e norma
    def _construcoes(self, cena):
        """Propriedades das construções de cada variante (padrão = brasileiras) e NBR 15575.
        Opções em cena.opcoes["termico"]: "zona_bioclimatica" (1–8 ou 1R…6B; padrão "1",
        Curitiba) e "h_ventilacao_atico_cm" (FT da cobertura nas zonas quentes)."""
        from arara.nucleo import normas

        op = dict((getattr(cena, "opcoes", None) or {}).get("termico") or {})
        zona_b = str(op.get("zona_bioclimatica", normas.ZONA_PADRAO))
        h_vent = op.get("h_ventilacao_atico_cm")
        nomes = ("u_parede", "ct_parede", "atraso_parede", "alfa_parede", "u_cobertura",
                 "alfa_cobertura", "u_vidro", "nbr15575_simplificado", "nbr15575_folga")
        if not cena.variantes:
            return {n: torch.zeros(cena.n, dtype=torch.float64) for n in nomes}
        bib = rc._biblioteca()
        geo = zona.geometria_rc(cena)
        memo, linhas = {}, []
        for i, v in enumerate(cena.variantes):
            ids = dict(v.construcoes or {})
            # 4g3: grupos de faces com construção própria, ponderados pela área
            par = [(bib.construcao(ids.get("parede", bib.padroes["parede"])), float(geo["parede"][i]))]
            cob = [(bib.construcao(ids.get("cobertura", bib.padroes["cobertura"])), float(geo["cobertura"][i]))]
            for k in geo["chaves"][i]:
                tipo, _, cid = k.partition(":")
                (par if tipo == "parede" else cob).append((bib.construcao(cid), float(geo["grupos"][k][i])))
            chave = (tuple(sorted(ids.items())), tuple((c.id, round(a, 6)) for c, a in par + cob))
            if chave not in memo:
                ver = normas.verificar_grupos(par, cob, zona_b, rc.ALFA_PADRAO, h_vent)
                a_tot = sum(a for _, a in par if a > 0)
                atraso = (sum(c.atraso_nbr() * a for c, a in par if a > 0) / a_tot) if a_tot > 0 \
                    else par[0][0].atraso_nbr()
                conj = rc.conjunto_de(ids)
                memo[chave] = (ver.u_parede, ver.ct_parede, atraso, ver.alfa_parede,
                               ver.u_cobertura, ver.alfa_cobertura, conj.u_vidro,
                               float(ver.ok), ver.folga())
            linhas.append(memo[chave])
        nomes = ("u_parede", "ct_parede", "atraso_parede", "alfa_parede", "u_cobertura",
                 "alfa_cobertura", "u_vidro", "nbr15575_simplificado", "nbr15575_folga")
        t = torch.tensor(linhas, dtype=torch.float64).reshape(len(linhas), len(nomes))
        return {n: t[:, i] for i, n in enumerate(nomes)}

    # ------------------------------------------------------------------ geometria
    def _geometria(self, cena):
        e = [envoltoria(v) for v in cena.variantes]
        area = torch.stack([x["area"] for x in e])
        vol = torch.stack([x["volume"] for x in e])
        parede = torch.stack([x["parede"] for x in e])   # (V, 4)
        vidro = torch.stack([x["vidro"] for x in e])

        def razao(a, b):
            return torch.where(b > 0, a / b.clamp(min=1e-30) * 100, torch.zeros_like(a))

        r = {"compacidade": torch.where(vol > 0, area / vol.clamp(min=1e-30),
                                        torch.full_like(area, float("nan"))),
             "area_envoltoria": area, "volume": vol,
             "wwr": razao(vidro.sum(1), parede.sum(1)),
             "_area_piso": torch.stack([x["area_piso"] for x in e])}
        for i, o in enumerate(ORIENTACOES):
            r[f"wwr_{o}"] = razao(vidro[:, i], parede[:, i])
        return r

    # ------------------------------------------------------------------ ganho solar
    def _ganho(self, cena, cache, cfg, geo):
        n = cena.n
        r = {k: torch.zeros(n, dtype=torch.float64) for k in _GANHO}
        s = SOL_LUZ._sensores(cena, ("vidro",), cfg["grade_ext"], DESLOC_EXTERNO)
        if s is not None:
            m = SOL_LUZ._matriz(cena, cache, cfg["mf"], False)
            ceu_dir = cache.obter(("ceu_dir", id(cena.clima), cfg["mf"]), lambda: motor_a.ceu_direcional(m))
            pts, nrm, area, var = s
            rad = motor_a.radiacao_incidente(cena.raios(), pts, nrm, ceu_dir, variante=var).double().cpu()
            fs = torch.tensor([v.fator_solar for v in cena.variantes], dtype=torch.float64)[var]
            ganho = rad * fs
            r["ganho_solar"] = soma_por_variante(ganho * area.double(), var, n)
            o = orientacao(nrm.double())
            for i, nome in enumerate(ORIENTACOES):
                sel = o == i
                med = media_por_variante(ganho[sel], var[sel], n, area.double()[sel])
                r[f"ganho_solar_{nome}"] = torch.nan_to_num(med, nan=0.0)
        piso = geo.get("_area_piso") if geo else None
        if piso is None:
            piso = torch.stack([envoltoria(v)["area_piso"] for v in cena.variantes])
        r["ganho_solar_piso"] = torch.where(piso > 0, r["ganho_solar"] / piso.clamp(min=1e-30),
                                            torch.full_like(piso, float("nan")))
        return r

    # ------------------------------------------------------------------ UTCI
    def _pessoas(self, cena, grade, extras=False):
        """Pessoas sobre as faces de entorno voltadas para cima (ponto a 0,92 m).
        Com extras também (triângulos no chão + 0,1 m, rótulos) para o campo."""
        pts, area, var, tri, rot = [], [], [], [], []
        for i, v in enumerate(cena.variantes):
            fs = cena.faces_com(i, "entorno")
            if fs.numel() == 0:
                continue
            s = sensores_de_malha(v.vertices, v.faces[fs], grade)
            cima = s.normais[:, 2] > 0.5
            p = s.pontos[cima].clone()
            p[:, 2] += ALTURA_PESSOA
            pts.append(p)
            area.append(s.areas[cima])
            var.append(torch.full((int(cima.sum()),), i))
            if extras:
                tri.append(triangulos_de_sensores(v.vertices, v.faces[fs], grade, DESLOC_EXTERNO)[cima])
                rot.append(v.rotulos[fs][s.face][cima])
        if not pts or sum(p.shape[0] for p in pts) == 0:
            return None
        r = (torch.cat(pts), torch.cat(area), torch.cat(var))
        return r + (torch.cat(tri), torch.cat(rot)) if extras else r

    def _rho_chao(self, cena, grade):
        """4g4: (S,) refletância solar do chão sob cada pessoa (mesma ordem de `_pessoas`): a do
        acabamento da face ("rho_solo", senão 1 − α) ou ce.RHO_PISO (0,25, o padrão do Ladybug).
        None se nenhuma variante tem acabamento (todas com o padrão)."""
        if not any(v.acabamento_face is not None for v in cena.variantes):
            return None
        bib = rc._biblioteca()

        def rho(i):
            a = bib.acabamentos[i]
            return float(a.get("rho_solo", 1 - float(a["alfa"])))
        out = []
        for i, v in enumerate(cena.variantes):
            fs = cena.faces_com(i, "entorno")
            if fs.numel() == 0:
                continue
            s = sensores_de_malha(v.vertices, v.faces[fs], grade)
            cima = s.normais[:, 2] > 0.5
            r = torch.full((v.faces.shape[0],), ce.RHO_PISO, dtype=torch.float64)
            if v.acabamento_face is not None:
                tab = torch.tensor([rho(a) for a in v.acabamentos_face] + [ce.RHO_PISO], dtype=torch.float64)
                r = tab[v.acabamento_face.cpu()]          # −1 → último = padrão
            out.append(r[fs.cpu()][s.face.cpu()][cima.cpu()])
        return torch.cat(out) if out else None

    def _pele_chao(self, cena, rotulos_sensores):
        """(α, ε) por sensor do chão: do acabamento da face (4g4) ou os padrões (α = 1 − ce.RHO_PISO)."""
        bib = rc._biblioteca() if any(v.acabamento_face is not None for v in cena.variantes) else None
        alfa, eps = [], []
        for v, (fs, face) in rotulos_sensores:
            a = torch.full((v.faces.shape[0],), 1 - ce.RHO_PISO, dtype=torch.float64)
            e = torch.full((v.faces.shape[0],), superficie.EPS_PADRAO, dtype=torch.float64)
            if v.acabamento_face is not None and bib is not None:
                ac = [bib.acabamentos[i] for i in v.acabamentos_face]
                ta = torch.tensor([1 - float(x.get("rho_solo", 1 - float(x["alfa"]))) for x in ac]
                                  + [1 - ce.RHO_PISO], dtype=torch.float64)
                te = torch.tensor([float(x.get("epsilon", superficie.EPS_PADRAO)) for x in ac]
                                  + [superficie.EPS_PADRAO], dtype=torch.float64)
                a, e = ta[v.acabamento_face.cpu()], te[v.acabamento_face.cpu()]
            alfa.append(a[fs.cpu()][face.cpu()])
            eps.append(e[fs.cpu()][face.cpu()])
        return torch.cat(alfa), torch.cat(eps)

    def _superficie(self, cena, cache, cfg, extras=False):
        """((S,) °C da superfície do chão na hora termico.utci_hora, sensores (pontos, normais, áreas, variante
        [, triângulos, rótulos])); (None, None) sem chão. Ver superficie.py."""
        pts, nrm, area, var, tri, rot, quem = [], [], [], [], [], [], []
        for i, v in enumerate(cena.variantes):
            fs = cena.faces_com(i, "entorno")
            if fs.numel() == 0:
                continue
            s = sensores_de_malha(v.vertices, v.faces[fs], cfg["grade_ext"], DESLOC_EXTERNO)
            cima = s.normais[:, 2] > 0.5
            if not bool(cima.any()):
                continue
            pts.append(s.pontos[cima])
            nrm.append(s.normais[cima])
            area.append(s.areas[cima])
            var.append(torch.full((int(cima.sum()),), i))
            quem.append((v, (fs, s.face[cima])))
            if extras:
                tri.append(triangulos_de_sensores(v.vertices, v.faces[fs], cfg["grade_ext"], DESLOC_EXTERNO)[cima])
                rot.append(v.rotulos[fs][s.face][cima])
        if not pts:
            return None, None
        p, n, a, va = torch.cat(pts), torch.cat(nrm), torch.cat(area), torch.cat(var)
        alfa, eps = self._pele_chao(cena, quem)
        c = cena.clima
        sol, _ = SOL_LUZ._clima(cena, cache, 1)
        ceu = cache.obter(("ceu", 1), lambda: criar_ceu(1))
        h_alvo = horas_utci(c, getattr(cena, "opcoes", None))["hora"]
        h0 = max(0, h_alvo - superficie.DIAS_AQUECIMENTO * 24)
        horas = torch.arange(h0, h_alvo + 1)
        raios = cena.raios()
        vis = torch.zeros(p.shape[0], horas.numel(), dtype=torch.bool, device=raios.device)
        dia = (sol.altitude[horas] > 0).nonzero().flatten()
        if dia.numel():
            vis[:, dia.to(raios.device)] = motor_a.visibilidade_sol(raios, p, n, sol.vetores[horas[dia]], variante=va)
        svf = motor_a.ceu_visivel(raios, p, n, ceu, variante=va)
        q, l_in, ta, hc = superficie.forcantes(c, sol.altitude, horas, vis, svf, alfa)
        t = superficie.simular(q, l_in, ta, hc, eps)[:, -1]
        s = (p, n, a, va) + ((torch.cat(tri), torch.cat(rot)) if extras else ())
        return t, s

    def _utci(self, cena, cache, cfg, local=False, nivel="padrao"):
        n = cena.n
        suf = "_local" if local else ""
        s = self._utci_sensores(cena, cache, cfg, local=local, nivel=nivel)
        if s is None:
            return {k + suf: torch.full((n,), float("nan"), dtype=torch.float64) for k in _UTCI}
        faixas, area, var = s
        return {f"utci_{k}{suf}": media_por_variante(v, var, n, area.double()) for k, v in faixas.items()}

    def _utci_sensores(self, cena, cache, cfg, extras=False, local=False, nivel="padrao"):
        """({conforto, calor, frio}: % das horas por pessoa, {hora, hora_quente, hora_fria}: UTCI em °C
        nessas horas; área, variante[, triângulos, rótulos]).
        `local` (5a4): o vento de cada pessoa × hora vem do módulo vento (K do setor da hora × vento local a
        10 m, levado a 10 m pelo fator do UTCI); calmaria = vento do EPW."""
        s = self._pessoas(cena, cfg["grade_ext"], extras)
        if s is None:
            return None
        pts, area, var = s[:3]
        rho_chao = self._rho_chao(cena, cfg["grade_ext"])
        c = cena.clima
        sol, _ = SOL_LUZ._clima(cena, cache, 1)
        ceu = cache.obter(("ceu", 1), lambda: criar_ceu(1))
        coef = cache.obter(("utci_coef", id(c)), lambda: ce.utci_coeficientes(
            c["temp_bulbo_seco"], c["vento_velocidade"], c["umidade_relativa"]).float().to(cena.device))
        dia = (sol.altitude > 0).nonzero().flatten()
        ta = c["temp_bulbo_seco"]
        if local:
            from arara.modulos.vento.modulo import VENTO
            rs, K, v10l = VENTO.vento_pessoas(cena, cache, nivel, pts, var)
            c2 = cache.obter(("utci_coef_vento", id(c)), lambda: ce.utci_coef_vento(ta, c["umidade_relativa"]))
            setor = rs.setor.long()
            v_epw = c["vento_velocidade"].double()
        raios = cena.raios()
        h_sel = horas_utci(c, getattr(cena, "opcoes", None))
        faixas = {k: [] for k in ("conforto", "calor", "frio", *h_sel)}
        for i in range(0, pts.shape[0], LOTE_PESSOAS):
            sl = slice(i, i + LOTE_PESSOAS)
            ceu_exp, vis_sol = ce.exposicao(raios, pts[sl], var[sl], ceu.vetores_raio,
                                            ceu.angulo_solido, sol.vetores[dia])
            corpo = torch.zeros(ceu_exp.shape[0], ta.shape[0], device=raios.device)
            corpo[:, dia.to(raios.device)] = vis_sol.float()
            mrt = ce.mrt_externa(ta, c["rad_infravermelha_horiz"], c["dhi"], c["dni"],
                                 sol.altitude, ceu_exp, corpo,
                                 ce.RHO_PISO if rho_chao is None else rho_chao[sl])
            if local:
                dev = mrt.device
                kh = K[:, sl].to(dev)[setor.clamp(min=0).to(dev)].T                  # (B, H)
                vel = torch.where((setor >= 0).to(dev), kh * (v10l.to(dev) * ce.FATOR_10M), v_epw.to(dev))
                u = ce.utci_vento_delta(c2.to(dev), vel, mrt.double() - ta.to(dev).double())
            else:
                u = ce.utci_de_delta(coef, mrt - ta.to(mrt))
            for k, val in ce.faixas_utci(u).items():
                faixas[k].append(val.cpu())
            for k, h in h_sel.items():
                faixas[k].append(u[:, h].double().cpu())
        faixas = {k: torch.cat(v) for k, v in faixas.items()}
        return (faixas, area, var) + tuple(s[3:])


def horas_utci(clima, opcoes) -> dict[str, int]:
    """Horas (0–8759) do UTCI numa hora: a pedida em opcoes["termico"]["utci_hora"] (padrão: a mais
    quente), a mais quente e a mais fria do EPW (temperatura de bulbo seco)."""
    ta = clima["temp_bulbo_seco"]
    quente, fria = int(torch.argmax(ta)), int(torch.argmin(ta))
    h = ((opcoes or {}).get("termico") or {}).get("utci_hora")
    h = quente if h is None else int(h)
    if not 0 <= h < ta.shape[0]:
        raise ValueError(f"termico.utci_hora deve estar entre 0 e {ta.shape[0] - 1}, não {h}")
    return {"hora": h, "hora_quente": quente, "hora_fria": fria}


TERMICO = registrar(Termico())
