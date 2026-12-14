"""Interfaz de las herramientas de la suite."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QStyle, QWidget


class Tool(QWidget):
    """Un modo del espacio de trabajo. La ventana lo muestra y escucha sus mensajes (spec 10.3)."""

    id: str = ""
    nombre: str = ""
    icono_estandar = QStyle.StandardPixmap.SP_FileIcon
    mensaje = Signal(str)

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

    def acciones_comunes(self) -> list[QAction]:
        """Acciones que en el espacio de trabajo hace la ventana: abrir, pegar, exportar, deshacer."""
        return []

    def barra_integrada(self) -> list[QAction | None]:
        """Lo que queda en la barra propia dentro del espacio de trabajo; None es un separador."""
        return []

    def integrar(self) -> None:
        """Pasa a ser un modo del espacio de trabajo (spec 10.3).

        La ventana abre, pega, exporta, deshace y recibe los archivos soltados, así que las acciones
        comunes pierden sus atajos y la barra propia queda solo con lo de este modo.
        """
        self.setAcceptDrops(False)
        for accion in self.acciones_comunes():
            accion.setShortcuts([])
        barra = getattr(self, "barra", None)
        if barra is None:
            return
        barra.clear()
        for accion in self.barra_integrada():
            if accion is None:
                barra.addSeparator()
            else:
                barra.addAction(accion)

    def detener(self) -> None:
        """Pide cancelar el trabajo en curso antes de cerrar la ventana."""
