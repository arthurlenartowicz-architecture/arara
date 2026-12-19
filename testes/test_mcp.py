"""Onda 1 (funções do Jifto): servidor MCP (API de agentes) sobre o protocolo v1.

Referência: cada ferramenta MCP devolve exatamente o JSON da rota HTTP correspondente (o servidor real do
Arara numa porta livre), e as mensagens seguem o JSON-RPC 2.0 do MCP (initialize, tools/list, tools/call)."""
import io
import json
import threading
import urllib.request

import pytest

from arara.servidor.mcp import FERRAMENTAS, ServidorMCP
from arara.servidor.rede import criar


@pytest.fixture(scope="module")
def url():
    srv = criar(porta=0)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.servico.encerrar()
    srv.shutdown()


def _rpc(s, metodo, params=None, ident=1):
    return s.tratar({"jsonrpc": "2.0", "id": ident, "method": metodo, "params": params or {}})


def test_initialize_e_lista(url):
    s = ServidorMCP(url)
    r = _rpc(s, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                               "clientInfo": {"name": "teste", "version": "0"}})
    assert r["result"]["protocolVersion"] == "2025-06-18"
    assert "tools" in r["result"]["capabilities"]
    assert s.tratar({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    nomes = [t["name"] for t in _rpc(s, "tools/list")["result"]["tools"]]
    assert nomes == [f["name"] for f in FERRAMENTAS]
    assert all("rota" not in t for t in _rpc(s, "tools/list")["result"]["tools"])


def test_ferramentas_devolvem_o_mesmo_que_o_http(url):
    s = ServidorMCP(url)
    for nome, rota in (("arara_metricas", "/metricas"), ("arara_estado", "/estado"),
                       ("arara_materiais", "/materiais")):
        r = _rpc(s, "tools/call", {"name": nome, "arguments": {}})["result"]
        with urllib.request.urlopen(url + rota) as h:
            direto = json.loads(h.read().decode("utf-8"))
        assert not r["isError"]
        assert r["structuredContent"] == direto
        assert json.loads(r["content"][0]["text"]) == direto
    met = _rpc(s, "tools/call", {"name": "arara_metricas", "arguments": {}})["result"]["structuredContent"]
    assert "lddc_classe" in json.dumps(met) and "vsc" in json.dumps(met)


def test_erro_do_protocolo_volta_como_isError(url):
    s = ServidorMCP(url)
    r = _rpc(s, "tools/call", {"name": "arara_avaliar", "arguments": {"pedido": {"geometrias": []}}})["result"]
    assert r["isError"] and "geometrias" in r["content"][0]["text"]
    r = _rpc(s, "tools/call", {"name": "nao_existe", "arguments": {}})["result"]
    assert r["isError"]
    assert _rpc(s, "metodo/inexistente")["error"]["code"] == -32601


def test_servidor_fora_do_ar():
    r = _rpc(ServidorMCP("http://127.0.0.1:9"), "tools/call", {"name": "arara_estado", "arguments": {}})["result"]
    assert r["isError"] and "não respondeu" in r["content"][0]["text"]


def test_stdio_uma_mensagem_por_linha(url):
    entrada = io.StringIO("\n".join(json.dumps(m) for m in [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]) + "\n")
    saida = io.StringIO()
    ServidorMCP(url).rodar(entrada, saida)
    linhas = [json.loads(x) for x in saida.getvalue().splitlines()]
    assert [x["id"] for x in linhas] == [1, 2]
