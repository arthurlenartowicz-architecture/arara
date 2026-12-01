# -*- coding: utf-8 -*-
"""Conferência da 4f5 no Rhino: parâmetros nativos (o servidor gera e avalia, sem o Grasshopper).

Pré-requisitos (rhino/plugin/LEIAME.md): Otimiza.Rhino.rhp e Otimiza.gha novos (compilados depois da
4f5). Abra um ARQUIVO NOVO (metros) e digite:

    _-RunPythonScript "C:\\Users\\PC\\Documents\\plugin-otimizacao\\rhino\\grasshopper\\conferir_nativo.py"

O script só cria geometria dele (layer "Otimiza conferencia nativo": a torre vizinha da sala de exemplo,
marcada como contexto, e uma caixa marcada como fachada, que o modo nativo deve ignorar) e faz:
  1. hash de TODOS os objetos (vértices, CRC da geometria e atributos, fora o UserText);
  2. painel no modo nativo (-_OtimizaNativo): gerador prédio, tabela padrão (= sala de exemplo:
     janela_N/L/S/O e rotacao_graus), DA x UDI x ASE, rápido, NSGA-III 48 x 20, semente 0; grava o
     pedido do /iniciar; roda uma otimização pequena (aquece a GPU) e depois a 48 x 20, medindo o tempo;
  3. mostra a solução 1 na vista (DisplayConduit) e confere o hash (nada entrou no documento);
  4. "Criar no Rhino" da solução 1: confere que só apareceram objetos novos, numa layer nova, com a
     etiqueta do rótulo; depois apaga esses objetos e a layer (são do script) e confere o hash;
  5. monta a definição da sala de exemplo no Grasshopper (montar_otimizar.py com o Otimizar C#) e, para
     as 6 primeiras soluções da frente nativa, põe o genoma nos sliders e grava a malha da sala que o GH
     gerou (mesmo genoma → mesma geometria?);
  6. roda a mesma otimização 48 x 20 pelo componente Otimizar: modo GH (o GH gera) e modo nativo
     (a janela/Configuracao com gerador = predio), medindo os dois.
Tudo vai para resultados/nativo_conf/. Depois, no terminal:
    .venv\\Scripts\\python.exe scripts\\conferir_nativo.py
precisa dizer TUDO CERTO. Por fim, confira à mão no painel (comando Otimiza, aba Otimização): Modo
Nativo, clicar num ponto do Pareto (a solução aparece na vista), Criar no Rhino (layer nova) e Ctrl+Z.
"""
import io
import json
import os
import time

import Rhino
import Rhino.Geometry as rg
import rhinoscriptsyntax as rs
import scriptcontext as sc
import System

RAIZ_PADRAO = r"C:\Users\PC\Documents\plugin-otimizacao"
try:
    _pasta = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _pasta = os.path.join(RAIZ_PADRAO, "rhino", "grasshopper")
_raiz = os.path.abspath(os.path.join(_pasta, "..", ".."))
if not os.path.isfile(os.path.join(_raiz, "CLAUDE.md")):
    _raiz = RAIZ_PADRAO
PASTA = os.path.join(_raiz, "resultados", "nativo_conf")
PASTA_NATIVO = os.path.join(_raiz, "resultados", "nativo")      # caso do painel (HospedeiroNativo.Caso)
CASO_GH = "nativo_conf_gh"
GUID_OTIMIZAR_CS = "c3a1f6d2-8b4e-4a0f-9e57-2d6b1f0a7c93"
TORRE = ((-10.0, 14.0, 0.0), (16.0, 24.0, 30.0))                 # a mesma da sala_exemplo.py
PROBLEMA = [{"chave": "sol_luz.da", "sentido": "max"}, {"chave": "sol_luz.udi", "sentido": "max"},
            {"chave": "sol_luz.ase", "sentido": "min"}]
SALA_OUT = ("fachada", "vidro", "cobertura", "piso")
doc = sc.doc
K = 1.0 / Rhino.RhinoMath.UnitScale(doc.ModelUnitSystem, Rhino.UnitSystem.Meters)   # metro → modelo
relatorio = {"unidades": str(doc.ModelUnitSystem), "escala": 1.0 / K}


def fechar_servidor(porta=8765):
    try:
        try:
            from urllib.request import Request, urlopen
        except ImportError:
            from urllib2 import Request, urlopen
        urlopen(Request("http://127.0.0.1:%d/encerrar" % porta, data=b"{}",
                        headers={"Content-Type": "application/json"}), timeout=3).read()
        print("Servidor antigo fechado.")
        time.sleep(1.0)
    except Exception:
        print("Nenhum servidor aberto (ok).")


