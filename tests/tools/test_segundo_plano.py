"""Trabajo pesado fuera del hilo de la interfaz: abrir, remuestrear, exportar y revisar (fase 3).

Las imágenes de estas pruebas pasan de PIXELES_EN_HILO (4 MP) para que el camino en segundo
plano sea el que se prueba.
"""

import threading
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from image_studio.core import export as export_mod
from image_studio.core.image_io import ImageDoc
from image_studio.pipeline.halftone_presets import HalftonePresetStore
from image_studio.tools.base import PIXELES_EN_HILO
from image_studio.tools.halftone.panel import HalftoneTool
from image_studio.tools.vectorize.panel import VectorizeTool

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
