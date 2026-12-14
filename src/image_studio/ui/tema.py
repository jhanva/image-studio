"""Tema oscuro, hoja de estilos e íconos de la interfaz (spec 11).

Los íconos son SVG de Tabler Icons (carpeta `iconos`, licencia MIT). Se dibujan con el color del
tema según el estado del botón: normal, desactivado o marcado.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QIconEngine, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

CARPETA_ICONOS = Path(__file__).parent / "iconos"
# Ícono de la app: ventana y barra de tareas. El .ico del ejecutable se genera desde este PNG.
ICONO_APP = Path(__file__).parent / "icono_app.png"

FONDO = QColor("#1b1c1f")
PANEL = QColor("#202125")
BARRA = QColor("#232428")
TARJETA = QColor("#26272c")
LIENZO = QColor("#151619")
BORDE = QColor("#2e2f34")
CONTROL = QColor("#303136")
TEXTO = QColor("#e6e6e6")
TEXTO_SECUNDARIO = QColor("#9a9ba1")
DESACTIVADO = QColor("#5f6066")
ACENTO = QColor("#4c8df6")
BLANCO = QColor("#ffffff")
# Revisiones para DTF (spec 12): aviso, halo, trazos y huecos finos.
AVISO = QColor("#f5a524")
TRAZO_FINO = QColor("#ff4d6d")
HUECO_FINO = QColor("#22d3ee")


@cache
def _svg(nombre: str) -> str:
    return (CARPETA_ICONOS / f"{nombre}.svg").read_text(encoding="utf-8")


class IconoSvg(QIconEngine):
    """Dibuja un ícono de contorno con el color que corresponde al modo y al estado."""

    def __init__(self, nombre: str, marcado: QColor):
        super().__init__()
        self.nombre = nombre
        self.marcado = marcado
        _svg(nombre)  # falla aquí, no al pintar, si el ícono no existe

    def _color(self, modo: QIcon.Mode, estado: QIcon.State) -> QColor:
        if modo == QIcon.Mode.Disabled:
            return DESACTIVADO
        if estado == QIcon.State.On:
            return self.marcado
        return TEXTO

    def paint(self, pintor: QPainter, rect: QRect, modo: QIcon.Mode, estado: QIcon.State) -> None:
        texto = _svg(self.nombre).replace("currentColor", self._color(modo, estado).name())
        QSvgRenderer(QByteArray(texto.encode("utf-8"))).render(pintor, QRectF(rect))

    def pixmap(self, tamano: QSize, modo: QIcon.Mode, estado: QIcon.State) -> QPixmap:
        pixmap = QPixmap(tamano)
        pixmap.fill(Qt.GlobalColor.transparent)
        pintor = QPainter(pixmap)
        self.paint(pintor, QRect(0, 0, tamano.width(), tamano.height()), modo, estado)
        pintor.end()
        return pixmap

    def clone(self) -> QIconEngine:
        return IconoSvg(self.nombre, self.marcado)


def icono(nombre: str, marcado: QColor = ACENTO) -> QIcon:
    """Ícono del tema. `marcado` es el color cuando el botón está marcado."""
    return QIcon(IconoSvg(nombre, marcado))


def _hoja() -> str:
    c = {
        "fondo": FONDO.name(), "panel": PANEL.name(), "barra": BARRA.name(), "tarjeta": TARJETA.name(),
        "lienzo": LIENZO.name(), "borde": BORDE.name(), "control": CONTROL.name(), "texto": TEXTO.name(),
        "secundario": TEXTO_SECUNDARIO.name(), "desactivado": DESACTIVADO.name(), "acento": ACENTO.name(),
    }
    return """
