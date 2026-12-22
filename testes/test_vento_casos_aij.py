"""Interface comum dos casos do AIJ (issue #21): `aij.CasoAIJ`, `aij.caso`, e o túnel e o pós-processamento
recebendo o caso. Roda na CPU (o túnel é montado na CPU; a simulação não roda). O caso A tem de dar exatamente o
mesmo de antes: conferido em 20/12 contra o código anterior (geometria, entrada, caixa, pontos e notas iguais bit a
bit em b/10 e b/16, domínio padrão e reduzido); aqui fica o mesmo critério contra as funções soltas do caso A."""
import dataclasses

import numpy as np
import pytest
import torch

from arara.modulos.vento import aij, dominio, tunel_warp


@pytest.fixture
def na_cpu(monkeypatch):
    m = dominio.montar_tunel
    monkeypatch.setattr(dominio, "montar_tunel", lambda *a, **k: m(*a, **{**k, "device": "cpu"}))
    monkeypatch.setattr(dominio, "MARGENS", {**dominio.MARGENS, "antes": 3.0, "depois": 8.0, "lados": 3.0,
                                             "altura": 4.0})


def _medias(caixa, semente=1):
    i0, i1, j0, j1, k1 = caixa
    g = torch.Generator().manual_seed(semente)
    return {h: torch.randn((k1, j1 - j0, i1 - i0, 3), generator=g) for h in ("total", "metade1", "metade2")}


def test_caso_por_nome():
    assert aij.caso() is aij.CASO_A
    assert aij.caso("a") is aij.CASO_A and aij.caso(aij.CASO_A) is aij.CASO_A
    with pytest.raises(NotImplementedError):
        aij.caso("G")                       # planejado, ainda sem dados
    with pytest.raises(KeyError):
        aij.caso("H")                       # dispersão, fora da frente do vento
    assert aij.CASO_A.sufixo() == ""
    assert dataclasses.replace(aij.CASO_A, nome="B").sufixo() == "_casoB"


def test_caso_a_igual_as_funcoes_soltas():
    c = aij.CASO_A
    for x, y in zip(c.geometria(aij.B_PADRAO), aij.predio(aij.B_PADRAO)):
        np.testing.assert_array_equal(x, y)
    e, e0 = c.entrada(aij.B_PADRAO), aij.entrada_medida(aij.B_PADRAO)
    assert e.keys() == e0.keys() and all(np.array_equal(e[k], e0[k]) for k in e)
    p, p0 = c.pontos(), aij.pontos()
    assert p.keys() == p0.keys() == {"vertical", "z0125", "z125"}
    assert all(np.array_equal(p[k][col], p0[k][col]) for k in p for col in p[k])
    assert c.u_h_tunel == aij.U_H_TUNEL and c.caixa_b == tunel_warp.CAIXA_B and c.direcao == 270.0
    assert c.tabela_entrada()["z_b"][-1] == pytest.approx(7.5, abs=0.5)


def test_tunel_e_pos_processamento_do_a_sem_mudanca(na_cpu):
    t0 = tunel_warp.tunel_aij(predio=True, passo=1.0)
    t = tunel_warp.tunel_aij(predio=True, passo=1.0, caso="A")
    assert t.forma == t0.forma and t.origem == t0.origem and torch.equal(t.solido, t0.solido)
    cx = tunel_warp.caixa_medias(t, "A")
    assert cx == tunel_warp.caixa_medias(t0)
    med = _medias(cx)
    r0, r = tunel_warp.pos_predio(t0, med, cx), tunel_warp.pos_predio(t, med, cx, "A")
    for k in r0["pontos"]:
        for h in r0["pontos"][k]:
            np.testing.assert_array_equal(r["pontos"][k][h], r0["pontos"][k][h])
    for h in med:
        assert tunel_warp.notas(r["pontos"], h, "A") == tunel_warp.notas(r0["pontos"], h)
    assert set(tunel_warp.notas(r["pontos"])["gousseau"]) == {"U", "V", "W"}


def test_caso_sem_simetria_nao_espelha(na_cpu):
    """Um caso assimétrico (ex.: prédio com vento oblíquo) usa só o ponto medido, sem a média com o espelho."""
    sem = dataclasses.replace(aij.CASO_A, nome="X", simetria_y=False)
    t = tunel_warp.tunel_aij(predio=True, passo=1.0, caso=sem)
    cx = tunel_warp.caixa_medias(t, sem)
    med = _medias(cx, 2)
    r = tunel_warp.pos_predio(t, med, cx, sem)
    from types import SimpleNamespace
    i0, i1, j0, j1, k1 = cx
    sub = SimpleNamespace(passo=t.passo, forma=(i1 - i0, j1 - j0, k1),
                          origem=(t.origem[0] + i0 * t.passo, t.origem[1] + j0 * t.passo, t.origem[2]))
    p = sem.pontos()["z125"]
    xyz = np.stack([p["x_b"], p["y_b"], p["z_b"]], 1) * aij.B_PADRAO
    direto = aij.interpolar(med["total"].permute(3, 2, 1, 0), sub, xyz) / float(t.perfil(2 * aij.B_PADRAO))
    np.testing.assert_allclose(r["pontos"]["z125"]["total"], direto, rtol=1e-12)


