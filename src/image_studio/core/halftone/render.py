"""Etapas del semitono sobre arrays numpy (spec-semitonos 3.1, 3.6 y 7).

E2 `visible_alpha`, E3 `coverage_map`, E4 `screen.threshold_field` y E5 `compose_output`.
E3 se calcula sobre la imagen completa (bordes limpios mira a los vecinos); E4 y E5 aceptan
cualquier recorte de las matrices completas.
"""

from __future__ import annotations

import cv2
import numpy as np

from image_studio.core.halftone.knockout import (
    alpha_coverage,
    clean_edges,
    coverage,
    drop_small,
    restore_ink,
    tone_lut,
)
from image_studio.core.halftone.noise import value_noise
from image_studio.core.halftone.screen import UMBRAL_MAX, threshold_field
from image_studio.core.halftone.settings import (
    AlphaMode,
    Color,
    HalftoneSettings,
    KnockoutMode,
    TintMode,
    mm_a_px,
)

BORRAR = 1
PROTEGER = 2


def visible_alpha(
    alpha: np.ndarray, eliminado: np.ndarray, marcas: np.ndarray, modo: AlphaMode
) -> np.ndarray:
    """Alfa float32 tras limpieza, borrador Borrar y modo de semitransparencia."""
    if modo is AlphaMode.CORTAR:
        visible = (alpha >= 0.5).astype(np.float32)
    else:
        visible = alpha.astype(np.float32, copy=True)
    visible[eliminado | (marcas == BORRAR)] = 0.0
    return visible


def wear_noise(forma: tuple[int, int], ajustes: HalftoneSettings) -> np.ndarray | None:
    """Campo de ruido del desgaste para la imagen completa, o None sin desgaste."""
    if ajustes.desgaste <= 0:
        return None
    return value_noise(forma, mm_a_px(ajustes.escala_desgaste_mm), ajustes.semilla)


def coverage_map(
    rgb: np.ndarray,
    visible: np.ndarray,
    marcas: np.ndarray,
    ajustes: HalftoneSettings,
    k: Color,
    ruido: np.ndarray | None = None,
) -> np.ndarray:
    """Pasos 2 a 7b. `ruido` es el recorte del campo de wear_noise que corresponde a rgb."""
    if ajustes.knockout is KnockoutMode.NINGUNO:
        cov = alpha_coverage(visible, ajustes.alcance / 100.0, ajustes.gamma)
    else:
        tono = tone_lut(ajustes.brillo, ajustes.contraste)
        cov = coverage(rgb, k, ajustes.alcance / 100.0, ajustes.gamma, tono, ajustes.tinta)
        cov *= visible
    drop_small(cov, ajustes.descartar / 100.0)
    hay = visible > 0
    clean_edges(cov, hay, ajustes.bordes_limpios_px)
    proteger = marcas == PROTEGER
    cov[proteger & hay] = 1.0
    if ruido is not None and ajustes.desgaste > 0:
        cov[(ruido < np.float32(ajustes.desgaste / 100.0)) & ~proteger] = 0.0
    return cov


def ink_mask(cov: np.ndarray, umbral: np.ndarray) -> np.ndarray:
    """Cobertura 1 siempre lleva tinta y cobertura 0 nunca."""
    return (cov >= 1.0) | (cov * UMBRAL_MAX > umbral)


def min_feature(
    tinta: np.ndarray, cov: np.ndarray, visible: np.ndarray, d_punto: float, d_hueco: float
) -> np.ndarray:
    """Paso 8b (spec 8.2): quita puntos y rellena huecos menores que el mínimo, en píxeles.

    El criterio es el lado mayor de la caja de cada componente, así que es local: un componente
    afectado nunca se extiende más de d píxeles. Los puntos con algún píxel sólido se conservan,
    y los huecos que tocan lo invisible o el borde del recorte no se rellenan.
    """
    if d_punto <= 0 and d_hueco <= 0:
        return tinta
    tinta = tinta.copy()
    if d_punto > 0:
        n, etiquetas, stats, _ = cv2.connectedComponentsWithStatsWithAlgorithm(
            tinta.view(np.uint8), 8, cv2.CV_32S, cv2.CCL_SPAGHETTI
        )
        for i in _pequenos(stats, d_punto):
            x, y, w, h = stats[i, :4]
            zona = (slice(y, y + h), slice(x, x + w))
            propio = etiquetas[zona] == i
            if not (cov[zona][propio] >= 1.0).any():
                tinta[zona][propio] = False
    if 0 < d_hueco <= 2:
        # Lado menor que d <= 2: solo huecos de un píxel, es decir, píxeles sin tinta con sus cuatro
        # vecinos con tinta. Equivale al etiquetado (lo que toca el borde queda fuera) y es más rápido.
        hueco = np.zeros_like(tinta)
        hueco[1:-1, 1:-1] = (
            ~tinta[1:-1, 1:-1] & visible[1:-1, 1:-1]
            & tinta[:-2, 1:-1] & tinta[2:, 1:-1] & tinta[1:-1, :-2] & tinta[1:-1, 2:]
        )
        tinta |= hueco
    elif d_hueco > 0:
        sin_tinta = ~tinta
        n, etiquetas, stats, _ = cv2.connectedComponentsWithStatsWithAlgorithm(
            sin_tinta.view(np.uint8), 4, cv2.CV_32S, cv2.CCL_SPAGHETTI
        )
        alto, ancho = tinta.shape
        for i in _pequenos(stats, d_hueco):
            x, y, w, h = stats[i, :4]
            if x == 0 or y == 0 or x + w == ancho or y + h == alto:
                continue
            zona = (slice(y, y + h), slice(x, x + w))
            propio = etiquetas[zona] == i
            if visible[zona][propio].all():
                tinta[zona][propio] = True
    return tinta


