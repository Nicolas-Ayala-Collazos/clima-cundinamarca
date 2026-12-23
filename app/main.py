import csv
import io
from datetime import date
from typing import List, Literal, Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, ValidationError

from .actualizador import estado as estado_actualizacion, iniciar_en_segundo_plano
from .db import get_conn, guardar_observaciones, init_db, resolver_region

app = FastAPI(
    title="API Clima Cundinamarca",
    description=(
        "Datos climáticos de las 15 provincias de Cundinamarca y Bogotá D.C., "
        "cada 6 horas, por día y por mes."
    ),
    version="2.0.0",
)


@app.on_event("startup")
def startup() -> None:
    init_db()
    with get_conn() as conn:
        vacia = conn.execute("SELECT COUNT(*) FROM observaciones").fetchone()[0] == 0
    if vacia:  # primera vez: llena la BD con los datos de 2026
        from scripts.generar_datos_sinteticos import main as generar
        import sys
        sys.argv = [sys.argv[0]]
        generar()
    iniciar_en_segundo_plano()  # trae datos reales nuevos de Open-Meteo cada día


# ---------- Modelos ----------

class Observacion6hIn(BaseModel):
    region: str = Field(..., examples=["Sabana Centro"], description="Provincia o 'Bogotá D.C.'")
    fecha: date = Field(..., examples=["2026-03-15"])
    hora: Literal[0, 6, 12, 18] = Field(..., description="Inicio del periodo: 0, 6, 12 o 18")
    temperatura: Optional[float] = Field(None, description="°C promedio del periodo")
    temperatura_max: Optional[float] = None
    temperatura_min: Optional[float] = None
    precipitacion_mm: Optional[float] = Field(None, ge=0)
    humedad_relativa: Optional[float] = Field(None, ge=0, le=100)
    velocidad_viento: Optional[float] = Field(None, ge=0, description="km/h")
    fuente: Optional[str] = None


class Observacion6h(Observacion6hIn):
    id: int
    periodo: str


class Diario(BaseModel):
    region: str
    fecha: date
    temperatura_max: Optional[float]
    temperatura_min: Optional[float]
    temperatura_promedio: Optional[float]
    precipitacion_mm: Optional[float]
    humedad_promedio: Optional[float]
    viento_promedio: Optional[float]
    periodos: int


class Mensual(BaseModel):
    region: str
    anio: int
    mes: int
    mes_nombre: str
    temperatura_max: Optional[float]
    temperatura_min: Optional[float]
    temperatura_promedio: Optional[float]
    precipitacion_mm: Optional[float]
    dias_con_lluvia: int
    humedad_promedio: Optional[float]
    viento_promedio: Optional[float]
    dias: int


# ---------- Utilidades ----------

def _region_o_404(conn, nombre: str) -> str:
    oficial = resolver_region(conn, nombre)
    if not oficial:
        nombres = [r["nombre"] for r in conn.execute("SELECT nombre FROM regiones ORDER BY nombre")]
        raise HTTPException(404, {"mensaje": f"Región '{nombre}' no existe", "regiones_validas": nombres})
    return oficial


def _filtros(conn, region, desde, hasta):
    where, params = ["1=1"], []
    if region:
        where.append("region = ?")
        params.append(_region_o_404(conn, region))
    if desde:
        where.append("fecha >= ?")
        params.append(desde.isoformat())
    if hasta:
        where.append("fecha <= ?")
        params.append(hasta.isoformat())
    return " AND ".join(where), params


SQL_DIARIO = """
SELECT region, fecha,
       MAX(temperatura_max) AS temperatura_max,
       MIN(temperatura_min) AS temperatura_min,
       ROUND(AVG(temperatura), 1) AS temperatura_promedio,
       ROUND(SUM(precipitacion_mm), 1) AS precipitacion_mm,
       ROUND(AVG(humedad_relativa), 0) AS humedad_promedio,
       ROUND(AVG(velocidad_viento), 1) AS viento_promedio,
       COUNT(*) AS periodos
FROM observaciones WHERE {where}
GROUP BY region, fecha
"""

MESES = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
         "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]


# ---------- General ----------

@app.get("/", tags=["General"])
def raiz():
    return {
        "mensaje": "API Clima Cundinamarca (provincias + Bogotá D.C.)",
        "docs": "/docs",
        "endpoints": {
            "GET /estado": "Fecha de los datos reales y última actualización automática",
            "GET /clima/todo": "TODA la información (?nivel=6h|diario|mensual&region=)",
            "GET /regiones": "Provincias y Bogotá con cabecera, coordenadas y datos cargados",
            "GET /clima/6h": "Datos cada 6 horas (?region=&desde=&hasta=&hora=)",
            "GET /clima/diario": "Datos por día (?region=&desde=&hasta=)",
            "GET /clima/mensual": "Datos por mes (?region=&anio=&mes=)",
            "GET /clima/region/{region}/resumen": "Resumen del periodo para una región",
            "GET /clima/{id}": "Un registro de 6 horas",
            "POST /clima | /clima/lote | /clima/upload-csv": "Cargar datos",
            "DELETE /clima/{id}": "Borrar un registro",
        },
    }


