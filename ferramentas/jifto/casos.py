"""Casos da comparação Arara × Jifto: a mesma geometria para os dois programas.

Só Python puro (sem torch, sem Rhino): o `rodar_jifto.py` (dentro do Rhino) e o `rodar_arara.py`
(no .venv) importam este arquivo, então os dois analisam exatamente as mesmas faces.

Tudo em metros, eixos do Rhino (x leste, y norte, z cima). Cada malha é (vertices, faces, rotulo),
com os rótulos da `CenaLote` do Arara (fachada, vidro, cobertura, piso, contexto, entorno).

Caso 1 (AIJ caso A): prédio b × b × 2b com b = 10 m, centrado na origem, vento de oeste.
Caso 2 (sala): sala 8 × 6 × 3 m centrada na origem, janela de 4 × 1,5 m na fachada norte
(peitoril 1 m). Variante B: bloco de 20 × 10 × 10 m a 10 m ao norte da sala.
"""
from __future__ import annotations

import csv
import os



def _achar_raiz() -> str:
    """Pasta do projeto: a variável ARARA_RAIZ, ou a 1ª pasta acima deste arquivo com motor/arara.

    Assim os scripts rodam tanto de ferramentas/jifto/ quanto de uma cópia em resultados/jifto/ferramentas/.
    """
    if os.environ.get("ARARA_RAIZ"):
        return os.environ["ARARA_RAIZ"]
    pasta = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.isdir(os.path.join(pasta, "motor", "arara")):
            return pasta
        acima = os.path.dirname(pasta)
        if acima == pasta:
            return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        pasta = acima


RAIZ = _achar_raiz()

# ------------------------------------------------------------------ caso 1: AIJ
B = 10.0                      # m
DIRECAO_VENTO = 270.0         # graus, de onde o vento vem (oeste)
U_H_TUNEL = 4.491             # m/s do túnel em z = 2b (aba Inflow do AIJ)
U_0125_TUNEL = 2.935          # m/s do túnel em z = 0,125b (aba Inflow do AIJ)
RAZAO_ENTRADA_PEDESTRE = U_0125_TUNEL / U_H_TUNEL   # 0,654: U(0,125b)/U_H do perfil de entrada

# domínio do vento no Jifto (caixa com área de análise redonda): 5H a barlavento e dos lados, 6H de altura
DOMINIO_AIJ = {"centro": [0.0, 0.0, 0.0], "raio": 100.0, "altura": 120.0}
RESOLUCOES_AIJ = [1.0, 0.625]  # m: b/10 e b/16 (o Arara foi validado em b/16)


def malha_caixa(x0, y0, z0, x1, y1, z1, rotulo):
    """Caixa alinhada aos eixos, normais para fora (mesma ordem de `geometria.caixa`)."""
    v = [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
         [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]]
    f = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
         [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]]
    return v, f, rotulo


def retangulo(p0, u, v, rotulo):
    """Retângulo p0, p0+u, p0+u+v, p0+v; normal = u × v."""
    a = list(p0)
    b = [a[i] + u[i] for i in range(3)]
    c = [b[i] + v[i] for i in range(3)]
    d = [a[i] + v[i] for i in range(3)]
    return [a, b, c, d], [[0, 1, 2], [0, 2, 3]], rotulo


def predio_aij():
    h = B / 2
    return [malha_caixa(-h, -h, 0.0, h, h, 2 * B, "contexto")]


def pontos_aij():
    """Os 60 pontos do ensaio a z = 0,125b, em metros, com |U,V|/U_H do ensaio."""
    caminho = os.path.join(RAIZ, "testes", "referencias", "aij", "caso_a_z0125.csv")
    pts = []
    with open(caminho, newline="", encoding="utf-8") as arq:
        for i, r in enumerate(csv.DictReader(arq), 1):
            u, v = float(r["U"]), float(r["V"])
            pts.append({"ponto": f"P{i:02d}", "x_b": float(r["x_b"]), "y_b": float(r["y_b"]),
                        "z_b": float(r["z_b"]), "x": float(r["x_b"]) * B, "y": float(r["y_b"]) * B,
                        "z": float(r["z_b"]) * B, "razao_ensaio": (u * u + v * v) ** 0.5 / U_H_TUNEL})
    return pts


# ------------------------------------------------------------------ caso 2: sala
SALA = {"x0": -4.0, "x1": 4.0, "y0": -3.0, "y1": 3.0, "altura": 3.0}
JANELA = {"x0": -2.0, "x1": 2.0, "z0": 1.0, "z1": 2.5}      # na fachada norte (y = y1)
BLOCO = (-10.0, 13.0, 0.0, 10.0, 23.0, 10.0)                  # 10 m ao norte da fachada norte
CHAO = (-20.0, -20.0, 20.0, 30.0)                              # chão externo (x0, y0, x1, y1)
ALTURA_TRABALHO = 0.8   # m, a mesma do Arara (sol_luz.ALTURA_TRABALHO)
GRADE_EXTERNA = 1.0     # m, = grade_ext do nível padrão do Arara
GRADE_INTERNA = 0.5     # m, = grade_int do nível padrão do Arara
SITIO_PADRAO = {"latitude": -25.43, "longitude": -49.27, "rotulo": "Curitiba"}  # se não houver EPW


