import numpy as np
import pytest

from image_studio.core.halftone.noise import blue_noise_tile, generate_blue_noise, value_noise
from image_studio.core.halftone.screen import UMBRAL_MAX, threshold_field
from image_studio.core.halftone.settings import HalftoneSettings


def test_la_baldosa_de_ruido_azul_tiene_cada_rango_una_vez():
    baldosa = blue_noise_tile(32)
    assert baldosa.shape == (32, 32) and baldosa.dtype == np.int32
    np.testing.assert_array_equal(np.sort(baldosa.ravel()), np.arange(32 * 32))
    np.testing.assert_array_equal(baldosa, blue_noise_tile(32))


def test_el_ruido_azul_reparte_los_puntos_sin_grumos():
    # A cobertura baja, los puntos de ruido azul están más separados que con ruido blanco.
    n = 64
    baldosa = blue_noise_tile(n)
    puntos = np.argwhere(baldosa < n * n // 10)
    blanco = np.argwhere(np.random.default_rng(0).permutation(n * n).reshape(n, n) < n * n // 10)

    def distancia_minima_media(p):
        d = np.abs(p[:, None, :] - p[None, :, :])
        d = np.minimum(d, n - d)  # toroidal
        d2 = (d**2).sum(-1).astype(float)
        np.fill_diagonal(d2, np.inf)
        return np.sqrt(d2.min(1)).mean()

    assert distancia_minima_media(puntos) > 1.3 * distancia_minima_media(blanco)


def test_ruido_de_valor_uniforme_y_repetible():
    a = value_noise((300, 400), 30.0, semilla=5)
    assert a.shape == (300, 400) and a.dtype == np.float32
    assert 0.0 <= a.min() and a.max() < 1.0
    for t in (0.1, 0.3, 0.5, 0.8):
        assert abs((a < t).mean() - t) < 0.03
    np.testing.assert_array_equal(a, value_noise((300, 400), 30.0, semilla=5))
    assert not np.array_equal(a, value_noise((300, 400), 30.0, semilla=6))


@pytest.mark.parametrize("punto_mm", [0.0, 0.25, 0.5])
def test_estocastico_lineal_y_con_grano_del_punto_minimo(punto_mm):
    ajustes = HalftoneSettings(patron="estocastico", punto_minimo_mm=punto_mm)
    umbral = threshold_field((7, 11, 7 + 512, 11 + 512), ajustes)
    for cobertura in np.arange(0.1, 0.91, 0.1):
        assert abs(np.mean(cobertura * UMBRAL_MAX > umbral) - cobertura) < 0.02
    grano = max(1, round(punto_mm * 300 / 25.4))
    todo = threshold_field((0, 0, 120, 120), ajustes)
    bloques = todo[: 120 // grano * grano, : 120 // grano * grano]
    assert (bloques == np.repeat(np.repeat(bloques[::grano, ::grano], grano, 0), grano, 1)).all()


def test_estocastico_ignora_lpi_y_angulo_y_es_el_mismo_por_rectangulos():
    a = HalftoneSettings(patron="estocastico")
    b = HalftoneSettings(patron="estocastico", lpi=60, angulo=10, ajustar_rejilla=False)
    np.testing.assert_array_equal(threshold_field((0, 0, 200, 200), a), threshold_field((0, 0, 200, 200), b))
    np.testing.assert_array_equal(threshold_field((0, 0, 500, 500), a)[333:444, 100:400],
                                  threshold_field((100, 333, 400, 444), a))


def test_la_baldosa_incluida_es_la_calculada():
    # _ruido_azul.py se regenera con scripts/generar_ruido_azul.py; debe coincidir con el cálculo.
    np.testing.assert_array_equal(blue_noise_tile(128), generate_blue_noise(128, 0))
