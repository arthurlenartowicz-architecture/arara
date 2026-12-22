"""Curva acerto × tempo (ferramentas/curva_acerto_tempo.py), sem GPU: o resumo lê um JSON do `predio` feito à mão
e confere o acerto a 1,25 m pela conta direta do critério (|P − O| ≤ 25 % de |O| ou ≤ 0,08)."""
import importlib.util
import json

import numpy as np
import pytest

from arara.caminhos import FERRAMENTAS
from arara.modulos.vento import aij

_spec = importlib.util.spec_from_file_location("curva_acerto_tempo", FERRAMENTAS / "curva_acerto_tempo.py")
curva = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(curva)


def _predio_falso(n=20, erro=0.0, semente=0):
    """JSON no formato do `validar_vento_nucleo_aij.py predio`: z0125 com total, metade1, ref e xyz_b."""
    rng = np.random.default_rng(semente)
    x_b = np.linspace(-1.5, 2.5, n)
    ref = np.stack([rng.uniform(0.2, 0.9, n), rng.uniform(-0.3, 0.3, n), np.zeros(n)])
    total = ref * (1.0 + erro)
    metade = ref * (1.0 + 2 * erro)
    pontos = {"z0125": {"total": total.tolist(), "metade1": metade.tolist(), "ref": ref.tolist(),
                        "xyz_b": [x_b.tolist(), np.zeros(n).tolist(), np.full(n, 0.125).tolist()]}}
    return {"pontos": pontos, "passo_m": 1.0, "segundos": 600.0, "mlups": 4000.0, "passagens_pedidas": 14.0,
            "margens_H": dict(zip(("antes", "depois", "lados", "altura"), curva.REDUZIDO)),
            "notas": {"total": {"gousseau": {"U": 0.8, "V": 0.6, "W": 0.5}}}, "X_w_b": {"total": 1.7}}


def test_acerto_pedestre_bate_com_o_criterio():
    d = _predio_falso(erro=0.2)
    p = d["pontos"]["z0125"]
    P, O = np.asarray(p["total"]), np.asarray(p["ref"])
    esperado = aij.taxa_acerto(np.hypot(P[0], P[1]), np.hypot(O[0], O[1]))
    assert curva.acerto_pedestre(d["pontos"])["total"] == pytest.approx(esperado)
    assert curva.acerto_pedestre(_predio_falso(erro=0.0)["pontos"])["total"] == 1.0
    assert curva.acerto_pedestre(_predio_falso(erro=0.5)["pontos"])["total"] < 1.0


@pytest.mark.parametrize("caso", ["C-0D-0", "D-0", "E-ac-225"])
def test_pedestre_escalar_usa_modulo_3d_e_apenas_medicoes(caso, monkeypatch):
    monkeypatch.setattr(curva, "CASO", caso)
    # W sozinho, limite relativo, limite absoluto, erro e leitura ausente.
    p = {"xyz_b": [[-1, 0, 0.5, 1, 2], [0] * 5, [0.1] * 5],
         "ref_s": [1, 1, 0, 1, None],
         "total": [[0, 1.25, 0.08, 0, 1], [0] * 5, [-1, 0, 0, 0, 0]],
         "metade1": [[0] * 5] * 3}
    pontos = {"thermistor": p}
    assert curva.acerto_pedestre(pontos) == {"total": 0.75, "frente": 1, "lados": 1, "esteira": 0}
    total, metade = curva.linhas_de("teste", {"pontos": pontos})
    assert total["acerto_pedestre"] == 0.75 and metade["acerto_pedestre"] == 0.25


def test_pedestre_sem_medicoes_fica_sem_nota(monkeypatch):
    monkeypatch.setattr(curva, "CASO", "D-0")
    p = {"xyz_b": [[-1, 1], [0, 0], [0.04, 0.04]], "ref_s": [None, np.nan], "total": [[0, 0]] * 3}
    nota = curva.acerto_pedestre({"thermistor": p})
    assert set(nota) == {"total"} and np.isnan(nota["total"])


def test_linhas_tempo_por_media_e_estimativa_na_5070():
    linhas = curva.linhas_de("b10_red_p14", _predio_falso(), {"passo": 1.0})
    tot, met = linhas
    assert tot["media"] == "total" and tot["passagens_media"] == 12 and tot["segundos"] == pytest.approx(600.0)
    assert met["passagens_media"] == 6 and met["segundos"] == pytest.approx(600.0 * 8 / 14)
    assert tot["segundos_5070_est"] == pytest.approx(600.0 * 4000.0 / curva.MLUPS_5070)
    assert tot["dominio"] == "reduzido" and tot["b_div"] == 10 and tot["gousseau_U"] == 0.8


