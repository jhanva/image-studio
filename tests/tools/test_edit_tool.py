"""Herramienta Editar: modos, interacciones sobre el lienzo, historial y salida (spec-editar)."""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QMouseEvent
from PySide6.QtWidgets import QApplication

from image_studio.core.edit.crop import straighten_angle
from image_studio.core.edit.settings import Gama, ResizeSettings, Unidad
from image_studio.core.image_io import ImageDoc
from image_studio.tools.edit.panel import EditTool, TonoInteraccion, matiz_de
from image_studio.tools.edit.recortar import RecorteInteraccion

IZQ = Qt.MouseButton.LeftButton
NINGUNO = Qt.MouseButton.NoButton
SIN = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier
ROJO = (220, 30, 30)
AZUL = (30, 40, 220)


def _rgb(ancho=240, alto=160):
    rgb = np.full((alto, ancho, 3), 128, np.uint8)
    rgb[20:80, 20:100] = ROJO
    rgb[90:140, 140:220] = AZUL
    return rgb


def _doc(ancho=240, alto=160, dpi=(300.0, 300.0)):
    return ImageDoc(Path("foto.png"), _rgb(ancho, alto), None, dpi, None)


@pytest.fixture
def tool(qtbot):
    herramienta = EditTool()
    qtbot.addWidget(herramienta)
    herramienta.resize(1200, 760)
    herramienta.show()
    assert herramienta.abrir_documento(_doc())
    return herramienta


def _pantalla(tool, punto: QPointF) -> QPointF:
    return QPointF(tool.lienzo.mapFromScene(punto))


def _raton(tool, tipo, punto_escena: QPointF, boton=IZQ, botones=IZQ, mods=SIN):
    p = _pantalla(tool, punto_escena)
    QApplication.sendEvent(tool.lienzo.viewport(), QMouseEvent(tipo, p, p, boton, botones, mods))


def _arrastrar(tool, desde: QPointF, hasta: QPointF, mods=SIN, soltar=True):
    _raton(tool, QEvent.Type.MouseButtonPress, desde, mods=mods)
    _raton(tool, QEvent.Type.MouseMove, (desde + hasta) / 2, NINGUNO, IZQ, mods=mods)
    _raton(tool, QEvent.Type.MouseMove, hasta, NINGUNO, IZQ, mods=mods)
    if soltar:
        _raton(tool, QEvent.Type.MouseButtonRelease, hasta, IZQ, NINGUNO, mods=mods)


def _nombres(tool):
    return [tool.historial.item(i).text() for i in range(tool.historial.count())]


# --- documento y estado ---


def test_abrir_muestra_el_recorte_el_historial_y_el_estado(tool):
    assert tool.modo == "recortar" and isinstance(tool.lienzo.interaccion, RecorteInteraccion)
    assert _nombres(tool) == ["Abrir"]
    assert tool.recorte.rect == QRectF(0, 0, 240, 160)
    assert not tool.hay_pendiente and not tool.boton_aplicar.isEnabled()
    texto = tool.etiqueta_estado.text()
    assert "240 x 160 px" in texto and "2.03 x 1.35 cm a 300 DPI" in texto and "MP" in texto


def test_sin_imagen_no_hay_nada_que_aplicar(qtbot):
    herramienta = EditTool()
    qtbot.addWidget(herramienta)
    assert not herramienta.aplicar()
    assert not herramienta.accion_exportar.isEnabled()


# --- recortar ---


def test_e1_recortar_con_los_campos_y_aplicar(tool):
    p = tool.panel_recorte
    p.caja_x.setValue(20)
    p.caja_y.setValue(20)
    p.caja_ancho.setValue(80)
    p.caja_alto.setValue(60)
    assert tool.recorte.rect == QRectF(20, 20, 80, 60)
    assert tool.hay_pendiente and tool.boton_aplicar.isEnabled()
    assert "recorte 80 x 60 px" in tool.etiqueta_estado.text()
    assert tool.aplicar()
    assert tool.sesion.forma == (60, 80)
    assert (tool.sesion.rgb == ROJO).all()
    assert _nombres(tool) == ["Abrir", "Recortar"]
    # El marco vuelve a cubrir la imagen nueva.
    assert tool.recorte.rect == QRectF(0, 0, 80, 60) and not tool.hay_pendiente


