"""Interacciones de Semitonos sobre el lienzo (spec-semitonos 9.4 a 9.9)."""

import math

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from image_studio.pipeline.halftone_presets import HalftonePresetStore
from image_studio.tools.halftone.interacciones import (
    ToleranciaInteraccion,
    TonoInteraccion,
    TramaInteraccion,
    lpi_a_radio,
)
from image_studio.tools.halftone.panel import HalftoneTool

IZQ = Qt.MouseButton.LeftButton
NINGUNO = Qt.MouseButton.NoButton
SIN = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def _diseno(ruta, ancho=480, alto=320):
    rgb = np.zeros((alto, ancho, 3), np.uint8)
    rgb[40:280, 40:440, 0] = np.linspace(0, 255, 400).astype(np.uint8)[None, :]
    rgb[120:200, 360:440] = 255
    Image.fromarray(rgb).save(ruta)
    return ruta


@pytest.fixture
def abierta(qtbot, tmp_path):
    tool = HalftoneTool(HalftonePresetStore())
    qtbot.addWidget(tool)
    tool.resize(1100, 700)
    tool.show()
    # Las pruebas suponen la camiseta negra sin quitar el fondo sólido.
    tool.aplicar_preset("Camiseta negra")
    assert tool.abrir(_diseno(tmp_path / "diseño.png"))
    qtbot.waitUntil(lambda: tool.vista_al_dia, timeout=15000)
    return tool


def _en_pantalla(tool, punto_escena: QPointF) -> QPointF:
    return QPointF(tool.lienzo.mapFromScene(punto_escena))


def _raton(tool, tipo, punto: QPointF, boton=IZQ, botones=IZQ, mods=SIN):
    QApplication.sendEvent(tool.lienzo.viewport(), QMouseEvent(tipo, punto, punto, boton, botones, mods))


def _arrastre_de_trama(tool, centro_escena, angulo_final, lpi_final=None, mods=SIN):
    """Presiona en el centro y mueve la manija desde su posición inicial hasta el ángulo pedido."""
    escala = tool.lienzo.escala
    a0 = tool.ajustes_actuales()
    r0 = lpi_a_radio(a0.lpi)
    r1 = lpi_a_radio(lpi_final) if lpi_final is not None else r0
    c = _en_pantalla(tool, centro_escena)
    inicio = c + QPointF(r0 * math.cos(math.radians(a0.angulo)), r0 * math.sin(math.radians(a0.angulo)))
    fin = c + QPointF(r1 * math.cos(math.radians(angulo_final)), r1 * math.sin(math.radians(angulo_final)))
    _raton(tool, QEvent.Type.MouseButtonPress, c, mods=mods)
    _raton(tool, QEvent.Type.MouseMove, c + (fin - inicio), NINGUNO, IZQ, mods=mods)
    return c + (fin - inicio), escala


def test_s31_girar_la_manija_cambia_el_angulo(abierta, qtbot):
    abierta.accion_trama.trigger()
    assert isinstance(abierta.lienzo.interaccion, TramaInteraccion)
    assert abierta.ajustes_actuales().angulo == 22.5
    fin, _ = _arrastre_de_trama(abierta, QPointF(240, 160), 112.5)
    assert abierta.ajustes_actuales().angulo == pytest.approx(112.5, abs=0.3)
    assert "LPI" in abierta.lienzo.interaccion.rotulo.texto
    _raton(abierta, QEvent.Type.MouseButtonRelease, fin, IZQ, NINGUNO)
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    assert abierta.sesion.ajustes.angulo == pytest.approx(112.5, abs=0.3)


def test_shift_ajusta_a_pasos_de_7_5_grados_y_lpi_entero(abierta):
    abierta.accion_trama.trigger()
    _arrastre_de_trama(abierta, QPointF(240, 160), 50.0, lpi_final=47.3, mods=SHIFT)
    a = abierta.ajustes_actuales()
    assert a.angulo % 7.5 == pytest.approx(0, abs=1e-6) and a.angulo == pytest.approx(52.5)
    assert a.lpi == round(a.lpi)


def test_alejar_la_manija_sube_el_lpi(abierta):
    abierta.accion_trama.trigger()
    _arrastre_de_trama(abierta, QPointF(240, 160), 22.5, lpi_final=60)
    assert abierta.ajustes_actuales().lpi == pytest.approx(60, abs=1)


