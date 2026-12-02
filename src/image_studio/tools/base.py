"""Interfaz de las herramientas de la suite."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QStyle, QWidget


class Tool(QWidget):
    """Un panel de la suite. La ventana lo muestra en la barra lateral y escucha sus mensajes."""

    id: str = ""
    nombre: str = ""
    icono_estandar = QStyle.StandardPixmap.SP_FileIcon
    mensaje = Signal(str)
    # Pide a la ventana abrir un documento en memoria en otra herramienta: (id de la herramienta, ImageDoc).
    pedir_abrir_en = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ultimo_mensaje = ""

    def icono(self) -> QIcon:
        return self.style().standardIcon(self.icono_estandar)

    def informar(self, texto: str) -> None:
        self.ultimo_mensaje = texto
        self.mensaje.emit(texto)

    def abrir_documento(self, doc) -> bool:
        """Abre un `ImageDoc` en memoria (spec-editar 3.6). Las herramientas que lo admiten lo redefinen."""
        return False

    def detener(self) -> None:
        """Pide cancelar el trabajo en curso antes de cerrar la ventana."""
