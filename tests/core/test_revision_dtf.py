"""Revisiones para DTF (spec 12): resolución, tablero dibujado, halo y líneas o huecos finos."""

import numpy as np
import pytest

from image_studio.core.revision_dtf import (
    UMBRAL_DPI,
    aviso_resolucion,
    detectar_tablero,
    dpi_reales,
    mascara_semitransparente,
    quitar_tablero,
    revisar_finos,
)

BLANCO = (255, 255, 255)
GRIS = (204, 204, 204)


def tablero(alto: int, ancho: int, celda: float, desfase: float = 0.0, tonos=(BLANCO, GRIS)) -> np.ndarray:
    ys, xs = np.mgrid[0:alto, 0:ancho]
    paridad = (np.floor((xs + desfase) / celda) + np.floor((ys + desfase) / celda)).astype(int) % 2
    return np.where(paridad[..., None] == 0, np.array(tonos[0], np.uint8), np.array(tonos[1], np.uint8))


def con_arte(rgb: np.ndarray, color=(200, 30, 40)) -> tuple[np.ndarray, np.ndarray]:
    """Un círculo de arte en el centro; devuelve la imagen y la máscara del arte."""
    alto, ancho = rgb.shape[:2]
    ys, xs = np.mgrid[0:alto, 0:ancho]
    arte = (xs - ancho / 2) ** 2 + (ys - alto / 2) ** 2 < (min(alto, ancho) / 3) ** 2
    rgb = rgb.copy()
    rgb[arte] = color
    return rgb, arte


# --- resolución ---


def test_dpi_reales():
    assert dpi_reales(1500, 10.0) == 150.0


def test_aviso_bajo_el_umbral():
    texto = aviso_resolucion(100.0, (1000, 500))
    assert texto is not None
    assert "100 DPI" in texto
    assert "25.4 x 12.7 cm" in texto


def test_sin_aviso_desde_el_umbral():
    assert aviso_resolucion(UMBRAL_DPI, (1000, 500)) is None


# --- halo ---


def test_mascara_semitransparente():
    alpha = np.array([[0.0, 0.001, 0.004, 0.5, 0.999, 1.0]], np.float32)
    assert mascara_semitransparente(alpha).tolist() == [[False, False, True, True, False, False]]


def test_sin_alfa_no_hay_semitransparentes():
    assert not mascara_semitransparente(None, (3, 4)).any()


# --- tablero dibujado ---


@pytest.mark.parametrize("celda, desfase", [(16, 0), (12.5, 0), (20, 7), (8, 3)])
def test_detecta_tablero(celda, desfase):
    rgb, _ = con_arte(tablero(300, 400, celda, desfase))
    hallado = detectar_tablero(rgb, None)
    assert hallado is not None
    assert hallado.celda[0] == pytest.approx(celda, abs=0.2)
    assert hallado.celda[1] == pytest.approx(celda, abs=0.2)


def test_detecta_tablero_con_ruido():
    rgb, _ = con_arte(tablero(300, 400, 16))
    ruido = np.random.default_rng(1).normal(0, 4, rgb.shape)
    rgb = np.clip(rgb + ruido, 0, 255).astype(np.uint8)
    assert detectar_tablero(rgb, None) is not None


def test_detecta_tablero_con_alfa_opaco():
    rgb, _ = con_arte(tablero(300, 400, 16))
    assert detectar_tablero(rgb, np.ones((300, 400), np.float32)) is not None


@pytest.mark.parametrize(
    "rgb",
    [
        np.full((300, 400, 3), 255, np.uint8),  # fondo blanco liso
        np.random.default_rng(2).integers(0, 256, (300, 400, 3)).astype(np.uint8),  # foto
        tablero(300, 400, 16, tonos=((20, 20, 20), (60, 60, 60))),  # cuadros oscuros
        tablero(300, 400, 16, tonos=((255, 255, 255), (255, 200, 200))),  # un tono no es gris
    ],
    ids=["liso", "ruido", "oscuro", "rosado"],
)
def test_no_detecta_sin_tablero(rgb):
    assert detectar_tablero(rgb, None) is None


def test_no_detecta_con_transparencia_real():
    rgb, arte = con_arte(tablero(300, 400, 16))
    alpha = arte.astype(np.float32)
    assert detectar_tablero(rgb, alpha) is None


