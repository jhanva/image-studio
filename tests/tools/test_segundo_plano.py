"""Trabajo pesado fuera del hilo de la interfaz: abrir, remuestrear, exportar y revisar (fase 3).

Las imágenes de estas pruebas pasan de PIXELES_EN_HILO (4 MP) para que el camino en segundo
plano sea el que se prueba.
"""

import threading
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QRectF

from image_studio.core import export as export_mod
from image_studio.core.edit.crop import crop
from image_studio.core.edit.hue_saturation import hue_saturation
from image_studio.core.edit.resize import resize
from image_studio.core.image_io import ImageDoc
from image_studio.pipeline.halftone_presets import HalftonePresetStore
from image_studio.tools.base import PIXELES_EN_HILO
from image_studio.tools.edit.panel import EditTool
from image_studio.tools.halftone.panel import HalftoneTool
from image_studio.tools.vectorize.panel import VectorizeTool
from image_studio.ui.main_window import MainWindow
from image_studio.ui.qt_image import rgba

ANCHO, ALTO = 2400, 1800  # 4,3 MP


def _doc(ruta: Path) -> ImageDoc:
    rgb = np.zeros((ALTO, ANCHO, 3), np.uint8)
    rgb[200:1600, 300:2100, 0] = np.linspace(0, 255, 1800).astype(np.uint8)[None, :]
    rgb[700:1100, 1000:1400] = 255
    return ImageDoc(ruta, rgb, None, (300.0, 300.0), None)


@pytest.fixture
def semitonos(qtbot):
    tool = HalftoneTool(HalftonePresetStore())
    qtbot.addWidget(tool)
    tool.resize(1100, 700)
    tool.show()
    return tool


def _libre(qtbot, tool, timeout=60000):
    qtbot.waitUntil(lambda: not tool.ocupado and tool.vista_al_dia, timeout=timeout)


@pytest.fixture
def frenar_guardado(monkeypatch):
    """Retiene el guardado hasta que la prueba lo suelte: así se cancela con certeza a mitad."""
    soltar = threading.Event()
    original = export_mod.guardar_atomico

    def lento(destino, escribir, cancelado=None):
        soltar.wait(10)
        return original(destino, escribir, cancelado)

    monkeypatch.setattr(export_mod, "guardar_atomico", lento)
    return soltar


def test_abrir_grande_en_semitonos_no_bloquea(semitonos, qtbot, tmp_path):
    assert ANCHO * ALTO >= PIXELES_EN_HILO
    assert semitonos.abrir_documento(_doc(tmp_path / "grande.png"))
    assert semitonos.ocupado and semitonos.sesion is None
    assert semitonos.ultimo_mensaje.startswith("Preparando grande.png")
    assert not semitonos.accion_exportar.isEnabled() and not semitonos.controles.isEnabled()
    _libre(qtbot, semitonos)
    assert semitonos.sesion.forma == (ALTO, ANCHO) and semitonos.controles.isEnabled()


def test_abrir_otra_mientras_se_prepara_descarta_la_primera(semitonos, qtbot, tmp_path):
    semitonos.abrir_documento(_doc(tmp_path / "primera.png"))
    chica = ImageDoc(tmp_path / "chica.png", np.zeros((50, 60, 3), np.uint8), None, None, None)
    assert semitonos.abrir_documento(chica)
    _libre(qtbot, semitonos)
    from PySide6.QtCore import QThreadPool

    QThreadPool.globalInstance().waitForDone(30000)
    qtbot.wait(50)
    assert semitonos.sesion.doc is chica


def test_exportar_semitonos_en_segundo_plano(semitonos, qtbot, tmp_path):
    semitonos.abrir_documento(_doc(tmp_path / "grande.png"))
    _libre(qtbot, semitonos)
    destino = tmp_path / "salida.png"
    assert semitonos.exportar_en_segundo_plano(destino)
    assert semitonos.ocupado and semitonos.ultimo_mensaje.startswith("Exportando salida.png")
    assert not semitonos.exportar_en_segundo_plano(tmp_path / "otra.png")  # una a la vez
    qtbot.waitUntil(lambda: not semitonos.ocupado, timeout=60000)
    assert semitonos.ultimo_mensaje == f"Exportado: salida.png ({ANCHO}x{ALTO} px, 20.32 x 15.24 cm a 300 DPI)"
    with Image.open(destino) as imagen:
        assert imagen.size == (ANCHO, ALTO) and round(imagen.info["dpi"][0]) == 300


