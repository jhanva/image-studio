"""Modos de interacción del lienzo (spec-semitonos 9.3).

Un modo recibe los eventos del ratón en coordenadas de la escena (las de la imagen) y puede
agregar elementos de superposición a la escena. El lienzo conserva para todos los modos el zoom,
el desplazamiento (botón central o espacio más arrastre) y el ajuste a la ventana.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, Qt

if TYPE_CHECKING:
    from image_studio.ui.canvas.view import CanvasView


class InteraccionLienzo:
    """Base: no hace nada. Las subclases redefinen lo que necesitan."""

    cursor = Qt.CursorShape.ArrowCursor
    muestra_pincel = False

    def __init__(self) -> None:
        self.vista: CanvasView | None = None

    def activar(self, vista: CanvasView) -> None:
        self.vista = vista

    def desactivar(self) -> None:
        self.vista = None

    def presionar(self, punto: QPointF, evento) -> bool:
        """Devuelve True si empieza un gesto: los movimientos siguientes llegan a `mover`."""
        return False

    def mover(self, punto: QPointF, evento) -> None:
        """Movimiento durante el gesto."""

    def soltar(self, punto: QPointF, evento) -> None:
        """Fin del gesto."""

    def sobrevolar(self, punto: QPointF, evento) -> None:
        """Movimiento sin gesto."""

    def doble_clic(self, punto: QPointF, evento) -> bool:
        return False

    def tecla(self, evento) -> bool:
        """Devuelve True si consumió la tecla."""
        return False

    def cancelar(self) -> None:
        """Esc durante el gesto: deshacer lo que el gesto cambió."""


class PincelInteraccion(InteraccionLienzo):
    """Pinceles: emite las señales de trazo del lienzo, como antes de existir los modos."""

    cursor = Qt.CursorShape.CrossCursor
    muestra_pincel = True

    def presionar(self, punto: QPointF, evento) -> bool:
        if evento.button() != Qt.MouseButton.LeftButton or self.vista is None:
            return False
        self.vista.trazo_inicio.emit(punto)
        return True

    def mover(self, punto: QPointF, evento) -> None:
        self.vista.trazo_mueve.emit(punto)

    def soltar(self, punto: QPointF, evento) -> None:
        self.vista.trazo_fin.emit()

    def cancelar(self) -> None:
        # Un trazo no se cancela a medias: se cierra y queda en el historial (Ctrl+Z lo deshace).
        self.vista.trazo_fin.emit()
