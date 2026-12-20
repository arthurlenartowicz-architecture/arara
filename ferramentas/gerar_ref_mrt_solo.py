"""Gabarito da 4g4: MRT e UTCI ao ar livre com diferentes refletâncias do chão (Ladybug).

Rodar com o Python do Ladybug Tools (não o da .venv):
    "C:\\Program Files\\ladybug_tools\\python\\python.exe" ferramentas\\gerar_ref_mrt_solo.py

Mesmo caso campo aberto do gerar_ref_termico.py (céu 1, corpo 1, EPW de Curitiba), com o
floor_reflectance do LB Outdoor Solar MRT nos valores dos acabamentos de chão da biblioteca:
asfalto NBR (1 − 0,915), asfalto envelhecido/água (0,15), grama (0,25), concreto (0,30).
Saída: testes/referencias/curitiba/mrt_solo_ladybug.json.
"""
import json
import os

from ladybug.epw import EPW
from ladybug_comfort.collection.solarcal import OutdoorSolarCal
from ladybug_comfort.collection.utci import UTCI

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EPW_CAMINHO = os.path.join(RAIZ, "dados", "epw", "BRA_PR_Curitiba.838420_INMET.epw")
RHOS = (round(1 - 0.915, 3), 0.15, 0.25, 0.30)


def main():
    epw = EPW(EPW_CAMINHO)
    casos = []
    for rho in RHOS:
        s = OutdoorSolarCal(epw.location, epw.direct_normal_radiation,
                            epw.diffuse_horizontal_radiation, epw.horizontal_infrared_radiation_intensity,
                            epw.dry_bulb_temperature, fraction_body_exposed=1.0,
                            sky_exposure=1.0, floor_reflectance=rho)
        u = UTCI(epw.dry_bulb_temperature, epw.relative_humidity, s.mean_radiant_temperature,
                 epw.wind_speed)
        casos.append({"rho": rho, "mrt": [round(v, 5) for v in s.mean_radiant_temperature.values],
                      "utci": [round(v, 5) for v in u.universal_thermal_climate_index.values],
                      "conforto_pct": u.percent_neutral, "calor_pct": u.percent_hot,
                      "frio_pct": u.percent_cold})
        print("rho %.3f: conforto %.2f%%, calor %.2f%%, frio %.2f%%" % (
            rho, u.percent_neutral, u.percent_hot, u.percent_cold))
    destino = os.path.join(RAIZ, "testes", "referencias", "curitiba", "mrt_solo_ladybug.json")
    with open(destino, "w") as f:
        json.dump({"epw": os.path.basename(EPW_CAMINHO), "casos": casos}, f)
    print("->", destino)


if __name__ == "__main__":
    main()
