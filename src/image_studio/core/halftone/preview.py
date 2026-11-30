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


def distance_view(
    rgba: np.ndarray, camiseta: Color, sigma_px: float, max_pixeles: int = 2_000_000
) -> np.ndarray:
    """RGB uint8 reducido a max_pixeles como máximo: salida sobre la camiseta, desenfocada en luz lineal."""
    alto, ancho = rgba.shape[:2]
    alfa = (rgba[..., 3] > 0).astype(np.float32)[..., None]
    fondo = _LINEAL[np.asarray(camiseta, np.uint8)]
    mezcla = _LINEAL[rgba[..., :3]] * alfa + fondo * (1.0 - alfa)
    escala = min(1.0, math.sqrt(max_pixeles / (alto * ancho)))
    if escala < 1.0:
        tamano = (max(1, int(ancho * escala)), max(1, int(alto * escala)))
        mezcla = cv2.resize(mezcla, tamano, interpolation=cv2.INTER_AREA)
        escala = tamano[0] / ancho
    sigma = sigma_px * escala
    if sigma > 0.3:
        mezcla = cv2.GaussianBlur(mezcla, (0, 0), sigma, borderType=cv2.BORDER_REFLECT)
    return np.clip(to_srgb(mezcla) + 0.5, 0, 255).astype(np.uint8)