def epw_padrao():
    pasta = os.path.join(_raiz, "data", "epw")
    return os.path.join(pasta, sorted(f for f in os.listdir(pasta) if f.lower().endswith(".epw"))[0])


estranhos = []      # tipos que o json não conhece (objetos .NET): viram número ou texto


def _padrao(o):
    estranhos.append(type(o).__name__)
    for conv in (float, str):
        try:
            return conv(o)
        except Exception:
            pass
    return repr(o)


def gravar(nome, dados):
    if not os.path.isdir(PASTA):
        os.makedirs(PASTA)
    texto = json.dumps(dados, ensure_ascii=False, indent=1, default=_padrao)   # monta antes de abrir
    with io.open(os.path.join(PASTA, nome), "w", encoding="utf-8") as f:
        f.write(u"" + texto)


def comando(txt):
    if not rs.Command(txt, False):
        raise RuntimeError("o comando falhou: " + txt + " (o Otimiza.Rhino.rhp novo está instalado?)")


# ------------------------------------------------------------------ geometria de teste
def layer(nome, cor):
    pai = "Otimiza conferencia nativo"
    if not rs.IsLayer(pai):
        rs.AddLayer(pai)
    caminho = pai + "::" + nome
    if not rs.IsLayer(caminho):
        rs.AddLayer(nome, cor, parent=pai)
    return caminho


def adicionar(g, lay):
    attr = Rhino.DocObjects.ObjectAttributes()
    attr.LayerIndex = doc.Layers.FindByFullPath(lay, -1)
    return doc.Objects.AddBrep(g, attr)


def caixa(a, b):
    return rg.Box(rg.Plane.WorldXY, rg.Interval(a[0] * K, b[0] * K), rg.Interval(a[1] * K, b[1] * K),
                  rg.Interval(a[2] * K, b[2] * K)).ToBrep()


def criar_cena():
    torre = adicionar(caixa(*TORRE), layer("contexto", System.Drawing.Color.Gray))
    predio = adicionar(caixa((40, 0, 0), (46, 8, 3)), layer("predio do usuario", System.Drawing.Color.Tan))
    rotular([torre], "contexto")
    rotular([predio], "fachada")      # o modo nativo não usa o edifício marcado: o servidor gera o prédio
    doc.Views.Redraw()


def rotular(ids, rotulo):
    rs.UnselectAllObjects()
    rs.SelectObjects(ids)
    comando("-_OtimizaRotulo " + rotulo)
    rs.UnselectAllObjects()


# ------------------------------------------------------------------ hash (sem o UserText)
def _pts_hash(o):
    g = o.Geometry
    if isinstance(g, rg.Brep):
        pts = [v.Location for v in g.Vertices]
    elif isinstance(g, rg.Extrusion):
        pts = [v.Location for v in g.ToBrep().Vertices]
    elif isinstance(g, rg.Mesh):
        pts = [rg.Point3d(v) for v in g.Vertices]
    elif isinstance(g, rg.Curve):
        nc = g.ToNurbsCurve()
        pts = [p.Location for p in nc.Points] if nc else []
    else:
        pts = []
    return ";".join("%.9g,%.9g,%.9g" % (p.X, p.Y, p.Z) for p in pts)


def hashes():
    s = Rhino.DocObjects.ObjectEnumeratorSettings()
    s.HiddenObjects = True
    s.LockedObjects = True
    s.DeletedObjects = False
    d = {}
    for o in doc.Objects.GetObjectList(s):
        a = o.Attributes
        attr = "|".join(str(x) for x in (a.LayerIndex, a.Name, a.ObjectColor.ToArgb(), a.ColorSource, a.Mode,
                                         a.Visible, a.MaterialIndex, a.LinetypeIndex, a.DisplayOrder))
        try:
            crc = o.Geometry.DataCRC(0)
        except Exception:
            crc = 0
        d[str(o.Id)] = "%s#%d#%s" % (_pts_hash(o), crc, attr)
    return d


