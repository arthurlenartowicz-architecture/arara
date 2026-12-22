"""Casos B a G do AIJ montados a partir dos dados limpos (`testes/referencias/aij/caso_<x>/limpo/`, do repositório
AIJ-Data-Validation; origem e licença em `testes/referencias/aij/eddy3d/LEIAME.md`).

Cada combinação de caso, arranjo e direção do vento vira um `aij.CasoAIJ` com nome "B", "C-0D-22.5", "D-45",
"E-ac-112.5" etc. (`nomes()` lista). Regras comuns (5-vento-ia.md, "casos B a G"):

- Escala: a unidade de comprimento L do caso (o "b" do código) é H/2, com H a altura de referência do caso (prédio,
  bloco, torre). L vale `aij.B_PADRAO` = 10 m no túnel virtual, então H = 20 m como no caso A e a mesma malha
  (passo 1 m = "b/10") serve para todos.
- Direção: a geometria e os pontos são girados para o vento correr em +x (o vetor `flow_dir` de `directions.csv`,
  no sistema do caso). O túnel fica sempre com direção 270° (de oeste).
- Entrada: o perfil medido (`approach_flow.csv`). Onde só há σu ou só k, σv = 0,75 σu e σw = 0,5 σu [hipótese:
  razões típicas da camada limite neutra, ESDU 85020]. u'w' = −u*² da lei log ajustada até H/2, constante até H e
  caindo linear a zero no topo da tabela (como no A).
- Pontos vetoriais (U, V, W: B e as fibras do D) entram nas notas do A; pontos escalares (termistor do C, D; razões
  do E e F) entram na nota "escalar": |ū| (módulo do vetor médio, 3D) ÷ U_ref contra o medido, mesmo critério de acerto
  (|P − O| ≤ 25 % ou ≤ 0,08). O termistor mede a velocidade escalar média, que inclui a turbulência: |ū| tende a
  ficar abaixo dele nas esteiras [limitação conhecida; ver 5-vento-ia.md].
- F (Shinjuku): uma geometria por direção, com campo e todos os planos de túnel disponíveis. O perfil medido
  termina em 390 m acima do chão. Tunel.perfil mantém U = 10 m/s até a referência de 490 m [hipótese].
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

import numpy as np

from arara.caminhos import RESULTADOS
from arara.modulos.vento import aij

PASTA = aij.PASTA
_ELEVACAO_F = 10.0
SIGMA_V, SIGMA_W = 0.75, 0.5          # σv/σu, σw/σu onde a tabela não tem [hipótese, ver o topo]

# por caso: altura de referência H (m, no sistema dos dados), arquivo de geometria por arranjo, altura da
# velocidade de referência dos pontos escalares (m; None = H) e se o S já é razão.
CASOS_LIMPOS = {
    "B": {"H": 0.20},
    "C": {"H": 0.20},
    "D": {"H": 0.25},
    "E": {"H": 60.0, "z_ref": 15.9, "s_normalizado": True, "arranjos": {"ac": "geometry_ac_3dm.stl",
                                                                          "bc": "geometry_bc_3dm.stl"}},
    "F": {"H": 225.0 - _ELEVACAO_F, "z_ref": 500.0 - _ELEVACAO_F, "s_normalizado": True},
}

# Eddy3D, CC BY 4.0. Origem e integridade em testes/referencias/aij/eddy3d/LEIAME.md.
_URL_F = ("https://raw.githubusercontent.com/Eddy3D-Dev/AIJ-Data-Validation/"
          "c5f33b5bdb7da5000f20af3c481603b5149224b5/clean/cases/F/geometry.stl")
_SHA_F = "743d5d159178c5e36a0c7d98d7c5a429375ba655ea727cddc2a37a2424178795"


def _arquivo_f() -> Path:
    """Valida também o cache local. Só publica um download completo e conferido."""
    arq = RESULTADOS / "vento" / "aij" / "F" / "geometry.stl"
    if arq.is_file() and hashlib.sha256(arq.read_bytes()).hexdigest() == _SHA_F:
        return arq
    arq.parent.mkdir(parents=True, exist_ok=True)
    with urlopen(_URL_F, timeout=60) as resposta:
        dados = resposta.read(9_992_109 + 1)
    if hashlib.sha256(dados).hexdigest() != _SHA_F:
        raise ValueError("SHA256 inválido para geometry.stl do caso F do AIJ")
    with NamedTemporaryFile(dir=arq.parent, delete_on_close=False) as tmp:
        tmp.write(dados)
        tmp.close()
        Path(tmp.name).replace(arq)
    return arq


@lru_cache(maxsize=1)
def _geometria_f():
    # O STL limpo já está em metros reais (×800). O voxelizador espelha a malha no chão.
    v, f = ler_stl(_arquivo_f())
    v[:, 2] = np.maximum(v[:, 2] - _ELEVACAO_F, 0.0)
    return v, f[(v[f, 2] > 0).any(axis=1)]


def _ler_csv(arq) -> list[dict]:
    with open(arq, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _num(v: str) -> float:
    return float(v) if v not in ("", None) else float("nan")


@lru_cache(maxsize=None)
def _pontos_brutos(letra: str) -> tuple:
    return tuple(_ler_csv(PASTA / f"caso_{letra.lower()}" / "limpo" / "points.csv"))


@lru_cache(maxsize=None)
def _direcoes(letra: str) -> tuple:
    return tuple(_ler_csv(PASTA / f"caso_{letra.lower()}" / "limpo" / "directions.csv"))


@lru_cache(maxsize=None)
def _geometria_json(letra: str) -> dict:
    return json.loads((PASTA / f"caso_{letra.lower()}" / "limpo" / "geometry.json").read_text(encoding="utf-8"))


def caixas_para_malha(caixas: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    """Caixas {"min": [x, y, z], "max": [...]} → (vértices, faces) de uma malha de triângulos (12 por caixa)."""
    vs, fs = [], []
    base = np.array([[0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4],
                     [2, 6, 3], [3, 6, 7], [0, 4, 2], [2, 4, 6], [1, 3, 5], [3, 7, 5]])
    for i, c in enumerate(caixas):
        lo, hi = np.asarray(c["min"], float), np.asarray(c["max"], float)
        v = np.array([[x, y, z] for z in (lo[2], hi[2]) for y in (lo[1], hi[1]) for x in (lo[0], hi[0])])
        vs.append(v)
        fs.append(base + 8 * i)
    return np.concatenate(vs), np.concatenate(fs)


def ler_stl(arq) -> tuple[np.ndarray, np.ndarray]:
    """STL ASCII → (vértices únicos, faces)."""
    pts = []
    with open(arq, encoding="utf-8", errors="replace") as f:
        for linha in f:
            linha = linha.strip()
            if linha.startswith("vertex"):
                pts.append([float(t) for t in linha.split()[1:4]])
    tri = np.asarray(pts, float).reshape(-1, 3)
    v, inv = np.unique(np.round(tri, 9), axis=0, return_inverse=True)
    return v, inv.reshape(-1, 3)


def _girar_xy(x: np.ndarray, y: np.ndarray, fx: float, fy: float) -> tuple[np.ndarray, np.ndarray]:
    """Gira (x, y) para que o vetor (fx, fy) fique em +x."""
    t = math.atan2(fy, fx)
    c, s = math.cos(t), math.sin(t)
    return c * x + s * y, -s * x + c * y


def _regioes_caixa(xmin, xmax, ymin, ymax, h):
    """Rótulos frente / telhado / lados / esteira em torno da caixa que envolve os prédios (unidades de L)."""
    def regioes(x_b, y_b, z_b):
        r = np.full(len(x_b), "lados", dtype=object)
        r[x_b < xmin] = "frente"
        r[x_b > xmax] = "esteira"
        r[(x_b >= xmin) & (x_b <= xmax) & (y_b >= ymin) & (y_b <= ymax) & (z_b > h)] = "telhado"
        return r
    return regioes


def _tabela(letra: str, L: float) -> dict[str, np.ndarray]:
    """Perfil de entrada como o CSV do A: z_b (em L), U, su, sv, sw (m/s)."""
    r = _ler_csv(PASTA / f"caso_{letra.lower()}" / "limpo" / "approach_flow.csv")
    if letra == "F":
        # Mesmo chão do STL e das sondas. A lei log só admite alturas positivas.
        r = [d for d in r if _num(d["z"]) > _ELEVACAO_F]
    z = np.array([_num(d["z"]) for d in r])
    if letra == "F":
        z -= _ELEVACAO_F
    U = np.array([_num(d["U"]) for d in r])
    uu, vv, ww, k = (np.array([_num(d[c]) for d in r]) for c in ("uu", "vv", "ww", "k"))
    su = np.where(np.isfinite(uu), np.sqrt(np.abs(uu)),
                  np.sqrt(np.abs(k) / (0.5 * (1 + SIGMA_V ** 2 + SIGMA_W ** 2))))
    sv = np.where(np.isfinite(vv), np.sqrt(np.abs(vv)), SIGMA_V * su)
    sw = np.where(np.isfinite(ww), np.sqrt(np.abs(ww)), SIGMA_W * su)
    return {"z_b": z / L, "U": U, "su": su, "sv": sv, "sw": sw}


def _entrada(tab: dict, b: float) -> dict:
    """Perfil para `Tunel.entrada_dados` (como `aij.entrada_medida`): u'w' da lei log ajustada até H/2 (= 1 L),
    constante até H e caindo linear a zero no topo da tabela."""
    zb = tab["z_b"]
    baixo = zb <= 1.0 + 1e-9
    if baixo.sum() < 2:
        baixo = np.argsort(zb)[:2]
    inclinacao, _ = np.polyfit(np.log(zb[baixo]), tab["U"][baixo], 1)
    u_estrela = aij.KAPPA * inclinacao
    topo = max(float(zb.max()), 3.0)
    queda = np.clip((topo - zb) / (topo - 2.0), 0.0, 1.0)
    return {"z": zb * b, "U": tab["U"].copy(), "su": tab["su"].copy(), "sv": tab["sv"].copy(), "sw": tab["sw"].copy(),
            "uw": -u_estrela ** 2 * queda, "u_estrela": u_estrela, "ganho": 1.0}


def _montar(letra: str, arranjo: str, wd: str, nome: str) -> aij.CasoAIJ:
    cfg = CASOS_LIMPOS[letra]
    H = cfg["H"]
    L = H / 2.0
    dirs = [d for d in _direcoes(letra) if d["config"] == arranjo and d["wind_direction_deg"] == wd]
    fx, fy = float(dirs[0]["flow_dir_x"]), float(dirs[0]["flow_dir_y"])
    # geometria
    arq_stl = cfg.get("arranjos", {}).get(arranjo)
    if letra == "F":
        v_m, faces = _geometria_f()
    elif arq_stl is None:
        gj = _geometria_json(letra)
        f = next(f for f in gj["files"] if f.get("configuration") in (arranjo, "default"))
        v_m, faces = caixas_para_malha(f["boxes"])
    else:
        v_m, faces = ler_stl(PASTA / f"caso_{letra.lower()}" / "limpo" / arq_stl)
    gx, gy = _girar_xy(v_m[:, 0], v_m[:, 1], fx, fy)
    v_L = np.stack([gx, gy, v_m[:, 2]], 1) / L
    # pontos
    linhas = [d for d in _pontos_brutos(letra) if d["wind_direction_deg"] == wd
              and (letra == "F" or d["config"] == arranjo)]
    conjuntos: dict[str, dict] = {}
    grupos = {}
    for d in linhas:
        # h5 e h20 são planos de medição da mesma cidade, sem mudança na geometria.
        chave = d["instrument"]
        if letra == "F" and d["config"] != "default":
            chave += "_" + d["config"]
        grupos.setdefault(chave, []).append(d)
    for inst, ls in grupos.items():
        x = np.array([_num(d["x"]) for d in ls])
        y = np.array([_num(d["y"]) for d in ls])
        z = np.array([_num(d["z"]) for d in ls])
        if letra == "F":
            z -= _ELEVACAO_F
        xr, yr = _girar_xy(x, y, fx, fy)
        c = {"x_b": xr / L, "y_b": yr / L, "z_b": z / L, "id": np.array([d["point_id"] for d in ls])}
        U = np.array([_num(d["U"]) for d in ls])
        if np.isfinite(U).all():
            Ur, Vr = _girar_xy(U, np.array([_num(d["V"]) for d in ls]), fx, fy)
            c.update(U=Ur, V=Vr, W=np.array([_num(d["W"]) for d in ls]))
        else:
            col = "Vs" if any(d["Vs"] for d in ls) else "velocity_ratio"
            c["S"] = np.array([_num(d[col]) for d in ls])
            ok = np.isfinite(c["S"])           # pontos sem medição (no D, os 12 dentro da planta da torre) saem
            c = {k: v[ok] for k, v in c.items()}
        conjuntos[inst] = c
    tab = _tabela(letra, L)
    z_ref_b = cfg.get("z_ref", H) / L
    u_ref = float(np.interp(z_ref_b, tab["z_b"], tab["U"]))
    # caixa das médias: prédios + pontos, com folga de 0,5 L (e no mínimo a do A em volta do prédio)
    todos = np.concatenate([np.stack([c["x_b"], c["y_b"], c["z_b"]], 1) for c in conjuntos.values()] + [v_L])
    lo, hi = todos.min(0) - 0.5, todos.max(0) + 0.5
    caixa = ((min(lo[0], -1.75), max(hi[0], 6.0)), max(abs(lo[1]), abs(hi[1]), 3.0), max(hi[2], 4.5))
    vmin, vmax = v_L.min(0), v_L.max(0)
    simetrico = (letra != "F" and wd in ("0", "0.0") and np.allclose(np.sort(v_L[:, 1]), np.sort(-v_L[:, 1]), atol=1e-6))
    vetoriais = [k for k, c in conjuntos.items() if "U" in c]
    escalares = [k for k, c in conjuntos.items() if "S" in c]
    campo = [k for k, ls in grupos.items() if ls[0]["campaign"] == "field"]
    tunel = [k for k in escalares if k not in campo]
    return aij.CasoAIJ(
        nome=nome, descricao=f"AIJ caso {letra}, arranjo {arranjo}, direção {wd}° (dados limpos)",
        geometria=lambda b, v=v_L, f=faces: (v * b, f), entrada=lambda b, t=tab: _entrada(t, b),
        conjuntos={k: "" for k in conjuntos}, arquivo_entrada="", u_h_tunel=u_ref, z_ref_b=z_ref_b,
        verticais=tuple(k for k in vetoriais if len(set(np.round(conjuntos[k]["z_b"], 6))) > 1
                        and len(set(np.round(conjuntos[k]["y_b"], 6))) == 1),
        pedestre=(tunel or vetoriais or campo)[0], simetria_y=simetrico, caixa_b=caixa,
        regioes=_regioes_caixa(vmin[0], vmax[0], vmin[1], vmax[1], vmax[2]),
        pasta=PASTA / f"caso_{letra.lower()}" / "limpo",
        leitor_pontos=lambda cs=conjuntos: {k: dict(c) for k, c in cs.items()},
        leitor_tabela=lambda t=tab: dict(t), s_normalizado=cfg.get("s_normalizado", False),
        altura_dominio_b=2.0 if float(v_L[:, 2].max()) > 2.0 + 1e-6 else None,
        face_sotavento_b=float(vmax[0]) if letra == "B" else None,
        info={"letra": letra, "arranjo": arranjo, "direcao_graus": float(wd), "flow_dir": (fx, fy), "L_m": L,
              "H_m": H, "escalares": escalares, "vetoriais": vetoriais, "campo": campo})


def _combinacoes(letra):
    return list(dict.fromkeys((d["config"], d["wind_direction_deg"]) for d in _direcoes(letra)
                              if letra != "F" or d["config"] == "default"))


def nomes(letra: str | None = None) -> list[str]:
    """Nomes dos casos B a F montados ("B", "C-0D-0", ..., "E-bc-337.5"); com `letra`, só os daquele caso."""
    out = []
    for le in CASOS_LIMPOS:
        if letra is not None and le != letra.upper():
            continue
        combos = _combinacoes(le)
        for arranjo, wd in combos:
            partes = [le] + ([arranjo] if arranjo != "default" else []) + ([wd] if len(combos) > 1 else [])
            out.append("-".join(partes))
    return out


def registrar() -> None:
    """Põe em `aij.CASOS` os casos montados (preguiçoso: a geometria só é lida quando o caso é pedido)."""
    for le in CASOS_LIMPOS:
        combos = _combinacoes(le)
        for arranjo, wd in combos:
            partes = [le] + ([arranjo] if arranjo != "default" else []) + ([wd] if len(combos) > 1 else [])
            nome = "-".join(partes)
            if nome.upper() not in aij.CASOS:
                aij.CASOS[nome.upper()] = _Preguicoso(le, arranjo, wd, nome)


class _Preguicoso:
    """Marca em `aij.CASOS` que monta o `CasoAIJ` na primeira vez que é pedido (`aij.caso` resolve)."""

    def __init__(self, *args):
        self.args = args

    def montar(self) -> aij.CasoAIJ:
        return _montar(*self.args)
