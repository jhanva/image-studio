"""Controles compartidos por los paneles de las herramientas."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from image_studio.ui.tema import icono


class Deslizador(QWidget):
    """Barra y casilla numérica sincronizadas; el valor oficial es el de la casilla.

    `gesto_inicio` y `gesto_fin` avisan cuando se empieza y se suelta la barra, para que el cálculo
    en vivo no lance el cálculo completo mientras se arrastra.
    """

    gesto_inicio = Signal()
    gesto_fin = Signal()

    def __init__(self, minimo, maximo, paso, decimales=0, sufijo="", parent=None):
        super().__init__(parent)
        self._factor = 10**decimales
        self.casilla = QDoubleSpinBox()
        self.casilla.setRange(minimo, maximo)
        self.casilla.setSingleStep(paso)
        self.casilla.setDecimals(decimales)
        self.casilla.setSuffix(sufijo)
        self.casilla.setKeyboardTracking(False)
        self.barra = QSlider(Qt.Orientation.Horizontal)
        self.barra.setRange(round(minimo * self._factor), round(maximo * self._factor))
        self.barra.valueChanged.connect(lambda v: self.casilla.setValue(v / self._factor))
        self.casilla.valueChanged.connect(self._a_barra)
        self.barra.sliderPressed.connect(self.gesto_inicio)
        self.barra.sliderReleased.connect(self.gesto_fin)
        diseno = QHBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        diseno.addWidget(self.barra, 1)
        diseno.addWidget(self.casilla)
        self.valueChanged = self.casilla.valueChanged

    def _a_barra(self, valor: float) -> None:
        self.barra.blockSignals(True)
        self.barra.setValue(round(valor * self._factor))
        self.barra.blockSignals(False)

    def value(self) -> float:
        return self.casilla.value()

    def setValue(self, valor: float) -> None:
        self.casilla.setValue(valor)


class GrupoPlegable(QFrame):
    """Tarjeta de controles con un título que pliega o despliega su contenido (spec 11.4).

    Plegar solo oculta: los controles conservan su valor. `set_marca` muestra un punto junto al
    título, para avisar de un ajuste modificado dentro de un grupo plegado.
    """

    plegado_cambio = Signal(bool)

    def __init__(self, titulo: str, plegado: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("tarjeta")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.flecha = ""
        self.boton_titulo = QToolButton()
        self.boton_titulo.setText(titulo)
        self.boton_titulo.setAutoRaise(True)
        self.boton_titulo.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        fuente = self.boton_titulo.font()
        fuente.setBold(True)
        self.boton_titulo.setFont(fuente)
        self.boton_titulo.clicked.connect(lambda: self.set_plegado(not self._plegado))
        self.marca = QLabel()
        self.marca.setFixedSize(8, 8)
        self.marca.setStyleSheet("background: palette(highlight); border-radius: 4px;")
        self.marca.setToolTip("Hay ajustes distintos del preset en este grupo")
        self.marca.hide()
        cabecera = QHBoxLayout()
        cabecera.setContentsMargins(0, 0, 0, 0)
        cabecera.addWidget(self.boton_titulo)
        cabecera.addWidget(self.marca)
        cabecera.addStretch(1)
        self._contenido = QWidget()
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(6, 4, 6, 6)
        diseno.setSpacing(2)
        diseno.addLayout(cabecera)
        diseno.addWidget(self._contenido)
        self._plegado = not plegado
        self.set_plegado(plegado)

    def titulo(self) -> str:
        return self.boton_titulo.text()

    def contenido(self) -> QWidget:
        """El widget donde se ponen los controles (con su propio layout)."""
        return self._contenido

    def plegado(self) -> bool:
        return self._plegado

    def set_plegado(self, plegado: bool) -> None:
        if plegado == self._plegado:
            return
        self._plegado = plegado
        self._contenido.setHidden(plegado)
        self.flecha = "chevron-right" if plegado else "chevron-down"
        self.boton_titulo.setIcon(icono(self.flecha))
        self.plegado_cambio.emit(plegado)

    def tiene_marca(self) -> bool:
        return not self.marca.isHidden()

    def set_marca(self, visible: bool) -> None:
        self.marca.setVisible(visible)


def muestra_color(color: tuple[int, int, int], lado: int = 16) -> QPixmap:
    """Cuadrado del color, para listas y etiquetas."""
    pixmap = QPixmap(lado, lado)
    pixmap.fill(QColor(*color))
    return pixmap