def test_arrastrar_manija_mover_y_esc(tool):
    _arrastrar(tool, QPointF(240, 160), QPointF(200, 120))  # esquina inferior derecha
    assert tool.recorte.rect == QRectF(0, 0, 200, 120)
    assert tool.panel_recorte.caja_ancho.value() == 200
    _arrastrar(tool, QPointF(100, 60), QPointF(120, 80))  # dentro: mover
    assert tool.recorte.rect == QRectF(20, 20, 200, 120)
    _arrastrar(tool, QPointF(100, 60), QPointF(400, 400))  # no sale de la imagen
    assert tool.recorte.rect == QRectF(40, 40, 200, 120)
    # Esc durante el gesto vuelve al inicio del gesto, sin cancelar el recorte.
    _arrastrar(tool, QPointF(100, 60), QPointF(80, 50), soltar=False)
    tool.accion_cancelar.trigger()
    assert tool.recorte.rect == QRectF(40, 40, 200, 120)
    tool.accion_cancelar.trigger()  # sin gesto: cancela el ajuste
    assert tool.recorte.rect == QRectF(0, 0, 240, 160)


def test_shift_mantiene_la_proporcion_y_alt_escala_desde_el_centro(tool):
    _arrastrar(tool, QPointF(240, 160), QPointF(180, 150), mods=Qt.KeyboardModifier.ShiftModifier)
    r = tool.recorte.rect
    assert r.width() / r.height() == pytest.approx(1.5, abs=0.01) and r.topLeft() == QPointF(0, 0)
    tool.cancelar()
    _arrastrar(tool, QPointF(240, 80), QPointF(220, 80), mods=Qt.KeyboardModifier.AltModifier)
    assert tool.recorte.rect == QRectF(20, 0, 200, 160)


def test_arrastrar_fuera_gira_y_la_vista_gira_la_capa(tool):
    tool.panel_recorte.caja_x.setValue(40)
    tool.panel_recorte.caja_y.setValue(40)
    tool.panel_recorte.caja_ancho.setValue(160)
    tool.panel_recorte.caja_alto.setValue(80)
    c = tool.recorte.rect.center()
    _arrastrar(tool, QPointF(c.x() + 100, c.y() - 70), QPointF(c.x() + 100, c.y() - 50))
    assert tool.recorte.angulo > 5
    assert tool.lienzo.capa.rotation() == pytest.approx(tool.recorte.angulo)
    assert tool.panel_recorte.control_angulo.value() == pytest.approx(round(tool.recorte.angulo, 1), abs=0.051)


def test_el_recorte_aplicado_coincide_con_la_vista_girada(tool):
    """Lo que se ve dentro del marco con la capa girada es lo que queda al aplicar."""
    rgb = np.zeros((160, 240, 3), np.uint8)
    rgb[30:34, 150:154] = (255, 255, 255)
    tool.abrir_documento(ImageDoc(Path("p.png"), rgb, None, (300.0, 300.0), None))
    tool.panel_recorte.control_angulo.setValue(30)
    rect = QRectF(tool.recorte.rect)
    punto = tool.lienzo.capa.mapToScene(QPointF(152, 32))  # dónde se ve el punto blanco
    tool.aplicar()
    x, y = punto.x() - rect.left(), punto.y() - rect.top()
    zona = tool.sesion.rgb[int(y) - 2 : int(y) + 3, int(x) - 2 : int(x) + 3]
    assert zona.max() > 200


def test_e3_enderezar_con_una_linea(tool):
    tool.panel_recorte.boton_enderezar.setChecked(True)
    assert tool.recorte.enderezando
    angulo = np.radians(5)
    p0, p1 = QPointF(20, 80), QPointF(20 + 200 * np.cos(angulo), 80 + 200 * np.sin(angulo))
    _arrastrar(tool, p0, p1)
    # Los extremos pasan por píxeles enteros de la pantalla: se compara con los puntos recibidos.
    r0, r1 = (tool.lienzo.mapToScene(_pantalla(tool, p).toPoint()) for p in (p0, p1))
    esperado = straighten_angle((r0.x(), r0.y()), (r1.x(), r1.y()))
    assert esperado == pytest.approx(-5, abs=0.5)
    assert tool.recorte.angulo == pytest.approx(esperado, abs=1e-6)
    assert not tool.panel_recorte.boton_enderezar.isChecked() and not tool.recorte.enderezando


