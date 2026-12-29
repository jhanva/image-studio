import logging
import sys

import pytest
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QToolButton, QWidget

from image_studio.pipeline.remover_cache import RemoverCache
from image_studio.ui import app as modulo_app
from image_studio.ui import registro
from image_studio.ui.app import crear_ventana, preparar_motor
from image_studio.ui.tema import PANEL, aplicar_tema


@pytest.fixture(autouse=True)
def sin_precarga(monkeypatch):
    """crear_ventana precarga el modelo real (1 GB) en segundo plano; aquí no hace falta."""
    monkeypatch.setattr(RemoverCache, "precargar", lambda self: None)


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
    assert [a.text() for a in acciones] == ["Recortar", "Tono", "Tamaño", "Fondo", "Mejorar", "Semitonos", "Vectorizar"]
    # V25: el nombre completo y el atajo quedan en el consejo; cada modo tiene ícono.
    assert [a.toolTip() for a in acciones] == [
        "Recortar (C)", "Tono y saturación (Ctrl+U)", "Tamaño de imagen (Ctrl+Alt+I)", "Quitar fondo (Ctrl+R)",
        "Mejorar imagen (Ctrl+M)",
        "Semitonos", "Vectorizar",
    ]
    assert all(not a.icon().isNull() for a in acciones)
    # Dos bloques: modos de edición y salidas.
    segmentos = [w for w in ventana.barra.findChildren(QWidget, "segmento")]
    botones = [[b.defaultAction() for b in s.findChildren(QToolButton)] for s in segmentos]
    assert botones == [acciones[:5], acciones[5:]]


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


class CacheFalso:
    def __init__(self, fallar=False):
        self.fallar, self.precargas = fallar, 0

    def precargar(self):
        self.precargas += 1
        if self.fallar:
            raise RuntimeError("CUDA no disponible")


def test_preparar_motor_precarga_el_modelo(monkeypatch):
    monkeypatch.setattr(modulo_app, "prepare_engines", lambda: 0.0)
    cache = CacheFalso()
    assert preparar_motor(cache) >= 0
    assert cache.precargas == 1


def test_un_fallo_de_la_precarga_solo_queda_registrado(monkeypatch, caplog):
    monkeypatch.setattr(modulo_app, "prepare_engines", lambda: 0.0)
    with caplog.at_level(logging.ERROR, logger="image_studio"):
        preparar_motor(CacheFalso(fallar=True))
    assert "Precarga del modelo" in caplog.text and "CUDA no disponible" in caplog.text


@pytest.fixture
def con_registro():
    destino = registro.configurar()
    yield destino
    registro.cerrar()


def test_registro_escribe_los_errores_no_controlados(monkeypatch, con_registro):
    destino = con_registro
    assert destino == registro.ruta()
    avisos = []
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)  # se restaura al terminar
    registro.instalar_manejador(avisos.append)
    try:
        raise ValueError("algo raro")
    except ValueError:
        sys.excepthook(*sys.exc_info())
    for manejador in logging.getLogger("image_studio").handlers:
        manejador.flush()
    assert "algo raro" in destino.read_text(encoding="utf-8")
    assert avisos == [f"Error inesperado: algo raro. Detalles en {destino}"]
