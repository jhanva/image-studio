"""Tono y saturación por gamas, y colorear (spec-editar 3.3).

Trabaja en HLS `float32` (matiz 0-360, luminosidad y saturación 0-1). Cada gama de color cubre un
rango de matiz con peso 1 y una transición lineal de 30 grados a cada lado; los ajustes de las
gamas se suman ponderados. Los grises (saturación baja) no reciben ajustes de gamas de color, porque
su matiz no significa nada. Saturación +100 duplica la saturación (con tope en 1) y -100 la anula;
luminosidad positiva mezcla hacia blanco y negativa hacia negro.
"""

from __future__ import annotations

import cv2
import numpy as np

from image_studio.core.edit.paralelo import por_franjas
from image_studio.core.edit.settings import (
    CENTROS,
    GAMAS,
    NEUTRO,
    TRANSICION,
    Gama,
    HueSaturationSettings,
)

SATURACION_GRIS = 0.15  # por debajo, el peso de las gamas de color baja hasta 0
PASOS_TABLA = 720  # tablas por matiz cada medio grado


def peso_gama(matiz: np.ndarray, centro: float, medio_ancho: float) -> np.ndarray:
    """Peso 0-1 de una gama para cada matiz (grados)."""
    d = np.abs((matiz - centro + 180.0) % 360.0 - 180.0)
    return np.clip((medio_ancho + TRANSICION - d) / TRANSICION, 0.0, 1.0).astype(np.float32)


def gama_de(rgb: np.ndarray) -> Gama:
    """La gama de color de un píxel, o Todos si es casi gris (para el ajuste sobre la imagen)."""
    h, _, s = cv2.cvtColor(np.asarray(rgb, np.float32).reshape(1, 1, 3) / 255.0, cv2.COLOR_RGB2HLS)[0, 0]
    if s < SATURACION_GRIS:
        return Gama.TODOS
    return min(CENTROS, key=lambda g: abs((h - CENTROS[g] + 180.0) % 360.0 - 180.0))


def _tablas(ajustes: HueSaturationSettings) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Suma ponderada de los ajustes de las gamas de color para cada matiz, cada medio grado."""
    matices = np.arange(PASOS_TABLA, dtype=np.float32) / (PASOS_TABLA / 360.0)
    tablas = np.zeros((3, PASOS_TABLA), np.float32)
    for gama, ajuste in zip(GAMAS, ajustes.gamas):
        if gama is Gama.TODOS or ajuste == NEUTRO:
            continue
        peso = peso_gama(matices, *ajustes.rango(gama))
        for i in range(3):
            tablas[i] += peso * ajuste[i]
    return tablas[0], tablas[1], tablas[2]


def hue_saturation(rgb: np.ndarray, ajustes: HueSaturationSettings) -> np.ndarray:
    """RGB uint8 ajustado. No modifica la entrada; con ajustes neutros devuelve una copia igual.

    Se procesa por franjas en paralelo (`paralelo.por_franjas`), con el mismo resultado que en una
    sola pasada.
    """
    if ajustes.es_neutro:
        return rgb.copy()
    tablas = None if ajustes.colorear else _tablas(ajustes)
    salida = np.empty_like(rgb)
    alto, ancho = rgb.shape[:2]
    por_franjas(alto, ancho, lambda y0, y1: _franja(rgb[y0:y1], salida[y0:y1], ajustes, tablas))
    return salida


def _franja(rgb: np.ndarray, salida: np.ndarray, ajustes: HueSaturationSettings, tablas) -> None:
    hls = cv2.cvtColor(rgb.astype(np.float32) * np.float32(1 / 255.0), cv2.COLOR_RGB2HLS)
    h, l, s = hls[..., 0], hls[..., 1], hls[..., 2]
    if ajustes.colorear:
        h[...] = ajustes.colorear_tono % 360.0
        s[...] = ajustes.colorear_saturacion / 100.0
        _luminosidad(l, ajustes.colorear_luminosidad)
    else:
        tono0, sat0, lum0 = ajustes.ajuste(Gama.TODOS)
        tabla_h, tabla_s, tabla_l = tablas
        hay_color = any(t.any() for t in tablas)
        if hay_color:
            indice = (h * np.float32(PASOS_TABLA / 360.0) + np.float32(0.5)).astype(np.int32)
            color = np.minimum(s * np.float32(1 / SATURACION_GRIS), np.float32(1.0))

        def delta(tabla: np.ndarray, todos: float):
            if hay_color and tabla.any():
                d = np.take(tabla, indice, mode="wrap")
                d *= color
                if todos:
                    d += np.float32(todos)
                return d
            return np.float32(todos) if todos else None

        dh, ds, dl = delta(tabla_h, tono0), delta(tabla_s, sat0), delta(tabla_l, lum0)
        if dh is not None:
            h += dh
            np.mod(h, np.float32(360.0), out=h)
        if ds is not None:
            s *= np.float32(1.0) + ds * np.float32(0.01)
            np.clip(s, 0.0, 1.0, out=s)
        if dl is not None:
            _luminosidad(l, dl)
    rgb_f = cv2.cvtColor(hls, cv2.COLOR_HLS2RGB)
    rgb_f *= np.float32(255.0)
    rgb_f += np.float32(0.5)
    np.clip(rgb_f, 0, 255, out=rgb_f)
    salida[...] = rgb_f.astype(np.uint8)


def _luminosidad(l: np.ndarray, delta) -> None:
    """En el lugar: delta positivo mezcla hacia blanco y negativo hacia negro (-100 a 100)."""
    if np.ndim(delta) == 0:
        d = float(delta) / 100.0
        if d >= 0:
            l += (1.0 - l) * np.float32(d)
        else:
            l *= np.float32(1.0 + d)
        return
    d = np.asarray(delta, np.float32) * np.float32(0.01)
    l[...] = np.where(d >= 0, l + (1.0 - l) * d, l * (1.0 + d))
