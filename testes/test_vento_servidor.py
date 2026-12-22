"""Vento pelo protocolo (5a5): opções, métricas, campos e rosa dos ventos no servidor
(docs/decisoes/5-vento-ia.md). Sem GPU: `_simular` trocado por campos fixos, como na 5a3."""
import numpy as np
import pytest
import torch

from arara.modulos.vento import modulo as mv
from arara.modulos.vento import rosa
from arara.nucleo.cena import CenaLote
from arara.nucleo.clima import ler_epw
from arara.nucleo.motor import avaliar, campos
from arara.nucleo.prototipos import predio
from arara.servidor import protocolo as pr
from arara.servidor.servico import Servico
from testes.conftest import epw_real

JANELAS = {"N": 0.4, "L": 0.2, "S": 0.4, "O": 0.2}
OPCOES = {"terreno": "campo", "setores": 4, "fracao_operavel": 0.4}


def _k_fixo(t, nivel):
    """K em faixas ao longo do túnel e ρ crescendo em x (dá Cp diferente em cada face)."""
    nx, ny, nz = t.forma
    k = np.where(np.arange(nx) % 8 < 4, 0.5, 6.5)[:, None] * np.ones((1, ny))
    rho = 1.0 + 1e-3 * np.linspace(1.0, -1.0, nx)[:, None, None] * np.ones((1, ny, nz))
    return {"K": k, "rho": rho}


def _em_mm(v):
    return {"malhas": {r: {"vertices": pr.para_b64(pr.array(d["vertices"], "f8", 3) * 1000, "f4"),
                           "faces": d["faces"]} for r, d in pr.malhas_de_variante(v).items()}}


def test_catalogo_tem_o_vento():
    """Num processo novo (aqui o vento já foi importado pelo teste): o servidor carrega o módulo."""
    import json
    import subprocess
    import sys
    cod = ("import json; from arara.servidor.servico import metricas, campos; "
           "print(json.dumps([sorted(metricas().get('vento', {})), sorted(campos().get('vento', {}))]))")
    import os
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p))
    r = subprocess.run([sys.executable, "-c", cod], capture_output=True, text=True, check=True, env=env)
    m, c = json.loads(r.stdout.strip().splitlines()[-1])
    assert m == sorted(mv.VENTO.metricas)
    assert c == sorted(mv.VENTO.campos_info)


def test_vento_pelo_protocolo_igual_ao_motor(monkeypatch, tunel_sem_simulacao):
    epw = epw_real()
    monkeypatch.setattr(mv, "_simular", _k_fixo)
    projeto = predio(10.0, 14.0, 12.0, janelas=JANELAS)
    chaves = ["vento." + k for k in mv.VENTO.metricas]
    nomes_c = ["vento.velocidade_pedestre", "vento.lawson_sentar", "vento.cp"]
    sv = Servico()
    try:
        via = sv.avaliar(dict(geometrias=[_em_mm(projeto)], metricas=chaves, nivel="rapido", escala=0.001,
                              epw=str(epw), vento=OPCOES, campos=nomes_c, detalhes=["vento"]))
    finally:
        sv.encerrar()
    clima = ler_epw(epw)
    cena = CenaLote([projeto], clima, opcoes={"vento": OPCOES})
    ref = avaliar(cena, chaves, "rapido")
    for k in chaves:
        a, b = via["valores"][k][0], float(ref[k][0])
        print(k, round(a, 4), round(b, 4))
        assert a == pytest.approx(b, rel=1e-6, abs=1e-9), k
    cref = campos(cena, nomes_c, "rapido")
    for k in nomes_c:
        c = via["campos"][k]["variantes"][0]
        areas = pr.array(c["areas"], "f4", 1)[:, 0]
        valores = pr.array(c["valores"], "f4", 1)[:, 0]
        assert c["n"] == cref[k].valores.numel(), k
        assert float(areas.sum()) == pytest.approx(float(cref[k].areas.sum()), rel=1e-5), k
        assert np.allclose(valores, cref[k].valores.numpy(), rtol=1e-5, atol=1e-6), k
    # rosa dos ventos do EPW
    r = via["detalhes"]["vento"]
    rs = rosa.rosa(clima, 4)
    assert np.allclose(r["centros"], rs.centros.numpy())
    assert np.allclose(r["frequencia"], rs.frequencia.numpy(), rtol=1e-9)
    ff = np.array(r["frequencia_faixas"])
    assert ff.shape == (4, len(r["faixas"]))
    assert np.allclose(ff.sum(1), r["frequencia"], rtol=1e-9)
    vel = clima["vento_velocidade"].double()
    assert r["calmaria"] == pytest.approx(float((vel < rosa.CALMARIA).double().mean()), rel=1e-9)
    s0 = rs.setor == 0
    assert r["v10_media"][0] == pytest.approx(float(vel[s0].mean()), rel=1e-9)


@pytest.mark.parametrize("ruim", [{"terreno": "praia"}, {"setores": 0}, {"setores": 40}, {"setores": "x"},
                                  {"fracao_operavel": 0}, {"fracao_operavel": 1.5}, {"outra": 1}])
def test_opcoes_de_vento_invalidas(ruim, epw_sintetico):
    sv = Servico()
    try:
        with pytest.raises(pr.ErroProtocolo):
            sv.avaliar(dict(geometrias=[_em_mm(predio(10.0, 10.0, 10.0))], metricas=["vento.razao_velocidade"],
                            nivel="rapido", escala=0.001, epw=str(epw_sintetico), vento=ruim))
    finally:
        sv.encerrar()


def test_detalhes_desconhecidos_listam_o_vento(epw_sintetico):
    sv = Servico()
    try:
        with pytest.raises(pr.ErroProtocolo, match="vento"):
            sv.avaliar(dict(geometrias=[_em_mm(predio(10.0, 10.0, 10.0))], metricas=["termico.volume"],
                            nivel="rapido", escala=0.001, epw=str(epw_sintetico), detalhes=["chuva"]))
    finally:
        sv.encerrar()