def test_s30_esc_devuelve_la_trama_al_estado_inicial(abierta, qtbot):
    antes = abierta.ajustes_actuales()
    abierta.accion_trama.trigger()
    _arrastre_de_trama(abierta, QPointF(240, 160), 80.0, lpi_final=50)
    assert abierta.ajustes_actuales() != antes
    QApplication.sendEvent(abierta.lienzo, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, SIN))
    assert abierta.ajustes_actuales() == antes
    assert abierta.lienzo.interaccion.rotulo.scene() is None  # la superposición desaparece
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)


def test_doble_clic_vuelve_a_la_trama_del_preset(abierta):
    abierta.control_lpi.setValue(60)
    abierta.control_angulo.setValue(70)
    abierta.accion_trama.trigger()
    c = _en_pantalla(abierta, QPointF(240, 160))
    _raton(abierta, QEvent.Type.MouseButtonDblClick, c)
    a = abierta.ajustes_actuales()
    assert (a.lpi, a.angulo) == (35.0, 22.5)


def test_volver_a_mover_quita_el_modo_de_trama(abierta):
    abierta.accion_trama.trigger()
    abierta.accion_mover.trigger()
    assert abierta.lienzo.interaccion is None
    abierta.accion_proteger.trigger()
    assert abierta.lienzo.pintura_habilitada


ALT = Qt.KeyboardModifier.AltModifier


def _arrastre(tool, dx, dy, mods=SIN, soltar=True):
    c = QPointF(tool.lienzo.viewport().rect().center())
    _raton(tool, QEvent.Type.MouseButtonPress, c, mods=mods)
    _raton(tool, QEvent.Type.MouseMove, c + QPointF(dx, dy), NINGUNO, IZQ, mods=mods)
    if soltar:
        _raton(tool, QEvent.Type.MouseButtonRelease, c + QPointF(dx, dy), IZQ, NINGUNO, mods=mods)


def test_tono_horizontal_alcance_y_vertical_peso(abierta, qtbot):
    abierta.control_alcance.setValue(50)
    abierta.accion_tono.trigger()
    assert isinstance(abierta.lienzo.interaccion, TonoInteraccion)
    _arrastre(abierta, 40, -30, soltar=False)
    a = abierta.ajustes_actuales()
    assert (a.alcance, a.peso) == (60.0, 10.0)
    assert abierta.lienzo.interaccion.rotulo.texto == "Alcance 60% · Peso +10"
    c = QPointF(abierta.lienzo.viewport().rect().center()) + QPointF(40, -30)
    _raton(abierta, QEvent.Type.MouseButtonRelease, c, IZQ, NINGUNO)
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)


def test_tono_funciona_con_su_grupo_plegado(abierta):
    abierta.grupos["Degradado"].set_plegado(True)
    abierta.control_alcance.setValue(50)
    abierta.accion_tono.trigger()
    _arrastre(abierta, 40, -30)
    a = abierta.ajustes_actuales()
    assert (a.alcance, a.peso) == (60.0, 10.0)


def test_tono_con_alt_brillo_y_contraste_y_shift_fino(abierta):
    abierta.control_alcance.setValue(50)
    abierta.accion_tono.trigger()
    _arrastre(abierta, 40, -30, mods=ALT)
    a = abierta.ajustes_actuales()
    assert (a.brillo, a.contraste, a.alcance) == (10.0, 10.0, 50.0)
    _arrastre(abierta, 80, 0, mods=SHIFT)
    assert abierta.ajustes_actuales().alcance == 55.0


def test_tono_respeta_los_limites(abierta):
    abierta.accion_tono.trigger()
    _arrastre(abierta, 400, 0)  # alcance ya está en 100
    assert abierta.ajustes_actuales().alcance == 100.0


def test_s30_esc_devuelve_el_tono(abierta):
    antes = abierta.ajustes_actuales()
    abierta.accion_tono.trigger()
    _arrastre(abierta, -60, -45, soltar=False)
    assert abierta.ajustes_actuales() != antes
    QApplication.sendEvent(abierta.lienzo, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, SIN))
    assert abierta.ajustes_actuales() == antes


def _mover_cursor(tool, punto_escena):
    _raton(tool, QEvent.Type.MouseMove, _en_pantalla(tool, punto_escena), NINGUNO, NINGUNO)


def test_s32_la_lupa_muestra_el_render_bajo_el_cursor(abierta, qtbot):
    # La imagen de prueba es chica: se fuerza un zoom menor que 100% para que la lupa actúe.
    abierta.lienzo.zoom_real()
    abierta.lienzo.zoom(0.5)
    abierta.accion_lupa.setChecked(True)
    _mover_cursor(abierta, QPointF(240, 160))
    lupa = abierta.lupa
    qtbot.waitUntil(lambda: lupa.ultimo is not None, timeout=15000)
    rect, rgba = lupa.ultimo
    x0, y0, x1, y1 = rect
    assert x0 <= 240 < x1 and y0 <= 160 < y1
    _, esperado = abierta.sesion.render(rect)
    np.testing.assert_array_equal(rgba, esperado)
    assert lupa.item.isVisible()


