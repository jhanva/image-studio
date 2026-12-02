"""Modo de lienzo del recorte (spec-editar 3.2).

Marco con manijas en esquinas y lados; arrastrar dentro lo mueve y fuera gira la imagen. Mientras
se arrastra se ve la regla de tercios y lo de afuera se oscurece. La vista gira la capa de la imagen
alrededor del centro del marco (una transformación de la escena, barata); los píxeles se calculan
al aplicar.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainterPath
from PySide6.QtWidgets import QGraphicsPathItem

from image_studio.core.edit.crop import straighten_angle
from image_studio.ui.canvas.interaccion import InteraccionLienzo
from image_studio.ui.canvas.superposicion import Z_SUPERPOSICION, Guia, Manija, Rotulo

ANGULO_MAX = 45.0
RADIO_MANIJA_PX = 9.0
OSCURECER = QColor(0, 0, 0, 140)  # 55%

# Manijas: (fx, fy) con 0 = borde izquierdo o superior, 1 = derecho o inferior, 0.5 = centro.
MANIJAS = [(0, 0), (0.5, 0), (1, 0), (1, 0.5), (1, 1), (0.5, 1), (0, 1), (0, 0.5)]


class RecorteInteraccion(InteraccionLienzo):
    cursor = Qt.CursorShape.CrossCursor

    def __init__(self, al_cambiar: Callable[[], None], al_aplicar: Callable[[], None]):
        super().__init__()
        self._al_cambiar = al_cambiar
        self._al_aplicar = al_aplicar
        self.rect = QRectF()
        self.angulo = 0.0
        self.proporcion: float | None = None
        self.enderezando = False
        self.al_terminar_enderezar: Callable[[], None] | None = None
        self._limites = QRectF()
        self._gesto: str | None = None
        self._manija: tuple[float, float] | None = None
        self._inicio_rect = QRectF()
        self._inicio_angulo = 0.0
        self._presion = QPointF()
        self.sombra = QGraphicsPathItem()
        self.sombra.setBrush(QBrush(OSCURECER))
        self.sombra.setPen(Qt.PenStyle.NoPen)
        self.sombra.setZValue(Z_SUPERPOSICION - 2)
        self.marco = Guia(QColor(255, 255, 255))
        self.tercios = Guia(QColor(255, 255, 255, 170))
        self.linea = Guia(QColor(255, 210, 0))
        self.rotulo = Rotulo()
        self.manijas = [Manija(6.0, QColor(255, 255, 255)) for _ in MANIJAS]

    # --- estado ---

    def reiniciar(self, ancho: float, alto: float) -> None:
        """Marco sobre toda la imagen, sin giro."""
        self._limites = QRectF(0, 0, ancho, alto)
        self.angulo = 0.0
        self.rect = QRectF(self._limites)
        if self.proporcion is not None:
            self._ajustar_a_proporcion()
        self._actualizar()

    def set_marco(self, rect: QRectF, angulo: float) -> None:
        self.rect = QRectF(rect).normalized()
        self.angulo = max(-ANGULO_MAX, min(ANGULO_MAX, angulo))
        self._limitar()
        self._actualizar()

    def set_proporcion(self, proporcion: float | None) -> None:
        self.proporcion = proporcion
        if proporcion is not None:
            self._ajustar_a_proporcion()
        self._actualizar()
        self._al_cambiar()

    def _ajustar_a_proporcion(self) -> None:
        c = self.rect.center()
        ancho, alto = self.rect.width(), self.rect.height()
        if ancho / alto > self.proporcion:
            ancho = alto * self.proporcion
        else:
            alto = ancho / self.proporcion
        self.rect = QRectF(c.x() - ancho / 2, c.y() - alto / 2, ancho, alto)
        self._limitar()

    # --- ciclo de vida ---

    def activar(self, vista) -> None:
        super().activar(vista)
        escena = vista.scene()
        for item in self._items():
            if item.scene() is None:
                escena.addItem(item)
        self.tercios.hide()
        self.linea.hide()
        self.rotulo.hide()
        self._actualizar()

    def desactivar(self) -> None:
        if self.vista is not None:
            self.vista.capa.setRotation(0.0)
            for item in self._items():
                if item.scene() is not None:
                    item.scene().removeItem(item)
        super().desactivar()

    def _items(self) -> list:
        return [self.sombra, self.marco, self.tercios, self.linea, self.rotulo, *self.manijas]

    # --- eventos ---

    def presionar(self, punto: QPointF, evento) -> bool:
        if evento.button() != Qt.MouseButton.LeftButton:
            return False
        self._presion = QPointF(punto)
        self._inicio_rect = QRectF(self.rect)
        self._inicio_angulo = self.angulo
        if self.enderezando:
            self._gesto = "enderezar"
            self.linea.set_ruta(QPainterPath(punto))
            self.linea.show()
            return True
        self._manija = self._manija_en(punto)
        if self._manija is not None:
            self._gesto = "escalar"
        elif self.rect.contains(punto):
            self._gesto = "mover"
        else:
            self._gesto = "rotar"
        self.tercios.show()
        return True

    def mover(self, punto: QPointF, evento) -> None:
        mods = evento.modifiers()
        if self._gesto == "enderezar":
            ruta = QPainterPath(self._presion)
            ruta.lineTo(punto)
            self.linea.set_ruta(ruta)
            return
        if self._gesto == "mover":
            self.rect = self._inicio_rect.translated(punto - self._presion)
            self._limitar(mover=True)
        elif self._gesto == "rotar":
            c = self.rect.center()
            a0 = math.atan2(self._presion.y() - c.y(), self._presion.x() - c.x())
            a1 = math.atan2(punto.y() - c.y(), punto.x() - c.x())
            angulo = self._inicio_angulo + math.degrees(a1 - a0)
            if mods & Qt.KeyboardModifier.ShiftModifier:
                angulo = round(angulo / 15.0) * 15.0
            self.angulo = max(-ANGULO_MAX, min(ANGULO_MAX, angulo))
        elif self._gesto == "escalar":
            self._escalar(punto, bool(mods & Qt.KeyboardModifier.ShiftModifier), bool(mods & Qt.KeyboardModifier.AltModifier))
        if self._gesto in ("mover", "escalar"):
            self._a_pixeles()
        self._actualizar()
        self._al_cambiar()

    def soltar(self, punto: QPointF, evento) -> None:
        if self._gesto == "enderezar":
            self.linea.hide()
            d = punto - self._presion
            if math.hypot(d.x(), d.y()) * self.vista.escala >= 10:
                nuevo = self.angulo + straighten_angle((self._presion.x(), self._presion.y()), (punto.x(), punto.y()))
                self.angulo = max(-ANGULO_MAX, min(ANGULO_MAX, nuevo))
            self.enderezando = False
            if self.al_terminar_enderezar is not None:
                self.al_terminar_enderezar()
            self._actualizar()
            self._al_cambiar()
        self._gesto = None
        self.tercios.hide()
        self.rotulo.hide()

    def cancelar(self) -> None:
        self.rect = QRectF(self._inicio_rect)
        self.angulo = self._inicio_angulo
        self._gesto = None
        self.tercios.hide()
        self.linea.hide()
        self.rotulo.hide()
        self._actualizar()
        self._al_cambiar()

    def doble_clic(self, punto: QPointF, evento) -> bool:
        if self.rect.contains(punto):
            self._al_aplicar()
            return True
        return False

    def tecla(self, evento) -> bool:
        if evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._al_aplicar()
            return True
        return False

    def sobrevolar(self, punto: QPointF, evento) -> None:
        if self.vista is None:
            return
        if self.enderezando:
            forma = Qt.CursorShape.CrossCursor
        elif self._manija_en(punto) is not None:
            forma = Qt.CursorShape.SizeAllCursor
        elif self.rect.contains(punto):
            forma = Qt.CursorShape.OpenHandCursor
        else:
            forma = Qt.CursorShape.PointingHandCursor  # girar
        self.vista.viewport().setCursor(forma)

    # --- geometría ---

    def posicion_manija(self, indice: int) -> QPointF:
        fx, fy = MANIJAS[indice]
        r = self.rect
        return QPointF(r.left() + fx * r.width(), r.top() + fy * r.height())

    def _manija_en(self, punto: QPointF) -> tuple[float, float] | None:
        radio = RADIO_MANIJA_PX / max(self.vista.escala, 1e-6)
        for i, f in enumerate(MANIJAS):
            d = self.posicion_manija(i) - punto
            if math.hypot(d.x(), d.y()) <= radio:
                return f
        return None

    def _escalar(self, punto: QPointF, shift: bool, alt: bool) -> None:
        fx, fy = self._manija
        r = QRectF(self._inicio_rect)
        d = punto - self._presion
        izq, arr, der, aba = r.left(), r.top(), r.right(), r.bottom()
        if fx == 0:
            izq += d.x()
        elif fx == 1:
            der += d.x()
        if fy == 0:
            arr += d.y()
        elif fy == 1:
            aba += d.y()
        if alt:  # desde el centro: el lado opuesto se mueve al revés
            c = r.center()
            if fx != 0.5:
                izq, der = (izq, 2 * c.x() - izq) if fx == 0 else (2 * c.x() - der, der)
            if fy != 0.5:
                arr, aba = (arr, 2 * c.y() - arr) if fy == 0 else (2 * c.y() - aba, aba)
        nuevo = QRectF(QPointF(izq, arr), QPointF(der, aba)).normalized()
        proporcion = self.proporcion or (r.width() / r.height() if shift else None)
        if proporcion is not None:
            nuevo = _con_proporcion(nuevo, proporcion, (fx, fy), r)
        if nuevo.width() >= 1 and nuevo.height() >= 1:
            self.rect = nuevo
            self._limitar()

    def _a_pixeles(self) -> None:
        """Bordes del marco en píxeles enteros: el recorte sin giro es exacto."""
        r = self.rect
        izq, arr = round(r.left()), round(r.top())
        der, aba = max(izq + 1, round(r.right())), max(arr + 1, round(r.bottom()))
        self.rect = QRectF(izq, arr, der - izq, aba - arr)

    def _limitar(self, mover: bool = False) -> None:
        """Mantiene el marco dentro de la imagen."""
        if self._limites.isEmpty():
            return
        r, lim = QRectF(self.rect), self._limites
        if mover:
            dx = max(lim.left() - r.left(), min(0.0, lim.right() - r.right()))
            dy = max(lim.top() - r.top(), min(0.0, lim.bottom() - r.bottom()))
            self.rect = r.translated(dx, dy)
            return
        self.rect = r.intersected(lim) if r.intersects(lim) else QRectF(lim)

    def _actualizar(self) -> None:
        if self.vista is None:
            return
        r = self.rect
        c = r.center()
        capa = self.vista.capa
        capa.setTransformOriginPoint(c)
        capa.setRotation(self.angulo)
        exterior = QPainterPath()
        margen = max(self._limites.width(), self._limites.height())  # cubre la imagen girada
        exterior.addRect(self._limites.adjusted(-margen, -margen, margen, margen))
        exterior.addRect(r)
        exterior.setFillRule(Qt.FillRule.OddEvenFill)
        self.sombra.setPath(exterior)
        marco = QPainterPath()
        marco.addRect(r)
        self.marco.set_ruta(marco)
        tercios = QPainterPath()
        for i in (1, 2):
            x = r.left() + r.width() * i / 3
            y = r.top() + r.height() * i / 3
            tercios.moveTo(x, r.top())
            tercios.lineTo(x, r.bottom())
            tercios.moveTo(r.left(), y)
            tercios.lineTo(r.right(), y)
        self.tercios.set_ruta(tercios)
        for i, manija in enumerate(self.manijas):
            manija.setPos(self.posicion_manija(i))
        if self._gesto in ("mover", "escalar", "rotar"):
            self.rotulo.set_texto(f"{r.width():.0f} x {r.height():.0f} px · {self.angulo:.1f}°")
            self.rotulo.setPos(r.bottomRight())
            self.rotulo.show()


def _con_proporcion(r: QRectF, proporcion: float, manija: tuple[float, float], original: QRectF) -> QRectF:
    """Ajusta r a la proporción, anclado en el lado o la esquina opuesta a la manija."""
    fx, fy = manija
    ancho, alto = r.width(), r.height()
    if fx == 0.5:  # lado superior o inferior: manda el alto
        ancho = alto * proporcion
    elif fy == 0.5:  # lado izquierdo o derecho: manda el ancho
        alto = ancho / proporcion
    elif ancho / alto > proporcion:
        ancho = alto * proporcion
    else:
        alto = ancho / proporcion
    if fx == 0:
        izq = r.right() - ancho
    elif fx == 1:
        izq = r.left()
    else:
        izq = original.center().x() - ancho / 2
    if fy == 0:
        arr = r.bottom() - alto
    elif fy == 1:
        arr = r.top()
    else:
        arr = original.center().y() - alto / 2
    return QRectF(izq, arr, ancho, alto)
