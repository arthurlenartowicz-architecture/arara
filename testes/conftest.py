from pathlib import Path

import pytest
import torch

from arara.caminhos import EPW

DIAS_MES = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
CABECALHO = [
    "LOCATION,Cidade Teste,SP,BRA,Sintetico,000000,-23.55,-46.63,-3.0,760.0",
    "DESIGN CONDITIONS,0",
    "TYPICAL/EXTREME PERIODS,0",
    "GROUND TEMPERATURES,0",
    "HOLIDAYS/DAYLIGHT SAVINGS,No,0,0,0",
    "COMMENTS 1,arquivo sintetico para testes",
    "COMMENTS 2,",
    "DATA PERIODS,1,1,Data,Sunday, 1/ 1,12/31",
]


def escrever_epw_sintetico(caminho: Path, n_linhas: int = 8760) -> Path:
    """EPW falso com valores conhecidos: temperatura = (i % 400) / 10, GHI = i % 1000."""
    linhas = list(CABECALHO)
    i = 0
    for m, n_dias in enumerate(DIAS_MES, start=1):
        for d in range(1, n_dias + 1):
            for h in range(1, 25):
                if i >= n_linhas:
                    break
                campos = ["0"] * 35
                campos[0:6] = ["1999", str(m), str(d), str(h), "60", "?9?9?9?9E0"]
                campos[6] = f"{(i % 400) / 10:.1f}"
                campos[13] = str(i % 1000)
                linhas.append(",".join(campos))
                i += 1
    caminho.write_text("\n".join(linhas) + "\n", encoding="latin-1")
    return caminho


@pytest.fixture
def epw_sintetico(tmp_path):
    return escrever_epw_sintetico(tmp_path / "teste.epw")


PASTA_EPW = EPW
EPWS_REAIS = sorted(PASTA_EPW.glob("*.epw"))
precisa_gpu = pytest.mark.skipif(not torch.cuda.is_available(), reason="precisa de GPU com CUDA")


def epw_real():
    """Procura o clima só no teste que o consome, sem impedir a coleta do arquivo."""
    arquivos = sorted(PASTA_EPW.rglob("*.epw"))
    if not arquivos:
        pytest.skip("sem EPW real em dados/epw")
    return arquivos[0]


@pytest.fixture
def piso_infinito():
    """Piso de 4 km, centrado na origem. Triângulos de 4 km perdem precisão na interseção em FP32."""
    from arara.nucleo.geometria import juntar, retangulo
    faixa = range(-2000, 2000, 1000)
    return juntar(*(retangulo(x, y, x + 1000, y + 1000) for x in faixa for y in faixa))


@pytest.fixture
def tunel_sem_simulacao(monkeypatch):
    """Testes com campos simulados de antemão só precisam montar a geometria."""
    if not torch.cuda.is_available():
        from functools import partial
        from arara.modulos.vento import dominio
        monkeypatch.setattr(dominio, "montar_tunel", partial(dominio.montar_tunel, device="cpu"))
