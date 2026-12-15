"""Proteger el sujeto con IA (spec-semitonos 12): la máscara del segmentador como marcas Proteger."""

from __future__ import annotations

import cv2
import numpy as np

from image_studio.core.halftone.settings import DPI_IMPRESION


def mm_a_px(mm: float) -> int:
    """Milímetros a píxeles de impresión (300 DPI), con signo."""
    return int(round(mm / 25.4 * DPI_IMPRESION))


def subject_marks(alfa_ia: np.ndarray, forma: tuple[int, int], margen_px: int) -> np.ndarray:
    """Máscara booleana del sujeto a la forma de impresión (alto, ancho).

    La máscara de la IA se interpola en lineal, se umbraliza al 50% y se encoge (margen negativo)
    o expande (positivo) con un disco de radio |margen_px|.
    """
    alto, ancho = forma
    alfa = alfa_ia.astype(np.float32, copy=False)
    if alfa.shape != (alto, ancho):
        alfa = cv2.resize(alfa, (ancho, alto), interpolation=cv2.INTER_LINEAR)
    mascara = (alfa >= 0.5).astype(np.uint8)
    if margen_px and mascara.any():
        r = abs(int(margen_px))
        disco = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
        operacion = cv2.dilate if margen_px > 0 else cv2.erode
        # Borde replicado: un sujeto cortado por el marco no se encoge desde el marco, que no es fondo.
        mascara = operacion(mascara, disco, borderType=cv2.BORDER_REPLICATE)
    return mascara.astype(bool)
