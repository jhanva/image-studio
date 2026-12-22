"""Transformación afín de imágenes de cualquier tamaño.

`cv2.warpAffine` rechaza las imágenes con un lado de 32.767 px o más (un rollo de 3 m a 300 DPI
mide 35.433). Cuando alguna lo supera, el resultado se arma por bloques, cada uno con la zona de
la imagen que necesita.
"""

from __future__ import annotations

import cv2
import numpy as np

LADO_MAXIMO = 32_766
_BORDE = 8  # Lanczos lee hasta 4 px a cada lado; el resto cubre el redondeo de la posición


def transformar(
    imagen: np.ndarray, matriz: np.ndarray, tamano: tuple[int, int], interpolacion: int
) -> np.ndarray:
    """`matriz` (2x3) lleva los índices del resultado, de `tamano` (ancho, alto), a los de la
    imagen. Lo que cae fuera de la imagen queda en 0."""
    ancho, alto = tamano
    alto_o, ancho_o = imagen.shape[:2]
    if max(ancho, alto, ancho_o, alto_o) <= LADO_MAXIMO:
        return _warp(imagen, matriz, tamano, interpolacion)
    salida = np.zeros((alto, ancho, *imagen.shape[2:]), imagen.dtype)
    pendientes = [(0, 0, ancho, alto)]
    while pendientes:
        x0, y0, x1, y1 = pendientes.pop()
        esquinas = np.array([[x0, x1, x0, x1], [y0, y0, y1, y1], [1, 1, 1, 1]], np.float64)
        origen = matriz @ esquinas
        ox0, oy0 = np.maximum(np.floor(origen.min(axis=1)) - _BORDE, 0).astype(int)
        ox1, oy1 = np.minimum(np.ceil(origen.max(axis=1)) + _BORDE + 1, (ancho_o, alto_o)).astype(int)
        if ox0 >= ox1 or oy0 >= oy1:
            continue  # el bloque entero cae fuera de la imagen
        w, h = x1 - x0, y1 - y0
        if max(w, h, ox1 - ox0, oy1 - oy0) > LADO_MAXIMO and max(w, h) > 1:
            if w >= h:
                medio = x0 + w // 2
                pendientes += [(x0, y0, medio, y1), (medio, y0, x1, y1)]
            else:
                medio = y0 + h // 2
                pendientes += [(x0, y0, x1, medio), (x0, medio, x1, y1)]
            continue
        local = np.array(matriz, np.float64)
        local[:, 2] += local[:, 0] * x0 + local[:, 1] * y0 - (ox0, oy0)
        salida[y0:y1, x0:x1] = _warp(imagen[oy0:oy1, ox0:ox1], local, (w, h), interpolacion)
    return salida


def _warp(imagen: np.ndarray, matriz: np.ndarray, tamano: tuple[int, int], interpolacion: int) -> np.ndarray:
    return cv2.warpAffine(
        imagen, matriz, tamano, flags=interpolacion | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_CONSTANT, borderValue=0,
    )
