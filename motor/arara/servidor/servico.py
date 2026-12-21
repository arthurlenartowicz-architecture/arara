"""Estado do servidor: otimização em andamento, fila de tarefas e avaliação na GPU.

Fluxo (uma geração):
  1. A `Sessao` (ask) dá os parâmetros do lote. Projetos já avaliados antes saem do
     cache e não voltam ao cliente; repetidos dentro do lote viram uma tarefa só.
  2. Os clientes (um ou vários Rhinos) pegam tarefas (`tarefas`), geram a geometria
     e devolvem (`resultados`). Tarefa sem resposta depois de `reatribuir_s` volta à
     fila (cliente que travou não para a otimização).
  3. Com o lote completo, a avaliação vai para a thread da GPU (uma só, em ordem);
     o HTTP continua respondendo ("aguardar") e o Rhino não trava.
  4. `Sessao.responder` (tell) → próximo lote … No fim (ou em `parar`), grava o
     resultado.json pelo `pareto.exportar`, com a geometria recebida.
Sem HTTP aqui (testável direto); a rede fica em `rede.py`.
"""
from __future__ import annotations

import threading
import time
import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import numpy as np

from arara import caminhos
from arara.servidor import protocolo as pr

RAIZ = caminhos.RAIZ


def chave(p: dict) -> tuple:
    return tuple(sorted((k, str(v)) for k, v in p.items()))


def carregar_modulos():
    """Registra os módulos (import com efeito de registro)."""
    import arara.modulos.estrutura  # noqa: F401
    import arara.modulos.sol_luz  # noqa: F401
    import arara.modulos.termico  # noqa: F401
    import arara.modulos.carbono_custo  # noqa: F401
    import arara.modulos.programa  # noqa: F401
    import arara.modulos.vento  # noqa: F401
    import arara.modulos.vistas  # noqa: F401


DETALHES = {"programa", "vento", "trajetoria_solar", "sombras"}


def metricas() -> dict:
    from arara.nucleo.contrato import registrados
    carregar_modulos()
    return {n: {k: dict(unidade=m.unidade, sentido=m.sentido, descricao=m.descricao)
                for k, m in mod.metricas.items()} for n, mod in sorted(registrados().items())}


def campos() -> dict:
    """Campos por sensor (4f3b): {módulo: {campo: {unidade, descricao}}}, só módulos que têm."""
    from arara.nucleo.contrato import registrados
    carregar_modulos()
    return {n: {k: dict(unidade=c.unidade, descricao=c.descricao) for k, c in mod.campos_info.items()}
            for n, mod in sorted(registrados().items()) if mod.campos_info}


def campo_para_dict(c, n: int, escala: float) -> dict:
    """Campo → protocolo: por variante, triângulos (base64 float32, 9 números por sensor, nas
    unidades do modelo: metros ÷ escala), valores, áreas (m², float32) e rótulos (int32)."""
    from arara.nucleo.cena import ROTULOS
    var = c.variante.numpy()
    tri = c.triangulos.numpy() / escala
    saida = []
    for i in range(n):
        s = var == i
        saida.append(dict(n=int(s.sum()), triangulos=pr.para_b64(tri[s].reshape(-1)),
                          valores=pr.para_b64(c.valores.numpy()[s]),
                          areas=pr.para_b64(c.areas.numpy()[s]),
                          rotulos=pr.para_b64(c.rotulos.numpy()[s], "i4")))
    return dict(unidade=c.unidade, nomes_rotulos=list(ROTULOS), variantes=saida)


