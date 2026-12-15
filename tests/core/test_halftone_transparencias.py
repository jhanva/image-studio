"""Color a eliminar Ninguno: solo las semitransparencias se traman (spec-semitonos 11)."""

from dataclasses import replace

import numpy as np
import pytest

from image_studio.core.halftone.calibration import COLUMNAS, LADO, PESOS, calibration_chart, patch_origin
from image_studio.core.halftone.knockout import BLANCO, NEGRO, knockout_color
from image_studio.core.halftone.render import render
from image_studio.core.halftone.settings import HalftoneSettings, KnockoutMode

AZUL = (180, 200, 255)


def _render(rgb, alpha, **ajustes):
    alto, ancho = alpha.shape
    ajustes = HalftoneSettings(knockout=KnockoutMode.NINGUNO, **ajustes)
    return render(
        rgb, alpha, np.zeros((alto, ancho), bool), np.zeros((alto, ancho), np.uint8), ajustes,
        knockout_color(ajustes, rgb, alpha),
    )


def test_s43_lo_opaco_sale_solido_con_su_color():
    rgb = np.zeros((40, 120, 3), np.uint8)
    rgb[:, 40:80] = (50, 50, 50)
    rgb[:, 80:] = 255
    salida = _render(rgb, np.ones((40, 120), np.float32))
    assert (salida[..., 3] == 255).all()
    assert (salida[..., :3] == rgb).all()


@pytest.mark.parametrize("a", [0.1, 0.3, 0.5, 0.7, 0.9])
def test_s44_la_fraccion_con_tinta_es_el_alfa(a):
    rgb = np.empty((512, 512, 3), np.uint8)
    rgb[...] = AZUL
    salida = _render(
        rgb, np.full((512, 512), a, np.float32),
        descartar=0, bordes_limpios_px=0, punto_minimo_mm=0, hueco_minimo_mm=0,
    )
    assert abs((salida[..., 3] > 0).mean() - a) < 0.02


def test_s45_s46_puntos_opacos_con_el_rgb_del_humo():
    rgb = np.empty((200, 200, 3), np.uint8)
    rgb[...] = AZUL
    salida = _render(rgb, np.full((200, 200), 0.4, np.float32), restaurar=100)
    assert set(np.unique(salida[..., 3])) == {0, 255}
    assert (salida[salida[..., 3] == 255][:, :3] == AZUL).all()


def test_tinta_unica_pinta_los_puntos_con_su_color():
    rgb = np.empty((100, 100, 3), np.uint8)
    rgb[...] = AZUL
    salida = _render(rgb, np.full((100, 100), 0.5, np.float32), tinta="unica", color_tinta=(255, 255, 255))
    assert (salida[salida[..., 3] == 255][:, :3] == 255).all()


def test_alcance_y_peso_actuan_sobre_el_alfa():
    rgb = np.empty((256, 256, 3), np.uint8)
    rgb[...] = AZUL
    alpha = np.full((256, 256), 0.4, np.float32)
    base = dict(descartar=0, bordes_limpios_px=0, punto_minimo_mm=0, hueco_minimo_mm=0)
    assert (_render(rgb, alpha, alcance=40, **base)[..., 3] == 255).all()
    normal = (_render(rgb, alpha, **base)[..., 3] > 0).mean()
    gorda = (_render(rgb, alpha, peso=60, **base)[..., 3] > 0).mean()
    assert gorda > normal + 0.1


def test_brillo_y_contraste_no_cambian_la_salida():
    rgb = np.empty((64, 64, 3), np.uint8)
    rgb[...] = AZUL
    alpha = np.full((64, 64), 0.5, np.float32)
    np.testing.assert_array_equal(_render(rgb, alpha), _render(rgb, alpha, brillo=60, contraste=-40))


def test_corte_al_50_deja_todo_solido_o_transparente():
    rgb = np.empty((10, 20, 3), np.uint8)
    rgb[...] = AZUL
    alpha = np.zeros((10, 20), np.float32)
    alpha[:, :10] = 0.3
    alpha[:, 10:] = 0.7
    salida = _render(rgb, alpha, semitransparencia="cortar")
    assert (salida[:, :10, 3] == 0).all() and (salida[:, 10:, 3] == 255).all()


def test_el_color_de_la_camiseta_es_el_automatico():
    alpha = np.zeros((10, 10), np.float32)
    rgb = np.full((10, 10, 3), 255, np.uint8)
    ajustes = HalftoneSettings(knockout=KnockoutMode.NINGUNO)
    assert knockout_color(ajustes, rgb, alpha) == NEGRO
    assert knockout_color(ajustes, rgb, np.ones((10, 10), np.float32)) == BLANCO


def test_carta_en_ninguno_trama_el_alfa_de_cada_parche():
    ajustes = HalftoneSettings(knockout=KnockoutMode.NINGUNO, lpi=30)
    carta = calibration_chart(ajustes, NEGRO)
    tinta = BLANCO
    fila, columna = PESOS.index(0), 4
    p = COLUMNAS[columna]
    x, y = patch_origin(fila, columna)
    gris = round(255 * p)
    assert (carta[y : y + LADO // 2, x : x + LADO, :3] == gris).all()
    rgb = np.empty((LADO // 2, LADO, 3), np.uint8)
    rgb[...] = tinta
    forma = rgb.shape[:2]
    esperado = render(
        rgb, np.full(forma, p, np.float32), np.zeros(forma, bool), np.zeros(forma, np.uint8),
        replace(ajustes, peso=0.0), NEGRO,
    )
    np.testing.assert_array_equal(carta[y + LADO // 2 : y + LADO, x : x + LADO], esperado)
