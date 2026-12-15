"""Proteger el sujeto con IA (spec-semitonos 12): máscara a impresión y margen."""

import numpy as np

from image_studio.core.halftone.subject import mm_a_px, subject_marks


def _disco(forma, centro, radio):
    yy, xx = np.mgrid[: forma[0], : forma[1]]
    return ((xx - centro[0]) ** 2 + (yy - centro[1]) ** 2 <= radio**2).astype(np.float32)


def test_s50_misma_forma_umbral_al_50():
    alfa = np.zeros((40, 60), np.float32)
    alfa[:, 30:] = 0.6
    alfa[:, 45:] = 0.4
    marcas = subject_marks(alfa, (40, 60), 0)
    assert marcas.dtype == bool
    assert marcas[:, 30:45].all()
    assert not marcas[:, :30].any() and not marcas[:, 45:].any()


def test_s50_lleva_a_la_resolucion_de_impresion():
    alfa = _disco((100, 100), (50, 50), 30)
    marcas = subject_marks(alfa, (300, 300), 0)
    assert marcas.shape == (300, 300)
    referencia = _disco((300, 300), (151, 151), 90) > 0.5  # centro de píxel: (50 + 0.5) * 3 - 0.5
    assert np.count_nonzero(marcas != referencia) / referencia.sum() < 0.02


def test_s51_margen_encoge_y_expande():
    r = 100
    alfa = _disco((400, 400), (200, 200), r)
    for m in (-20, 20):
        marcas = subject_marks(alfa, (400, 400), m)
        radio = np.sqrt(marcas.sum() / np.pi)
        assert abs(radio - (r + m)) <= 1.0


def test_mascara_vacia():
    assert not subject_marks(np.zeros((10, 10), np.float32), (20, 20), 5).any()


def test_mm_a_px_a_300_dpi():
    assert mm_a_px(25.4) == 300
    assert mm_a_px(-1.0) == -12
    assert mm_a_px(0) == 0
