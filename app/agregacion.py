"""Convierte series horarias (24 valores por día) en 4 periodos de 6 horas."""
from statistics import mean

HORAS_PERIODO = (0, 6, 12, 18)


def horas_a_6h(region, fecha, temp, precip, humedad, viento, fuente):
    """Cada argumento de serie es una lista de 24 valores (hora 0..23) de un día."""
    filas = []
    for h in HORAS_PERIODO:
        sl = slice(h, h + 6)
        t = [x for x in temp[sl] if x is not None]
        if not t:
            continue
        p = [x for x in precip[sl] if x is not None]
        rh = [x for x in humedad[sl] if x is not None]
        w = [x for x in viento[sl] if x is not None]
        filas.append({
            "region": region, "fecha": fecha, "hora": h,
            "temperatura": round(mean(t), 1),
            "temperatura_max": round(max(t), 1),
            "temperatura_min": round(min(t), 1),
            "precipitacion_mm": round(sum(p), 1) if p else None,
            "humedad_relativa": round(mean(rh)) if rh else None,
            "velocidad_viento": round(mean(w), 1) if w else None,
            "fuente": fuente,
        })
    return filas
