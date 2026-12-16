"""Interfaz de las herramientas de la suite."""

from __future__ import annotations

import errno
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import QMessageBox, QStyle, QWidget

from image_studio.core.export import ExportacionCancelada, ruta_definitiva
from image_studio.core.revision_dtf import aviso_resolucion, dpi_reales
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


def _motivo(exc: OSError) -> str:
    """El texto del sistema llega en inglés; los casos habituales se dicen en español."""
    if isinstance(exc, PermissionError):
        return "no hay permiso o el archivo está abierto en otro programa"
    if exc.errno == errno.ENOSPC:
        return "no queda espacio en el disco"
    return str(exc.strerror or exc)


class Tool(QWidget):
    """Un modo del espacio de trabajo. La ventana lo muestra y escucha sus mensajes (spec 10.3)."""

    id: str = ""
    nombre: str = ""
    icono_estandar = QStyle.StandardPixmap.SP_FileIcon
    mensaje = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ultimo_mensaje = ""
        # Respuesta al aviso de baja resolución: True exporta igual. Las pruebas la fijan.
        self.responder_resolucion: Callable[[str], bool] | None = None
        # Respuesta a "ese archivo ya existe" cuando la ruta final no es la elegida en el diálogo.
        self.responder_sobrescribir: Callable[[Path], bool] | None = None

    def icono(self) -> QIcon:
        return self.style().standardIcon(self.icono_estandar)

    def informar(self, texto: str) -> None:
        self.ultimo_mensaje = texto
        self.mensaje.emit(texto)

    def confirmar_resolucion(self, tamano_px: tuple[int, int], ancho_pulgadas: float) -> bool:
        """Antes de exportar: si la imagen queda bajo 150 DPI reales, pregunta (spec 12.2)."""
        texto = aviso_resolucion(dpi_reales(tamano_px[0], ancho_pulgadas), tamano_px)
        if texto is None:
            return True
        if self.responder_resolucion is not None:
            return self.responder_resolucion(texto)
        caja = QMessageBox(QMessageBox.Icon.Warning, "Exportar", texto, parent=self)
        exportar = caja.addButton("Exportar igual", QMessageBox.ButtonRole.AcceptRole)
        caja.setDefaultButton(caja.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole))
        caja.exec()
        return caja.clickedButton() is exportar

    def confirmar_ruta(self, pedida: str | Path, formato: str) -> Path | None:
        """La ruta que se escribirá para ese formato, o None si la persona no quiere reemplazarla.

        El diálogo de guardar ya confirmó la ruta que eligió la persona; si al agregar o corregir
        la extensión resulta otra que ya existe, esa no la confirmó nadie y se pregunta.
        """
        definitiva = ruta_definitiva(pedida, formato)
        if definitiva == Path(pedida) or not definitiva.exists():
            return definitiva
        if (self.responder_sobrescribir or self._preguntar_sobrescribir)(definitiva):
            return definitiva
        self.informar("Exportación cancelada")
        return None

    def _preguntar_sobrescribir(self, ruta: Path) -> bool:
        respuesta = QMessageBox.question(
            self, "Exportar", f"{ruta.name} ya existe en esa carpeta. ¿Reemplazarlo?"
        )
        return respuesta == QMessageBox.StandardButton.Yes

    def escribir_archivo(self, ruta: str | Path, escribir: Callable[[], Path]) -> Path | None:
        """Ejecuta `escribir`; si el sistema rechaza el archivo lo avisa y devuelve None.

        Sin esto, un archivo de solo lectura, abierto en otro programa o un disco lleno lanzan
        OSError en el hilo de la interfaz y, en el ejecutable sin consola, el error se pierde: la
        persona creería que se exportó.
        """
        try:
            return escribir()
        except ExportacionCancelada:
            self.informar("Exportación cancelada")
            return None
        except OSError as exc:
            self.avisar_error_de_escritura(ruta, exc)
            return None

    def avisar_error_de_escritura(self, ruta: str | Path, exc: OSError) -> None:
        self.informar(f"No se pudo guardar {Path(ruta).name}: {_motivo(exc)}")

    def cambios_sin_exportar(self) -> str | None:
        """Lo que se perdería al abrir otra imagen o cerrar, dicho para la persona; None si nada.

        La ventana lo junta de todas las herramientas antes de reemplazar el documento.
        """
        return None

    def liberar_documento(self) -> None:
        """Suelta la imagen y todo lo calculado sobre ella: la ventana abrió otra (spec 10.4)."""

    def liberar_caches(self) -> int:
        """Suelta lo calculado que se puede rehacer, sin cambiar lo que se ve; devuelve los bytes."""
        return 0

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
