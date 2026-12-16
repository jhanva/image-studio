"""Revisiones de halo y de líneas finas sobre el lienzo (spec 12.4 y 12.5)."""

import numpy as np
import pytest

from image_studio.pipeline.preferencias import Preferencias
from image_studio.ui.canvas.revision import FONDO_HALO, RevisionDtf, texto_finos, texto_halo
from image_studio.ui.canvas.view import CanvasView
from image_studio.ui.qt_image import RgbaBuffer


def _alfa_con_borde_suave():
    alpha = np.zeros((120, 160), np.float32)
    alpha[30:90, 40:120] = 1.0
    alpha[29, 40:120] = 0.5  # una fila semitransparente: 80 píxeles
    return alpha


@pytest.fixture
def revision(qtbot):
    vista = CanvasView()
    qtbot.addWidget(vista)
    vista.resize(400, 300)
    vista.show()
    alpha = _alfa_con_borde_suave()
    vista._buffer = RgbaBuffer(np.zeros((120, 160, 3), np.uint8), alpha)
    vista.set_images(vista._buffer.imagen, vista._buffer.imagen)
    revision = RevisionDtf(vista, Preferencias())
    revision.datos = alpha
    revision.fuente_halo = lambda: (revision.datos, revision.datos.shape)
    revision.fuente_finos = lambda: (revision.datos, revision.datos.shape, 300.0)
    return revision


def test_v31_halo_resalta_sin_cambiar_la_imagen(revision):
    antes = revision.datos.copy()
    textos = []
    revision.cambio.connect(textos.append)
    revision.accion_halo.setChecked(True)
    assert revision.cantidad_halo == 80
    assert revision.capa.imagen is not None and revision.capa.imagen.size().toTuple() == (160, 120)
    assert revision.capa.imagen.pixelColor(60, 29).alpha() == 255
    assert revision.capa.imagen.pixelColor(60, 60).alpha() == 0
    assert revision.lienzo.fondo == FONDO_HALO
    assert "80 píxeles semitransparentes" in textos[-1]
    revision.accion_halo.setChecked(False)
    assert revision.capa.imagen is None and revision.lienzo.fondo is None
    np.testing.assert_array_equal(revision.datos, antes)


def test_halo_devuelve_el_fondo_que_habia(revision):
    from PySide6.QtGui import QColor

    revision.lienzo.set_fondo(QColor(10, 200, 30))
    revision.accion_halo.setChecked(True)
    revision.accion_halo.setChecked(False)
    assert revision.lienzo.fondo == QColor(10, 200, 30)


def test_finos_resaltan_trazos_y_huecos(revision):
    alpha = np.zeros((240, 300), np.float32)
    alpha[20:220, 40:46] = 1.0  # trazo de 0,51 mm
    alpha[20:220, 100:160] = 1.0
    alpha[20:220, 166:260] = 1.0  # hueco de 0,51 mm
    revision.datos = alpha
    revision.accion_finos.setChecked(True)
    assert revision.finos.trazos[100, 40:46].all() and revision.finos.huecos[100, 160:166].all()
    assert "trazo más fino 0.47 mm" in revision.texto and "hueco más angosto 0.47 mm" in revision.texto


def test_v33_el_minimo_se_recuerda(revision):
    revision.spin_minimo.setValue(1.3)
    assert Preferencias().minimo_fino_mm == 1.3
    otra = RevisionDtf(revision.lienzo, Preferencias())
    assert otra.minimo_mm == 1.3


def test_cambiar_el_minimo_recalcula(revision):
    alpha = np.zeros((240, 300), np.float32)
    alpha[20:220, 40:52] = 1.0  # 1,02 mm
    revision.datos = alpha
    revision.accion_finos.setChecked(True)
    assert not revision.finos.hay
    revision.spin_minimo.setValue(1.5)
    assert revision.finos.hay


def test_textos():
    assert texto_halo(0) == "Halo: sin píxeles semitransparentes"
    assert texto_finos(None, None, 0.8) == "Líneas finas: nada bajo 0.8 mm"
    assert texto_finos(0.5, None, 0.8) == "Líneas finas bajo 0.8 mm: trazo más fino 0.50 mm"


def test_revision_grande_corre_en_segundo_plano_y_solo_cuenta_la_ultima(revision, qtbot):
    grande = np.zeros((2100, 2000), np.float32)
    grande[100:200, 100:300] = 0.5  # 20000 semitransparentes
    revision.datos = grande
    revision.accion_halo.setChecked(True)
    assert revision.calculando
    revision.datos = _alfa_con_borde_suave()
    revision.refrescar()  # el pedido nuevo (chico, en el acto) deja sin efecto el anterior
    assert not revision.calculando and revision.cantidad_halo == 80
    from PySide6.QtCore import QThreadPool

    QThreadPool.globalInstance().waitForDone(30000)
    qtbot.wait(50)
    assert revision.cantidad_halo == 80
    revision.datos = grande
    revision.refrescar()
    qtbot.waitUntil(lambda: not revision.calculando, timeout=30000)
    assert revision.cantidad_halo == 20000 and revision.capa.imagen.size().toTuple() == (2000, 2100)
