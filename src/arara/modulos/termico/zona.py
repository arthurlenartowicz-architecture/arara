"""Da CenaLote para as entradas do modelo RC: áreas por tipo e radiação horária (motor A)."""
from __future__ import annotations

import torch

from arara.modulos.sol_luz import motor_a
from arara.modulos.sol_luz.modulo import DESLOC_EXTERNO, SOL_LUZ
from arara.modulos.termico.envoltoria import envoltoria
from arara.nucleo.cena import CODIGO
from arara.nucleo.geometria import normais_e_areas

TIPOS = ("parede", "cobertura", "vidro")
ROT_TIPO = {"fachada": "parede", "cobertura": "cobertura"}   # rótulo da face → tipo de construção


def grupos_de(v, bib=None) -> tuple[list[str], torch.Tensor]:
    """4g3: grupos de construção da variante. (chaves "tipo:id" na ordem de aparição, (F,) índice
    do grupo de cada face, −1 = a construção do elemento). Faces com a mesma construção do
    elemento não viram grupo; só paredes opacas (fachada) e coberturas aceitam construção própria."""
    nf = v.faces.shape[0]
    sem = torch.full((nf,), -1, dtype=torch.long)
    if v.construcao_face is None or not v.construcoes_face:
        return [], sem
    if bib is None:
        from arara.modulos.termico import rc
        bib = rc._biblioteca()
    base = dict(v.construcoes or {})
    chaves, idx = [], sem.clone()
    cod_rot = {CODIGO[r]: t for r, t in ROT_TIPO.items()}
    for j, cid in enumerate(v.construcoes_face):
        m = v.construcao_face.cpu() == j
        if not m.any():
            continue
        rots = set(v.rotulos.cpu()[m].tolist())
        tipos = {cod_rot.get(r) for r in rots}
        if None in tipos or len(tipos) != 1:
            raise ValueError(f"construção {cid!r} por face só vale em faces de fachada (opaca) ou "
                             "cobertura, uma de cada vez")
        tipo = tipos.pop()
        con = bib.construcao(cid)
        if con.tipo != tipo:
            raise ValueError(f"{cid} é {con.tipo}, mas está em faces de {tipo}")
        if cid == base.get(tipo, bib.padroes[tipo]):
            continue
        chave = f"{tipo}:{cid}"
        if chave not in chaves:
            chaves.append(chave)
        idx[m] = chaves.index(chave)
    return chaves, idx


def geometria_rc(cena, piso_base: str = "solo") -> dict[str, torch.Tensor]:
    """(V,) áreas em m². Piso na cota da base = no solo (piso_base="solo") ou adiabático
    ("adiabatico", ex.: pavimento sobre outro climatizado); pisos acima = lajes internas
    (duas faces na sala: área contada 2×).
    `piso_interno` = área de FACES: no RC cada face fica com a parte da laje acima do plano
    neutro (rc.plano_neutro), então a massa de cada laje conta uma vez."""
    out = {k: [] for k in ("parede", "vidro", "cobertura", "solo", "piso_interno", "area_piso",
                           "volume", "fs", "altura_parede", "altura_cobertura")}
    por_var = []                       # 4g3: {chave do grupo: área} de cada variante
    for v in cena.variantes:
        vert = v.vertices.double()
        e = envoltoria(v)
        chaves, gidx = grupos_de(v)

        def area(rot):
            m = (v.rotulos == CODIGO[rot]) & (gidx.to(v.rotulos.device) < 0)
            f = v.faces[m]
            return normais_e_areas(vert, f)[1].sum() if f.numel() else torch.tensor(0.0, dtype=torch.float64)

        ag = {}
        for j, k in enumerate(chaves):
            f = v.faces[gidx.to(v.faces.device) == j]
            ag[k] = normais_e_areas(vert, f)[1].sum()
        por_var.append(ag)

        def altura(*rots):  # altura média (ponderada pela área) acima da base do prédio
            m = torch.zeros_like(v.rotulos, dtype=torch.bool)
            for r in rots:
                m |= v.rotulos == CODIGO[r]
            f = v.faces[m]
            if not f.numel():
                return torch.tensor(1.0, dtype=torch.float64)
            a = normais_e_areas(vert, f)[1]
            return (vert[f, 2].mean(1) * a).sum() / a.sum().clamp(min=1e-30) - z0

        fp = v.faces[v.rotulos == CODIGO["piso"]]
        env = v.faces[(v.rotulos == CODIGO["fachada"]) | (v.rotulos == CODIGO["vidro"])
                      | (v.rotulos == CODIGO["cobertura"])]
        z0 = vert[env.flatten(), 2].min() if env.numel() else torch.tensor(0.0, dtype=torch.float64)
        base = interno = torch.tensor(0.0, dtype=torch.float64)
        if fp.numel():
            env = v.faces[(v.rotulos == CODIGO["fachada"]) | (v.rotulos == CODIGO["vidro"])
                          | (v.rotulos == CODIGO["cobertura"])]
            z_base = vert[env.flatten(), 2].min() if env.numel() else vert[fp.flatten(), 2].min()
            a = normais_e_areas(vert, fp)[1]
            na_base = (vert[fp, 2].mean(1) - z_base).abs() < 0.05
            base, interno = a[na_base].sum(), 2 * a[~na_base].sum()
        out["altura_parede"].append(altura("fachada", "vidro"))
        out["altura_cobertura"].append(altura("cobertura"))
        out["parede"].append(area("fachada"))
        out["vidro"].append(area("vidro"))
        out["cobertura"].append(area("cobertura"))
        out["solo"].append(base if piso_base == "solo" else torch.tensor(0.0, dtype=torch.float64))
        out["piso_interno"].append(interno + (base if piso_base != "solo" else 0.0))
        out["area_piso"].append(e["area_piso"])
        out["volume"].append(e["volume"])
        out["fs"].append(torch.tensor(float(v.fator_solar), dtype=torch.float64))
    r = {k: torch.stack(v) for k, v in out.items()}
    todas = list(dict.fromkeys(k for ag in por_var for k in ag))
    r["grupos"] = {k: torch.stack([ag.get(k, torch.tensor(0.0, dtype=torch.float64)) for ag in por_var])
                   for k in todas}
    r["chaves"] = [tuple(ag) for ag in por_var]     # grupos de cada variante, na ordem
    return r


