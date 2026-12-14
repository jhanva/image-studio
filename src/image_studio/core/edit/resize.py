"""Tamaño de imagen (spec-editar 3.4): remuestreo con alfa premultiplicado.

Automático usa área al reducir (sin moiré ni dientes) y Lanczos al ampliar. El color se remuestrea
premultiplicado por el alfa para que los bordes transparentes no se oscurezcan.
"""

from __future__ import annotations

import cv2
import numpy as np

from image_studio.core.edit.settings import MAX_PIXELES, ResampleMethod

_INTERPOLACION = {
    ResampleMethod.LANCZOS: cv2.INTER_LANCZOS4,
    ResampleMethod.BICUBICO: cv2.INTER_CUBIC,
    ResampleMethod.BILINEAL: cv2.INTER_LINEAR,
    ResampleMethod.VECINO: cv2.INTER_NEAREST,
}


def interpolacion(metodo: ResampleMethod, origen: tuple[int, int], destino: tuple[int, int]) -> int:
    metodo = ResampleMethod(metodo)
    if metodo is ResampleMethod.AUTOMATICO:
        reduce = destino[0] * destino[1] < origen[0] * origen[1]
        return cv2.INTER_AREA if reduce else cv2.INTER_LANCZOS4
    return _INTERPOLACION[metodo]


def resize(
    rgb: np.ndarray,
    alpha: np.ndarray | None,
    ancho: int,
    alto: int,
    metodo: ResampleMethod = ResampleMethod.AUTOMATICO,
) -> tuple[np.ndarray, np.ndarray | None]:
    """RGB uint8 y alfa float32 (None si no había alfa) de ancho x alto."""
    if ancho * alto > MAX_PIXELES:
        raise ValueError("El tamaño supera el máximo de 60 MP")
    alto_o, ancho_o = rgb.shape[:2]
    if (ancho, alto) == (ancho_o, alto_o):
        return rgb.copy(), None if alpha is None else alpha.copy()
    modo = interpolacion(metodo, (ancho_o, alto_o), (ancho, alto))
    if alpha is None:
        return cv2.resize(rgb, (ancho, alto), interpolation=modo), None
    alfa = alpha.astype(np.float32)
    premult = rgb.astype(np.float32) * alfa[..., None]
    color = cv2.resize(premult, (ancho, alto), interpolation=modo)
    alfa_r = np.clip(cv2.resize(alfa, (ancho, alto), interpolation=modo), 0.0, 1.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        rgb_r = np.where(alfa_r[..., None] > 1e-4, color / alfa_r[..., None], 0.0)
    return np.clip(rgb_r + 0.5, 0, 255).astype(np.uint8), alfa_r


def scale_matrix(origen: tuple[int, int], destino: tuple[int, int]) -> np.ndarray:
    """Afín 3x3 de índices de píxel de una imagen de tamaño `destino` (ancho, alto) a los de la
    imagen `origen` de la que se remuestreó: el centro del píxel i está en i + 0.5."""
    sx, sy = origen[0] / destino[0], origen[1] / destino[1]
    return np.array([[sx, 0.0, 0.5 * sx - 0.5], [0.0, sy, 0.5 * sy - 0.5], [0.0, 0.0, 1.0]])
