"""
Descarga datos REALES (reanálisis ERA5 vía Open-Meteo, gratis y sin API key) para
las 15 provincias de Cundinamarca y Bogotá D.C., los agrega cada 6 horas y los carga
en la base de datos, reemplazando los datos sintéticos de esas fechas.

Requiere salida a internet hacia archive-api.open-meteo.com.
Open-Meteo publica el archivo con ~5 días de retraso.

Uso:  python -m scripts.descargar_open_meteo [--desde 2026-01-01] [--hasta 2026-12-31]
"""
import argparse
import csv
import json
import time
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, timedelta

from app.agregacion import horas_a_6h
from app.db import CAMPOS_OBS, guardar_observaciones, init_db
from app.regiones import REGIONES

URL = "https://archive-api.open-meteo.com/v1/archive"
FUENTE = "Open-Meteo / ERA5 (reanalisis)"


def descargar(lat, lon, desde, hasta):
    q = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "start_date": desde, "end_date": hasta,
        "hourly": "temperature_2m,precipitation,relative_humidity_2m,wind_speed_10m",
        "timezone": "America/Bogota",
    })
    for intento in range(4):
        try:
            with urllib.request.urlopen(f"{URL}?{q}", timeout=60) as r:
                return json.load(r)["hourly"]
        except urllib.error.HTTPError as e:
            if e.code == 429:
                sys.exit("Open-Meteo: límite de peticiones alcanzado para tu IP. "
                         "Espera (el límite diario se reinicia al día siguiente) y vuelve a intentar.")
            if intento == 3:
                raise
            time.sleep(2 ** intento)
        except Exception as e:
            if intento == 3:
                raise
            print(f"  reintentando ({e})")
            time.sleep(2 ** intento)


def main():
    hoy = date.today()
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2026-01-01")
    ap.add_argument("--hasta", default=min(date(2026, 12, 31), hoy - timedelta(days=5)).isoformat())
    ap.add_argument("--csv", default="data/clima_2026_6h_open_meteo.csv")
    args = ap.parse_args()

    init_db()
    todas = []
    for nombre, _tipo, cabecera, lat, lon, _alt, _n in REGIONES:
        print(f"Descargando {nombre} ({cabecera})...")
        h = descargar(lat, lon, args.desde, args.hasta)
        time.sleep(1.5)  # ser amables con la API gratuita
        por_dia = defaultdict(lambda: {k: [None] * 24 for k in ("t", "p", "rh", "w")})
        for i, ts in enumerate(h["time"]):  # "2026-01-01T00:00"
            dia, hora = ts[:10], int(ts[11:13])
            d = por_dia[dia]
            d["t"][hora] = h["temperature_2m"][i]
            d["p"][hora] = h["precipitation"][i]
            d["rh"][hora] = h["relative_humidity_2m"][i]
            d["w"][hora] = h["wind_speed_10m"][i]
        for dia, d in sorted(por_dia.items()):
            todas += horas_a_6h(nombre, dia, d["t"], d["p"], d["rh"], d["w"], FUENTE)

    with open(args.csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS_OBS)
        w.writeheader()
        w.writerows(todas)
    print(f"{guardar_observaciones(todas)} registros de 6 h reales cargados ({args.desde} a {args.hasta})")


if __name__ == "__main__":
    main()
