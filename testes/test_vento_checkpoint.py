"""Salvar e retomar (checkpoint) do núcleo do vento: retomar tem de dar EXATAMENTE o mesmo resultado que
rodar direto (mesma sequência de passos e de sorteios). Serve para rodadas maiores que uma sessão de 12 h
no Kaggle (b/20). Ver `ferramentas/kaggle/LEIAME.md`."""
import numpy as np
import pytest
import torch

from arara.modulos.vento import entrada, tunel_warp
from arara.modulos.vento.nucleo import Contornos, Simulacao
from testes.conftest import precisa_gpu

pytestmark = precisa_gpu


def _sim(semente: int = 0, sgs: str = "smagorinsky"):
    """Túnel pequeno com tudo o que guarda estado: chão log (filtros), entrada sem eco (ρ_ref), zona de força
    alimentada por um gerador de turbulência (sorteio)."""
    forma = (48, 16, 20)
    nx, ny, nz = forma
    c = Contornos(x="tunel", chao="log", z0=0.05, u_estrela_ref=0.004, topo="tensao", tau_topo=(1e-5, 0.0))
    solido = np.zeros(forma, dtype=bool)
    solido[20:26, 6:10, 1:8] = True                          # um prédio
    sim = Simulacao(forma, 2e-4, solido=solido, contornos=c, cs=0.10, esponja=(36, 12), sem_eco=5e-5,
                     sgs=sgs, fachada=True)
    perfil = np.zeros((3, nz), dtype=np.float32)
    perfil[0] = np.linspace(0.02, 0.06, nz)
    sim.impor_entrada(np.broadcast_to(perfil[:, None, :], (3, ny, nz)))
    sim.iniciar(u=perfil)
    janela = torch.ones(nz)
    janela[0] = janela[-1] = 0
    ger = entrada.Gerador(ny, nz, (0.004, 0.003, 0.002), -2e-6, 20.0, 3.0, 3.0, janela.cuda(), semente, "cuda")
    sim.zona_forca(6.0, 2.0)
    vista = sim.du_torch()
    escala = torch.as_tensor(perfil[0], device="cuda").view(1, 1, -1)

    def forcar():
        vista.copy_(ger.passo() * escala)

    sim.ganchos.append(forcar)
    sim.gerador = ger
    return sim


def _tudo(sim) -> dict:
    return {n: v.numpy().copy() for n, v in sim.estado().items() if hasattr(v, "numpy")}


@pytest.mark.parametrize("sgs", ["smagorinsky", "wale"])
def test_retomar_igual_a_rodar_direto(tmp_path, sgs):
    direto = _sim(sgs=sgs)
    direto.avancar(400)

    a = _sim(sgs=sgs)
    a.avancar(200)
    ret = tunel_warp.Retomada(tmp_path / "ck.pt")
    ret.salvar(a)
    del a
    b = _sim(sgs=sgs)                                        # simulação nova, montada do mesmo jeito
    assert ret.carregar(b) is not None
    assert b.passos == 200
    b.avancar(200)

    e1, e2 = _tudo(direto), _tudo(b)
    assert set(e1) == {"A", "rho_ref", "tau_chao", "filt1", "filts", "ug0", "ug1", "tauf"}
    for n in e1:
        assert np.array_equal(e1[n], e2[n]), n
    assert np.isfinite(e1["A"]).all()
    assert np.array_equal(direto.velocidade(), b.velocidade())


def test_gerador_retoma_o_sorteio():
    janela = torch.ones(10, device="cuda")
    g1 = entrada.Gerador(8, 10, (1.0, 1.0, 1.0), -0.3, 5.0, 2.0, 2.0, janela, 3, "cuda")
    for _ in range(7):
        g1.passo()
    e = g1.estado()
    seguinte = g1.passo()
    g2 = entrada.Gerador(8, 10, (1.0, 1.0, 1.0), -0.3, 5.0, 2.0, 2.0, janela, 99, "cuda")
    g2.restaurar(e)
    assert torch.equal(g2.passo(), seguinte)


def test_tunel_aij_pausa_e_retoma_igual(tmp_path, monkeypatch):
    """O laço do túnel (transiente + médias) parado no meio e retomado dá as mesmas médias."""
    kw = dict(passagens=1.0, transiente=0.2, nivel="rapido")   # ~1,3 M células, ~2600 passos
    direto = tunel_warp.tunel_vazio_aij(**kw)

    chamadas = {"n": 0}

    def esgota_na_2a(self):                                  # 1ª: transiente; 2ª: média k = 100
        chamadas["n"] += 1
        return chamadas["n"] == 2

    arq = tmp_path / "ck_vazio.pt"
    with monkeypatch.context() as m:
        m.setattr(tunel_warp.Retomada, "esgotado", esgota_na_2a)
        parte = tunel_warp.tunel_vazio_aij(checkpoint=arq, prazo=0.0, **kw)
    assert "interrompido" in parte and arq.exists()
    assert torch.load(arq, weights_only=False)["k"] == 100
    fim = tunel_warp.tunel_vazio_aij(checkpoint=arq, **kw)
    assert not arq.exists()                                  # apagado ao terminar
    assert fim["passos"] == direto["passos"]
    for h in ("total", "metade1", "metade2"):
        for c in ("U", "su", "sv", "sw"):
            assert np.array_equal(fim[h][c], direto[h][c]), (h, c)


def test_checkpoint_periodico_nao_muda_nada_e_permite_retomar(tmp_path, monkeypatch):
    """Checkpoint de segurança periódico (ARARA_SALVAR_CADA, PC que reinicia sozinho): gravar no meio sem
    parar dá as mesmas médias; e o último arquivo gravado retoma até o fim com as mesmas médias."""
    kw = dict(passagens=1.0, transiente=0.2, nivel="rapido")
    direto = tunel_warp.tunel_vazio_aij(**kw)
    arq = tmp_path / "ck_seg.pt"
    gravados = []
    original = tunel_warp.Retomada.salvar

    def salvar_e_copiar(self, sim, **extra):                 # guarda uma cópia do 1º checkpoint da média
        original(self, sim, **extra)
        if extra.get("k", 0) > 0 and not gravados:
            gravados.append(tmp_path / "copia.pt")
            gravados[0].write_bytes(self.arq.read_bytes())

    with monkeypatch.context() as m:
        m.setenv("ARARA_SALVAR_CADA", "1e-9")                # grava em toda oportunidade
        m.setattr(tunel_warp.Retomada, "salvar", salvar_e_copiar)
        com = tunel_warp.tunel_vazio_aij(checkpoint=arq, **kw)
    assert gravados and not arq.exists()                     # gravou no meio e apagou ao terminar
    gravados[0].replace(arq)                                 # "o PC reiniciou": retoma do que ficou gravado
    ret = tunel_warp.tunel_vazio_aij(checkpoint=arq, **kw)
    for r in (com, ret):
        assert r["passos"] == direto["passos"]
        for h in ("total", "metade1", "metade2"):
            for c in ("U", "su", "sv", "sw"):
                assert np.array_equal(r[h][c], direto[h][c]), (h, c)
