"""Roda os casos da comparação no Jifto, sozinho, pela API de scripts do próprio Jifto (1.5+).

Rodar DENTRO do Rhino 8 (Python 3), num arquivo NOVO e VAZIO, com o painel do Jifto aberto e a
sessão do Jifto ativa:
    _-ScriptEditor _Run "C:\\Users\\PC\\Documents\\arara_framework\\scripts\\jifto\\rodar_jifto.py"
(ou abra no Script Editor e aperte Run). O Rhino fica ocupado até o fim (de 30 min a algumas horas,
conforme os casos escolhidos em CASOS abaixo).

O que faz, para cada caso: cria a geometria de `casos.py` (a mesma que o `rodar_arara.py` usa),
diz ao Jifto o que analisar, ajusta as opções, roda, cronometra e salva em
resultados/jifto/<data-hora>/:
  - <caso>_pontos.csv: todos os pontos da análise (x, y, z em metros e o valor)
  - <caso>_resumo.json: legenda, estatísticas, resumo, tempo, opções usadas
  - <caso>.png: imagem em planta com a legenda do Jifto
  - registro.jsonl: cada chamada à API e a resposta (para achar erro)

A API (jifto_status, jifto_geometry, jifto_analysis, jifto_settings, jifto_run, jifto_job,
jifto_results, jifto_capture) é a que o Jifto documenta para scripts e agentes (jifto_help).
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
# Comente as linhas que não quiser. Tempos aproximados ainda não medidos: veja o resumo depois.
CASOS = [
    ("aij_r1.0_uniforme", "aij", {"resolucao": 1.0, "grade": "uniform"}),
    ("aij_r0.625_uniforme", "aij", {"resolucao": 0.625, "grade": "uniform"}),
    ("aij_r0.625_adaptativa", "aij", {"resolucao": 0.625, "grade": "adaptive"}),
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
VENTO_ENTRADA = 5.0          # m/s (o resultado é normalizado; o valor só muda a escala)
ESPERA_MAX = 4 * 3600        # s por caso
UTCI_HORA = {"microclimate.UtciMonth": 1, "microclimate.UtciDay": 15, "microclimate.UtciHour": 15}
IGNORAR_GPU_OCUPADA = False  # True roda mesmo com outro programa na GPU (o tempo fica errado)


# ------------------------------------------------------------------ API do Jifto
def _carregar_jifto():
    import clr
    try:
        clr.AddReference("jifto")
    except Exception:
        import System
        achados = [a for a in System.AppDomain.CurrentDomain.GetAssemblies() if a.GetName().Name == "jifto"]
        if not achados:
            raise RuntimeError("O Jifto não está carregado neste Rhino (ou é anterior à 1.5). "
                               "Abra o painel com jiftoTogglePanel e rode de novo.")
        clr.AddReference(achados[0].Location)
    from jifto.Agents import JiftoAgentApi
    return JiftoAgentApi


class Jifto:
    def __init__(self, pasta):
        self.api = _carregar_jifto()
        self.registro = open(os.path.join(pasta, "registro.jsonl"), "a", encoding="utf-8")

    def __call__(self, ferramenta, **args):
        t0 = time.time()
        resposta = json.loads(self.api.Call(ferramenta, json.dumps(args)))
        self.registro.write(json.dumps({"t": round(time.time() - t0, 3), "ferramenta": ferramenta,
                                        "args": args, "resposta": resposta}, ensure_ascii=False) + "\n")
        self.registro.flush()
        if resposta.get("ok") is False:
            raise RuntimeError("%s: %s %s" % (ferramenta, resposta.get("error"), resposta.get("fix", "")))
        return resposta


# ------------------------------------------------------------------ utilidades
def gpu_ocupada():
    """Processos (fora o Rhino) usando a GPU, pelo nvidia-smi; [] se não der para saber."""
    try:
        saida = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
                                "--format=csv,noheader"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return []
    return [l.strip() for l in saida.splitlines() if l.strip() and "rhino" not in l.lower()]


def achar_csv(resposta):
    """Caminho do arquivo de pontos na resposta de jifto_results (procura em qualquer campo)."""
    if isinstance(resposta, dict):
        for v in resposta.values():
            c = achar_csv(v)
            if c:
                return c
    elif isinstance(resposta, list):
        for v in resposta:
            c = achar_csv(v)
            if c:
                return c
    elif isinstance(resposta, str) and resposta.lower().endswith((".csv", ".json")) and os.path.isfile(resposta):
        return resposta
    return None


def converter_csv(origem, destino, m_por_unidade):
    """Copia o CSV de pontos do Jifto passando x, y, z para metros (o resto igual)."""
    import csv
    with open(origem, newline="", encoding="utf-8-sig") as a, open(destino, "w", newline="", encoding="utf-8") as b:
        leitor, escritor = csv.reader(a), csv.writer(b)
        cab = next(leitor)
        escritor.writerow(cab)
        idx = [i for i, n in enumerate(cab) if n.strip().lower() in ("x", "y", "z")]
        for linha in leitor:
            for i in idx:
                try:
                    linha[i] = repr(float(linha[i]) * m_por_unidade)
                except ValueError:
                    pass
            escritor.writerow(linha)


class Execucao:
    def __init__(self, pasta):
        self.pasta = pasta
        self.j = Jifto(pasta)
        st = self.j("jifto_status")
        if not st.get("ready", False):
            raise RuntimeError("O Jifto não está pronto: %s" % json.dumps(st.get("not_ready", st), ensure_ascii=False))
        doc = st["document"]
        if doc.get("objects", 0):
            raise RuntimeError("Abra um arquivo NOVO e vazio no Rhino: este script cria e apaga geometria.")
        self.mpu = float(doc["metres_per_unit"])   # metros por unidade do modelo
        self.k = 1.0 / self.mpu                    # unidades do modelo por metro
        self.status_inicial = st

    def u(self, xyz):
        return [c * self.k for c in xyz]

    def criar(self, malhas, camada):
        """Cria as malhas (metros) como objetos do Rhino; {rotulo: [ids]}."""
        itens = []
        for i, (v, f, rot) in enumerate(malhas):
            itens.append({"kind": "mesh", "vertices": [self.u(p) for p in v], "faces": f,
                          "name": "%s_%d" % (rot, i), "layer": "arara_jifto::%s::%s" % (camada, rot)})
        criados = self.j("jifto_geometry", action="add", items=itens)["created"]
        ids = {}
        for item, c in zip(itens, criados):
            ids.setdefault(item["name"].rsplit("_", 1)[0], []).append(c["id"])
        return ids

    def apagar(self, ids):
        todos = [i for lista in ids.values() for i in lista]
        for modulo in ("sunlight", "daylight", "wind", "microclimate"):
            try:
                self.j("jifto_analysis", module=modulo, clear="both")
            except RuntimeError:
                pass
        if todos:
            self.j("jifto_geometry", action="delete", ids=todos)

    def ajustar(self, opcoes):
        """Muda as opções e devolve como ficaram (o Jifto valida e lê de volta)."""
        return self.j("jifto_settings", set=opcoes)

    def rodar(self, nome, modulo, tipo, opcoes_usadas):
        t0 = time.time()
        r = self.j("jifto_run", module=modulo, kind=tipo, wait_seconds=600)
        job = r.get("job_id") or (r.get("job") or {}).get("job_id")
        estado = r
        while _estado(estado) not in ("done", "failed", "cancelled"):
            if time.time() - t0 > ESPERA_MAX:
                self.j("jifto_job", job_id=job, cancel=True)
                raise RuntimeError("passou de %d s; cancelado" % ESPERA_MAX)
            estado = self.j("jifto_job", job_id=job, wait_seconds=600)
        parede = time.time() - t0
        st = _estado(estado)
        if st != "done":
            raise RuntimeError("o job terminou como %s: %s" % (st, json.dumps(estado, ensure_ascii=False)[:500]))
        res = self.j("jifto_results", module=modulo, points=True)
        csv = achar_csv(res)
        if csv:
            converter_csv(csv, os.path.join(self.pasta, nome + "_pontos.csv"), self.mpu)
        try:
            img = self.j("jifto_capture", view="top", overlay=True)
            png = achar_png(img)
            if png:
                shutil.copy(png, os.path.join(self.pasta, nome + ".png"))
        except RuntimeError as e:
            print("  (sem imagem: %s)" % e)
        resumo = {"caso": nome, "modulo": modulo, "tipo": tipo, "tempo_parede_s": round(parede, 2),
                  "job": estado, "resultados": res, "opcoes": opcoes_usadas,
                  "metros_por_unidade": self.mpu, "pontos_csv": bool(csv)}
        with open(os.path.join(self.pasta, nome + "_resumo.json"), "w", encoding="utf-8") as arq:
            json.dump(resumo, arq, ensure_ascii=False, indent=1)
        print("  %s: %.1f s, pontos %s" % (nome, parede, "ok" if csv else "NÃO salvos"))
        return resumo

    # -------------------------------------------------------------- casos
    def caso_aij(self, nome, p):
        ids = self.criar(casos.predio_aij(), "aij")
        try:
            d = casos.DOMINIO_AIJ
            self.j("jifto_analysis", module="wind", context=ids["contexto"],
                   domain={"center": self.u(d["centro"]), "radius": d["raio"] * self.k,
                           "height": d["altura"] * self.k})
            usadas = self.ajustar({"wind.Mode": "velocity", "wind.Display": "velocity",
                                   "wind.AnalysisMeshRotation": casos.DIRECAO_VENTO,
                                   "wind.InletVelocity": VENTO_ENTRADA, "wind.Resolution": p["resolucao"],
                                   "wind.Grid": p["grade"]})
            return self.rodar(nome, "wind", "velocity", usadas)
        finally:
            self.apagar(ids)

    def caso_sala(self, nome, variante, p):
        malhas = casos.sala(casos.CASOS_SALA[variante])
        sem_vidro = [m for m in malhas if m[2] != "vidro"]   # no Jifto a janela fica como vão aberto
        ids = self.criar(sem_vidro, variante)
        tipo = p["tipo"]
        try:
            contexto = ids.get("contexto", [])
            envoltoria = ids["fachada"] + ids["piso"] + ids["cobertura"]
            if tipo in ("horas_sol", "radiacao"):
                self.j("jifto_analysis", module="sunlight",
                       analysis=ids["fachada"] + ids["cobertura"] + ids["entorno"], context=contexto)
                ajustes = {"sunlight.Period": "season", "sunlight.SeasonStartMonth": 1, "sunlight.SeasonStartDay": 1,
                           "sunlight.EndMonth": 12, "sunlight.EndDay": 31, "sunlight.Resolution": casos.GRADE_EXTERNA,
                           "sunlight.TemporalResolution": 60,
                           # horas de sol geométricas (como o Arara) × radiação com o clima do lugar
                           "sunlight.Sky": "sunny" if tipo == "horas_sol" else "historical"}
                usadas = self.ajustar(ajustes)
                return self.rodar(nome, "sunlight", "season" if tipo == "horas_sol" else "season_energy", usadas)
            if tipo in ("df", "da"):
                plano = self.criar([casos.plano_trabalho()], variante)["plano"]
                ids["plano"] = plano
                self.j("jifto_analysis", module="daylight", analysis=plano,
                       context=envoltoria + ids["entorno"] + contexto)
                ajustes = {"daylight.Metric": "df" if tipo == "df" else "sda",
                           "daylight.Resolution": casos.GRADE_INTERNA}
                if tipo == "da":   # os mesmos do Arara: DA300, horas ocupadas 8–18 h
                    ajustes.update({"daylight.SdaTargetIlluminance": 300, "daylight.SdaTargetTime": 50,
                                    "daylight.SdaStartHour": 8, "daylight.SdaEndHour": 18})
                antes = self.j("jifto_settings", get=["daylight.Bounces", "daylight.InteriorSamples"])["settings"]
                amostras = antes.get("daylight.InteriorSamples", {})
                if "max" in amostras:
                    ajustes["daylight.InteriorSamples"] = amostras["max"]   # Final (16 384 amostras/ponto)
                reflexoes_padrao = antes.get("daylight.Bounces", {}).get("value")
                if "reflexoes" in p:
                    ajustes["daylight.Bounces"] = p["reflexoes"]
                usadas = self.ajustar(ajustes)
                try:
                    return self.rodar(nome, "daylight", tipo if tipo == "df" else "sda", usadas)
                finally:
                    if "reflexoes" in p and reflexoes_padrao is not None:
                        self.ajustar({"daylight.Bounces": reflexoes_padrao})
            if tipo == "utci":
                self.j("jifto_analysis", module="microclimate", context=envoltoria + contexto,
                       domain={"center": self.u([0.0, 5.0, 0.0]), "radius": 30.0 * self.k, "height": 30.0 * self.k})
                ajustes = dict(UTCI_HORA)
                ajustes.update({"microclimate.AnalysisMeshRotation": casos.DIRECAO_VENTO,
                                "microclimate.Resolution": 1.0})
                usadas = self.ajustar(ajustes)
                return self.rodar(nome, "microclimate", "utci", usadas)
            raise ValueError("tipo desconhecido: %s" % tipo)
        finally:
            self.apagar(ids)


def _estado(r):
    """running, done, failed ou cancelled, onde quer que venha na resposta (jifto_run ou jifto_job)."""
    for chave in ("state", "status"):
        v = r.get(chave)
        if isinstance(v, str):
            return v
    for chave in ("job", "result"):
        if isinstance(r.get(chave), dict):
            v = _estado(r[chave])
            if v:
                return v
    return None


def achar_png(resposta):
    if isinstance(resposta, dict):
        for v in resposta.values():
            c = achar_png(v)
            if c:
                return c
    elif isinstance(resposta, list):
        for v in resposta:
            c = achar_png(v)
            if c:
                return c
    elif isinstance(resposta, str) and resposta.lower().endswith(".png") and os.path.isfile(resposta):
        return resposta
    return None


def main():
    ocupada = gpu_ocupada()
    if ocupada and not IGNORAR_GPU_OCUPADA:
        print("A GPU está sendo usada por outro programa; os tempos sairiam errados. Pare-o ou ponha "
              "IGNORAR_GPU_OCUPADA = True:\n  " + "\n  ".join(ocupada))
        return
    pasta = os.path.join(casos.RAIZ, "resultados", "jifto", datetime.datetime.now().strftime("%Y%m%d-%H%M"))
    os.makedirs(pasta, exist_ok=True)
    ex = Execucao(pasta)
    lat, lon, rotulo, epw = casos.local_do_epw()
    sitio = ex.j("jifto_settings", get=["site.location"])["settings"]["site.location"]["value"]
    sem_clima = "no hourly weather" in str(sitio.get("weather", ""))
    if sem_clima and any(c != "aij" for _, c, _ in CASOS):
        # A API não importa clima: isso é um passo do painel (Start). Sem ele o Jifto não tem sol
        # nem céu do lugar, e o sDA e o UTCI não rodam.
        print("Falta o clima no Jifto. No painel do Jifto, aba Start: procure %s, em Climate escolha "
              "Local e o arquivo %s, desligue Terrain, Buildings e Trees, e clique em Import site "
              "context. Depois rode este script de novo (num arquivo vazio)." % (rotulo, epw or "EPW de data/epw"))
        return
    if sem_clima:   # só o AIJ: basta a posição
        ex.j("jifto_settings", set={"site.location": {"latitude": lat, "longitude": lon, "label": rotulo}})
    st = ex.j("jifto_status")
    info = {"inicio": datetime.datetime.now().isoformat(timespec="seconds"), "versao_jifto": st.get("version"),
            "local": st.get("location"), "epw_arara": epw, "metros_por_unidade": ex.mpu, "casos": {}}
    print("Jifto %s, %s; resultados em %s" % (st.get("version"), rotulo, pasta))
    t0 = time.time()
    for nome, caso, p in CASOS:
        print("- %s" % nome)
        try:
            r = ex.caso_aij(nome, p) if caso == "aij" else ex.caso_sala(nome, caso, p)
            info["casos"][nome] = {"ok": True, "tempo_parede_s": r["tempo_parede_s"]}
        except Exception as e:   # um caso que falha não para os outros
            print("  ERRO: %s" % e)
            info["casos"][nome] = {"ok": False, "erro": str(e)}
        with open(os.path.join(pasta, "execucao.json"), "w", encoding="utf-8") as arq:
            json.dump(info, arq, ensure_ascii=False, indent=1)
    info["total_s"] = round(time.time() - t0, 1)
    with open(os.path.join(pasta, "execucao.json"), "w", encoding="utf-8") as arq:
        json.dump(info, arq, ensure_ascii=False, indent=1)
    with open(os.path.join(casos.RAIZ, "resultados", "jifto", "ultimo.txt"), "w", encoding="utf-8") as arq:
        arq.write(pasta)
    print("Fim em %.0f s. Agora rode: .venv\\Scripts\\python.exe scripts\\jifto\\comparar.py" % info["total_s"])


main()
