"""4f5: mede a sala de exemplo 48 × 20 no modo nativo (o servidor gera e avalia, sem o GH).

Mesmo problema da medição pelo GH (4c: 20,3 s; 3b: 19,2 s): sala 6 × 12 × 3 m com a torre ao
norte como contexto, genoma janela_N/L/S/O (0–0,8, 2 casas) + rotacao_graus (−45 a 45,
inteiro), DA × UDI × ASE no nível rápido, NSGA-III 48 × 20, semente 0.

    .venv\\Scripts\\python.exe scripts\\medir_nativo.py [--semente 0]
"""
import argparse
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(RAIZ))

from otimiza.nucleo.geometria import caixa  # noqa: E402
from otimiza.nucleo.prototipos import predio_de  # noqa: E402
from otimiza.servidor import protocolo as pr  # noqa: E402
from otimiza.servidor.servico import Servico, esperar  # noqa: E402

SALA = [dict(nome=f"janela_{f}", tipo="continuo", minimo=0.0, maximo=0.8, casas=2) for f in "NLSO"] \
    + [dict(nome="rotacao_graus", tipo="inteiro", minimo=-45, maximo=45)]
PROBLEMA = ["max sol_luz.da", "max sol_luz.udi", "sol_luz.ase"]


def rodar(sv, populacao, geracoes, semente, fixas, saida):
    sv.iniciar(dict(gerador="predio", parametros=SALA, problema=PROBLEMA, nivel="rapido",
                    populacao=populacao, geracoes=geracoes, semente=semente, fixas=fixas,
                    caso="sala_nativo", saida=str(saida)))
    o = sv.otim
    while o.estado in ("gerando", "avaliando"):
        esperar(o)
        time.sleep(0.002)
    if o.estado != "fim":
        raise SystemExit(o.erro)
    return o


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--semente", type=int, default=0)
    a = ap.parse_args()
    ctx = pr.malhas_de_variante(predio_de({}, contexto=[caixa(-10, 14, 0, 16, 24, 30)]))["contexto"]
    fixas = {"malhas": {"contexto": ctx}}
    sv = Servico()
    t0 = time.perf_counter()
    rodar(sv, 8, 1, 99, fixas, RAIZ / "resultados" / "sala_nativo_aquecer")   # carga da GPU/céu
    print(f"aquecimento (1ª chamada da GPU e matrizes do céu): {time.perf_counter() - t0:.1f} s")
    o = rodar(sv, 48, 20, a.semente, fixas, RAIZ / "resultados" / "sala_nativo")
    t = o.tempos()
    print(f"sala 48 × 20 nativo: {t['tempo_total_s']:.2f} s ({o.estado_dict()['avaliacoes']} avaliações, "
          f"{t['variantes_geradas']} geradas)")
    print(f"  gerar {1000 * t['tempo_cliente_s_por_variante']:.2f} ms/variante · "
          f"GPU {1000 * t['tempo_gpu_s_por_variante']:.2f} ms/variante · GPU total {t['tempo_gpu_s']:.2f} s")
    print(f"  via GH (4c): 20,3 s → {20.3 / t['tempo_total_s']:.1f}× mais rápido")
    sv.encerrar()


if __name__ == "__main__":
    main()
