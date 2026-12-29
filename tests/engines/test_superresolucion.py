from types import SimpleNamespace

import numpy as np
import pytest
from numpy.lib.stride_tricks import sliding_window_view

from image_studio.engines.model_manager import ModelError
from image_studio.engines.superresolucion import ampliar


class SesionVecino:
    """Modelo falso que amplía por vecino más cercano."""

    def __init__(self, factor=4):
        self.factor = factor

    def get_inputs(self):
        return [SimpleNamespace(name="x")]

    def run(self, _, entradas):
        x = entradas["x"]
        assert x.dtype == np.float32 and x.shape[:2] == (1, 3) and 0 <= x.min() <= x.max() <= 1
        return [x.repeat(self.factor, axis=2).repeat(self.factor, axis=3)]


@pytest.mark.parametrize("forma", [(5, 7), (40, 70), (33, 32)])
def test_los_mosaicos_no_dejan_costuras(forma):
    rgb = np.random.default_rng(0).integers(0, 256, (*forma, 3), np.uint8)
    avances = []
    salida = ampliar(SesionVecino(), rgb, lambda h, t: avances.append((h, t)), lado=16, margen=4)
    assert np.array_equal(salida, rgb.repeat(4, axis=0).repeat(4, axis=1))
    assert avances[-1][0] == avances[-1][1]


class SesionContexto(SesionVecino):
    """Como una red convolucional: cada píxel depende de sus vecinos hasta `RADIO`."""

    RADIO = 3

    def run(self, _, entradas):
        x = entradas["x"]
        lados = [(0, 0), (0, 0), (self.RADIO, self.RADIO), (self.RADIO, self.RADIO)]
        ventanas = sliding_window_view(np.pad(x, lados), (2 * self.RADIO + 1,) * 2, axis=(2, 3))
        return super().run(_, {"x": ventanas.mean(axis=(-2, -1)).astype(np.float32)})


@pytest.mark.parametrize("forma", [(2, 3), (40, 70), (33, 32)])
def test_mosaicos_con_contexto_y_bordes_reflejados_como_ncnn(forma):
    rgb = np.random.default_rng(1).integers(0, 256, (*forma, 3), np.uint8)
    troceada = ampliar(SesionContexto(), rgb, lado=16, margen=4)
    entera = ampliar(SesionContexto(), rgb, lado=1000, margen=4)
    reflejada = np.pad(rgb, ((4, 4), (4, 4), (0, 0)), mode="reflect")
    esperada = ampliar(SesionContexto(), reflejada, lado=1000, margen=0)[16:-16, 16:-16]
    assert np.abs(troceada.astype(int) - entera).max() <= 1
    assert np.abs(entera.astype(int) - esperada).max() <= 1


class SesionDesigual(SesionVecino):
    """Devuelve un gris distinto en cada mosaico, para ver cómo se unen."""

    def __init__(self):
        super().__init__()
        self.llamadas = 0

    def run(self, _, entradas):
        salida = super().run(_, entradas)[0]
        salida[:] = (60 + 40 * self.llamadas) / 255
        self.llamadas += 1
        return [salida]


@pytest.mark.parametrize("forma", [(8, 32), (32, 8)])
def test_el_corte_entre_mosaicos_se_funde_de_forma_gradual(forma):
    salida = ampliar(SesionDesigual(), np.zeros((*forma, 3), np.uint8), lado=16, margen=4, solape=2)
    perfil = salida[0, :, 0] if forma[1] > forma[0] else salida[:, 0, 0]
    pasos = np.diff(perfil.astype(int))
    assert perfil[0] == 60 and perfil[-1] == 100
    assert pasos.min() >= 0 and pasos.max() <= 3
    assert np.flatnonzero(pasos).min() >= 14 * 4 - 1 and np.flatnonzero(pasos).max() <= 18 * 4


class SesionMargenSucio(SesionVecino):
    """Arruina la salida del margen, donde a un modelo real le falta contexto."""

    def run(self, _, entradas):
        salida = super().run(_, entradas)[0]
        m = 4 * self.factor
        limpia = salida[..., m:-m, m:-m].copy()
        salida[:] = 1
        salida[..., m:-m, m:-m] = limpia
        return [salida]


@pytest.mark.parametrize("forma", [(1, 1), (17, 33), (40, 70)])
def test_el_fundido_no_usa_los_margenes(forma):
    rgb = np.random.default_rng(2).integers(0, 200, (*forma, 3), np.uint8)
    salida = ampliar(SesionMargenSucio(), rgb, lado=16, margen=4, solape=2)
    assert np.array_equal(salida, rgb.repeat(4, axis=0).repeat(4, axis=1))


def test_salida_con_otra_escala_es_error():
    with pytest.raises(ModelError, match="inesperada"):
        ampliar(SesionVecino(2), np.zeros((8, 8, 3), np.uint8))
