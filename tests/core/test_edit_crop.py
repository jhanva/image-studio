import cv2
import numpy as np
import pytest

from image_studio.core.edit.crop import crop, rect_for_aspect, straighten_angle
from image_studio.core.edit.settings import CropSettings, Unidad


def _patron(alto=60, ancho=90):
    rng = np.random.default_rng(0)
    return rng.integers(0, 256, (alto, ancho, 3), dtype=np.uint8)


def test_e1_recorte_exacto_sin_rotacion():
    rgb = _patron()
    salida, alfa = crop(rgb, None, CropSettings(cx=40 + 25 / 2, cy=10 + 30 / 2, ancho=25, alto=30))
    np.testing.assert_array_equal(salida, rgb[10:40, 40:65])
    assert alfa is None  # sin transparencia de entrada ni de rotación, sigue sin alfa


def test_e2_rotar_90_coincide_con_rot90():
    rgb = _patron(40, 40)
    salida, _ = crop(rgb, None, CropSettings(cx=20, cy=20, ancho=40, alto=40, angulo=90))
    # Ángulo positivo: la imagen gira en sentido horario (rot90 con k=-1).
    esperado = np.rot90(rgb, k=-1)
    np.testing.assert_array_equal(salida[1:-1, 1:-1], esperado[1:-1, 1:-1])
    igual, _ = crop(rgb, None, CropSettings(cx=20, cy=20, ancho=40, alto=40, angulo=0))
    np.testing.assert_array_equal(igual, rgb)


def test_e3_enderezar():
    p0, p1 = (10.0, 50.0), (110.0, 50.0 + 100.0 * np.tan(np.radians(5)))
    assert straighten_angle(p0, p1) == pytest.approx(-5.0)
    # Una línea casi vertical endereza a vertical.
    assert straighten_angle((50.0, 0.0), (50.0 + 100 * np.tan(np.radians(3)), 100.0)) == pytest.approx(3.0)


def test_e4_medida_de_impresion():
    rgb = _patron(300, 200)
    salida, _ = crop(rgb, None, CropSettings(cx=100, cy=150, ancho=200, alto=300, medida=(10, 15, Unidad.CM, 300)))
    assert salida.shape[:2] == (1772, 1181)


def test_la_rotacion_deja_transparentes_las_esquinas():
    rgb = np.full((100, 100, 3), 200, np.uint8)
    salida, alfa = crop(rgb, None, CropSettings(cx=50, cy=50, ancho=100, alto=100, angulo=30))
    assert alfa is not None and alfa[0, 0] == 0.0 and alfa[50, 50] == pytest.approx(1.0)


def test_e7_rotar_un_circulo_no_oscurece_el_borde():
    rgb = np.zeros((120, 120, 3), np.uint8)
    rgb[...] = 255
    alfa = np.zeros((120, 120), np.float32)
    cv2.circle(alfa, (60, 60), 40, 1.0, -1, cv2.LINE_AA)
    rgb[alfa == 0] = 0  # el color de lo transparente no debe filtrarse al borde
    salida, alfa_salida = crop(rgb, alfa, CropSettings(cx=60, cy=60, ancho=120, alto=120, angulo=17))
    visibles = alfa_salida > 0.02
    assert salida[visibles].min() >= 250


def test_proporcion_centrada():
    assert rect_for_aspect(400, 300, 1.0) == (50.0, 0.0, 350.0, 300.0)
    assert rect_for_aspect(400, 300, 16 / 9) == pytest.approx((0.0, 37.5, 400.0, 262.5))
