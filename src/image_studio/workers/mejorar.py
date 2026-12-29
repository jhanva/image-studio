"""Trabajo en segundo plano de Mejorar imagen: conversión a PIL, mejora y vista comparativa."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from image_studio.ui.qt_image import rgba


@dataclass(eq=False)
class ResultadoMejora:
    rgb: np.ndarray
    alpha: np.ndarray | None
    antes: np.ndarray
    """RGBA del original ampliado al tamaño del resultado, para el comparador."""
    despues: np.ndarray


def trabajo_mejorar(
    rgb: np.ndarray,
    alpha: np.ndarray | None,
    opciones: dict,
    cancelacion: threading.Event,
    funcion: Callable | None = None,
    reportar: Callable[[int], None] | None = None,
) -> ResultadoMejora | None:
    """Devuelve None si se canceló. `funcion` sustituye a tools.mejorar.mejorar en las pruebas."""
    if funcion is None:
        # Importación diferida: la ventana no carga el motor hasta que se usa.
        from image_studio.tools.mejorar import mejorar as funcion

    imagen = Image.fromarray(rgb)
    if alpha is not None:
        imagen.putalpha(Image.fromarray(np.rint(np.clip(alpha, 0.0, 1.0) * 255).astype(np.uint8)))
    try:
        salida = funcion(imagen, progreso=reportar, cancelar=cancelacion.is_set, **opciones)
    except InterruptedError:
        return None
    if cancelacion.is_set():
        return None

    transparente = "A" in salida.getbands() or "transparency" in salida.info
    pixeles = np.array(salida.convert("RGBA" if transparente else "RGB"))
    nuevo_rgb = np.ascontiguousarray(pixeles[..., :3])
    nuevo_alpha = pixeles[..., 3].astype(np.float32) / 255.0 if transparente else None
    despues = rgba(nuevo_rgb, nuevo_alpha)
    antes = rgba(rgb, alpha)
    if antes.shape != despues.shape:
        antes = cv2.resize(antes, (despues.shape[1], despues.shape[0]), interpolation=cv2.INTER_LINEAR)
    return ResultadoMejora(nuevo_rgb, nuevo_alpha, antes, despues)
