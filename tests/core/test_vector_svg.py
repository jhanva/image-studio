import xml.etree.ElementTree as ET

import cv2
import numpy as np

from image_studio.core.vector.settings import VectorSettings
from image_studio.core.vector.svg import render, to_svg
from image_studio.core.vector.trace import trace


def _iou(a, b):
    return (a & b).sum() / max(1, (a | b).sum())


def _dos_colores(n=200):
    indices = np.zeros((n, n), np.int16)
    indices[:, n // 2 :] = 1
    cv2.circle(indices, (n // 2, n // 2), n // 5, 2, -1)
    paleta = np.array([(230, 40, 40), (30, 90, 200), (250, 220, 40)], np.uint8)
    return indices, paleta


def test_svg_valido_con_un_path_por_capa():
    indices, paleta = _dos_colores()
    capas = trace(indices, paleta, VectorSettings())
    texto = to_svg(capas, 200, 200, 4.0)
    raiz = ET.fromstring(texto)
    assert raiz.get("width") == "4.000in" and raiz.get("height") == "4.000in"
    assert raiz.get("viewBox") == "0 0 200 200"
    caminos = raiz.findall("{http://www.w3.org/2000/svg}path")
    assert len(caminos) == len(capas) == 3
    assert {c.get("fill") for c in caminos} == {"#e62828", "#1e5ac8", "#fadc28"}
    assert all(c.get("fill-rule") == "evenodd" and c.get("d").startswith("M") for c in caminos)


def test_render_de_un_cuadrado_y_alfa_binario():
    indices = np.full((100, 100), -1, np.int16)
    indices[20:80, 30:70] = 0
    capas = trace(indices, np.array([(0, 0, 0)], np.uint8), VectorSettings())
    rgba = render(capas, 100, 100)
    assert set(np.unique(rgba[..., 3])) <= {0, 255}
    assert _iou(rgba[..., 3] > 0, indices >= 0) > 0.98
    grande = render(capas, 400, 400, 4.0)
    esperado = np.zeros((400, 400), bool)
    esperado[80:320, 120:280] = True
    assert _iou(grande[..., 3] > 0, esperado) > 0.98


def test_render_respeta_los_huecos():
    c = np.zeros((120, 120), np.uint8)
    cv2.circle(c, (60, 60), 45, 1, -1)
    cv2.circle(c, (60, 60), 20, 0, -1)
    indices = np.where(c > 0, 0, -1).astype(np.int16)
    rgba = render(trace(indices, np.array([(0, 0, 0)], np.uint8), VectorSettings()), 120, 120)
    assert rgba[60, 60, 3] == 0 and rgba[60, 20, 3] == 255
    assert _iou(rgba[..., 3] > 0, c > 0) > 0.97


def test_t8_sin_rendijas_entre_colores_vecinos():
    indices, paleta = _dos_colores()
    rgba = render(trace(indices, paleta, VectorSettings()), 200, 200)
    assert (rgba[..., 3] == 255).all()
    for i, color in enumerate(paleta):
        coincide = (rgba[..., :3] == color).all(-1)
        assert _iou(coincide, indices == i) > 0.97
