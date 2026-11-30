from dataclasses import replace

import numpy as np

from image_studio.core.halftone.calibration import (
    COLUMNAS,
    LADO,
    PESOS,
    calibration_chart,
    patch_origin,
    reference_ink,
)
from image_studio.core.halftone.knockout import BLANCO, NEGRO
from image_studio.core.halftone.render import render
from image_studio.core.halftone.settings import HalftoneSettings


def _semitono(color, ajustes, k):
    rgb = np.empty((LADO // 2, LADO, 3), np.uint8)
    rgb[...] = color
    forma = rgb.shape[:2]
    return render(rgb, np.ones(forma, np.float32), np.zeros(forma, bool), np.zeros(forma, np.uint8), ajustes, k)


def test_s22_geometria_referencias_y_semitonos():
    ajustes = HalftoneSettings(lpi=30, patron="diamante", desgaste=40)
    carta = calibration_chart(ajustes, NEGRO)
    assert carta.dtype == np.uint8 and carta.shape[2] == 4
    assert set(np.unique(carta[..., 3])) <= {0, 255}
    assert len(PESOS) == 7 and len(COLUMNAS) == 9
    tinta = reference_ink(ajustes, NEGRO)
    for fila, peso in enumerate(PESOS):
        for columna, p in enumerate(COLUMNAS):
            x, y = patch_origin(fila, columna)
            color = tuple(int(round(c)) for c in np.array(NEGRO) + (np.array(tinta) - np.array(NEGRO)) * p)
            referencia = carta[y : y + LADO // 2, x : x + LADO]
            assert (referencia[..., 3] == 255).all()
            assert (referencia[..., :3] == color).all(), (fila, columna)
            semitono = carta[y + LADO // 2 : y + LADO, x : x + LADO]
            esperado = _semitono(color, replace(ajustes, peso=peso, desgaste=0.0), NEGRO)
            np.testing.assert_array_equal(semitono, esperado)


def test_la_tinta_de_referencia_segun_el_modo():
    assert reference_ink(HalftoneSettings(), NEGRO) == BLANCO
    assert reference_ink(HalftoneSettings(), BLANCO) == NEGRO
    assert reference_ink(HalftoneSettings(), (200, 30, 30)) == BLANCO  # luminancia 81: camiseta oscura
    assert reference_ink(HalftoneSettings(), (250, 230, 120)) == NEGRO  # luminancia 226: camiseta clara
    unica = HalftoneSettings(tinta="unica", color_tinta=(10, 200, 30))
    assert reference_ink(unica, NEGRO) == (10, 200, 30)


def test_los_semitonos_cambian_con_el_peso():
    carta = calibration_chart(HalftoneSettings(), NEGRO)
    x, y = patch_origin(0, 4)
    x2, y2 = patch_origin(len(PESOS) - 1, 4)
    poco = (carta[y + LADO // 2 : y + LADO, x : x + LADO, 3] > 0).mean()
    mucho = (carta[y2 + LADO // 2 : y2 + LADO, x2 : x2 + LADO, 3] > 0).mean()
    assert poco < mucho
