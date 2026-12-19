#! python 2
# -*- coding: utf-8 -*-
"""Casa de exemplo com ambientes (conferência da 4e, módulo programa).

Planta retangular W × 8 m, pé-direito 3 m, paredes internas de 15 cm (vãos entre os pisos):
  faixa sul (profundidade f × 8): sala (60% da largura) | cozinha
  corredor de 1,2 m (piso sem nome = circulação)
  faixa norte: quarto | banheiro (metade cada)
Janela só na fachada sul (40%). A casa é girada em torno do canto sudoeste e posta em
(x0, 6) num lote de 24 × 30 m (o lote sai como curva, para o componente Lote).
Unidades do modelo: qualquer uma (a escala vai para o servidor).

ENTRADAS  largura (m), divisao (0,3 a 0,7), x0 (m), rotacao (graus)
SAÍDAS    fachada, vidro, cobertura, pisos (Breps), nomes (textos, na ordem dos pisos),
          circulacao (Brep), lote (curva)

`planta`, `posicionar` e as constantes também são usadas por ferramentas/conferir_programa.py
(conta à mão), por isso não dependem do Rhino.
"""
import math

PROFUNDIDADE, ALTURA = 8.0, 3.0
PAREDE, CORREDOR = 0.15, 1.2
Y0 = 6.0
LOTE = ((0.0, 0.0), (24.0, 0.0), (24.0, 30.0), (0.0, 30.0))


def planta(W, f):
    """{nome: (x0, y0, x1, y1)} em metros, coordenadas locais (antes de girar e mover)."""
    D, e, c = PROFUNDIDADE, PAREDE, CORREDOR
    yd = f * D
    a = 0.6 * W
    yq = yd + 2 * e + c
    return {"sala": (0.0, 0.0, a, yd), "cozinha": (a + e, 0.0, W, yd),
            "circulacao": (0.0, yd + e, W, yd + e + c),
            "quarto": (0.0, yq, W / 2 - e / 2, D), "banheiro": (W / 2 + e / 2, yq, W, D)}


def posicionar(x, y, x0, rotacao):
    """Ponto local → lote: gira em torno da origem e move para (x0, Y0)."""
    t = math.radians(rotacao)
    return (x0 + x * math.cos(t) - y * math.sin(t), Y0 + x * math.sin(t) + y * math.cos(t))


try:
    import Rhino
    import Rhino.Geometry as rg
except ImportError:      # fora do Rhino (conferidor): só as funções acima
    Rhino = None

if Rhino is not None and "largura" in globals():
    ESCALA = 1.0 / Rhino.RhinoMath.UnitScale(Rhino.RhinoDoc.ActiveDoc.ModelUnitSystem,
                                               Rhino.UnitSystem.Meters)   # metro → modelo
    TOL = Rhino.RhinoDoc.ActiveDoc.ModelAbsoluteTolerance

    def _v(x, padrao):
        return padrao if x is None else float(x)

    def _ret(p0, u, v):
        pts = [p0, p0 + u, p0 + u + v, p0 + v, p0]
        return rg.PolylineCurve([rg.Point3d(p * ESCALA) for p in pts])

    def _plana(curvas, normal):
        b = rg.Brep.CreatePlanarBreps(curvas, TOL)[0]
        m = rg.Mesh.CreateFromBrep(b, rg.MeshingParameters.Minimal)[0]
        m.FaceNormals.ComputeFaceNormals()
        if rg.Vector3d.Multiply(rg.Vector3d(m.FaceNormals[0]), normal) < 0:
            b.Flip()
        return b

    def _parede(p0, u, razao, fachadas, vidros):
        p0, u = rg.Point3d(*p0), rg.Vector3d(*u)
        L = u.Length
        e = rg.Vector3d(u)
        e.Unitize()
        z = rg.Vector3d(0, 0, ALTURA)
        normal = rg.Vector3d.CrossProduct(u, rg.Vector3d.ZAxis)
        externa = _ret(p0, u, z)
        if razao <= 0:
            fachadas.append(_plana([externa], normal))
            return
        lj = L - 0.4
        hj = min(razao * L * ALTURA / lj, ALTURA - 0.9)
        janela = _ret(p0 + e * 0.2 + rg.Vector3d(0, 0, 0.8), e * lj, rg.Vector3d(0, 0, hj))
        fachadas.append(_plana([externa, janela], normal))
        vidros.append(_plana([janela.DuplicateCurve()], normal))

    W, f = _v(largura, 10.0), _v(divisao, 0.55)                       # noqa: F821
    px, rot = _v(x0, 4.0), _v(rotacao, 0.0)                           # noqa: F821
    D = PROFUNDIDADE
    fachada, vidro = [], []
    _parede((0, 0, 0), (W, 0, 0), 0.4, fachada, vidro)
    _parede((W, 0, 0), (0, D, 0), 0.0, fachada, vidro)
    _parede((W, D, 0), (-W, 0, 0), 0.0, fachada, vidro)
    _parede((0, D, 0), (0, -D, 0), 0.0, fachada, vidro)
    cobertura = [_plana([_ret(rg.Point3d(0, 0, ALTURA), rg.Vector3d(W, 0, 0), rg.Vector3d(0, D, 0))],
                        rg.Vector3d.ZAxis)]
    pisos, nomes, circulacao = [], [], []
    for nome, (a, b, c, d) in sorted(planta(W, f).items()):
        p = _plana([_ret(rg.Point3d(a, b, 0), rg.Vector3d(0, d - b, 0), rg.Vector3d(c - a, 0, 0))],
                   -rg.Vector3d.ZAxis)
        if nome == "circulacao":
            circulacao.append(p)
        else:
            pisos.append(p)
            nomes.append(nome)
    xf = rg.Transform.Translation(rg.Vector3d(px * ESCALA, Y0 * ESCALA, 0)) * \
        rg.Transform.Rotation(math.radians(rot), rg.Vector3d.ZAxis, rg.Point3d.Origin)
    for g in fachada + vidro + cobertura + pisos + circulacao:
        g.Transform(xf)
    lote = rg.PolylineCurve([rg.Point3d(x * ESCALA, y * ESCALA, 0) for x, y in LOTE + LOTE[:1]])
