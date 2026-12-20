#! python 2
# -*- coding: utf-8 -*-
"""Praça em volta da sala de exemplo (rótulo entorno): onde ficam as pessoas do UTCI.

Retângulo plano em z = 0 (normal para cima), de PRACA = (x0, y0, x1, y1) em metros, nas
unidades do modelo. O ferramentas/conferir_cena.py lê PRACA deste arquivo.

SAÍDA  entorno (Brep)
"""
import Rhino
import Rhino.Geometry as rg

PRACA = (-15.0, -15.0, 25.0, 30.0)
ESCALA = 1.0 / Rhino.RhinoMath.UnitScale(Rhino.RhinoDoc.ActiveDoc.ModelUnitSystem,
                                           Rhino.UnitSystem.Meters)   # metro → modelo
x0, y0, x1, y1 = [c * ESCALA for c in PRACA]
entorno = rg.Brep.CreateFromCornerPoints(rg.Point3d(x0, y0, 0), rg.Point3d(x1, y0, 0),
                                         rg.Point3d(x1, y1, 0), rg.Point3d(x0, y1, 0),
                                         Rhino.RhinoDoc.ActiveDoc.ModelAbsoluteTolerance)
