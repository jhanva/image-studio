import cv2
import numpy as np
import pytest

from image_studio.core.edit.resize import interpolacion, resize
from image_studio.core.edit.settings import ResampleMethod


def test_tamano_y_metodos():
    rgb = np.random.default_rng(0).integers(0, 256, (100, 200, 3), dtype=np.uint8)
    for metodo in ResampleMethod:
        salida, alfa = resize(rgb, None, 50, 25, metodo)
        assert salida.shape == (25, 50, 3) and salida.dtype == np.uint8 and alfa is None
    assert interpolacion(ResampleMethod.AUTOMATICO, (200, 100), (50, 25)) == cv2.INTER_AREA
    assert interpolacion(ResampleMethod.AUTOMATICO, (200, 100), (400, 200)) == cv2.INTER_LANCZOS4
    igual, _ = resize(rgb, None, 200, 100)
    np.testing.assert_array_equal(igual, rgb)


def test_vecino_conserva_los_colores_del_pixel_art():
    rgb = np.zeros((4, 4, 3), np.uint8)
    rgb[:2, :2] = (255, 0, 0)
    salida, _ = resize(rgb, None, 16, 16, ResampleMethod.VECINO)
    assert len(np.unique(salida.reshape(-1, 3), axis=0)) == 2


def test_e7_reducir_un_circulo_no_oscurece_el_borde():
    rgb = np.zeros((400, 400, 3), np.uint8)
    rgb[...] = 255
    alfa = np.zeros((400, 400), np.float32)
    cv2.circle(alfa, (200, 200), 150, 1.0, -1)
    rgb[alfa == 0] = 0
    salida, alfa_salida = resize(rgb, alfa, 97, 97)
    visibles = alfa_salida > 0.02
    assert visibles.any() and salida[visibles].min() >= 250


def test_sin_techo_de_pixeles():
    rgb, _ = resize(np.zeros((2, 2, 3), np.uint8), None, 10000, 6001)  # 60,01 MP
    assert rgb.shape == (6001, 10000, 3)
