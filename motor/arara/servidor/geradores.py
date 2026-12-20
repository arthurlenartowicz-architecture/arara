"""Geradores nativos (4f5): o servidor monta a geometria de cada variante, sem o Grasshopper.

Cada gerador tem um catálogo de parâmetros (faixa e valor padrão). No `/iniciar` com
`"gerador"`, os parâmetros listados em `parametros` formam o genoma (com as faixas de lá); os
outros ficam no valor de `fixos` ou, sem ele, no padrão do catálogo.

Padrões do prédio = sala de exemplo do GH (`plugin/grasshopper/sala_exemplo.py`): 6 × 12 × 3 m,
janela norte 40%; genoma da sala = janela_N/L/S/O (0 a 0,8, 2 casas) e rotacao_graus (−45 a 45,
inteiro). Assim o mesmo genoma dá a mesma geometria nos dois modos (GH e nativo).
"""
from __future__ import annotations

import numpy as np
import torch

from arara.servidor import protocolo as pr


def _c(nome, minimo, maximo, casas, padrao, descricao):
    return dict(nome=nome, tipo="continuo", minimo=minimo, maximo=maximo, casas=casas,
                padrao=padrao, descricao=descricao)


def _i(nome, minimo, maximo, padrao, descricao):
    return dict(nome=nome, tipo="inteiro", minimo=minimo, maximo=maximo, padrao=padrao,
                descricao=descricao)


# 4g5: genes de construção (ids da biblioteca de materiais); "padrao" = padrão da biblioteca
GENES_CONSTRUCAO = {"construcao_parede": "parede", "construcao_cobertura": "cobertura",
                    "construcao_piso_solo": "piso_solo", "construcao_piso_interno": "piso_interno",
                    "vidro": "vidro"}


# 4g3: parede própria por fachada (orientação da normal: N, L, S, O); "padrao" = a construcao_parede
GENES_FACHADA = {f"construcao_parede_{o}": o for o in ("N", "L", "S", "O")}


def _genes_construcao() -> list[dict]:
    from arara.nucleo.materiais import Biblioteca
    bib = Biblioteca.carregar()
    r = []
    for nome, el in GENES_CONSTRUCAO.items():
        # as ASHRAE (EUA) ficam fora do gene: sem absortância nem fator de carbono (dá para usá-las
        # por materiais.construcoes); as honeybee_* ficam (são as da 4b/4d)
        ids = bib.vidros() if el == "vidro" else [i for i in bib.construcoes(el)
                                                  if not i.startswith("ashrae")]
        r.append(dict(nome=nome, tipo="categorico", opcoes=["padrao", *ids], padrao="padrao",
                      descricao=f"{el}: id da biblioteca de materiais (nucleo/materiais.json); "
                                "'padrao' = o padrão da biblioteca" +
                                (" (vidro de antes, FS da variante)" if el == "vidro" else
                                 " (construção brasileira)")))
    paredes = r[0]["opcoes"]
    for nome, o in GENES_FACHADA.items():
        r.append(dict(nome=nome, tipo="categorico", opcoes=list(paredes), padrao="padrao",
                      descricao=f"parede opaca da fachada {o} (4g3); 'padrao' = a de construcao_parede"))
    return r


