from image_studio.ui.widgets import Deslizador, muestra_color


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
