import cv2
import numpy as np

from image_studio.core.vector.settings import VectorSettings
from image_studio.core.vector.trace import find_corners, layer_order, resample, subpixel_contours, trace


def _indices(mascaras):
    """Índices a partir de máscaras (la última manda); -1 donde ninguna aplica."""
    indices = np.full(mascaras[0].shape, -1, np.int16)
    for i, m in enumerate(mascaras):
        indices[m] = i
    return indices


def test_contorno_subpixel_de_un_cuadrado_no_se_encoge():
    m = np.zeros((100, 100), bool)
    m[20:80, 30:70] = True
    contornos = subpixel_contours(m, 1.0)
    assert len(contornos) == 1 and not contornos[0][1]
    puntos = contornos[0][0]
    assert abs(puntos[:, 0].min() - 30) < 0.4 and abs(puntos[:, 0].max() - 70) < 0.4
    assert abs(puntos[:, 1].min() - 20) < 0.4 and abs(puntos[:, 1].max() - 80) < 0.4


def test_esquinas_del_cuadrado_y_ninguna_en_el_circulo():
    m = np.zeros((120, 120), bool)
    m[20:100, 20:100] = True
    cuadrado = resample(subpixel_contours(m, 1.0)[0][0])
    assert len(find_corners(cuadrado, 95.0, 1.0)) == 4
    c = np.zeros((120, 120), np.uint8)
    cv2.circle(c, (60, 60), 40, 1, -1)
    circulo = resample(subpixel_contours(c.astype(bool), 1.0)[0][0])
    assert len(find_corners(circulo, 95.0, 1.0)) == 0
    chico = np.zeros((40, 40), np.uint8)
    cv2.circle(chico, (20, 20), 6, 1, -1)
    assert len(find_corners(resample(subpixel_contours(chico.astype(bool), 1.0)[0][0]), 95.0, 1.0)) == 0
    assert len(find_corners(cuadrado, 0.0, 1.0)) == 0


def test_anillo_con_exterior_y_hueco():
    c = np.zeros((120, 120), np.uint8)
    cv2.circle(c, (60, 60), 45, 1, -1)
    cv2.circle(c, (60, 60), 20, 0, -1)
    contornos = subpixel_contours(c.astype(bool), 1.0)
    assert sorted(h for _, h in contornos) == [False, True]


def test_orden_por_area_y_capas_apiladas():
    fondo = np.ones((100, 100), bool)
    chico = np.zeros((100, 100), bool)
    chico[40:60, 40:60] = True
    indices = _indices([fondo, chico])
    assert layer_order(indices, 2) == [0, 1]
    paleta = np.array([(10, 10, 10), (200, 0, 0)], np.uint8)
    capas = trace(indices, paleta, VectorSettings())
    assert [c.color for c in capas] == [(10, 10, 10), (200, 0, 0)]
    # La capa de abajo cubre también lo que se pinta encima: un solo contorno, sin hueco.
    assert len(capas[0].contornos) == 1


def test_quitar_manchas():
    m = np.zeros((100, 100), bool)
    m[10:60, 10:60] = True
    m[80:82, 80:82] = True
    indices = _indices([m])
    paleta = np.array([(0, 0, 0)], np.uint8)
    assert len(trace(indices, paleta, VectorSettings(quitar_manchas=16))[0].contornos) == 1
    assert len(trace(indices, paleta, VectorSettings(quitar_manchas=0, suavizado=0.3))[0].contornos) == 2


def test_nada_visible():
    indices = np.full((10, 10), -1, np.int16)
    assert trace(indices, np.zeros((0, 3), np.uint8), VectorSettings()) == []
