"""
Descarga datos REALES (reanálisis ERA5 vía Open-Meteo, gratis y sin API key) para
las 15 provincias de Cundinamarca y Bogotá D.C., los agrega cada 6 horas y los carga
en la base de datos, reemplazando los datos sintéticos de esas fechas.

La API ya hace esto sola cada día (app/actualizador.py); este script sirve para
hacerlo a mano o durante el build.

Uso:  python -m scripts.descargar_open_meteo [--desde 2026-01-01] [--hasta AAAA-MM-DD]
"""
import argparse
import csv
import sys
from datetime import date, datetime, timedelta, timezone

from app.actualizador import LimiteOpenMeteo, _meta, descargar_y_guardar
from app.db import CAMPOS_OBS, init_db


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2026-01-01")
    ap.add_argument("--hasta", default=(date.today() - timedelta(days=1)).isoformat())
    ap.add_argument("--csv", default="data/clima_2026_6h_open_meteo.csv")
    args = ap.parse_args()

    init_db()
    try:
        filas = descargar_y_guardar(date.fromisoformat(args.desde), date.fromisoformat(args.hasta))
    except LimiteOpenMeteo as e:
        sys.exit(f"{e}. Espera (el límite diario se reinicia al día siguiente) y vuelve a intentar.")
    _meta("ultima_actualizacion", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    _meta("ultimo_resultado", f"ok: {len(filas)} registros (script)")

    with open(args.csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS_OBS)
        w.writeheader()
        w.writerows(filas)
    print(f"{len(filas)} registros de 6 h reales cargados ({args.desde} a {args.hasta})")


if __name__ == "__main__":
    main()