@pytest.mark.parametrize("celda, desfase", [(16, 0), (12.5, 0), (20, 7)])
def test_quitar_tablero_deja_el_arte(celda, desfase):
    rgb, arte = con_arte(tablero(300, 400, celda, desfase))
    hallado = detectar_tablero(rgb, None)
    alpha = quitar_tablero(rgb, None, hallado)
    assert np.all(alpha[arte] == 1.0)
    fondo = ~arte
    assert np.mean(alpha[fondo] == 0.0) > 0.99


def test_quitar_tablero_no_toca_cuadros_encerrados():
    rgb = tablero(300, 400, 16)
    rgb[100:200, 150:250] = (200, 30, 40)
    rgb[130:170, 180:220] = tablero(40, 40, 16)  # una ventana con cuadros dentro del arte
    hallado = detectar_tablero(rgb, None)
    alpha = quitar_tablero(rgb, None, hallado)
    assert np.all(alpha[130:170, 180:220] == 1.0)
    assert alpha[10, 10] == 0.0


def test_quitar_tablero_con_bordes_mezclados():
    """Las aristas suavizadas (escalado, JPEG) no dejan líneas de rejilla."""
    import cv2

    grande = tablero(600, 800, 32)
    rgb = cv2.resize(grande, (400, 300), interpolation=cv2.INTER_AREA)
    rgb, arte = con_arte(rgb)
    hallado = detectar_tablero(rgb, None)
    assert hallado is not None
    alpha = quitar_tablero(rgb, None, hallado)
    assert np.mean(alpha[~arte] == 0.0) > 0.99


# --- líneas y huecos finos ---

DPI = 300.0


def barras(anchos_px: list[int], alto: int = 240, separacion: int = 60) -> np.ndarray:
    alpha = np.zeros((alto, separacion * (len(anchos_px) + 1)), np.float32)
    for i, ancho in enumerate(anchos_px):
        x = separacion * (i + 1)
        alpha[20 : alto - 20, x : x + ancho] = 1.0
    return alpha


def test_marca_solo_el_trazo_fino():
    alpha = barras([6, 18])  # 0,51 mm y 1,52 mm a 300 DPI
    finos = revisar_finos(alpha, DPI, 0.8)
    assert finos.trazos[100, 60:66].all()
    assert not finos.trazos[:, 110:].any()
    assert finos.trazo_min_mm == pytest.approx(6 * 25.4 / DPI, abs=0.1)


def test_marca_solo_el_hueco_angosto():
    alpha = np.zeros((240, 300), np.float32)
    alpha[20:220, 20:100] = 1.0
    alpha[20:220, 106:160] = 1.0  # hueco de 6 px
    alpha[20:220, 178:280] = 1.0  # hueco de 18 px
    finos = revisar_finos(alpha, DPI, 0.8)
    assert finos.huecos[100, 100:106].all()
    assert not finos.huecos[:, 160:178].any()
    assert finos.hueco_min_mm == pytest.approx(6 * 25.4 / DPI, abs=0.1)


def test_esquinas_y_bordes_de_imagen_no_cuentan():
    alpha = np.zeros((300, 300), np.float32)
    alpha[50:250, 50:250] = 1.0
    alpha[0:300, 0:20] = 1.0  # arte que toca el borde de la imagen
    alpha[100:200, 297:300] = 0.0
    finos = revisar_finos(alpha, DPI, 0.8)
    assert not finos.trazos.any()
    assert not finos.hay


def test_el_minimo_cambia_lo_marcado():
    alpha = barras([12])  # 1,02 mm
    assert not revisar_finos(alpha, DPI, 0.8).hay
    assert revisar_finos(alpha, DPI, 1.2).trazos.any()


def test_los_dpi_cambian_lo_marcado():
    alpha = barras([6])
    assert revisar_finos(alpha, 300.0, 0.8).hay
    assert not revisar_finos(alpha, 150.0, 0.8).hay  # a 150 DPI son 1,02 mm


def test_sin_alfa_no_hay_finos():
    finos = revisar_finos(None, DPI, 0.8, forma=(5, 6))
    assert not finos.hay
    assert finos.trazos.shape == (5, 6)


@pytest.mark.parametrize("angulo, marca", [(90, False), (75, False), (45, True), (30, True)])
def test_puntas_agudas_si_esquinas_no(angulo, marca):
    import math

    import cv2

    alpha = np.zeros((600, 600), np.uint8)
    medio = math.tan(math.radians(angulo / 2)) * 400
    puntos = np.array([[300, 100], [300 - medio, 500], [300 + medio, 500]], np.int32)
    cv2.fillPoly(alpha, [puntos], 1)
    assert revisar_finos(alpha.astype(np.float32), DPI, 0.8).trazos.any() == marca
