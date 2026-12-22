"""Casos da rodada 2 da comparação Arara × Jifto (ferramentas/jifto/casos.py): datas e opções válidas."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ferramentas" / "jifto"))
import casos  # noqa: E402


def test_hora_do_ano_bate_com_a_hora_padrao_do_arara():
    from arara.modulos.sol_luz.modulo import HORA_PADRAO
    assert casos.hora_do_ano(*casos.ILUM_EPW) == HORA_PADRAO
    assert casos.hora_do_ano(1, 1, 0) == 0
    assert casos.hora_do_ano(12, 31, 23) == 8759


def test_opcoes_da_onda1_sao_aceitas_pelo_protocolo():
    from arara.nucleo import periodo
    for nome, d in casos.ONDA1.items():
        sol = d["opcoes"].get("sol_luz")
        if sol is not None:
            assert periodo.opcoes(sol) == {k: v for k, v in sol.items()}, nome
        assert d["campo"].split(".")[0] in ("sol_luz", "termico", "vistas", "vento")
        if d["opcoes"].get("vistas"):
            from arara.modulos.vistas.modulo import opcoes as opcoes_vistas
            assert opcoes_vistas(d["opcoes"]["vistas"])["alvos"] == [casos.ALVO]


def test_verao_do_jifto_e_o_verao_do_arara():
    from arara.nucleo import periodo
    assert periodo.intervalo("verao", -25.4) == periodo.intervalo("/".join(casos.VERAO_SUL), -25.4)
