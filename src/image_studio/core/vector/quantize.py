"""Limpieza y cuantización a una paleta editable (spec-vectorizar 3.1, pasos 2 y 4)."""

from __future__ import annotations

import cv2
import numpy as np

Color = tuple[int, int, int]
_COLORES_FOTO = 64
_ERROR_FOTO = 4.0
_MEZCLA_RGB = 30.0
_PUNTOS_BLOQUE = 1 << 18
"""Píxeles por bloque al medir distancias a la paleta: con 16 colores, unos 16 MB por bloque en
vez de una matriz de N x colores (con 4 MP visibles, cerca de 1 GB en temporales)."""


def clean(rgb: np.ndarray) -> np.ndarray:
    """Quita artefactos de compresión sin redondear las esquinas.

    Solo filtro bilateral: una mediana por canal inventa colores donde se tocan dos colores
    distintos (toma el rojo de uno y el azul del otro).
    """
    return cv2.bilateralFilter(cv2.bilateralFilter(rgb, 5, 25, 5), 5, 25, 5)


def _distintos(pixeles: np.ndarray, limite: int, semilla: int = 0) -> np.ndarray | None:
    """Colores distintos (n x 3) si son `limite` o menos; None si hay más.

    Empaqueta cada RGB en un entero y mira primero una muestra: si ya supera el límite, no cuenta
    todo (np.unique por filas sobre millones de píxeles es lento).
    """
    empaquetados = (
        pixeles[:, 0].astype(np.uint32) << 16 | pixeles[:, 1].astype(np.uint32) << 8 | pixeles[:, 2]
    )
    if len(empaquetados) > 200_000:
        muestra = np.random.default_rng(semilla).choice(empaquetados, 200_000, replace=False)
        if len(np.unique(muestra)) > limite:
            return None
    unicos = np.unique(empaquetados)
    if len(unicos) > limite:
        return None
    return np.stack([unicos >> 16 & 255, unicos >> 8 & 255, unicos & 255], 1).astype(np.uint8)


def _a_lab(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb.astype(np.float32) / np.float32(255.0), cv2.COLOR_RGB2LAB)


