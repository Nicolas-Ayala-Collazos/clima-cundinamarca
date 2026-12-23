"""
Genera datos climáticos SINTÉTICOS de 2026 (cada 6 horas) para las 15 provincias
de Cundinamarca y Bogotá D.C., y los carga en la base de datos.

NO son mediciones reales: es un modelo climatológico aproximado que respeta
  - temperatura según altitud (~ -0.6 °C por cada 100 m),
  - ciclo diario (mínima ~6 a.m., máxima ~2 p.m.),
  - régimen de lluvias bimodal (temporadas abr-may y oct-nov) y monomodal
    en el piedemonte llanero (Medina, Guavio),
  - lluvias principalmente en la tarde, heladas ocasionales en el altiplano.

Uso:  python -m scripts.generar_datos_sinteticos [--anio 2026] [--csv data/clima_2026_6h.csv]
"""
import argparse
import csv
import math
import random
from datetime import date, timedelta

from app.agregacion import horas_a_6h
from app.db import CAMPOS_OBS, guardar_observaciones, init_db
from app.regiones import REGIONES

FUENTE = "SINTETICO (modelo climatologico, no son mediciones reales)"

# Lluvia anual aproximada (mm) por región
LLUVIA_ANUAL = {
    "Almeidas": 850, "Alto Magdalena": 1200, "Bajo Magdalena": 1800, "Gualivá": 1700,
    "Guavio": 1900, "Magdalena Centro": 1400, "Medina": 3500, "Oriente": 1300,
    "Rionegro": 2000, "Sabana Centro": 800, "Sabana Occidente": 700, "Soacha": 650,
    "Sumapaz": 1300, "Tequendama": 1300, "Ubaté": 750, "Bogotá D.C.": 850,
}
MONOMODAL = {"Medina", "Guavio"}
# Peso relativo de la lluvia por mes (ene..dic)
BIMODAL_F = [0.45, 0.6, 1.0, 1.45, 1.3, 0.75, 0.55, 0.55, 0.85, 1.45, 1.35, 0.75]
MONOMODAL_F = [0.3, 0.45, 0.85, 1.3, 1.6, 1.55, 1.45, 1.3, 1.15, 1.1, 0.85, 0.5]
MESES_SECOS = {1, 2, 7, 8, 12}


def forma_diaria(h: float) -> float:
    """-1 a las 6:00 (mínima), +1 a las 14:00 (máxima)."""
    if 6 <= h <= 14:
        return -math.cos(math.pi * (h - 6) / 8)
    return math.cos(math.pi * ((h - 14) % 24) / 16)


def generar_region(nombre, altitud, anio, rng):
    t_media = 29.5 - 0.006 * altitud
    amp_base = 6.0 if altitud > 2300 else 5.0
    hum_base = 72 if altitud < 1000 else (80 if altitud < 2300 else 76)
    viento_base = 6 if altitud > 2300 else 4.5
    factores = MONOMODAL_F if nombre in MONOMODAL else BIMODAL_F
    total = LLUVIA_ANUAL[nombre] * rng.uniform(0.9, 1.1)
    anom = 0.0
    filas = []
    d = date(anio, 1, 1)
    while d.year == anio:
        m = d.month
        dias_mes = (date(anio + (m == 12), m % 12 + 1, 1) - date(anio, m, 1)).days
        lluvia_mes = total * factores[m - 1] / sum(factores)
        p_lluvia = min(0.9, 0.12 + 0.42 * factores[m - 1])
        lluvia_dia_media = lluvia_mes / (dias_mes * p_lluvia)

        anom = 0.7 * anom + rng.gauss(0, 0.7)
        llueve = rng.random() < p_lluvia
        amp = amp_base * (1.15 if m in MESES_SECOS else 1.0) * (0.75 if llueve else 1.0) * rng.uniform(0.85, 1.15)
        helada = rng.uniform(1, 4.5) if (altitud > 2400 and m in MESES_SECOS and not llueve and rng.random() < 0.15) else 0
        estacional = 0.4 * math.cos(2 * math.pi * (m - 3) / 12)  # algo más cálido en mar-abr

        lluvia_h = [0.0] * 24
        if llueve:
            cantidad = rng.expovariate(1 / lluvia_dia_media)
            inicio = rng.choices(range(24), weights=[1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 3, 5, 7, 8, 8, 7, 5, 4, 3, 2, 2, 1])[0]
            dur = rng.randint(1, 5)
            for k in range(dur):
                lluvia_h[(inicio + k) % 24] += cantidad / dur
        elif rng.random() < 0.1:
            lluvia_h[rng.randint(12, 20)] += round(rng.uniform(0.1, 0.8), 1)

        temp, hum, vien = [], [], []
        for h in range(24):
            f = forma_diaria(h)
            t = t_media + estacional + anom + amp * f - helada * max(0.0, -f) ** 2
            temp.append(t + rng.gauss(0, 0.3))
            rh = hum_base - 14 * f + (12 if lluvia_h[h] > 0 else 0) + (5 if llueve else 0) + rng.gauss(0, 3)
            hum.append(max(30, min(100, rh)))
            vien.append(max(0.0, viento_base * (1 + 0.7 * max(0.0, f)) + rng.gauss(0, 1.2)))

        filas += horas_a_6h(nombre, d.isoformat(), temp, lluvia_h, hum, vien, FUENTE)
        d += timedelta(days=1)
    return filas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anio", type=int, default=2026)
    ap.add_argument("--csv", default="data/clima_2026_6h.csv")
    ap.add_argument("--semilla", type=int, default=2026)
    args = ap.parse_args()

    init_db()
    rng = random.Random(args.semilla)
    todas = []
    for nombre, _tipo, _cab, _lat, _lon, altitud, _n in REGIONES:
        todas += generar_region(nombre, altitud, args.anio, rng)

    with open(args.csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS_OBS)
        w.writeheader()
        w.writerows(todas)
    print(f"{guardar_observaciones(todas)} registros de 6 h cargados en la BD y escritos en {args.csv}")


if __name__ == "__main__":
    main()
