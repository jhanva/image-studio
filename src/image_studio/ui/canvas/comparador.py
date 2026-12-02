"""Comparador antes y después (spec-semitonos 9.7): una línea vertical que se arrastra desde su agarre.

A la izquierda de la línea se ve el original y a la derecha el resultado (`ImageLayer.set_division`).
El agarre tiene prioridad sobre el modo de interacción activo (`arrastrable`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QPainterPath
from PySide6.QtWidgets import QGraphicsItem

from image_studio.ui.canvas.superposicion import Guia, Manija

if TYPE_CHECKING:
    from image_studio.ui.canvas.view import CanvasView


class _Agarre(Manija):
    arrastrable = True

    def __init__(self, comparador: Comparador):
        super().__init__(radio=9.0, color=QColor(240, 240, 240))
        self._comparador = comparador
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setToolTip("Arrastra para comparar el original (izquierda) con el resultado (derecha)")

    def itemChange(self, cambio, valor):
        if cambio == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            # Solo en horizontal y dentro de la imagen.
            return self._comparador._restringir(valor)
        if cambio == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self._comparador._aplicar(self.pos().x())
        return super().itemChange(cambio, valor)


class Comparador:
    def __init__(self, vista: CanvasView):
        self.vista = vista
        self.linea = Guia(discontinua=False)
        self.agarre = _Agarre(self)
        self.activo = False

    def activar(self, activo: bool) -> None:
        self.activo = activo
        escena = self.vista.scene()
        if activo:
            for item in (self.linea, self.agarre):
                if item.scene() is None:
                    escena.addItem(item)
            self.mover_a(self.vista.capa.boundingRect().width() / 2)
        else:
            for item in (self.linea, self.agarre):
                if item.scene() is not None:
                    escena.removeItem(item)
            self.vista.capa.set_division(None)

    def mover_a(self, x: float) -> None:
        self.agarre.setPos(QPointF(x, 0))  # itemChange restringe y aplica

    def _restringir(self, punto: QPointF) -> QPointF:
        caja = self.vista.capa.boundingRect()
        x = min(max(punto.x(), caja.left()), caja.right())
        return QPointF(x, caja.center().y())

    def _aplicar(self, x: float) -> None:
        caja = self.vista.capa.boundingRect()
        self.vista.capa.set_division(x)
        ruta = QPainterPath(QPointF(x, caja.top()))
        ruta.lineTo(QPointF(x, caja.bottom()))
        self.linea.set_ruta(ruta)