def test_proporcion_1_1_e_intercambiar(tool):
    p = tool.panel_recorte
    p.combo_proporcion.setCurrentText("1:1")
    assert tool.recorte.rect.width() == pytest.approx(tool.recorte.rect.height())
    p.combo_proporcion.setCurrentText("Personalizada")
    p.prop_ancho.setValue(1)
    p.prop_alto.setValue(2)
    r = tool.recorte.rect
    assert r.width() / r.height() == pytest.approx(0.5, abs=0.01)
    p.boton_intercambiar.click()
    r = tool.recorte.rect
    assert r.width() / r.height() == pytest.approx(2.0, abs=0.01)


def test_e4_medida_de_impresion(tool):
    p = tool.panel_recorte
    p.casilla_medida.setChecked(True)
    p.medida_ancho.setValue(10)
    p.medida_alto.setValue(15)
    r = tool.recorte.rect
    assert r.width() / r.height() == pytest.approx(10 / 15, abs=0.01)
    assert tool.hay_pendiente
    tool.aplicar()
    assert tool.sesion.forma == (1772, 1181) and tool.sesion.dpi == 300.0


def test_doble_clic_dentro_aplica(tool):
    tool.panel_recorte.caja_ancho.setValue(100)
    p = _pantalla(tool, QPointF(50, 50))
    QApplication.sendEvent(
        tool.lienzo.viewport(), QMouseEvent(QEvent.Type.MouseButtonDblClick, p, p, IZQ, IZQ, SIN)
    )
    assert tool.sesion.forma == (160, 100)


# --- tono y saturación ---


def _modo_tono(tool):
    tool.acciones_modo["tono"].trigger()
    assert tool.modo == "tono" and tool.pila.currentIndex() == 1


def test_e5_tono_vista_previa_y_aplicar(tool, qtbot):
    _modo_tono(tool)
    assert tool.lienzo.interaccion is None
    tool.panel_tono.control_saturacion.setValue(-100)
    assert tool.hay_pendiente
    qtbot.waitUntil(lambda: tool.vista_al_dia and not tool.calculando, timeout=15000)
    vista = tool._datos[..., :3]
    assert (vista[..., 0] == vista[..., 1]).all()
    assert (tool.sesion.rgb == _rgb()).all()  # la vista previa no aplica
    tool.aplicar()
    assert (tool.sesion.rgb[..., 0] == tool.sesion.rgb[..., 2]).all()
    assert _nombres(tool) == ["Abrir", "Tono y saturación"]
    assert tool.panel_tono.ajustes().es_neutro


def test_e6_gama_rojos_y_cancelar(tool, qtbot):
    _modo_tono(tool)
    tool.panel_tono.elegir_gama(Gama.ROJOS)
    tool.panel_tono.control_saturacion.setValue(-100)
    qtbot.waitUntil(lambda: tool.vista_al_dia and not tool.calculando, timeout=15000)
    rojo, azul = tool._datos[50, 50, :3], tool._datos[100, 180, :3]
    assert rojo[0] == rojo[1] == rojo[2]
    assert tuple(azul) == AZUL
    tool.cancelar()
    assert not tool.hay_pendiente and tuple(tool._datos[50, 50, :3]) == ROJO
    assert tool.panel_tono.gama is Gama.TODOS


def test_colorear(tool, qtbot):
    _modo_tono(tool)
    tool.panel_tono.casilla_colorear.setChecked(True)
    assert tool.hay_pendiente and not tool.panel_tono.control_tono.isEnabled()
    tool.panel_tono.control_c_tono.setValue(240)
    tool.aplicar()
    r, g, b = (int(v) for v in tool.sesion.rgb[50, 50])
    assert b > r and b > g


def test_ajuste_sobre_la_imagen_y_esc(tool, qtbot):
    _modo_tono(tool)
    tool.panel_tono.botones_imagen["ajustar"].setChecked(True)
    assert isinstance(tool.lienzo.interaccion, TonoInteraccion)
    escala = tool.lienzo.escala
    _arrastrar(tool, QPointF(50, 50), QPointF(50 + 40 / escala, 50))  # 40 px de pantalla: +20
    assert tool.panel_tono.gama is Gama.ROJOS
    assert tool.panel_tono.ajustes().ajuste(Gama.ROJOS)[1] == pytest.approx(20)
    _arrastrar(tool, QPointF(180, 110), QPointF(180 + 20 / escala, 110), mods=CTRL)
    assert tool.panel_tono.gama is Gama.AZULES
    assert tool.panel_tono.ajustes().ajuste(Gama.AZULES)[0] == pytest.approx(10)
    # Esc durante el gesto vuelve a los ajustes del inicio.
    _arrastrar(tool, QPointF(180, 110), QPointF(180 + 60 / escala, 110), soltar=False)
    assert tool.panel_tono.ajustes().ajuste(Gama.AZULES)[1] == pytest.approx(30)
    tool.accion_cancelar.trigger()
    assert tool.panel_tono.ajustes().ajuste(Gama.AZULES)[1] == 0
    assert tool.panel_tono.ajustes().ajuste(Gama.ROJOS)[1] == pytest.approx(20)
    qtbot.waitUntil(lambda: tool.vista_al_dia and not tool.calculando, timeout=15000)


