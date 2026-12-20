"""Servidor MCP do Arara (onda 1 das funções do Jifto: a "API de agentes").

Casca fina sobre o servidor HTTP local (protocolo v1, 127.0.0.1:8765): cada ferramenta MCP chama uma rota e
devolve o JSON da resposta. Não muda o protocolo nem o motor. Só biblioteca padrão (sem pacote novo):
JSON-RPC 2.0 por stdio, uma mensagem por linha, como pede a especificação do MCP.

Rodar (com o servidor do Arara já aberto, ex.: pelo Rhino):
    .venv\\Scripts\\python.exe -m arara.servidor.mcp            (PYTHONPATH=src)
Num cliente MCP (Claude Desktop, Claude Code, Codex…), cadastre esse comando como servidor stdio.
Opções: --url http://127.0.0.1:8765 (padrão).
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

VERSAO_MCP = "2025-06-18"
URL_PADRAO = "http://127.0.0.1:8765"

_OBJ = {"type": "object"}
FERRAMENTAS = [
    {"name": "arara_estado", "rota": ("GET", "/estado"),
     "description": "Estado do servidor do Arara e da otimização em andamento (livre, gerando, avaliando…).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "arara_metricas", "rota": ("GET", "/metricas"),
     "description": "Catálogo de métricas e campos de cada módulo (nome 'modulo.metrica', unidade, sentido "
                    "min/max e descrição). Use antes de montar um pedido de avaliação ou otimização.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "arara_materiais", "rota": ("GET", "/materiais"),
     "description": "Biblioteca de materiais: construções por elemento, vidros e acabamentos (com absortância, "
                    "emissividade, coeficiente de escoamento e fator de solo do ruído).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "arara_geradores", "rota": ("GET", "/geradores"),
     "description": "Geradores nativos de variantes (prédio, treliça) e os parâmetros de cada um.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "arara_avaliar", "rota": ("POST", "/avaliar"),
     "description": "Avalia geometrias (protocolo v1): {'geometrias': [...], 'metricas': ['sol_luz.vsc', ...], "
                    "'campos'?: [...], 'nivel'?: 'rapido'|'padrao'|'validacao', 'sol_luz'?, 'vento'?, "
                    "'termico'?, 'detalhes'?, 'exportar'?}. Devolve um valor por variante.",
     "inputSchema": {"type": "object", "properties": {"pedido": _OBJ}, "required": ["pedido"]}},
    {"name": "arara_gerar", "rota": ("POST", "/gerar"),
     "description": "Gera geometrias com um gerador nativo: {'gerador': nome, 'parametros': [{...}], 'fixos'?}.",
     "inputSchema": {"type": "object", "properties": {"pedido": _OBJ}, "required": ["pedido"]}},
    {"name": "arara_iniciar", "rota": ("POST", "/iniciar"),
     "description": "Inicia uma otimização (protocolo v1: problema com objetivos e restrições 'modulo.metrica', "
                    "genes, algoritmo, população, gerações).",
     "inputSchema": {"type": "object", "properties": {"pedido": _OBJ}, "required": ["pedido"]}},
    {"name": "arara_progresso", "rota": ("GET", "/progresso"),
     "description": "Progresso da otimização desde a geração 'desde' (frente de Pareto, melhores, tempo).",
     "inputSchema": {"type": "object", "properties": {"desde": {"type": "integer", "minimum": 0}}}},
    {"name": "arara_parar", "rota": ("POST", "/parar"),
     "description": "Para a otimização em andamento.",
     "inputSchema": {"type": "object", "properties": {}}},
]
_POR_NOME = {f["name"]: f for f in FERRAMENTAS}


def chamar_http(url: str, metodo: str, rota: str, corpo: dict | None = None, tempo: float = 600.0) -> dict:
    dados = None if metodo == "GET" else json.dumps(corpo or {}).encode("utf-8")
    q = ""
    if metodo == "GET" and corpo:
        q = "?" + "&".join(f"{k}={v}" for k, v in corpo.items())
    req = urllib.request.Request(url.rstrip("/") + rota + q, data=dados, method=metodo,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=tempo) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8")) | {"_status": e.code}
        except Exception:
            return {"erro": f"HTTP {e.code}", "_status": e.code}


class ServidorMCP:
    def __init__(self, url: str = URL_PADRAO, http=chamar_http):
        self.url = url
        self.http = http

    def tratar(self, msg: dict) -> dict | None:
        """Uma mensagem JSON-RPC → a resposta (None para notificações)."""
        metodo, ident = msg.get("method"), msg.get("id")
        if ident is None:                       # notificação (ex.: notifications/initialized)
            return None
        try:
            if metodo == "initialize":
                p = msg.get("params") or {}
                r = {"protocolVersion": p.get("protocolVersion", VERSAO_MCP),
                     "capabilities": {"tools": {"listChanged": False}},
                     "serverInfo": {"name": "arara", "version": "1"},
                     "instructions": "Ferramentas do Arara: avaliação de desempenho arquitetônico na GPU e "
                                     "otimização multiobjetivo. Comece por arara_metricas."}
            elif metodo == "ping":
                r = {}
            elif metodo == "tools/list":
                r = {"tools": [{k: v for k, v in f.items() if k != "rota"} for f in FERRAMENTAS]}
            elif metodo == "tools/call":
                r = self._chamar((msg.get("params") or {}).get("name"), (msg.get("params") or {}).get("arguments") or {})
            else:
                return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": f"método {metodo!r}"}}
        except Exception as e:                  # noqa: BLE001 — devolve o erro ao cliente
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32603, "message": str(e)}}
        return {"jsonrpc": "2.0", "id": ident, "result": r}

    def _chamar(self, nome: str, args: dict) -> dict:
        f = _POR_NOME.get(nome)
        if f is None:
            return {"content": [{"type": "text", "text": f"ferramenta desconhecida {nome!r}"}], "isError": True}
        metodo, rota = f["rota"]
        corpo = args.get("pedido") if "pedido" in f["inputSchema"]["properties"] else args
        try:
            resp = self.http(self.url, metodo, rota, corpo)
        except (urllib.error.URLError, OSError) as e:
            return {"content": [{"type": "text", "text": f"o servidor do Arara não respondeu em {self.url} ({e}). "
                                 "Abra o Rhino com o Arara ou rode python -m arara.servidor."}], "isError": True}
        erro = "erro" in resp and resp.get("_status", 200) >= 400
        return {"content": [{"type": "text", "text": json.dumps(resp, ensure_ascii=False)}],
                "structuredContent": resp, "isError": bool(erro)}

    def rodar(self, entrada=sys.stdin, saida=sys.stdout):
        for linha in entrada:
            linha = linha.strip()
            if not linha:
                continue
            try:
                msg = json.loads(linha)
            except json.JSONDecodeError as e:
                resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(e)}}
            else:
                resp = self.tratar(msg)
            if resp is not None:
                saida.write(json.dumps(resp, ensure_ascii=False) + "\n")
                saida.flush()


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Servidor MCP do Arara (stdio)")
    ap.add_argument("--url", default=URL_PADRAO)
    ServidorMCP(ap.parse_args(argv).url).rodar()


if __name__ == "__main__":
    main()
