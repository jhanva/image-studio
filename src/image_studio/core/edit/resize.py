"""Tamaño de imagen (spec-editar 3.4): remuestreo con alfa premultiplicado.

Automático usa área al reducir (sin moiré ni dientes) y Lanczos al ampliar. El color se remuestrea
premultiplicado por el alfa para que los bordes transparentes no se oscurezcan.
"""

from __future__ import annotations

import cv2
import numpy as np

from image_studio.core.edit.settings import ResampleMethod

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


_FILAS_TROZO = 512


def remuestrear_premultiplicado(
    rgb: np.ndarray, alpha: np.ndarray, tamano: tuple[int, int], interpolacion: int
) -> tuple[np.ndarray, np.ndarray]:
    """RGB uint8 y alfa float32 de tamaño (ancho, alto), con el color premultiplicado por el alfa.

    Sin premultiplicar, el color de lo transparente (a menudo negro o restos sin sentido) se
    mezcla en los bordes y deja un halo oscuro. Para gastar poca memoria el color premultiplicado
    va en 16 bits (rgb * alfa * 257, error menor a medio nivel de 8 bits) y se calcula por franjas.
    Una imagen opaca se remuestrea directo y su alfa queda en 1 exacto.
    """
    ancho, alto = tamano
    if float(alpha.min()) >= 1.0:
        return cv2.resize(rgb, tamano, interpolation=interpolacion), np.ones((alto, ancho), np.float32)
    premult = np.empty(rgb.shape, np.uint16)
    for y in range(0, rgb.shape[0], _FILAS_TROZO):
        trozo = rgb[y : y + _FILAS_TROZO].astype(np.float32)
        trozo *= alpha[y : y + _FILAS_TROZO, :, None] * np.float32(257.0)
        trozo += np.float32(0.5)
        premult[y : y + _FILAS_TROZO] = trozo  # trunca: el máximo, 255 * 257 + 0.5, cabe en 16 bits
    color = cv2.resize(premult, tamano, interpolation=interpolacion)
    del premult
    alfa_r = cv2.resize(alpha.astype(np.float32, copy=False), tamano, interpolation=interpolacion)
    np.clip(alfa_r, 0.0, 1.0, out=alfa_r)
    salida = np.empty((alto, ancho, 3), np.uint8)
    for y in range(0, alto, _FILAS_TROZO):
        a = alfa_r[y : y + _FILAS_TROZO, :, None]
        trozo = color[y : y + _FILAS_TROZO].astype(np.float32)
        with np.errstate(divide="ignore", invalid="ignore"):
            trozo /= a * np.float32(257.0)
        trozo = np.where(a > 1e-4, trozo, 0.0)
        np.clip(trozo + 0.5, 0, 255, out=trozo)
        salida[y : y + _FILAS_TROZO] = trozo
    return salida, alfa_r


def scale_matrix(origen: tuple[int, int], destino: tuple[int, int]) -> np.ndarray:
    """Afín 3x3 de índices de píxel de una imagen de tamaño `destino` (ancho, alto) a los de la
    imagen `origen` de la que se remuestreó: el centro del píxel i está en i + 0.5."""
    sx, sy = origen[0] / destino[0], origen[1] / destino[1]
    return np.array([[sx, 0.0, 0.5 * sx - 0.5], [0.0, sy, 0.5 * sy - 0.5], [0.0, 0.0, 1.0]])
