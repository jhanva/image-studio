"""Modo Quitar fondo de Editar (spec-editar 8). Trasladadas las pruebas de la herramienta Quitar fondo."""

import time

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPointF

from image_studio.core.edit.settings import ResizeSettings
from image_studio.engines.decontaminate import decontaminate
from image_studio.pipeline.presets_store import PresetStore
from image_studio.pipeline.remove_bg import RemovalResult
from image_studio.pipeline.remover_cache import RemoverCache
from image_studio.pipeline.settings import PipelineSettings
from image_studio.tools.edit.panel import EditTool

# Capturado antes de que conftest lo reemplace en cada prueba.
_PRECARGAR_ORIGINAL = EditTool._precargar_motor


class RemovedorFijo:
    def __init__(self):
        self.ajustes = []

    def run(self, doc, ajustes, usar_alfa_existente=False):
        self.ajustes.append(ajustes)
        alfa = np.zeros(doc.rgb.shape[:2], np.float32)
        alfa[20:80, 20:80] = 1.0
        return RemovalResult(doc.rgb, alfa, None, False, "", {"segmentacion": 0.01})


class RemovedorRoto:
    def run(self, doc, ajustes, usar_alfa_existente=False):
        raise RuntimeError("sin memoria")


class MatterFijo:
    nombre = "fijo"

    def refine(self, rgb, trimap, grueso):
        return np.full(grueso.shape, 0.42, np.float32)


def _foto(ruta, lado=100):
    """Degradado de color: la limpieza de color cambia el borde y se puede distinguir del original."""
    rgb = np.zeros((lado, lado, 3), np.uint8)
    rgb[..., 0] = np.linspace(0, 255, lado, dtype=np.uint8)[None, :]
    rgb[..., 1] = np.linspace(255, 0, lado, dtype=np.uint8)[:, None]
    rgb[..., 2] = 90
    Image.fromarray(rgb).save(ruta)
    return ruta


@pytest.fixture
def removedor():
    return RemovedorFijo()


def _herramienta(qtbot, removedor):
    cache = RemoverCache(lambda modelo, dispositivo, progreso: removedor)
    tool = EditTool(cache, PresetStore(), matter=MatterFijo())
    qtbot.addWidget(tool)
    tool.resize(1000, 700)
    tool.show()
    return tool


@pytest.fixture
def herramienta(qtbot, removedor):
    return _herramienta(qtbot, removedor)


@pytest.fixture
def abierta(herramienta, tmp_path):
    assert herramienta.abrir(_foto(tmp_path / "foto.png"))
    return herramienta


@pytest.fixture
def en_modo(abierta):
    assert abierta.pedir_modo("quitar_fondo")
    return abierta


def _quitar(tool, qtbot):
    tool.quitar_fondo()
    assert tool.ocupado
    qtbot.waitUntil(lambda: not tool.ocupado, timeout=10000)


def _trazo(tool, desde, hasta):
    tool._trazo_inicio(QPointF(*desde))
    tool._trazo_mueve(QPointF(*hasta))
    tool._trazo_fin()


def _pincel(tool, nombre, radio=5, dureza=100):
    tool.acciones_pincel[nombre].trigger()
    tool.panel_fondo.spin_radio.setValue(radio)
    tool.panel_fondo.spin_dureza.setValue(dureza)


def test_modo_en_la_barra_con_su_atajo(herramienta):
    accion = herramienta.acciones_modo["quitar_fondo"]
    assert accion.text() == "Quitar fondo"
    assert [s.toString() for s in accion.shortcuts()] == ["Ctrl+R"]
    assert [s.toString() for s in herramienta.acciones_pincel["conservar"].shortcuts()] == ["A"]
    assert herramienta.fondo is None


def test_entrar_al_modo_prepara_la_mascara(en_modo):
    assert en_modo.modo == "quitar_fondo" and en_modo.fondo is not None
    assert (en_modo.fondo.alpha == 1.0).all()
    assert en_modo.panel_fondo.boton_quitar.isEnabled()
    assert not en_modo.hay_pendiente