def test_notas_sem_corte_vertical(na_cpu):
    """Caso só com pontos horizontais: a nota de Gousseau fica sem W (e sem erro)."""
    so_h = dataclasses.replace(aij.CASO_A, nome="Y", conjuntos={"z0125": aij.ABAS["z0125"]}, verticais=())
    t = tunel_warp.tunel_aij(predio=True, passo=1.0, caso=so_h)
    cx = tunel_warp.caixa_medias(t, so_h)
    r = tunel_warp.pos_predio(t, _medias(cx), cx, so_h)
    n = tunel_warp.notas(r["pontos"], "total", so_h)
    assert set(n["gousseau"]) == {"U", "V"} and "U_0125" in n["antigo"]


# ------------------------------------------------------------------------------------------------------------
# Casos B a F montados dos dados limpos (aij_casos)

def test_nomes_dos_casos_limpos():
    from arara.modulos.vento import aij_casos
    n = aij_casos.nomes()
    assert n[0] == "B" and len(aij_casos.nomes("C")) == 9 and len(aij_casos.nomes("D")) == 3
    assert len(aij_casos.nomes("E")) == 32 and len(n) == 1 + 9 + 3 + 32 + 16
    with pytest.raises(KeyError):
        aij.caso("C")                       # vários arranjos: tem de escolher um


def test_caso_b_geometria_pontos_e_entrada():
    c = aij.caso("B")
    v, _ = c.geometria(aij.B_PADRAO)
    np.testing.assert_allclose(v.min(0), [-2.5, -10.0, 0.0])      # 0,05 × 0,20 × 0,20 m com L = H/2 = 0,1 m
    np.testing.assert_allclose(v.max(0), [2.5, 10.0, 20.0])
    p = c.pontos()["split_fibre"]
    assert len(p["x_b"]) == 224 and c.simetria_y and c.verticais == ()
    assert c.u_h_tunel == pytest.approx(5.133)                     # U da entrada a z = H
    e = c.entrada(aij.B_PADRAO)
    assert e["uw"][0] < 0 and e["z"][-1] == pytest.approx(100.0)    # 1 m = 5H = 10 L = 100 m


def test_giro_da_direcao_poe_o_vento_em_x():
    """D a 45°: o vento (cos 45°, +sen 45°) vira +x; a torre (centro) fica no lugar e os pontos giram junto."""
    from arara.modulos.vento import aij_casos
    c0, c45 = aij.caso("D-0"), aij.caso("D-45")
    p0, p45 = c0.pontos()["thermistor"], c45.pontos()["thermistor"]
    r0 = np.hypot(p0["x_b"], p0["y_b"])
    r45 = np.hypot(p45["x_b"], p45["y_b"])
    np.testing.assert_allclose(np.sort(r0), np.sort(r45), atol=1e-9)   # o giro preserva as distâncias
    x, y = aij_casos._girar_xy(np.array([1.0]), np.array([1.0]), 0.7071067811865476, 0.7071067811865476)
    assert x[0] == pytest.approx(np.sqrt(2)) and y[0] == pytest.approx(0.0, abs=1e-12)
    assert not c45.simetria_y and c0.simetria_y


def test_notas_escalares_e_mistas(na_cpu):
    """D a 0°: fibras (vetor) e termistores (escalar) no mesmo caso; um campo uniforme = U_H dá |ū|/U_H = 1."""
    c = aij.caso("D-0")
    t = tunel_warp.tunel_aij(predio=True, passo=1.0, caso=c)
    cx = tunel_warp.caixa_medias(t, c)
    i0, i1, j0, j1, k1 = cx
    u = torch.zeros((k1, j1 - j0, i1 - i0, 3))
    u[..., 0] = float(t.perfil(c.z_ref_b * aij.B_PADRAO))
    r = tunel_warp.pos_predio(t, {"total": u}, cx, c)
    th = r["pontos"]["thermistor"]
    assert "ref_s" in th and "ref" not in th and th["z_levantados"] == 66     # 0,02H < ½ passo em b/10
    np.testing.assert_allclose(np.linalg.norm(th["total"], axis=0), 1.0, atol=1e-9)
    n = tunel_warp.notas(r["pontos"], "total", c)
    assert set(n) == {"antigo", "gousseau", "vdi", "escalar"} and n["escalar"]["n"] == 66


