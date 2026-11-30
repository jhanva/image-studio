"""T1: calidad de forma del trazado propio (spec-vectorizar 3.8 y 6)."""

import cv2
import numpy as np
import pytest

from image_studio.core.vector.quantize import kmeans_lab
from image_studio.core.vector.settings import VectorSettings
from image_studio.core.vector.svg import render
from image_studio.core.vector.trace import trace

ESCALA = 4
LADO = 400
FONDO = (245, 245, 240)


def _circulos(img, s):
    cv2.circle(img, (130 * s, 140 * s), 90 * s, (220, 40, 40), -1)
    cv2.circle(img, (280 * s, 260 * s), 70 * s, (30, 90, 200), -1)
    cv2.circle(img, (280 * s, 260 * s), 30 * s, FONDO, -1)


def _poligonos(img, s):
    triangulo = np.array([[40, 360], [200, 360], [120, 60]]) * s
    estrella = []
    for i in range(10):
        r = 120 if i % 2 == 0 else 50
        a = -np.pi / 2 + i * np.pi / 5
        estrella.append([280 + r * np.cos(a), 220 + r * np.sin(a)])
    cv2.fillPoly(img, [triangulo.astype(np.int32)], (20, 140, 60))
    cv2.fillPoly(img, [(np.array(estrella) * s).astype(np.int32)], (250, 200, 30))


def _letras(img, s):
    # putText suaviza los bordes aunque se pida LINE_8: se dibuja una máscara y se binariza para
    # que la referencia tenga colores planos.
    for texto, origen, fuente, tamano, color, grosor in (
        ("DTF", (25, 190), cv2.FONT_HERSHEY_DUPLEX, 3.4, (20, 20, 20), 9),
        ("Ab", (70, 350), cv2.FONT_HERSHEY_SIMPLEX, 4.0, (200, 30, 120), 12),
    ):
        mascara = np.zeros(img.shape[:2], np.uint8)
        cv2.putText(mascara, texto, (origen[0] * s, origen[1] * s), fuente, tamano * s, 255, grosor * s)
        img[mascara >= 128] = color


def _caso(dibujar):
    grande = np.full((LADO * ESCALA, LADO * ESCALA, 3), FONDO, np.uint8)
    dibujar(grande, ESCALA)
    # Entrada a 400 px con antialiasing, como un PNG reducido.
    entrada = cv2.resize(grande, (LADO, LADO), interpolation=cv2.INTER_AREA)
    return grande, entrada


@pytest.mark.parametrize("dibujar", [_circulos, _poligonos, _letras], ids=["circulos", "poligonos", "letras"])
def test_t1_iou_por_color_a_4x(dibujar):
    grande, entrada = _caso(dibujar)
    colores = len(np.unique(grande.reshape(-1, 3), axis=0))
    visible = np.ones(entrada.shape[:2], bool)
    paleta, indices, _ = kmeans_lab(entrada, visible, colores)
    capas = trace(indices, paleta, VectorSettings())
    salida = render(capas, LADO * ESCALA, LADO * ESCALA, float(ESCALA))
    assert (salida[..., 3] == 255).all()
    for color in np.unique(grande.reshape(-1, 3), axis=0):
        verdad = (grande == color).all(-1)
        # El color de la paleta más cercano a este color original.
        cercano = paleta[np.argmin(np.abs(paleta.astype(int) - color.astype(int)).sum(1))]
        obtenido = (salida[..., :3] == cercano).all(-1)
        iou = (verdad & obtenido).sum() / (verdad | obtenido).sum()
        assert iou >= 0.95, (tuple(color), round(float(iou), 4))