def test_cancelar_la_exportacion_no_toca_el_destino(semitonos, qtbot, tmp_path, frenar_guardado):
    semitonos.abrir_documento(_doc(tmp_path / "grande.png"))
    _libre(qtbot, semitonos)
    destino = tmp_path / "salida.png"
    destino.write_bytes(b"anterior")
    assert semitonos.exportar_en_segundo_plano(destino)
    semitonos.accion_cancelar.trigger()  # Esc
    assert not semitonos.ocupado and semitonos.ultimo_mensaje == "Cancelado"
    frenar_guardado.set()
    from PySide6.QtCore import QThreadPool

    QThreadPool.globalInstance().waitForDone(30000)
    assert destino.read_bytes() == b"anterior"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["salida.png"]


def test_exportar_congela_los_ajustes_del_clic(semitonos, qtbot, tmp_path, frenar_guardado):
    semitonos.abrir_documento(_doc(tmp_path / "grande.png"))
    _libre(qtbot, semitonos)
    frenar_guardado.set()
    referencia = semitonos.exportar_en(tmp_path / "referencia.png")
    frenar_guardado.clear()
    destino = tmp_path / "salida.png"
    assert semitonos.exportar_en_segundo_plano(destino)
    assert not semitonos.controles.isEnabled()  # los ajustes no se pueden mover a mitad
    semitonos.control_lpi.setValue(20)  # y si algo los cambia, lo exportado es lo del clic
    frenar_guardado.set()
    qtbot.waitUntil(lambda: not semitonos.ocupado, timeout=60000)
    np.testing.assert_array_equal(np.asarray(Image.open(destino)), np.asarray(Image.open(referencia)))


def test_cambiar_el_ancho_grande_en_segundo_plano_y_cancelarlo(semitonos, qtbot, tmp_path):
    chica = ImageDoc(tmp_path / "chica.png", np.full((600, 800, 3), 200, np.uint8), None, None, None)
    semitonos.abrir_documento(chica)
    _libre(qtbot, semitonos)
    ancho_cm = semitonos.casilla_ancho.value()
    semitonos.casilla_ancho.setValue(60.0)  # 7087 px de ancho: 37 MP
    assert semitonos.ocupado and semitonos.ultimo_mensaje.startswith("Cambiando el ancho")
    assert semitonos.cancelar_trabajo()
    assert semitonos.casilla_ancho.value() == pytest.approx(ancho_cm)
    from PySide6.QtCore import QThreadPool

    QThreadPool.globalInstance().waitForDone(60000)
    qtbot.wait(50)
    assert semitonos.sesion.forma == (600, 800)  # el remuestreo cancelado no se instaló
    semitonos.casilla_ancho.setValue(20.0)  # 2362 x 1772: 4,2 MP
    _libre(qtbot, semitonos)
    assert semitonos.sesion.forma[1] == 2362 and semitonos._datos.shape[:2] == semitonos.sesion.forma


def test_ancho_que_no_cabe_vuelve_atras(semitonos, qtbot, tmp_path, monkeypatch):
    from image_studio.core import memoria
    from image_studio.core.memoria import EstadoMemoria

    chica = ImageDoc(tmp_path / "chica.png", np.full((600, 800, 3), 200, np.uint8), None, None, None)
    semitonos.abrir_documento(chica)
    _libre(qtbot, semitonos)
    ancho_cm = semitonos.casilla_ancho.value()
    monkeypatch.setattr(memoria, "estado_memoria", lambda: EstadoMemoria(2**29, 2**29))
    semitonos.casilla_ancho.setValue(500.0)
    qtbot.waitUntil(lambda: not semitonos.ocupado, timeout=30000)
    assert semitonos.ultimo_mensaje.startswith("No hay memoria suficiente para un ancho de 500")
    assert semitonos.casilla_ancho.value() == pytest.approx(ancho_cm)


# --- Vectorizar ---


@pytest.fixture
def vectorizar(qtbot):
    tool = VectorizeTool()
    qtbot.addWidget(tool)
    tool.resize(1100, 700)
    tool.show()
    return tool


