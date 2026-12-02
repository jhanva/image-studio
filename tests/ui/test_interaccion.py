import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from image_studio.ui.canvas.interaccion import InteraccionLienzo, PincelInteraccion
from image_studio.ui.canvas.view import CanvasView
from image_studio.ui.qt_image import RgbaBuffer, RgbBuffer

IZQ = Qt.MouseButton.LeftButton
NINGUNO = Qt.MouseButton.NoButton


class Registro(InteraccionLienzo):
    def __init__(self):
        super().__init__()
        self.eventos: list[tuple[str, QPointF | None]] = []

    def presionar(self, punto, evento):
        self.eventos.append(("presionar", punto))
        return True

    def mover(self, punto, evento):
        self.eventos.append(("mover", punto))

    def soltar(self, punto, evento):
        self.eventos.append(("soltar", punto))

    def sobrevolar(self, punto, evento):
        self.eventos.append(("sobrevolar", punto))

    def cancelar(self):
        self.eventos.append(("cancelar", None))

    def doble_clic(self, punto, evento):
        self.eventos.append(("doble", punto))
        return True


def _raton(vista, tipo, x, y, boton=IZQ, botones=IZQ, mods=Qt.KeyboardModifier.NoModifier):
    punto = QPointF(x, y)
    QApplication.sendEvent(vista.viewport(), QMouseEvent(tipo, punto, punto, boton, botones, mods))


def _tecla(vista, tipo, tecla):
    QApplication.sendEvent(vista, QKeyEvent(tipo, tecla, Qt.KeyboardModifier.NoModifier))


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


def test_el_modo_recibe_el_gesto_en_coordenadas_de_la_imagen(vista):
    modo = Registro()
    vista.set_interaccion(modo)
    c = vista.viewport().rect().center()
    _raton(vista, QEvent.Type.MouseMove, c.x() - 10, c.y(), NINGUNO, NINGUNO)
    _raton(vista, QEvent.Type.MouseButtonPress, c.x(), c.y())
    _raton(vista, QEvent.Type.MouseMove, c.x() + 20, c.y(), NINGUNO, IZQ)
    _raton(vista, QEvent.Type.MouseButtonRelease, c.x() + 20, c.y(), IZQ, NINGUNO)
    assert [e for e, _ in modo.eventos] == ["sobrevolar", "presionar", "mover", "soltar"]
    presion = modo.eventos[1][1]
    assert abs(presion.x() - 100) < 2 and abs(presion.y() - 50) < 2
    assert vista.interaccion is modo


def test_esc_cancela_el_gesto_en_curso(vista):
    modo = Registro()
    vista.set_interaccion(modo)
    c = vista.viewport().rect().center()
    _raton(vista, QEvent.Type.MouseButtonPress, c.x(), c.y())
    _tecla(vista, QEvent.Type.KeyPress, Qt.Key.Key_Escape)
    _raton(vista, QEvent.Type.MouseMove, c.x() + 20, c.y(), NINGUNO, IZQ)
    _raton(vista, QEvent.Type.MouseButtonRelease, c.x() + 20, c.y(), IZQ, NINGUNO)
    # Tras cancelar, el resto del gesto ya no llega al modo como gesto.
    assert [e for e, _ in modo.eventos][:2] == ["presionar", "cancelar"]
    assert "soltar" not in [e for e, _ in modo.eventos]


def test_doble_clic(vista):
    modo = Registro()
    vista.set_interaccion(modo)
    _raton(vista, QEvent.Type.MouseButtonDblClick, 200, 150)
    assert ("doble" in [e for e, _ in modo.eventos])


def test_espacio_y_arrastre_desplaza_con_cualquier_modo(vista):
    modo = Registro()
    vista.set_interaccion(modo)
    vista.zoom(4)
    barra = vista.horizontalScrollBar()
    barra.setValue(barra.maximum() // 2)
    antes = barra.value()
    _tecla(vista, QEvent.Type.KeyPress, Qt.Key.Key_Space)
    _raton(vista, QEvent.Type.MouseButtonPress, 200, 150)
    _raton(vista, QEvent.Type.MouseMove, 150, 150, NINGUNO, IZQ)
    _raton(vista, QEvent.Type.MouseButtonRelease, 150, 150, IZQ, NINGUNO)
    _tecla(vista, QEvent.Type.KeyRelease, Qt.Key.Key_Space)
    assert barra.value() == antes + 50
    assert [e for e, _ in modo.eventos if e != "sobrevolar"] == []


def test_pintura_habilitada_es_el_modo_pincel(vista):
    assert vista.interaccion is None
    vista.pintura_habilitada = True
    assert isinstance(vista.interaccion, PincelInteraccion) and vista.pintura_habilitada
    vista.pintura_habilitada = False
    assert vista.interaccion is None and not vista.pintura_habilitada
    modo = Registro()
    vista.set_interaccion(modo)
    vista.pintura_habilitada = False  # no quita un modo que no es el pincel
    assert vista.interaccion is modo


def test_cambiar_de_modo_desactiva_el_anterior(vista):
    primero, segundo = Registro(), Registro()
    vista.set_interaccion(primero)
    assert primero.vista is vista
    vista.set_interaccion(segundo)
    assert primero.vista is None and segundo.vista is vista
