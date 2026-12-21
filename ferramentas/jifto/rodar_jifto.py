"""Roda os casos da comparação no Jifto (1.6 ou mais novo), pela API de scripts do próprio Jifto.

Rodar DENTRO do Rhino 8 (Python 3), num arquivo NOVO e VAZIO, com o Jifto carregado
(comando jiftoTogglePanel se o painel não abriu):
    _-ScriptEditor _Run "C:\\Users\\PC\\Documents\\Arara\\arara\\ferramentas\\jifto\\rodar_jifto.py"

O Rhino NÃO fica travado: o script avança um passo por segundo (timer da interface) e escreve o
andamento na linha de comando. Rodar o script de novo enquanto ele roda = parar.

O que faz:
1. Se faltar clima no Jifto (casos das salas), importa o EPW de dados/epw (Start > Climate = Local,
   sem terreno, prédios nem árvores). O Jifto pergunta se pode ler a pasta do EPW: responda Yes.
2. Para cada caso de CASOS: cria a geometria de `casos.py` (a mesma do `rodar_arara.py`), diz ao
   Jifto o que analisar, ajusta as opções, roda o job, lê as estatísticas, exporta os pontos e salva
   em resultados/jifto/<data-hora>/:
     <caso>_pontos.csv  x, y, z (m), valor, receptor, lado
     <caso>_resumo.json opções usadas (lidas de volta), estatísticas, tempo do job
     <caso>.png         planta com a legenda do Jifto
     registro.jsonl     cada chamada à API e a resposta
   e apaga a geometria antes do próximo caso.

API (Jifto 1.6): jifto_find (ações e papéis), jifto_get/jifto_set (opções), jifto_run (ação ou job),
jifto_job, jifto_results, jifto_capture. Importar e exportar exigem chamada assíncrona (CallAsync).
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import casos  # noqa: E402

# ------------------------------------------------------------------ o que rodar
# Rodada 1 (18/12): AIJ, horas de sol e radiação do ano, DF, DA, UTCI.
CASOS_RODADA1 = [
    ("aij_r1.0_uniforme", "aij", {"resolucao": 1.0, "adaptativa": False}),
    ("aij_r0.625_uniforme", "aij", {"resolucao": 0.625, "adaptativa": False}),
    ("aij_r0.625_adaptativa", "aij", {"resolucao": 0.625, "adaptativa": True}),
    ("sala_A_horas_sol", "sala_A", {"tipo": "horas_sol"}),
    ("sala_A_radiacao", "sala_A", {"tipo": "radiacao"}),
    ("sala_A_df", "sala_A", {"tipo": "df"}),
    ("sala_A_df_sem_reflexao", "sala_A", {"tipo": "df", "reflexoes": 0}),
    ("sala_A_da", "sala_A", {"tipo": "da"}),
    ("sala_A_utci", "sala_A", {"tipo": "utci"}),
    ("sala_B_horas_sol", "sala_B", {"tipo": "horas_sol"}),
    ("sala_B_radiacao", "sala_B", {"tipo": "radiacao"}),
    ("sala_B_df", "sala_B", {"tipo": "df"}),
    ("sala_B_da", "sala_B", {"tipo": "da"}),
    ("sala_B_utci", "sala_B", {"tipo": "utci"}),
]
# Rodada 2 (21/12): as funções da onda 1 (etapa 6a), definidas em casos.ONDA1 (as mesmas do rodar_arara.py)
CASOS_ONDA1 = [(casos.nome_onda1(v, c), v, dict(casos.ONDA1[c]["jifto"])) for v, c in casos.CASOS_ONDA1]
# O que roda: troque por CASOS_RODADA1 (ou some as duas listas) para refazer a rodada 1.
CASOS = CASOS_ONDA1
# Refazer só alguns casos dentro de uma rodada anterior (pasta em resultados/jifto); vazio = rodada nova.
# 21/12: iluminância e temperatura do chão saíram com o kind errado (refeitas); depois UTCI e chão com o vento do EPW.
REFAZER = ["sala_B_o1_utci_hora", "sala_B_o1_utci_quente", "sala_B_o1_superficie"]
REFAZER_PASTA = "20261221-1419"
# Casos B a E do AIJ (JSON de `preparar_aij_casos.py` em resultados/jifto/aij_casos/): com True, a fila é SÓ
# esses casos, cada um nas resoluções de RESOLUCOES_CASOS_AIJ (rel16 = a b/16 do Arara na mesma escala).
SO_CASOS_AIJ = False         # True: a fila do vento B–E (rodada 21/12 já feita)
RESOLUCOES_CASOS_AIJ = ["rel16", "rel10"]
FILTRO_CASOS_AIJ = None      # ex.: ["D-0", "E-ac-225"]: só esses (None = todos os JSON da pasta)
PASTA_RODADA = None          # ex.: r"...\resultados\jifto\20261221-1240": refaz os casos dentro dessa rodada
VENTO_ENTRADA = 5.0          # m/s (o resultado é normalizado; o valor só muda a escala)
MEDIA_DA_RAPIDEZ = False     # wind.toggle.average (ver _montar_aij)
SUAVIZACAO_VENTO = 0         # % (o padrão do Jifto é 25: média espacial só para a imagem ficar limpa)
ESPERA_MAX = 4 * 3600        # s por caso
UTCI_DATA = {"mes": 1, "dia": 15, "hora": 15}   # uma hora quente de verão; o Arara faz o ano inteiro
UTCI_ANO = 2025              # ano de projeto do microclima (o padrão do Jifto, 2050, aquece o EPW)
DOMINIO_UTCI = (-30.0, -25.0, 0.0, 30.0, 35.0, 30.0)   # caixa (m) em volta da sala e do bloco
IGNORAR_GPU_OCUPADA = False  # True roda mesmo com outro programa na GPU (o tempo fica errado)
INTERVALO = 1.0              # s entre passos




def casos_aij_extra():
    """Fila dos casos B a E do AIJ, dos JSON de resultados/jifto/aij_casos/ (vazia se não houver)."""
    pasta = os.path.join(casos.RAIZ, "resultados", "jifto", "aij_casos")
    fila = []
    if os.path.isdir(pasta):
        for arq in sorted(os.listdir(pasta)):
            if not arq.endswith(".json") or (FILTRO_CASOS_AIJ and arq[:-5] not in FILTRO_CASOS_AIJ):
                continue
            with open(os.path.join(pasta, arq), encoding="utf-8") as f:
                res = json.load(f)["resolucoes"]
            for r in RESOLUCOES_CASOS_AIJ:
                fila.append(("aijcaso_%s_%s" % (arq[:-5], r), "aij_caso",
                             {"arquivo": os.path.join(pasta, arq), "resolucao": res[r], "adaptativa": False}))
    return fila


if SO_CASOS_AIJ and casos_aij_extra():
    CASOS = casos_aij_extra()


# ------------------------------------------------------------------ API do Jifto
def _carregar_jifto():
    import clr
    try:
        clr.AddReference("jifto")
    except Exception:
        import System
        achados = [a for a in System.AppDomain.CurrentDomain.GetAssemblies() if a.GetName().Name == "jifto"]
        if not achados:
            raise RuntimeError("O Jifto não está carregado neste Rhino. Abra o painel com jiftoTogglePanel.")
        clr.AddReference(achados[0].Location)
    from jifto.Agents import JiftoAgentApi
    return JiftoAgentApi


class ErroJifto(RuntimeError):
    pass


class Jifto:
    def __init__(self, pasta):
        self.api = _carregar_jifto()
        self.registro = open(os.path.join(pasta, "registro.jsonl"), "a", encoding="utf-8")

    def _anotar(self, ferramenta, args, resposta, t0):
        self.registro.write(json.dumps({"t": round(time.time() - t0, 3), "ferramenta": ferramenta, "args": args,
                                        "resposta": resposta}, ensure_ascii=False) + "\n")
        self.registro.flush()

    def __call__(self, ferramenta, **args):
        t0 = time.time()
        resposta = json.loads(self.api.Call(ferramenta, json.dumps(args)))
        self._anotar(ferramenta, args, resposta, t0)
        if resposta.get("ok") is False:
            raise ErroJifto("%s: %s %s" % (ferramenta, resposta.get("error"), resposta.get("fix", "")))
        return resposta

    def acao(self, acao, **parametros):
        return self("jifto_run", action=acao, parameters=parametros) if parametros else self("jifto_run", action=acao)

    def acao_async(self, acao, **parametros):
        """Ações que o Jifto só aceita assíncronas (importar, exportar). Devolve a Task do .NET."""
        args = {"action": acao, "parameters": parametros}
        self._anotar("jifto_run (async)", args, None, time.time())
        return self.api.CallAsync("jifto_run", json.dumps(args))

    def ajustar(self, pares):
        """[(id, valor), ...] um a um, na ordem dada (um limite pode depender do anterior, como o último
        dia do mês); devolve {id: valor lido de volta} e, em "_recusados", o que o Jifto não aceitou."""
        recusados = {}
        for i, v in pares:
            try:
                self("jifto_set", set=[{"id": i, "value": v}])
            except ErroJifto as e:
                recusados[i] = "%r: %s" % (v, e)
        lidos = self.ler([i for i, _ in pares])
        if recusados:
            lidos["_recusados"] = recusados
            escrever("  opções recusadas: %s" % recusados)
        return lidos

    def ler(self, ids):
        r = self("jifto_get", get=list(ids))["settings"]
        return {k: (v.get("label") or v.get("value")) if isinstance(v, dict) else v for k, v in r.items()}


# ------------------------------------------------------------------ utilidades
def escrever(msg):
    import Rhino
    Rhino.RhinoApp.WriteLine("[arara×jifto] " + msg)


def gpu_ocupada():
    """Processos (fora o Rhino) usando a GPU para cálculo, pelo nvidia-smi; [] se não der para saber."""
    try:
        saida = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
                                "--format=csv,noheader"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return []
    return [l.strip() for l in saida.splitlines()
            if l.strip() and "python" in l.lower()]   # o que importa aqui: o Arara/XLB rodando


def converter_csv(origem, destino, m_por_unidade):
    """CSV do Jifto (Receiver, Side, X, Y, Z, valor) → x, y, z em metros, valor, receptor, lado."""
    import csv
    with open(origem, newline="", encoding="utf-8-sig") as a, open(destino, "w", newline="", encoding="utf-8") as b:
        leitor, escritor = csv.reader(a), csv.writer(b)
        cab = next(leitor)
        nomes = [c.strip().lower() for c in cab]
        ix = [i for i, n in enumerate(nomes) if n.startswith(("x ", "x(")) or n == "x"][0]
        iy, iz = ix + 1, ix + 2
        iv = iz + 1
        escritor.writerow(["x", "y", "z", "valor", "receptor", "lado"])
        for linha in leitor:
            try:
                escritor.writerow([repr(float(linha[ix]) * m_por_unidade), repr(float(linha[iy]) * m_por_unidade),
                                   repr(float(linha[iz]) * m_por_unidade), linha[iv],
                                   linha[0] if ix > 0 else "", linha[1] if ix > 1 else ""])
            except (ValueError, IndexError):
                continue
    return cab[iv] if len(cab) > iv else "valor"


def versao_jifto():
    import Rhino
    try:
        pid = Rhino.PlugIns.PlugIn.IdFromName("jifto")
        return str(Rhino.PlugIns.PlugIn.GetPlugInInfo(pid).Version)
    except Exception:
        return None


# ------------------------------------------------------------------ geometria no Rhino
class Modelo:
    def __init__(self, doc):
        import Rhino
        self.R = Rhino
        self.doc = doc
        self.mpu = Rhino.RhinoMath.UnitScale(doc.ModelUnitSystem, Rhino.UnitSystem.Meters)
        self.k = 1.0 / self.mpu
        self.rotulos = {}   # id do objeto -> rótulo do Arara (a coluna "receptor" do CSV do Jifto)

    def malha(self, v, f, nome):
        G = self.R.Geometry
        m = G.Mesh()
        for p in v:
            m.Vertices.Add(p[0] * self.k, p[1] * self.k, p[2] * self.k)
        for t in f:
            m.Faces.AddFace(*t)
        m.Normals.ComputeNormals()
        m.Compact()
        a = self.R.DocObjects.ObjectAttributes()
        a.Name = nome
        return self.doc.Objects.AddMesh(m, a)

    def criar(self, malhas):
        """{rotulo: [ids]} a partir de [(vertices, faces, rotulo)] em metros."""
        ids = {}
        for i, (v, f, rot) in enumerate(malhas):
            ids.setdefault(rot, []).append(str(self.malha(v, f, "arara_%s_%d" % (rot, i))))
        self.doc.Views.Redraw()
        self.rotulos.update({i: rot for rot, lista in ids.items() for i in lista})
        return ids

    def caixa(self, x0, y0, z0, x1, y1, z1, nome):
        G = self.R.Geometry
        bb = G.BoundingBox(x0 * self.k, y0 * self.k, z0 * self.k, x1 * self.k, y1 * self.k, z1 * self.k)
        a = self.R.DocObjects.ObjectAttributes()
        a.Name = nome
        return str(self.doc.Objects.AddBrep(G.Box(bb).ToBrep(), a))

    def apagar(self, ids):
        import System
        for i in ids:
            self.doc.Objects.Delete(System.Guid(i), True)
        self.doc.Views.Redraw()


# ------------------------------------------------------------------ a rodada
LIMPEZA = ["sunlight.geometry.analysis-meshes.clear", "sunlight.geometry.context-meshes.clear",
           "daylight.selection.interior-analysis.clear", "daylight.selection.facade-analysis.clear",
           "daylight.selection.context.clear", "wind.domain.clear"]


class Rodada:
    def __init__(self, doc, pasta, lista, info=None):
        self.pasta = pasta
        self.j = Jifto(pasta)
        self.m = Modelo(doc)
        self.fila = list(lista)
        self.i = 0
        self.fase = "clima" if any(not c.startswith("aij") for _, c, _ in self.fila) else "preparar"
        self.ids = []
        self.atual = None
        self.info = info or {"inicio": datetime.datetime.now().isoformat(timespec="seconds"),
                             "versao_jifto": versao_jifto(), "metros_por_unidade": self.m.mpu, "casos": {}}
        self.t_inicio = time.time()
        self.pasta_exp = self.j("jifto_find").get("export_folder") or pasta
        # ajuda das ações dos módulos que ainda não estão no dump de 18/12 (vistas, ruído, chuva)
        for modulo in ("views", "noise", "stormwater"):
            try:
                with open(os.path.join(pasta, "acoes_%s.json" % modulo), "w", encoding="utf-8") as f:
                    json.dump(self.j("jifto_find", module=modulo), f, ensure_ascii=False, indent=1)
            except Exception as e:   # noqa: BLE001  (só documentação; não para a rodada)
                escrever("  (sem a ajuda de %s: %s)" % (modulo, e))

    # ---------------------------------------------------------- passos
    def passo(self):
        """Avança um pouco; False quando acabou."""
        try:
            return getattr(self, "_" + self.fase)()
        except Exception as e:   # um caso que falha não para os outros
            if self.fase in ("clima",):
                escrever("ERRO no clima: %s" % e)
                self.fase = "fim"
                return False
            self._falhou(str(e))
            return self.fase != "fim"

    def _clima(self):
        st = self.j.ler(["start.state.project-setup-complete", "start.state.climate-data-requested"])
        if st.get("start.state.project-setup-complete") and st.get("start.state.climate-data-requested"):
            escrever("clima já carregado no Jifto")
            self.fase = "preparar"
            return True
        _, _, rotulo, epw = casos.local_do_epw()
        if not epw:
            raise RuntimeError("não achei EPW em dados/epw")
        escrever("importando o clima %s (o Jifto vai pedir para ler a pasta: Yes)" % os.path.basename(epw))
        self.j.ajustar([("start.import.climate", 2), ("start.import.terrain", 0), ("start.import.buildings", 0),
                        ("start.import.trees", 0), ("start.import.point-clouds", 0)])
        self.j.acao("start.import.climate-file", path=epw)
        self.tarefa = self.j.acao_async("start.actions.set-up-project")
        self.fase = "clima_esperar"
        return True

    def _clima_esperar(self):
        if not self.tarefa.IsCompleted:
            return True
        r = json.loads(self.tarefa.Result)
        if r.get("ok") is False:
            raise RuntimeError(r.get("error"))
        self.job = r.get("job_id")
        self.fase = "clima_job"
        return True

    def _clima_job(self):
        r = self.j("jifto_job", job_id=self.job)
        if r["state"] == "running":
            return True
        if r["state"] != "done":
            raise RuntimeError("importação: %s" % r.get("error"))
        sitio = self.j("jifto_find")["status"].get("site")
        self.info["local"] = sitio
        escrever("clima importado: %s" % json.dumps(sitio, ensure_ascii=False))
        self.fase = "preparar"
        return True

    def _preparar(self):
        if self.i >= len(self.fila):
            return self._terminar()
        nome, caso, p = self.fila[self.i]
        escrever("caso %d/%d: %s" % (self.i + 1, len(self.fila), nome))
        self.atual = {"caso": nome, "parametros": p}
        self._limpar_jifto()
        self.m.rotulos = {}
        modulo, tipo, opcoes = (self._montar_aij(p) if caso == "aij" else self._montar_aij_caso(p)
                                if caso == "aij_caso" else self._montar_sala(caso, p))
        self.atual.update({"modulo": modulo, "tipo": tipo, "opcoes": opcoes, "rotulos_por_receptor": self.m.rotulos})
        self.t0 = time.time()
        # sem tipo: o Jifto roda a análise que as opções escolheram (ex.: iluminância no lugar do DF)
        r = self.j("jifto_run", module=modulo, kind=tipo) if tipo else self.j("jifto_run", module=modulo)
        self.job = r["job_id"]
        self.fase = "rodando"
        return True

    def _rodando(self):
        r = self.j("jifto_job", job_id=self.job)
        if r["state"] == "running":
            if time.time() - self.t0 > ESPERA_MAX:
                self.j("jifto_job", job_id=self.job, cancel=True)
                raise RuntimeError("passou de %d s; cancelado" % ESPERA_MAX)
            return True
        self.atual["job"] = r
        self.atual["tempo_parede_s"] = round(time.time() - self.t0, 1)
        if r["state"] != "done":
            raise RuntimeError("o job terminou como %s: %s" % (r["state"], r.get("error")))
        self.atual["tempo_job_s"] = r.get("elapsed_seconds")
        self.atual["resultados"] = self.j("jifto_results", module=self.atual["modulo"])
        try:
            png = self.j("jifto_capture", view="top").get("file")
            if png and os.path.isfile(png):
                shutil.copy(png, os.path.join(self.pasta, self.atual["caso"] + ".png"))
        except ErroJifto as e:
            escrever("  (sem imagem: %s)" % e)
        # exporta na pasta do próprio Jifto (fora dela ele pede confirmação) e depois copia
        self.csv_jifto = os.path.join(self.pasta_exp, "arara_%s.csv" % self.atual["caso"])
        if os.path.isfile(self.csv_jifto):
            os.remove(self.csv_jifto)
        self.tarefa = self.j.acao_async("export.results", path=self.csv_jifto, format="csv")
        self.fase = "exportando"
        return True

    def _exportando(self):
        if not self.tarefa.IsCompleted:
            return True
        r = json.loads(self.tarefa.Result)
        if r.get("ok") is False:
            erro = str(r.get("error"))
            # o Jifto ainda publicando o job anterior ("Wait for ... to finish before exporting"): tenta de novo
            if "finish before exporting" in erro and getattr(self, "tentativas_exp", 0) < 30:
                self.tentativas_exp = getattr(self, "tentativas_exp", 0) + 1
                time.sleep(2.0)
                self.tarefa = self.j.acao_async("export.results", path=self.csv_jifto, format="csv")
                return True
            raise RuntimeError("exportar: %s" % erro)
        self.tentativas_exp = 0
        self.job_exp = r.get("job_id")
        self.fase = "exportando_job"
        return True

    def _exportando_job(self):
        if self.job_exp:
            r = self.j("jifto_job", job_id=self.job_exp)
            if r["state"] == "running":
                return True
            if r["state"] != "done":
                raise RuntimeError("exportar: %s" % r.get("error"))
            arq = (r.get("result") or {}).get("file") or self.csv_jifto
        else:
            arq = self.csv_jifto
        nome = self.atual["caso"]
        self.atual["coluna_valor"] = converter_csv(arq, os.path.join(self.pasta, nome + "_pontos.csv"), self.m.mpu)
        self.atual["metros_por_unidade"] = self.m.mpu
        with open(os.path.join(self.pasta, nome + "_resumo.json"), "w", encoding="utf-8") as f:
            json.dump(self.atual, f, ensure_ascii=False, indent=1)
        self.info["casos"][nome] = {"ok": True, "tempo_parede_s": self.atual.get("tempo_job_s"),
                                    "tempo_ate_o_fim_s": self.atual["tempo_parede_s"]}
        escrever("  %s: job %.1f s, %s pontos" % (nome, self.atual.get("tempo_job_s") or -1,
                                                  self.atual["resultados"].get("point_count")))
        self._proximo()
        return True

    def _falhou(self, erro):
        nome = self.fila[self.i][0] if self.i < len(self.fila) else "?"
        escrever("  ERRO em %s: %s" % (nome, erro))
        self.info["casos"][nome] = {"ok": False, "erro": erro}
        if self.atual:
            self.atual["erro"] = erro
            with open(os.path.join(self.pasta, nome + "_resumo.json"), "w", encoding="utf-8") as f:
                json.dump(self.atual, f, ensure_ascii=False, indent=1, default=str)
        self._proximo()

    def _proximo(self):
        try:
            self._limpar_jifto()
        except Exception:
            pass
        self.m.apagar(self.ids)
        self.ids = []
        self.i += 1
        self.fase = "preparar"
        self._salvar()

    def _terminar(self):
        self.info["total_s"] = round(time.time() - self.t_inicio, 1)
        self._salvar()
        with open(os.path.join(casos.RAIZ, "resultados", "jifto", "ultimo.txt"), "w", encoding="utf-8") as f:
            f.write(self.pasta)
        escrever("fim em %.0f s. Agora rode: .venv\\Scripts\\python.exe %s" %
                 (self.info["total_s"], os.path.join(AQUI, "comparar.py")))
        self.fase = "fim"
        self.j.registro.close()
        return False

    def _fim(self):
        return False

    def _salvar(self):
        with open(os.path.join(self.pasta, "execucao.json"), "w", encoding="utf-8") as f:
            json.dump(self.info, f, ensure_ascii=False, indent=1, default=str)

    def _limpar_jifto(self):
        for a in LIMPEZA:
            try:
                self.j.acao(a)
            except ErroJifto:
                pass

    # ---------------------------------------------------------- casos
    def _dominio(self, x0, y0, z0, x1, y1, z1):
        """Caixa do domínio do vento/microclima: o Jifto copia a caixa e a caixa pode sair do modelo."""
        cx = self.m.caixa(x0, y0, z0, x1, y1, z1, "arara_dominio")
        self.j.acao("wind.domain.replace", domain=cx)
        self.m.apagar([cx])

    def _montar_aij(self, p):
        ids = self.m.criar(casos.predio_aij())
        self.ids += [i for lista in ids.values() for i in lista]
        c, r, h = casos.DOMINIO_AIJ["centro"], casos.DOMINIO_AIJ["raio"], casos.DOMINIO_AIJ["altura"]
        self._dominio(c[0] - r, c[1] - r, c[2], c[0] + r, c[1] + r, c[2] + h)
        opcoes = self.j.ajustar([
            ("wind.toggle.velocity-speedup", False), ("wind.toggle.direction-comfort", False),
            ("wind.slider.direction", casos.DIRECAO_VENTO), ("wind.slider.velocity", VENTO_ENTRADA),
            ("wind.toggle.uniform-adaptive", p["adaptativa"]), ("wind.slider.resolution", p["resolucao"]),
            ("wind.slider.smoothing", SUAVIZACAO_VENTO),
            # média do vetor velocidade (rajadas opostas se anulam), como o U e o V médios do ensaio e do Arara;
            # ligado, o Jifto faz a média da rapidez (maior na esteira)
            ("wind.toggle.average", MEDIA_DA_RAPIDEZ)])
        opcoes.update(self.j.ler(["wind.slider.amr-steps", "wind.state.domain"]))
        return "wind", "velocity", opcoes

    def _montar_aij_caso(self, p):
        """Um caso B a E do AIJ (JSON de preparar_aij_casos.py): geometria já escalada e girada (vento de oeste)."""
        with open(p["arquivo"], encoding="utf-8") as f:
            d = json.load(f)
        ids = self.m.criar([(v, f_, rot) for v, f_, rot in d["malhas"]])
        self.ids += [i for lista in ids.values() for i in lista]
        # a resolução ANTES do domínio: o Jifto confere a memória ao trocar o domínio, com a resolução que estiver
        # valendo (a do caso anterior: um domínio grande com a célula pequena do caso anterior não cabe)
        self.j.ajustar([("wind.toggle.uniform-adaptive", p["adaptativa"]), ("wind.slider.resolution", p["resolucao"])])
        self._dominio(*d["dominio"])
        opcoes = self.j.ajustar([
            ("wind.toggle.velocity-speedup", False), ("wind.toggle.direction-comfort", False),
            ("wind.slider.direction", d["direcao"]), ("wind.slider.velocity", VENTO_ENTRADA),
            ("wind.toggle.uniform-adaptive", p["adaptativa"]), ("wind.slider.resolution", p["resolucao"]),
            ("wind.slider.smoothing", SUAVIZACAO_VENTO), ("wind.toggle.average", MEDIA_DA_RAPIDEZ)])
        opcoes.update(self.j.ler(["wind.slider.amr-steps", "wind.state.domain"]))
        opcoes["arquivo_caso"] = p["arquivo"]
        return "wind", "velocity", opcoes

    def _montar_sala(self, variante, p):
        tipo = p["tipo"]
        malhas = casos.sala(casos.CASOS_SALA[variante])
        # no Jifto a janela fica como vão aberto (o Arara usa vidro com τ = 1 para ficar igual)
        ids = self.m.criar([m for m in malhas if m[2] != "vidro"])
        self.ids += [i for lista in ids.values() for i in lista]
        contexto = ids.get("contexto", [])
        envoltoria = ids["fachada"] + ids["piso"] + ids["cobertura"]
        if tipo in ("horas_sol", "radiacao"):
            self.j.acao("sunlight.geometry.analysis-meshes.add", objects=ids["fachada"] + ids["cobertura"] + ids["entorno"])
            if contexto:
                self.j.acao("sunlight.geometry.context-meshes.add", objects=contexto)
            energia = tipo == "radiacao"
            opcoes = self.j.ajustar([
                ("sunlight.mode.shadow-study", False), ("sunlight.mode.analysis", True),
                ("sunlight.mode.day-season", True), ("sunlight.mode.energy", energia),
                ("sunlight.datetime.start-month", 1), ("sunlight.datetime.start-day", 1),
                ("sunlight.datetime.end-month", 12), ("sunlight.datetime.end-day", 31),
                ("sunlight.datetime.hours", 0), ("sunlight.settings.end-hour", 23),
                # horas de sol: céu limpo (geometria, como o Arara); radiação: o clima do EPW
                ("sunlight.appearance.sky-condition", 3 if energia else 0),
                ("sunlight.advanced.resolution", casos.GRADE_EXTERNA),
                ("sunlight.advanced.temporal-resolution", 60), ("sunlight.advanced.sides", False)])
            return "sunlight", ("season_energy" if energia else "season"), opcoes
        if tipo in ("df", "da"):
            plano = self.m.criar([casos.plano_trabalho()])["plano"]
            self.ids += plano
            self.j.acao("daylight.selection.interior-analysis.add", objects=plano)
            self.j.acao("daylight.selection.context.add", objects=envoltoria + ids["entorno"] + contexto)
            pares = [("daylight.scope", 1), ("daylight.interior.metric", 0 if tipo == "df" else 1),
                     ("daylight.advanced.resolution", casos.GRADE_INTERNA),
                     ("daylight.slider.interior-samples", 16384),
                     ("daylight.settings.bounces", p.get("reflexoes", 12))]
            if tipo == "da":   # os mesmos do Arara: DA300, horas ocupadas 8–18 h
                pares += [("daylight.settings.sda-target-illuminance", 300), ("daylight.settings.sda-target-time", 50),
                          ("daylight.settings.sda-hours", 8), ("daylight.settings.sda-end-hour", 18),
                          ("daylight.advanced.temporal-resolution", 60)]
            opcoes = self.j.ajustar(pares)
            opcoes.update(self.j.ler(["daylight.advanced.ground-reflectance"]))
            return "daylight", ("df" if tipo == "df" else "sda"), opcoes
        if tipo == "vsc":
            # VSC nas fachadas (BRE 209: só o céu CIE encoberto); o resto faz sombra
            self.j.acao("daylight.selection.facade-analysis.add", objects=ids["fachada"])
            self.j.acao("daylight.selection.context.add",
                        objects=ids["cobertura"] + ids["piso"] + ids["entorno"] + contexto)
            opcoes = self.j.ajustar([("daylight.scope", 0), ("daylight.facade.metric", 0),
                                     ("daylight.advanced.resolution", casos.GRADE_EXTERNA),
                                     ("daylight.advanced.vsc-direction-count", 4096),
                                     ("daylight.advanced.sides", False)])
            return "daylight", "vsc", opcoes
        if tipo == "iluminancia":
            plano = self.m.criar([casos.plano_trabalho()])["plano"]
            self.ids += plano
            self.j.acao("daylight.selection.interior-analysis.add", objects=plano)
            self.j.acao("daylight.selection.context.add", objects=envoltoria + ids["entorno"] + contexto)
            pares = [("daylight.scope", 1), ("daylight.interior.metric", 2),
                     ("daylight.advanced.resolution", casos.GRADE_INTERNA),
                     ("daylight.slider.interior-samples", 16384), ("daylight.settings.bounces", 12)]
            if p["ceu"] == "cie":   # o mesmo céu do DF, 10 klx na horizontal, sem sol
                pares += [("daylight.settings.illuminance-sky", 16), ("daylight.settings.illuminance-brightness", 0),
                          ("daylight.settings.illuminance-diffuse", casos.E_HORIZ_CIE),
                          ("daylight.settings.illuminance-direct-sun", False)]
            else:                   # a hora do EPW (Perez + sol), sol no meio da hora
                mes, dia, hora = p["data"]
                pares += [("daylight.settings.illuminance-sky", 0), ("daylight.settings.illuminance-sun", 0),
                          ("daylight.settings.illuminance-month", mes), ("daylight.settings.illuminance-day", dia),
                          ("daylight.settings.illuminance-hour", hora)]
            opcoes = self.j.ajustar(pares)
            opcoes.update(self.j.ler(["daylight.advanced.ground-reflectance"]))
            return "daylight", "interior_illuminance", opcoes   # sem kind o Jifto roda o padrão (vsc)
        if tipo in ("sol_dia", "sol_periodo", "energia", "plantio"):
            # plantio: só chão e cobertura (como o campo do Arara); as fachadas fazem sombra
            analise = ids["cobertura"] + ids["entorno"] + ([] if tipo == "plantio" else ids["fachada"])
            sombra = contexto + (ids["fachada"] if tipo == "plantio" else [])
            self.j.acao("sunlight.geometry.analysis-meshes.add", objects=analise)
            if sombra:
                self.j.acao("sunlight.geometry.context-meshes.add", objects=sombra)
            pares = [("sunlight.mode.shadow-study", False), ("sunlight.mode.analysis", True),
                     ("sunlight.mode.day-season", tipo in ("sol_periodo", "energia")),
                     ("sunlight.mode.energy", tipo == "energia"), ("sunlight.settings.planting-mode", tipo == "plantio"),
                     ("sunlight.datetime.hours", 0), ("sunlight.settings.end-hour", 23),
                     ("sunlight.appearance.sky-condition", 0),   # Sunny: horas geométricas / céu limpo
                     ("sunlight.advanced.resolution", casos.GRADE_EXTERNA),
                     ("sunlight.advanced.temporal-resolution", 60), ("sunlight.advanced.sides", False)]
            if tipo in ("sol_dia", "plantio"):
                pares += [("sunlight.datetime.month", p["data"][0]), ("sunlight.datetime.day", p["data"][1])]
                kind = "planting" if tipo == "plantio" else "sun_hours"
            else:
                (m0, d0), (m1, d1) = ((int(x) for x in t.split("-")) for t in p.get("periodo", ("01-01", "12-31")))
                pares += [("sunlight.datetime.start-month", m0), ("sunlight.datetime.start-day", d0),
                          ("sunlight.datetime.end-month", m1), ("sunlight.datetime.end-day", d1)]
                kind = "season_energy" if tipo == "energia" else "season"
            opcoes = self.j.ajustar(pares)
            return "sunlight", kind, opcoes
        if tipo == "conforto_vento":
            # conforto pela rosa do EPW (várias direções), o mesmo domínio do microclima; norma 1 = LDDC, 2 = NEN 8100
            self._dominio(*DOMINIO_UTCI)
            pares = [("wind.toggle.direction-comfort", True), ("wind.toggle.comfort-standard", p["norma"]),
                     ("wind.toggle.comfort-period", False), ("wind.slider.smoothing", SUAVIZACAO_VENTO)]
            if p["norma"] == 2:
                pares.append(("wind.toggle.nen-safety", False))
            opcoes = self.j.ajustar(pares)
            opcoes.update(self.j.ler(["wind.slider.resolution", "wind.state.domain"]))
            return "wind", "comfort", opcoes
        if tipo == "vista_alvo":
            # linha de visada: o chão é a análise; sala, bloco e janela fazem sombra; o alvo é uma caixa de 1 m
            x, y, z = p["alvo"]
            alvo = self.m.caixa(x - 0.5, y - 0.5, z - 0.5, x + 0.5, y + 0.5, z + 0.5, "arara_alvo")
            self.ids.append(alvo)
            self.j.acao("views.selection.analysis.add", objects=ids["entorno"])
            self.j.acao("views.selection.context.add", objects=envoltoria + contexto)
            self.j.acao("views.selection.focus.add", objects=[alvo])
            opcoes = {}
            try:
                opcoes = self.j.ler(["views.Mode", "views.Distance", "views.Resolution"])
            except ErroJifto:
                pass
            return "views", "line_of_sight", opcoes
        if tipo == "utci":
            self._dominio(*DOMINIO_UTCI)
            mes, dia, hora = p.get("data") or (UTCI_DATA["mes"], UTCI_DATA["dia"], UTCI_DATA["hora"])
            pares = [("microclimate.settings.design-year", UTCI_ANO), ("microclimate.dropdown.sky", 3),
                     ("microclimate.temperature.view", bool(p.get("superficie")))]   # superfície × UTCI
            if not p.get("quente"):
                pares += [("microclimate.slider.month", mes), ("microclimate.slider.day", dia),
                          ("microclimate.slider.hour", hora)]
            self.j.ajustar(pares)
            opcoes = self.j.ajustar(pares)   # 2ª vez: a 1ª pode cair antes de o microclima ligar (o céu voltava a Sunny)
            if p.get("quente"):   # a hora do maior UTCI do ano, escolhida pelo Jifto; a data é lida de volta abaixo
                self.j.acao("microclimate.button-row.date.hottest")
            opcoes.update(self.j.ler(["microclimate.slider.month", "microclimate.slider.day",
                                      "microclimate.slider.hour"]))
            # o vento do microclima é o slider do vento (padrão 5 m/s), não o do EPW: põe o da hora, como o Arara
            v, dire = casos.vento_epw(*(int(float(opcoes["microclimate.slider." + k])) for k in ("month", "day", "hour")))
            opcoes["_vento_epw"] = [v, dire]
            opcoes.update(self.j.ajustar([("wind.slider.velocity", max(v, 0.5)), ("wind.slider.direction", dire)]))
            try:
                self.j.acao("microclimate.slider.resolution", value=1.0)
            except ErroJifto as e:
                escrever("  (resolução do microclima: %s)" % e)
            opcoes.update(self.j.ler(["microclimate.slider.air-temp", "microclimate.slider.humidity",
                                      "microclimate.slider.dni", "microclimate.slider.dhi", "wind.slider.velocity",
                                      "wind.slider.direction", "wind.slider.resolution", "wind.state.domain"]))
            # a vista de temperatura não troca o job: a superfície é um kind próprio (Jifto 1.6.5)
            return "microclimate", ("surface_temperature" if p.get("superficie") else "utci"), opcoes
        raise ValueError("tipo desconhecido: %s" % tipo)


# ------------------------------------------------------------------ início
def iniciar(lista=None, pasta=None, intervalo=INTERVALO):
    """Começa a rodada em segundo plano (timer da interface). Devolve a Rodada.

    lista: parte de CASOS (padrão: todos). pasta: uma rodada anterior para refazer casos nela.
    """
    import Rhino
    import scriptcontext as sc
    import Eto.Forms

    anterior = sc.sticky.get("arara_jifto")
    if anterior is not None:
        anterior["timer"].Stop()
        sc.sticky.pop("arara_jifto", None)
        escrever("rodada anterior parada")
        return None
    ocupada = gpu_ocupada()
    if ocupada and not IGNORAR_GPU_OCUPADA:
        escrever("A GPU está sendo usada por outro programa; os tempos sairiam errados. Pare-o ou ponha "
                 "IGNORAR_GPU_OCUPADA = True: " + "; ".join(ocupada))
        return None
    doc = Rhino.RhinoDoc.ActiveDoc
    es = Rhino.DocObjects.ObjectEnumeratorSettings()
    es.HiddenObjects = True
    es.LockedObjects = True
    if list(doc.Objects.GetObjectList(es)):   # (Objects.Count conta também objetos internos do Jifto)
        escrever("Abra um arquivo NOVO e vazio no Rhino: este script cria e apaga geometria.")
        return None
    if doc.ModelUnitSystem != Rhino.UnitSystem.Meters:
        doc.AdjustModelUnitSystem(Rhino.UnitSystem.Meters, False)   # arquivo vazio: só muda a unidade
    info = None
    if pasta and os.path.isfile(os.path.join(pasta, "execucao.json")):
        with open(os.path.join(pasta, "execucao.json"), encoding="utf-8") as f:
            info = json.load(f)
    pasta = pasta or os.path.join(casos.RAIZ, "resultados", "jifto", datetime.datetime.now().strftime("%Y%m%d-%H%M"))
    os.makedirs(pasta, exist_ok=True)
    rodada = Rodada(doc, pasta, lista or CASOS, info)
    escrever("Jifto %s; %d casos; resultados em %s" % (rodada.info["versao_jifto"], len(rodada.fila), pasta))
    timer = Eto.Forms.UITimer()
    timer.Interval = intervalo
    ocupado = [False]

    def tique(_s, _e):
        if ocupado[0]:
            return
        ocupado[0] = True
        try:
            if not rodada.passo():
                timer.Stop()
                sc.sticky.pop("arara_jifto", None)
        finally:
            ocupado[0] = False

    timer.Elapsed += tique
    sc.sticky["arara_jifto"] = {"timer": timer, "rodada": rodada}
    timer.Start()
    return rodada


if __name__ == "__main__":
    if REFAZER and not SO_CASOS_AIJ:
        iniciar([c for c in CASOS if c[0] in REFAZER], os.path.join(casos.RAIZ, "resultados", "jifto", REFAZER_PASTA))
    else:
        iniciar(pasta=PASTA_RODADA)