def test_cuentagotas_de_la_gama(tool):
    _modo_tono(tool)
    tool.panel_tono.botones_imagen["tomar"].setChecked(True)
    assert tool.tono.modo == "tomar"
    _raton(tool, QEvent.Type.MouseButtonPress, QPointF(180, 110))
    assert tool.panel_tono.gama is Gama.AZULES
    centro, ancho = tool.panel_tono.ajustes().rango(Gama.AZULES)
    assert centro == pytest.approx(237.4, abs=1) and ancho == 30
    cian = np.array([30, 200, 220], np.uint8)
    matiz = matiz_de(cian)  # 186.3
    tool.cuentagotas_tono("agregar", cian)
    centro, ancho = tool.panel_tono.ajustes().rango(Gama.AZULES)
    assert centro - ancho == pytest.approx(matiz, abs=0.5) and centro + ancho == pytest.approx(267.4, abs=1)
    tool.cuentagotas_tono("quitar", cian)
    centro, ancho = tool.panel_tono.ajustes().rango(Gama.AZULES)
    assert centro - ancho > matiz + 30 and centro + ancho == pytest.approx(267.4, abs=1)
    tool.cuentagotas_tono("tomar", np.array([128, 128, 128], np.uint8))  # gris: se queda la gama
    assert tool.panel_tono.gama is Gama.AZULES


def test_barra_de_matices_mueve_el_rango(tool):
    _modo_tono(tool)
    tool.panel_tono.elegir_gama(Gama.VERDES)
    tool.panel_tono.barra.rango_cambiado.emit(150.0, 40.0)
    assert tool.panel_tono.ajustes().rango(Gama.VERDES) == (150.0, 40.0)


# --- cambiar de modo con un ajuste pendiente ---


@pytest.mark.parametrize("respuesta, modo, pasos", [("cancelar", "tono", 1), ("descartar", "tamano", 1), ("aplicar", "tamano", 2)])
def test_cambiar_de_modo_con_un_ajuste_sin_aplicar(tool, respuesta, modo, pasos):
    _modo_tono(tool)
    tool.panel_tono.control_tono.setValue(30)
    preguntas = []
    tool.responder_pendiente = lambda m: preguntas.append(m) or respuesta
    tool.acciones_modo["tamano"].trigger()
    assert preguntas == ["tono"]
    assert tool.modo == modo and tool.acciones_modo[modo].isChecked()
    assert len(tool.sesion.pasos) == pasos


def test_cambiar_de_modo_sin_pendiente_no_pregunta(tool):
    tool.responder_pendiente = lambda m: pytest.fail("no debía preguntar")
    tool.acciones_modo["tamano"].trigger()
    assert tool.modo == "tamano" and tool.lienzo.interaccion is None
    assert tool.lienzo.capa.rotation() == 0


# --- tamaño de imagen ---


def test_e9_tamano_en_cm_con_la_cadena(qtbot):
    tool = EditTool()
    qtbot.addWidget(tool)
    tool.abrir_documento(_doc(1181, 1671))
    tool.acciones_modo["tamano"].trigger()
    p = tool.panel_tamano
    p.set_unidad(Unidad.CM)
    assert p.caja_ancho.value() == pytest.approx(10.0, abs=0.01)
    assert p.caja_alto.value() == pytest.approx(14.15, abs=0.01)
    p.caja_ancho.setValue(20)
    assert p.px == (2362, 3342)
    assert p.aviso.isVisibleTo(p)  # 200%: aviso de ampliación
    assert "2362 x 3342 px" in p.etiqueta_resultado.text()
    assert "nuevo tamaño 2362 x 3342 px" in tool.etiqueta_estado.text()
    tool.aplicar()  # 7,9 MP: en segundo plano
    qtbot.waitUntil(lambda: not tool.ocupado, timeout=30000)
    assert tool.sesion.forma == (3342, 2362)


