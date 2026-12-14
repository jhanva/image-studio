"""Interfaz de las herramientas de la suite."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import QStyle, QWidget

from image_studio.ui.tema import icono

LADO_ICONO_BARRA = 18


def con_iconos(entradas: list[tuple[QAction, str] | None]) -> list[QAction | None]:
    """Pone a cada acción su ícono del tema y devuelve la lista para `barra_integrada`."""
    resultado: list[QAction | None] = []
    for entrada in entradas:
        if entrada is None:
            resultado.append(None)
            continue
        accion, nombre = entrada
        accion.setIcon(icono(nombre))
        resultado.append(accion)
    return resultado


def consejo_con_atajo(accion: QAction) -> None:
    """En una barra de solo íconos, el consejo dice el nombre y el atajo si no los decía."""
    texto = accion.text().rstrip(".")
    atajo = accion.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
    if accion.toolTip() in (accion.text(), texto):
        accion.setToolTip(f"{texto} ({atajo})" if atajo else texto)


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
        # Barra de solo íconos sobre la imagen (spec 11.4).
        barra.setObjectName("barraLienzo")
        barra.setMovable(False)
        barra.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        barra.setIconSize(QSize(LADO_ICONO_BARRA, LADO_ICONO_BARRA))
        for accion in self.barra_integrada():
            if accion is None:
                barra.addSeparator()
            else:
                consejo_con_atajo(accion)
                barra.addAction(accion)

    def detener(self) -> None:
        """Pide cancelar el trabajo en curso antes de cerrar la ventana."""
