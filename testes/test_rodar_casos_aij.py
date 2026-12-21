"""Fila dos casos do AIJ (ferramentas/rodar_casos_aij.py): retomada só com as mesmas passagens e margens, resumo sem
misturar rodadas, letras indisponíveis recusadas e chave do domínio do `incidente` (revisão do PR #32). CPU."""
import argparse
import importlib.util
import json

import pytest

from arara.caminhos import FERRAMENTAS

_spec = importlib.util.spec_from_file_location("rodar_casos_aij", FERRAMENTAS / "rodar_casos_aij.py")
fila = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fila)


def _a(passagens=6.0):
    return argparse.Namespace(passagens=passagens, passo=1.0, rotulo="", device="cpu")


def _predio(passagens):
    return {"passagens_pedidas": passagens, "segundos": 60.0, "mlups": 1000.0,
            "margens_H": dict(zip(("antes", "depois", "lados", "altura"), fila.REDUZIDO)),
            "notas": {"total": {"antigo": {"U": 0.8, "V": 0.5, "W": 0.4}, "gousseau": {"U": 0.6}}}}


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(fila, "VENTO", tmp_path)
    monkeypatch.setattr(fila, "SAIDA", tmp_path / "casos_aij")
    return tmp_path


def test_passagens_diferentes_nao_contam_como_feito(pasta):
    a6, a14 = _a(6), _a(14)
    assert fila.rotulo(a6) == "_p6" and fila.rotulo(a14) == "_p14"
    (pasta / f"nucleo_aij_predio{fila.sufixo('B', 1.0, '_p6')}.json").write_text(json.dumps(_predio(6)), "utf-8")
    assert fila.ja_feito("B", a6) and not fila.ja_feito("B", a14)
    # um JSON com o nome de 14 mas feito com 6 (rótulo à mão) não conta e fica fora do resumo
    (pasta / f"nucleo_aij_predio{fila.sufixo('B', 1.0, '_p14')}.json").write_text(json.dumps(_predio(6)), "utf-8")
    assert not fila.ja_feito("B", a14)
    assert fila.resumir(["B"], a14) == []
    assert not (pasta / "casos_aij" / "resumo_p14.md").exists()     # resumo vazio não sobrescreve nada
    assert len(fila.resumir(["B"], a6)) == 1 and (pasta / "casos_aij" / "resumo_p6.md").exists()


def test_letra_indisponivel_e_recusada():
    with pytest.raises(SystemExit):
        fila._nomes(["F"])
    assert fila._nomes(["B"]) == ["B"]


def test_chave_do_dominio_separa_direcoes(monkeypatch):
    """C-0D-0 e C-0D-45 têm túneis vazios diferentes (o giro alarga o domínio): não dividem o `incidente`;
    a mesma configuração dá a mesma chave."""
    from arara.modulos.vento import dominio
    monkeypatch.setattr(dominio, "MARGENS", dict(dominio.MARGENS))
    a = _a()
    k0, k45 = fila.chave_dominio("C-0D-0", a), fila.chave_dominio("C-0D-45", a)
    assert k0 != k45 and k0 == fila.chave_dominio("C-0D-0", a)


def test_espelho_ida_e_volta(tmp_path, monkeypatch):
    """--espelho leva os JSON, o resumo e os logs para a pasta do Drive e traz de volta; os .pt ficam."""
    vento, drive = tmp_path / "vento", tmp_path / "drive"
    monkeypatch.setattr(fila, "VENTO", vento)
    monkeypatch.setattr(fila, "SAIDA", vento / "casos_aij")
    (vento / "casos_aij" / "logs").mkdir(parents=True)
    (vento / "nucleo_aij_predio_b16_casoD-0_p6.json").write_text("{}")
    (vento / "nucleo_aij_predio_medias_b16_casoD-0_p6.pt").write_bytes(b"x")
    (vento / "casos_aij" / "resumo_p6.md").write_text("r")
    (vento / "casos_aij" / "logs" / "D-0_predio.log").write_text("l")
    fila.espelhar(drive)
    assert (drive / "nucleo_aij_predio_b16_casoD-0_p6.json").exists()
    assert not list(drive.glob("*.pt"))
    assert (drive / "casos_aij" / "resumo_p6.md").exists() and (drive / "casos_aij" / "logs" / "D-0_predio.log").exists()
    import shutil
    shutil.rmtree(vento)
    fila.espelhar(drive, volta=True)
    assert (vento / "nucleo_aij_predio_b16_casoD-0_p6.json").exists()
    assert (vento / "casos_aij" / "logs" / "D-0_predio.log").exists()
