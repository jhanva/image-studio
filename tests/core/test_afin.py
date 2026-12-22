"""Transformación afín sin el límite de 32.766 px por lado de OpenCV."""

import cv2
import numpy as np
import pytest

from image_studio.core import afin
from image_studio.core.afin import transformar
from image_studio.core.edit.crop import crop
from image_studio.core.edit.settings import CropSettings


def _matriz(angulo: float, escala: float, ancho: int, alto: int) -> np.ndarray:
    return cv2.getRotationMatrix2D((ancho / 2, alto / 2), angulo, escala)


def _suave(ancho: int, alto: int) -> np.ndarray:
    y, x = np.mgrid[:alto, :ancho].astype(np.float32)
    return np.dstack([np.sin(x / 9), np.cos(y / 7), x / ancho, np.ones_like(x)]).astype(np.float32)


@pytest.mark.parametrize("angulo", [0, 5, 45, 90, -170])
@pytest.mark.parametrize("escala", [0.4, 1.0, 2.5])
def test_por_bloques_da_lo_mismo_que_de_una_vez(monkeypatch, angulo, escala):
    imagen, m = _suave(400, 300), _matriz(angulo, escala, 400, 300)
    entera = transformar(imagen, m, (380, 310), cv2.INTER_LANCZOS4)
    monkeypatch.setattr(afin, "LADO_MAXIMO", 64)
    bloques = transformar(imagen, m, (380, 310), cv2.INTER_LANCZOS4)
    # OpenCV redondea la posición a 1/32 de píxel: es la única diferencia posible.
    assert np.abs(entera - bloques)[8:-8, 8:-8].mean() < 0.005


def test_vecino_por_bloques_es_exacto_con_traslacion(monkeypatch):
    marcas = np.random.default_rng(0).integers(0, 3, (90, 500), np.uint8)
    m = np.array([[1.0, 0, 37], [0, 1, -12]])
    entera = transformar(marcas, m, (450, 100), cv2.INTER_NEAREST)
    monkeypatch.setattr(afin, "LADO_MAXIMO", 50)
    np.testing.assert_array_equal(transformar(marcas, m, (450, 100), cv2.INTER_NEAREST), entera)


@pytest.mark.parametrize("vertical", [False, True])
def test_girar_una_imagen_mas_larga_que_el_limite_de_opencv(vertical):
    rgb = np.zeros((40, 40000, 3), np.uint8)
    rgb[:, 39000:39100] = (255, 0, 0)
    ajustes = CropSettings(cx=20000, cy=20, ancho=40, alto=40000, angulo=90)
    if vertical:
        rgb = np.ascontiguousarray(rgb.transpose(1, 0, 2))
        ajustes = CropSettings(cx=20, cy=20000, ancho=40000, alto=40, angulo=-90)
    girada, _ = crop(rgb, None, ajustes)
    esperada = np.rot90(rgb, 1 if vertical else -1)
    assert girada.shape == esperada.shape
    assert np.abs(girada.astype(int) - esperada).max() <= 1
