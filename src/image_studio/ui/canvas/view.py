"""Lienzo: tablero de transparencia, zoom, desplazamiento y modos de interacción (pincel y otros)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsPathItem, QGraphicsScene, QGraphicsView

from image_studio.core.brush import Rect
from image_studio.ui.canvas.interaccion import InteraccionLienzo, PincelInteraccion
from image_studio.ui.canvas.layer import ImageLayer

FONDO_VISTA = QColor(21, 22, 25)


def _patron_ajedrez(lado: int = 8) -> QBrush:
    imagen = QImage(2 * lado, 2 * lado, QImage.Format.Format_RGB32)
    imagen.fill(QColor(204, 204, 204))
    pintor = QPainter(imagen)
    pintor.fillRect(0, 0, lado, lado, QColor(153, 153, 153))
    pintor.fillRect(lado, lado, lado, lado, QColor(153, 153, 153))
    pintor.end()
    return QBrush(imagen)


class CanvasView(QGraphicsView):
    trazo_inicio = Signal(QPointF)
    trazo_mueve = Signal(QPointF)
    trazo_fin = Signal()
    sobrevuelo = Signal(QPointF)  # cada movimiento del ratón sobre la imagen, en coordenadas de la escena
    ESCALA_MIN = 0.02
    ESCALA_MAX = 32.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.capa = ImageLayer()
        self.scene().addItem(self.capa)
        self._cursor = QGraphicsEllipseItem()
        pluma = QPen(QColor(255, 255, 255))
        pluma.setCosmetic(True)
        self._cursor.setPen(pluma)
        self._cursor.setZValue(10)
        self._cursor.hide()
        self.scene().addItem(self._cursor)
        self.ruta_refinar = QPainterPath()
        self._vista_refinar = QGraphicsPathItem()
        self._vista_refinar.setZValue(5)
        self.scene().addItem(self._vista_refinar)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        # El tablero está fijo a la pantalla, así que hay que repintar todo al desplazar.
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._radio = 30.0
        self._pincel = PincelInteraccion()
        self._modo: InteraccionLienzo | None = None
        self._en_gesto = False
        self._arrastrando_item = False
        self._espacio = False
        self._paneo: QPointF | None = None
        self._ajedrez = _patron_ajedrez()
        self._fondo: QColor | None = None
        # La vista sigue ajustada a la ventana hasta que la persona cambia el zoom (spec 10.7).
        self.ajustada = False

    @property
    def interaccion(self) -> InteraccionLienzo | None:
        return self._modo

    def set_interaccion(self, modo: InteraccionLienzo | None) -> None:
        """Activa un modo (None: solo mover y hacer zoom). Cancela el gesto del modo anterior."""
        if modo is self._modo:
            return
        if self._modo is not None:
            if self._en_gesto:
                self._modo.cancelar()
            self._modo.desactivar()
        self._en_gesto = False
        self._modo = modo
        if modo is not None:
            modo.activar(self)
        self._actualizar_cursor()
        self._cursor.setVisible(self._muestra_pincel())

    @property
    def pincel(self) -> PincelInteraccion:
        """El modo pincel del lienzo (emite trazo_inicio, trazo_mueve y trazo_fin)."""
        return self._pincel

    @property
    def pintura_habilitada(self) -> bool:
        """Atajo del modo pincel, como antes de existir los modos."""
        return self._modo is self._pincel

    @pintura_habilitada.setter
    def pintura_habilitada(self, valor: bool) -> None:
        if valor:
            self.set_interaccion(self._pincel)
        elif self._modo is self._pincel:
            self.set_interaccion(None)

    @property
    def escala(self) -> float:
        return self.transform().m11()

    def set_images(self, despues: QImage, antes: QImage) -> None:
        self.capa.set_images(despues, antes)
        self.scene().setSceneRect(self.capa.boundingRect())
        self.ajustar()

    def vaciar(self) -> None:
        """Deja el lienzo sin imagen y suelta las QImage (y los arreglos que las respaldan)."""
        self.capa.set_images(None, None)
        self.scene().setSceneRect(QRectF())

    def ajustar(self) -> None:
        self.ajustada = True
        if not self.capa.boundingRect().isEmpty():
            self.fitInView(self.capa, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        if self.ajustada:
            self.ajustar()

    def zoom_real(self) -> None:
        self.ajustada = False
        self.resetTransform()

    def zoom(self, factor: float) -> None:
        self.ajustada = False
        objetivo = min(max(self.escala * factor, self.ESCALA_MIN), self.ESCALA_MAX)
        relativo = objetivo / self.escala
        self.scale(relativo, relativo)

    def rect_visible(self, forma: tuple[int, int], fraccion: float = 0.6) -> Rect | None:
        """Rectángulo visible de una imagen (alto, ancho), o None si se ve casi toda.

        Con la imagen casi entera a la vista (más de `fraccion` de su área), calcular un parcial
        no ahorra nada: las herramientas calculan la imagen completa.
        """
        alto, ancho = forma
        zona = self.mapToScene(self.viewport().rect()).boundingRect()
        x0, y0 = max(0, int(zona.left()) - 1), max(0, int(zona.top()) - 1)
        x1, y1 = min(ancho, int(zona.right()) + 2), min(alto, int(zona.bottom()) + 2)
        if x0 >= x1 or y0 >= y1 or (x1 - x0) * (y1 - y0) >= ancho * alto * fraccion:
            return None
        return x0, y0, x1, y1

    def actualizar(self, rect: Rect) -> None:
        x0, y0, x1, y1 = rect
        self.capa.update(QRectF(x0, y0, x1 - x0, y1 - y0))

    @property
    def fondo(self) -> QColor | None:
        """Color detrás de la imagen; None es el tablero."""
        return None if self._fondo is None else QColor(self._fondo)

    def set_fondo(self, color: QColor | None) -> None:
        """Color sólido detrás de la imagen (vista sobre camiseta); None vuelve al tablero."""
        self._fondo = QColor(color) if color is not None else None
        self.viewport().update()

    def set_brush_radius(self, radio: float) -> None:
        self._radio = radio
        self._mover_cursor(self._cursor.rect().center())

    def iniciar_vista_refinar(self, radio: float, punto: QPointF) -> None:
        pluma = QPen(QColor(255, 0, 170, 110), 2 * radio)
        pluma.setCapStyle(Qt.PenCapStyle.RoundCap)
        pluma.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        self._vista_refinar.setPen(pluma)
        self.ruta_refinar = QPainterPath(punto)
        self.ruta_refinar.lineTo(punto)
        self._vista_refinar.setPath(self.ruta_refinar)

    def agregar_punto_refinar(self, punto: QPointF) -> None:
        self.ruta_refinar.lineTo(punto)
        self._vista_refinar.setPath(self.ruta_refinar)

    def limpiar_vista_refinar(self) -> None:
        self.ruta_refinar = QPainterPath()
        self._vista_refinar.setPath(self.ruta_refinar)

    def wheelEvent(self, evento) -> None:
        pasos = evento.angleDelta().y() / 120
        if pasos:
            self.zoom(1.25**pasos)

    def _punto(self, evento) -> QPointF:
        return self.mapToScene(evento.position().toPoint())

    def _hay_imagen(self) -> bool:
        return not self.capa.boundingRect().isEmpty()

    def mousePressEvent(self, evento) -> None:
        izquierdo = evento.button() == Qt.MouseButton.LeftButton
        if evento.button() == Qt.MouseButton.MiddleButton or (izquierdo and self._espacio):
            self._paneo = evento.position()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        item = self.itemAt(evento.position().toPoint())
        if izquierdo and getattr(item, "arrastrable", False):
            # Los elementos arrastrables (el agarre del comparador) tienen prioridad sobre el modo.
            self._arrastrando_item = True
            super().mousePressEvent(evento)
            return
        if self._modo is not None and self._hay_imagen() and self._modo.presionar(self._punto(evento), evento):
            self._en_gesto = True
            return
        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento) -> None:
        punto = self._punto(evento)
        self._mover_cursor(punto)
        if self._hay_imagen():
            self.sobrevuelo.emit(punto)
        if self._paneo is not None:
            delta = evento.position() - self._paneo
            self._paneo = evento.position()
            barra_h, barra_v = self.horizontalScrollBar(), self.verticalScrollBar()
            barra_h.setValue(barra_h.value() - int(delta.x()))
            barra_v.setValue(barra_v.value() - int(delta.y()))
            return
        if self._arrastrando_item:
            super().mouseMoveEvent(evento)
            return
        if self._en_gesto:
            self._modo.mover(punto, evento)
            return
        if self._modo is not None and self._hay_imagen():
            self._modo.sobrevolar(punto, evento)
        super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento) -> None:
        if self._paneo is not None and evento.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton):
            self._paneo = None
            self._actualizar_cursor()
            return
        if self._arrastrando_item and evento.button() == Qt.MouseButton.LeftButton:
            self._arrastrando_item = False
            super().mouseReleaseEvent(evento)
            return
        if self._en_gesto and evento.button() == Qt.MouseButton.LeftButton:
            self._en_gesto = False
            self._modo.soltar(self._punto(evento), evento)
            return
        super().mouseReleaseEvent(evento)

    def mouseDoubleClickEvent(self, evento) -> None:
        if self._modo is not None and self._hay_imagen() and self._modo.doble_clic(self._punto(evento), evento):
            return
        super().mouseDoubleClickEvent(evento)

    def cancelar_gesto(self) -> bool:
        """Cancela el gesto en curso del modo (Esc); False si no había ninguno."""
        if not self._en_gesto:
            return False
        self._en_gesto = False
        self._modo.cancelar()
        return True

    def keyPressEvent(self, evento) -> None:
        if evento.key() == Qt.Key.Key_Escape and self.cancelar_gesto():
            return
        if evento.key() == Qt.Key.Key_Space and not evento.isAutoRepeat():
            self._espacio = True
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            return
        if self._modo is not None and self._modo.tecla(evento):
            return
        super().keyPressEvent(evento)

    def keyReleaseEvent(self, evento) -> None:
        if evento.key() == Qt.Key.Key_Space and not evento.isAutoRepeat():
            self._espacio = False
            self._actualizar_cursor()
            return
        super().keyReleaseEvent(evento)

    def _muestra_pincel(self) -> bool:
        return self._modo is not None and self._modo.muestra_pincel

    def _actualizar_cursor(self) -> None:
        forma = self._modo.cursor if self._modo is not None else Qt.CursorShape.ArrowCursor
        self.viewport().setCursor(forma)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        painter.save()
        painter.resetTransform()
        painter.fillRect(self.viewport().rect(), FONDO_VISTA)
        if not self.capa.boundingRect().isEmpty():
            zona = self.mapFromScene(self.capa.boundingRect()).boundingRect()
            painter.fillRect(zona, self._fondo if self._fondo is not None else self._ajedrez)
        painter.restore()

    def _mover_cursor(self, centro: QPointF) -> None:
        r = self._radio
        self._cursor.setRect(centro.x() - r, centro.y() - r, 2 * r, 2 * r)
        self._cursor.setVisible(self._muestra_pincel())
