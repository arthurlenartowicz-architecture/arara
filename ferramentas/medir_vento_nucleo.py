"""Velocidade (MLUPS) e memória do núcleo LBM próprio (5a2, opção B).

Uso: .venv\\Scripts\\python.exe ferramentas\\medir_vento_nucleo.py
"""
import time

import numpy as np
import warp as wp

from arara.modulos.vento.nucleo import Contornos, Simulacao

FORMA = (320, 160, 160)                  # 8,2 M células
PASSOS = 400


def medir(contornos: Contornos, cs: float) -> dict:
    sim = Simulacao(FORMA, 1e-4, contornos=contornos, cs=cs)
    if contornos.x == "tunel":
        u = np.zeros((3, FORMA[1], FORMA[2]), dtype=np.float32)
        u[0] = 0.05
        sim.impor_entrada(u)
    sim.iniciar(u=(0.05, 0.0, 0.0))
    sim.avancar(100)                     # aquece (compila e captura os grafos)
    wp.synchronize_device(sim.disp)
    t = time.perf_counter()
    sim.avancar(PASSOS)
    wp.synchronize_device(sim.disp)
    dt = time.perf_counter() - t
    assert np.isfinite(sim.velocidade()).all()
    return {"mlups": sim.celulas * PASSOS / dt / 1e6, "bytes": sim.bytes_por_celula()}


if __name__ == "__main__":
    casos = {
        "periódico, BGK": (Contornos(chao="tensao", topo="tensao"), 0.0),
        "periódico, Smagorinsky": (Contornos(chao="tensao", topo="tensao"), 0.10),
        "túnel, Smagorinsky": (Contornos(x="tunel", chao="tensao", topo="tensao"), 0.10),
    }
    for nome, (c, cs) in casos.items():
        r = medir(c, cs)
        print(f"{nome:24s} {r['mlups']:6.0f} MLUPS  {r['bytes']:.0f} B/célula  "
              f"AIJ b/20 (85 M células): {85e6 * r['bytes'] / 2**30:.1f} GiB só do LBM")
