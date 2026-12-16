"""Ejecutar funciones en el QThreadPool y recibir el resultado en el hilo principal."""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _Senales(QObject):
    listo = Signal(object)
    fallo = Signal(str)
    avance = Signal(object)


def mensaje_de_error(exc: Exception) -> str:
    """Texto para la barra de estado. La falta de memoria se dice en español y sin el tipo."""
    if isinstance(exc, MemoryError):
        return str(exc) or "No hay memoria suficiente para terminar la tarea"
    return f"{type(exc).__name__}: {exc}"


class Tarea(QRunnable):
    def __init__(self, funcion: Callable, *args, con_avance: bool = False):
        super().__init__()
        self.funcion = funcion
        self.args = args
        self.con_avance = con_avance
        self.senales = _Senales()

    def run(self) -> None:
        try:
            if self.con_avance:
                resultado = self.funcion(*self.args, reportar=self.senales.avance.emit)
            else:
                resultado = self.funcion(*self.args)
        except Exception as exc:  # el error se muestra en la interfaz, no se pierde en el hilo
            logging.getLogger("image_studio").exception("Tarea en segundo plano: %s", getattr(self.funcion, "__qualname__", self.funcion))
            self._soltar()
            self.senales.fallo.emit(mensaje_de_error(exc))
            return
        self._soltar()
        self.senales.listo.emit(resultado)

    def _soltar(self) -> None:
        """Suelta la función y sus argumentos (con 48 MP, cientos de MB) en cuanto terminan."""
        self.funcion, self.args = None, ()


def _cerrar(tarea: Tarea, con_avance: bool) -> None:
    """Desconecta las señales: Qt guarda los lambdas conectados y estos a la tarea, un ciclo que
    pasa por C++ y que el recolector de Python no ve. Sin esto cada tarea, con lo que capturan sus
    lambdas, quedaba viva para siempre."""
    _activas.discard(tarea)
    tarea.senales.listo.disconnect()
    tarea.senales.fallo.disconnect()
    if con_avance:
        tarea.senales.avance.disconnect()


# Referencias vivas hasta que la tarea avisa; sin ellas Python puede destruir las señales antes.
_activas: set[Tarea] = set()


def ejecutar(
    funcion: Callable,
    *args,
    al_terminar: Callable[[object], None],
    al_fallar: Callable[[str], None],
    al_avanzar: Callable[[object], None] | None = None,
    pool: QThreadPool | None = None,
) -> Tarea:
    """Si se pasa al_avanzar, la función recibe reportar=callable para enviar avances."""
    tarea = Tarea(funcion, *args, con_avance=al_avanzar is not None)
    _activas.add(tarea)
    if al_avanzar is not None:
        tarea.senales.avance.connect(al_avanzar)
    con_avance = al_avanzar is not None
    tarea.senales.listo.connect(lambda resultado: (_cerrar(tarea, con_avance), al_terminar(resultado)))
    tarea.senales.fallo.connect(lambda mensaje: (_cerrar(tarea, con_avance), al_fallar(mensaje)))
    (pool or QThreadPool.globalInstance()).start(tarea)
    return tarea