def test_abrir_y_exportar_vector_en_segundo_plano(vectorizar, qtbot, tmp_path):
    assert vectorizar.abrir_documento(_doc(tmp_path / "logo.png"))
    assert vectorizar.ocupado and vectorizar.sesion is None
    _libre(qtbot, vectorizar)
    for nombre in ("logo.svg", "logo.png"):
        assert vectorizar.exportar_en_segundo_plano(tmp_path / nombre)
        assert vectorizar.ocupado
        qtbot.waitUntil(lambda: not vectorizar.ocupado, timeout=60000)
        assert (tmp_path / nombre).exists()
    assert "PNG guardado" in vectorizar.ultimo_mensaje and "cm a 300 DPI" in vectorizar.ultimo_mensaje


def test_revisar_finos_grande_en_segundo_plano(vectorizar, qtbot, tmp_path):
    chica = ImageDoc(tmp_path / "logo.png", np.full((300, 300, 3), 20, np.uint8), None, None, None)
    chica.rgb[:10] = 245
    vectorizar.abrir_documento(chica)
    _libre(qtbot, vectorizar)
    vectorizar.casilla_ancho.setValue(25.0)  # 2953 px: 8,7 MP a tamaño de impresión
    vectorizar.revision.accion_finos.setChecked(True)
    assert vectorizar.revision.calculando
    qtbot.waitUntil(lambda: not vectorizar.revision.calculando, timeout=60000)
    assert vectorizar.revision.finos is not None and vectorizar.revision.finos.trazos.shape == (2953, 2953)


def test_preparar_la_imagen_no_se_cancela_con_esc(semitonos, qtbot, tmp_path):
    semitonos.abrir_documento(_doc(tmp_path / "grande.png"))
    semitonos.accion_cancelar.trigger()
    assert semitonos.ocupado  # el modo quedaría sin imagen
    _libre(qtbot, semitonos)
    assert semitonos.sesion is not None


# --- Editar: aplicar un ajuste ---


def _con_alfa(ruta: Path) -> ImageDoc:
    doc = _doc(ruta)
    doc.alpha = np.tile(np.linspace(0, 1, ANCHO, dtype=np.float32), (ALTO, 1))
    return doc


@pytest.fixture
def editar(qtbot, tmp_path):
    tool = EditTool()
    qtbot.addWidget(tool)
    tool.resize(1100, 700)
    tool.show()
    assert tool.abrir_documento(_con_alfa(tmp_path / "grande.png"))
    return tool


def _ajustar(tool, modo: str):
    """Deja un ajuste pendiente en ese modo y devuelve el RGB y el alfa que debe dar aplicarlo."""
    assert tool.pedir_modo(modo)
    rgb, alfa = tool.sesion.rgb, tool.sesion.alpha
    if modo == "recortar":
        tool.recorte.set_marco(QRectF(200, 200, 2000, 1400), 5.0)
        return crop(rgb, alfa, tool.ajustes_recorte())
    if modo == "tono":
        tool.panel_tono.control_saturacion.setValue(-60)
        return hue_saturation(rgb, tool.panel_tono.ajustes()), alfa
    tool.panel_tamano.fijar_px(1200)
    return resize(rgb, alfa, 1200, 900)


def _aplicado(qtbot, tool):
    qtbot.waitUntil(lambda: not tool.ocupado, timeout=60000)


@pytest.mark.parametrize("modo", ["recortar", "tono", "tamano"])
def test_aplicar_grande_no_bloquea_y_da_lo_mismo(editar, qtbot, modo):
    rgb, alfa = _ajustar(editar, modo)
    assert editar.aplicar()
    assert editar.ocupado and editar.sesion.actual.nombre == "Abrir"
    assert editar.ultimo_mensaje.startswith("Aplicando ")
    assert not editar.aplicar()  # una a la vez
    _aplicado(qtbot, editar)
    np.testing.assert_array_equal(editar.sesion.rgb, rgb)
    np.testing.assert_array_equal(editar.sesion.alpha, alfa)
    np.testing.assert_array_equal(editar._datos, rgba(rgb, alfa))
    assert len(editar.sesion.pasos) == 2 and not editar.hay_pendiente
    assert " ms" in editar.ultimo_mensaje


