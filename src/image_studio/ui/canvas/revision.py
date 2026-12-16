"""Revisiones para DTF sobre el lienzo: halo y líneas o huecos finos (spec 12.4 y 12.5).

Solo cambian la vista: una capa resalta los píxeles encontrados y la barra de estado dice qué
hay. La herramienta da los datos con `fuente_halo` y `fuente_finos` y llama a `refrescar`
cuando su imagen cambia. Desde PIXELES_EN_HILO la revisión corre en otro hilo (al tamaño de
impresión puede tardar segundos) y solo se muestra la del último pedido.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from shiboken6 import isValid
from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QColor, QImage, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QFormLayout,
    QGraphicsItem,
    QMenu,
    QWidget,
    QWidgetAction,
)

from image_studio.core.revision_dtf import mascara_semitransparente, revisar_finos
from image_studio.pipeline.preferencias import MINIMO_FINO_RANGO, Preferencias
from image_studio.ui.canvas.layer import ImageLayer
from image_studio.ui.tema import AVISO, HUECO_FINO, TRAZO_FINO, icono
from image_studio.workers.tasks import ejecutar

Z_REVISION = 4  # sobre la imagen, bajo el cursor del pincel y los rótulos
FONDO_HALO = QColor(12, 12, 14)

PIXELES_EN_HILO = 4_000_000

# Datos de la imagen revisada: alfa (None si es opaca), forma (alto, ancho) y, para finos, DPI.
# El alfa puede ser una función que lo calcula: se llama donde corre la revisión (otro hilo si la
# imagen es grande), así que dibujar a tamaño de impresión no congela la ventana.
FuenteHalo = Callable[[], "tuple[np.ndarray | None, tuple[int, int]] | None"]
FuenteFinos = Callable[[], "tuple[np.ndarray | Callable | None, tuple[int, int], float] | None"]


class CapaRevision(QGraphicsItem):
    """Dibuja una imagen de resaltado estirada sobre la capa de la imagen, sin suavizar."""

    def __init__(self, capa: ImageLayer):
        super().__init__()
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemUsesExtendedStyleOption, True)
        self.setZValue(Z_REVISION)
        self._capa = capa
        self._imagen: QImage | None = None

    @property
    def imagen(self) -> QImage | None:
        return self._imagen

    def set_imagen(self, imagen: QImage | None) -> None:
        self.prepareGeometryChange()
        self._imagen = imagen
        self.update()

    def boundingRect(self) -> QRectF:
        return QRectF() if self._imagen is None else self._capa.boundingRect()

    def paint(self, painter: QPainter, option, widget=None) -> None:
        if self._imagen is None:
            return
        caja = self.boundingRect()
        expuesta = option.exposedRect
        zona = (expuesta if expuesta.isValid() and not expuesta.isEmpty() else caja).intersected(caja)
        if zona.isEmpty():
            return
        fx = self._imagen.width() / caja.width()
        fy = self._imagen.height() / caja.height()
        fuente = QRectF((zona.x() - caja.x()) * fx, (zona.y() - caja.y()) * fy, zona.width() * fx, zona.height() * fy)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(zona, self._imagen, fuente)


def _rgb(color: QColor) -> tuple[int, int, int]:
    return color.red(), color.green(), color.blue()


def datos_resaltado(mascaras: list[tuple[np.ndarray, tuple[int, int, int]]], forma: tuple[int, int]) -> np.ndarray | None:
    """RGBA uint8 con cada máscara pintada de su color; None si no hay nada que marcar. Sin Qt."""
    if not any(m.any() for m, _ in mascaras):
        return None
    alto, ancho = forma
    datos = np.zeros((alto, ancho, 4), np.uint8)
    for mascara, color in mascaras:
        datos[mascara] = (*color, 255)
    return datos


def a_qimage(datos: np.ndarray | None) -> QImage | None:
    if datos is None:
        return None
    alto, ancho = datos.shape[:2]
    imagen = QImage(datos.data, ancho, alto, ancho * 4, QImage.Format.Format_RGBA8888)
    return imagen.copy()  # la copia es dueña de sus datos


def resaltado(mascaras: list[tuple[np.ndarray, QColor]], forma: tuple[int, int]) -> QImage | None:
    """Imagen RGBA con cada máscara pintada de su color; None si no hay nada que marcar."""
    return a_qimage(datos_resaltado([(m, _rgb(c)) for m, c in mascaras], forma))


def texto_halo(cantidad: int) -> str:
    if cantidad == 0:
        return "Halo: sin píxeles semitransparentes"
    return (
        f"Halo: {cantidad} píxeles semitransparentes. "
        "Preparar para DTF, en Exportar, los deja opacos o transparentes"
    )


def texto_finos(trazo_mm: float | None, hueco_mm: float | None, minimo_mm: float) -> str:
    if trazo_mm is None and hueco_mm is None:
        return f"Líneas finas: nada bajo {minimo_mm:.1f} mm"
    partes = []
    if trazo_mm is not None:
        partes.append(f"trazo más fino {trazo_mm:.2f} mm")
    if hueco_mm is not None:
        partes.append(f"hueco más angosto {hueco_mm:.2f} mm")
    return f"Líneas finas bajo {minimo_mm:.1f} mm: " + ", ".join(partes)


class RevisionDtf(QObject):
    """Botones de revisión de halo y de líneas finas de un lienzo, con su capa de resaltado."""

    cambio = Signal(str)  # texto para la barra de estado

    def __init__(self, lienzo, preferencias: Preferencias | None = None, con_halo: bool = True,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.lienzo = lienzo
        self.preferencias = preferencias or Preferencias()
        self.fuente_halo: FuenteHalo | None = None
        self.fuente_finos: FuenteFinos | None = None
        self.texto = ""
        self.cantidad_halo = 0
        self.finos = None
        self.calculando = False
        self._generacion = 0
        self._fondo_previo: QColor | None = None
        self.capa = CapaRevision(lienzo.capa)
        lienzo.scene().addItem(self.capa)

        contexto = parent if parent is not None else lienzo
        self.accion_halo = QAction("Revisar halo", contexto)
        self.accion_halo.setCheckable(True)
        self.accion_halo.setShortcut("H")
        self.accion_halo.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.accion_halo.setToolTip("Revisar halo (H): resalta los píxeles semitransparentes sobre fondo oscuro")
        self.accion_halo.setIcon(icono("blur"))
        self.accion_halo.toggled.connect(self._halo_cambiado)
        self.accion_halo.setVisible(con_halo)
        if con_halo:
            contexto.addAction(self.accion_halo)

        self.accion_finos = QAction("Revisar líneas finas", contexto)
        self.accion_finos.setCheckable(True)
        self.accion_finos.setShortcut("F")
        self.accion_finos.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.accion_finos.setToolTip(
            "Revisar líneas finas (F): resalta trazos y huecos más finos que el mínimo al tamaño de impresión"
        )
        self.accion_finos.setIcon(icono("ruler-measure"))
        self.accion_finos.toggled.connect(lambda *_: self.refrescar())
        contexto.addAction(self.accion_finos)

        self.spin_minimo = QDoubleSpinBox()
        self.spin_minimo.setRange(*MINIMO_FINO_RANGO)
        self.spin_minimo.setDecimals(1)
        self.spin_minimo.setSingleStep(0.1)
        self.spin_minimo.setSuffix(" mm")
        self.spin_minimo.setValue(self.preferencias.minimo_fino_mm)
        self.spin_minimo.valueChanged.connect(self._minimo_cambiado)
        caja = QWidget()
        forma = QFormLayout(caja)
        forma.setContentsMargins(10, 6, 10, 6)
        forma.addRow("Mínimo", self.spin_minimo)
        accion_caja = QWidgetAction(contexto)
        accion_caja.setDefaultWidget(caja)
        self.menu_finos = QMenu(contexto)
        self.menu_finos.addAction(accion_caja)
        self.accion_finos.setMenu(self.menu_finos)

    @property
    def minimo_mm(self) -> float:
        return round(self.spin_minimo.value(), 1)

    @property
    def activa(self) -> bool:
        return self.accion_halo.isChecked() or self.accion_finos.isChecked()

    def _halo_cambiado(self, marcado: bool) -> None:
        if marcado:
            self._fondo_previo = self.lienzo.fondo
            self.lienzo.set_fondo(FONDO_HALO)
        else:
            self.lienzo.set_fondo(self._fondo_previo)
        self.refrescar()

    def _minimo_cambiado(self, *_) -> None:
        self.preferencias.minimo_fino_mm = self.minimo_mm
        if self.accion_finos.isChecked():
            self.refrescar()

    def apagar(self) -> None:
        """Quita las dos revisiones (por ejemplo, al salir de los modos donde existen)."""
        self.accion_halo.setChecked(False)
        self.accion_finos.setChecked(False)

    def refrescar(self) -> None:
        """Recalcula lo marcado con los datos actuales de la herramienta.

        Con imágenes grandes corre en otro hilo; un pedido nuevo deja sin efecto el anterior.
        """
        self._generacion += 1
        generacion = self._generacion
        halo = self.fuente_halo() if self.accion_halo.isChecked() and self.fuente_halo is not None else None
        finos = self.fuente_finos() if self.accion_finos.isChecked() and self.fuente_finos is not None else None
        if halo is None and finos is None:
            self.calculando = False
            self._mostrar(generacion, _Revision())
            return
        forma = (finos or halo)[1]
        colores = (_rgb(AVISO), _rgb(TRAZO_FINO), _rgb(HUECO_FINO))
        minimo = self.minimo_mm
        if forma[0] * forma[1] < PIXELES_EN_HILO:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                self._mostrar(generacion, revisar(halo, finos, minimo, colores))
            finally:
                QApplication.restoreOverrideCursor()
            return
        self.calculando = True
        self.cambio.emit("Revisando al tamaño de impresión...")
        ejecutar(
            revisar, halo, finos, minimo, colores,
            al_terminar=lambda resultado: self._mostrar(generacion, resultado),
            al_fallar=lambda texto: self._fallo(generacion, texto),
        )

    def _mostrar(self, generacion: int, revision: "_Revision") -> None:
        if not isValid(self) or generacion != self._generacion:
            return
        self.calculando = False
        self.cantidad_halo = revision.cantidad_halo
        self.finos = revision.finos
        self.capa.set_imagen(a_qimage(revision.datos))
        if revision.texto != self.texto or revision.texto:
            self.texto = revision.texto
            self.cambio.emit(revision.texto)

    def _fallo(self, generacion: int, texto: str) -> None:
        if not isValid(self) or generacion != self._generacion:
            return
        self.calculando = False
        self.cambio.emit(f"Error al revisar: {texto}")


class _Revision:
    """Lo que encontró una revisión: resaltado (RGBA), texto, cantidad de halo y finos."""

    def __init__(self, datos=None, texto: str = "", cantidad_halo: int = 0, finos=None):
        self.datos, self.texto, self.cantidad_halo, self.finos = datos, texto, cantidad_halo, finos


def revisar(halo, finos, minimo_mm: float, colores) -> _Revision:
    """Halo y finos de los datos de las fuentes; sin Qt, así que puede correr en otro hilo."""
    color_halo, color_trazo, color_hueco = colores
    mascaras: list[tuple[np.ndarray, tuple[int, int, int]]] = []
    partes: list[str] = []
    forma = None
    cantidad = 0
    resultado_finos = None
    if halo is not None:
        alpha, forma = halo
        semi = mascara_semitransparente(alpha, forma)
        cantidad = int(np.count_nonzero(semi))
        mascaras.append((semi, color_halo))
        partes.append(texto_halo(cantidad))
    if finos is not None:
        alpha, forma_finos, dpi = finos
        if callable(alpha):
            alpha = alpha()
        if forma is not None and forma_finos != forma:
            mascaras.clear()  # el halo y los finos no comparten resolución: se ven los finos
        forma = forma_finos
        resultado_finos = revisar_finos(alpha, dpi, minimo_mm, forma)
        mascaras.append((resultado_finos.trazos, color_trazo))
        mascaras.append((resultado_finos.huecos, color_hueco))
        partes.append(texto_finos(resultado_finos.trazo_min_mm, resultado_finos.hueco_min_mm, minimo_mm))
    datos = None if forma is None else datos_resaltado(mascaras, forma)
    return _Revision(datos, " · ".join(partes), cantidad, resultado_finos)
