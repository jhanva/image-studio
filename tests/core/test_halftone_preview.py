import numpy as np
import pytest

from image_studio.core.halftone.preview import distance_view, to_linear, to_srgb


def _tablero(fraccion: float, lado: int = 400) -> np.ndarray:
    """Tinta blanca en una fracción exacta de cada bloque de 10x10 sobre fondo transparente."""
    rgba = np.zeros((lado, lado, 4), np.uint8)
    n = round(fraccion * 100)
    bloque = np.zeros(100, bool)
    bloque[:n] = True
    mascara = np.tile(bloque.reshape(10, 10), (lado // 10, lado // 10))
    rgba[mascara] = (255, 255, 255, 255)
    return rgba


@pytest.mark.parametrize("fraccion", [0.1, 0.25, 0.5, 0.75])
def test_s23_una_zona_plana_se_ve_con_la_mezcla_en_luz_lineal(fraccion):
    vista = distance_view(_tablero(fraccion), (0, 0, 0), sigma_px=6)
    centro = vista[150:250, 150:250].astype(np.float64)
    esperado = to_srgb(np.array([fraccion]))[0]
    assert abs(centro.mean() - esperado) <= 2


def test_conversiones_ida_y_vuelta():
    valores = np.arange(256, dtype=np.float64)
    np.testing.assert_allclose(to_srgb(to_linear(valores.astype(np.uint8))), valores, atol=0.01)


def test_respeta_el_limite_de_pixeles_y_no_toca_la_entrada():
    rgba = _tablero(0.5, 2000)
    copia = rgba.copy()
    vista = distance_view(rgba, (0, 0, 0), sigma_px=6, max_pixeles=250_000)
    assert vista.shape[0] * vista.shape[1] <= 250_000 and vista.shape[2] == 3 and vista.dtype == np.uint8
    np.testing.assert_array_equal(rgba, copia)


def test_sin_tinta_se_ve_la_camiseta():
    vista = distance_view(np.zeros((50, 50, 4), np.uint8), (10, 120, 30), sigma_px=3)
    assert (np.abs(vista.astype(int) - (10, 120, 30)) <= 1).all()