def _catalogo() -> dict:
    from arara.modulos.estrutura.prototipos import TUBOS
    fachadas = (("N", "norte"), ("L", "leste"), ("S", "sul"), ("O", "oeste"))
    return {
        "predio": dict(
            titulo="Prédio (sala em caixa)",
            descricao="Sala/pavimento em caixa com uma janela centrada por fachada "
                      "(nucleo.prototipos.predio); contexto e entorno vêm em 'fixas'.",
            objeto="malhas", fixas=["contexto", "entorno"], genoma_padrao=[
                "janela_N", "janela_L", "janela_S", "janela_O", "rotacao_graus"],
            parametros=[*[_c(f"janela_{f}", 0.0, 0.8, 2, 0.4 if f == "N" else 0.0,
                             f"razão janela/parede da fachada {n}") for f, n in fachadas],
                        _i("rotacao_graus", -45, 45, 0, "graus, anti-horário visto de cima, em "
                                                        "torno da origem"),
                        _c("largura", 2.0, 40.0, 2, 6.0, "m, ao longo de x (antes de girar)"),
                        _c("profundidade", 2.0, 40.0, 2, 12.0, "m, ao longo de y (antes de girar)"),
                        _c("altura", 2.4, 8.0, 2, 3.0, "m, pé-direito"),
                        _c("origem_x", -500.0, 500.0, 2, 0.0, "m, deslocamento depois de girar"),
                        _c("origem_y", -500.0, 500.0, 2, 0.0, "m, deslocamento depois de girar"),
                        *_genes_construcao()]),
        "trelica": dict(
            titulo="Treliça Pratt",
            descricao="Treliça plana biapoiada no plano xz, carga em cada nó do banzo inferior "
                      "(modulos.estrutura.prototipos.trelica_pratt).",
            objeto="estrutura", fixas=[], genoma_padrao=["altura", "n_paineis", "secao"],
            parametros=[_c("altura", 0.5, 4.0, 2, 1.5, "m, entre os banzos"),
                        _i("n_paineis", 2, 16, 6, "nº de painéis"),
                        dict(nome="secao", tipo="categorico", opcoes=list(TUBOS),
                             padrao="RO114.3/4", descricao="tubo circular (D/t em mm), "
                                                           "a mesma em todas as barras"),
                        _c("vao", 2.0, 60.0, 2, 12.0, "m"),
                        _c("carga", 0.0, 100.0, 2, 10.0, "kN em cada nó do banzo inferior")]),
    }


CATALOGO = _catalogo()


def _valor(desc: dict, v):
    """Valor de `fixos` no tipo do parâmetro."""
    if desc["tipo"] == "categorico":
        if str(v) not in desc["opcoes"]:
            raise pr.ErroProtocolo(f"{desc['nome']}: {v!r} não é uma das opções {desc['opcoes']}")
        return str(v)
    try:
        if desc["tipo"] == "inteiro":
            return int(round(float(v)))
        return float(v)
    except (TypeError, ValueError):
        raise pr.ErroProtocolo(f"{desc['nome']}: valor inválido {v!r}") from None


def _por_fachada(v, escolha: dict) -> None:
    """4g3: construção da fachada opaca pela orientação da normal de cada face."""
    from arara.modulos.termico.envoltoria import ORIENTACOES, orientacao
    from arara.nucleo.cena import CODIGO
    from arara.nucleo.geometria import normais_e_areas

    nrm = normais_e_areas(v.vertices.double(), v.faces)[0]
    ori = orientacao(nrm)
    ids, cf = [], torch.full((v.faces.shape[0],), -1, dtype=torch.long)
    fachada = v.rotulos == CODIGO["fachada"]
    for k, o in enumerate(ORIENTACOES):
        i = escolha.get(o, "padrao")
        if i == "padrao":
            continue
        if i not in ids:
            ids.append(i)
        cf[fachada & (ori == k)] = ids.index(i)
    v.construcao_face, v.construcoes_face = cf, tuple(ids)