def test_resumir_grava_tabela_e_grafico(tmp_path, monkeypatch):
    monkeypatch.setattr(curva, "VENTO", tmp_path)
    monkeypatch.setattr(curva, "SAIDA", tmp_path / "curva")
    item = curva.GRADE[0]
    (tmp_path / f"nucleo_aij_predio{curva.sufixo(item)}.json").write_text(json.dumps(_predio_falso()), "utf-8")
    linhas = curva.resumir()
    assert len(linhas) == 2
    assert (tmp_path / "curva" / "curva.csv").exists() and (tmp_path / "curva" / "curva.md").exists()
    pytest.importorskip("matplotlib")
    assert (tmp_path / "curva" / "curva.png").stat().st_size > 1000


def test_argumentos_levam_malha_margens_e_passagens():
    item = curva.GRADE[0]
    a = curva._args(item, "predio")
    assert a[a.index("--passo") + 1] == str(item["passo"])
    assert a[a.index("--margens") + 1: a.index("--margens") + 5] == [str(m) for m in item["margens"]]
    assert a[a.index("--passagens") + 1] == str(item["passagens"])
    assert "--passagens" not in curva._args(item, "incidente")


def test_semente_zero_preserva_comandos_e_nomes(monkeypatch, tmp_path):
    import sys

    item = curva.GRADE[0]
    comum = ["--passo", "1.0", "--rotulo", "_curva_b10_red_p14", "--margens", "3.0", "8.0", "3.0", "4.0"]
    inicio = [sys.executable, "-u", str(curva.SCRIPT)]
    assert curva._args(item, "incidente") == inicio + ["incidente"] + comum
    assert curva._args(item, "predio") == inicio + ["predio"] + comum + ["--passagens", "14"]
    assert curva.sufixo(item, 0) == "_b10_curva_b10_red_p14"
    monkeypatch.setattr(curva, "VENTO", tmp_path)
    monkeypatch.setattr(curva, "CASO", "A")
    monkeypatch.setattr(curva, "SAIDA", tmp_path / "curva")
    curva.usar_caso("D-22.5")
    assert curva.SAIDA == tmp_path / "curva_casoD-22.5"
    assert curva.sufixo(item, 3) == "_b10_casoD-22.5_curva_b10_red_p14_s3"
    args = curva._args(item, "predio", 3)
    assert args[args.index("--rotulo") + 1] == "_curva_b10_red_p14_s3"
    assert args[-6:] == ["--caso", "D-22.5", "--passagens", "14", "--semente", "3"]
    assert curva._args(item, "incidente", 3) == curva._args(item, "incidente")


def test_retomada_por_semente_e_incidente_compartilhado(tmp_path, monkeypatch):
    local, drive = tmp_path / "local", tmp_path / "drive"
    monkeypatch.setattr(curva, "VENTO", local)
    monkeypatch.setattr(curva, "SAIDA", local / "curva")
    monkeypatch.setattr(curva, "grafico", lambda *args: None)
    longa, curta = curva.GRADE[:2]
    chamadas = []

    def falso(args, log):
        rotulo = args[args.index("--rotulo") + 1]
        chamadas.append((args[3], rotulo))
        incidente = local / f"nucleo_aij_vazio_incidente_b10{rotulo}.json"
        if args[3] == "incidente":
            incidente.write_text('{"ganho": 1}', encoding="utf-8")
        else:
            assert json.loads(incidente.read_text()) == {"ganho": 1}
            arq = local / f"nucleo_aij_predio_b10{rotulo}.json"
            arq.write_text(json.dumps(_predio_falso()), encoding="utf-8")
        return 0, 10

    monkeypatch.setattr(curva, "_rodar", falso)
    assert curva.rodar([curta["id"]], drive) == 0
    assert curva.rodar([longa["id"], curta["id"]], drive, [0, 1, 1]) == 0
    assert chamadas == [("incidente", "_curva_b10_red_p6"), ("predio", "_curva_b10_red_p6"),
                        ("predio", "_curva_b10_red_p14"), ("predio", "_curva_b10_red_p14_s1"),
                        ("predio", "_curva_b10_red_p6_s1")]
    chamadas.clear()
    assert curva.rodar([longa["id"], curta["id"]], drive, [0, 1]) == 0
    assert not chamadas
    tempos = json.loads((drive / "curva/tempos.json").read_text())
    assert len(tempos) == 4 and sum("incidente_s" in t for t in tempos.values()) == 1