class Servico:
    """Uma otimização por vez + avaliações avulsas; uma thread para a GPU."""

    def __init__(self):
        carregar_modulos()
        self.gpu = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gpu")
        self.trava = threading.RLock()
        self.climas: dict[str, tuple] = {}   # caminho do EPW → (Clima, Cache)
        self.otim: Otimizacao | None = None
        self.rodadas = 0                     # nº de otimizações iniciadas (vai no id das tarefas)

    # ---------------------------------------------------------------- clima
    def clima(self, epw: str | None):
        """(Clima, Cache) do EPW (lido uma vez; o cache do céu vale entre otimizações)."""
        from arara.nucleo.cache import Cache
        from arara.nucleo.clima import ler_epw
        if not epw:
            epws = caminhos.epws()
            if not epws:
                raise pr.ErroProtocolo("informe 'epw' (nenhum .epw em dados/epw)")
            epw = str(epws[0])
        epw = str(Path(epw).resolve())
        if epw not in self.climas:
            if not Path(epw).is_file():
                raise pr.ErroProtocolo(f"EPW não encontrado: {epw}")
            self.climas[epw] = (ler_epw(epw), Cache())
        return self.climas[epw]

    # ---------------------------------------------------------------- avaliação
    def avaliar_objetos(self, objetos: list, chaves: list[str], nivel: str, clima, cache,
                        opcoes: dict | None = None, nomes_campos: list[str] | None = None,
                        detalhes: list[str] | None = None):
        """Roda na thread da GPU: {"modulo.metrica": array (n,)}; com nomes_campos devolve também
        {"modulo.campo": Campo}."""
        from arara.nucleo.motor import avaliar, campos as campos_motor
        cena = self._cena(objetos, clima, opcoes)
        cache.resultados.clear()
        vals = avaliar(cena, chaves, nivel, cache) if chaves else {}
        vals = {k: v.detach().double().cpu().numpy() for k, v in vals.items()}
        if detalhes:                      # 4f4: detalhes por variante (programa); 5a5: rosa do EPW (vento)
            vals = dict(vals)
            vals["__detalhes__"] = {}
            if "programa" in detalhes:
                from arara.modulos.programa.modulo import detalhes_programa
                vals["__detalhes__"]["programa"] = detalhes_programa(cena)
            if "vento" in detalhes:
                from arara.modulos.vento import rosa
                vals["__detalhes__"]["vento"] = rosa.resumo(clima, rosa.setores(cena.opcoes.get("vento"), nivel))
            if "trajetoria_solar" in detalhes:      # onda 1 (Jifto): arcos e analemas para desenhar
                from arara.nucleo.sombras import trajetoria
                vals["__detalhes__"]["trajetoria_solar"] = trajetoria(clima.local)
            if "sombras" in detalhes:               # onda 1 (Jifto): contorno da sombra hora a hora
                from arara.nucleo import periodo as per
                from arara.nucleo.sombras import sombras_da_cena
                op = per.de_cena(cena)
                horas = per.mascara(clima, op.get("periodo", "06-21"), op.get("horas")).nonzero().flatten().tolist()
                if len(horas) > 48:
                    raise pr.ErroProtocolo(f"sombras: o período tem {len(horas)} horas; use um dia "
                                           "(sol_luz.periodo 'MM-DD') ou uma faixa de horas")
                vals["__detalhes__"]["sombras"] = sombras_da_cena(cena, horas)
        if nomes_campos is None:
            return vals
        return vals, campos_motor(cena, nomes_campos, nivel, cache)

    @staticmethod
    def _cena(objetos, clima, opcoes: dict | None = None):
        from arara.modulos.estrutura.fem import Estrutura
        from arara.nucleo.cena import CenaLote
        if all(isinstance(o, Estrutura) for o in objetos):
            return CenaLote(variantes=[], clima=clima, estruturas=objetos, opcoes=dict(opcoes or {}))
        if any(isinstance(o, Estrutura) for o in objetos):
            raise pr.ErroProtocolo("lote misturando malhas e estruturas")
        return CenaLote(variantes=objetos, clima=clima, opcoes=dict(opcoes or {}))

    def avaliar(self, pedido: dict) -> dict:
        """Avaliação avulsa (sem otimizar): {"geometrias": [...], "metricas": [...]}."""
        cfg = Config(pedido, self)
        objs = [pr.geometria_de(g, cfg.escala, cfg.materiais, cfg.fixas)[0]
                for g in pedido.get("geometrias", [])]
        if not objs:
            raise pr.ErroProtocolo("'geometrias' vazio")
        chaves = pedido.get("metricas") or (cfg.problema.metricas() if cfg.problema else [])
        if not chaves and not cfg.campos:
            raise pr.ErroProtocolo("informe 'problema', 'metricas' ou 'campos'")
        t0 = time.perf_counter()
        detalhes = [str(x) for x in pedido.get("detalhes") or []]
        if set(detalhes) - DETALHES:
            raise pr.ErroProtocolo(f"detalhes desconhecidos: {sorted(set(detalhes) - DETALHES)} (há: {sorted(DETALHES)})")
        r = self.gpu.submit(self.avaliar_objetos, objs, chaves, cfg.nivel, cfg.clima,
                            cfg.cache, cfg.opcoes, cfg.campos or None, detalhes or None).result()
        vals, cps = r if cfg.campos else (r, {})
        det = vals.pop("__detalhes__", None)
        saida = dict(valores={k: [None if not np.isfinite(x) else float(x) for x in v]
                              for k, v in vals.items()},
                     tempo_s=round(time.perf_counter() - t0, 4))
        if cps:
            saida["campos"] = {k: campo_para_dict(c, len(objs), cfg.escala) for k, c in cps.items()}
        if pedido.get("exportar"):
            saida["arquivos"] = self._exportar_campos(pedido["exportar"], cps, cfg.escala)
        if det is not None:
            saida["detalhes"] = det
        return saida

    @staticmethod
    def _exportar_campos(op, cps: dict, escala: float) -> list[str]:
        """Onda 1 (Jifto), campo opcional do /avaliar: "exportar": {"formatos": ["csv", "png", "geotiff"],
        "pasta"?: caminho (padrão resultados/exportar/<data-hora>), "passo"?: m da grade, "variante"?: 0}."""
        from pathlib import Path

        from arara.nucleo.exportar import exportar_campos
        if not isinstance(op, dict):
            raise pr.ErroProtocolo("'exportar' deve ser {formatos, pasta?, passo?, variante?}")
        formatos = [str(f) for f in op.get("formatos") or ["csv"]]
        if set(formatos) - {"csv", "png", "geotiff"}:
            raise pr.ErroProtocolo(f"exportar.formatos: use csv, png ou geotiff, não {formatos}")
        if not cps:
            raise pr.ErroProtocolo("'exportar' precisa de 'campos' no pedido")
        pasta = op.get("pasta") or Path("resultados") / "exportar" / time.strftime("%Y%m%d-%H%M%S")
        passo = None if op.get("passo") is None else float(op["passo"])
        return exportar_campos(cps, pasta, formatos, passo, 1.0 / float(escala or 1.0),
                               int(op.get("variante", 0)))

    @staticmethod
    def gerar(pedido: dict) -> dict:
        """4f5, POST /gerar: {"gerador", "fixos"?, "parametros": [dict, ...], "escala"?,
        "materiais"?} → {"geometrias": [geometria do protocolo, nas unidades do modelo]}.
        Sem contexto/entorno: é o que o Rhino desenha da solução escolhida."""
        from arara.servidor.geradores import Gerador
        v = pedido.get("versao", pr.VERSAO)
        if int(v) != pr.VERSAO:
            raise pr.ErroProtocolo(f"versão do protocolo {v} (o servidor fala a {pr.VERSAO})")
        if not pedido.get("gerador"):
            raise pr.ErroProtocolo("informe 'gerador'")
        g = Gerador(str(pedido["gerador"]), pedido.get("fixos"), None,
                    float(pedido.get("escala", 1.0)), pedido.get("materiais"))
        lista = pedido.get("parametros") or [{}]
        lista = [lista] if isinstance(lista, dict) else list(lista)
        return dict(versao=pr.VERSAO, geometrias=[g.protocolo(p) for p in lista])

    # ---------------------------------------------------------------- otimização
    def iniciar(self, pedido: dict) -> dict:
        with self.trava:
            if self.otim and self.otim.estado in ("gerando", "avaliando"):
                if not pedido.get("substituir", True):
                    raise pr.ErroProtocolo("já existe uma otimização em andamento")
                self.otim.parar()
            cfg = Config(pedido, self)
            self.rodadas += 1
            self.otim = Otimizacao(cfg, self, self.rodadas)
            return self.otim.estado_dict()

    def exigir(self) -> "Otimizacao":
        if self.otim is None:
            raise pr.ErroProtocolo("nenhuma otimização iniciada (POST /iniciar)")
        return self.otim

    def encerrar(self):
        if self.otim:
            self.otim.parar()
        self.gpu.shutdown(wait=True)


