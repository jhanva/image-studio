import numpy as np
import pytest

from image_studio.core.vector.bezier import bezier_points, fit_closed, fit_cubic, flatten


def _distancia_maxima(puntos, curvas):
    """Distancia máxima de los puntos a la curva aplanada finamente."""
    linea = flatten(curvas, 0.05)
    d = np.linalg.norm(puntos[:, None, :] - linea[None, :, :], axis=-1)
    return d.min(1).max()


def test_una_recta_es_una_sola_curva():
    puntos = np.stack([np.linspace(0, 100, 101), np.linspace(0, 50, 101)], 1)
    curvas = fit_cubic(puntos, 0.5)
    assert len(curvas) == 1
    np.testing.assert_allclose(curvas[0][0], puntos[0])
    np.testing.assert_allclose(curvas[0][3], puntos[-1])
    assert _distancia_maxima(puntos, curvas) < 0.5


@pytest.mark.parametrize("error", [0.2, 0.5, 1.0])
def test_un_arco_queda_dentro_del_error(error):
    t = np.linspace(0, np.pi, 315)
    puntos = np.stack([100 * np.cos(t), 100 * np.sin(t)], 1)
    curvas = fit_cubic(puntos, error)
    assert _distancia_maxima(puntos, curvas) < error * 1.05
    np.testing.assert_allclose(curvas[0][0], puntos[0])
    np.testing.assert_allclose(curvas[-1][3], puntos[-1])
    for a, b in zip(curvas, curvas[1:]):
        np.testing.assert_allclose(a[3], b[0])


def test_curva_cerrada_sin_salto_y_suave():
    t = np.linspace(0, 2 * np.pi, 629, endpoint=False)
    puntos = np.stack([200 + 80 * np.cos(t), 150 + 50 * np.sin(t)], 1)
    curvas = fit_closed(puntos, 0.5)
    np.testing.assert_allclose(curvas[0][0], curvas[-1][3])
    assert _distancia_maxima(puntos, curvas) < 0.55
    # Tangente continua en el cierre: los manejadores a ambos lados están alineados.
    entrada = curvas[-1][3] - curvas[-1][2]
    salida = curvas[0][1] - curvas[0][0]
    coseno = entrada @ salida / (np.linalg.norm(entrada) * np.linalg.norm(salida))
    assert coseno > 0.99


def test_pocos_puntos_y_aplanado():
    assert fit_cubic(np.array([[0.0, 0.0]]), 0.5) == []
    curvas = fit_cubic(np.array([[0.0, 0.0], [10.0, 0.0]]), 0.5)
    linea = flatten(curvas, 1.0)
    np.testing.assert_allclose(linea[0], (0, 0))
    np.testing.assert_allclose(linea[-1], (10, 0))
    assert len(linea) >= 10
    np.testing.assert_allclose(bezier_points(curvas[0], np.array([0.5])), [[5.0, 0.0]], atol=1e-9)
