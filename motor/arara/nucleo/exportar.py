"""Exportar campos (onda 1 das funções do Jifto): CSV, PNG e GeoTIFF, sem dependências novas.

- CSV: um sensor por linha (variante, rótulo, x, y, z do centro do sub-triângulo, valor, área).
- Grade: os sensores de UMA variante viram uma grade regular em planta (média dos valores em cada célula;
  célula vazia = NaN). Serve para campos no chão (vento de pedestre, UTCI, horas de sol no entorno).
- PNG: a grade colorida (paleta em degradê, NaN transparente), uma célula = `escala_px` pixels.
- GeoTIFF: a grade em float32, com a origem e o passo nas etiquetas do GeoTIFF (ModelPixelScale,
  ModelTiepoint e GeoKeyDirectory). As coordenadas são as do Rhino (metros, x leste, y norte), num sistema
  local (ProjectedCSType = definido pelo usuário); o SIG mostra o lugar certo se o modelo estiver em UTM.
"""
from __future__ import annotations

import csv
import math
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

import torch

from arara.nucleo.cena import ROTULOS

# degradê padrão (azul → verde → amarelo → vermelho), como o "Original" do Ladybug
PALETA = ((75, 107, 169), (115, 147, 202), (170, 200, 247), (193, 213, 208), (245, 239, 103),
          (252, 230, 74), (239, 156, 21), (234, 123, 0), (234, 74, 0), (234, 38, 0))


@dataclass
class Grade:
    valores: torch.Tensor   # (ny, nx) float64; linha 0 = norte (y máximo), como uma imagem
    x0: float               # canto noroeste (m)
    y0: float
    passo: float            # m


def centros(campo) -> torch.Tensor:
    return campo.triangulos.double().mean(1)


def campo_csv(campo, caminho, escala: float = 1.0) -> Path:
    """Grava o campo inteiro (todas as variantes). `escala` = unidades do modelo por metro."""
    caminho = Path(caminho)
    c = centros(campo) * escala
    with open(caminho, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["variante", "rotulo", "x", "y", "z", f"valor_{campo.unidade}", "area_m2"])
        for i in range(c.shape[0]):
            w.writerow([int(campo.variante[i]), ROTULOS[int(campo.rotulos[i])], *(f"{float(x):.4f}" for x in c[i]),
                        f"{float(campo.valores[i]):.6g}", f"{float(campo.areas[i]):.6g}"])
    return caminho


def grade(campo, passo: float | None = None, variante: int = 0) -> Grade:
    """Rasteriza os sensores de uma variante em planta. Sem `passo`, usa a raiz da área média do sensor."""
    m = campo.variante == variante
    if not bool(m.any()):
        raise ValueError(f"o campo não tem sensores na variante {variante}")
    c = centros(campo)[m]
    v = campo.valores[m].double()
    if passo is None:
        passo = max(math.sqrt(float(campo.areas[m].double().mean()) * 2), 0.05)   # 2 triângulos por célula
    t = campo.triangulos[m].double()
    x0, y1 = float(t[..., 0].min()), float(t[..., 1].max())          # canto noroeste da extensão
    nx = max(1, math.ceil((float(t[..., 0].max()) - x0) / passo - 1e-9))
    ny = max(1, math.ceil((y1 - float(t[..., 1].min())) / passo - 1e-9))
    ix = ((c[:, 0] - x0) / passo).floor().long().clamp(0, nx - 1)
    iy = ((y1 - c[:, 1]) / passo).floor().long().clamp(0, ny - 1)
    k = iy * nx + ix
    soma = torch.zeros(ny * nx, dtype=torch.float64).index_add_(0, k, v)
    cont = torch.zeros(ny * nx, dtype=torch.float64).index_add_(0, k, torch.ones_like(v))
    g = torch.where(cont > 0, soma / cont.clamp(min=1), torch.full_like(soma, float("nan")))
    return Grade(g.reshape(ny, nx), x0, y1, float(passo))


def _cor(t: float) -> tuple[int, int, int]:
    t = min(max(t, 0.0), 1.0) * (len(PALETA) - 1)
    i = min(int(t), len(PALETA) - 2)
    f = t - i
    a, b = PALETA[i], PALETA[i + 1]
    return tuple(round(a[j] + (b[j] - a[j]) * f) for j in range(3))


