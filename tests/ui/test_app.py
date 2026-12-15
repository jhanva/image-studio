from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QToolButton, QWidget

from image_studio.ui.app import crear_ventana
from image_studio.ui.tema import PANEL, aplicar_tema


def test_tema_oscuro(qapp):
    paleta, hoja = qapp.palette(), qapp.styleSheet()
    try:
        aplicar_tema(qapp)
        assert qapp.palette().color(QPalette.ColorRole.Window) == PANEL
        assert not qapp.windowIcon().isNull()
        assert "QWidget#segmento" in qapp.styleSheet() and "QFrame#tarjeta" in qapp.styleSheet()
    finally:
        qapp.setStyleSheet(hoja)
        qapp.setPalette(paleta)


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
    acciones = list(ventana.acciones_modo.values())
    assert [a.text() for a in acciones] == ["Recortar", "Tono", "Tamaño", "Fondo", "Semitonos", "Vectorizar"]
    # V25: el nombre completo y el atajo quedan en el consejo; cada modo tiene ícono.
    assert [a.toolTip() for a in acciones] == [
        "Recortar (C)", "Tono y saturación (Ctrl+U)", "Tamaño de imagen (Ctrl+Alt+I)", "Quitar fondo (Ctrl+R)",
        "Semitonos", "Vectorizar",
    ]
    assert all(not a.icon().isNull() for a in acciones)
    # Dos bloques: modos de edición y salidas.
    segmentos = [w for w in ventana.barra.findChildren(QWidget, "segmento")]
    botones = [[b.defaultAction() for b in s.findChildren(QToolButton)] for s in segmentos]
    assert botones == [acciones[:4], acciones[4:]]


def test_la_suite_incluye_las_tres_herramientas(qtbot):
    ventana = crear_ventana([])
    qtbot.addWidget(ventana)
    for id_, nombre in (("editar", "Editar"), ("semitonos", "Semitonos"), ("vectorizar", "Vectorizar")):
        herramienta = ventana.herramienta(id_)
        assert herramienta.nombre == nombre and herramienta.sesion is None


def test_motor_listo_no_pisa_un_aviso_mas_reciente(qtbot):
    from image_studio.ui.app import PREPARANDO_MOTOR, motor_listo

    ventana = crear_ventana([])
    qtbot.addWidget(ventana)
    barra = ventana.statusBar()
    barra.showMessage(PREPARANDO_MOTOR)
    motor_listo(ventana, 45.2)
    assert barra.currentMessage() == "Motor listo (45 s)"
    barra.showMessage("Sujeto protegido: 39% de la imagen")
    motor_listo(ventana, 45.2)
    assert barra.currentMessage() == "Sujeto protegido: 39% de la imagen"
