"""Arranque de la interfaz gráfica y tema oscuro."""

from __future__ import annotations

import sys
from pathlib import Path
from time import perf_counter

from PySide6.QtWidgets import QApplication

from image_studio.engines.warmup import prepare_engines
from image_studio.pipeline.device_choice import choose
from image_studio.pipeline.presets_store import PresetStore
from image_studio.pipeline.remover_cache import RemoverCache
from image_studio.tools.base import Tool
from image_studio.tools.edit.panel import EditTool
from image_studio.tools.halftone.panel import HalftoneTool
from image_studio.tools.vectorize.panel import VectorizeTool
from image_studio.ui import registro
from image_studio.ui.main_window import MainWindow
from image_studio.ui.tema import aplicar_tema
from image_studio.workers.tasks import ejecutar

PREPARANDO_MOTOR = "Preparando el motor (la primera vez puede tardar un minuto)..."


def motor_listo(ventana: MainWindow, segundos: float) -> None:
    """Avisa que el motor está listo solo si la barra sigue con el mensaje de preparación.

    El motor tarda hasta un minuto en prepararse; si mientras tanto una herramienta mostró un aviso
    propio (por ejemplo, el resultado de Proteger sujeto con IA), ese aviso es más reciente y queda.
    """
    if ventana.statusBar().currentMessage() == PREPARANDO_MOTOR:
        ventana.statusBar().showMessage(f"Motor listo ({segundos:.0f} s)")


def preparar_motor(cache: RemoverCache) -> float:
    """Compila el motor de matting y precarga el modelo de recorte; devuelve los segundos totales.

    La precarga es una ayuda: si falla, el primer recorte vuelve a cargar el modelo y ahí sí
    muestra el error. Por eso un fallo de la precarga solo queda en el registro.
    """
    inicio = perf_counter()
    prepare_engines()
    try:
        cache.precargar()
    except Exception:
        registro.registrar_excepcion("Precarga del modelo")
    return perf_counter() - inicio


def crear_herramientas(cache: RemoverCache, presets: PresetStore | None = None) -> list[Tool]:
    """Editar (dueño del documento), Semitonos y Vectorizar, en el orden de la barra de modos."""
    presets = presets or PresetStore()
    # Quitar fondo es un modo de Editar (spec-editar 8): Editar recibe el motor y los presets.
    return [EditTool(cache, presets), HalftoneTool(motor=cache), VectorizeTool()]


def crear_ventana(rutas: list[str]) -> MainWindow:
    cache = RemoverCache()
    ventana = MainWindow(*crear_herramientas(cache))
    eleccion = choose("auto", cache.hardware)
    ventana.mostrar_equipo(f"{cache.hardware.describir()} | automático: {eleccion.descripcion}")
    ventana.statusBar().showMessage(PREPARANDO_MOTOR)
    ejecutar(
        preparar_motor,
        cache,
        al_terminar=lambda segundos: motor_listo(ventana, segundos),
        al_fallar=lambda mensaje: ventana.statusBar().showMessage(f"Error al preparar el motor: {mensaje}"),
    )
    if rutas:
        ventana.abrir(Path(rutas[0]))
    return ventana


def _identidad_windows() -> None:
    """Desde el código fuente, la barra de tareas agruparía la ventana con python.exe y su ícono."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ImageStudio.App")


def run(argv: list[str]) -> int:
    _identidad_windows()
    registro.configurar()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Image Studio")
    aplicar_tema(app)
    ventana = crear_ventana(argv)
    registro.instalar_manejador(lambda mensaje: ventana.statusBar().showMessage(mensaje))
    ventana.show()
    return app.exec()