def test_tamano_en_porcentaje_y_aviso_al_ampliar(tool):
    tool.acciones_modo["tamano"].trigger()
    p = tool.panel_tamano
    p.set_unidad(Unidad.PORCENTAJE)
    assert p.caja_ancho.value() == pytest.approx(100)
    p.caja_ancho.setValue(50)
    assert p.px == (120, 80) and not p.aviso.isVisibleTo(p)
    p.caja_ancho.setValue(200)
    assert p.px == (480, 320) and p.aviso.isVisibleTo(p)
    p.casilla_cadena.setChecked(False)
    p.caja_alto.setValue(100)
    assert p.px == (480, 160)


def test_e8_sin_remuestrear_solo_cambia_la_resolucion(tool):
    tool.acciones_modo["tamano"].trigger()
    p = tool.panel_tamano
    p.casilla_remuestrear.setChecked(False)
    assert not p.combo_metodo.isEnabled() and not p.caja_ancho.isEnabled()
    p.caja_resolucion.setValue(150)
    assert p.px == (240, 160) and p.dpi == 150
    p.set_unidad(Unidad.CM)
    assert p.caja_ancho.value() == pytest.approx(4.06, abs=0.01)  # el doble que a 300 DPI
    p.caja_ancho.setValue(2.032)  # sin remuestrear, la medida física cambia la resolución
    assert p.dpi == pytest.approx(300, abs=0.5) and p.px == (240, 160)
    p.caja_resolucion.setValue(150)
    antes = tool.sesion.rgb.copy()
    tool.aplicar()
    np.testing.assert_array_equal(tool.sesion.rgb, antes)
    assert tool.sesion.dpi == 150 and "a 150 DPI" in tool.etiqueta_estado.text()


def test_resolucion_en_pixeles_por_centimetro(tool):
    tool.acciones_modo["tamano"].trigger()
    p = tool.panel_tamano
    p.combo_resolucion.setCurrentIndex(1)
    assert p.caja_resolucion.value() == pytest.approx(118.11, abs=0.01)