def _parede_com_janela(p0, u, altura, janela=None):
    """Parede vertical de p0 ao longo de u (normal = u × z, para fora); janela = (a0, a1, z0, z1)
    medida ao longo de u. Devolve as malhas da parede (fachada) e da janela (vidro)."""
    import math
    comp = math.hypot(u[0], u[1])
    e = [u[0] / comp, u[1] / comp, 0.0]
    z = [0.0, 0.0, 1.0]

    def pt(s, h):
        return [p0[0] + e[0] * s, p0[1] + e[1] * s, p0[2] + h]

    def ret(s0, s1, h0, h1, rot):
        return retangulo(pt(s0, h0), [e[i] * (s1 - s0) for i in range(3)], [z[i] * (h1 - h0) for i in range(3)], rot)

    if janela is None:
        return [ret(0.0, comp, 0.0, altura, "fachada")]
    a0, a1, z0, z1 = janela
    return [ret(0.0, comp, 0.0, z0, "fachada"), ret(0.0, comp, z1, altura, "fachada"),
            ret(0.0, a0, z0, z1, "fachada"), ret(a1, comp, z0, z1, "fachada"),
            ret(a0, a1, z0, z1, "vidro")]


def sala(com_bloco=False):
    """Malhas da sala (paredes sem espessura, como o `predio` do Arara), do chão externo e, na
    variante B, do bloco. A janela é uma malha 'vidro': no Arara é um vidro de τ = 1 (abertura);
    no Jifto ela não é criada (o vão fica aberto), porque o Jifto só aceita vidro pela janela Assets."""
    x0, x1, y0, y1, H = SALA["x0"], SALA["x1"], SALA["y0"], SALA["y1"], SALA["altura"]
    W, D = x1 - x0, y1 - y0
    m = []
    m += _parede_com_janela([x0, y0, 0.0], [W, 0, 0], H)                       # sul, normal −y
    m += _parede_com_janela([x1, y0, 0.0], [0, D, 0], H)                       # leste, normal +x
    jan = (x1 - JANELA["x1"], x1 - JANELA["x0"], JANELA["z0"], JANELA["z1"])   # ao longo de −x
    m += _parede_com_janela([x1, y1, 0.0], [-W, 0, 0], H, jan)                 # norte, normal +y
    m += _parede_com_janela([x0, y1, 0.0], [0, -D, 0], H)                      # oeste, normal −x
    m.append(retangulo([x0, y0, 0.0], [0, D, 0], [W, 0, 0], "piso"))           # normal −z
    m.append(retangulo([x0, y0, H], [W, 0, 0], [0, D, 0], "cobertura"))        # normal +z
    # chão externo em volta da sala (moldura: sem o pedaço debaixo da sala), normal +z
    cx0, cy0, cx1, cy1 = CHAO
    for a, b, c, d in ((cx0, cy0, cx1, y0), (cx0, y1, cx1, cy1), (cx0, y0, x0, y1), (x1, y0, cx1, y1)):
        m.append(retangulo([a, b, 0.0], [c - a, 0, 0], [0, d - b, 0], "entorno"))
    if com_bloco:
        m.append(malha_caixa(*BLOCO, "contexto"))
    return m


def plano_trabalho():
    """Plano de medição da luz natural no Jifto: o piso da sala a 0,8 m, normal para cima."""
    return retangulo([SALA["x0"], SALA["y0"], ALTURA_TRABALHO], [SALA["x1"] - SALA["x0"], 0, 0],
                     [0, SALA["y1"] - SALA["y0"], 0], "plano")


def dentro_do_bloco(x, y):
    bx0, by0, _, bx1, by1, _ = BLOCO
    return bx0 <= x <= bx1 and by0 <= y <= by1


def local_do_epw():
    """(latitude, longitude, rótulo) do primeiro EPW de dados/epw; o Curitiba padrão se não houver."""
    pasta = os.path.join(RAIZ, "dados", "epw")
    nomes = sorted(n for n in os.listdir(pasta) if n.lower().endswith(".epw")) if os.path.isdir(pasta) else []
    if not nomes:
        return SITIO_PADRAO["latitude"], SITIO_PADRAO["longitude"], SITIO_PADRAO["rotulo"], None
    with open(os.path.join(pasta, nomes[0]), encoding="latin-1") as arq:
        loc = arq.readline().split(",")
    return float(loc[6]), float(loc[7]), loc[1].strip(), os.path.join(pasta, nomes[0])


CASOS_SALA = {"sala_A": False, "sala_B": True}
