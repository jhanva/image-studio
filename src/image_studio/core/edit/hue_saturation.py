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

from image_studio.core.edit.settings import (
    CENTROS,
    GAMAS,
    NEUTRO,
    TRANSICION,
    Gama,
    HueSaturationSettings,
)

SATURACION_GRIS = 0.15  # por debajo, el peso de las gamas de color baja hasta 0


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


def hue_saturation(rgb: np.ndarray, ajustes: HueSaturationSettings) -> np.ndarray:
    """RGB uint8 ajustado. No modifica la entrada; con ajustes neutros devuelve una copia igual."""
    if ajustes.es_neutro:
        return rgb.copy()
    hls = cv2.cvtColor(rgb.astype(np.float32) / np.float32(255.0), cv2.COLOR_RGB2HLS)
    h, l, s = hls[..., 0], hls[..., 1], hls[..., 2]
    if ajustes.colorear:
        h[...] = ajustes.colorear_tono % 360.0
        s[...] = ajustes.colorear_saturacion / 100.0
        _luminosidad(l, ajustes.colorear_luminosidad)
    else:
        dh = np.zeros_like(h)
        ds = np.zeros_like(h)
        dl = np.zeros_like(h)
        color = np.clip(s / SATURACION_GRIS, 0.0, 1.0)
        for gama, (tono, saturacion, luminosidad) in zip(GAMAS, ajustes.gamas):
            if (tono, saturacion, luminosidad) == NEUTRO:
                continue
            if gama is Gama.TODOS:
                peso = np.float32(1.0)
            else:
                peso = peso_gama(h, *ajustes.rango(gama)) * color
            dh += peso * tono
            ds += peso * saturacion
            dl += peso * luminosidad
        h[...] = (h + dh) % 360.0
        s[...] = np.clip(s * (1.0 + ds / 100.0), 0.0, 1.0)
        _luminosidad(l, dl)
    salida = cv2.cvtColor(hls, cv2.COLOR_HLS2RGB)
    return np.clip(salida * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _luminosidad(l: np.ndarray, delta) -> None:
    """En el lugar: delta positivo mezcla hacia blanco y negativo hacia negro (-100 a 100)."""
    d = np.asarray(delta, np.float32) / 100.0
    l[...] = np.where(d >= 0, l + (1.0 - l) * d, l * (1.0 + d))
