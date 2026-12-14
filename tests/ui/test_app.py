from PySide6.QtGui import QPalette

from image_studio.ui.app import FONDO_VENTANA, aplicar_tema, crear_ventana


def test_tema_oscuro(qapp):
    aplicar_tema(qapp)
    assert qapp.style().name().lower() == "fusion"
    assert qapp.palette().color(QPalette.ColorRole.Window) == FONDO_VENTANA


def test_e13_crear_ventana_abre_la_imagen_en_editar(qtbot, escribir_png, tmp_path):
    ventana = crear_ventana([str(escribir_png(tmp_path / "a.png"))])
    qtbot.addWidget(ventana)
    assert ventana.actual().id == "editar" and ventana.modo == "recortar"
    assert ventana.herramienta("editar").sesion is not None


def test_crear_ventana_sin_imagen_muestra_el_inicio(qtbot):
    ventana = crear_ventana([])
    qtbot.addWidget(ventana)
    assert ventana.actual() is ventana.inicio
    assert ventana.herramienta("editar").sesion is None


def test_barra_de_modos(qtbot):
    ventana = crear_ventana([])
    qtbot.addWidget(ventana)
    assert [a.text() for a in ventana.acciones_modo.values()] == [
        "Recortar", "Tono y saturación", "Tamaño de imagen", "Quitar fondo", "Semitonos", "Vectorizar",
    ]


def test_la_suite_incluye_las_tres_herramientas(qtbot):
    ventana = crear_ventana([])
    qtbot.addWidget(ventana)
    for id_, nombre in (("editar", "Editar"), ("semitonos", "Semitonos"), ("vectorizar", "Vectorizar")):
        herramienta = ventana.herramienta(id_)
        assert herramienta.nombre == nombre and herramienta.sesion is None
