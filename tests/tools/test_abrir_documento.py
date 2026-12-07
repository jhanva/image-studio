"""Cada herramienta abre un ImageDoc en memoria (spec-editar 3.6)."""

from pathlib import Path

import numpy as np
import pytest

from image_studio.core.image_io import ImageDoc
from image_studio.pipeline.halftone_presets import HalftonePresetStore
from image_studio.tools.halftone.panel import HalftoneTool
from image_studio.tools.vectorize.panel import VectorizeTool


def _doc():
    rgb = np.zeros((80, 120, 3), np.uint8)
    rgb[20:60, 30:90] = (220, 40, 40)
    return ImageDoc(Path("en memoria.png"), rgb, None, (300.0, 300.0), None)


@pytest.mark.parametrize("crear", [lambda: HalftoneTool(HalftonePresetStore()), VectorizeTool])
def test_semitonos_y_vectorizar_abren_un_documento(qtbot, crear):
    herramienta = crear()
    qtbot.addWidget(herramienta)
    assert herramienta.abrir_documento(_doc())
    assert herramienta.sesion is not None
    qtbot.waitUntil(lambda: herramienta.vista_al_dia, timeout=15000)


def test_editar_abre_un_documento(qtbot):
    from image_studio.tools.edit.panel import EditTool

    editar = EditTool()
    qtbot.addWidget(editar)
    assert editar.abrir_documento(_doc())
    assert editar.sesion is not None and editar.sesion.forma == (80, 120)
