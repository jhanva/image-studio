import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from image_studio.ui.canvas.comparador import Comparador
from image_studio.ui.canvas.interaccion import InteraccionLienzo
from image_studio.ui.canvas.view import CanvasView
from image_studio.ui.qt_image import RgbaBuffer, RgbBuffer

IZQ = Qt.MouseButton.LeftButton


class Avaro(InteraccionLienzo):
    """Un modo que consume todos los clics: el agarre del comparador debe tener prioridad."""

    def __init__(self):
        super().__init__()
        self.presiones = 0

    def presionar(self, punto, evento):
        self.presiones += 1
        return True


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


def _raton(vista, tipo, punto, boton=IZQ, botones=IZQ):
    QApplication.sendEvent(vista.viewport(), QMouseEvent(tipo, punto, punto, boton, botones, Qt.KeyboardModifier.NoModifier))


def test_activar_pone_la_division_al_medio_y_desactivar_la_quita(vista):
    comparador = Comparador(vista)
    comparador.activar(True)
    assert vista.capa.division == 100.0 and comparador.agarre.scene() is vista.scene()
    comparador.activar(False)
    assert vista.capa.division is None and comparador.agarre.scene() is None


def test_arrastrar_el_agarre_mueve_la_division_aunque_haya_un_modo(vista):
    modo = Avaro()
    vista.set_interaccion(modo)
    comparador = Comparador(vista)
    comparador.activar(True)
    agarre = QPointF(vista.mapFromScene(comparador.agarre.pos()))
    _raton(vista, QEvent.Type.MouseButtonPress, agarre)
    _raton(vista, QEvent.Type.MouseMove, agarre + QPointF(-40, 15), Qt.MouseButton.NoButton, IZQ)
    _raton(vista, QEvent.Type.MouseButtonRelease, agarre + QPointF(-40, 15), IZQ, Qt.MouseButton.NoButton)
    esperado = 100.0 - 40 / vista.escala
    assert vista.capa.division == pytest.approx(esperado, abs=1.0)
    assert comparador.agarre.pos().y() == pytest.approx(50.0)  # solo se mueve en horizontal
    assert modo.presiones == 0


def test_la_division_no_sale_de_la_imagen(vista):
    comparador = Comparador(vista)
    comparador.activar(True)
    comparador.mover_a(-50)
    assert vista.capa.division == 0.0
    comparador.mover_a(10_000)
    assert vista.capa.division == 200.0