def test_quitar_fondo_en_segundo_plano(en_modo, qtbot):
    _quitar(en_modo, qtbot)
    assert en_modo.fondo.alpha[50, 50] == 1.0 and en_modo.fondo.alpha[0, 0] == 0.0
    assert en_modo._datos[0, 0, 3] == 0 and en_modo._datos[50, 50, 3] == 255
    assert "Fondo quitado" in en_modo.ultimo_mensaje
    assert " en GPU " in en_modo.ultimo_mensaje or " en CPU " in en_modo.ultimo_mensaje
    assert en_modo.hay_pendiente and en_modo.boton_aplicar.isEnabled()


def test_ctrl_r_dentro_del_modo_quita_el_fondo(en_modo, qtbot):
    en_modo.acciones_modo["quitar_fondo"].trigger()
    assert en_modo.ocupado
    qtbot.waitUntil(lambda: not en_modo.ocupado, timeout=10000)
    assert en_modo.fondo.alpha[0, 0] == 0.0


def test_ocupado_bloquea_aplicar_cambiar_de_modo_y_abrir(en_modo, qtbot, tmp_path):
    en_modo.quitar_fondo()
    assert en_modo.ocupado
    assert not en_modo.aplicar()
    assert not en_modo.pedir_modo("tono") and en_modo.modo == "quitar_fondo"
    assert not en_modo.abrir(_foto(tmp_path / "otra.png"))
    assert not en_modo.pila.isEnabled()
    qtbot.waitUntil(lambda: not en_modo.ocupado, timeout=10000)
    assert en_modo.pila.isEnabled()


def test_error_del_removedor(qtbot, tmp_path):
    tool = _herramienta(qtbot, RemovedorRoto())
    tool.abrir(_foto(tmp_path / "foto.png"))
    tool.pedir_modo("quitar_fondo")
    _quitar(tool, qtbot)
    assert "Error" in tool.ultimo_mensaje and "sin memoria" in tool.ultimo_mensaje
    assert not tool.hay_pendiente


def test_usa_presets_propios(herramienta, removedor, qtbot, tmp_path):
    PresetStore().guardar("Tazas", PipelineSettings(matting=False, banda_px=4))
    herramienta.panel_fondo.recargar_presets(PresetStore(), "Tazas")
    herramienta.abrir(_foto(tmp_path / "taza.png"))
    herramienta.pedir_modo("quitar_fondo")
    _quitar(herramienta, qtbot)
    usados = removedor.ajustes[-1]
    assert (usados.matting, usados.banda_px) == (False, 4)
    assert usados.modelo in ("birefnet", "birefnet_lite")


def test_guardar_y_borrar_preset_propio(en_modo):
    en_modo.guardar_preset("Gorras", PipelineSettings(modelo="isnet"))
    panel = en_modo.panel_fondo
    assert panel.combo_preset.currentText() == "Gorras"
    assert "Gorras" in PresetStore().propios()
    assert panel.boton_borrar_preset.isEnabled()
    en_modo.borrar_preset("Gorras")
    assert "Gorras" not in PresetStore().propios()
    assert panel.combo_preset.findText("Gorras") == -1
    assert not panel.boton_borrar_preset.isEnabled()


def test_sin_pincel_no_pinta(en_modo):
    _trazo(en_modo, (50, 50), (60, 50))
    assert (en_modo.fondo.alpha == 1.0).all()


def test_e16_deshacer_fino_y_luego_el_de_editar(en_modo):
    en_modo.sesion.tamano(ResizeSettings(100, 100, 150, remuestrear=False))  # un paso previo de Editar
    en_modo._documento_cambiado()
    pasos = len(en_modo.sesion.pasos)
    _pincel(en_modo, "borrar")
    for y in (30, 50, 70):
        _trazo(en_modo, (40, y), (60, y))
    assert en_modo.fondo.alpha[50, 50] == 0.0 and en_modo.hay_pendiente
    for _ in range(3):
        en_modo.deshacer()
    assert (en_modo.fondo.alpha == 1.0).all()
    assert len(en_modo.sesion.pasos) == pasos and en_modo.sesion.indice == pasos - 1
    en_modo.rehacer()
    assert en_modo.fondo.alpha[30, 50] == 0.0
    en_modo.deshacer()
    assert not en_modo.hay_pendiente
    en_modo.deshacer()  # sin cambios pendientes: el historial de Editar
    assert en_modo.sesion.indice == pasos - 2


