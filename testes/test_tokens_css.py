"""Cores da marca e compatibilidade com o painel anterior à migração da #14."""
import json
import re

import pytest

from arara.caminhos import PLUGIN, RAIZ
from ferramentas.marca.gerar_tokens import gerar_css

MARCA = RAIZ / "divulgacao/marca"
WEB = PLUGIN / "web"


def variaveis(css):
    pares = re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", css)
    assert len(dict(pares)) == len(pares), "Variável CSS repetida"
    return dict(pares)


def test_arquivos_gerados_estao_em_dia():
    tokens = json.loads((MARCA / "tokens.json").read_text(encoding="utf-8"))
    css = gerar_css(tokens)
    for pasta in (MARCA, WEB):
        assert (pasta / "tokens.css").read_text(encoding="utf-8") == css


def test_todas_as_cores_do_json():
    tokens = json.loads((MARCA / "tokens.json").read_text(encoding="utf-8"))
    css = variaveis((MARCA / "tokens.css").read_text(encoding="utf-8"))
    for grupo in tokens["cor"].values():
        for cor in grupo.values():
            arara = cor["$extensions"]["arara"]
            esperado = arara.get("modos", {}).get("painel_legado", cor["$value"])
            assert css[arara["css"]] == esperado


def test_painel_preserva_variaveis_e_cores():
    painel = (WEB / "painel.css").read_text(encoding="utf-8")
    sem_comentarios = re.sub(r"/\*.*?\*/", "", painel, flags=re.S)
    assert sem_comentarios.lstrip().startswith('@import "tokens.css";')
    css = variaveis((WEB / "tokens.css").read_text(encoding="utf-8") + painel)
    assert set(re.findall(r"var\((--[\w-]+)", painel)) <= css.keys()

    # O JS monta --t-<módulo> em tempo de execução. Aviso e hover eram hexadecimais literais.
    original = {
        "--fundo": "#3B3B3A", "--papel": "#464645", "--tinta": "#F4F2EE",
        "--escuro": "#1E1E1E", "--cinza": "#BDB9B2", "--claro": "#8E8B85",
        "--fio": "#595957", "--realce": "#4F4F4D", "--vermelho": "#E30613",
        "--tema": "#1E1E1E", "--aviso": "#FF4B55", "--vermelho-hover": "#C00511",
        "--t-cena": "#8C8A85", "--t-sol_luz": "#F0B400", "--t-termico": "#E0782F",
        "--t-carbono_custo": "#3E8E5E", "--t-programa": "#2E5EAA", "--t-estrutura": "#6D5F8A",
        "--t-otimizacao": "#E30613", "--t-vento": "#5BA3B5", "--t-materiais": "#A65E46",
        "--fonte": '"Mundial", "Helvetica Neue", Helvetica, Arial, sans-serif', "--trilho": "56px",
    }
    assert {nome: css[nome] for nome in original} == original


def test_painel_sem_cor_legada_nao_adota_tema_claro():
    tokens = json.loads((MARCA / "tokens.json").read_text(encoding="utf-8"))
    del tokens["cor"]["base"]["fundo"]["$extensions"]["arara"]["modos"]["painel_legado"]
    with pytest.raises(ValueError, match="--fundo"):
        gerar_css(tokens)