def test_arquivo_f_verifica_download_e_cache(monkeypatch, tmp_path):
    import hashlib
    import io
    from arara.modulos.vento import aij_casos as casos

    monkeypatch.setattr(casos, "RESULTADOS", tmp_path)
    monkeypatch.setattr(casos, "_SHA_F", hashlib.sha256(b"stl").hexdigest())
    respostas = iter([b"stl", b"incompleto", b"stl"])
    monkeypatch.setattr(casos, "urlopen", lambda url, timeout: io.BytesIO(next(respostas)))
    arq = casos._arquivo_f()
    assert arq.is_relative_to(tmp_path) and casos._arquivo_f().read_bytes() == b"stl"
    arq.write_bytes(b"corrompido")
    with pytest.raises(ValueError, match="SHA256"):
        casos._arquivo_f()
    assert arq.read_bytes() == b"corrompido"
    assert casos._arquivo_f().read_bytes() == b"stl"


def test_f_shinjuku_dados_e_escala():
    from arara.modulos.vento import aij_casos

    nomes = aij_casos.nomes("F")
    assert nomes == [f"F-{i * 22.5:g}" for i in range(16)]
    c = aij.caso("F-0")
    L = c.info["L_m"]
    v, _ = c.geometria(L)
    np.testing.assert_allclose([v[:, 2].min(), v[:, 2].max()], [0, 215])
    assert np.ptp(v[:, 1]) == pytest.approx(1450)
    assert c.z_ref_b * L == pytest.approx(490) and c.u_h_tunel == pytest.approx(10)
    e = c.entrada(L)
    assert len(e["z"]) == 17 and np.all(e["z"] > 0)
    np.testing.assert_allclose(e["z"][[0, -1]], [10, 390])
    np.testing.assert_allclose(e["U"][[0, -1]], [4.5, 10])
    assert e["su"][0] == pytest.approx(1.06) and np.isfinite(e["uw"]).all()
    assert c.pedestre == "thermistor"
    p = c.pontos()["cup_anemometer"]
    np.testing.assert_allclose([p[k][0] * L for k in ("x_b", "y_b", "z_b")], [-364.1, 268.6, 9])
    assert p["S"][0] == pytest.approx(0.23)
    assert set(aij.caso("F-90").pontos()) == {"cup_anemometer"}
    totais = {}
    for nome in nomes:
        caso = aij.caso(nome)
        assert caso.s_normalizado and not caso.simetria_y
        for inst, p in caso.pontos().items():
            totais[inst] = totais.get(inst, 0) + len(p["S"])
            if inst.startswith("thermistor"):
                altura = {"thermistor": 9, "thermistor_h5": 5, "thermistor_h20": 20}[inst]
                np.testing.assert_allclose(p["z_b"] * L, altura)
    assert totais == {"cup_anemometer": 208, "thermistor": 156, "thermistor_h5": 29, "thermistor_h20": 79}


@pytest.mark.parametrize("graus", [i * 22.5 for i in range(16)])
def test_f_cabe_e_interpola_em_b10_reduzido(na_cpu, graus):
    c = aij.caso(f"F-{graus:g}")
    t = tunel_warp.tunel_aij(predio=True, passo=1.0, caso=c)
    assert t.passo == 1.0 and t.celulas <= tunel_warp.MAX_CELULAS
    assert t.solido[:, :, 1:].any()
    cx = tunel_warp.caixa_medias(t, c)
    i0, i1, j0, j1, k1 = cx
    u_ref = float(t.perfil(c.z_ref_b * aij.B_PADRAO))
    u = torch.tensor([u_ref, 0, 0], dtype=torch.float64).expand(k1, j1 - j0, i1 - i0, 3)
    pontos = tunel_warp.pos_predio(t, {"total": u}, cx, c)["pontos"]
    for inst, p in c.pontos().items():
        np.testing.assert_array_equal(pontos[inst]["ref_s"], p["S"])
        np.testing.assert_allclose(pontos[inst]["total"][0], 1.0)
    notas = tunel_warp.notas(pontos, caso=c)
    assert notas["escalar_campo"]["n"] == 13 and np.isfinite(notas["escalar_campo"]["vies"])
    if graus in (90, 112.5, 247.5, 270):
        assert set(notas) == {"escalar_campo"}
    else:
        assert notas["escalar"]["n"] == sum(len(p["S"]) for k, p in c.pontos().items() if k.startswith("thermistor"))
        assert np.isfinite(notas["escalar"]["vies"])


