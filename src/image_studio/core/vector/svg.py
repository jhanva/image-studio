"""SVG de los trazados y render propio con cv2.fillPoly (spec-vectorizar 3.6).

El render es el mismo para la vista previa, el PNG exportado y la medición de calidad.
"""

from __future__ import annotations

import cv2
import numpy as np

from image_studio.core.vector.bezier import flatten
from image_studio.core.vector.trace import Layer

_SHIFT = 4  # fillPoly con coordenadas en 1/16 de píxel
_ESCALA_SHIFT = 1 << _SHIFT


def _numero(v: float) -> str:
    texto = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if texto in ("-0", "") else texto


def _camino(contornos: list[list[np.ndarray]]) -> str:
    partes = []
    for curvas in contornos:
        x, y = curvas[0][0]
        partes.append(f"M{_numero(x)} {_numero(y)}")
        for c in curvas:
            partes.append(
                "C" + " ".join(f"{_numero(px)} {_numero(py)}" for px, py in c[1:])
            )
        partes.append("Z")
    return "".join(partes)


def to_svg(capas: list[Layer], ancho_px: int, alto_px: int, ancho_pulgadas: float) -> str:
    """SVG con viewBox en píxeles de la imagen y tamaño físico en pulgadas."""
    alto_pulgadas = ancho_pulgadas * alto_px / ancho_px
    lineas = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho_pulgadas:.3f}in" '
        f'height="{alto_pulgadas:.3f}in" viewBox="0 0 {ancho_px} {alto_px}">',
    ]
    for capa in capas:
        r, g, b = capa.color
        lineas.append(
            f'<path fill="#{r:02x}{g:02x}{b:02x}" fill-rule="evenodd" d="{_camino(capa.contornos)}"/>'
        )
    lineas.append("</svg>")
    return "\n".join(lineas) + "\n"


def _hacia_la_tinta(puntos: np.ndarray, hueco: bool, distancia: float) -> np.ndarray:
    """Desplaza el contorno cerrado `distancia` px hacia el lado con tinta.

    fillPoly redondea los bordes y pinta los píxeles cuyo centro está hasta medio píxel por fuera;
    medio píxel hacia adentro compensa ese crecimiento.
    """
    if len(puntos) < 3:
        return puntos
    x, y = puntos[:, 0], puntos[:, 1]
    area = float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    tangente = np.roll(puntos, -1, axis=0) - np.roll(puntos, 1, axis=0)
    normal = np.stack([-tangente[:, 1], tangente[:, 0]], 1)
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    # Con área positiva el interior del polígono queda a la izquierda; en un hueco la tinta va afuera.
    signo = (1.0 if area > 0 else -1.0) * (-1.0 if hueco else 1.0)
    return puntos + signo * distancia * normal


def render(capas: list[Layer], ancho: int, alto: int, escala: float = 1.0) -> np.ndarray:
    """RGBA uint8 de ancho x alto con los trazados escalados; alfa binario, sin antialiasing.

    Un píxel i de la imagen ocupa [i, i + 1]; fillPoly toma los enteros como centros de píxel.
    """
    salida = np.zeros((alto, ancho, 4), np.uint8)
    mascara = np.zeros((alto, ancho), np.uint8)
    paso = max(0.25, 0.5 / escala)
    for capa in capas:
        poligonos = []
        for curvas, hueco in zip(capa.contornos, capa.huecos):
            puntos = _hacia_la_tinta(flatten(curvas, paso) * escala, hueco, 0.5) - 0.5
            poligonos.append(np.round(puntos * _ESCALA_SHIFT).astype(np.int32).reshape(-1, 1, 2))
        mascara[:] = 0
        cv2.fillPoly(mascara, poligonos, 255, lineType=cv2.LINE_8, shift=_SHIFT)
        salida[mascara > 0] = (*capa.color, 255)
    return salida