def _asignar(lab: np.ndarray, centros: np.ndarray, visible: np.ndarray) -> tuple[np.ndarray, float]:
    """Índice del centro más cercano por píxel (-1 en lo invisible) y error medio en ΔE.

    Distancia al cuadrado con producto de matrices: |x|^2 - 2 x.c + |c|^2, por bloques de filas
    para no armar la matriz de todos los píxeles por todos los colores. Cada píxel se calcula
    igual que en una sola pasada; el error medio se acumula en float64.
    """
    indices = np.full(visible.shape, -1, np.int16)
    alto, ancho = visible.shape
    c = centros.astype(np.float32)
    c2 = (c * c).sum(1)[None, :]
    menos_2ct = -2.0 * c.T
    suma, total = 0.0, 0
    filas = max(1, _PUNTOS_BLOQUE // max(1, ancho))
    for y in range(0, alto, filas):
        franja = visible[y : y + filas]
        puntos = lab[y : y + filas][franja]
        if len(puntos) == 0:
            continue
        d2 = puntos @ menos_2ct
        d2 += (puntos * puntos).sum(1, keepdims=True)
        d2 += c2
        mejor = d2.argmin(1)
        minimo = np.take_along_axis(d2, mejor[:, None], 1)[:, 0]
        np.maximum(minimo, 0.0, out=minimo)
        suma += float(np.sqrt(minimo, out=minimo).sum(dtype=np.float64))
        total += len(puntos)
        indices[y : y + filas][franja] = mejor
    return indices, (suma / total if total else 0.0)


def _distancia_a_segmento(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    ab = b - a
    t = float(np.clip(np.dot(p - a, ab) / max(float(np.dot(ab, ab)), 1e-12), 0.0, 1.0))
    return float(np.linalg.norm(p - (a + t * ab)))


def _grupos_de_borde(indices: np.ndarray, centros: np.ndarray, parejas: list[np.ndarray] | None = None) -> list[int]:
    """Grupos delgados cuyo color es una mezcla de otros dos: píxeles de borde entre colores vecinos.

    Delgado: al erosionar 1 px queda menos del 20% del grupo. Mezcla: en RGB, su centro está a
    menos de _MEZCLA_RGB del segmento entre otros dos centros (el antialiasing mezcla en sRGB, y
    la compresión JPEG desvía algo el color).
    """
    n = len(centros)
    extra = [np.asarray(c, np.float32) for c in (parejas or [])]
    if n + len(extra) < 3:
        return []
    rgb_centros = cv2.cvtColor(centros.reshape(1, -1, 3).astype(np.float32), cv2.COLOR_LAB2RGB)[0] * 255.0
    cruz = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    resultado = []
    for c in range(n):
        mascara = (indices == c).astype(np.uint8)
        total = int(mascara.sum())
        if total == 0:
            continue
        if int(cv2.erode(mascara, cruz).sum()) >= 0.2 * total:
            continue
        otros = [rgb_centros[o] for o in range(n) if o != c and o not in resultado] + extra
        if any(
            _distancia_a_segmento(rgb_centros[c], a, b) < _MEZCLA_RGB
            for i, a in enumerate(otros) for b in otros[i + 1 :]
        ):
            resultado.append(c)
    return resultado


def kmeans_lab(
    rgb: np.ndarray,
    visible: np.ndarray,
    colores: int,
    semilla: int = 0,
    max_muestras: int = 200_000,
    fondo: Color | None = None,
) -> tuple[np.ndarray, np.ndarray, float]:
    """Paleta RGB (n x 3 uint8), índices int16 (-1 en lo invisible) y error medio en ΔE.

    `fondo` es el color de fondo quitado: los bordes entre el arte y ese fondo también son mezclas.
    """
    lab = _a_lab(rgb)
    # Posiciones de lo visible en orden de filas: sirven para muestrear sin copiar todo el LAB.
    visibles = np.flatnonzero(visible.ravel())
    if len(visibles) == 0:
        return np.zeros((0, 3), np.uint8), np.full(visible.shape, -1, np.int16), 0.0
    lab_plano = lab.reshape(-1, 3)
    distintos = _distintos(rgb.reshape(-1, 3)[visibles], colores, semilla)
    if distintos is not None:
        centros = _a_lab(distintos[None])[0]
    else:
        rng = np.random.default_rng(semilla)
        if len(visibles) > max_muestras:
            muestras = lab_plano[visibles[rng.choice(len(visibles), max_muestras, replace=False)]]
        else:
            muestras = lab_plano[visibles]
        cv2.setRNGSeed(semilla)
        criterio = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 50, 0.05)
        _, _, centros = cv2.kmeans(
            np.ascontiguousarray(muestras, np.float32), colores, None, criterio, 3, cv2.KMEANS_PP_CENTERS
        )
    centros = centros.astype(np.float32)
    indices, error = _asignar(lab, centros, visible)
    # Los grupos de borde se reparten entre los demás colores.
    borde = _grupos_de_borde(indices, centros, [np.array(fondo)] if fondo is not None else None)
    if borde:
        centros = np.delete(centros, borde, axis=0)
        indices, error = _asignar(lab, centros, visible)
    # El color de cada entrada es la media RGB del 50% de sus píxeles más cercanos al centro:
    # fiel al original, sin mezclar canales y sin el sesgo de los píxeles de borde. Se calcula sobre
    # una muestra de hasta max_muestras píxeles visibles.
    posiciones = visibles
    if len(posiciones) > max_muestras:
        posiciones = np.random.default_rng(semilla).choice(posiciones, max_muestras, replace=False)
    grupo_m = indices.ravel()[posiciones]
    lab_m = lab_plano[posiciones]
    rgb_m = rgb.reshape(-1, 3)[posiciones]
    distancia_m = np.linalg.norm(lab_m - centros[grupo_m], axis=1)
    usados = np.unique(indices[indices >= 0])
    paleta = np.zeros((len(usados), 3), np.uint8)
    renumerar = np.full(len(centros), -1, np.int16)
    for nuevo, viejo in enumerate(usados):
        renumerar[viejo] = nuevo
        propios = grupo_m == viejo
        if not propios.any():  # grupo diminuto que no cayó en la muestra
            propios = indices.ravel() == viejo
            colores_g = rgb.reshape(-1, 3)[propios]
            paleta[nuevo] = np.round(colores_g.mean(axis=0)).astype(np.uint8)
            continue
        d = distancia_m[propios]
        cercanos = rgb_m[propios][d <= np.median(d)]
        paleta[nuevo] = np.round(cercanos.mean(axis=0)).astype(np.uint8)
    indices = np.where(indices >= 0, renumerar[np.maximum(indices, 0)], -1).astype(np.int16)
    return paleta, indices, error


def palette_mapping(n: int, fusiones: dict[int, int]) -> list[int]:
    """Índices de la paleta base que sobreviven a las fusiones, en el orden de la paleta compacta."""
    destino = np.arange(n)
    for origen, hacia in fusiones.items():
        destino[destino == origen] = hacia
    return sorted(set(int(d) for d in destino))


def apply_palette(
    indices: np.ndarray, paleta: np.ndarray, reemplazos: dict[int, Color], fusiones: dict[int, int]
) -> tuple[np.ndarray, np.ndarray]:
    """Aplica fusiones (índice -> índice destino) y reemplazos de color, y compacta la paleta."""
    if len(paleta) == 0:  # nada visible (todo era fondo): sin colores que aplicar
        return np.full(indices.shape, -1, np.int16), paleta.copy()
    destino = np.arange(len(paleta))
    for origen, hacia in fusiones.items():
        destino[destino == origen] = hacia
    colores = paleta.copy()
    for indice, color in reemplazos.items():
        colores[indice] = color
    usados = palette_mapping(len(paleta), fusiones)
    nuevo = np.full(len(paleta), -1, np.int16)
    for posicion, indice in enumerate(usados):
        nuevo[destino == indice] = posicion
    salida = np.where(indices >= 0, nuevo[np.maximum(indices, 0)], -1).astype(np.int16)
    return salida, colores[usados]


def posterization_warning(rgb: np.ndarray, visible: np.ndarray, error: float) -> bool:
    """True si la imagen parece una foto o un degradado: muchos colores y error de cuantización alto."""
    if error < _ERROR_FOTO:
        return False
    return _distintos(rgb[visible], _COLORES_FOTO) is None