class Config:
    """Campos comuns de /iniciar e /avaliar."""

    def __init__(self, d: dict, servico: Servico):
        v = d.get("versao", pr.VERSAO)
        if int(v) != pr.VERSAO:
            raise pr.ErroProtocolo(f"versão do protocolo {v} (o servidor fala a {pr.VERSAO})")
        self.dados = d
        self.espaco = pr.espaco_de(d["parametros"]) if d.get("parametros") else None
        self.problema = pr.problema_de(d["problema"]) if d.get("problema") else None
        if self.problema:
            from arara.nucleo.motor import separar
            from arara.nucleo.contrato import modulo
            for c in self.problema.metricas():
                m, met = separar(c)
                try:
                    mod = modulo(m)
                except KeyError as e:
                    raise pr.ErroProtocolo(str(e)) from None
                if met not in mod.metricas:
                    raise pr.ErroProtocolo(f"{m!r} não tem a métrica {met!r} "
                                           f"(tem: {sorted(mod.metricas)})")
        from arara.nucleo.contrato import NIVEIS
        self.nivel = d.get("nivel", "rapido")
        if self.nivel not in NIVEIS:
            raise pr.ErroProtocolo(f"nível deve ser um de {NIVEIS}")
        self.escala = float(d.get("escala", 1.0))
        self.materiais = d.get("materiais")
        pr.materiais_de(self.materiais)          # valida já
        fixas = (d.get("fixas") or {}).get("malhas")
        # decodifica o contexto uma vez só (base64 → arrays)
        self.fixas = ({r: [{"vertices": pr.array(m["vertices"], m.get("tipo_vertices", "f4"), 3),
                            "tipo_vertices": "f8", "faces": pr.array(m["faces"], "i4", 3),
                            **({"acabamento": m["acabamento"]} if m.get("acabamento") else {})}  # 4g4
                           for m in (x if isinstance(x, list) else [x]) if m]
                       for r, x in fixas.items()} if fixas else None)
        # 4f5 (só acrescentado ao v1): "gerador" = o servidor gera a geometria (sem o GH);
        # "fixos" = valores dos parâmetros do gerador que não estão no genoma
        self.gerador = None
        if d.get("gerador"):
            from arara.servidor.geradores import Gerador
            self.gerador = Gerador(str(d["gerador"]), d.get("fixos"), self.espaco, self.escala,
                                   self.materiais, self.fixas)
        chaves = self.problema.metricas() if self.problema else list(d.get("metricas", []))
        # campos por sensor (4f3b, só no /avaliar): ["sol_luz.radiacao", ...]
        self.campos = list(dict.fromkeys(d.get("campos") or []))
        disp = campos()
        for c in self.campos:
            m, _, nome = str(c).partition(".")
            if nome not in disp.get(m, {}):
                raise pr.ErroProtocolo(f"campo desconhecido {c!r} (há: "
                                       f"{sorted(f'{a}.{b}' for a, x in disp.items() for b in x)})")
        # ajustes por módulo (só acrescentado ao v1): "carbono_custo": {"arquivo": ..., "anos": ...}
        self.opcoes = {}
        if d.get("carbono_custo"):
            from arara.modulos.carbono_custo.fatores import fatores_de
            try:
                fatores_de(d["carbono_custo"])       # valida já
            except (ValueError, TypeError, KeyError) as e:
                raise pr.ErroProtocolo(str(e)) from None
            self.opcoes["carbono_custo"] = d["carbono_custo"]
        # programa (4e): lote, áreas-meta e adjacências; mesmo formato do programa.json
        pedidas = {c.split(".", 1)[1] for c in chaves if c.startswith("programa.")}
        if d.get("programa") or pedidas:
            from arara.modulos.programa.modulo import COM_ADJ, COM_AREAS, COM_LOTE
            from arara.modulos.programa.necessidades import programa_de
            try:
                prog = programa_de(d.get("programa"))
            except (ValueError, TypeError, KeyError) as e:
                raise pr.ErroProtocolo(str(e)) from None
            for falta, quais, onde in ((prog["lote"] is None, COM_LOTE, "o lote (componente Lote)"),
                                       (not prog["areas"], COM_AREAS, "as áreas-meta ('areas')"),
                                       (not prog["adjacencias"], COM_ADJ, "as 'adjacencias'")):
                if falta and pedidas & quais:
                    raise pr.ErroProtocolo(f"programa.{sorted(pedidas & quais)[0]} precisa de {onde} "
                                           "no campo 'programa'")
            if d.get("programa"):
                self.opcoes["programa"] = d["programa"]
        # vento (5a5): terreno, setores e fração operável das janelas
        if d.get("vento") is not None:
            from arara.modulos.vento.rosa import opcoes as opcoes_vento
            try:
                self.opcoes["vento"] = opcoes_vento(d["vento"])
            except ValueError as e:
                raise pr.ErroProtocolo(str(e)) from None
        # sol_luz (onda 1, funções do Jifto): período das horas de sol/radiação e tipo de céu da radiação
        if d.get("sol_luz") is not None:
            from arara.nucleo.periodo import opcoes as opcoes_sol
            try:
                self.opcoes["sol_luz"] = opcoes_sol(d["sol_luz"])
            except ValueError as e:
                raise pr.ErroProtocolo(str(e)) from None
        # vistas (6b, funções do Jifto): alvos da linha de visada e distância máxima da vista
        if d.get("vistas") is not None:
            from arara.modulos.vistas.modulo import opcoes as opcoes_vistas
            try:
                self.opcoes["vistas"] = opcoes_vistas(d["vistas"])
            except (ValueError, TypeError) as e:
                raise pr.ErroProtocolo(str(e)) from None
        # termico (4g5): zona bioclimática da NBR 15575 e abertura do ático (FT)
        if d.get("termico") is not None:
            from arara.nucleo import normas
            t = d["termico"]
            if not isinstance(t, dict) or set(t) - {"zona_bioclimatica", "h_ventilacao_atico_cm", "utci_hora"}:
                raise pr.ErroProtocolo("termico: use {'zona_bioclimatica': '1'…'8' ou '1R'…'6B', "
                                       "'h_ventilacao_atico_cm': número, 'utci_hora': 0–8759}")
            try:
                normas.u_max_parede(str(t.get("zona_bioclimatica", normas.ZONA_PADRAO)), 0.5)
                if t.get("h_ventilacao_atico_cm") is not None:
                    float(t["h_ventilacao_atico_cm"])
                if t.get("utci_hora") is not None:
                    hu = t["utci_hora"]
                    if isinstance(hu, bool) or int(hu) != hu or not 0 <= int(hu) < 8760:
                        raise ValueError(f"utci_hora deve ser inteiro de 0 a 8759, não {hu!r}")
            except (ValueError, TypeError) as e:
                raise pr.ErroProtocolo(f"termico: {e}") from None
            self.opcoes["termico"] = dict(t)
        precisa_rosa = "vento" in (d.get("detalhes") or [])
        from arara.modulos.carbono_custo.modulo import SEM_CLIMA
        from arara.modulos.termico.modulo import _CONSTR
        precisa_clima = any(not (c.startswith("estrutura.") or c.startswith("programa.") or
                                 (c.startswith("carbono_custo.") and c.split(".")[1] in SEM_CLIMA) or
                                 (c.startswith("termico.") and c.split(".")[1] in _CONSTR))
                            for c in chaves) or bool(self.campos) or precisa_rosa
        self.clima, self.cache = servico.clima(d.get("epw")) if precisa_clima else (None, None)
        if self.cache is None:
            from arara.nucleo.cache import Cache
            self.cache = Cache()


