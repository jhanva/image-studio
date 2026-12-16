"""Contrato público de Tool (fase 7): la ventana solo usa lo declarado en tools/base.py."""

import re
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtGui import QAction

from image_studio.core.image_io import ImageDoc
from image_studio.pipeline.halftone_presets import HalftonePresetStore
from image_studio.pipeline.recientes import RecentStore
from image_studio.tools.base import Tool
from image_studio.tools.edit.panel import EditTool
from image_studio.tools.halftone.panel import HalftoneTool
from image_studio.tools.vectorize.panel import VectorizeTool
from image_studio.ui.main_window import MainWindow

CONTRATO = (
    "abrir_documento", "cambiar_documento", "liberar_documento", "liberar_caches", "cambios_sin_exportar",
    "cancelar_trabajo", "detener", "acciones_comunes", "barra_integrada", "integrar", "exportar_dialogo",
    "puede_deshacer_propio", "deshacer", "rehacer",
)


@pytest.fixture(params=["editar", "semitonos", "vectorizar"])
def herramienta(request, qtbot, removedor_falso):
    tool = {
        "editar": lambda: EditTool(removedor_falso),
        "semitonos": lambda: HalftoneTool(HalftonePresetStore()),
        "vectorizar": VectorizeTool,
    }[request.param]()
    qtbot.addWidget(tool)
    return tool


def test_cada_herramienta_cumple_el_contrato_sin_documento(herramienta):
    assert isinstance(herramienta, Tool) and herramienta.id and herramienta.nombre
    for nombre in CONTRATO:
        assert callable(getattr(herramienta, nombre)), nombre
    assert not herramienta.ocupado and not herramienta.cancelable and not herramienta.puede_exportar
    assert herramienta.cambios_sin_exportar() is None
    assert herramienta.liberar_caches() == 0
    assert not herramienta.cancelar_trabajo()
    herramienta.liberar_documento()
    assert all(isinstance(a, QAction) for a in herramienta.acciones_exportar())


def test_la_ventana_no_toca_lo_privado_de_las_herramientas():
    fuente = Path("src/image_studio/ui/main_window.py").read_text(encoding="utf-8")
    assert not re.findall(r"(?:editar|salida|herramienta|semitonos|vectorizar|\])\._[a-z]", fuente)
    assert "hasattr(" not in fuente


class SalidaMinima(Tool):
    """Una salida que solo implementa lo mínimo del contrato."""

    def __init__(self, id_):
        super().__init__()
        self.id = self.nombre = id_
        self.accion_exportar = QAction("Exportar", self)
        self.accion_exportar.setEnabled(False)
        self.abiertos, self.exportados = [], 0

    def acciones_comunes(self):
        return [self.accion_exportar]

    def acciones_exportar(self):
        return [self.accion_exportar]

    def abrir_documento(self, doc):
        self.abiertos.append(doc)
        return True

    def exportar_dialogo(self):
        self.exportados += 1


def test_la_ventana_funciona_con_cualquier_salida_que_cumpla_el_contrato(qtbot, tmp_path, removedor_falso):
    from PIL import Image

    semitonos, vectorizar = SalidaMinima("semitonos"), SalidaMinima("vectorizar")
    ventana = MainWindow(EditTool(removedor_falso), semitonos, vectorizar, RecentStore(tmp_path / "r.json"))
    qtbot.addWidget(ventana)
    ruta = tmp_path / "a.png"
    Image.fromarray(np.zeros((30, 40, 3), np.uint8)).save(ruta)
    assert ventana.abrir(ruta)
    assert ventana.elegir_modo("semitonos") and len(semitonos.abiertos) == 1
    assert ventana.actual() is semitonos
    assert not ventana.accion_exportar.isEnabled()
    semitonos.accion_exportar.setEnabled(True)
    ventana.exportar()
    assert semitonos.exportados == 1
    ventana.deshacer()  # sin deshacer propio ni pasos: no hace nada
    assert ventana.elegir_modo("vectorizar") and len(vectorizar.abiertos) == 1