def irradiancias(cena, cache, cfg) -> dict[str, torch.Tensor]:
    """(V, H) W: Σ área · irradiância nas paredes opacas, coberturas e vidros (vidros já com
    o fator angular do vidro duplo). Céu horário do mesmo nível do sol_luz."""
    n = cena.n
    m = SOL_LUZ._matriz(cena, cache, cfg["mf"], False)
    ceu = cache.obter(("ceu_horario", id(cena.clima), cfg["mf"]),
                      lambda: motor_a.ceu_direcional_horario(m))
    # 4g3: faces com construção própria somam no canal do seu grupo ("tipo:id")
    gr = [grupos_de(v) for v in cena.variantes]
    todas = list(dict.fromkeys(k for ch, _ in gr for k in ch))
    canais = list(TIPOS) + todas
    nc = len(canais)
    pts, nrm, area, grupo, ang = [], [], [], [], []
    var_todas = []
    for t, rot in enumerate(TIPOS):
        s = SOL_LUZ._sensores(cena, ("fachada",) if rot == "parede" else (rot,),
                              cfg["grade_ext"], DESLOC_EXTERNO, com_face=True)
        if s is None:
            continue
        canal = torch.full_like(s[3], t)
        if todas and rot != "vidro":
            for i, (ch, gidx) in enumerate(gr):
                if not ch:
                    continue
                sel = s[3] == i
                g = gidx[s[4][sel]]
                glob = torch.tensor([len(TIPOS) + todas.index(k) for k in ch], dtype=torch.long)
                canal[sel] = torch.where(g >= 0, glob[g.clamp(min=0)], canal[sel])
        pts.append(s[0]); nrm.append(s[1]); area.append(s[2])
        grupo.append(s[3] * nc + canal)
        ang.append(torch.full((s[0].shape[0],), rot == "vidro"))
        var_todas.append(s[3])
    h = m.total.shape[1]
    if not pts:
        return {k: torch.zeros(n, h, dtype=torch.float64) for k in canais} | {
            "vidro_direta": torch.zeros(n, h, dtype=torch.float64)}
    irr = motor_a.irradiancia_agregada(cena.raios(), torch.cat(pts), torch.cat(nrm), torch.cat(area),
                                       torch.cat(grupo), n * nc, ceu,
                                       variante=torch.cat(var_todas), fator_angular=torch.cat(ang))
    irr = irr.reshape(n, nc, h)
    saida = {k: irr[:, i] for i, k in enumerate(canais)}
    # parte direta (sol) nos vidros: vai para o piso; o difuso se espalha
    sel = torch.cat(ang)
    if sel.any():
        ceu_dir = cache.obter(("ceu_horario_dir", id(cena.clima), cfg["mf"]),
                              lambda: motor_a.ceu_direcional_horario(m, componente="direta"))
        var_v = torch.cat(var_todas)[sel]
        saida["vidro_direta"] = motor_a.irradiancia_agregada(
            cena.raios(), torch.cat(pts)[sel], torch.cat(nrm)[sel], torch.cat(area)[sel], var_v, n,
            ceu_dir, variante=var_v, fator_angular=torch.ones(int(sel.sum()), dtype=torch.bool))
    else:
        saida["vidro_direta"] = torch.zeros(n, h, dtype=torch.float64)
    return saida