def test_f_campo_nao_altera_nota_do_tunel():
    c = aij.caso("F-0")
    pontos = {"cup_anemometer": {"ref_s": [1.0], "total": [[0], [0], [0]]},
              "thermistor": {"ref_s": [1.0], "total": [[1], [0], [0]]}}
    notas = tunel_warp.notas(pontos, caso=c)
    assert notas["escalar"]["acerto"] == 1.0
    assert notas["escalar_campo"]["acerto"] == 0.0


@pytest.mark.parametrize("nome", ["C-2D-45", "E-ac-112.5"])
def test_casos_grandes_cabem_e_pontos_no_ar(na_cpu, nome):
    c = aij.caso(nome)
    t = tunel_warp.tunel_aij(predio=True, passo=1.0, caso=c)
    assert t.celulas <= tunel_warp.MAX_CELULAS and t.altura == pytest.approx(20.0)
    for p in c.pontos().values():
        x = tunel_warp.xyz_pontos(p, t.passo)
        assert (aij.em_ar(t, x).mean()) > 0.8                     # a maioria com o estêncil todo no ar


def test_termistor_do_d_sem_os_pontos_sem_medicao():
    """No D, 12 dos 78 termistores ficam dentro da planta da torre e não têm Vs: saem (antes o leitor caía na coluna
    velocity_ratio, vazia no D, e todas as referências viravam NaN; rodada de 20/12)."""
    for nome in ("D-0", "D-22.5", "D-45"):
        p = aij.caso(nome).pontos()["thermistor"]
        assert len(p["S"]) == 66 and np.isfinite(p["S"]).all()
        assert len(p["x_b"]) == len(p["id"]) == 66


def test_recolamento_do_b_conta_da_face_do_prediozinho():
    """B: a lâmina tem 0,25 L de espessura para cada lado; X_w mede da face de sotavento (x = 0,25), não de 0,5."""
    assert aij.caso("B").face_sotavento_b == pytest.approx(0.25)
    assert aij.caso("D-0").face_sotavento_b is None and aij.CASO_A.face_sotavento_b == 0.5
    x = np.linspace(0, 3, 301)
    u = np.where(x < 1.25, -0.1, 0.1)
    assert tunel_warp.recolamento(x, u, 0.25) == pytest.approx(1.0, abs=0.02)
    assert np.isnan(tunel_warp.recolamento(x, u, None))


def test_velocidade_escalar_com_a_turbulencia(na_cpu):
    """Com os momentos (u_i²), os termistores também comparam √(|ū|² + 2k): campo ū = (U_H, 0, 0) e u² = ū² + σ²
    com σ² = 0,08·U_H² em cada componente dá k = 0,12·U_H² e Vs/U_H = √1,24."""
    c = aij.caso("D-0")
    t = tunel_warp.tunel_aij(predio=True, passo=1.0, caso=c)
    cx = tunel_warp.caixa_medias(t, c)
    i0, i1, j0, j1, k1 = cx
    uh = float(t.perfil(c.z_ref_b * aij.B_PADRAO))
    u = torch.zeros((k1, j1 - j0, i1 - i0, 3))
    u[..., 0] = uh
    u2 = u * u + 0.08 * uh * uh
    r = tunel_warp.pos_predio(t, {"total": u}, cx, c, u2=u2)
    th = r["pontos"]["thermistor"]
    np.testing.assert_allclose(th["total_vs"], np.sqrt(1.24), rtol=1e-6)
    n = tunel_warp.notas(r["pontos"], "total", c)["escalar"]
    assert {"acerto_vs", "vies_vs", "R_vs"} <= set(n)


def test_pos_predio_recusa_medias_de_outra_malha():
    """O túnel remontado com origem 1 célula fora em y (E-ac-225 na CPU × GPU, 22/12) para em vez de ler os
    sensores na célula errada."""
    from types import SimpleNamespace
    c = aij.caso("D-0")
    t = tunel_warp.tunel_aij(predio=False, passo=2.0, caso=c, device="cpu")
    cx = tunel_warp.caixa_medias(t, c)
    i0, i1, j0, j1, k1 = cx
    u = torch.ones((k1, j1 - j0, i1 - i0, 3))
    tunel_warp.pos_predio(t, {"total": u}, cx, c)
    fora = SimpleNamespace(forma=(t.forma[0], t.forma[1] + 2, t.forma[2]), passo=t.passo, perfil=t.perfil,
                           origem=(t.origem[0], t.origem[1] - t.passo, t.origem[2]))
    with pytest.raises(ValueError, match="caixa das médias"):
        tunel_warp.pos_predio(fora, {"total": u}, cx, c)
