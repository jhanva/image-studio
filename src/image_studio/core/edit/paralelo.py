"""Procesar una imagen por franjas de filas en paralelo.

Las operaciones elemento a elemento de numpy usan un solo núcleo y crean temporales del tamaño de
la imagen. Por franjas de pocas filas los temporales caben en la caché, y repartidas en bloques
entre hilos (numpy y OpenCV liberan el GIL) usan todos los núcleos. El resultado es el mismo que en
una sola pasada.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import numpy as np

PIXELES_POR_FRANJA = 24_000  # unas filas: los temporales float32 caben en la caché
PIXELES_POR_HILO = 500_000
HILOS = os.cpu_count() or 4
_ejecutor: ThreadPoolExecutor | None = None


def _pool() -> ThreadPoolExecutor:
    global _ejecutor
    if _ejecutor is None:
        _ejecutor = ThreadPoolExecutor(max_workers=HILOS, thread_name_prefix="edicion")
    return _ejecutor


def por_franjas(alto: int, ancho: int, funcion: Callable[[int, int], None]) -> None:
    """Llama a funcion(y0, y1) para franjas de filas que cubren [0, alto), en paralelo si conviene."""
    filas = max(1, PIXELES_POR_FRANJA // max(1, ancho))
    bloques = min(HILOS, max(1, alto * ancho // PIXELES_POR_HILO))

    def bloque(a: int, b: int) -> None:
        for y in range(a, b, filas):
            funcion(y, min(b, y + filas))

    if bloques == 1:
        bloque(0, alto)
        return
    cortes = np.linspace(0, alto, bloques + 1).astype(int)
    trabajos = [_pool().submit(bloque, a, b) for a, b in zip(cortes[:-1], cortes[1:]) if b > a]
    for trabajo in trabajos:
        trabajo.result()