class Gerador:
    """Parâmetros (dict) → Variante (prédio) ou Estrutura (treliça), em metros.

    fixos: {nome: valor} dos parâmetros fora do genoma (o resto = padrão do catálogo).
    fixas: contexto/entorno já decodificados (`servico.Config.fixas`, unidades do modelo)."""

    def __init__(self, nome: str, fixos: dict | None = None, espaco=None, escala: float = 1.0,
                 materiais: dict | None = None, fixas: dict | None = None):
        if nome not in CATALOGO:
            raise pr.ErroProtocolo(f"gerador desconhecido {nome!r} (há: {sorted(CATALOGO)})")
        self.nome, self.escala = nome, float(escala)
        self.info = CATALOGO[nome]
        self.desc = {p["nome"]: p for p in self.info["parametros"]}
        fixos = dict(fixos or {})
        nomes_genoma = list(espaco.nomes) if espaco is not None else []
        for n in list(fixos) + nomes_genoma:
            if n not in self.desc:
                raise pr.ErroProtocolo(f"o gerador {nome!r} não tem o parâmetro {n!r} "
                                       f"(tem: {list(self.desc)})")
        for p in (espaco.parametros if espaco is not None else []):
            # 4g6: um categórico do genoma pode usar só parte das opções do catálogo (o painel
            # deixa escolher quais construções entram), nunca uma opção que o catálogo não tem
            opc = self.desc[p.nome].get("opcoes")
            if opc is not None and hasattr(p, "opcoes"):
                fora = [str(o) for o in p.opcoes if str(o) not in opc]
                if fora:
                    raise pr.ErroProtocolo(f"{p.nome}: {fora} não são opções do gerador {nome!r} "
                                           f"(há {opc})")
        self.valores = {n: d["padrao"] for n, d in self.desc.items()}
        self.valores.update({n: _valor(self.desc[n], v) for n, v in fixos.items()})
        self.rho, self.tau = pr.materiais_de(materiais)
        self.fs = ((materiais or {}).get("vidro") or {}).get("fs")
        self.tau_explicito = "tau" in ((materiais or {}).get("vidro") or {})
        self.construcoes = pr.construcoes_de(materiais) or {}
        self.acabamentos = pr.acabamentos_de(materiais)        # 4g4: {rótulo: acabamento}
        self.contexto, self.entorno = [], []
        if fixas:
            extra = set(fixas) - set(self.info["fixas"])
            if extra:
                raise pr.ErroProtocolo(f"'fixas' com {sorted(extra)}: o gerador {nome!r} aceita "
                                       f"{self.info['fixas'] or 'nenhuma'}")
            for rot, lista in fixas.items():
                destino = self.contexto if rot == "contexto" else self.entorno
                for m in lista:
                    destino.append((torch.from_numpy(np.asarray(m["vertices"], np.float64) * self.escala),
                                    torch.from_numpy(np.asarray(m["faces"], np.int64))))

    def _params(self, p: dict) -> dict:
        q = dict(self.valores)
        for n, v in p.items():
            if n not in self.desc:
                raise pr.ErroProtocolo(f"o gerador {self.nome!r} não tem o parâmetro {n!r}")
            q[n] = v
        return q

    def __call__(self, p: dict, com_fixas: bool = True):
        q = self._params(p)
        if self.nome == "trelica":
            from arara.modulos.estrutura.prototipos import trelica_pratt_de
            q["n_paineis"] = int(q["n_paineis"])
            return trelica_pratt_de(q)
        from arara.nucleo.prototipos import predio_de
        origem = (float(q.pop("origem_x")), float(q.pop("origem_y")))
        cons = dict(self.construcoes)
        for nome, el in GENES_CONSTRUCAO.items():
            i = str(q.pop(nome, "padrao"))
            if i != "padrao":
                cons[el] = i
        por_fachada = {o: str(q.pop(nome, "padrao")) for nome, o in GENES_FACHADA.items()}
        tau, fs = self.tau, self.fs
        if "vidro" in cons:          # vidro da biblioteca: τ visível e FS dele (tau/fs explícitos mandam)
            from arara.modulos.termico import rc
            vb = rc._biblioteca().vidro(cons["vidro"])
            tau = self.tau if self.tau_explicito else vb.tau_vis
            fs = self.fs if self.fs is not None else vb.FS
        v = predio_de(q, origem=origem, tau_vidro=tau, rho=self.rho,
                      contexto=self.contexto if com_fixas else (),
                      entorno=self.entorno if com_fixas else ())
        if fs is not None:
            v.fator_solar = float(fs)
        v.construcoes = cons or None
        if any(i != "padrao" for i in por_fachada.values()):
            _por_fachada(v, por_fachada)
        if self.acabamentos:
            from arara.nucleo.cena import CODIGO
            ids = list(dict.fromkeys(self.acabamentos.values()))
            af = torch.full((v.faces.shape[0],), -1, dtype=torch.long)
            for rot, i in self.acabamentos.items():
                af[v.rotulos == CODIGO[rot]] = ids.index(i)
            v.acabamento_face, v.acabamentos_face = af, tuple(ids)
        return v

    def exportar(self, p: dict):
        """Para o resultado.json: sem contexto/entorno (como no modo GH)."""
        return self(p, com_fixas=False)

    def protocolo(self, p: dict) -> dict:
        """Geometria no formato do protocolo, nas unidades do modelo (÷ escala), sem as fixas:
        é o que o Rhino desenha (POST /gerar)."""
        obj = self(p, com_fixas=False)
        if self.nome == "trelica":
            d = pr.estrutura_para_dict(obj)
            d["barras"] = (np.asarray(d["barras"]) / self.escala).tolist()
            for g in d["apoios"] + d["cargas"]:
                g["pontos"] = (np.asarray(g["pontos"]) / self.escala).tolist()
            d["secao"] = self._params(p)["secao"]
            return {"estrutura": d}
        obj.vertices = obj.vertices / self.escala
        return {"malhas": pr.malhas_de_variante(obj)}


def catalogo() -> dict:
    """GET /geradores."""
    return dict(versao=pr.VERSAO, geradores=CATALOGO)
