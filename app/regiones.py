"""Provincias de Cundinamarca + Bogotá D.C.
Cada región se representa con las coordenadas de su cabecera (municipio principal)."""

REGIONES = [
    # nombre, tipo, cabecera, latitud, longitud, altitud_m, n_municipios
    ("Almeidas", "Provincia", "Chocontá", 5.146, -73.685, 2655, 7),
    ("Alto Magdalena", "Provincia", "Girardot", 4.304, -74.803, 289, 8),
    ("Bajo Magdalena", "Provincia", "Guaduas", 5.069, -74.598, 992, 3),
    ("Gualivá", "Provincia", "Villeta", 5.012, -74.473, 842, 12),
    ("Guavio", "Provincia", "Gachetá", 4.817, -73.637, 1745, 8),
    ("Magdalena Centro", "Provincia", "San Juan de Rioseco", 4.848, -74.622, 1300, 7),
    ("Medina", "Provincia", "Medina", 4.509, -73.349, 500, 2),
    ("Oriente", "Provincia", "Cáqueza", 4.405, -73.947, 1745, 10),
    ("Rionegro", "Provincia", "Pacho", 5.131, -74.159, 2136, 8),
    ("Sabana Centro", "Provincia", "Zipaquirá", 5.022, -74.005, 2652, 11),
    ("Sabana Occidente", "Provincia", "Facatativá", 4.814, -74.355, 2586, 8),
    ("Soacha", "Provincia", "Soacha", 4.579, -74.217, 2565, 2),
    ("Sumapaz", "Provincia", "Fusagasugá", 4.337, -74.364, 1728, 10),
    ("Tequendama", "Provincia", "La Mesa", 4.630, -74.462, 1200, 10),
    ("Ubaté", "Provincia", "Ubaté", 5.307, -73.816, 2556, 10),
    ("Bogotá D.C.", "Distrito Capital", "Bogotá", 4.711, -74.072, 2640, 1),
]

CAMPOS_REGION = ["nombre", "tipo", "cabecera", "latitud", "longitud", "altitud_m", "n_municipios"]
