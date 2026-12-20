"""Biblioteca de materiais e construções (etapa 4g1).

Lê `materiais.json` (ao lado deste arquivo, ou outro com `Biblioteca.carregar(caminho)`) e
calcula as propriedades térmicas de cada construção, sem GPU e só com a biblioteca padrão:

  NBR 15220-2:2005  resistência Rt, transmitância U, capacidade térmica CT (método das seções
                    para componentes heterogêneos), atraso térmico φ (expressões 11 a 15) e
                    fator solar de opacos FSo = 100·U·α·Rse
  ISO 13786         propriedades dinâmicas pelo método matricial com período de 24 h: fator de
                    decremento f, atraso do fluxo, admitância interna e capacidade interna κ1

Unidades: λ W/(m·K), ρ kg/m³, c J/(kg·K), espessura m, R m²·K/W, U W/(m²·K), CT e κ em
kJ/(m²·K), atraso em horas. Camadas sempre de FORA para DENTRO.

Três formas de descrever uma construção no JSON:
  camadas      homogênea (camadas paralelas às faces)
  secoes       heterogênea (bloco, tijolo com juntas): seções em paralelo, cada uma com a
               sua área e as suas camadas; R e CT pela média harmônica ponderada pela área
               (NBR 15220-2, item 4.2; CT da mesma forma, como no Anexo C)
  equivalente  U e CT publicados (catálogo) + núcleo e revestimentos reais → camadas
               equivalentes pelo método de Weber et al. (2017, LabEEE): o núcleo vira duas
               faces do material do bloco com a capacidade que falta e uma câmara com a
               resistência que falta (preserva U e CT)
"""
from __future__ import annotations

import cmath
import copy
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

ARQUIVO = Path(__file__).with_name("materiais.json")
TIPOS = ("parede", "cobertura", "piso_solo", "piso_interno")
# sentido do fluxo usado no U de cada tipo (o da NBR 15575 e do catálogo do LabEEE: cobertura
# no verão = descendente)
FLUXO = {"parede": "horizontal", "cobertura": "descendente", "piso_solo": "descendente",
         "piso_interno": "descendente"}
PERIODO_H = 24.0


class ErroMaterial(ValueError):
    pass


@dataclass
class Camada:
    """Uma camada homogênea. Câmara de ar: `r` fixo e sem massa (λ = ρ = c = 0)."""
    e: float
    lam: float = 0.0
    rho: float = 0.0
    c: float = 0.0
    r: float | None = None      # câmara de ar (ou camada só resistiva)
    nome: str = ""
    material: str = ""          # id do material na biblioteca ("" = camada avulsa ou câmara)

    @property
    def resistencia(self) -> float:
        return self.r if self.r is not None else self.e / self.lam

    @property
    def capacidade(self) -> float:
        """kJ/(m²·K)."""
        return self.e * self.rho * self.c / 1000.0

    @property
    def camara(self) -> bool:
        return self.r is not None


@dataclass
class Secao:
    area: float
    camadas: list[Camada]

    @property
    def resistencia(self) -> float:
        return sum(c.resistencia for c in self.camadas)

    @property
    def capacidade(self) -> float:
        return sum(c.capacidade for c in self.camadas)


def _harmonica(secoes: list[Secao], valor) -> float:
    a = sum(s.area for s in secoes)
    return a / sum(s.area / valor(s) for s in secoes)


@dataclass
class Vidro:
    id: str
    nome: str
    U: float
    FS: float
    tau_vis: float
    rho_vis: float | None = None
    fonte: str = ""
    a_conferir: bool = False
    tau_sol: float | None = None