def test_medida_rapida_y_medida_guardada(tool, tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGE_STUDIO_CONFIG_DIR", str(tmp_path))
    tool.acciones_modo["tamano"].trigger()
    p = tool.panel_tamano
    p.aplicar_medida("10 x 15 cm")  # imagen horizontal: 15 x 10 cm que la contenga
    assert p.dpi == 300 and p.px == (1772, 1181)
    p.aplicar_medida("Pecho de camiseta (28 cm de ancho)")
    assert p.px[0] == 3307
    from image_studio.tools.edit.controles import guardar_medida, medidas_guardadas

    guardar_medida("Gorra", 10.0, 5.0)
    assert medidas_guardadas() == {"Gorra": [10.0, 5.0]}
    p._recargar_medidas()
    assert p.combo_medidas.findText("Gorra") >= 0
    p.aplicar_medida("Gorra")  # cabe en 10 x 5 cm sin deformarse
    assert p.px == (886, 591)


def test_tamano_sin_techo(tool, qtbot):
    tool.acciones_modo["tamano"].trigger()
    tool.panel_tamano.fijar_px(12000)  # 12000 x 8000: 96 MP
    assert tool.boton_aplicar.isEnabled()
    assert tool.aplicar()
    qtbot.waitUntil(lambda: not tool.ocupado, timeout=60000)
    assert tool.sesion.forma == (8000, 12000)


# --- historial y salida ---


def test_deshacer_rehacer_e_historial(tool):
    tool.panel_recorte.caja_ancho.setValue(100)
    tool.aplicar()
    tool.acciones_modo["tamano"].trigger()
    tool.panel_tamano.fijar_px(50)
    tool.aplicar()
    assert _nombres(tool) == ["Abrir", "Recortar", "Tamaño de imagen"]
    tool.accion_deshacer.trigger()
    assert tool.sesion.forma == (160, 100) and tool.accion_rehacer.isEnabled()
    assert tool.historial.currentRow() == 1
    tool.historial.itemClicked.emit(tool.historial.item(0))
    assert tool.sesion.forma == (160, 240)
    tool.accion_rehacer.trigger()
    assert tool.sesion.forma == (160, 100)
    assert tool.panel_tamano.px == (100, 160)


def test_exportar_y_documento(tool, tmp_path):
    tool.panel_recorte.caja_ancho.setValue(100)
    tool.aplicar()
    destino = tool.exportar_en(tmp_path / "salida ñ.png")
    with Image.open(destino) as imagen:
        assert imagen.size == (100, 160) and round(imagen.info["dpi"][0]) == 300
    assert tool.sesion.documento().size == (100, 160)


# --- tablero dibujado (spec 12.3) ---


def _con_tablero(ancho=240, alto=160, celda=10):
    ys, xs = np.mgrid[0:alto, 0:ancho]
    gris = np.where((xs // celda + ys // celda) % 2 == 0, 255, 204).astype(np.uint8)
    rgb = np.repeat(gris[..., None], 3, axis=2)
    rgb[50:110, 70:170] = (200, 30, 40)
    return ImageDoc(Path("ia.png"), rgb, None, None, None)


@pytest.fixture
def vacia(qtbot):
    herramienta = EditTool()
    qtbot.addWidget(herramienta)
    herramienta.resize(1200, 760)
    herramienta.show()
    return herramienta


def test_v29_abrir_con_tablero_pregunta_y_lo_quita(vacia):
    preguntas = []
    vacia.responder_tablero = lambda: preguntas.append(1) or True
    assert vacia.abrir_documento(_con_tablero())
    assert preguntas == [1]
    assert _nombres(vacia) == ["Abrir", "Quitar tablero"]
    assert vacia.sesion.alpha[0, 0] == 0.0 and vacia.sesion.alpha[80, 120] == 1.0
    assert "Tablero quitado" in vacia.ultimo_mensaje
    vacia.deshacer()
    assert vacia.sesion.alpha is None


def test_dejar_asi_no_cambia_nada(vacia):
    vacia.responder_tablero = lambda: False
    assert vacia.abrir_documento(_con_tablero())
    assert _nombres(vacia) == ["Abrir"]


def test_pegar_con_tablero_tambien_pregunta(vacia):
    from image_studio.ui.qt_image import RgbaBuffer

    doc = _con_tablero()
    imagen = QImage(RgbaBuffer(doc.rgb, np.ones(doc.rgb.shape[:2], np.float32)).datos.data, 240, 160, 240 * 4,
                    QImage.Format.Format_RGBA8888).copy()
    QApplication.clipboard().setImage(imagen)
    preguntas = []
    vacia.responder_tablero = lambda: preguntas.append(1) or False
    assert vacia.pegar()
    assert preguntas == [1]


def test_v30_sin_tablero_no_pregunta(vacia):
    vacia.responder_tablero = lambda: pytest.fail("no debía preguntar")
    assert vacia.abrir_documento(_doc())
    blanco = ImageDoc(Path("blanco.png"), np.full((160, 240, 3), 255, np.uint8), None, None, None)
    assert vacia.abrir_documento(blanco)


# --- revisiones de halo y líneas finas (spec 12.4 y 12.5) ---


def _con_borde_suave():
    alpha = np.zeros((160, 240), np.float32)
    alpha[40:120, 60:180] = 1.0
    alpha[39, 60:180] = 0.5  # 120 píxeles semitransparentes
    return ImageDoc(Path("logo.png"), _rgb(240, 160), alpha, (300.0, 300.0), None)


def test_v31_halo_en_editar_y_en_fondo(vacia):
    assert vacia.abrir_documento(_con_borde_suave())
    vacia.revision.accion_halo.setChecked(True)
    assert vacia.revision.cantidad_halo == 120
    assert "120 píxeles semitransparentes" in vacia.ultimo_mensaje
    vacia.elegir_modo("quitar_fondo")
    assert vacia.revision.cantidad_halo == 120
    vacia.fondo.alpha[0, 0] = 0.3  # la máscara en edición, sin aplicar
    vacia._refrescar_fondo([])
    assert vacia.revision.cantidad_halo == 121
    assert vacia.sesion.alpha[0, 0] == 0.0  # el documento no cambió
    vacia.elegir_modo("recortar")
    assert vacia.revision.cantidad_halo == 120


def test_finos_usan_los_dpi_del_documento(vacia):
    doc = _con_borde_suave()
    doc.alpha[:, 20:26] = 1.0  # trazo de 6 px
    assert vacia.abrir_documento(doc)
    vacia.revision.accion_finos.setChecked(True)
    assert vacia.revision.finos.trazos[80, 20:26].all()  # 0,5 mm a 300 DPI
    vacia.sesion.tamano(ResizeSettings(ancho_px=240, alto_px=160, dpi=150, remuestrear=False))
    vacia._documento_cambiado()
    assert not vacia.revision.finos.trazos.any()  # 1 mm a 150 DPI


def test_botones_de_revision_en_la_barra_del_lienzo(vacia):
    from PySide6.QtWidgets import QToolButton

    vacia.integrar()
    acciones = vacia.barra.actions()
    assert vacia.revision.accion_halo in acciones and vacia.revision.accion_finos in acciones
    boton = vacia.barra.widgetForAction(vacia.revision.accion_finos)
    assert boton.popupMode() is QToolButton.ToolButtonPopupMode.MenuButtonPopup
    assert "(H)" in vacia.revision.accion_halo.toolTip() and "(F)" in vacia.revision.accion_finos.toolTip()


# --- cambios sin exportar ---


def _con_cambio(tool):
    tool.panel_recorte.caja_ancho.setValue(100)
    assert tool.aplicar()


@pytest.mark.parametrize("descartar", [True, False])
def test_abrir_otra_imagen_con_cambios_pregunta(tool, escribir_png, tmp_path, descartar):
    _con_cambio(tool)
    preguntas = []
    tool.responder_descartar = lambda nombre: preguntas.append(nombre) or descartar
    abrio = tool.abrir(escribir_png(tmp_path / "otra.png"))
    assert preguntas == ["foto.png"]
    assert abrio is descartar
    assert len(tool.sesion.pasos) == (1 if descartar else 2)


def test_un_ajuste_sin_aplicar_tambien_cuenta(tool):
    _modo_tono(tool)
    tool.panel_tono.control_tono.setValue(30)
    assert tool.hay_sin_exportar


def test_sin_cambios_tras_exportar_o_deshacer_no_pregunta(tool, escribir_png, tmp_path):
    tool.responder_descartar = lambda nombre: pytest.fail("no debía preguntar")
    assert not tool.hay_sin_exportar
    _con_cambio(tool)
    tool.exportar_en(tmp_path / "salida.png")
    assert not tool.hay_sin_exportar
    tool.accion_deshacer.trigger()
    assert tool.hay_sin_exportar  # deshacer se aleja de lo exportado
    tool.accion_rehacer.trigger()
    assert tool.abrir(escribir_png(tmp_path / "otra.png"))


def test_pegar_con_cambios_pregunta(tool):
    _con_cambio(tool)
    QApplication.clipboard().setImage(QImage(10, 10, QImage.Format.Format_RGB32))
    preguntas = []
    tool.responder_descartar = lambda nombre: preguntas.append(nombre) or False
    assert not tool.pegar()
    assert preguntas == ["foto.png"] and tool.sesion.forma == (160, 100)


def test_exportar_a_un_archivo_bloqueado_avisa(tool, archivo_bloqueado):
    _con_cambio(tool)
    assert tool.exportar_en(archivo_bloqueado) is None
    assert tool.ultimo_mensaje == (
        "No se pudo guardar bloqueado.png: no hay permiso o el archivo está abierto en otro programa"
    )
    assert tool.hay_sin_exportar  # no se exportó: el cambio sigue pendiente


def test_exportar_en_segundo_plano(tool, tmp_path, qtbot):
    _con_cambio(tool)
    assert tool.exportar_en_segundo_plano(tmp_path / "fondo.webp")
    assert tool.ocupado and tool.ultimo_mensaje == "Exportando fondo.webp..."
    qtbot.waitUntil(lambda: not tool.ocupado, timeout=10000)
    assert tool.ultimo_mensaje == "Exportado: fondo.webp (100x160 px, sin DPI en WebP)"
    assert (tmp_path / "fondo.webp").exists() and not tool.hay_sin_exportar


def test_exportar_en_segundo_plano_a_un_archivo_bloqueado(tool, archivo_bloqueado, qtbot):
    _con_cambio(tool)
    assert tool.exportar_en_segundo_plano(archivo_bloqueado)
    qtbot.waitUntil(lambda: not tool.ocupado, timeout=10000)
    assert tool.ultimo_mensaje.startswith("No se pudo guardar bloqueado.png: no hay permiso")
    assert tool.hay_sin_exportar
