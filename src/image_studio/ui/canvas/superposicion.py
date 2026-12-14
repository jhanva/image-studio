"""Elementos de superposición del lienzo que no se escalan con el zoom (spec-semitonos 9.10).

`Rotulo` (texto con fondo), `Manija` (círculo) y `Guia` (líneas de 1 px de pantalla). Se colocan
en coordenadas de la escena (la imagen) y se dibujan a tamaño fijo en pantalla.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsItem, QGraphicsPathItem

from image_studio.ui.tema import ACENTO

Z_SUPERPOSICION = 20
FONDO_ROTULO = QColor(20, 20, 22, 215)
TEXTO_ROTULO = QColor(240, 240, 240)


class Rotulo(QGraphicsItem):
    """Texto con fondo; `desplazamiento` en px de pantalla desde el punto de la escena."""

    MARGEN = 5.0

    def __init__(self, desplazamiento: QPointF = QPointF(16, 16)):
        super().__init__()
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self.setZValue(Z_SUPERPOSICION + 1)
        self._texto = ""
        self._desplazamiento = QPointF(desplazamiento)
        self._fuente = QFont()
        self._fuente.setPointSizeF(9.5)
        self._rect = QRectF()

    @property
    def texto(self) -> str:
        return self._texto

    def set_texto(self, texto: str) -> None:
        self.prepareGeometryChange()
        self._texto = texto
        medidas = QFontMetricsF(self._fuente).boundingRect(texto)
        m = self.MARGEN
        self._rect = QRectF(
            self._desplazamiento.x(), self._desplazamiento.y(), medidas.width() + 2 * m, medidas.height() + 2 * m
        )
        self.update()

    def boundingRect(self) -> QRectF:
        return self._rect

    def paint(self, painter: QPainter, option, widget=None) -> None:
        if not self._texto:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(FONDO_ROTULO)
        painter.drawRoundedRect(self._rect, 4, 4)
        painter.setPen(TEXTO_ROTULO)
        painter.setFont(self._fuente)
        painter.drawText(self._rect, Qt.AlignmentFlag.AlignCenter, self._texto)


class Manija(QGraphicsEllipseItem):
    """Círculo de `radio` px de pantalla centrado en su posición de la escena."""

    def __init__(self, radio: float = 7.0, color: QColor = ACENTO):
        super().__init__(-radio, -radio, 2 * radio, 2 * radio)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self.setZValue(Z_SUPERPOSICION + 1)
        self.setBrush(QBrush(color))
        pluma = QPen(QColor(255, 255, 255), 1.5)
        pluma.setCosmetic(True)
        self.setPen(pluma)


class Guia(QGraphicsPathItem):
    """Trazo de 1 px de pantalla, continuo o discontinuo."""

    def __init__(self, color: QColor = QColor(255, 255, 255), discontinua: bool = False):
        super().__init__()
        self.setZValue(Z_SUPERPOSICION)
        pluma = QPen(color, 1.0)
        pluma.setCosmetic(True)
        if discontinua:
            pluma.setStyle(Qt.PenStyle.DashLine)
        self.setPen(pluma)

    def set_ruta(self, ruta: QPainterPath) -> None:
        self.setPath(ruta)