def test_refinar_corre_en_segundo_plano(en_modo, qtbot):
    _pincel(en_modo, "refinar", dureza=80)
    _trazo(en_modo, (50, 50), (60, 50))
    qtbot.waitUntil(lambda: not en_modo.ocupado, timeout=10000)
    assert en_modo.fondo.alpha[50, 55] == pytest.approx(0.42)
    assert en_modo.lienzo.ruta_refinar.isEmpty()
    en_modo.deshacer()
    assert (en_modo.fondo.alpha == 1.0).all()


def test_e14_aplicar_con_limpieza_de_color(en_modo, qtbot):
    original = en_modo.sesion.rgb.copy()
    _quitar(en_modo, qtbot)  # preset "producto": con limpieza de color
    alfa = en_modo.fondo.alpha.copy()
    assert en_modo.aplicar()
    assert en_modo.sesion.actual.nombre == "Quitar fondo"
    np.testing.assert_array_equal(en_modo.sesion.alpha, alfa)
    np.testing.assert_array_equal(en_modo.sesion.rgb, decontaminate(original, alfa))
    assert not en_modo.hay_pendiente and en_modo.modo == "quitar_fondo"


def test_aplicar_una_foto_grande_limpia_el_color_en_segundo_plano(en_modo, qtbot, monkeypatch):
    monkeypatch.setattr("image_studio.tools.edit.panel.PIXELES_APLICAR_EN_HILO", 1)
    original = en_modo.sesion.rgb.copy()
    _quitar(en_modo, qtbot)
    alfa = en_modo.fondo.alpha.copy()
    assert en_modo.aplicar()
    assert en_modo.ocupado and en_modo.sesion.actual.nombre == "Abrir"
    assert not en_modo.aplicar() and not en_modo.pedir_modo("tono")
    qtbot.waitUntil(lambda: not en_modo.ocupado, timeout=10000)
    assert en_modo.sesion.actual.nombre == "Quitar fondo"
    np.testing.assert_array_equal(en_modo.sesion.alpha, alfa)
    np.testing.assert_array_equal(en_modo.sesion.rgb, decontaminate(original, alfa))
    assert not en_modo.hay_pendiente


def test_e14_aplicar_sin_limpieza_conserva_el_color(en_modo, qtbot):
    PresetStore().guardar("Crudo", PipelineSettings(limpieza_color=False))
    en_modo.panel_fondo.recargar_presets(PresetStore(), "Crudo")
    original = en_modo.sesion.rgb.copy()
    _quitar(en_modo, qtbot)
    en_modo.aplicar()
    np.testing.assert_array_equal(en_modo.sesion.rgb, original)
    assert en_modo.sesion.alpha[0, 0] == 0.0


def test_e15_cancelar_deja_el_documento_igual(en_modo, qtbot):
    pasos = len(en_modo.sesion.pasos)
    rgb = en_modo.sesion.rgb.copy()
    _quitar(en_modo, qtbot)
    _pincel(en_modo, "borrar")
    _trazo(en_modo, (50, 50), (60, 50))
    en_modo.cancelar()
    assert len(en_modo.sesion.pasos) == pasos and en_modo.sesion.alpha is None
    np.testing.assert_array_equal(en_modo.sesion.rgb, rgb)
    assert not en_modo.hay_pendiente and (en_modo.fondo.alpha == 1.0).all()
    assert (en_modo._datos[..., 3] == 255).all()


def test_e20_retocar_despues_de_aplicar(en_modo, qtbot):
    _quitar(en_modo, qtbot)
    en_modo.aplicar()
    antes = en_modo.sesion.alpha.copy()
    en_modo.pedir_modo("tono")
    en_modo.pedir_modo("quitar_fondo")
    np.testing.assert_array_equal(en_modo.fondo.alpha, antes)
    _pincel(en_modo, "borrar")
    _trazo(en_modo, (50, 50), (60, 50))
    cambiados = np.argwhere(en_modo.fondo.alpha != antes)
    assert len(cambiados) and (cambiados[:, 0] >= 44).all() and (cambiados[:, 0] <= 56).all()
    assert en_modo.aplicar() and en_modo.sesion.alpha[50, 55] == 0.0