@app.get("/estado", tags=["General"])
def ver_estado():
    """Hasta qué fecha hay datos reales y cuándo fue la última actualización automática."""
    return estado_actualizacion()


@app.get("/regiones", tags=["Consulta"])
def listar_regiones():
    with get_conn() as conn:
        filas = conn.execute(
            """SELECT r.nombre, r.tipo, r.cabecera, r.latitud, r.longitud, r.altitud_m,
                      r.n_municipios, COUNT(o.id) AS registros_6h,
                      MIN(o.fecha) AS desde, MAX(o.fecha) AS hasta
               FROM regiones r LEFT JOIN observaciones o ON o.region = r.nombre
               GROUP BY r.nombre ORDER BY r.tipo DESC, r.nombre"""
        ).fetchall()
    return [dict(f) for f in filas]


# ---------- Consultas ----------

@app.get("/clima/6h", response_model=List[Observacion6h], tags=["Consulta"])
def clima_6h(
    region: Optional[str] = Query(None, description="Ej: Sabana Centro, bogota, ubate"),
    desde: Optional[date] = Query(None, description="YYYY-MM-DD"),
    hasta: Optional[date] = Query(None, description="YYYY-MM-DD"),
    hora: Optional[Literal[0, 6, 12, 18]] = Query(None, description="Solo un periodo del día"),
    limit: int = Query(100, ge=1, le=5000),
    offset: int = Query(0, ge=0),
):
    with get_conn() as conn:
        where, params = _filtros(conn, region, desde, hasta)
        if hora is not None:
            where += " AND hora = ?"
            params.append(hora)
        filas = conn.execute(
            f"""SELECT *, printf('%02d:00-%02d:00', hora, hora + 6) AS periodo
                FROM observaciones WHERE {where}
                ORDER BY region, fecha, hora LIMIT ? OFFSET ?""",
            params + [limit, offset],
        ).fetchall()
    return [dict(f) for f in filas]


@app.get("/clima/diario", response_model=List[Diario], tags=["Consulta"])
def clima_diario(
    region: Optional[str] = None,
    desde: Optional[date] = None,
    hasta: Optional[date] = None,
    limit: int = Query(100, ge=1, le=10000),
    offset: int = Query(0, ge=0),
):
    with get_conn() as conn:
        where, params = _filtros(conn, region, desde, hasta)
        filas = conn.execute(
            SQL_DIARIO.format(where=where) + " ORDER BY region, fecha LIMIT ? OFFSET ?",
            params + [limit, offset],
        ).fetchall()
    return [dict(f) for f in filas]


@app.get("/clima/mensual", response_model=List[Mensual], tags=["Consulta"])
def clima_mensual(
    region: Optional[str] = None,
    anio: Optional[int] = Query(None, examples=[2026]),
    mes: Optional[int] = Query(None, ge=1, le=12),
):
    with get_conn() as conn:
        where, params = _filtros(conn, region, None, None)
        if anio:
            where += " AND substr(fecha, 1, 4) = ?"
            params.append(f"{anio:04d}")
        if mes:
            where += " AND substr(fecha, 6, 2) = ?"
            params.append(f"{mes:02d}")
        filas = conn.execute(
            f"""SELECT region,
                       CAST(substr(fecha, 1, 4) AS INTEGER) AS anio,
                       CAST(substr(fecha, 6, 2) AS INTEGER) AS mes,
                       MAX(temperatura_max) AS temperatura_max,
                       MIN(temperatura_min) AS temperatura_min,
                       ROUND(AVG(temperatura_promedio), 1) AS temperatura_promedio,
                       ROUND(SUM(precipitacion_mm), 1) AS precipitacion_mm,
                       SUM(precipitacion_mm >= 1) AS dias_con_lluvia,
                       ROUND(AVG(humedad_promedio), 0) AS humedad_promedio,
                       ROUND(AVG(viento_promedio), 1) AS viento_promedio,
                       COUNT(*) AS dias
                FROM ({SQL_DIARIO.format(where=where)})
                GROUP BY region, anio, mes ORDER BY region, anio, mes""",
            params,
        ).fetchall()
    return [dict(f) | {"mes_nombre": MESES[f["mes"]]} for f in filas]