def test_media_e_diferenca_por_janela(tmp_path, monkeypatch):
    import csv

    monkeypatch.setattr(curva, "VENTO", tmp_path)
    monkeypatch.setattr(curva, "SAIDA", tmp_path / "curva")
    item = curva.GRADE[0]
    for semente in [0, 1]:
        d = _predio_falso()
        if semente:
            d["pontos"]["z0125"]["total"] = [[0] * 20] * 3
            d["segundos"] = 740
        arq = tmp_path / f"nucleo_aij_predio{curva.sufixo(item, semente)}.json"
        arq.write_text(json.dumps(d), encoding="utf-8")
    linhas = curva.resumir([0, 1])
    assert len(linhas) == 4 and {r["semente"] for r in linhas} == {0, 1}
    for r in linhas:
        assert r["n_sementes"] == 2
        assert r["acerto_medio"] == (0.5 if r["media"] == "total" else 1.0)
        assert r["diferenca_pp"] == (100 if r["media"] == "total" else 0)
        fracao = 1 if r["media"] == "total" else 8 / 14
        assert r["tempo_medio_s"] == pytest.approx(670 * fracao)
        assert r["diferenca_s"] == pytest.approx(140 * fracao)
    with (curva.SAIDA / "curva.csv").open(encoding="utf-8") as f:
        assert {r["acerto_medio"] for r in csv.DictReader(f)} == {"0.5", "1.0"}
    assert "50%" in (curva.SAIDA / "curva.md").read_text(encoding="utf-8")
    pytest.importorskip("matplotlib")
    assert (curva.SAIDA / "curva.png").stat().st_size > 1000
    assert all(r["diferenca_pp"] is None for r in curva.resumir([1]))


def test_rodar_espelha_no_drive_e_retoma_de_la(tmp_path, monkeypatch):
    """O Colab pode cair: cada rodada vai para o espelho (Drive) e uma sessão nova parte de lá, sem refazer."""
    local, drive = tmp_path / "local", tmp_path / "drive"
    monkeypatch.setattr(curva, "VENTO", local)
    monkeypatch.setattr(curva, "SAIDA", local / "curva")
    item = curva.GRADE[0]
    chamadas = []

    def falso(args, log, aviso_s=300.0):                # faz o papel do validar_vento_nucleo_aij.py
        etapa = args[3]
        chamadas.append(etapa)
        local.mkdir(parents=True, exist_ok=True)
        nome = "vazio_incidente" if etapa == "incidente" else "predio"
        (local / f"nucleo_aij_{nome}{curva.sufixo(item)}.json").write_text(json.dumps(_predio_falso()), "utf-8")
        (local / f"nucleo_aij_predio_medias{curva.sufixo(item)}.pt").write_bytes(b"grande")
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("ok\n", "utf-8")
        return 0, 60.0

    monkeypatch.setattr(curva, "_rodar", falso)
    curva.rodar([item["id"]], drive)
    assert chamadas == ["incidente", "predio"]
    assert (drive / f"nucleo_aij_predio{curva.sufixo(item)}.json").exists()
    assert (drive / "curva" / "curva.md").exists() and (drive / "curva" / "tempos.json").exists()
    assert (drive / "curva" / "logs" / f"{item['id']}_predio.log").exists()
    assert not list(drive.rglob("*.pt"))                  # as médias grandes não vão para o Drive

    import shutil
    shutil.rmtree(local)                                  # sessão nova: a máquina do Colab volta vazia
    chamadas.clear()
    curva.rodar([item["id"]], drive)
    assert chamadas == []                                 # já feito: veio do Drive
    assert (local / f"nucleo_aij_predio{curva.sufixo(item)}.json").exists()


def test_preparar_drive_empacota_o_commit(tmp_path, monkeypatch):
    """O zip do Drive sai do git (não da pasta) e leva o commit no comentário, que o notebook mostra."""
    import subprocess
    import zipfile
    from arara.caminhos import RAIZ
    if not (RAIZ / ".git").exists():
        pytest.skip("sem git (pacote do Kaggle/nuvem)")
    spec = importlib.util.spec_from_file_location("preparar_drive", FERRAMENTAS / "colab" / "preparar_drive.py")
    prep = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prep)
    monkeypatch.setattr(prep, "NOTEBOOKS", [])           # o notebook pode ainda não estar no commit
    monkeypatch.setattr(prep, "REFERENCIAS", [])
    prep.main("HEAD", tmp_path, buscar=False)
    with zipfile.ZipFile(tmp_path / "arara_codigo.zip") as z:
        nomes = set(z.namelist())
        sha = subprocess.run(["git", "-C", str(RAIZ), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
        assert z.comment.decode() == sha.strip()
    assert "motor/arara/caminhos.py" in nomes and "constraints.txt" in nomes
    assert not any(n.startswith(("resultados/", "plugin/", "dados/")) for n in nomes)


def test_falha_rapida_para_a_grade_e_mostra_o_erro(tmp_path, monkeypatch, capsys):
    """Pacote faltando (como o xlb no 1º Colab): a 1ª rodada cai em segundos; a grade para e o erro aparece."""
    monkeypatch.setattr(curva, "VENTO", tmp_path)
    monkeypatch.setattr(curva, "SAIDA", tmp_path / "curva")
    chamadas = []

    def falso(args, log, aviso_s=300.0):
        chamadas.append(args[3])
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("Traceback (most recent call last):\nModuleNotFoundError: No module named 'xlb'\n", "utf-8")
        return 1, 4.0

    monkeypatch.setattr(curva, "_rodar", falso)
    assert curva.rodar() == 1
    assert chamadas == ["incidente"]
    assert "No module named 'xlb'" in capsys.readouterr().out