def test_cambiar_de_modo_con_pendiente_pregunta(en_modo, qtbot):
    _quitar(en_modo, qtbot)
    preguntas = []
    en_modo.responder_pendiente = lambda modo: preguntas.append(modo) or "aplicar"
    assert en_modo.pedir_modo("tamano")
    assert preguntas == ["quitar_fondo"] and en_modo.sesion.actual.nombre == "Quitar fondo"


def test_ver_original(en_modo):
    en_modo.accion_original.trigger()
    assert en_modo.lienzo.capa.mostrando_antes
    en_modo.pedir_modo("tono")
    assert not en_modo.lienzo.capa.mostrando_antes


def test_e17_encadenar_recorte_fondo_y_tamano(en_modo, qtbot, tmp_path):
    _quitar(en_modo, qtbot)
    en_modo.aplicar()
    en_modo.pedir_modo("tamano")
    en_modo.sesion.tamano(ResizeSettings(50, 50, 300))
    en_modo._documento_cambiado()
    destino = en_modo.exportar_en(tmp_path / "final.png")
    with Image.open(destino) as imagen:
        assert imagen.size == (50, 50) and imagen.mode == "RGBA"
        alfa = np.asarray(imagen)[..., 3]
    assert alfa[0, 0] == 0 and alfa[25, 25] == 255


def test_e18_exportar_para_dtf_desde_editar(en_modo, qtbot, tmp_path):
    from image_studio.core.export import ExportSettings

    _quitar(en_modo, qtbot)
    en_modo.aplicar()
    destino = en_modo.exportar_en(tmp_path / "dtf.png", ExportSettings(alfa_dtf=True))
    with Image.open(destino) as imagen:
        assert set(np.unique(np.asarray(imagen)[..., 3])) <= {0, 255}
    assert "DTF" in en_modo.ultimo_mensaje


def test_exportar_jpg_con_fondo_blanco(en_modo, qtbot, tmp_path):
    from image_studio.core.export import ExportSettings, Fondo

    _quitar(en_modo, qtbot)
    en_modo.aplicar()
    destino = en_modo.exportar_en(tmp_path / "salida", ExportSettings(formato="jpg", fondo=Fondo.BLANCO))
    assert destino.suffix == ".jpg"
    with Image.open(destino) as imagen:
        assert imagen.getpixel((0, 0)) == (255, 255, 255)


def test_e19_pegar_desde_el_portapapeles(herramienta):
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication

    imagen = QImage(30, 20, QImage.Format.Format_RGBA8888)
    imagen.fill(QColor(10, 20, 30, 255))
    QApplication.clipboard().setImage(imagen)
    assert [s.toString() for s in herramienta.accion_pegar.shortcuts()] == ["Ctrl+V"]
    herramienta.accion_pegar.trigger()
    assert herramienta.sesion is not None and herramienta.sesion.forma == (20, 30)


def test_editar_ya_no_ofrece_abrir_en(herramienta):
    assert not hasattr(herramienta, "acciones_abrir_en")


class RemovedorLento(RemovedorFijo):
    """Simula la primera vez: la carga del modelo no aparece en los tiempos internos."""

    def run(self, doc, ajustes, usar_alfa_existente=False):
        time.sleep(0.3)
        return super().run(doc, ajustes, usar_alfa_existente)


def test_la_barra_muestra_el_tiempo_real(qtbot, tmp_path):
    tool = _herramienta(qtbot, RemovedorLento())
    assert tool.abrir(_foto(tmp_path / "foto.png"))
    assert tool.pedir_modo("quitar_fondo")
    _quitar(tool, qtbot)
    segundos = float(tool.ultimo_mensaje.split(" en ")[1].split(" s")[0])
    assert segundos >= 0.3  # los tiempos internos solo suman 0.01 s


def test_entrar_en_fondo_vuelve_a_cargar_el_modelo_descargado(abierta, monkeypatch, qtbot):
    monkeypatch.setattr(EditTool, "_precargar_motor", _PRECARGAR_ORIGINAL)
    cache = abierta._cache
    cache._descargado = lambda modelo: True
    assert not cache.cargado
    assert abierta.pedir_modo("quitar_fondo")
    qtbot.waitUntil(lambda: cache.cargado, timeout=10000)
