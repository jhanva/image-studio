from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QLabel

from image_studio.ui.widgets import Deslizador, GrupoPlegable, muestra_color


def test_deslizador_sincroniza_barra_y_casilla(qtbot):
    control = Deslizador(0, 1, 0.05, decimales=2, sufijo=" mm")
    qtbot.addWidget(control)
    recibidos = []
    control.valueChanged.connect(recibidos.append)
    control.setValue(0.25)
    assert control.value() == 0.25 and control.barra.value() == 25
    control.barra.setValue(40)
    assert control.value() == 0.4
    assert recibidos[-1] == 0.4


def test_muestra_color(qapp):
    imagen = muestra_color((10, 20, 30)).toImage()
    assert imagen.width() == 16 and imagen.pixelColor(5, 5).getRgb()[:3] == (10, 20, 30)


def test_deslizador_avisa_inicio_y_fin_del_gesto(qtbot):
    control = Deslizador(0, 100, 1)
    qtbot.addWidget(control)
    eventos = []
    control.gesto_inicio.connect(lambda: eventos.append("inicio"))
    control.gesto_fin.connect(lambda: eventos.append("fin"))
    control.barra.sliderPressed.emit()
    control.barra.sliderReleased.emit()
    assert eventos == ["inicio", "fin"]


def test_grupo_plegable_alterna_el_contenido(qtbot):
    grupo = GrupoPlegable("Desgaste")
    qtbot.addWidget(grupo)
    QFormLayout(grupo.contenido()).addRow("Cantidad", QLabel("0"))
    assert grupo.titulo() == "Desgaste"
    assert not grupo.plegado() and not grupo.contenido().isHidden()
    with qtbot.waitSignal(grupo.plegado_cambio) as senal:
        grupo.boton_titulo.click()
    assert senal.args == [True]
    assert grupo.plegado() and grupo.contenido().isHidden()
    assert grupo.boton_titulo.arrowType() == Qt.ArrowType.RightArrow
    grupo.boton_titulo.click()
    assert not grupo.plegado() and grupo.boton_titulo.arrowType() == Qt.ArrowType.DownArrow


def test_grupo_plegable_inicial_y_marca(qtbot):
    grupo = GrupoPlegable("Tono", plegado=True)
    qtbot.addWidget(grupo)
    assert grupo.plegado() and grupo.contenido().isHidden()
    with qtbot.assertNotEmitted(grupo.plegado_cambio):
        grupo.set_plegado(True)
    assert not grupo.tiene_marca() and grupo.marca.isHidden()
    grupo.set_marca(True)
    assert grupo.tiene_marca() and not grupo.marca.isHidden()
    grupo.set_marca(False)
    assert grupo.marca.isHidden()