QMainWindow, QDialog {{ background: {panel}; }}
QToolTip {{ background: {control}; color: {texto}; border: 1px solid #3a3b41; padding: 4px 6px; }}

QToolBar {{ background: {barra}; border: none; border-bottom: 1px solid {borde}; padding: 4px 6px; spacing: 2px; }}
QToolBar::separator {{ background: #34353b; width: 1px; margin: 6px 8px; }}
QToolButton {{ color: {texto}; background: transparent; border: none; border-radius: 6px; padding: 5px 8px; }}
QToolButton:hover {{ background: #2c2d33; }}
QToolButton:pressed {{ background: #34353b; }}
QToolButton:checked {{ background: {tarjeta}; }}
QToolButton:disabled {{ color: {desactivado}; }}
QToolButton[popupMode="1"] {{ padding-right: 18px; }}
QToolButton::menu-button {{ border: none; width: 16px; }}

QWidget#segmento {{ background: {fondo}; border-radius: 8px; }}
QWidget#segmento QToolButton {{ padding: 4px 10px; }}
QWidget#segmento QToolButton:checked {{ background: {acento}; color: #ffffff; }}
QWidget#segmento QToolButton:checked:disabled {{ background: #34353b; color: {desactivado}; }}

QToolBar#barraLienzo {{ background: {lienzo}; border-bottom: 1px solid #2a2b30; padding: 3px 6px; }}
QToolBar#barraLienzo QToolButton {{ padding: 4px; }}

QStatusBar {{ background: {barra}; color: {secundario}; border-top: 1px solid {borde}; }}
QStatusBar QLabel {{ color: {secundario}; }}

QScrollArea {{ background: {panel}; border: none; }}
QScrollArea > QWidget > QWidget {{ background: {panel}; }}
QSplitter::handle {{ background: {borde}; }}

QGroupBox {{ background: {tarjeta}; border: none; border-radius: 8px; margin-top: 0px; padding: 28px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: padding; subcontrol-position: top left; left: 10px; top: 7px; color: {secundario}; }}
QFrame#tarjeta {{ background: {tarjeta}; border: none; border-radius: 8px; }}
QFrame#tarjeta > QToolButton {{ color: {secundario}; padding: 3px 4px; }}
QFrame#tarjeta > QToolButton:hover {{ background: transparent; color: {texto}; }}
QFrame#tarjeta QWidget QToolButton {{ background: {control}; border: 1px solid #3a3b41; padding: 4px 5px; }}
QFrame#tarjeta QWidget QToolButton:hover {{ background: #393a40; }}
QFrame#tarjeta QWidget QToolButton:checked {{ background: {acento}; border-color: {acento}; color: #ffffff; }}
QFrame#tarjeta QWidget QToolButton:disabled {{ background: #2a2b30; border-color: {borde}; }}

QPushButton {{ background: {control}; color: {texto}; border: 1px solid #3a3b41; border-radius: 6px; padding: 5px 12px; }}
QPushButton:hover {{ background: #393a40; }}
QPushButton:pressed {{ background: #2a2b30; }}
QPushButton:checked {{ background: {acento}; border-color: {acento}; color: #ffffff; }}
QPushButton:default {{ background: {acento}; border-color: {acento}; color: #ffffff; }}
QPushButton:default:hover {{ background: #5e9bf8; }}
QPushButton:disabled {{ background: #2a2b30; border-color: {borde}; color: {desactivado}; }}

QSlider::groove:horizontal {{ height: 4px; background: #3a3b41; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {acento}; border-radius: 2px; }}
QSlider::sub-page:horizontal:disabled {{ background: #45464c; }}
QSlider::handle:horizontal {{ background: {texto}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QSlider::handle:horizontal:disabled {{ background: {desactivado}; }}

QListWidget {{ background: {panel}; border: none; outline: none; }}
QListWidget::item {{ color: {texto}; padding: 5px 8px; border-radius: 5px; }}
QListWidget::item:hover {{ background: #2a2b30; }}
QListWidget::item:selected {{ background: #2b3a55; color: #ffffff; }}

QMenu {{ background: {tarjeta}; color: {texto}; border: 1px solid #3a3b41; padding: 4px; }}
QMenu::item {{ padding: 5px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {acento}; color: #ffffff; }}
QMenu::item:disabled {{ color: {desactivado}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{ background: #3a3b41; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: #4a4b52; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QLabel#tituloModo {{ font-size: 15px; font-weight: 600; padding: 4px 2px; }}
QLabel#tituloColumna {{ color: {secundario}; padding: 2px 4px; }}
QLabel#tituloInicio {{ font-size: 30px; font-weight: 600; }}
QLabel#guiaInicio {{ color: {secundario}; font-size: 14px; }}
QLabel#aviso {{ color: #f5a524; }}
QListWidget#listaRecientes {{ background: transparent; }}
QListWidget#listaRecientes::item {{ padding: 0px; border-radius: 8px; color: {texto}; }}
QListWidget#listaRecientes::item:selected {{ background: {tarjeta}; }}
QListWidget#listaRecientes::item:hover {{ background: {tarjeta}; }}
""".format(**c)


def aplicar_tema(app: QApplication) -> None:
    app.setStyle("Fusion")
    paleta = QPalette()
    rol = QPalette.ColorRole
    for papel, color in (
        (rol.Window, PANEL),
        (rol.WindowText, TEXTO),
        (rol.Base, FONDO),
        (rol.AlternateBase, TARJETA),
        (rol.ToolTipBase, CONTROL),
        (rol.ToolTipText, TEXTO),
        (rol.Text, TEXTO),
        (rol.Button, CONTROL),
        (rol.ButtonText, TEXTO),
        (rol.Highlight, ACENTO),
        (rol.HighlightedText, BLANCO),
        (rol.PlaceholderText, DESACTIVADO),
        (rol.Light, QColor("#3a3b41")),
        (rol.Midlight, QColor("#34353b")),
        (rol.Mid, BORDE),
        (rol.Dark, FONDO),
        (rol.Shadow, QColor("#0e0e10")),
        (rol.Link, ACENTO),
    ):
        paleta.setColor(papel, color)
    for papel in (rol.Text, rol.ButtonText, rol.WindowText):
        paleta.setColor(QPalette.ColorGroup.Disabled, papel, DESACTIVADO)
    app.setPalette(paleta)
    app.setStyleSheet(_hoja())
    app.setWindowIcon(QIcon(str(ICONO_APP)))
