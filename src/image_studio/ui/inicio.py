"""Pantalla de inicio del espacio de trabajo: abrir, pegar y archivos recientes (spec 10.6)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from image_studio.core.image_io import ImageLoadError, load_thumbnail
from image_studio.ui.tema import TARJETA, icono

LADO_MINIATURA = 160


def _icono(rgba: np.ndarray) -> QIcon:
    alto, ancho = rgba.shape[:2]
    datos = np.ascontiguousarray(rgba)
    imagen = QImage(datos.data, ancho, alto, ancho * 4, QImage.Format.Format_RGBA8888).copy()
    return QIcon(QPixmap.fromImage(imagen))


class PantallaInicio(QWidget):
    abrir_ruta = Signal(Path)
    pedir_abrir = Signal()
    pedir_pegar = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._generacion = 0
        marcador = QPixmap(LADO_MINIATURA, LADO_MINIATURA)
        marcador.fill(TARJETA)
        self._marcador = QIcon(marcador)
        titulo = QLabel("Image Studio")
        titulo.setObjectName("tituloInicio")
        titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        guia = QLabel("Arrastra una imagen a esta ventana o elige cómo empezar")
        guia.setObjectName("guiaInicio")
        guia.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.boton_abrir = QPushButton("Abrir imagen...")
        self.boton_abrir.setToolTip("Abrir una imagen (Ctrl+O)")
        self.boton_abrir.setIcon(icono("folder-open"))
        self.boton_abrir.setDefault(True)
        self.boton_abrir.clicked.connect(self.pedir_abrir)
        self.boton_pegar = QPushButton("Pegar del portapapeles")
        self.boton_pegar.setToolTip("Pegar una imagen del portapapeles (Ctrl+V)")
        self.boton_pegar.setIcon(icono("clipboard"))
        self.boton_pegar.clicked.connect(self.pedir_pegar)
        botones = QHBoxLayout()
        botones.addStretch(1)
        botones.addWidget(self.boton_abrir)
        botones.addWidget(self.boton_pegar)
        botones.addStretch(1)

        self.titulo_recientes = QLabel("Recientes")
        self.titulo_recientes.setObjectName("tituloColumna")
        self.lista_recientes = QListWidget()
        self.lista_recientes.setObjectName("listaRecientes")
        self.lista_recientes.setViewMode(QListWidget.ViewMode.IconMode)
        self.lista_recientes.setIconSize(QSize(LADO_MINIATURA, LADO_MINIATURA))
        self.lista_recientes.setGridSize(QSize(LADO_MINIATURA + 32, LADO_MINIATURA + 40))
        self.lista_recientes.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.lista_recientes.setMovement(QListWidget.Movement.Static)
        self.lista_recientes.setWordWrap(True)
        self.lista_recientes.setUniformItemSizes(True)
        self.lista_recientes.itemActivated.connect(self._activar)
        self.lista_recientes.itemClicked.connect(self._activar)

        columna = QVBoxLayout(self)
        columna.setContentsMargins(48, 48, 48, 24)
        columna.addStretch(1)
        columna.addWidget(titulo)
        columna.addWidget(guia)
        columna.addSpacing(16)
        columna.addLayout(botones)
        columna.addSpacing(32)
        columna.addWidget(self.titulo_recientes)
        columna.addWidget(self.lista_recientes, 2)
        columna.addStretch(1)  # sin recientes, el contenido queda centrado

    def mostrar_recientes(self, rutas: list[Path]) -> None:
        """Llena la lista; las miniaturas llegan de a una, sin bloquear la ventana.

        Se cargan en el hilo principal, una por vuelta del bucle de eventos: abrir con Pillow
        en un hilo de trabajo deja ese hilo sin poder emitir señales de Qt (falla con
        "Signal source has been deleted"), así que la tarea nunca avisaba.
        """
        self._generacion += 1
        generacion = self._generacion
        self.lista_recientes.clear()
        pendientes = []
        for ruta in rutas:
            # Con tamaños uniformes la lista mide el primer elemento: sin ícono quedaría diminuto.
            item = QListWidgetItem(self._marcador, ruta.name)
            item.setToolTip(str(ruta))
            item.setData(Qt.ItemDataRole.UserRole, str(ruta))
            self.lista_recientes.addItem(item)
            pendientes.append((item, ruta))
        vacia = not rutas
        self.titulo_recientes.setHidden(vacia)
        self.lista_recientes.setHidden(vacia)
        QTimer.singleShot(0, lambda: self._siguiente_miniatura(generacion, pendientes))

    def _siguiente_miniatura(self, generacion: int, pendientes: list) -> None:
        if not pendientes or not isValid(self.lista_recientes) or generacion != self._generacion:
            return
        item, ruta = pendientes.pop(0)
        try:
            item.setIcon(_icono(load_thumbnail(ruta, LADO_MINIATURA)))
        except ImageLoadError:
            pass  # sin miniatura: queda el nombre
        QTimer.singleShot(0, lambda: self._siguiente_miniatura(generacion, pendientes))

    def _activar(self, item: QListWidgetItem) -> None:
        self.abrir_ruta.emit(Path(item.data(Qt.ItemDataRole.UserRole)))