@dataclass
class Construcao:
    id: str
    nome: str
    tipo: str
    secoes: list[Secao]
    rsi: dict
    rse: float
    alfa_ext: float | None = None
    epsilon_ext: float | None = None
    alfa_int: float | None = None
    fonte: str = ""
    referencia: dict = field(default_factory=dict)
    _homogeneas: list[Camada] | None = None   # já pronta (forma "equivalente")

    # ------------------------------------------------------------ NBR 15220-2 (regime permanente)
    def resistencia_termica(self) -> float:
        """Rt (superfície a superfície), m²·K/W."""
        return _harmonica(self.secoes, lambda s: s.resistencia)

    def resistencia_total(self, fluxo: str | None = None) -> float:
        return self.rsi[fluxo or FLUXO[self.tipo]] + self.resistencia_termica() + self.rse

    def transmitancia(self, fluxo: str | None = None) -> float:
        """U, W/(m²·K), com Rsi do sentido do fluxo (padrão do tipo) e Rse."""
        return 1.0 / self.resistencia_total(fluxo)

    def capacidade_termica(self) -> float:
        """CT, kJ/(m²·K)."""
        return _harmonica(self.secoes, lambda s: s.capacidade)

    def _camada_externa(self) -> Camada:
        """A camada externa das expressões 13–15: 1ª camada com massa da seção de maior área."""
        s = max(self.secoes, key=lambda s: s.area)
        for c in s.camadas:
            if not c.camara:
                return c
        raise ErroMaterial(f"{self.id}: sem camada com massa")

    def atraso_nbr(self) -> float:
        """Atraso térmico φ (h) da NBR 15220-2:2005: expressão 10/11 para um material só, 12 a
        15 para várias camadas (B2 negativo vale zero)."""
        rt, ct = self.resistencia_termica(), self.capacidade_termica()
        materiais = {(c.lam, c.rho, c.c) for s in self.secoes for c in s.camadas if not c.camara}
        if len(materiais) == 1 and all(not c.camara for s in self.secoes for c in s.camadas):
            return 0.7284 * math.sqrt(rt * ct)   # = 1,382·e·√(ρc/3,6λ) (expressão 10)
        ext = self._camada_externa()
        b0 = ct - ext.capacidade
        b1 = 0.226 * b0 / rt
        lrc = ext.lam * ext.rho * ext.c / 1000.0      # c em kJ/(kg·K), como na norma
        r_ext = ext.resistencia
        b2 = max(0.0, 0.205 * lrc / rt * (r_ext - (rt - r_ext) / 10.0))
        return 1.382 * rt * math.sqrt(max(b1 + b2, 0.0))

    def fator_solar_opaco(self, alfa: float | None = None) -> float:
        """FSo (%) = 100·U·α·Rse (NBR 15220-2:2005)."""
        a = self.alfa_ext if alfa is None else alfa
        if a is None:
            raise ErroMaterial(f"{self.id}: sem absortância externa")
        return 100.0 * self.transmitancia() * a * self.rse

    # ------------------------------------------------------------ camadas para o modelo RC
    def camadas_homogeneas(self) -> list[Camada]:
        """Camadas homogêneas com o mesmo Rt e a mesma CT (o que o modelo RC usa).

        Homogênea: as próprias. Equivalente: as do método de Weber. Seções: as camadas da
        seção de maior área com λ multiplicado e ρ·c multiplicado por fatores únicos, de modo
        que Σ R = Rt e Σ C = CT (mantém a ordem e a posição da massa)."""
        if self._homogeneas is not None:
            return [copy.copy(c) for c in self._homogeneas]
        if len(self.secoes) == 1:
            return [copy.copy(c) for c in self.secoes[0].camadas]
        base = max(self.secoes, key=lambda s: s.area)
        kr = self.resistencia_termica() / base.resistencia
        kc = self.capacidade_termica() / base.capacidade
        saida = []
        for c in base.camadas:
            n = copy.copy(c)
            if n.camara:
                n.r = c.r * kr
            else:
                n.lam = c.lam / kr
                n.rho = c.rho * kc
            saida.append(n)
        return saida

    # ------------------------------------------------------------ ISO 13786 (regime periódico)
    def matriz_iso13786(self, periodo_h: float = PERIODO_H, fluxo: str | None = None):
        """Matriz de transferência 2×2 (complexa) que leva (θ, q) do ar externo ao ar interno."""
        t = periodo_h * 3600.0
        m = _resistiva(self.rse)
        for c in self.camadas_homogeneas():
            if c.camara or c.rho * c.c <= 0:
                z = _resistiva(c.resistencia)
            else:
                delta = math.sqrt(c.lam * t / (math.pi * c.rho * c.c))
                k = (1 + 1j) * c.e / delta
                ch, sh = cmath.cosh(k), cmath.sinh(k)
                z = ((ch, -delta / (c.lam * (1 + 1j)) * sh),
                     (-c.lam * (1 + 1j) / delta * sh, ch))
            m = _mult(z, m)
        return _mult(_resistiva(self.rsi[fluxo or FLUXO[self.tipo]]), m)

    def iso13786(self, periodo_h: float = PERIODO_H, fluxo: str | None = None) -> dict:
        """f (fator de decremento), atraso (h, do pico externo ao pico do fluxo interno),
        admitância interna |Y11| (W/m²K) e capacidade interna κ1 (kJ/m²K)."""
        z = self.matriz_iso13786(periodo_h, fluxo)
        z11, z12, z22 = z[0][0], z[0][1], z[1][1]
        y12 = -1.0 / z12                       # transmitância periódica
        y_int = -z22 / z12                     # admitância do lado interno
        u = self.transmitancia(fluxo)
        atraso = (-cmath.phase(y12) * periodo_h / (2 * math.pi)) % periodo_h
        t = periodo_h * 3600.0
        kappa = t / (2 * math.pi) * abs((z22 - 1) / z12) / 1000.0
        return {"decremento": abs(y12) / u, "atraso": atraso, "transmitancia_periodica": abs(y12),
                "admitancia_int": abs(y_int), "kappa_int": kappa}

    def massas(self) -> dict[str, float]:
        """kg/m² por material da biblioteca (4g5, carbono): média das seções ponderada pela área
        (massa é aditiva, não harmônica). O modelo equivalente preserva a CT com o c do material,
        logo preserva a massa do bloco. Camada avulsa (sem id de material) entra como ""."""
        a_tot = sum(s.area for s in self.secoes)
        r: dict[str, float] = {}
        for s in self.secoes:
            for c in s.camadas:
                if c.camara or c.rho <= 0:
                    continue
                r[c.material] = r.get(c.material, 0.0) + c.e * c.rho * s.area / a_tot
        return r

    def resumo(self) -> dict:
        r = {"id": self.id, "nome": self.nome, "tipo": self.tipo, "U": self.transmitancia(),
             "CT": self.capacidade_termica(), "Rt": self.resistencia_termica(),
             "atraso_nbr": self.atraso_nbr(), "alfa_ext": self.alfa_ext,
             "epsilon_ext": self.epsilon_ext, "alfa_int": self.alfa_int, "fonte": self.fonte}
        iso = self.iso13786()
        r.update({"decremento": iso["decremento"], "atraso_iso": iso["atraso"],
                  "kappa_int": iso["kappa_int"]})
        if self.alfa_ext is not None:
            r["FSo"] = self.fator_solar_opaco()
        return r


