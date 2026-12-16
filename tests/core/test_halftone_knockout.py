import cv2
import numpy as np
import pytest

from image_studio.core.halftone.knockout import (
    BLANCO,
    NEGRO,
    auto_knockout,
    clean_edges,
    coverage,
    drop_small,
    knockout_color,
    restore_ink,
    tone_lut,
)
from image_studio.core.halftone.settings import HalftoneSettings, TintMode

UNICA = TintMode.UNICA


def _px(*colores):
    return np.array([colores], np.uint8)


def test_distancia_en_colores_conocidos():
    # Con alcance 1 y gamma 1, la cobertura es la distancia al color de la camiseta (spec 3.1).
    d = coverage(_px((0, 0, 0), (255, 0, 0), (51, 51, 51), (0, 0, 102)), NEGRO, 1.0, 1.0)
    np.testing.assert_allclose(d[0], [0.0, 1.0, 0.2, 0.4], atol=1e-6)
    gris = coverage(_px((128, 128, 128), (0, 128, 128), (255, 128, 128)), (128, 128, 128), 1.0, 1.0)
    np.testing.assert_allclose(gris[0], [0.0, 1.0, 1.0], atol=1e-6)


def test_s4_el_color_exacto_de_la_camiseta_no_tiene_cobertura():
    for k in (NEGRO, BLANCO, (30, 90, 200)):
        assert coverage(_px(k), k, 1.0, 1.0)[0, 0] == 0.0


def test_cobertura_con_alcance_y_gamma():
    rgb = _px((51, 0, 0), (102, 0, 0), (204, 0, 0))
    np.testing.assert_allclose(coverage(rgb, NEGRO, 1.0, 1.0)[0], [0.2, 0.4, 0.8], atol=1e-6)
    np.testing.assert_allclose(coverage(rgb, NEGRO, 0.5, 1.0)[0], [0.4, 0.8, 1.0], atol=1e-6)
    np.testing.assert_allclose(coverage(rgb, NEGRO, 1.0, 0.5)[0], np.sqrt([0.2, 0.4, 0.8]), atol=1e-6)


def test_s5_descartar_puntos_pequenos():
    cov = np.array([[0.01, 0.029, 0.5, 0.975, 0.99]], np.float32)
    drop_small(cov, 0.03)
    np.testing.assert_allclose(cov[0], [0.0, 0.0, 0.5, 1.0, 1.0])


def test_bordes_limpios_dilata_lo_solido_dentro_de_lo_visible():
    cov = np.full((5, 7), 0.5, np.float32)
    cov[2, 3] = 1.0
    visible = np.ones((5, 7), bool)
    visible[2, 4] = False
    clean_edges(cov, visible, 1)
    assert cov[1, 3] == cov[3, 3] == cov[2, 2] == 1.0
    assert cov[2, 4] == 0.5 and cov[0, 3] == 0.5 and cov[1, 2] == 0.5


def test_restaurar_color_deshace_la_mezcla():
    # Rojo puro al 50% sobre camiseta negra se ve (128, 0, 0).
    rgb = _px((128, 0, 0))
    cov = np.array([[128 / 255]], np.float32)
    assert tuple(restore_ink(rgb, cov, NEGRO, 1.0)[0, 0]) == (255, 0, 0)
    assert tuple(restore_ink(rgb, cov, NEGRO, 0.0)[0, 0]) == (128, 0, 0)
    medio = restore_ink(rgb, cov, NEGRO, 0.5)[0, 0, 0]
    assert 128 < medio < 255


def test_color_automatico_segun_el_marco():
    oscuro = np.full((6, 6, 3), 20, np.uint8)
    claro = np.full((6, 6, 3), 240, np.uint8)
    alfa = np.ones((6, 6), np.float32)
    assert auto_knockout(oscuro, alfa) == NEGRO
    assert auto_knockout(claro, alfa) == BLANCO
    assert knockout_color(HalftoneSettings(knockout="auto"), claro, alfa) == BLANCO
    assert knockout_color(HalftoneSettings(knockout="elegido", color_elegido=(1, 2, 3)), claro, alfa) == (1, 2, 3)