# ------------------------------------------------------------------ 2-4: painel no modo nativo
def painel_nativo():
    comando('-_OtimizaAjuste cena epw "%s"' % epw_padrao())
    comando("-_OtimizaNativo modo nativo")
    comando("-_OtimizaNativo gerador predio")
    cfg = {"objetivos": PROBLEMA, "restricoes": [], "nivel": "rapido", "algoritmo": "auto", "semente": 0,
           "populacao": 8, "geracoes": 1, "nativo": []}            # tabela vazia = padrão (sala de exemplo)
    arq = os.path.join(PASTA, "config_aquecer.json")
    gravar("config_aquecer.json", cfg)
    comando('-_OtimizaNativo config "%s"' % arq)
    comando("-_OtimizaNativo pedido")
    print("Aquecendo (sobe o servidor e carrega a GPU)…")
    comando("-_OtimizaNativo iniciar")
    cfg.update(populacao=48, geracoes=20)
    gravar("config.json", cfg)
    comando('-_OtimizaNativo config "%s"' % os.path.join(PASTA, "config.json"))
    comando("-_OtimizaNativo pedido")
    t0 = time.time()
    comando("-_OtimizaNativo iniciar")
    relatorio["painel_nativo_s"] = time.time() - t0
    for nome in ("pedido_painel.json", "estado_painel.json", "resultado.json"):
        with io.open(os.path.join(PASTA_NATIVO, nome), encoding="utf-8") as f:
            relatorio["painel_" + nome.split(".")[0]] = json.load(f)
    print("Painel nativo 48 x 20: %.2f s" % relatorio["painel_nativo_s"])


def mostrar_e_criar(h0):
    comando("-_OtimizaNativo mostrar 0")
    relatorio["hash_mostrar"] = hashes() == h0
    camadas_antes = set(l.FullPath for l in doc.Layers if not l.IsDeleted)
    comando("-_OtimizaNativo criar 0")
    h1 = hashes()
    novos = [k for k in h1 if k not in h0]
    relatorio["criar_antigos_iguais"] = all(h1.get(k) == v for k, v in h0.items())
    camadas = [l.FullPath for l in doc.Layers if not l.IsDeleted and l.FullPath not in camadas_antes]
    objs = [doc.Objects.FindId(System.Guid(k)) for k in novos]
    relatorio["criar"] = {"camadas_novas": camadas, "n": len(novos),
                          "rotulos": sorted(set(o.Attributes.GetUserString("otimiza.rotulo") for o in objs)),
                          "na_layer_nova": all(doc.Layers[o.Attributes.LayerIndex].FullPath in camadas for o in objs)}
    for o in objs:                         # objetos do próprio script: tira para o resto da conferência
        doc.Objects.Delete(o, True)
    for c in camadas:
        doc.Layers.Delete(doc.Layers.FindByFullPath(c, -1), True)
    comando("-_OtimizaNativo limpar")
    relatorio["hash_depois_de_apagar"] = hashes() == h0
    doc.Views.Redraw()


# ------------------------------------------------------------------ 5-6: Grasshopper
def montar_gh():
    _arq = os.path.join(_pasta, "montar_otimizar.py")
    ns = {"__file__": _arq, "__name__": "__main__", "_USAR_CS": True, "_CASO": CASO_GH,
          "_SAIDA_GH": os.path.join(PASTA, "otimizar_nativo_conf.gh"),
          "_OPCOES": "caso = %s\npopulacao = 48\ngeracoes = 20\nnivel = rapido\nlote = 4\nmalha = minima\n"
                     "modo = principal\nsemente = 0" % CASO_GH}
    exec(compile(io.open(_arq, encoding="utf-8").read().replace("# -*- coding: utf-8 -*-", ""),
                 _arq, "exec"), ns)
    import Grasshopper as gh
    return gh, gh.Instances.ActiveCanvas.Document


def malhas_de(param):
    """Breps de uma saída do GH → malhas (listas, unidades do modelo), como o 'minima' do Otimizar."""
    mp = rg.MeshingParameters.Minimal
    mp.SimplePlanes = True
    saida = []
    for goo in param.VolatileData.AllData(True):
        b = goo.Value if hasattr(goo, "Value") else goo
        if isinstance(b, rg.Brep):
            for m in rg.Mesh.CreateFromBrep(b, mp):
                m.Faces.ConvertQuadsToTriangles()
                saida.append({"vertices": [c for v in m.Vertices for c in (v.X, v.Y, v.Z)],
                              "faces": [i for f in m.Faces for i in (f.A, f.B, f.C)]})
    return saida


