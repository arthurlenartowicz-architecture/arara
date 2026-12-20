"""Validação final do vento numa GPU alugada (A100/H100/B200, Linux): AIJ caso A em b/32, retomável.

Roda UMA vez, depois que o vento (checkpoint, lei nas fachadas...) estiver no `main`. Ordem das etapas:

  ambiente    GPU, VRAM, RAM, disco, versões; tamanho exato da grade; recursos do código (o que existe)
  testes      pytest rápido do vento (núcleo, checkpoint, túnel, visual); se falhar, para aqui
  velocidade  MLUPS desta GPU (ferramentas/medir_vento_nucleo.py) e estimativa de horas
  calibrar    túnel vazio, ganhos de σv e σw (ou herdados com --herdar-calibracao; com a entrada nova, fixos e sem rodar)
  incidente   correção única do perfil de entrada
  portao      túnel vazio com ganhos e correção: U ±10% (0,125b-3,5b), σu ±30% (≤ 2b), |ρ-1| ≤ 1e-3
  predio      AIJ caso A com o prédio (U/V/W, X_w/b, notas antigo/Gousseau/VDI)
  relatorio   aprovado/reprovado por critério + tabela b/10 → b/16 → b/20 → b/32

Cada etapa longa roda em blocos (ARARA_PRAZO): o script do vento para, grava o checkpoint e sai com o
código 75; este orquestrador relança na hora. Se a máquina cair, rodar de novo com --retomar continua do
último checkpoint. Critérios: docs/decisoes/5-vento-ia.md (fixados antes das rodadas).

Uso: python ferramentas/nuvem/validar_vento_nuvem.py --retomar [--comparar pasta_com_jsons_do_PC]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
SCRIPT_AIJ = RAIZ / "ferramentas" / "validar_vento_nucleo_aij.py"
SCRIPT_MLUPS = RAIZ / "ferramentas" / "medir_vento_nucleo.py"
RES_VENTO = RAIZ / "resultados" / "vento"
B = 10.0                     # largura do prédio do AIJ no motor (m)
PAUSOU = 75                  # tunel_warp.PAUSOU
TESTES_RAPIDOS = ["testes/test_vento_nucleo.py", "testes/test_vento_checkpoint.py",
                  "testes/test_vento_tunel.py", "testes/test_vento_visual.py"]
ETAPAS = ["ambiente", "testes", "velocidade", "calibrar", "incidente", "portao", "predio", "relatorio"]
LIMITE_WARP = 2**31 // 4     # células: o passo (stride) de cada linha do array (27, células) é int32 no Warp

# horas medidas na RTX 5070 em b/20 (2026-12-10, lei nas fachadas, ~1056 MLUPS): 8 passagens ≈ 2,7 h,
# prédio 26 passagens ≈ 8,9 h. Em b/N o custo cresce com (N/20)^4 (células × passos).
H_5070_B20_POR_PASSAGEM = 2.7 / 8
MLUPS_5070_MEDIDOR = 1940    # medir_vento_nucleo.py "túnel, Smagorinsky" na 5070

# ---------- critérios (classe "exigido" reprova; "meta" só informa) ----------
CRITERIOS = [
    # (id, classe, descrição)
    ("testes", "exigido", "testes rápidos do vento passam"),
    ("vram", "exigido", "a grade cabe na VRAM, na RAM e no disco"),
    ("portao_U", "exigido", "túnel vazio: U a ±10% de 0,125b a 3,5b"),
    ("portao_su", "exigido", "túnel vazio: σu a ±30% até 2b"),
    ("portao_rho", "exigido", "túnel vazio: |ρ − 1| ≤ 1e-3"),
    ("predio_estavel", "exigido", "prédio: roda até o fim sem divergir"),
    ("Xw", "exigido", "recolamento X_w/b entre 1,4 e 1,9"),
    ("vdi_U", "exigido", "VDI 3783-9: q_U ≥ 66% (D 0,25, W 0,06)"),
    ("vdi_V", "exigido", "VDI 3783-9: q_V ≥ 66%"),
    ("vdi_W", "exigido", "VDI 3783-9: q_W ≥ 66%"),
    ("meta_qU", "meta", "protocolo antigo: q_U ≥ 85%"),
    ("metades", "meta", "metades da janela concordam (VDI e Gousseau, diferença ≤ 5 pontos)"),
    ("convergencia", "meta", "U (protocolo antigo) não piora em relação à malha mais grossa anterior"),
]


def agora() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Validacao:
    def __init__(self, a: argparse.Namespace):
        self.a = a
        self.pasta = Path(a.saida)
        self.logs = self.pasta / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.arq_estado = self.pasta / "estado.json"
        self.estado = (json.loads(self.arq_estado.read_text(encoding="utf-8"))
                       if a.retomar and self.arq_estado.exists() else {"etapas": {}})
        self.estado.setdefault("config", {"resolucao": a.resolucao, "rotulo": a.rotulo,
                                          "passagens": a.passagens, "semente": a.semente})
        c = self.estado["config"]
        if (c["resolucao"], c["rotulo"]) != (a.resolucao, a.rotulo):
            raise SystemExit(f"estado.json é de outra rodada ({c}); use outra --saida ou tire --retomar")
        self.passo = B / a.resolucao
        self.suf = f"_b{a.resolucao}{a.rotulo}" if a.resolucao != 10 else a.rotulo
        self.script = Path(a.script)
        self.env = {**os.environ, "PYTHONPATH": str(RAIZ / "motor"), "ARARA_MAX_CELULAS": str(10**10),
                    "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}

    # ---------- registro ----------
    def log(self, msg: str):
        linha = f"[{agora()}] {msg}"
        print(linha, flush=True)
        with open(self.logs / "validacao.log", "a", encoding="utf-8") as f:
            f.write(linha + "\n")

    def salvar(self):
        tmp = self.arq_estado.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.estado, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.arq_estado)

    def etapa(self, nome: str) -> dict:
        return self.estado["etapas"].setdefault(nome, {"status": "pendente"})

    # ---------- execução de comandos ----------
    def rodar(self, cmd: list[str], nome: str, env=None, prazo_s: float | None = None) -> int:
        env = dict(env or self.env)
        if prazo_s is not None:
            env["ARARA_PRAZO"] = str(time.time() + prazo_s)
        self.log("$ " + " ".join(cmd))
        with open(self.logs / f"{nome}.log", "a", encoding="utf-8") as f:
            f.write(f"\n===== {agora()} $ {' '.join(cmd)}\n")
            f.flush()
            p = subprocess.Popen(cmd, cwd=RAIZ, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding="utf-8", errors="replace")
            for linha in p.stdout:
                f.write(linha)
                f.flush()
                if self.a.verboso or re.search(r"checkpoint|PAUSOU|DIVERGIU|retomando|Error|passos,", linha):
                    print(f"  {nome} | {linha.rstrip()}", flush=True)
            return p.wait()

    def em_blocos(self, nome: str, args: list[str], gpu: str | None = None) -> int:
        """Roda o script do AIJ em blocos de --bloco-h horas, relançando a cada pausa (código 75)."""
        e = self.etapa(nome)
        env = dict(self.env)
        if gpu is not None:
            env["CUDA_VISIBLE_DEVICES"] = gpu
        cmd = [sys.executable, str(self.script), nome, "--passo", str(self.passo), "--rotulo", self.a.rotulo] + args
        falhas = 0
        while True:
            e["blocos"] = e.get("blocos", 0) + 1
            self.salvar()
            rc = self.rodar(cmd, nome, env, prazo_s=self.a.bloco_h * 3600)
            if rc == PAUSOU:
                continue
            if rc == 0 or nome == "predio" and rc == 1:      # 1 no prédio = divergiu (resultado gravado)
                return rc
            falhas += 1
            self.log(f"{nome}: saiu com o código {rc} (falha {falhas} de {self.a.tentativas})")
            if falhas >= self.a.tentativas:
                return rc
            time.sleep(30)

    # ---------- etapas ----------
    def ambiente(self) -> dict:
        r: dict = {"python": sys.version.split()[0], "inicio": agora()}
        q = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True)
        gpus = [l.split(", ") for l in q.stdout.strip().splitlines() if l.strip()]
        r["gpus"] = [{"nome": g[0], "vram_gib": float(g[1]) / 1024, "driver": g[2]} for g in gpus]
        v = subprocess.run([sys.executable, "-c", "import torch, warp, numpy; print(torch.__version__, "
                            "torch.version.cuda, warp.__version__, numpy.__version__)"],
                           capture_output=True, text=True, env=self.env)
        r["versoes"] = v.stdout.strip() or v.stderr.strip()[-500:]
        r["ram_gib"] = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
        r["disco_livre_gib"] = shutil.disk_usage(RAIZ).free / 2**30
        r["commit"] = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ,
                                     capture_output=True, text=True).stdout.strip() or "(sem git)"
        # recursos do código: o validador só usa o que existe; o que falta vira "pulado" ou aviso
        ajuda = subprocess.run([sys.executable, str(self.script), "--help"], capture_output=True, text=True,
                               env=self.env, cwd=RAIZ).stdout
        fonte = (RAIZ / "motor/arara/modulos/vento/tunel_warp.py")
        fonte = fonte.read_text(encoding="utf-8") if fonte.exists() else ""
        r["recursos"] = {"checkpoint": "Retomada" in fonte or "ARARA_PRAZO" in ajuda,
                         "fachada_padrao": "--sem-fachada" in ajuda, "sgs": "--sgs" in ajuda,
                         "semente": "--semente" in ajuda, "passagens": "--passagens" in ajuda}
        # tamanho exato da grade (monta o túnel com o prédio e sai)
        g = subprocess.run([sys.executable, "-c",
                            "from arara.modulos.vento import tunel_warp as t; "
                            f"u = t.tunel_aij(predio=True, passo={self.passo}); print(u.celulas, *u.forma)"],
                           capture_output=True, text=True, env=self.env, cwd=RAIZ)
        try:
            cel, *forma = map(int, g.stdout.split()[-4:])
        except ValueError:
            cel = int(84e6 * (self.a.resolucao / 20) ** 3)
            forma = None
            r["aviso_grade"] = "não consegui montar o túnel; tamanho estimado de b/20 × (N/20)³: " + g.stderr[-400:]
        r["celulas"], r["forma"] = cel, forma
        lbm = cel * 115 / 2**30                   # ~110 B/célula do núcleo + macros (medido: 10,4 GB em b/20)
        r["vram_precisa_gib"] = lbm * 1.1 + 1.0
        r["ram_precisa_gib"] = lbm * 1.3 + 8.0    # o checkpoint passa as populações pela RAM
        r["disco_precisa_gib"] = lbm * 2.2 + 5.0  # checkpoint + o .tmp da troca atômica
        vram = max((x["vram_gib"] for x in r["gpus"]), default=0.0)
        r["problemas"] = [m for ok, m in [
            (bool(r["gpus"]), "nenhuma GPU NVIDIA visível (nvidia-smi)"),
            (cel < LIMITE_WARP, f"{cel / 1e6:.0f} M células passam do índice de 32 bits do Warp ({LIMITE_WARP / 1e6:.0f} M)"),
            (vram >= r["vram_precisa_gib"], f"VRAM {vram:.0f} GiB < {r['vram_precisa_gib']:.0f} GiB"),
            (r["ram_gib"] >= r["ram_precisa_gib"], f"RAM {r['ram_gib']:.0f} GiB < {r['ram_precisa_gib']:.0f} GiB"),
            (r["disco_livre_gib"] >= r["disco_precisa_gib"],
             f"disco livre {r['disco_livre_gib']:.0f} GiB < {r['disco_precisa_gib']:.0f} GiB"),
            (r["recursos"]["checkpoint"], "o código não tem checkpoint (falta o merge do vento no main)"),
        ] if not ok]
        r["ok"] = not r["problemas"]
        return r

    def testes(self) -> dict:
        arqs = [t for t in TESTES_RAPIDOS if (RAIZ / t).exists()]
        xml = self.pasta / "testes.xml"
        rc = self.rodar([sys.executable, "-m", "pytest", *arqs, "-q", f"--junitxml={xml}"], "testes")
        r = {"arquivos": arqs, "codigo": rc, "ok": rc == 0}
        if xml.exists():
            t = xml.read_text(encoding="utf-8")
            for k in ("tests", "failures", "errors", "skipped"):
                m = re.search(rf'{k}="(\d+)"', t)
                r[k] = int(m.group(1)) if m else None
        return r

    def velocidade(self) -> dict:
        rc = self.rodar([sys.executable, str(SCRIPT_MLUPS)], "velocidade")
        txt = (self.logs / "velocidade.log").read_text(encoding="utf-8")
        m = re.findall(r"túnel, Smagorinsky\s+(\d+) MLUPS", txt)
        mlups = float(m[-1]) if m else float("nan")
        fator = MLUPS_5070_MEDIDOR / mlups if mlups == mlups else 1.0
        esc = (self.a.resolucao / 20) ** 4 * H_5070_B20_POR_PASSAGEM * fator
        vazio = 8 * esc * (2 if self.a.herdar_calibracao else 3)
        r = {"codigo": rc, "mlups_medidor": mlups, "x_5070": 1 / fator, "ok": True,
             "horas_estimadas": {"tuneis_vazios": vazio, "predio": self.a.passagens * esc,
                                 "total": vazio + self.a.passagens * esc}}
        self.log(f"velocidade: {mlups:.0f} MLUPS no medidor ({1 / fator:.1f}× a 5070); estimativa "
                 f"~{r['horas_estimadas']['total']:.0f} h (extrapolada da b/20 na 5070)")
        return r

    def calibrar(self) -> dict:
        destino = RES_VENTO / f"nucleo_aij_vazio_calibrar{self.suf}.json"
        if self.a.herdar_calibracao:
            c = json.loads(Path(self.a.herdar_calibracao).read_text(encoding="utf-8"))
            c["herdado_de"] = str(self.a.herdar_calibracao)
            RES_VENTO.mkdir(parents=True, exist_ok=True)
            destino.write_text(json.dumps(c, indent=1), encoding="utf-8")
            return {"ok": True, "herdado_de": c["herdado_de"], "ganhos": c["ganhos_novos"]}
        rc = self.em_blocos("calibrar", [])
        c = json.loads(destino.read_text(encoding="utf-8")) if rc == 0 and destino.exists() else {}
        return {"ok": rc == 0 and bool(c), "codigo": rc, "ganhos": c.get("ganhos_novos"),
                "razoes": c.get("razoes"), "mlups": c.get("mlups"), "segundos": c.get("segundos")}

    def _vazio(self, nome: str, gpu=None) -> dict:
        rc = self.em_blocos(nome, [], gpu)
        arq = RES_VENTO / f"nucleo_aij_vazio_{nome}{self.suf}.json"
        d = json.loads(arq.read_text(encoding="utf-8")) if rc == 0 and arq.exists() else {}
        chave = "portao" if nome == "portao" else "portao_sem_correcao"
        return {"ok": rc == 0 and bool(d), "codigo": rc, chave: d.get(chave), "razoes": d.get("razoes"),
                "mlups": d.get("mlups"), "segundos": d.get("segundos"), "arquivo": str(arq)}

    def predio(self, gpu=None) -> dict:
        args = ["--passagens", str(self.a.passagens), "--semente", str(self.a.semente)] + self.a.extra.split()
        rc = self.em_blocos("predio", args, gpu)
        arq = RES_VENTO / f"nucleo_aij_predio{self.suf}.json"
        d = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}
        return {"ok": rc in (0, 1) and bool(d), "codigo": rc, "divergiu": d.get("divergiu"),
                "notas": d.get("notas"), "X_w_b": d.get("X_w_b"), "mlups": d.get("mlups"),
                "segundos": d.get("segundos"), "rho": [d.get("rho_min"), d.get("rho_max")], "arquivo": str(arq)}

    # ---------- laço ----------
    def executar(self):
        vigia = VigiaVRAM(self)
        vigia.start()
        try:
            pular = set(self.a.pular)
            for nome in ETAPAS:
                e = self.etapa(nome)
                if e["status"] == "feito" or nome in pular:
                    continue
                if nome == "portao" and self._paralelo():
                    self._portao_e_predio()
                    pular.add("predio")              # já rodou junto (feito ou falhou)
                    continue
                self._uma(nome)
                if nome in ("ambiente", "testes", "calibrar", "incidente") and not e.get("ok") \
                        and not self.a.forcar:
                    self.log(f"PAROU: a etapa {nome} falhou (veja {self.logs}); --forcar ignora")
                    break
        finally:
            vigia.parar()
            self.etapa("relatorio")
            r = relatorio(self.estado, self.pasta, self.suf, self.a.comparar)
            self.log(f"relatório: {self.pasta / 'relatorio.html'} — {r['veredito']}")

    def _uma(self, nome: str, gpu=None):
        e = self.etapa(nome)
        e.update(status="rodando", inicio=agora())
        self.salvar()
        self.log(f"== {nome}")
        t0 = time.time()
        if nome == "relatorio":
            r = {"ok": True}
        elif nome in ("incidente", "portao"):
            r = self._vazio(nome, gpu)
        elif nome == "predio":
            r = self.predio(gpu)
        else:
            r = getattr(self, nome)()
        e.update(r)
        e.update(status="feito" if r.get("ok") else "falhou", fim=agora(),
                 horas=e.get("horas", 0.0) + (time.time() - t0) / 3600,
                 vram_pico_gib=vigia_pico(self, nome))
        self.salvar()
        self.log(f"   {nome}: {e['status']} ({e['horas']:.2f} h)")

    def _paralelo(self) -> bool:
        gpus = self.estado["etapas"].get("ambiente", {}).get("gpus", [])
        return len(gpus) >= 2 and not self.a.uma_gpu

    def _portao_e_predio(self):
        """Com 2 GPUs, portão e prédio rodam juntos (os dois só dependem da calibração e da correção)."""
        ths = [threading.Thread(target=self._uma, args=(n, g)) for n, g in (("portao", "0"), ("predio", "1"))
               if self.etapa(n)["status"] != "feito"]
        for t in ths:
            t.start()
        for t in ths:
            t.join()


class VigiaVRAM(threading.Thread):
    """Amostra a VRAM usada (nvidia-smi) a cada 30 s; guarda o pico por etapa."""

    def __init__(self, v: Validacao):
        super().__init__(daemon=True)
        self.v, self._fim = v, threading.Event()
        v.picos = {}

    def run(self):
        while not self._fim.wait(30):
            try:
                q = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                   capture_output=True, text=True, timeout=20)
                usado = max(float(x) for x in q.stdout.split()) / 1024
            except Exception:
                continue
            for n, e in list(self.v.estado["etapas"].items()):
                if e.get("status") == "rodando":
                    self.v.picos[n] = max(self.v.picos.get(n, 0.0), usado)

    def parar(self):
        self._fim.set()


def vigia_pico(v: Validacao, nome: str):
    p = getattr(v, "picos", {}).get(nome)
    return None if p is None else round(p, 1)


# ---------- relatório ----------
def _q(x):
    return "—" if x is None else round(100 * x)


def linha_predio(d: dict, rotulo: str) -> dict:
    n = (d.get("notas") or {}).get("total") or {}
    a, g, v = n.get("antigo", {}), n.get("gousseau", {}), n.get("vdi", {})
    xw = (d.get("X_w_b") or {}).get("total")
    return {"rodada": rotulo, "antigo U/V/W": "/".join(str(_q(a.get(c))) for c in "UVW"),
            "U_0125": _q(a.get("U_0125")), "U_esteira": _q(a.get("U_esteira")),
            "Gousseau U/V/W": "/".join(str(_q(g.get(c))) for c in "UVW"),
            "VDI U/V/W": "/".join(str(_q(v.get(c))) for c in "UVW"),
            "X_w/b": None if xw is None or xw != xw else round(xw, 2), "_qU": a.get("U")}


def resolucao_de(nome: str) -> int:
    m = re.search(r"_b(\d+)", nome)
    return int(m.group(1)) if m else 10


def avaliar(estado: dict, comparacao: list[tuple[int, str, dict]]) -> list[dict]:
    """Um item por critério: status aprovado | reprovado | pulado, com o valor medido."""
    E = estado["etapas"]
    amb, tes = E.get("ambiente", {}), E.get("testes", {})
    port = (E.get("portao") or {}).get("portao") or {}
    pr = E.get("predio") or {}
    notas = pr.get("notas") or {}
    tot = notas.get("total") or {}
    xw = (pr.get("X_w_b") or {}).get("total")
    res = {}

    def por(i, ok, valor):
        res[i] = (None if ok is None else bool(ok), valor)

    por("testes", tes.get("ok"),
        f"{tes.get('tests')} testes, {tes.get('failures')} falhas, {tes.get('errors')} erros" if "codigo" in tes else None)
    por("vram", amb.get("ok"), "; ".join(amb.get("problemas", [])) or
        (f"{amb['celulas'] / 1e6:.0f} M células, precisa ~{amb['vram_precisa_gib']:.0f} GiB" if "celulas" in amb else None))
    por("portao_U", port.get("U_passa"), _pct(port.get("U_desvio_max")))
    por("portao_su", port.get("su_passa"), _pct(port.get("su_desvio_max")))
    por("portao_rho", port.get("rho_passa"), None if port.get("rho_desvio_max") is None
        else f"{port['rho_desvio_max']:.2e}")
    por("predio_estavel", None if not pr or pr.get("status") in (None, "pendente", "rodando") else
        (pr.get("ok") and not pr.get("divergiu")), pr.get("divergiu") or (f"{pr.get('mlups', 0) or 0:.0f} MLUPS" if pr.get("ok") else None))
    por("Xw", None if xw is None else (xw == xw and 1.4 <= xw <= 1.9), None if xw is None else f"{xw:.2f}")
    for c in "UVW":
        q = (tot.get("vdi") or {}).get(c)
        por(f"vdi_{c}", None if q is None else q >= 0.66, None if q is None else f"{100 * q:.0f}%")
    qu = (tot.get("antigo") or {}).get("U")
    por("meta_qU", None if qu is None else qu >= 0.85, None if qu is None else f"{100 * qu:.0f}%")
    m1, m2 = notas.get("metade1"), notas.get("metade2")
    if m1 and m2:
        difs = {f"{p} {c}": abs(m1[p][c] - m2[p][c]) for p in ("vdi", "gousseau") for c in "UVW"}
        pior = max(difs, key=difs.get)
        por("metades", difs[pior] <= 0.05, f"maior diferença {100 * difs[pior]:.0f} pontos ({pior})")
    else:
        por("metades", None, None)
    ant = [(r, l) for r, l, d in comparacao if r < estado["config"]["resolucao"] and l.get("_qU") is not None]
    if qu is not None and ant:
        r0, l0 = max(ant, key=lambda t: t[0])
        por("convergencia", qu >= l0["_qU"] - 0.01, f"q_U {100 * qu:.0f}% contra {100 * l0['_qU']:.0f}% em b/{r0}")
    else:
        por("convergencia", None, "sem rodada mais grossa para comparar (--comparar)")
    return [{"id": i, "classe": c, "criterio": t,
             "status": {True: "aprovado", False: "reprovado", None: "pulado"}[res[i][0]], "valor": res[i][1]}
            for i, c, t in CRITERIOS]


def _pct(x):
    return None if x is None else f"{100 * x:.1f}%"


def relatorio(estado: dict, pasta: Path, suf: str, comparar: str | None) -> dict:
    pasta = Path(pasta)
    res = estado["config"]["resolucao"]
    comp = []
    if comparar:
        for arq in sorted(Path(comparar).glob("nucleo_aij_predio*.json")):
            try:
                d = json.loads(arq.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if "notas" in d and arq.stem != f"nucleo_aij_predio{suf}":
                comp.append((resolucao_de(arq.stem), linha_predio(d, f"b/{resolucao_de(arq.stem)} {arq.stem}"), d))
    pr = estado["etapas"].get("predio") or {}
    if pr.get("notas"):
        comp.append((res, linha_predio(pr, f"b/{res} esta rodada"), pr))
    comp.sort(key=lambda t: t[0])
    itens = avaliar(estado, [(r, l, d) for r, l, d in comp if "esta rodada" not in l["rodada"]])
    exig = [i for i in itens if i["classe"] == "exigido"]
    if any(i["status"] == "reprovado" for i in exig):
        veredito = "REPROVADO"
    elif any(i["status"] == "pulado" for i in exig):
        veredito = "INCOMPLETO"
    else:
        veredito = "APROVADO"
    resumo = {"veredito": veredito, "gerado": agora(), "config": estado["config"], "criterios": itens,
              "malhas": [{k: v for k, v in l.items() if not k.startswith("_")} for _, l, _ in comp],
              "etapas": {n: {k: e.get(k) for k in ("status", "horas", "blocos", "vram_pico_gib", "mlups")}
                         for n, e in estado["etapas"].items()},
              "ambiente": {k: (estado["etapas"].get("ambiente") or {}).get(k) for k in
                           ("gpus", "versoes", "commit", "celulas", "forma", "recursos", "problemas")}}
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "resumo.json").write_text(json.dumps(resumo, indent=1, ensure_ascii=False), encoding="utf-8")
    md = _markdown(resumo)
    (pasta / "relatorio.md").write_text(md, encoding="utf-8")
    (pasta / "relatorio.html").write_text(_html(resumo), encoding="utf-8")
    return resumo


def _tabela(linhas: list[dict]) -> list[list[str]]:
    if not linhas:
        return []
    cab = [k for k in linhas[0] if not k.startswith("_")]
    return [cab] + [["—" if l.get(k) is None else str(l.get(k)) for k in cab] for l in linhas]


def _markdown(r: dict) -> str:
    c = r["config"]
    out = [f"# Validação do vento na nuvem: **{r['veredito']}**", "",
           f"AIJ caso A em b/{c['resolucao']}, {c['passagens']} passagens, semente {c['semente']}. "
           f"Gerado em {r['gerado']}. Commit {r['ambiente'].get('commit')}.", "",
           "Exigido reprova a validação; meta só informa.", "", "| critério | classe | status | medido |",
           "|---|---|---|---|"]
    out += [f"| {i['criterio']} | {i['classe']} | {i['status']} | {i['valor'] or '—'} |" for i in r["criterios"]]
    t = _tabela(r["malhas"])
    if t:
        out += ["", "## Malhas (notas em %, total da janela)", "", "| " + " | ".join(t[0]) + " |",
                "|" + "---|" * len(t[0])] + ["| " + " | ".join(l) + " |" for l in t[1:]]
    out += ["", "## Etapas", "", "| etapa | status | horas | blocos | VRAM pico (GiB) | MLUPS |", "|---|---|---|---|---|---|"]
    for n, e in r["etapas"].items():
        h = e.get("horas")
        out.append(f"| {n} | {e.get('status')} | {'—' if h is None else f'{h:.2f}'} | {e.get('blocos') or '—'} | "
                   f"{e.get('vram_pico_gib') or '—'} | {'—' if not e.get('mlups') else round(e['mlups'])} |")
    a = r["ambiente"]
    out += ["", "## Ambiente", "", f"- GPUs: {a.get('gpus')}", f"- versões (torch, CUDA, warp, numpy): {a.get('versoes')}",
            f"- grade: {a.get('forma')} = {(a.get('celulas') or 0) / 1e6:.0f} M células", f"- recursos: {a.get('recursos')}"]
    if a.get("problemas"):
        out.append(f"- problemas: {a['problemas']}")
    return "\n".join(out) + "\n"


def _html(r: dict) -> str:
    cor = {"aprovado": "#2e7d32", "reprovado": "#c62828", "pulado": "#888"}
    e = html.escape
    linhas = "".join(f"<tr><td>{e(i['criterio'])}</td><td>{i['classe']}</td>"
                     f"<td style='color:{cor[i['status']]};font-weight:600'>{i['status']}</td>"
                     f"<td>{e(str(i['valor'] or '—'))}</td></tr>" for i in r["criterios"])
    t = _tabela(r["malhas"])
    malhas = ("<h2>Malhas (notas em %)</h2><table><tr>" + "".join(f"<th>{e(h)}</th>" for h in t[0]) + "</tr>" +
              "".join("<tr>" + "".join(f"<td>{e(x)}</td>" for x in l) + "</tr>" for l in t[1:]) + "</table>") if t else ""
    v = {"APROVADO": "#2e7d32", "REPROVADO": "#c62828"}.get(r["veredito"], "#888")
    c = r["config"]
    return (f"<!DOCTYPE html><html lang='pt-BR'><meta charset='utf-8'><title>Validação do vento</title>"
            "<style>body{font-family:system-ui,sans-serif;background:#2b2b2b;color:#eee;max-width:1000px;margin:2em auto}"
            "table{border-collapse:collapse;width:100%;margin:1em 0}td,th{border-bottom:1px solid #555;padding:.4em;"
            "text-align:left}h1 span{padding:.1em .4em;border-radius:4px}</style>"
            f"<h1>Validação do vento: <span style='background:{v}'>{r['veredito']}</span></h1>"
            f"<p>AIJ caso A em b/{c['resolucao']}, {c['passagens']} passagens, semente {c['semente']}. "
            f"Gerado em {e(r['gerado'])}. Exigido reprova; meta só informa.</p>"
            f"<table><tr><th>critério</th><th>classe</th><th>status</th><th>medido</th></tr>{linhas}</table>"
            f"{malhas}<pre>{e(json.dumps(r['ambiente'], indent=1, ensure_ascii=False))}</pre></html>")


def argumentos() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--resolucao", type=int, default=32, help="N de b/N (padrão 32 = passo 0,3125 m)")
    ap.add_argument("--passagens", type=float, default=26.0, help="prédio: passagens (2 de transiente + média)")
    ap.add_argument("--semente", type=int, default=0)
    ap.add_argument("--rotulo", default="_nuvem", help="sufixo dos arquivos em resultados/vento")
    ap.add_argument("--saida", default=str(RAIZ / "resultados" / "validacao_nuvem"))
    ap.add_argument("--comparar", default=None, help="pasta com nucleo_aij_predio*.json de outras malhas")
    ap.add_argument("--herdar-calibracao", default=None, help="json de calibração de outra malha (pula calibrar)")
    ap.add_argument("--bloco-h", type=float, default=2.0, help="horas entre checkpoints")
    ap.add_argument("--tentativas", type=int, default=3, help="relançamentos depois de um erro")
    ap.add_argument("--extra", default="", help="argumentos a mais para o prédio (ex.: '--sgs wale')")
    ap.add_argument("--pular", nargs="*", default=[], choices=ETAPAS)
    ap.add_argument("--retomar", action="store_true", help="continua do estado.json da --saida")
    ap.add_argument("--forcar", action="store_true", help="segue mesmo se ambiente/testes falharem")
    ap.add_argument("--uma-gpu", action="store_true", help="não roda portão e prédio em paralelo")
    ap.add_argument("--so-relatorio", action="store_true")
    ap.add_argument("--verboso", action="store_true")
    ap.add_argument("--script", default=str(SCRIPT_AIJ), help=argparse.SUPPRESS)   # testes
    return ap


def principal(argv=None):
    a = argumentos().parse_args(argv)
    v = Validacao(a)
    if a.so_relatorio:
        r = relatorio(v.estado, v.pasta, v.suf, a.comparar)
        print(r["veredito"], v.pasta / "relatorio.html")
        return r
    v.executar()
    return v.estado


if __name__ == "__main__":
    principal()