class Otimizacao:
    def __init__(self, cfg: Config, servico: Servico, rodada: int = 1):
        from arara.otimizacao.otimizador import Sessao
        d = cfg.dados
        if cfg.espaco is None or cfg.problema is None:
            raise pr.ErroProtocolo("/iniciar precisa de 'parametros' e 'problema'")
        self.cfg, self.servico, self.rodada = cfg, servico, rodada
        self.trava = threading.RLock()
        p = cfg.problema
        self.sessao = Sessao(cfg.espaco, p.objetivos, [p.sentido(o) for o in p.objetivos],
                             d.get("algoritmo", "auto"), int(d.get("populacao", 48)),
                             int(d.get("geracoes", 20)), int(d.get("semente", 0)))
        from arara.otimizacao.progresso import Progresso
        self.progresso = Progresso(self.sessao.nomes, self.sessao.sentidos)   # GET /progresso
        self.caso = str(d.get("caso", "gh"))
        self.saida = Path(d.get("saida") or caminhos.RESULTADOS / self.caso)
        self.reatribuir_s = float(d.get("reatribuir_s", 120))
        self.memo: dict[tuple, tuple[np.ndarray, float]] = {}   # projeto → (F, violação)
        self.geom: dict[tuple, object] = {}                     # projeto → geometria (exportar)
        self.tempos_cliente: list[float] = []                   # s por variante (lado do GH)
        self.tempos_gpu: list[tuple[int, float]] = []           # (n variantes, s) por lote
        self.erro: str | None = None
        self.arquivo: str | None = None
        self.estado = "gerando"
        self.t0 = time.perf_counter()
        self._futuro: Future | None = None
        self.a_gerar: list[int] = []        # 4f5: índices que o próprio servidor gera
        self._novo_lote()

    # ---------------------------------------------------------------- lote
    def _novo_lote(self):
        params = self.sessao.pedir()
        if params is None:
            self._terminar()
            return
        self.lote = params
        self.geracao = self.sessao.geracao
        self.chaves = [chave(p) for p in params]
        self.recebidos: dict[int, tuple] = {}     # índice → (objeto, objeto p/ exportar) | None
        primeiro: dict[tuple, int] = {}
        self.pendentes: list[int] = []
        self.atribuidos: dict[int, float] = {}
        for i, k in enumerate(self.chaves):
            if k in self.memo or k in primeiro:
                continue                           # já avaliado / repetido no lote
            primeiro[k] = i
            self.pendentes.append(i)
        self.estado = "gerando"
        if self.cfg.gerador is not None:     # 4f5: nenhum cliente gera; tudo na thread da GPU
            self.a_gerar, self.pendentes = self.pendentes, []
            self._avaliar()
        elif not self.pendentes:
            self._avaliar()

    def tarefas(self, maximo: int = 0) -> dict:
        with self.trava:
            if self.estado != "gerando":
                return dict(self.estado_dict(), tarefas=[])
            if not self.pendentes:                # tudo distribuído: reenvia as atrasadas
                agora = time.perf_counter()
                atrasadas = [i for i, t in self.atribuidos.items()
                             if i not in self.recebidos and agora - t > self.reatribuir_s]
                self.pendentes.extend(sorted(atrasadas))
            n = len(self.pendentes) if maximo <= 0 else min(maximo, len(self.pendentes))
            dar, self.pendentes = self.pendentes[:n], self.pendentes[n:]
            agora = time.perf_counter()
            for i in dar:
                self.atribuidos[i] = agora
            saida = self.estado_dict()
            if not dar:
                saida["estado"] = "aguardar"
                saida["motivo"] = "esperando outros clientes terminarem o lote"
            saida["tarefas"] = [dict(id=f"{self.rodada}-{self.geracao}-{i}", parametros=self.lote[i])
                                for i in dar]
            return saida

    def resultados(self, lista: list[dict]) -> dict:
        """[{"id", "geometria": {...}} | {"id", "erro": "..."}, "tempo_s"?]"""
        aceitos, erros = 0, []
        convertidos = []
        for r in lista:            # decodifica fora da trava (vários clientes ao mesmo tempo)
            rod, g, i = self._id(r.get("id"))
            obj = None
            if r.get("geometria") is not None and not r.get("erro"):
                try:
                    obj = pr.geometria_de(r["geometria"], self.cfg.escala, self.cfg.materiais,
                                          self.cfg.fixas)
                except pr.ErroProtocolo as e:
                    erros.append(f"{r['id']}: {e}")
            elif r.get("erro"):
                erros.append(f"{r['id']}: {r['erro']}")
            convertidos.append((rod, g, i, obj, r.get("tempo_s")))
        with self.trava:
            for rod, g, i, obj, t in convertidos:
                if self.estado != "gerando" or (rod, g) != (self.rodada, self.geracao) \
                        or i in self.recebidos \
                        or not 0 <= i < len(self.lote):
                    continue      # atrasada (geração anterior) ou repetida
                self.recebidos[i] = obj
                aceitos += 1
                if t is not None:
                    self.tempos_cliente.append(float(t))
            if erros:
                self.erro = "; ".join(erros)[-2000:]
            if self.estado == "gerando" and not self.pendentes and \
                    all(i in self.recebidos for i in self.atribuidos):
                self._avaliar()
            saida = self.estado_dict()
            saida.update(aceitos=aceitos, erros=erros)
            return saida

    @staticmethod
    def _id(texto) -> tuple:
        """Id "rodada-geração-índice" → três inteiros."""
        try:
            rod, g, i = (int(x) for x in str(texto).split("-"))
        except (TypeError, ValueError):
            raise pr.ErroProtocolo(f"id de tarefa inválido: {texto!r}") from None
        return rod, g, i

    def devolver(self, ids: list) -> dict:
        """Tarefas pegas e não feitas (cliente parou): voltam já para a fila."""
        n = 0
        with self.trava:
            for texto in ids:
                rod, g, i = self._id(texto)
                if self.estado == "gerando" and (rod, g) == (self.rodada, self.geracao) \
                        and i in self.atribuidos and i not in self.recebidos \
                        and i not in self.pendentes:
                    del self.atribuidos[i]
                    self.pendentes.insert(0, i)
                    n += 1
            return dict(self.estado_dict(), devolvidas=n)

    # ---------------------------------------------------------------- GPU
    def _avaliar(self):
        self.estado = "avaliando"
        self._futuro = self.servico.gpu.submit(self._avaliar_gpu, self.geracao)

    def _gerar_nativo(self):
        """4f5: o servidor monta as variantes do lote (erro numa variante = inviável, como no GH)."""
        erros = []
        for i in self.a_gerar:
            t0 = time.perf_counter()
            try:
                self.recebidos[i] = (self.cfg.gerador(self.lote[i]), None)
            except Exception as e:
                self.recebidos[i] = None
                erros.append(f"{self.lote[i]}: {type(e).__name__}: {e}")
            self.tempos_cliente.append(time.perf_counter() - t0)   # aqui: s por variante gerada
        self.a_gerar = []
        if erros:
            self.erro = "; ".join(erros)[-2000:]

    def _avaliar_gpu(self, geracao: int):
        try:
            if self.cfg.gerador is not None:
                self._gerar_nativo()
            idx = [i for i, o in self.recebidos.items() if o is not None]
            F_novo, v_novo = None, None
            t0 = time.perf_counter()
            if idx:
                from arara.nucleo.motor import avaliar_problema
                cena = self.servico._cena([self.recebidos[i][0] for i in idx], self.cfg.clima,
                                          self.cfg.opcoes)
                self.cfg.cache.resultados.clear()
                F_t, v_t = avaliar_problema(cena, self.cfg.problema, self.cfg.nivel, self.cfg.cache)
                F_novo = F_t.detach().double().cpu().numpy()
                v_novo = v_t.detach().double().cpu().numpy()
                self.tempos_gpu.append((len(idx), time.perf_counter() - t0))
            with self.trava:
                if self.estado != "avaliando" or geracao != self.geracao:
                    return             # parado no meio
                m = len(self.sessao.nomes)
                for j, i in enumerate(idx):
                    self.memo[self.chaves[i]] = (F_novo[j], float(v_novo[j]))
                    self.geom[self.chaves[i]] = self.recebidos[i][1]
                for i, o in self.recebidos.items():
                    if o is None and self.chaves[i] not in self.memo:
                        self.memo[self.chaves[i]] = (np.full(m, np.nan), np.nan)  # erro → inviável
                F = np.array([self.memo[k][0] for k in self.chaves], dtype=float).reshape(-1, m)
                viol = np.array([self.memo[k][1] for k in self.chaves], dtype=float)
                self.sessao.responder(F, viol)
                self.progresso.registrar(*self.sessao.problema.registro[-1])  # mesmos F/violação
                self._novo_lote()
        except Exception:
            with self.trava:
                self.erro = traceback.format_exc()[-4000:]
                self.estado = "erro"
                self._exportar()

    # ---------------------------------------------------------------- fim
    def _terminar(self):
        self.estado = "fim"
        self._exportar()

    def parar(self) -> dict:
        with self.trava:
            if self.estado in ("gerando", "avaliando"):
                self.estado = "fim"
                self._exportar()
            return self.estado_dict()

    def resultado(self):
        r = self.sessao.resultado()
        r.info.update(caso=self.caso, nivel=self.cfg.nivel, problema=self.cfg.dados.get("problema"),
                      cliente=self.cfg.dados.get("cliente"), **self.tempos())
        if self.cfg.gerador is not None:
            r.info.update(gerador=self.cfg.gerador.nome, fixos=self.cfg.dados.get("fixos") or {})
        return r

    def _exportar(self):
        from arara.otimizacao.pareto import exportar
        if not self.sessao.problema.registro:
            return
        try:
            r = self.resultado()
            g = self.cfg.gerador
            exportar(r, str(self.saida), gerador=g.exportar if g is not None else lambda p: self.geom[chave(p)])
            self.arquivo = str(self.saida / "resultado.json")
        except Exception:
            self.erro = (self.erro or "") + "\nao exportar:\n" + traceback.format_exc()[-3000:]

    def tempos(self) -> dict:
        tc = self.tempos_cliente
        n_gpu = sum(n for n, _ in self.tempos_gpu)
        s_gpu = sum(t for _, t in self.tempos_gpu)
        return dict(tempo_cliente_s_por_variante=round(float(np.mean(tc)), 4) if tc else None,
                    tempo_gpu_s_por_variante=round(s_gpu / n_gpu, 5) if n_gpu else None,
                    tempo_gpu_s=round(s_gpu, 3), variantes_geradas=len(tc) or None,
                    tempo_total_s=round(time.perf_counter() - self.t0, 2))

    def progresso_dict(self, desde: int = 0) -> dict:
        """GET /progresso: estado + histórico por geração (a partir de `desde`) + frente."""
        with self.trava:
            return dict(self.estado_dict(), parametros_espaco=self.cfg.espaco.descrever(),
                        **self.progresso.dict(desde))

    def estado_dict(self) -> dict:
        with self.trava:
            d = dict(versao=pr.VERSAO, estado=self.estado, rodada=self.rodada,
                     parametros=list(self.cfg.espaco.nomes),
                     geracao=getattr(self, "geracao", 0),
                     geracoes=self.sessao.info["geracoes"],
                     avaliacoes=sum(len(p) for p, _, _ in self.sessao.problema.registro),
                     no_cache=len(self.memo), erro=self.erro, arquivo=self.arquivo,
                     algoritmo=self.sessao.nome_alg,
                     gerador=self.cfg.gerador.nome if self.cfg.gerador is not None else None,
                     **self.tempos())
            if self.estado == "gerando":
                d.update(lote=len(self.lote), faltam=len(self.pendentes) + sum(
                    1 for i in self.atribuidos if i not in self.recebidos))
            return d


def esperar(otim: Otimizacao, timeout: float = 600.0):
    """Espera a avaliação em curso (para testes)."""
    f = otim._futuro
    if f is not None:
        f.result(timeout)