@pytest.mark.parametrize("k", [NEGRO, BLANCO])
@pytest.mark.parametrize("tinta", list(TintMode))
@pytest.mark.parametrize("tono", [None, (20, 40)])
def test_cobertura_es_float32_y_no_toca_la_entrada(k, tinta, tono):
    rgb = np.random.default_rng(0).integers(0, 256, (10, 10, 3), dtype=np.uint8)
    copia = rgb.copy()
    lut = tone_lut(*tono) if tono else None
    cov = coverage(rgb, k, 0.7, 1.3, lut, tinta)
    assert cov.dtype == np.float32 and 0 <= cov.min() and cov.max() <= 1
    np.testing.assert_array_equal(rgb, copia)


def _grises(*valores):
    return np.array([[(v, v, v) for v in valores]], np.uint8)


def test_tabla_de_tono():
    assert tone_lut(0, 0) is None
    brillo = tone_lut(100, 0)
    assert brillo.dtype == np.uint8 and brillo.shape == (256,)
    assert brillo[0] in (127, 128) and brillo[200] == 255
    oscuro = tone_lut(-100, 0)
    assert oscuro[100] == 0 and oscuro[255] in (127, 128)
    contraste = tone_lut(0, 50)
    assert abs(int(contraste[128]) - 128) <= 1
    assert int(contraste[140]) - int(contraste[116]) > 140 - 116
    assert contraste[0] == 0 and contraste[255] == 255


def test_el_tono_en_modo_original_equivale_a_ajustar_la_imagen():
    rgb = np.random.default_rng(1).integers(0, 256, (16, 16, 3), dtype=np.uint8)
    lut = tone_lut(-15, 60)
    for k in (NEGRO, BLANCO, (30, 90, 200)):
        np.testing.assert_array_equal(
            coverage(rgb, k, 0.8, 1.2, lut), coverage(cv2.LUT(rgb, lut), k, 0.8, 1.2)
        )


def test_s15_tinta_unica_sigue_la_luminancia():
    valores = (0, 51, 128, 204, 255)
    cov = coverage(_grises(*valores), BLANCO, 1.0, 1.0, None, UNICA)[0]
    np.testing.assert_allclose(cov, [(255 - v) / 255 for v in valores], atol=1 / 255)


def test_tinta_unica_usa_la_luminancia_y_no_el_maximo_por_canal():
    # Azul puro es oscuro (Y ~ 29) aunque un canal esté al máximo.
    azul = _px((0, 0, 255))
    assert coverage(azul, NEGRO, 1.0, 1.0)[0, 0] == 1.0
    assert coverage(azul, NEGRO, 1.0, 1.0, None, UNICA)[0, 0] < 0.15


def test_tinta_unica_con_camiseta_negra_crece_con_la_claridad():
    cov = coverage(_grises(0, 60, 120, 180, 255), NEGRO, 1.0, 1.0, None, UNICA)[0]
    assert cov[0] == 0.0 and cov[-1] == 1.0
    assert (np.diff(cov) > 0).all()


@pytest.mark.parametrize("tinta", list(TintMode))
def test_s16_el_contraste_separa_los_tonos_medios(tinta):
    grises = _grises(96, 160)
    sin = coverage(grises, BLANCO, 1.0, 1.0, None, tinta)[0]
    con = coverage(grises, BLANCO, 1.0, 1.0, tone_lut(0, 50), tinta)[0]
    assert con[0] - con[1] > sin[0] - sin[1]


@pytest.mark.parametrize("forma", [(1, 5), (2, 2), (3, 3), (40, 30), (2, 9)])
def test_border_pixels_coincide_con_la_mascara_completa(forma):
    from image_studio.core.halftone.knockout import border_pixels

    rng = np.random.default_rng(sum(forma))
    rgb = rng.integers(0, 256, (*forma, 3), dtype=np.uint8)
    alpha = (rng.random(forma) > 0.3).astype(np.float32)
    alto, ancho = forma
    marco = np.zeros(forma, bool)
    marco[0, :] = marco[-1, :] = marco[:, 0] = marco[:, -1] = True
    np.testing.assert_array_equal(border_pixels(rgb, alpha), rgb[marco & (alpha > 0)])