def _resistiva(r: float):
    return ((1.0 + 0j, -r + 0j), (0j, 1.0 + 0j))


def _mult(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(2)) for j in range(2)) for i in range(2))


# ---------------------------------------------------------------- biblioteca
class Biblioteca:
    def __init__(self, dados: dict):
        self.dados = dados
        self.materiais = {k: v for k, v in dados["materiais"].items() if not k.startswith("_")}
        self.acabamentos = {k: v for k, v in dados["acabamentos"].items() if not k.startswith("_")}
        self._construcoes = {k: v for k, v in dados["construcoes"].items() if not k.startswith("_")}
        self.camaras = dados["camaras_de_ar"]
        rs = dados["resistencias_superficiais"]
        self.rsi, self.rse = dict(rs["rsi"]), float(rs["rse"])
        self.padroes = {k: v for k, v in dados["padroes"].items() if not k.startswith("_")}
        self._vidros = {k: v for k, v in dados["vidros"].items() if not k.startswith("_")}

    @staticmethod
    def carregar(caminho: str | Path | None = None) -> "Biblioteca":
        """Lê o JSON e os arquivos de `incluir` (mesma pasta). Em caso de id repetido vale o
        do arquivo principal."""
        caminho = Path(caminho or ARQUIVO)
        with open(caminho, encoding="utf-8") as f:
            dados = json.load(f)
        for extra in dados.get("incluir", []):
            with open(caminho.with_name(extra), encoding="utf-8") as f:
                e = json.load(f)
            for secao in ("materiais", "acabamentos", "construcoes", "vidros"):
                dados.setdefault(secao, {})
                dados[secao] = {**e.get(secao, {}), **dados[secao]}
        return Biblioteca(dados)

    def superficie(self, i: str) -> dict:
        """Propriedades da pele `i` (onda 1, funções do Jifto): alfa (absortância solar), epsilon
        (emissividade), rho_solo (refletância solar; sem ela 1 − α), e, quando a fonte dá, C_escoamento
        (método racional) e G_solo (ISO 9613-2). Ausente = None."""
        if i not in self.acabamentos:
            raise ErroMaterial(f"acabamento desconhecido {i!r} (há {sorted(self.acabamentos)})")
        a = self.acabamentos[i]
        alfa = float(a["alfa"])
        opc = lambda k: None if a.get(k) is None else float(a[k])   # noqa: E731
        return {"alfa": alfa, "epsilon": float(a.get("epsilon", 0.9)),
                "rho_solo": float(a.get("rho_solo", 1.0 - alfa)),
                "C_escoamento": opc("C_escoamento"), "G_solo": opc("G_solo")}

    # ids
    def construcoes(self, tipo: str | None = None) -> list[str]:
        return [k for k, v in self._construcoes.items() if tipo is None or v["tipo"] == tipo]

    def vidros(self) -> list[str]:
        return list(self._vidros)

    def padrao(self, elemento: str):
        """Construção (ou Vidro) padrão do elemento: parede, cobertura, piso_solo, piso_interno, vidro."""
        i = self.padroes[elemento]
        return self.vidro(i) if elemento == "vidro" else self.construcao(i)

    def vidro(self, i: str) -> Vidro:
        if i not in self._vidros:
            raise ErroMaterial(f"vidro desconhecido {i!r} (há {sorted(self._vidros)})")
        d = self._vidros[i]
        return Vidro(i, d["nome"], float(d["U"]), float(d["FS"]), float(d["tau_vis"]),
                     d.get("rho_vis"), d.get("fonte", ""), bool(d.get("a_conferir", False)),
                     d.get("tau_sol"))

    def r_camara(self, e: float, emissividade: str, fluxo: str) -> float:
        """Resistência da câmara de ar não ventilada (NBR 15220-2:2005 Tab. B.1)."""
        faixa = 0 if e <= 0.02 else 1 if e <= 0.05 else 2
        return float(self.camaras[emissividade][fluxo][faixa])

    def camada(self, d: dict, fluxo: str) -> Camada:
        if "camara" in d:
            e = float(d["camara"])
            return Camada(e, r=self.r_camara(e, d.get("emissividade", "alta"), fluxo), nome="câmara de ar")
        if "material" in d:
            m = d["material"]
            if m not in self.materiais:
                raise ErroMaterial(f"material desconhecido {m!r}")
            p = self.materiais[m]
            if "R" in p:      # material só resistivo (câmara, manta fina): R fixo, sem massa
                return Camada(float(d.get("e", 0.0)), r=float(p["R"]), nome=m, material=m)
            return Camada(float(d["e"]), float(p["lambda"]), float(p["rho"]), float(p["c"]), nome=m,
                          material=m)
        return Camada(float(d["e"]), float(d["lambda"]), float(d["rho"]), float(d["c"]),
                      nome=d.get("nome", "camada"))

    def construcao(self, i: str) -> Construcao:
        if i not in self._construcoes:
            raise ErroMaterial(f"construção desconhecida {i!r} (há {sorted(self._construcoes)})")
        d = self._construcoes[i]
        tipo = d["tipo"]
        if tipo not in TIPOS:
            raise ErroMaterial(f"{i}: tipo {tipo!r} (use {TIPOS})")
        fluxo = FLUXO[tipo]
        homog = None
        if "camadas" in d:
            secoes = [Secao(1.0, [self.camada(c, fluxo) for c in d["camadas"]])]
        elif "secoes" in d:
            secoes = [Secao(float(s["area"]), [self.camada(c, fluxo) for c in s["camadas"]])
                      for s in d["secoes"]]
        elif "equivalente" in d:
            homog = self._equivalente(i, d, fluxo)
            secoes = [Secao(1.0, homog)]
        else:
            raise ErroMaterial(f"{i}: precisa de 'camadas', 'secoes' ou 'equivalente'")
        ae = self.acabamentos.get(d.get("acabamento_ext")) if d.get("acabamento_ext") else None
        ai = self.acabamentos.get(d.get("acabamento_int")) if d.get("acabamento_int") else None
        for k in ("acabamento_ext", "acabamento_int"):
            if d.get(k) and d[k] not in self.acabamentos:
                raise ErroMaterial(f"{i}: acabamento desconhecido {d[k]!r}")
        alfa_ext = d.get("alfa_ext", ae["alfa"] if ae else None)
        eps_ext = float(ae["epsilon"]) if ae else 0.9
        if ae is None:   # sem acabamento: absortâncias do material externo, se houver (ASHRAE)
            m0 = next((self.materiais.get(c.get("material")) for c in (d.get("camadas") or [])
                       if "material" in c), None) or {}
            alfa_ext = d.get("alfa_ext", m0.get("alfa"))
            eps_ext = float(m0.get("epsilon", 0.9))
        return Construcao(i, d.get("nome", i), tipo, secoes, self.rsi, self.rse,
                          None if alfa_ext is None else float(alfa_ext),
                          eps_ext,
                          float(ai["alfa"]) if ai else None, d.get("fonte", ""),
                          dict(d.get("referencia", {})), homog)

    def _equivalente(self, i: str, d: dict, fluxo: str) -> list[Camada]:
        eq = d["equivalente"]
        ext = [self.camada(c, fluxo) for c in d.get("camadas_ext", [])]
        inn = [self.camada(c, fluxo) for c in d.get("camadas_int", [])]
        m = self.materiais[eq["nucleo"]]
        lam, rho, c = float(m["lambda"]), float(m["rho"]), float(m["c"])
        esp = float(eq["espessura"])
        r_comp = 1.0 / float(eq["U"]) - self.rsi[fluxo] - self.rse
        r_nuc = r_comp - sum(x.resistencia for x in ext + inn)
        c_nuc = float(eq["CT"]) - sum(x.capacidade for x in ext + inn)
        e_face = c_nuc * 1000.0 / (2 * rho * c)
        r_cam = r_nuc - 2 * e_face / lam
        if c_nuc <= 0 or r_nuc <= 0:
            raise ErroMaterial(f"{i}: U e CT incompatíveis com o núcleo e os revestimentos")
        if 2 * e_face >= esp or r_cam <= 0:
            # núcleo maciço (sem furos para virar câmara): uma camada com λ e ρ ajustados
            rho_eq = c_nuc * 1000.0 / (c * esp)
            if rho_eq > 1.5 * rho:   # mais massa do que cabe no núcleo: U e CT não combinam
                raise ErroMaterial(f"{i}: CT grande demais para o núcleo de {esp} m de {eq['nucleo']}")
            nuc = Camada(esp, esp / r_nuc, rho_eq, c, nome=f"{eq['nucleo']} (equivalente)",
                         material=eq["nucleo"])
            return ext + [nuc] + inn
        face = Camada(e_face, lam, rho, c, nome=f"{eq['nucleo']} (equivalente)", material=eq["nucleo"])
        return ext + [face, Camada(esp - 2 * e_face, r=r_cam, nome="câmara equivalente"),
                      copy.copy(face)] + inn
