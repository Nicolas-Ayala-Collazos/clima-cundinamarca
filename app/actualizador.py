"""
Actualización automática con datos REALES de Open-Meteo (reanálisis ERA5).

- Open-Meteo agrega un día nuevo cada día, con ~5 días de retraso.
- La API revisa al arrancar y luego cada hora: si pasaron más de
  HORAS_ENTRE_ACTUALIZACIONES desde la última actualización, descarga los
  últimos DIAS_REPASO días (para corregir valores provisionales) hasta hoy.
- Si todavía no hay datos reales, descarga todo desde INICIO.
"""
import json
import re
import logging
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from .agregacion import horas_a_6h
from .db import get_conn, guardar_observaciones
from .regiones import REGIONES

log = logging.getLogger("uvicorn.error")

URL = "https://archive-api.open-meteo.com/v1/archive"
FUENTE = "Open-Meteo / ERA5 (reanalisis)"
INICIO = date(2026, 1, 1)
HORAS_ENTRE_ACTUALIZACIONES = float(os.getenv("HORAS_ENTRE_ACTUALIZACIONES", "24"))
DIAS_REPASO = 10

_lock = threading.Lock()


class LimiteOpenMeteo(Exception):
    pass


def _descargar(lat, lon, desde, hasta):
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
                raise LimiteOpenMeteo("Open-Meteo: límite de peticiones alcanzado para esta IP")
            if e.code == 400:
                # Ej: "Parameter 'end_date' is out of allowed range from 1940-01-01 to 2026-12-18"
                motivo = e.read().decode("utf-8", "replace")
                fechas = re.findall(r"\d{4}-\d{2}-\d{2}", motivo)
                if fechas and max(fechas) < hasta and max(fechas) >= desde:
                    return _descargar(lat, lon, desde, max(fechas))
                raise RuntimeError(f"Open-Meteo 400: {motivo[:200]}")
            if intento == 3:
                raise
        except Exception:
            if intento == 3:
                raise
        time.sleep(2 ** intento)


def descargar_y_guardar(desde: date, hasta: date, progreso=print) -> list[dict]:
    """Descarga las 16 regiones entre dos fechas, agrega cada 6 h y guarda. Devuelve las filas."""
    todas = []
    for nombre, _tipo, cabecera, lat, lon, _alt, _n in REGIONES:
        progreso(f"Descargando {nombre} ({cabecera}) {desde} a {hasta}...")
        h = _descargar(lat, lon, desde.isoformat(), hasta.isoformat())
        por_dia = defaultdict(lambda: {k: [None] * 24 for k in ("t", "p", "rh", "w")})
        for i, ts in enumerate(h["time"]):  # "2026-01-01T00:00"
            d = por_dia[ts[:10]]
            hora = int(ts[11:13])
            d["t"][hora] = h["temperature_2m"][i]
            d["p"][hora] = h["precipitation"][i]
            d["rh"][hora] = h["relative_humidity_2m"][i]
            d["w"][hora] = h["wind_speed_10m"][i]
        for dia, d in sorted(por_dia.items()):
            todas += horas_a_6h(nombre, dia, d["t"], d["p"], d["rh"], d["w"], FUENTE)
        time.sleep(1)  # ser amables con la API gratuita
    guardar_observaciones(todas)
    if todas:  # con datos reales cargados, los sintéticos sobran
        with get_conn() as conn:
            conn.execute("DELETE FROM observaciones WHERE fuente LIKE 'SINTETICO%'")
    return todas


# ---------- Estado ----------

def _meta(clave, valor=None):
    with get_conn() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT)")
        if valor is not None:
            conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (clave, valor))
            return valor
        fila = conn.execute("SELECT valor FROM meta WHERE clave = ?", (clave,)).fetchone()
        return fila[0] if fila else None


def estado() -> dict:
    with get_conn() as conn:
        fila = conn.execute(
            "SELECT MIN(fecha), MAX(fecha), COUNT(*) FROM observaciones WHERE fuente = ?", (FUENTE,)
        ).fetchone()
        otros = conn.execute(
            "SELECT COUNT(*) FROM observaciones WHERE fuente != ?", (FUENTE,)
        ).fetchone()[0]
    return {
        "fuente": FUENTE,
        "datos_reales_desde": fila[0],
        "datos_reales_hasta": fila[1],
        "registros_reales_6h": fila[2],
        "registros_no_reales_6h": otros,
        "ultima_actualizacion_utc": _meta("ultima_actualizacion"),
        "ultimo_resultado": _meta("ultimo_resultado"),
        "frecuencia_horas": HORAS_ENTRE_ACTUALIZACIONES,
        "nota": "Open-Meteo publica con ~5 días de retraso; la API se actualiza sola cada día.",
    }


def actualizar(forzar: bool = False) -> str:
    """Trae los días nuevos si toca. Devuelve un mensaje con el resultado."""
    if not _lock.acquire(blocking=False):
        return "ya hay una actualización en curso"
    try:
        ultima = _meta("ultima_actualizacion")
        if ultima and not forzar:
            horas = (datetime.now(timezone.utc) - datetime.fromisoformat(ultima)).total_seconds() / 3600
            if horas < HORAS_ENTRE_ACTUALIZACIONES:
                return f"al día (última actualización hace {horas:.1f} h)"
        hasta_real = estado()["datos_reales_hasta"]
        desde = date.fromisoformat(hasta_real) - timedelta(days=DIAS_REPASO) if hasta_real else INICIO
        hasta = date.today() - timedelta(days=1)
        try:
            filas = descargar_y_guardar(max(desde, INICIO), hasta, progreso=log.info)
            fechas = sorted({f["fecha"] for f in filas})
            msg = f"ok: {len(filas)} registros ({fechas[0]} a {fechas[-1]})" if filas else "ok: sin datos nuevos"
        except Exception as e:  # sin internet, límite, etc.: se reintenta en la próxima revisión
            msg = f"error: {e}"
            _meta("ultimo_resultado", msg)
            log.warning("Actualización Open-Meteo falló: %s", e)
            return msg
        _meta("ultima_actualizacion", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        _meta("ultimo_resultado", msg)
        log.info("Actualización Open-Meteo: %s", msg)
        return msg
    finally:
        _lock.release()


def iniciar_en_segundo_plano() -> None:
    """Revisa al arrancar y luego cada hora (mientras la API esté despierta)."""
    if os.getenv("ACTUALIZACION_AUTOMATICA", "1") == "0":
        return

    def bucle():
        while True:
            actualizar()
            time.sleep(3600)

    threading.Thread(target=bucle, daemon=True, name="actualizador-open-meteo").start()
