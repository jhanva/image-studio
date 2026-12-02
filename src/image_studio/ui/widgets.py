"""Controles compartidos por los paneles de las herramientas."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QSlider, QWidget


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


def muestra_color(color: tuple[int, int, int], lado: int = 16) -> QPixmap:
    """Cuadrado del color, para listas y etiquetas."""
    pixmap = QPixmap(lado, lado)
    pixmap.fill(QColor(*color))
    return pixmap
