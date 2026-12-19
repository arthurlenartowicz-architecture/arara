"""Validador do vento na nuvem (ferramentas/nuvem/validar_vento_nuvem.py), sem GPU: um script falso faz o
papel do validar_vento_nucleo_aij.py (pausa com o código 75, retoma, grava os JSON), e o relatório é
conferido contra critérios montados à mão."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("validar_vento_nuvem", RAIZ / "ferramentas/nuvem/validar_vento_nuvem.py")
vn = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vn)

FALSO = r'''
import json, os, sys
from pathlib import Path
etapa = sys.argv[1]
args = sys.argv[2:]
suf = "_b32" + args[args.index("--rotulo") + 1]
saida = Path(os.environ["FALSO_SAIDA"])
saida.mkdir(parents=True, exist_ok=True)
assert os.environ.get("ARARA_PRAZO"), "sem prazo"
cont = saida / f"{etapa}.vezes"
n = int(cont.read_text()) + 1 if cont.exists() else 1
cont.write_text(str(n))
if n < int(os.environ.get("FALSO_PAUSAS", "2")):
    print("PAUSOU no passo", n, "-> checkpoint x", flush=True)
    raise SystemExit(75)
def notas(qu, qv):
    d = {"antigo": {"U": qu, "V": 0.9, "W": 0.9, "U_0125": 0.8, "U_esteira": 0.7},
         "gousseau": {"U": 0.75, "V": 0.5, "W": 0.45}, "vdi": {"U": 0.8, "V": qv, "W": 0.8}}
    return d
if etapa == "calibrar":
    r = {"ganhos_novos": [1.0, 1.4, 2.0], "razoes": {"u": 0.8}, "mlups": 5000, "segundos": 10}
elif etapa == "incidente":
    r = {"portao_sem_correcao": {"U_passa": True}, "correcao": [1.0], "mlups": 5000}
elif etapa == "portao":
    r = {"portao": {"U_desvio_max": 0.05, "U_passa": True, "su_desvio_max": 0.2, "su_passa": True,
                    "rho_desvio_max": 4e-3, "rho_passa": False}, "mlups": 5000}
else:
    r = {"notas": {"total": notas(0.83, 0.7), "metade1": notas(0.83, 0.7), "metade2": notas(0.82, 0.68)},
         "X_w_b": {"total": 1.8}, "mlups": 4800, "segundos": 100, "rho_min": 0.99, "rho_max": 1.01}
    (saida / f"nucleo_aij_predio{suf}.json").write_text(json.dumps(r))
    raise SystemExit(0)
(saida / f"nucleo_aij_vazio_{etapa}{suf}.json").write_text(json.dumps(r))
'''


@pytest.fixture
def validacao(tmp_path, monkeypatch):
    falso = tmp_path / "falso.py"
    falso.write_text(FALSO, encoding="utf-8")
    res = tmp_path / "vento"
    monkeypatch.setattr(vn, "RES_VENTO", res)
    comp = tmp_path / "pc"
    comp.mkdir()
    (comp / "nucleo_aij_predio_b20_fach.json").write_text(json.dumps(
        {"notas": {"total": {"antigo": {"U": 0.80, "V": 0.9, "W": 0.9}, "gousseau": {}, "vdi": {}}},
         "X_w_b": {"total": 1.83}}), encoding="utf-8")

    def fazer(*extra):
        a = vn.argumentos().parse_args(["--script", str(falso), "--saida", str(tmp_path / "val"),
                                        "--comparar", str(comp), "--bloco-h", "0.01",
                                        "--pular", "ambiente", "testes", "velocidade", *extra])
        v = vn.Validacao(a)
        v.env["FALSO_SAIDA"] = str(res)
        return v
    return fazer, tmp_path


def test_blocos_retomam_e_relatorio(validacao):
    fazer, tmp = validacao
    v = fazer()
    v.executar()
    E = v.estado["etapas"]
    for n in ("calibrar", "incidente", "portao", "predio"):
        assert E[n]["status"] == "feito", n
        assert E[n]["blocos"] == 2, n                      # 1 pausa (código 75) + 1 que termina
    r = json.loads((tmp / "val" / "resumo.json").read_text(encoding="utf-8"))
    st = {i["id"]: i["status"] for i in r["criterios"]}
    assert st["portao_U"] == st["portao_su"] == "aprovado"
    assert st["portao_rho"] == "reprovado"
    assert st["Xw"] == "aprovado" and st["vdi_U"] == "aprovado" and st["vdi_V"] == "aprovado"
    assert st["meta_qU"] == "reprovado"                    # 83% < 85%, mas é meta
    assert st["metades"] == "aprovado"                     # diferença 2 pontos
    assert st["convergencia"] == "aprovado"                # 83% ≥ 80% da b/20
    assert st["testes"] == "pulado"
    assert r["veredito"] == "REPROVADO"                    # ρ do portão é exigido
    assert [m["rodada"].split()[0] for m in r["malhas"]] == ["b/20", "b/32"]
    assert (tmp / "val" / "relatorio.html").read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


def test_retomar_nao_refaz_o_que_terminou(validacao):
    fazer, tmp = validacao
    fazer().executar()
    vezes = (tmp / "vento" / "predio.vezes").read_text()
    v = fazer("--retomar")
    v.executar()
    assert (tmp / "vento" / "predio.vezes").read_text() == vezes
    assert v.estado["etapas"]["predio"]["status"] == "feito"


def test_herdar_calibracao(validacao, tmp_path):
    fazer, tmp = validacao
    cal = tmp_path / "cal_b20.json"
    cal.write_text(json.dumps({"ganhos_novos": [1.0, 1.44, 2.06]}), encoding="utf-8")
    v = fazer("--herdar-calibracao", str(cal))
    v.executar()
    assert not (tmp / "vento" / "calibrar.vezes").exists()
    assert v.estado["etapas"]["calibrar"]["ganhos"] == [1.0, 1.44, 2.06]


def test_veredito_incompleto_sem_predio():
    estado = {"config": {"resolucao": 32, "rotulo": "", "passagens": 26, "semente": 0}, "etapas": {}}
    itens = vn.avaliar(estado, [])
    assert all(i["status"] == "pulado" for i in itens)
