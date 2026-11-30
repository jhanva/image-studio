"""S13: con tono neutro y tinta original, la salida es la de antes de la ampliación (spec 7.5).

Los hashes se calcularon sobre `develop` antes de agregar tono y tinta única. Si una versión nueva
de numpy u OpenCV los cambia de forma legítima, se recalculan en `develop` y se explica en el commit.
"""

import hashlib

import numpy as np
import pytest

from image_studio.core.halftone.knockout import BLANCO, NEGRO
from image_studio.core.halftone.render import PROTEGER, render
from image_studio.core.halftone.settings import HalftoneSettings


def _imagen(fondo: int) -> tuple[np.ndarray, np.ndarray]:
    alto, ancho = 96, 160
    y, x = np.mgrid[0:alto, 0:ancho].astype(np.float32)
    rgb = np.empty((alto, ancho, 3), np.uint8)
    rgb[..., 0] = (x * 255 / (ancho - 1)).astype(np.uint8)
    rgb[..., 1] = (y * 255 / (alto - 1)).astype(np.uint8)
    rgb[..., 2] = ((x + y) * 255 / (ancho + alto - 2)).astype(np.uint8)
    rgb[:12] = fondo
    alpha = np.ones((alto, ancho), np.float32)
    alpha[:, -16:] = np.linspace(1.0, 0.0, 16, dtype=np.float32)[None, :]
    return rgb, alpha


_CASOS = {
    "negro_por_defecto": (0, NEGRO, {}),
    "blanco_restaurar_0": (255, BLANCO, {"knockout": "blanco", "restaurar": 0}),
    "blanco_restaurar_100": (255, BLANCO, {"knockout": "blanco", "restaurar": 100}),
    "lineas_cortar_proteger": (
        0, NEGRO, {"patron": "lineas_onduladas", "semitransparencia": "cortar", "lpi": 20, "peso": 40},
    ),
}

_HASHES = {
    "negro_por_defecto": "5227373e9d5488e22ae01fdb264a39e04e44fca11bc752431882f6d8f8b509a1",
    "blanco_restaurar_0": "0b4cc73c1f016643ddc87851e4efbaff453dbd378318781989406c8be667d3f5",
    "blanco_restaurar_100": "14e43fa34dc6a958b6ffa5ec2dfe87aaed36dcb7dd43333f57e8d77f61ebdbf2",
    "lineas_cortar_proteger": "889f6a5532464e7bc4f0eedc870f92dd4a05f095aaffc82723a63628b57b4286",
}


def _salida(nombre: str) -> np.ndarray:
    fondo, k, ajustes = _CASOS[nombre]
    rgb, alpha = _imagen(fondo)
    marcas = np.zeros(alpha.shape, np.uint8)
    if "proteger" in nombre:
        marcas[40:60, 40:60] = PROTEGER
    eliminado = np.zeros(alpha.shape, bool)
    # Punto y hueco mínimos en 0: la salida debe ser la de 0.7.0 (S13 y S26).
    neutros = {"punto_minimo_mm": 0, "hueco_minimo_mm": 0, **ajustes}
    return render(rgb, alpha, eliminado, marcas, HalftoneSettings(**neutros), k)


@pytest.mark.parametrize("nombre", list(_CASOS))
def test_s13_la_salida_no_cambia(nombre):
    salida = _salida(nombre)
    assert hashlib.sha256(np.ascontiguousarray(salida).tobytes()).hexdigest() == _HASHES[nombre]
