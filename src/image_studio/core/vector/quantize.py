"""Limpieza y cuantización a una paleta editable (spec-vectorizar 3.1, pasos 2 y 4)."""

from __future__ import annotations

import cv2
import numpy as np

Color = tuple[int, int, int]
_FILAS_TROZO = 512
_COLORES_FOTO = 64
_ERROR_FOTO = 4.0
_MEZCLA_DE = 6.0


def clean(rgb: np.ndarray) -> np.ndarray:
    """Quita artefactos de compresión sin redondear las esquinas.

    Solo filtro bilateral: una mediana por canal inventa colores donde se tocan dos colores
    distintos (toma el rojo de uno y el azul del otro).
    """
    return cv2.bilateralFilter(cv2.bilateralFilter(rgb, 5, 25, 5), 5, 25, 5)


def _a_lab(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb.astype(np.float32) / np.float32(255.0), cv2.COLOR_RGB2LAB)


def _asignar(lab: np.ndarray, centros: np.ndarray, visible: np.ndarray) -> tuple[np.ndarray, float]:
    """Índice del centro más cercano por píxel (-1 en lo invisible) y error medio en ΔE."""
    alto, ancho = visible.shape
    indices = np.full((alto, ancho), -1, np.int16)
    suma, cuenta = 0.0, 0
    for y in range(0, alto, _FILAS_TROZO):
        trozo = lab[y : y + _FILAS_TROZO]
        d = np.linalg.norm(trozo[:, :, None, :] - centros[None, None, :, :], axis=-1)
        mejor = d.argmin(-1).astype(np.int16)
        vis = visible[y : y + _FILAS_TROZO]
        indices[y : y + _FILAS_TROZO][vis] = mejor[vis]
        if vis.any():
            suma += float(d.min(-1)[vis].sum())
            cuenta += int(vis.sum())
    return indices, suma / max(1, cuenta)


def _distancia_a_segmento(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    ab = b - a
    t = float(np.clip(np.dot(p - a, ab) / max(float(np.dot(ab, ab)), 1e-12), 0.0, 1.0))
    return float(np.linalg.norm(p - (a + t * ab)))


def _grupos_de_borde(indices: np.ndarray, centros: np.ndarray) -> list[int]:
    """Grupos delgados cuyo color es una mezcla de otros dos: píxeles de borde entre colores vecinos.

    Delgado: al erosionar 1 px queda menos del 20% del grupo. Mezcla: su centro está a menos de
    6 ΔE del segmento entre otros dos centros.
    """
    n = len(centros)
    if n < 3:
        return []
    cruz = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    resultado = []
    for c in range(n):
        mascara = (indices == c).astype(np.uint8)
        total = int(mascara.sum())
        if total == 0:
            continue
        if int(cv2.erode(mascara, cruz).sum()) >= 0.2 * total:
            continue
        otros = [o for o in range(n) if o != c and o not in resultado]
        if any(
            _distancia_a_segmento(centros[c], centros[a], centros[b]) < _MEZCLA_DE
            for i, a in enumerate(otros) for b in otros[i + 1 :]
        ):
            resultado.append(c)
    return resultado


def kmeans_lab(
    rgb: np.ndarray, visible: np.ndarray, colores: int, semilla: int = 0, max_muestras: int = 200_000
) -> tuple[np.ndarray, np.ndarray, float]:
    """Paleta RGB (n x 3 uint8), índices int16 (-1 en lo invisible) y error medio en ΔE."""
    lab = _a_lab(rgb)
    muestras = lab[visible]
    if len(muestras) == 0:
        return np.zeros((0, 3), np.uint8), np.full(visible.shape, -1, np.int16), 0.0
    distintos = np.unique(rgb[visible], axis=0)
    if len(distintos) <= colores:
        centros = _a_lab(distintos[None])[0]
    else:
        rng = np.random.default_rng(semilla)
        if len(muestras) > max_muestras:
            muestras = muestras[rng.choice(len(muestras), max_muestras, replace=False)]
        cv2.setRNGSeed(semilla)
        criterio = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 50, 0.05)
        _, _, centros = cv2.kmeans(
            np.ascontiguousarray(muestras, np.float32), colores, None, criterio, 3, cv2.KMEANS_PP_CENTERS
        )
    centros = centros.astype(np.float32)
    indices, error = _asignar(lab, centros, visible)
    # Los grupos de borde se reparten entre los demás colores.
    borde = _grupos_de_borde(indices, centros)
    if borde:
        centros = np.delete(centros, borde, axis=0)
        indices, error = _asignar(lab, centros, visible)
    # El color de cada entrada es la media RGB del 50% de sus píxeles más cercanos al centro:
    # fiel al original, sin mezclar canales y sin el sesgo de los píxeles de borde.
    usados = np.unique(indices[indices >= 0])
    paleta = np.zeros((len(usados), 3), np.uint8)
    renumerar = np.full(len(centros), -1, np.int16)
    for nuevo, viejo in enumerate(usados):
        renumerar[viejo] = nuevo
        grupo = indices == viejo
        distancia = np.linalg.norm(lab[grupo] - centros[viejo], axis=1)
        cercanos = rgb[grupo][distancia <= np.median(distancia)]
        paleta[nuevo] = np.round(cercanos.mean(axis=0)).astype(np.uint8)
    indices = np.where(indices >= 0, renumerar[np.maximum(indices, 0)], -1).astype(np.int16)
    return paleta, indices, error


def apply_palette(
    indices: np.ndarray, paleta: np.ndarray, reemplazos: dict[int, Color], fusiones: dict[int, int]
) -> tuple[np.ndarray, np.ndarray]:
    """Aplica fusiones (índice -> índice destino) y reemplazos de color, y compacta la paleta."""
    destino = np.arange(len(paleta))
    for origen, hacia in fusiones.items():
        destino[destino == origen] = hacia
    colores = paleta.copy()
    for indice, color in reemplazos.items():
        colores[indice] = color
    usados = sorted(set(int(d) for d in destino))
    nuevo = np.full(len(paleta), -1, np.int16)
    for posicion, indice in enumerate(usados):
        nuevo[destino == indice] = posicion
    salida = np.where(indices >= 0, nuevo[np.maximum(indices, 0)], -1).astype(np.int16)
    return salida, colores[usados]


def posterization_warning(rgb: np.ndarray, visible: np.ndarray, error: float) -> bool:
    """True si la imagen parece una foto o un degradado: muchos colores y error de cuantización alto."""
    if error < _ERROR_FOTO:
        return False
    return len(np.unique(rgb[visible], axis=0)) > _COLORES_FOTO
