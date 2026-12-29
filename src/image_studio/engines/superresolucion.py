"""Ampliación x4 con un modelo ONNX, por mosaicos con contexto.

El modelo recibe RGB float32 NCHW en [0, 1] de alto y ancho dinámicos y devuelve lo mismo x4.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from image_studio.core.mejorar import FACTOR, LADO_MOSAICO, MARGEN, SOLAPE
from image_studio.engines.model_manager import ModelError


def _inferir(sesion, entrada: str, mosaico: np.ndarray) -> np.ndarray:
    """HxWx3 float32 en [0, 255], cuatro veces más grande que el mosaico."""
    alto, ancho = mosaico.shape[:2]
    x = np.ascontiguousarray(mosaico.transpose(2, 0, 1)[None], np.float32) / 255.0
    try:
        salida = sesion.run(None, {entrada: x})[0]
    except MemoryError:
        raise
    except Exception as exc:
        raise ModelError(f"El modelo no pudo procesar la imagen: {exc}") from exc
    esperada = (1, 3, alto * FACTOR, ancho * FACTOR)
    if salida.shape != esperada:
        raise ModelError(f"Salida inesperada del modelo: {salida.shape} en vez de {esperada}")
    y = np.nan_to_num(salida[0].astype(np.float32).transpose(1, 2, 0))
    return np.clip(y, 0.0, 1.0) * 255.0


def _rampa(n: int, solape: int) -> np.ndarray:
    """Peso del mosaico nuevo en los primeros `n` píxeles de salida de la banda de fundido."""
    return (np.arange(n, dtype=np.float32) + 0.5) / (2 * solape * FACTOR)


def ampliar(
    sesion,
    rgb: np.ndarray,
    al_avanzar: Callable[[int, int], None] | None = None,
    revisar: Callable[[], None] | None = None,
    lado: int = LADO_MOSAICO,
    margen: int = MARGEN,
    solape: int = SOLAPE,
) -> np.ndarray:
    """RGB uint8 x4. `revisar()` se llama antes de cada mosaico y puede lanzar para cancelar.

    Cada mosaico cubre su celda de `lado` píxeles más `solape` hacia cada vecino, y entra con
    `margen` píxeles de contexto alrededor, reflejados en los bordes de la imagen. La salida del
    margen se descarta siempre y en la banda de `2 * solape` los vecinos se funden con una rampa
    lineal. La banda es angosta porque promediar mosaicos borra textura.

    Además de la salida, solo se retiene en float una franja del alto de un mosaico. Se funde antes
    de redondear: con uint8 los saltos de un nivel caerían todos en la misma columna.
    """
    alto, ancho = rgb.shape[:2]
    solape = min(solape, lado // 2)
    acolchada = np.pad(rgb, ((margen, margen), (margen, margen), (0, 0)), mode="reflect")
    ys, xs = range(0, alto, lado), range(0, ancho, lado)
    entrada = sesion.get_inputs()[0].name
    lienzo = np.empty((alto * FACTOR, ancho * FACTOR, 3), np.uint8)
    m, hechos, total = margen * FACTOR, 0, len(ys) * len(xs)
    cola = None  # filas en float que la franja anterior comparte con la siguiente
    for y in ys:
        y0, y1 = max(0, y - solape), min(alto, y + lado + solape)
        franja = np.empty(((y1 - y0) * FACTOR, ancho * FACTOR, 3), np.float32)
        for x in xs:
            if revisar:
                revisar()
            x0, x1 = max(0, x - solape), min(ancho, x + lado + solape)
            trozo = _inferir(sesion, entrada, acolchada[y0 : y1 + 2 * margen, x0 : x1 + 2 * margen])
            util = trozo[m : m + franja.shape[0], m : m + (x1 - x0) * FACTOR]
            destino = franja[:, x0 * FACTOR : x1 * FACTOR]
            if x and solape:
                n = (min(ancho, x + solape) - x0) * FACTOR
                previo = destino[:, :n]
                util[:, :n] = previo + (util[:, :n] - previo) * _rampa(n, solape)[:, None]
            destino[:] = util
            hechos += 1
            if al_avanzar:
                al_avanzar(hechos, total)
        if y and solape:
            n = (min(alto, y + solape) - y0) * FACTOR
            previo = cola[:n]
            franja[:n] = previo + (franja[:n] - previo) * _rampa(n, solape)[:, None, None]
        cola = franja[max(0, (y + lado - solape - y0) * FACTOR) :].copy()
        for i in range(0, franja.shape[0], 64):  # por partes, sin duplicar la franja
            parte = franja[i : i + 64]
            lienzo[y0 * FACTOR + i : y0 * FACTOR + i + len(parte)] = parte + 0.5
    return lienzo