def genomas_gh(gh, ghdoc, solucoes):
    sliders = dict((o.NickName, o) for o in ghdoc.Objects if isinstance(o, gh.Kernel.Special.GH_NumberSlider))
    sala = [o for o in ghdoc.Objects if hasattr(o, "Params") and
            set(p.NickName for p in o.Params.Output) >= set(SALA_OUT)][0]
    saidas = dict((p.NickName, p) for p in sala.Params.Output)
    lista = []
    for s in solucoes:
        for nome, v in s["parametros"].items():
            sliders[nome].SetSliderValue(System.Decimal(float(v)))
        ghdoc.NewSolution(False)
        lista.append({"genoma": s["parametros"],
                      "slider": dict((n, float(sliders[n].CurrentValue)) for n in s["parametros"]),
                      "malhas": dict((r, malhas_de(saidas[r])) for r in SALA_OUT)})
    return lista


def otimizar_pelo_componente(ghdoc, gerador):
    """Roda a otimização do componente Otimizar (o mesmo que a janela da 4f2 faz) e mede."""
    otim = [o for o in ghdoc.Objects if str(o.ComponentGuid) == GUID_OTIMIZAR_CS][0]
    iface = [t for t in otim.GetType().GetInterfaces() if t.Name == "IAnfitriao"][0]
    cfg = iface.GetProperty("Config").GetValue(otim, None)
    cfg.Gerador = gerador
    arq = os.path.join(_raiz, "resultados", CASO_GH, "resultado.json")
    if os.path.isfile(arq):
        os.remove(arq)
    t0 = time.time()
    iface.GetMethod("Iniciar").Invoke(otim, None)
    rodando = lambda: bool(iface.GetProperty("Rodando").GetValue(otim, None))   # noqa: E731
    comecou = time.time()
    while time.time() - comecou < 5 and not rodando():
        Rhino.RhinoApp.Wait()
    while rodando() and time.time() - t0 < 600:
        Rhino.RhinoApp.Wait()
        time.sleep(0.001)
    dt = time.time() - t0
    for _ in range(200):                  # o resultado.json sai logo depois do fim
        if os.path.isfile(arq):
            break
        Rhino.RhinoApp.Wait()
        time.sleep(0.02)
    with io.open(arq, encoding="utf-8") as f:
        info = json.load(f)["info"]
    print("Otimizar (%s) 48 x 20: %.2f s no Rhino, %s s no servidor" % (gerador, dt, info.get("tempo_total_s")))
    cfg.Gerador = "gh"
    return {"tempo_rhino_s": dt, "info": info}


# ------------------------------------------------------------------ roteiro
def roteiro():
    if hashes():      # com objetos de antes (ex.: outra rodada), o contexto marcado não seria só a torre
        raise RuntimeError("abra um ARQUIVO NOVO (metros): este já tem %d objeto(s)" % len(hashes()))
    fechar_servidor()
    if not os.path.isdir(PASTA):
        os.makedirs(PASTA)
    criar_cena()
    h0 = hashes()
    relatorio["n_objetos"] = len(h0)
    painel_nativo()
    relatorio["hash_otimizar"] = hashes() == h0
    mostrar_e_criar(h0)
    gravar("conferencia.json", relatorio)          # parcial: se o resto falhar, o começo fica
    gh, ghdoc = montar_gh()
    relatorio["gh_genomas"] = genomas_gh(gh, ghdoc, relatorio["painel_resultado"]["solucoes"][:6])
    _sala = [o for o in ghdoc.Objects if hasattr(o, "Params") and
             set(p.NickName for p in o.Params.Output) >= set(SALA_OUT)][0]
    relatorio["gh_fixas_contexto"] = malhas_de([p for p in _sala.Params.Output if p.NickName == "contexto"][0])
    gravar("conferencia.json", relatorio)
    relatorio["componente_gh"] = otimizar_pelo_componente(ghdoc, "gh")
    relatorio["componente_nativo"] = otimizar_pelo_componente(ghdoc, "predio")
    relatorio["hash_fim"] = all(hashes().get(k) == v for k, v in h0.items())


try:
    roteiro()
    relatorio["completo"] = True
except Exception:
    import traceback
    relatorio["erro"] = traceback.format_exc()
    print("ERRO no roteiro (gravado em conferencia.json):\n" + relatorio["erro"])
relatorio["tipos_convertidos"] = sorted(set(estranhos))
gravar("conferencia.json", relatorio)
print("Gravado em " + os.path.join(PASTA, "conferencia.json"))
print("Agora, no terminal: .venv\\Scripts\\python.exe scripts\\conferir_nativo.py")
