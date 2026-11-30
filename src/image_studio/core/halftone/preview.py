"""Vista a distancia: cómo se percibe el semitono sobre la camiseta (spec 8.4). Solo para mostrar."""

from __future__ import annotations

import math

import cv2
import numpy as np

from image_studio.core.halftone.settings import Color


def to_linear(valores: np.ndarray) -> np.ndarray:
    """sRGB 0-255 a luz lineal 0-1 (float32)."""
    c = np.asarray(valores, np.float64) / 255.0
    lineal = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return lineal.astype(np.float32)


def to_srgb(lineal: np.ndarray) -> np.ndarray:
    """Luz lineal 0-1 a sRGB 0-255 (float64, sin redondear)."""
    l = np.clip(np.asarray(lineal, np.float64), 0.0, 1.0)
    return 255.0 * np.where(l <= 0.0031308, l * 12.92, 1.055 * np.power(l, 1 / 2.4) - 0.055)


_LINEAL = to_linear(np.arange(256))
_LINEAL16 = np.round(_LINEAL * 65535).astype(np.uint16)
# Luz lineal en 65536 niveles a sRGB uint8: evita la potencia por píxel al volver.
_A_SRGB = np.clip(to_srgb(np.arange(65536) / 65535.0) + 0.5, 0, 255).astype(np.uint8)


def distance_view(
    rgba: np.ndarray, camiseta: Color, sigma_px: float, max_pixeles: int = 2_000_000
) -> np.ndarray:
    """RGB uint8 reducido a max_pixeles como máximo: salida sobre la camiseta, desenfocada en luz lineal.

    La mezcla con la camiseta es lineal (`tinta + camiseta * (1 - alfa)` con el RGB en 0 donde no
    hay tinta) y la reducción por área también, así que se reduce primero y se mezcla después.
    """
    alto, ancho = rgba.shape[:2]
    alfa = cv2.compare(rgba[..., 3], 0, cv2.CMP_GT)
    rgb = cv2.cvtColor(rgba, cv2.COLOR_RGBA2RGB)
    rgb = cv2.bitwise_and(rgb, rgb, mask=alfa)
    lineal = cv2.LUT(rgb, _LINEAL16)
    escala = min(1.0, math.sqrt(max_pixeles / (alto * ancho)))
    if escala < 1.0:
        tamano = (max(1, int(ancho * escala)), max(1, int(alto * escala)))
        lineal = cv2.resize(lineal, tamano, interpolation=cv2.INTER_AREA)
        alfa = cv2.resize(alfa, tamano, interpolation=cv2.INTER_AREA)
        escala = tamano[0] / ancho
    cubierto = alfa.astype(np.float32) / np.float32(255.0)
    fondo = _LINEAL[np.asarray(camiseta, np.uint8)]
    mezcla = lineal.astype(np.float32) / np.float32(65535.0) + fondo * (1.0 - cubierto)[..., None]
    sigma = sigma_px * escala
    if sigma > 0.3:
        mezcla = cv2.GaussianBlur(mezcla, (0, 0), sigma, borderType=cv2.BORDER_REFLECT)
    niveles = np.clip(mezcla * np.float32(65535.0) + np.float32(0.5), 0, 65535).astype(np.uint16)
    return _A_SRGB[niveles]