@app.get("/clima/region/{region}/resumen", tags=["Consulta"])
def resumen_region(region: str, desde: Optional[date] = None, hasta: Optional[date] = None):
    with get_conn() as conn:
        where, params = _filtros(conn, region, desde, hasta)
        fila = conn.execute(
            f"""SELECT region, MIN(fecha) AS desde, MAX(fecha) AS hasta, COUNT(*) AS dias,
                       MAX(temperatura_max) AS temperatura_max_absoluta,
                       MIN(temperatura_min) AS temperatura_min_absoluta,
                       ROUND(AVG(temperatura_promedio), 1) AS temperatura_promedio,
                       ROUND(SUM(precipitacion_mm), 1) AS precipitacion_total_mm,
                       SUM(precipitacion_mm >= 1) AS dias_con_lluvia,
                       MAX(precipitacion_mm) AS lluvia_max_en_un_dia_mm,
                       ROUND(AVG(humedad_promedio), 0) AS humedad_promedio
                FROM ({SQL_DIARIO.format(where=where)})""",
            params,
        ).fetchone()
        info = conn.execute("SELECT * FROM regiones WHERE nombre = ?", (params[0],)).fetchone()
    if not fila or not fila["dias"]:
        raise HTTPException(404, f"No hay datos para '{region}' en ese rango")
    info = {k: info[k] for k in info.keys() if k != "nombre_norm"}
    return {"region": info, "resumen": dict(fila)}


@app.get("/clima/todo", tags=["Consulta"])
def clima_todo(
    nivel: Literal["6h", "diario", "mensual"] = Query("6h", description="6h, diario o mensual"),
    region: Optional[str] = Query(None, description="Opcional: filtrar una región"),
):
    """TODA la información en una sola respuesta (sin paginación)."""
    if nivel == "mensual":
        datos = clima_mensual(region=region, anio=None, mes=None)
    elif nivel == "diario":
        datos = clima_diario(region=region, desde=None, hasta=None, limit=10000, offset=0)
        if not region:  # 16 regiones x 365 días supera el límite de una página
            datos = []
            for r in listar_regiones():
                datos += clima_diario(region=r["nombre"], desde=None, hasta=None, limit=10000, offset=0)
    else:
        with get_conn() as conn:
            where, params = _filtros(conn, region, None, None)
            datos = [dict(f) for f in conn.execute(
                f"""SELECT *, printf('%02d:00-%02d:00', hora, hora + 6) AS periodo
                    FROM observaciones WHERE {where} ORDER BY region, fecha, hora""", params)]
    return {"nivel": nivel, "total": len(datos), "regiones": listar_regiones(), "datos": datos}


@app.get("/clima/{registro_id}", response_model=Observacion6h, tags=["Consulta"])
def obtener_registro(registro_id: int):
    with get_conn() as conn:
        fila = conn.execute(
            "SELECT *, printf('%02d:00-%02d:00', hora, hora + 6) AS periodo FROM observaciones WHERE id = ?",
            (registro_id,),
        ).fetchone()
    if not fila:
        raise HTTPException(404, "Registro no encontrado")
    return dict(fila)


# ---------- Carga ----------

def _preparar(registros: List[Observacion6hIn]) -> list[dict]:
    with get_conn() as conn:
        filas = []
        for r in registros:
            d = r.model_dump()
            d["region"] = _region_o_404(conn, r.region)
            d["fecha"] = r.fecha.isoformat()
            filas.append(d)
    return filas


@app.post("/clima", status_code=201, tags=["Carga"])
def crear_registro(registro: Observacion6hIn):
    """Crea o actualiza (si ya existe región+fecha+hora) un periodo de 6 horas."""
    return {"guardados": guardar_observaciones(_preparar([registro]))}


@app.post("/clima/lote", status_code=201, tags=["Carga"])
def crear_lote(registros: List[Observacion6hIn]):
    return {"guardados": guardar_observaciones(_preparar(registros))}


@app.post("/clima/upload-csv", status_code=201, tags=["Carga"])
async def subir_csv(archivo: UploadFile = File(...)):
    """
    CSV con encabezados: region,fecha,hora,temperatura,temperatura_max,temperatura_min,
    precipitacion_mm,humedad_relativa,velocidad_viento,fuente
    (obligatorios: region, fecha, hora).
    """
    texto = (await archivo.read()).decode("utf-8-sig")
    validos, errores = [], []
    with get_conn() as conn:
        for n, fila in enumerate(csv.DictReader(io.StringIO(texto)), start=2):
            limpia = {k.strip(): (v.strip() or None) for k, v in fila.items() if k and v is not None}
            try:
                if limpia.get("hora") is not None:
                    limpia["hora"] = int(float(limpia["hora"]))
                obs = Observacion6hIn(**limpia)
                oficial = resolver_region(conn, obs.region)
                if not oficial:
                    raise ValueError(f"región desconocida '{obs.region}'")
                d = obs.model_dump() | {"region": oficial, "fecha": obs.fecha.isoformat()}
                validos.append(d)
            except ValidationError as e:
                errores.append({"linea": n, "error": "; ".join(
                    f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())})
            except Exception as e:
                errores.append({"linea": n, "error": str(e)})
    if not validos:
        raise HTTPException(400, {"mensaje": "No hay filas válidas", "errores": errores[:50]})
    return {"guardados": guardar_observaciones(validos), "errores": errores[:50], "total_errores": len(errores)}


@app.delete("/clima/{registro_id}", tags=["Carga"])
def borrar_registro(registro_id: int):
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM observaciones WHERE id = ?", (registro_id,))
    if cur.rowcount == 0:
        raise HTTPException(404, "Registro no encontrado")
    return {"borrado": registro_id}
