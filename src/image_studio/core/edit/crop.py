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

from image_studio.core.edit.paralelo import por_franjas
from image_studio.core.edit.resize import resize, scale_matrix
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

    # Premultiplicado: el color de lo transparente no se mezcla con lo visible. Color y alfa van en
    # un solo arreglo de 4 canales para girarlos juntos.
    premult = np.empty((alto_img, ancho_img, 4), np.float32)

    def premultiplicar(y0: int, y1: int) -> None:
        if alpha is None:
            premult[y0:y1, :, :3] = rgb[y0:y1]
            premult[y0:y1, :, 3] = 1.0
        else:
            a = alpha[y0:y1].astype(np.float32)
            np.multiply(rgb[y0:y1], a[..., None], out=premult[y0:y1, :, :3], dtype=np.float32)
            premult[y0:y1, :, 3] = a

    por_franjas(alto_img, ancho_img, premultiplicar)
    m = _matriz(ajustes, ancho, alto)
    banderas = cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP
    girado = cv2.warpAffine(premult, m, (ancho, alto), flags=banderas, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    del premult
    rgb_r = np.empty((alto, ancho, 3), np.uint8)
    alfa_r = np.empty((alto, ancho), np.float32)

    def despremultiplicar(y0: int, y1: int) -> None:
        a = np.clip(girado[y0:y1, :, 3], 0.0, 1.0)
        alfa_r[y0:y1] = a
        with np.errstate(divide="ignore"):
            inversa = np.where(a > 1e-4, np.float32(1.0) / a, np.float32(0.0))
        color = girado[y0:y1, :, :3] * inversa[..., None]
        color += np.float32(0.5)
        np.clip(color, 0, 255, out=color)
        rgb_r[y0:y1] = color.astype(np.uint8)

    por_franjas(alto, ancho, despremultiplicar)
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


def crop_matrix(ajustes: CropSettings) -> np.ndarray:
    """Afín 3x3 de índices de píxel del resultado de `crop` a índices de la imagen recortada.

    Incluye el giro y, si hay medida de impresión, el remuestreo final a esa medida.
    """
    ancho, alto = round(ajustes.ancho), round(ajustes.alto)
    matriz = np.vstack([_matriz(ajustes, ancho, alto), [0.0, 0.0, 1.0]])
    if ajustes.medida_px is not None:
        matriz = matriz @ scale_matrix((ancho, alto), ajustes.medida_px)
    return matriz
