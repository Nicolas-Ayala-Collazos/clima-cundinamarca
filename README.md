# API Clima Cundinamarca: provincias y Bogotá D.C.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Nicolas-Ayala-Collazos/clima-cundinamarca)

API HTTP (FastAPI + SQLite) con datos de clima de **2026** para las **15 provincias de Cundinamarca y Bogotá D.C.**, a tres niveles de detalle:

- **Cada 6 horas**: 00–06, 06–12, 12–18 y 18–24 h (lo que se guarda)
- **Por día** (se calcula a partir de los periodos de 6 h)
- **Por mes** (se calcula a partir de los días)

## 1. Instalar y ejecutar

```bash
python -m venv .venv
source .venv/bin/activate        # En Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

La primera vez que arranca, la API **llena sola la base de datos** con todo 2026 (16 regiones × 365 días × 4 periodos = 23.360 registros).

- API: http://localhost:8000
- Documentación interactiva (Swagger): http://localhost:8000/docs

## 2. Regiones

Almeidas, Alto Magdalena, Bajo Magdalena, Gualivá, Guavio, Magdalena Centro, Medina, Oriente, Rionegro, Sabana Centro, Sabana Occidente, Soacha, Sumapaz, Tequendama, Ubaté y **Bogotá D.C.**

Cada región se representa con las coordenadas de su **cabecera** (por ejemplo, Sabana Centro → Zipaquirá).
En los parámetros puedes escribir el nombre sin tildes ni mayúsculas, o el nombre de la cabecera:
`bogota`, `ubate`, `sabana centro`, `girardot` (→ Alto Magdalena).

## 3. Endpoints de consulta (GET)

| Endpoint | Parámetros | Descripción |
|---|---|---|
| `GET /estado` | – | Hasta qué fecha hay datos reales y última actualización |
| `GET /clima/todo` | `nivel (6h/diario/mensual), region` | **TODA la información en una sola petición** |
| `GET /regiones` | – | Provincias y Bogotá: cabecera, coordenadas, altitud y datos cargados |
| `GET /clima/6h` | `region, desde, hasta, hora (0/6/12/18), limit, offset` | Periodos de 6 h |
| `GET /clima/diario` | `region, desde, hasta, limit, offset` | Máx, mín, promedio, lluvia del día |
| `GET /clima/mensual` | `region, anio, mes` | Máx/mín absolutas, promedio, lluvia total, días con lluvia |
| `GET /clima/region/{region}/resumen` | `desde, hasta` | Resumen del periodo |
| `GET /clima/{id}` | – | Un registro de 6 h |

Ejemplos:
- `GET /clima/6h?region=Bogota&desde=2026-04-10&hasta=2026-04-10`
- `GET /clima/diario?region=Alto Magdalena&desde=2026-01-01&hasta=2026-01-31`
- `GET /clima/mensual?anio=2026&mes=4`

## 4. Cargar o actualizar datos

- `POST /clima/upload-csv` (form-data, campo `archivo`). Columnas:
  `region,fecha,hora,temperatura,temperatura_max,temperatura_min,precipitacion_mm,humedad_relativa,velocidad_viento,fuente`
  (obligatorias: `region`, `fecha`, `hora`). `data/clima_2026_6h.csv` es un ejemplo completo.
- `POST /clima` (un periodo en JSON) o `POST /clima/lote` (lista).
- Si ya existen la misma región, fecha y hora, el registro se **actualiza**.

## 5. Origen de los datos: ¡importante!

Los datos que trae el proyecto son **SINTÉTICOS** (`scripts/generar_datos_sinteticos.py`). Siguen patrones climáticos reales de la región:
temperatura según la altitud, mínima al amanecer y máxima en la tarde, temporadas de lluvia en abril–mayo y octubre–noviembre
(y una sola temporada en Medina y Guavio), y heladas ocasionales en el altiplano.
**No son mediciones.** Cada registro lo indica en el campo `fuente`.

### Cambiarlos por datos reales

`scripts/descargar_open_meteo.py` descarga datos horarios **reales** de 2026 (reanálisis ERA5 de Open-Meteo, gratis y sin API key).
Toma las coordenadas de cada cabecera, los agrupa en periodos de 6 h y reemplaza los sintéticos:

```bash
python -m scripts.descargar_open_meteo
```

Necesita acceso a internet (`archive-api.open-meteo.com`). Open-Meteo publica con unos 5 días de retraso.

Para volver a generar los sintéticos: `rm data/clima.db && python -m scripts.generar_datos_sinteticos`.

## 6. Actualización automática con datos reales

La API se mantiene al día sola (`app/actualizador.py`):

- Al arrancar, y luego cada hora mientras está encendida, revisa si pasaron **24 h** desde la última actualización.
  Si es así, descarga de Open-Meteo los días nuevos (y repasa los últimos 10, porque los valores recientes son provisionales).
- Open-Meteo agrega **un día nuevo cada día con ~5 días de retraso**, así que actualizar más seguido no trae datos nuevos.
- `GET /estado` muestra hasta qué fecha hay datos reales, cuándo fue la última actualización y cuál fue el resultado.
- Si Open-Meteo falla (sin internet, límite de peticiones), la API sigue funcionando con lo que tiene y reintenta en la siguiente revisión.
- Variables de entorno opcionales: `HORAS_ENTRE_ACTUALIZACIONES` (por defecto 24) y `ACTUALIZACION_AUTOMATICA=0` para desactivarla.

En el plan gratis de Render, la API se duerme tras 15 min sin uso. **Al despertar revisa y se actualiza sola**, así que con cualquier
petición diaria los datos quedan al día. La primera petición después de dormir puede mostrar los datos anteriores
unos segundos, mientras termina la descarga.

## 7. Publicar en internet (URL pública para Postman)

El proyecto trae `render.yaml` para publicarlo gratis en [Render](https://render.com):

1. Sube el proyecto a un repositorio de GitHub.
2. En Render: **New → Blueprint** y elige el repositorio.
3. Al terminar, Render te da una URL como `https://clima-cundinamarca.onrender.com`.
   En Postman usa `https://clima-cundinamarca.onrender.com/clima/todo` y cambia la variable `baseUrl` de la colección por esa URL.

Durante el build intenta descargar los **datos reales** de Open-Meteo. Si no puede, usa los sintéticos.
El plan gratuito "se duerme" tras 15 min sin uso: la primera petición después de eso tarda ~1 min.

## 8. Postman

Importa `postman/Clima_Cundinamarca.postman_collection.json` (Import → File). Las peticiones están organizadas en carpetas:
General, Cada 6 horas, Por día, Por mes, Resumen y Carga. La variable `baseUrl` viene como `http://localhost:8000`.
