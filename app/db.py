import sqlite3
import unicodedata
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "clima.db"

CAMPOS_OBS = [
    "region", "fecha", "hora", "temperatura", "temperatura_max", "temperatura_min",
    "precipitacion_mm", "humedad_relativa", "velocidad_viento", "fuente",
]


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes ni puntos: 'Bogotá D.C.' -> 'bogota dc'."""
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.replace(".", "").lower().split())


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    from .regiones import REGIONES

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS regiones (
                nombre TEXT PRIMARY KEY,
                nombre_norm TEXT UNIQUE NOT NULL,
                tipo TEXT, cabecera TEXT,
                latitud REAL, longitud REAL, altitud_m INTEGER, n_municipios INTEGER
            );
            -- Una fila = un periodo de 6 horas: hora 0 (00-06), 6 (06-12), 12 (12-18), 18 (18-24)
            CREATE TABLE IF NOT EXISTS observaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                region TEXT NOT NULL REFERENCES regiones(nombre),
                fecha TEXT NOT NULL,          -- YYYY-MM-DD (hora local Colombia)
                hora INTEGER NOT NULL CHECK (hora IN (0, 6, 12, 18)),
                temperatura REAL,             -- °C promedio del periodo
                temperatura_max REAL,         -- °C
                temperatura_min REAL,         -- °C
                precipitacion_mm REAL,        -- mm acumulados en el periodo
                humedad_relativa REAL,        -- % promedio
                velocidad_viento REAL,        -- km/h promedio
                fuente TEXT,
                UNIQUE (region, fecha, hora)
            );
            """
        )
        conn.executemany(
            """INSERT OR IGNORE INTO regiones
               (nombre, nombre_norm, tipo, cabecera, latitud, longitud, altitud_m, n_municipios)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [(r[0], normalizar(r[0]), *r[1:]) for r in REGIONES],
        )


def resolver_region(conn: sqlite3.Connection, nombre: str):
    """Nombre oficial de la región o None. Acepta el nombre o la cabecera, sin importar
    tildes/mayúsculas: 'sabana centro', 'bogota', 'girardot' (-> Alto Magdalena)."""
    n = normalizar(nombre)
    for fila in conn.execute("SELECT nombre, nombre_norm, cabecera FROM regiones"):
        if n in (fila["nombre_norm"], normalizar(fila["cabecera"])):
            return fila["nombre"]
    return None


def guardar_observaciones(filas: list[dict]) -> int:
    """Inserta o actualiza (región+fecha+hora) una lista de dicts con CAMPOS_OBS."""
    sql = f"""
    INSERT INTO observaciones ({", ".join(CAMPOS_OBS)})
    VALUES ({", ".join("?" for _ in CAMPOS_OBS)})
    ON CONFLICT(region, fecha, hora) DO UPDATE SET
      {", ".join(f"{c}=excluded.{c}" for c in CAMPOS_OBS[3:])}
    """
    with get_conn() as conn:
        conn.executemany(sql, [tuple(f.get(c) for c in CAMPOS_OBS) for f in filas])
    return len(filas)
