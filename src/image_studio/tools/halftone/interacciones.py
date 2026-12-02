"""Interacciones de Semitonos sobre el lienzo (spec-semitonos 9.4 a 9.9).

Cada interacción recibe la herramienta (`HalftoneTool`) y cambia los ajustes a través de
`fijar_ajustes`, así que las barras del panel siguen a la interacción y el cálculo en vivo recibe
cada cambio. Los gestos avisan a `_vivo` para que no se calcule la imagen completa mientras duran.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPixmapItem
from shiboken6 import isValid

from image_studio.core.halftone.cleanup import similar
from image_studio.core.halftone.screen import screen_for
from image_studio.core.halftone.settings import DPI_IMPRESION, HalftoneSettings, Pattern
from image_studio.ui.calculo_en_vivo import CalculoEnVivo
from image_studio.ui.canvas.interaccion import InteraccionLienzo
from image_studio.ui.canvas.superposicion import Z_SUPERPOSICION, Guia, Manija, Rotulo
from image_studio.workers.tasks import ejecutar

if TYPE_CHECKING:
    from image_studio.tools.halftone.panel import HalftoneTool

# Control de trama: el LPI sigue la distancia de la manija al centro, en escala logarítmica.
RADIO_MIN_PX, RADIO_MAX_PX = 40.0, 240.0
LPI_MIN, LPI_MAX = 10.0, 85.0
PASO_ANGULO = 7.5


def lpi_a_radio(lpi: float) -> float:
    """Distancia en px de pantalla de la manija al centro para ese LPI."""
    t = math.log(lpi / LPI_MIN) / math.log(LPI_MAX / LPI_MIN)
    return RADIO_MIN_PX + (RADIO_MAX_PX - RADIO_MIN_PX) * min(max(t, 0.0), 1.0)


def radio_a_lpi(radio_px: float) -> float:
    t = (min(max(radio_px, RADIO_MIN_PX), RADIO_MAX_PX) - RADIO_MIN_PX) / (RADIO_MAX_PX - RADIO_MIN_PX)
    return LPI_MIN * (LPI_MAX / LPI_MIN) ** t


class _InteraccionConAjustes(InteraccionLienzo):
    """Base de las interacciones que cambian ajustes: guarda el estado inicial para Esc."""

    def __init__(self, herramienta: HalftoneTool):
        super().__init__()
        self.h = herramienta
        self._inicio: HalftoneSettings | None = None
        self.rotulo = Rotulo()

    def _empezar(self) -> None:
        if self._inicio is not None:
            # Un gesto que no llegó a soltarse (por ejemplo, el ratón se soltó fuera): se cierra.
            self.h._vivo.terminar_gesto()
        self._inicio = self.h.ajustes_actuales()
        self.h._vivo.iniciar_gesto()

    def _terminar(self) -> None:
        self._quitar_superposicion()
        self._inicio = None
        self.h._vivo.terminar_gesto()

    def soltar(self, punto: QPointF, evento) -> None:
        self._terminar()

    def cancelar(self) -> None:
        inicio = self._inicio
        self._terminar()
        if inicio is not None:
            self.h.cargar_ajustes(inicio)

    def desactivar(self) -> None:
        self._quitar_superposicion()
        super().desactivar()

    def _agregar(self, *items) -> None:
        escena = self.vista.scene()
        for item in items:
            if item.scene() is None:
                escena.addItem(item)

    def _quitar_superposicion(self) -> None:
        for item in self._superposicion():
            if item.scene() is not None:
                item.scene().removeItem(item)

    def _superposicion(self) -> list:
        return [self.rotulo]


class TramaInteraccion(_InteraccionConAjustes):
    """Control de trama (9.4): girar la manija cambia el ángulo; alejarla, el LPI."""

    cursor = Qt.CursorShape.CrossCursor

    def __init__(self, herramienta: HalftoneTool):
        super().__init__(herramienta)
        self.circulo = Guia(discontinua=True)
        self.radio = Guia()
        self.celdas = Guia()
        self.manija = Manija()
        self._centro = QPointF()
        self._manija_inicial = QPointF()
        self._presion = QPointF()

    def _superposicion(self) -> list:
        return [self.rotulo, self.circulo, self.radio, self.celdas, self.manija]

    def presionar(self, punto: QPointF, evento) -> bool:
        if evento.button() != Qt.MouseButton.LeftButton:
            return False
        ajustes = self.h.ajustes_actuales()
        if ajustes.patron is Pattern.ESTOCASTICO:
            self.h.informar("El patrón estocástico no tiene trama: elige otro patrón para usar este control")
            return False
        self._empezar()
        escala = self.vista.escala
        r = lpi_a_radio(ajustes.lpi) / escala
        a = math.radians(ajustes.angulo)
        self._centro = QPointF(punto)
        self._presion = QPointF(punto)
        self._manija_inicial = punto + QPointF(r * math.cos(a), r * math.sin(a))
        self._agregar(*self._superposicion())
        self._dibujar(self._manija_inicial, ajustes)
        return True

    def mover(self, punto: QPointF, evento) -> None:
        manija = self._manija_inicial + (punto - self._presion)
        d = manija - self._centro
        angulo = math.degrees(math.atan2(d.y(), d.x())) % 180.0
        lpi = radio_a_lpi(math.hypot(d.x(), d.y()) * self.vista.escala)
        if evento.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            angulo = (round(angulo / PASO_ANGULO) * PASO_ANGULO) % 180.0
            lpi = float(round(lpi))
        self.h.fijar_ajustes(angulo=round(angulo, 1), lpi=round(lpi, 1))
        self._dibujar(manija, self.h.ajustes_actuales())

    def doble_clic(self, punto: QPointF, evento) -> bool:
        preset = self.h.preset_activo()
        if preset is None:
            return False
        self.h.fijar_ajustes(lpi=preset.lpi, angulo=preset.angulo)
        return True

    def _dibujar(self, manija: QPointF, ajustes: HalftoneSettings) -> None:
        c = self._centro
        d = manija - c
        radio = math.hypot(d.x(), d.y())
        circulo = QPainterPath()
        circulo.addEllipse(c, radio, radio)
        self.circulo.set_ruta(circulo)
        linea = QPainterPath(c)
        linea.lineTo(manija)
        self.radio.set_ruta(linea)
        self.celdas.set_ruta(_celdas(c, ajustes))
        self.manija.setPos(manija)
        texto = f"{ajustes.lpi:.0f} LPI · {ajustes.angulo:.1f}°"
        if ajustes.ajustar_rejilla:
            efectiva = screen_for(ajustes)
            texto += f", efectivo {efectiva.lpi:.1f} · {efectiva.angulo:.1f}°"
        self.rotulo.set_texto(texto)
        self.rotulo.setPos(manija)


def _celdas(centro: QPointF, ajustes: HalftoneSettings, n: int = 3) -> QPainterPath:
    """Rejilla de n x n celdas de la trama, centrada y girada, en px de impresión."""
    lado = DPI_IMPRESION / ajustes.lpi
    a = math.radians(ajustes.angulo)
    u = QPointF(math.cos(a), math.sin(a)) * lado
    v = QPointF(-math.sin(a), math.cos(a)) * lado
    origen = centro - (u + v) * (n / 2)
    ruta = QPainterPath()
    for i in range(n + 1):
        ruta.moveTo(origen + v * i)
        ruta.lineTo(origen + v * i + u * n)
        ruta.moveTo(origen + u * i)
        ruta.lineTo(origen + u * i + v * n)
    return ruta


class TonoInteraccion(_InteraccionConAjustes):
    """Ajuste directo de tono (9.5): horizontal alcance, vertical peso; con Alt, brillo y contraste."""

    cursor = Qt.CursorShape.SizeAllCursor
    PX_HORIZONTAL = 4.0  # px de pantalla por punto
    PX_VERTICAL = 3.0
    FINO = 0.25

    def __init__(self, herramienta: HalftoneTool):
        super().__init__(herramienta)
        self._presion = QPointF()

    def presionar(self, punto: QPointF, evento) -> bool:
        if evento.button() != Qt.MouseButton.LeftButton:
            return False
        self._empezar()
        self._presion = QPointF(punto)
        self._agregar(self.rotulo)
        self.mover(punto, evento)
        return True

    def mover(self, punto: QPointF, evento) -> None:
        inicio = self._inicio
        d = (punto - self._presion) * self.vista.escala
        factor = self.FINO if evento.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1.0
        dx = d.x() / self.PX_HORIZONTAL * factor
        dy = -d.y() / self.PX_VERTICAL * factor  # hacia arriba, más tinta
        if evento.modifiers() & Qt.KeyboardModifier.AltModifier:
            brillo = _limitar(round(inicio.brillo + dx), -100, 100)
            contraste = _limitar(round(inicio.contraste + dy), -100, 100)
            self.h.fijar_ajustes(brillo=brillo, contraste=contraste)
            texto = f"Brillo {brillo:+.0f} · Contraste {contraste:+.0f}"
        else:
            alcance = _limitar(round(inicio.alcance + dx), 1, 100)
            peso = _limitar(round(inicio.peso + dy), -100, 100)
            self.h.fijar_ajustes(alcance=alcance, peso=peso)
            texto = f"Alcance {alcance:.0f}% · Peso {peso:+.0f}"
        self.rotulo.set_texto(texto)
        self.rotulo.setPos(punto)


def _limitar(valor: float, minimo: float, maximo: float) -> float:
    return float(min(max(valor, minimo), maximo))


class Lupa:
    """Lupa al 100% (9.6): sigue al cursor cuando el zoom es menor que 100% y muestra los puntos reales."""

    LADO = 256  # px de pantalla = px de impresión
    DESPLAZAMIENTO = QPointF(24, 24)

    def __init__(self, herramienta: HalftoneTool):
        self.h = herramienta
        self.activa = False
        self.ultimo: tuple[tuple[int, int, int, int], np.ndarray] | None = None
        self._punto: QPointF | None = None
        self.item = QGraphicsPixmapItem()
        self.item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self.item.setZValue(Z_SUPERPOSICION + 2)
        self.item.setOffset(self.DESPLAZAMIENTO)
        self.item.hide()
        self._vivo = CalculoEnVivo(self._lanzar, None, parent=herramienta)

    def activar(self, activa: bool) -> None:
        self.activa = activa
        escena = self.h.lienzo.scene()
        if activa and self.item.scene() is None:
            escena.addItem(self.item)
        elif not activa:
            self._vivo.detener()
            if self.item.scene() is not None:
                escena.removeItem(self.item)
            self.item.hide()
            self.ultimo = None

    def cursor(self, punto: QPointF) -> None:
        if not self.activa or self.h.sesion is None:
            return
        if self.h.lienzo.escala >= 1.0:
            self.item.hide()  # con zoom de 100% o más la vista ya muestra los puntos reales
            return
        self._punto = QPointF(punto)
        self.item.setPos(punto)
        self._vivo.cambio()

    def _lanzar(self) -> None:
        sesion, punto = self.h.sesion, self._punto
        if sesion is None or punto is None:
            self._vivo.terminado()
            return
        x, y, m = int(punto.x()), int(punto.y()), self.LADO // 2
        rect = (x - m, y - m, x + m, y + m)
        generacion = sesion.generacion
        ejecutar(
            lambda: sesion.render(rect, generacion),
            al_terminar=lambda r: self._listo(sesion, r),
            al_fallar=lambda _m: self._vivo.terminado(),
        )

    def _listo(self, sesion, resultado) -> None:
        if not isValid(self.h.lienzo):
            return
        if resultado is not None and sesion is self.h.sesion and self.activa:
            rect, rgba = resultado
            self.ultimo = (rect, rgba)
            self.item.setPixmap(self._pixmap(rgba))
            self.item.show()
        self._vivo.terminado()

    def _pixmap(self, rgba: np.ndarray) -> QPixmap:
        """La salida sobre el color de la camiseta de la vista, con borde."""
        fondo = np.array(self.h.color_camiseta_vista(), np.float32)
        a = rgba[..., 3:4].astype(np.float32) / 255.0
        rgb = np.ascontiguousarray((rgba[..., :3] * a + fondo * (1.0 - a)).astype(np.uint8))
        alto, ancho = rgb.shape[:2]
        imagen = QImage(rgb.data, ancho, alto, ancho * 3, QImage.Format.Format_RGB888).copy()
        pintor = QPainter(imagen)
        pintor.setPen(QColor(255, 255, 255))
        pintor.drawRect(0, 0, ancho - 1, alto - 1)
        pintor.end()
        return QPixmap.fromImage(imagen)


class ToleranciaInteraccion(_InteraccionConAjustes):
    """Cuentagotas de colores a borrar (9.9): un clic toma el color; arrastrar fija además la tolerancia.

    Mientras se arrastra, un resaltado marca en la zona visible los píxeles que se borrarían.
    """

    cursor = Qt.CursorShape.CrossCursor
    PX_POR_PUNTO = 3.0
    MINIMO_ARRASTRE_PX = 3.0
    COLOR_RESALTADO = (255, 0, 170, 140)

    def __init__(self, herramienta: HalftoneTool):
        super().__init__(herramienta)
        self.resaltado = QGraphicsPixmapItem()
        self.resaltado.setZValue(Z_SUPERPOSICION - 1)
        self.ultimo_resaltado: tuple[tuple[int, int, int, int], np.ndarray] | None = None
        self._presion = QPointF()
        self._color: tuple[int, int, int] | None = None
        self._tolerancia: float | None = None

    def _superposicion(self) -> list:
        return [self.rotulo, self.resaltado]

    def presionar(self, punto: QPointF, evento) -> bool:
        sesion = self.h.sesion
        if evento.button() != Qt.MouseButton.LeftButton or sesion is None:
            return False
        alto, ancho = sesion.forma
        x, y = min(max(int(punto.x()), 0), ancho - 1), min(max(int(punto.y()), 0), alto - 1)
        self._empezar()
        self._color = tuple(int(c) for c in sesion.rgb[y, x])
        self._presion = QPointF(punto)
        self._tolerancia = None
        self.ultimo_resaltado = None
        return True

    def mover(self, punto: QPointF, evento) -> None:
        d = (punto - self._presion) * self.vista.escala
        distancia = math.hypot(d.x(), d.y())
        if distancia < self.MINIMO_ARRASTRE_PX and self._tolerancia is None:
            return
        self._tolerancia = _limitar(round(distancia / self.PX_POR_PUNTO), 0, 50)
        self._resaltar()
        self._agregar(self.rotulo)
        self.rotulo.set_texto(f"Tolerancia {self._tolerancia:.0f}%")
        self.rotulo.setPos(punto)

    def soltar(self, punto: QPointF, evento) -> None:
        color, tolerancia = self._color, self._tolerancia
        self._terminar()
        self.h.terminar_cuentagotas()
        if color is None:
            return
        actuales = self.h.ajustes_actuales()
        colores = actuales.colores_borrar + (color,)
        if tolerancia is None:
            self.h.fijar_ajustes(colores_borrar=colores)  # clic: como el cuentagotas de siempre
        else:
            self.h.fijar_ajustes(colores_borrar=colores, tolerancia=tolerancia)

    def cancelar(self) -> None:
        self._color = None
        self._terminar()
        self.h.terminar_cuentagotas()

    def _resaltar(self) -> None:
        sesion = self.h.sesion
        alto, ancho = sesion.forma
        rect = self.h.rect_visible() or (0, 0, ancho, alto)
        x0, y0, x1, y1 = rect
        mascara = similar(sesion.rgb[y0:y1, x0:x1], self._color, self._tolerancia * 255.0 / 100.0)
        mascara &= sesion.alpha[y0:y1, x0:x1] > 0
        self.ultimo_resaltado = (rect, mascara)
        capa = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
        capa[mascara] = self.COLOR_RESALTADO
        imagen = QImage(capa.data, x1 - x0, y1 - y0, (x1 - x0) * 4, QImage.Format.Format_RGBA8888).copy()
        self.resaltado.setPixmap(QPixmap.fromImage(imagen))
        self.resaltado.setPos(QPointF(x0, y0))
        self._agregar(self.resaltado)
