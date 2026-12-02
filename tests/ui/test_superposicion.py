import numpy as np
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainterPath

from image_studio.ui.canvas.superposicion import Guia, Manija, Rotulo
from image_studio.ui.canvas.view import CanvasView
from image_studio.ui.qt_image import RgbaBuffer, RgbBuffer


@pytest.fixture
def vista(qtbot):
    vista = CanvasView()
    qtbot.addWidget(vista)
    vista.resize(400, 300)
    vista.show()
    rgb = np.zeros((100, 200, 3), np.uint8)
    vista._buffers = (RgbaBuffer(rgb, np.ones((100, 200), np.float32)), RgbBuffer(rgb))
    vista.set_images(vista._buffers[0].imagen, vista._buffers[1].imagen)
    return vista


def _ancho_en_pantalla(vista, item):
    return item.deviceTransform(vista.viewportTransform()).mapRect(item.boundingRect()).width()


@pytest.mark.parametrize("crear", [lambda: Manija(7), lambda: _rotulo("35 LPI · 22.5°")])
def test_no_se_escala_con_el_zoom(vista, crear):
    item = crear()
    vista.scene().addItem(item)
    item.setPos(QPointF(50, 50))
    vista.zoom_real()
    a = _ancho_en_pantalla(vista, item)
    vista.zoom(4)
    b = _ancho_en_pantalla(vista, item)
    assert a == pytest.approx(b) and a > 0


def _rotulo(texto):
    r = Rotulo()
    r.set_texto(texto)
    return r


def test_rotulo_cambia_de_tamano_con_el_texto():
    r = _rotulo("A")
    corto = r.boundingRect().width()
    r.set_texto("Alcance 82% · Peso +15")
    assert r.boundingRect().width() > corto and r.texto.startswith("Alcance")


def test_guia_cosmetica(vista):
    g = Guia(discontinua=True)
    ruta = QPainterPath(QPointF(0, 0))
    ruta.lineTo(QPointF(100, 50))
    g.set_ruta(ruta)
    vista.scene().addItem(g)
    assert g.pen().isCosmetic() and not g.path().isEmpty()
