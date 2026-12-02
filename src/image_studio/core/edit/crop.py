"""Recorte con rotación y enderezar (spec-editar 3.2).

El marco es un rectángulo de la imagen original; la imagen gira bajo él (`angulo`, horario). Un
píxel (u, v) del resultado sale del punto `c + R(-angulo) (u + 0.5 - ancho / 2, v + 0.5 - alto / 2)`
de la imagen, con interpolación Lanczos sobre color premultiplicado por el alfa para que lo
transparente no oscurezca los bordes. Lo que queda fuera de la imagen original es transparente.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

from image_studio.core.edit.resize import resize
from image_studio.core.edit.settings import CropSettings


def _matriz(ajustes: CropSettings, ancho: int, alto: int) -> np.ndarray:
    """Afín de índices del resultado a índices de la imagen (para WARP_INVERSE_MAP)."""
    a = math.radians(-ajustes.angulo)
    cos, sin = math.cos(a), math.sin(a)
    # Centro del marco en índices de píxel (el centro del píxel i está en i + 0.5).
    cx, cy = ajustes.cx - 0.5, ajustes.cy - 0.5
    ox, oy = (ancho - 1) / 2.0, (alto - 1) / 2.0
    return np.array(
        [[cos, -sin, cx - cos * ox + sin * oy], [sin, cos, cy - sin * ox - cos * oy]], np.float64
    )


def _es_traslacion_entera(ajustes: CropSettings, ancho: int, alto: int) -> bool:
    x0, y0 = ajustes.cx - ancho / 2, ajustes.cy - alto / 2
    return ajustes.angulo % 360 == 0 and float(x0).is_integer() and float(y0).is_integer()


def crop(rgb: np.ndarray, alpha: np.ndarray | None, ajustes: CropSettings) -> tuple[np.ndarray, np.ndarray | None]:
    """RGB uint8 y alfa float32 (o None si todo queda opaco y no había alfa)."""
    ancho, alto = round(ajustes.ancho), round(ajustes.alto)
    alto_img, ancho_img = rgb.shape[:2]
    if _es_traslacion_entera(ajustes, ancho, alto):
        x0, y0 = int(ajustes.cx - ancho / 2), int(ajustes.cy - alto / 2)
        dentro = x0 >= 0 and y0 >= 0 and x0 + ancho <= ancho_img and y0 + alto <= alto_img
        if dentro:
            rgb_r = rgb[y0 : y0 + alto, x0 : x0 + ancho].copy()
            alfa_r = None if alpha is None else alpha[y0 : y0 + alto, x0 : x0 + ancho].copy()
            return _a_medida(rgb_r, alfa_r, ajustes)

    alfa = np.ones((alto_img, ancho_img), np.float32) if alpha is None else alpha.astype(np.float32)
    # Premultiplicado: el color de lo transparente no se mezcla con lo visible.
    premult = rgb.astype(np.float32) * alfa[..., None]
    m = _matriz(ajustes, ancho, alto)
    banderas = cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP
    color = cv2.warpAffine(premult, m, (ancho, alto), flags=banderas, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    alfa_r = cv2.warpAffine(alfa, m, (ancho, alto), flags=banderas, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    np.clip(alfa_r, 0.0, 1.0, out=alfa_r)
    with np.errstate(divide="ignore", invalid="ignore"):
        rgb_r = np.where(alfa_r[..., None] > 1e-4, color / alfa_r[..., None], 0.0)
    rgb_r = np.clip(rgb_r + 0.5, 0, 255).astype(np.uint8)
    if alpha is None and float(alfa_r.min()) >= 1.0 - 1e-4:
        alfa_r = None
    return _a_medida(rgb_r, alfa_r, ajustes)


def _a_medida(rgb: np.ndarray, alpha: np.ndarray | None, ajustes: CropSettings):
    if ajustes.medida_px is None:
        return rgb, alpha
    ancho, alto = ajustes.medida_px
    return resize(rgb, alpha, ancho, alto)


def straighten_angle(p0: tuple[float, float], p1: tuple[float, float]) -> float:
    """Ángulo de giro (horario) que deja la línea p0-p1 horizontal o vertical, la más cercana."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    theta = math.degrees(math.atan2(dy, dx))  # en coordenadas de imagen (y hacia abajo)
    # Llevar a (-90, 90] y luego al eje más cercano.
    while theta > 90:
        theta -= 180
    while theta <= -90:
        theta += 180
    if abs(theta) <= 45:
        return -theta
    return 90 - theta if theta > 0 else -90 - theta


def rect_for_aspect(ancho: float, alto: float, proporcion: float) -> tuple[float, float, float, float]:
    """El rectángulo más grande con esa proporción (ancho / alto), centrado en la imagen."""
    if ancho / alto > proporcion:
        w, h = alto * proporcion, alto
    else:
        w, h = ancho, ancho / proporcion
    x0, y0 = (ancho - w) / 2, (alto - h) / 2
    return x0, y0, x0 + w, y0 + h
