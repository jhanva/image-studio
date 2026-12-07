from PySide6.QtGui import QPalette

from image_studio.ui.app import FONDO_VENTANA, aplicar_tema, crear_ventana


def test_tema_oscuro(qapp):
    aplicar_tema(qapp)
    assert qapp.style().name().lower() == "fusion"
    assert qapp.palette().color(QPalette.ColorRole.Window) == FONDO_VENTANA


def test_e13_crear_ventana_abre_la_imagen_en_editar(qtbot, escribir_png, tmp_path):
    ventana = crear_ventana([str(escribir_png(tmp_path / "a.png"))])
    qtbot.addWidget(ventana)
    assert ventana.actual().id == "editar"
    assert ventana.herramienta("editar").sesion is not None


def test_crear_ventana_sin_imagen(qtbot):
    ventana = crear_ventana([])
    qtbot.addWidget(ventana)
    assert ventana.actual().id == "editar"
    assert ventana.herramienta("editar").sesion is None


def test_e13_barra_lateral_sin_quitar_fondo(qtbot):
    ventana = crear_ventana([])
    qtbot.addWidget(ventana)
    assert [ventana.lista.item(i).text() for i in range(ventana.lista.count())] == [
        "Editar", "Semitonos", "Vectorizar"
    ]
    assert "quitar_fondo" in ventana.herramienta("editar").acciones_modo


def test_la_suite_incluye_semitonos(qtbot):
    ventana = crear_ventana([])
    qtbot.addWidget(ventana)
    herramienta = ventana.mostrar("semitonos")
    assert herramienta.nombre == "Semitonos" and herramienta.sesion is None


def test_la_suite_incluye_vectorizar(qtbot):
    ventana = crear_ventana([])
    qtbot.addWidget(ventana)
    herramienta = ventana.mostrar("vectorizar")
    assert herramienta.nombre == "Vectorizar" and herramienta.sesion is None


def test_la_suite_incluye_editar(qtbot):
    ventana = crear_ventana([])
    qtbot.addWidget(ventana)
    herramienta = ventana.mostrar("editar")
    assert herramienta.nombre == "Editar" and herramienta.sesion is None
