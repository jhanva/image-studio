"""Mejorar imagen como modo de Editar: vista previa, cancelación e historial, con un motor sintético."""

import pytest
from PIL import Image

from image_studio.pipeline.halftone_presets import HalftonePresetStore
from image_studio.pipeline.recientes import RecentStore
from image_studio.tools.edit.panel import EditTool
from image_studio.tools.halftone.panel import HalftoneTool
from image_studio.tools.vectorize.panel import VectorizeTool
from image_studio.ui.main_window import MainWindow


def motor_falso(imagen, *, tipo, intensidad, escala, ancho, alto, progreso, cancelar):
    progreso(50)
    w, h = imagen.size
    if ancho is not None:
        tamano = (ancho, round(h * ancho / w))
    elif alto is not None:
        tamano = (round(w * alto / h), alto)
    else:
        tamano = (w * escala, h * escala)
    progreso(100)
    return imagen.resize(tamano)


def motor_cancelable(imagen, *, progreso, cancelar, **_):
    while not cancelar():
        pass
    raise InterruptedError


@pytest.fixture
def ventana(qtbot, tmp_path, removedor_falso):
    editar = EditTool(removedor_falso)
    editar.funcion_mejora = motor_falso
    ventana = MainWindow(editar, HalftoneTool(HalftonePresetStore(tmp_path / "presets.json")), VectorizeTool(),
                         RecentStore(tmp_path / "recientes.json"))
    qtbot.addWidget(ventana)
    ruta = tmp_path / "arte.png"
    Image.new("RGB", (40, 20), (90, 90, 90)).save(ruta)
    assert ventana.abrir(ruta)
    assert ventana.elegir_modo("mejorar")
    return ventana


def _elegir(combo, dato):
    combo.setCurrentIndex(combo.findData(dato))


def _previsualizar(qtbot, editar):
    editar.previsualizar_mejora()
    qtbot.waitUntil(lambda: not editar.ocupado)


def test_valores_iniciales(ventana):
    editar = ventana.editar
    assert editar.panel_mejorar.opciones() == {
        "tipo": "dibujo", "intensidad": "fuerte", "escala": 1, "ancho": None, "alto": None,
    }
    assert not editar.boton_aplicar.isEnabled()


@pytest.mark.parametrize("salida, valor, tamano", [(2, None, (80, 40)), ("ancho", 100, (100, 50)), ("alto", 30, (60, 30))])
def test_previsualizar_compara_en_el_lienzo(qtbot, ventana, salida, valor, tamano):
    editar = ventana.editar
    _elegir(editar.panel_mejorar.combo_salida, salida)
    if valor is not None:
        editar.panel_mejorar.spin_lado.setValue(valor)
    assert editar.panel_mejorar.tamano_salida() == tamano
    _previsualizar(qtbot, editar)
    assert editar.mejora.rgb.shape[1::-1] == tamano
    assert editar.mejora.antes.shape == editar.mejora.despues.shape
    assert editar.boton_aplicar.isEnabled() and editar.comparador.activo
    assert editar.sesion.forma == (20, 40)
    _elegir(editar.panel_mejorar.combo_tipo, "foto")
    assert editar.mejora is None and not editar.boton_aplicar.isEnabled()
    assert not editar.comparador.activo


def test_cancelar_detiene_el_proceso_sin_resultado(qtbot, ventana):
    editar = ventana.editar
    editar.funcion_mejora = motor_cancelable
    editar.previsualizar_mejora()
    assert editar.ocupado and editar.boton_cancelar.isEnabled()
    editar.cancelar()
    qtbot.waitUntil(lambda: not editar.ocupado)
    assert editar.mejora is None and not editar.boton_aplicar.isEnabled()


def test_aplicar_agrega_un_paso_que_se_deshace_y_rehace(qtbot, ventana):
    editar = ventana.editar
    _elegir(editar.panel_mejorar.combo_salida, 2)
    _previsualizar(qtbot, editar)
    assert editar.aplicar()
    assert editar.sesion.actual.nombre == "Mejorar imagen" and editar.sesion.forma == (40, 80)
    assert editar.mejora is None
    ventana.deshacer()
    assert editar.sesion.forma == (20, 40)
    ventana.rehacer()
    assert editar.sesion.forma == (40, 80)


def test_sin_documento_no_hace_nada(qtbot, removedor_falso):
    editar = EditTool(removedor_falso)
    qtbot.addWidget(editar)
    editar.previsualizar_mejora()
    assert not editar.ocupado and editar.mejora is None and not editar.puede_exportar


def test_la_mejora_aplicada_se_exporta_en_png(qtbot, tmp_path, ventana):
    editar = ventana.editar
    _elegir(editar.panel_mejorar.combo_salida, 2)
    _previsualizar(qtbot, editar)
    assert editar.aplicar()
    destino = tmp_path / "salida.png"
    assert editar.exportar_en(destino)
    with Image.open(destino) as imagen:
        assert imagen.size == (80, 40)
