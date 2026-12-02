import cv2
import numpy as np
import pytest

from image_studio.core.edit.hue_saturation import gama_de, hue_saturation, peso_gama
from image_studio.core.edit.settings import Gama, HueSaturationSettings


def _px(*colores):
    return np.array([colores], np.uint8)


def test_neutro_no_cambia_la_imagen():
    rgb = np.random.default_rng(0).integers(0, 256, (20, 30, 3), dtype=np.uint8)
    np.testing.assert_array_equal(hue_saturation(rgb, HueSaturationSettings()), rgb)


def test_e5_tono_120_lleva_rojo_a_verde():
    salida = hue_saturation(_px((255, 0, 0)), HueSaturationSettings().con_gama(Gama.TODOS, tono=120))
    assert np.abs(salida[0, 0].astype(int) - (0, 255, 0)).max() <= 1


def test_e5_saturacion_menos_100_da_la_luminosidad_hls():
    rgb = np.random.default_rng(1).integers(0, 256, (10, 10, 3), dtype=np.uint8)
    salida = hue_saturation(rgb, HueSaturationSettings().con_gama(Gama.TODOS, saturacion=-100))
    lum = cv2.cvtColor(rgb.astype(np.float32) / 255, cv2.COLOR_RGB2HLS)[..., 1] * 255
    assert (salida[..., 0] == salida[..., 1]).all() and (salida[..., 1] == salida[..., 2]).all()
    assert np.abs(salida[..., 0].astype(float) - lum).max() <= 1


def test_e6_gama_roja_no_toca_el_azul_y_el_borde_es_parcial():
    ajustes = HueSaturationSettings().con_gama(Gama.ROJOS, saturacion=-100)
    salida = hue_saturation(_px((255, 0, 0), (0, 0, 255)), ajustes)
    assert len(set(salida[0, 0].tolist())) == 1  # rojo -> gris
    np.testing.assert_array_equal(salida[0, 1], (0, 0, 255))
    # Matiz 45 (en la transición de 30 a 60): saturación reducida, no anulada.
    naranja = cv2.cvtColor(np.array([[[45.0, 0.5, 1.0]]], np.float32), cv2.COLOR_HLS2RGB)
    naranja8 = (naranja * 255 + 0.5).astype(np.uint8)
    s = hue_saturation(naranja8, ajustes)
    sat = cv2.cvtColor(s.astype(np.float32) / 255, cv2.COLOR_RGB2HLS)[0, 0, 2]
    assert 0.2 < sat < 0.8


def test_los_grises_no_reciben_ajustes_de_gamas_de_color():
    salida = hue_saturation(_px((128, 128, 128)), HueSaturationSettings().con_gama(Gama.ROJOS, luminosidad=80))
    np.testing.assert_array_equal(salida[0, 0], (128, 128, 128))


def test_luminosidad_y_colorear():
    blanco = hue_saturation(_px((100, 50, 20)), HueSaturationSettings().con_gama(Gama.TODOS, luminosidad=100))
    np.testing.assert_array_equal(blanco[0, 0], (255, 255, 255))
    negro = hue_saturation(_px((100, 50, 20)), HueSaturationSettings().con_gama(Gama.TODOS, luminosidad=-100))
    np.testing.assert_array_equal(negro[0, 0], (0, 0, 0))
    sepia = hue_saturation(_px((0, 0, 255), (255, 0, 0)), HueSaturationSettings(colorear=True, colorear_tono=30, colorear_saturacion=50))
    hls = cv2.cvtColor(sepia.astype(np.float32) / 255, cv2.COLOR_RGB2HLS)
    assert hls[0, :, 0] == pytest.approx([30, 30], abs=1.5)
    assert hls[0, :, 2] == pytest.approx([0.5, 0.5], abs=0.02)


def test_peso_y_gama_de_un_matiz():
    ajustes = HueSaturationSettings()
    h = np.array([0.0, 30.0, 45.0, 60.0, 180.0, 350.0], np.float32)
    np.testing.assert_allclose(peso_gama(h, *ajustes.rango(Gama.ROJOS)), [1, 1, 0.5, 0, 0, 1])
    assert gama_de(_px((250, 30, 30))[0, 0]) is Gama.ROJOS
    assert gama_de(_px((40, 60, 230))[0, 0]) is Gama.AZULES
    assert gama_de(_px((128, 128, 128))[0, 0]) is Gama.TODOS


def test_el_alfa_no_participa_y_la_entrada_no_cambia():
    rgb = np.random.default_rng(2).integers(0, 256, (8, 8, 3), dtype=np.uint8)
    copia = rgb.copy()
    hue_saturation(rgb, HueSaturationSettings().con_gama(Gama.TODOS, tono=40))
    np.testing.assert_array_equal(rgb, copia)