def test_la_lupa_se_oculta_con_zoom_real(abierta, qtbot):
    abierta.accion_lupa.setChecked(True)
    abierta.lienzo.zoom_real()
    abierta.lienzo.zoom(2.0)
    _mover_cursor(abierta, QPointF(240, 160))
    assert not abierta.lupa.item.isVisible()
    abierta.accion_lupa.setChecked(False)
    assert abierta.lupa.item.scene() is None


def test_comparador_en_el_panel(abierta):
    abierta.accion_comparar.setChecked(True)
    assert abierta.lienzo.capa.division == pytest.approx(240.0)
    abierta.accion_comparar.setChecked(False)
    assert abierta.lienzo.capa.division is None


def test_sonda_en_el_panel(abierta, qtbot):
    texto = abierta.texto_sonda(400, 160)  # bloque blanco: sólido
    assert texto.startswith("x 400, y 160 · RGB 255, 255, 255") and "con tinta" in texto
    assert "cobertura 100%" in texto
    assert "sin tinta" in abierta.texto_sonda(5, 5)  # negro de la camiseta
    assert abierta.texto_sonda(-5, 5) == ""
    _mover_cursor(abierta, QPointF(400, 160))
    assert "RGB 255, 255, 255" in abierta.etiqueta_sonda.text()


def test_s34_arrastrar_desde_el_cuentagotas_fija_la_tolerancia(abierta, qtbot):
    from image_studio.core.halftone.cleanup import similar

    abierta.activar_cuentagotas("borrar")
    assert isinstance(abierta.lienzo.interaccion, ToleranciaInteraccion)
    punto = QPointF(200, 160)  # dentro del degradado rojo
    c = _en_pantalla(abierta, punto)
    _raton(abierta, QEvent.Type.MouseButtonPress, c)
    _raton(abierta, QEvent.Type.MouseMove, c + QPointF(36, 0), NINGUNO, IZQ)
    modo = abierta.lienzo.interaccion
    assert modo.rotulo.texto == "Tolerancia 12%"
    rect, mascara = modo.ultimo_resaltado
    # El píxel que queda bajo el clic: con la vista ajustada puede ser el vecino del pedido.
    bajo = abierta.lienzo.mapToScene(c.toPoint())
    color = tuple(int(v) for v in abierta.sesion.rgb[int(bajo.y()), int(bajo.x())])
    x0, y0, x1, y1 = rect
    esperado = similar(abierta.sesion.rgb[y0:y1, x0:x1], color, 12 * 255 / 100)
    np.testing.assert_array_equal(mascara, esperado)
    _raton(abierta, QEvent.Type.MouseButtonRelease, c + QPointF(36, 0), IZQ, NINGUNO)
    ajustes = abierta.ajustes_actuales()
    assert ajustes.tolerancia == 12.0 and ajustes.colores_borrar == (color,)
    assert modo.resaltado.scene() is None and abierta._cuentagotas is None
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    # La limpieza borra exactamente lo resaltado (sin otras opciones de limpieza activas).
    eliminado = abierta.sesion._guardada("limpieza")[1].eliminado
    np.testing.assert_array_equal(eliminado[y0:y1, x0:x1], mascara)


def test_clic_sin_arrastre_conserva_el_comportamiento_del_cuentagotas(abierta):
    abierta.control_tolerancia.setValue(5)
    abierta.activar_cuentagotas("borrar")
    c = _en_pantalla(abierta, QPointF(5, 5))
    _raton(abierta, QEvent.Type.MouseButtonPress, c)
    _raton(abierta, QEvent.Type.MouseButtonRelease, c, IZQ, NINGUNO)
    ajustes = abierta.ajustes_actuales()
    assert ajustes.colores_borrar == ((0, 0, 0),) and ajustes.tolerancia == 5.0


def test_esc_cancela_la_tolerancia_sin_agregar_color(abierta):
    abierta.activar_cuentagotas("borrar")
    c = _en_pantalla(abierta, QPointF(200, 160))
    _raton(abierta, QEvent.Type.MouseButtonPress, c)
    _raton(abierta, QEvent.Type.MouseMove, c + QPointF(30, 0), NINGUNO, IZQ)
    QApplication.sendEvent(abierta.lienzo, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, SIN))
    assert abierta.ajustes_actuales().colores_borrar == ()
    assert abierta._cuentagotas is None