def test_ampliar_mucho_una_imagen_chica_no_bloquea(editar, qtbot, tmp_path):
    chica = ImageDoc(tmp_path / "chica.png", np.full((60, 80, 3), 90, np.uint8), None, None, None)
    assert editar.abrir_documento(chica) and editar.pedir_modo("tamano")
    editar.panel_tamano.fijar_px(4000)  # 12 MP
    assert editar.aplicar() and editar.ocupado
    _aplicado(qtbot, editar)
    assert editar.sesion.forma == (3000, 4000)


def test_cambiar_de_modo_espera_a_que_se_aplique(editar, qtbot):
    rgb, alfa = _ajustar(editar, "tono")
    editar.responder_pendiente = lambda modo: "aplicar"
    assert not editar.pedir_modo("quitar_fondo")  # todavía no: primero se aplica
    assert editar.ocupado and editar.modo == "tono" and editar.acciones_modo["tono"].isChecked()
    qtbot.waitUntil(lambda: editar.modo == "quitar_fondo", timeout=60000)
    assert not editar.ocupado and editar.acciones_modo["quitar_fondo"].isChecked()
    np.testing.assert_array_equal(editar.sesion.rgb, rgb)
    np.testing.assert_array_equal(editar.fondo.rgb, rgb)
    np.testing.assert_array_equal(editar._datos, rgba(rgb, alfa))


@pytest.mark.parametrize("error", [ValueError("no se puede"), MemoryError("no hay memoria")])
def test_si_aplicar_falla_no_se_cambia_de_modo_ni_se_pierde_el_ajuste(editar, qtbot, monkeypatch, error):
    _ajustar(editar, "tono")
    editar.responder_pendiente = lambda modo: "aplicar"

    def fallar(*_):
        raise error

    monkeypatch.setattr("image_studio.pipeline.edit_session.hue_saturation", fallar)
    assert not editar.pedir_modo("tamano")
    _aplicado(qtbot, editar)
    assert str(error) in editar.ultimo_mensaje and "ValueError" not in editar.ultimo_mensaje
    qtbot.wait(50)
    assert editar.modo == "tono" and editar.hay_pendiente and len(editar.sesion.pasos) == 1


@pytest.mark.parametrize("destino", ["tamano", "semitonos"])
def test_la_ventana_cambia_de_modo_al_terminar_de_aplicar(qtbot, tmp_path, destino):
    tool = EditTool()
    tool.responder_pendiente = lambda modo: "aplicar"
    ventana = MainWindow(tool, HalftoneTool(HalftonePresetStore()), VectorizeTool())
    qtbot.addWidget(ventana)
    ventana.show()
    assert tool.abrir_documento(_con_alfa(tmp_path / "grande.png"))
    _ajustar(tool, "recortar")
    ventana._accion_modo(destino)
    assert ventana.modo == "recortar" and ventana.acciones_modo["recortar"].isChecked()
    qtbot.waitUntil(lambda: ventana.modo == destino, timeout=60000)
    assert ventana.acciones_modo[destino].isChecked() and tool.sesion.forma == (1400, 2000)
    if destino == "semitonos":
        assert ventana.actual() is ventana.salidas["semitonos"]
        _libre(qtbot, ventana.actual())
        assert ventana.actual().sesion.doc.size == (2000, 1400)
    else:
        assert tool.modo == "tamano" and tool.panel_tamano.px == (2000, 1400)


def test_deshacer_y_entrar_en_fondo_dejan_la_vista_exacta(editar, qtbot):
    inicial = rgba(editar.sesion.rgb, editar.sesion.alpha)
    rgb, alfa = _ajustar(editar, "tono")
    qtbot.waitUntil(lambda: editar.vista_al_dia, timeout=30000)  # la vista muestra el ajuste
    editar.responder_pendiente = lambda modo: "descartar"
    assert editar.pedir_modo("quitar_fondo")
    np.testing.assert_array_equal(editar._datos, inicial)
    editar.pedir_modo("tono")
    _ajustar(editar, "tono")
    editar.aplicar()
    _aplicado(qtbot, editar)
    for _ in range(2):
        editar.deshacer()
        np.testing.assert_array_equal(editar._datos, inicial)
        np.testing.assert_array_equal(editar._antes.datos, inicial)
        editar.rehacer()
        np.testing.assert_array_equal(editar._datos, rgba(rgb, alfa))
        np.testing.assert_array_equal(editar._antes.datos, rgba(rgb, alfa))