def grade_png(g: Grade, caminho, vmin: float | None = None, vmax: float | None = None,
              escala_px: int = 4) -> Path:
    """PNG RGBA de 8 bits; NaN = transparente."""
    caminho = Path(caminho)
    v = g.valores
    fin = v[~torch.isnan(v)]
    lo = float(fin.min()) if vmin is None and fin.numel() else (vmin or 0.0)
    hi = float(fin.max()) if vmax is None and fin.numel() else (vmax if vmax is not None else 1.0)
    span = hi - lo if hi > lo else 1.0
    ny, nx = v.shape
    linhas = []
    for y in range(ny):
        px = bytearray()
        for x in range(nx):
            val = float(v[y, x])
            px += bytes((0, 0, 0, 0)) if math.isnan(val) else bytes((*_cor((val - lo) / span), 255))
        linha = b"".join(bytes(px[i * 4:(i + 1) * 4]) * escala_px for i in range(nx))
        linhas += [b"\x00" + linha] * escala_px
    bruto = zlib.compress(b"".join(linhas), 9)

    def bloco(tipo, dados):
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", nx * escala_px, ny * escala_px, 8, 6, 0, 0, 0)
    caminho.write_bytes(b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", ihdr) + bloco(b"IDAT", bruto) + bloco(b"IEND", b""))
    return caminho


def ler_png(caminho) -> tuple[int, int, list[bytes]]:
    """Leitor mínimo dos PNGs gravados aqui (RGBA 8 bits, filtro 0): (largura, altura, linhas RGBA)."""
    d = Path(caminho).read_bytes()
    assert d[:8] == b"\x89PNG\r\n\x1a\n"
    i, idat, w, h = 8, b"", 0, 0
    while i < len(d):
        n = struct.unpack(">I", d[i:i + 4])[0]
        tipo, dados = d[i + 4:i + 8], d[i + 8:i + 8 + n]
        if tipo == b"IHDR":
            w, h = struct.unpack(">II", dados[:8])
        elif tipo == b"IDAT":
            idat += dados
        i += 12 + n
    bruto = zlib.decompress(idat)
    passo = w * 4 + 1
    return w, h, [bruto[y * passo + 1:(y + 1) * passo] for y in range(h)]


# ------------------------------------------------------------------ GeoTIFF
_TIPOS = {"SHORT": 3, "LONG": 4, "DOUBLE": 12}


def grade_geotiff(g: Grade, caminho) -> Path:
    """TIFF float32 de uma faixa, little-endian, com as etiquetas GeoTIFF da origem e do passo."""
    caminho = Path(caminho)
    ny, nx = g.valores.shape
    dados = g.valores.to(torch.float32).numpy().astype("<f4").tobytes()
    geokeys = [1, 1, 0, 3,            # versão 1.1.0, 3 chaves
               1024, 0, 1, 1,         # GTModelType = projetado
               1025, 0, 1, 1,         # GTRasterType = PixelIsArea
               3072, 0, 1, 32767]     # ProjectedCSType = definido pelo usuário (local, metros)
    etiquetas = [  # (código, tipo, valores)
        (256, "LONG", [nx]), (257, "LONG", [ny]), (258, "SHORT", [32]), (259, "SHORT", [1]),
        (262, "SHORT", [1]), (273, "LONG", [0]), (277, "SHORT", [1]), (278, "LONG", [ny]),
        (279, "LONG", [len(dados)]), (284, "SHORT", [1]), (339, "SHORT", [3]),
        (33550, "DOUBLE", [g.passo, g.passo, 0.0]),
        (33922, "DOUBLE", [0.0, 0.0, 0.0, g.x0, g.y0, 0.0]),
        (34735, "SHORT", geokeys),
    ]
    n = len(etiquetas)
    ifd_tam = 2 + 12 * n + 4
    extra_ini = 8 + ifd_tam
    extras, entradas = b"", []
    for cod, tipo, vals in etiquetas:
        fmt = {"SHORT": "H", "LONG": "I", "DOUBLE": "d"}[tipo]
        bruto = struct.pack("<" + fmt * len(vals), *vals)
        if len(bruto) <= 4:
            entradas.append(struct.pack("<HHI", cod, _TIPOS[tipo], len(vals)) + bruto.ljust(4, b"\x00"))
        else:
            entradas.append(struct.pack("<HHII", cod, _TIPOS[tipo], len(vals), extra_ini + len(extras)))
            extras += bruto
            if len(extras) % 2:
                extras += b"\x00"
    ini_dados = extra_ini + len(extras)
    entradas[5] = struct.pack("<HHII", 273, _TIPOS["LONG"], 1, ini_dados)        # StripOffsets
    ifd = struct.pack("<H", n) + b"".join(entradas) + struct.pack("<I", 0)
    caminho.write_bytes(b"II*\x00" + struct.pack("<I", 8) + ifd + extras + dados)
    return caminho


def ler_geotiff(caminho) -> Grade:
    """Leitor mínimo dos GeoTIFFs gravados aqui (float32, uma faixa, sem compressão)."""
    d = Path(caminho).read_bytes()
    assert d[:4] == b"II*\x00"
    ifd = struct.unpack("<I", d[4:8])[0]
    n = struct.unpack("<H", d[ifd:ifd + 2])[0]
    tam = {3: 2, 4: 4, 12: 8}
    fmt = {3: "H", 4: "I", 12: "d"}
    et = {}
    for i in range(n):
        cod, tipo, cont = struct.unpack("<HHI", d[ifd + 2 + 12 * i:ifd + 10 + 12 * i])
        bruto = d[ifd + 10 + 12 * i:ifd + 14 + 12 * i]
        if tam[tipo] * cont > 4:
            off = struct.unpack("<I", bruto)[0]
            bruto = d[off:off + tam[tipo] * cont]
        et[cod] = struct.unpack("<" + fmt[tipo] * cont, bruto[:tam[tipo] * cont])
    nx, ny = et[256][0], et[257][0]
    off, cnt = et[273][0], et[279][0]
    import numpy as np
    v = torch.from_numpy(np.frombuffer(d[off:off + cnt], dtype="<f4").reshape(ny, nx).astype("float64"))
    return Grade(v, et[33922][3], et[33922][4], et[33550][0])


def exportar_campos(campos: dict, pasta, formatos=("csv",), passo: float | None = None, escala: float = 1.0,
                    variante: int = 0) -> list[str]:
    """Grava cada campo {"modulo.campo": Campo} nos formatos pedidos; devolve os caminhos gravados.
    PNG e GeoTIFF: só a variante `variante`, em planta."""
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    feitos = []
    for nome, c in campos.items():
        base = pasta / nome.replace(".", "_")
        if "csv" in formatos:
            feitos.append(str(campo_csv(c, base.with_suffix(".csv"), escala)))
        if {"png", "geotiff"} & set(formatos):
            if not bool((c.variante == variante).any()):
                continue
            g = grade(c, passo, variante)
            if "png" in formatos:
                feitos.append(str(grade_png(g, base.with_suffix(".png"))))
            if "geotiff" in formatos:
                feitos.append(str(grade_geotiff(g, base.with_suffix(".tif"))))
    return feitos