def _pequenos(stats: np.ndarray, d: float) -> np.ndarray:
    """Índices de los componentes (sin el fondo 0) cuya caja tiene un lado mayor menor que d."""
    lado = np.maximum(stats[1:, cv2.CC_STAT_WIDTH], stats[1:, cv2.CC_STAT_HEIGHT])
    return np.flatnonzero(lado < d) + 1


def restore_strength(ajustes: HalftoneSettings) -> float:
    """Fuerza de restaurar en [0, 1]; 0 en Ninguno, donde el RGB ya es el color puro (spec 11.2)."""
    return 0.0 if ajustes.knockout is KnockoutMode.NINGUNO else ajustes.restaurar / 100.0


def ink_color(ajustes: HalftoneSettings) -> Color | None:
    """El color de tinta única, o None si los puntos conservan el color original."""
    return ajustes.color_tinta if ajustes.tinta is TintMode.UNICA else None


def compose_output(
    rgb: np.ndarray,
    cov: np.ndarray,
    umbral: np.ndarray,
    k: Color,
    restaurar: float,
    color_tinta: Color | None = None,
    visible: np.ndarray | None = None,
    d_punto: float = 0.0,
    d_hueco: float = 0.0,
) -> np.ndarray:
    """RGBA uint8 con alfa binario; RGB 0 donde no hay tinta.

    Con color_tinta, todo punto lleva ese color y no se restaura el color original. Con d_punto o
    d_hueco aplica el paso 8b; `visible` (bool) indica dónde puede rellenar huecos.
    """
    tinta = ink_mask(cov, umbral)
    if d_punto > 0 or d_hueco > 0:
        if visible is None:
            visible = np.ones(cov.shape, bool)
        tinta = min_feature(tinta, cov, visible, d_punto, d_hueco)
    mascara = tinta.view(np.uint8)
    if color_tinta is not None:
        color = np.empty(rgb.shape, np.uint8)
        color[...] = color_tinta
    else:
        color = restore_ink(rgb, cov, k, restaurar) if restaurar > 0 else rgb
    salida = cv2.merge([*cv2.split(color), mascara * np.uint8(255)])
    # Sin tinta, todo el píxel queda en 0 (RGB incluido).
    return cv2.bitwise_and(salida, salida, mask=mascara)


def render(
    rgb: np.ndarray,
    alpha: np.ndarray,
    eliminado: np.ndarray,
    marcas: np.ndarray,
    ajustes: HalftoneSettings,
    k: Color,
) -> np.ndarray:
    """Las cuatro etapas sobre la imagen completa."""
    alto, ancho = alpha.shape
    visible = visible_alpha(alpha, eliminado, marcas, ajustes.semitransparencia)
    cov = coverage_map(rgb, visible, marcas, ajustes, k, wear_noise((alto, ancho), ajustes))
    umbral = threshold_field((0, 0, ancho, alto), ajustes)
    return compose_output(
        rgb, cov, umbral, k, restore_strength(ajustes), ink_color(ajustes),
        visible > 0, *min_feature_px(ajustes),
    )


def min_feature_px(ajustes: HalftoneSettings) -> tuple[float, float]:
    """Punto y hueco mínimos en píxeles de impresión."""
    return mm_a_px(ajustes.punto_minimo_mm), mm_a_px(ajustes.hueco_minimo_mm)
