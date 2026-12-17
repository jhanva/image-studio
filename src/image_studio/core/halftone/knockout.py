"""Distancia al color de la camiseta, cobertura de tinta y reglas de impresión (spec-semitonos 3.1 y 7)."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from image_studio.core.halftone.settings import Color, HalftoneSettings, KnockoutMode, TintMode

NEGRO: Color = (0, 0, 0)
BLANCO: Color = (255, 255, 255)
_CRUZ = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
_FILAS_TROZO = 96
_HILOS = max(1, min(8, os.cpu_count() or 1))


def tone_lut(brillo: float, contraste: float) -> np.ndarray | None:
    """Tabla uint8 de brillo y contraste (spec 7.2); None con tono neutro."""
    if brillo == 0 and contraste == 0:
        return None
    f = 2.0 ** (contraste / 50.0)
    v = np.arange(256, dtype=np.float64) / 255.0
    ajustado = np.clip((v - 0.5) * f + 0.5 + brillo / 200.0, 0.0, 1.0)
    return np.rint(ajustado * 255.0).astype(np.uint8)


def luma(rgb: np.ndarray) -> np.ndarray:
    """Luminancia uint8 con pesos 0.299, 0.587 y 0.114."""
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)


def channel_distance(k: int) -> np.ndarray:
    """Distancia normalizada de cada valor 0-255 al valor k del canal, float32."""
    c = np.arange(256, dtype=np.float32)
    d = np.zeros(256, np.float32)
    if k < 255:
        arriba = c > k
        d[arriba] = (c[arriba] - k) / (255 - k)
    if k > 0:
        abajo = c < k
        d[abajo] = (k - c[abajo]) / k
    return d


def coverage_luts(k: Color, alcance: float, gamma: float) -> list[np.ndarray]:
    """Una tabla por canal. La cobertura es creciente en la distancia, así que
    cov(max(d_r, d_g, d_b)) = max(cov(d_r), cov(d_g), cov(d_b))."""
    return [np.minimum(1.0, channel_distance(kc) / alcance) ** gamma for kc in k]


def coverage(
    rgb: np.ndarray,
    k: Color,
    alcance: float,
    gamma: float,
    tono: np.ndarray | None = None,
    tinta: TintMode = TintMode.ORIGINAL,
) -> np.ndarray:
    """alcance en (0, 1]. Devuelve float32 HxW en [0, 1].

    `tono` es la tabla de tone_lut. Con tinta única la distancia se mide sobre la luminancia.
    """
    if tinta is TintMode.UNICA:
        ajustada = rgb if tono is None else cv2.LUT(rgb, tono)
        y_k = int(luma(np.array([[k]], np.uint8))[0, 0])
        tabla = np.minimum(1.0, channel_distance(y_k) / alcance) ** gamma
        return tabla.astype(np.float32)[luma(ajustada)]
    r, g, b = coverage_luts(k, alcance, gamma)
    if tono is not None:
        # Componer las tablas equivale a aplicar el tono a la imagen, sin costo por píxel.
        r, g, b = r[tono], g[tono], b[tono]
    cov = r.astype(np.float32)[rgb[..., 0]]
    np.maximum(cov, g.astype(np.float32)[rgb[..., 1]], out=cov)
    np.maximum(cov, b.astype(np.float32)[rgb[..., 2]], out=cov)
    return cov


def alpha_coverage(visible: np.ndarray, alcance: float, gamma: float) -> np.ndarray:
    """Cobertura del modo Ninguno (spec 11.2): sale del alfa visible, no del color.

    Lo opaco queda en 1 y lo semitransparente se trama en proporción a su alfa.
    """
    cov = np.minimum(np.float32(1.0), visible / np.float32(alcance))
    if gamma != 1.0:
        cov **= np.float32(gamma)
    return cov.astype(np.float32, copy=False)


def drop_small(cov: np.ndarray, umbral: float) -> None:
    """En el lugar: bajo el umbral no hay tinta y sobre 1 - umbral la tinta es sólida."""
    if umbral <= 0:
        return
    cov[cov < umbral] = 0.0
    cov[cov > 1.0 - umbral] = 1.0


def clean_edges(cov: np.ndarray, visible: np.ndarray, n: int) -> None:
    """En el lugar: dilata n px la zona sólida, dentro de lo visible."""
    if n <= 0:
        return
    solido = (cov >= 1.0).astype(np.uint8)
    dilatado = cv2.dilate(solido, _CRUZ, iterations=n).astype(bool)
    cov[dilatado & visible] = 1.0


def _restore_ink_trozo(rgb: np.ndarray, cov: np.ndarray, k: Color, fuerza: float) -> np.ndarray:
    # Factor por píxel; 1 (sin cambio) donde la cobertura es 0 o 1.
    # 1 + (1 / cov - 1) * fuerza = fuerza / cov + (1 - fuerza)
    factor = np.float32(fuerza) / np.maximum(cov, np.float32(1e-6))
    factor += np.float32(1.0 - fuerza)
    np.putmask(factor, (cov <= 0) | (cov >= 1), np.float32(1.0))
    kk = np.asarray(k, np.float32)
    c = rgb.astype(np.float32)
    c -= kk
    c *= factor[..., None]
    c += kk + np.float32(0.5)
    np.clip(c, 0, 255, out=c)
    return c.astype(np.uint8)


def restore_ink(rgb: np.ndarray, cov: np.ndarray, k: Color, fuerza: float) -> np.ndarray:
    """Deshace la mezcla tinta-camiseta en la proporción fuerza (0 a 1). Devuelve uint8.

    Trabaja por franjas en varios hilos (numpy libera el GIL en estas operaciones); cada píxel se
    calcula igual que en una sola pasada, así que el resultado no cambia.
    """
    if fuerza <= 0:
        return rgb
    alto = rgb.shape[0]
    if alto <= 2 * _FILAS_TROZO:
        return _restore_ink_trozo(rgb, cov, k, fuerza)
    salida = np.empty_like(rgb)

    def trozo(y: int) -> None:
        salida[y : y + _FILAS_TROZO] = _restore_ink_trozo(
            rgb[y : y + _FILAS_TROZO], cov[y : y + _FILAS_TROZO], k, fuerza
        )

    with ThreadPoolExecutor(_HILOS) as hilos:
        list(hilos.map(trozo, range(0, alto, _FILAS_TROZO)))
    return salida


def border_pixels(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Píxeles opacos del marco de 1 px, Nx3, cada uno una vez (en el orden de las filas).

    Solo lee el marco: antes se armaba una máscara del tamaño de la imagen, y esto se llama en
    cada cálculo parcial y cada vez que se mueve un control.
    """
    alto, ancho = alpha.shape
    if alto <= 2 or ancho <= 2:
        marco = np.zeros((alto, ancho), bool)
        marco[0, :] = marco[-1, :] = marco[:, 0] = marco[:, -1] = True
        return rgb[marco & (alpha > 0)]
    filas = [
        (rgb[0], alpha[0]),
        (rgb[1:-1, [0, -1]].reshape(-1, 3), alpha[1:-1, [0, -1]].reshape(-1)),
        (rgb[-1], alpha[-1]),
    ]
    return np.concatenate([color[a > 0] for color, a in filas])


def auto_knockout(rgb: np.ndarray, alpha: np.ndarray) -> Color:
    """Negro o blanco, el más cercano al color medio del marco."""
    pixeles = border_pixels(rgb, alpha)
    if pixeles.size == 0:
        return NEGRO
    return NEGRO if pixeles.mean() < 127.5 else BLANCO


def knockout_color(ajustes: HalftoneSettings, rgb: np.ndarray, alpha: np.ndarray) -> Color:
    modo = ajustes.knockout
    if modo is KnockoutMode.NEGRO:
        return NEGRO
    if modo is KnockoutMode.BLANCO:
        return BLANCO
    if modo is KnockoutMode.ELEGIDO:
        return ajustes.color_elegido
    # AUTO y NINGUNO: en Ninguno solo fija la camiseta de la vista y de la carta.
    return auto_knockout(rgb, alpha)
