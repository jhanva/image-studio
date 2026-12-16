"""Espacio de trabajo único (spec 10)."""

import threading
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QRectF

from image_studio.core.halftone.render import PROTEGER
from image_studio.pipeline.halftone_presets import HalftonePresetStore
from image_studio.pipeline.halftone_session import Borrador, ModoBorrador
from image_studio.pipeline.recientes import RecentStore
from image_studio.tools.edit.panel import EditTool
from image_studio.tools.halftone.panel import HalftoneTool
from image_studio.tools.vectorize.panel import VectorizeTool
from image_studio.ui.main_window import MainWindow


def _png(ruta: Path, ancho: int = 600, alto: int = 400) -> Path:
    rgb = np.zeros((alto, ancho, 3), np.uint8)
    rgb[..., 0] = np.linspace(0, 255, ancho).astype(np.uint8)[None, :]
    rgb[alto // 4 : 3 * alto // 4, ancho // 4 : 3 * ancho // 4] = (240, 200, 40)
    Image.fromarray(rgb).save(ruta)
    return ruta


@pytest.fixture
def ventana(qtbot, tmp_path, removedor_falso):
    editar = EditTool(removedor_falso)
    editar.responder_pendiente = lambda modo: "aplicar"
    v = MainWindow(editar, HalftoneTool(HalftonePresetStore(tmp_path / "presets.json")), VectorizeTool(),
                   RecentStore(tmp_path / "recientes.json"))
    qtbot.addWidget(v)
    v.show()
    return v


@pytest.fixture
def abierta(ventana, tmp_path):
    assert ventana.abrir(_png(tmp_path / "arte ñ.png"))
    return ventana


def _al_dia(qtbot, herramienta):
    qtbot.waitUntil(lambda: herramienta.vista_al_dia, timeout=20000)


def _recortar(ventana, x0, y0, ancho, alto):
    assert ventana.elegir_modo("recortar")
    editar = ventana.editar
    editar.recorte.set_marco(QRectF(x0, y0, ancho, alto), 0.0)
    assert editar.aplicar()


# --- ventana y pantalla de inicio ---


def test_sin_imagen_muestra_el_inicio(ventana):
    assert ventana.actual() is ventana.inicio
    assert not any(a.isEnabled() for a in ventana.acciones_modo.values())
    assert not ventana.accion_exportar.isEnabled()
    assert ventana.columna_historial.isHidden()
    assert ventana.accion_abrir.isEnabled() and ventana.accion_pegar.isEnabled()


def test_v22_abrir_muestra_recortar_y_agrega_a_recientes(abierta, tmp_path):
    assert abierta.actual() is abierta.editar and abierta.modo == "recortar"
    assert abierta.acciones_modo["recortar"].isChecked()
    assert abierta.recientes.lista() == [(tmp_path / "arte ñ.png").resolve()]
    assert abierta.windowTitle().startswith("arte ñ.png")
    assert not abierta.columna_historial.isHidden()


def test_el_inicio_lista_los_recientes(qtbot, tmp_path, removedor_falso):
    recientes = RecentStore(tmp_path / "recientes.json")
    recientes.agregar(_png(tmp_path / "uno.png", 40, 30))
    v = MainWindow(EditTool(removedor_falso), HalftoneTool(HalftonePresetStore(tmp_path / "p.json")),
                   VectorizeTool(), recientes)
    qtbot.addWidget(v)
    lista = v.inicio.lista_recientes
    assert lista.count() == 1 and lista.item(0).text() == "uno.png"
    qtbot.waitUntil(lambda: not lista.item(0).icon().isNull(), timeout=5000)
    v.inicio.abrir_ruta.emit(Path(lista.item(0).toolTip()))
    assert v.editar.sesion is not None and v.actual() is v.editar


def test_las_herramientas_quedan_integradas(ventana):
    editar = ventana.editar
    assert editar.accion_deshacer.shortcuts() == [] and editar.acciones_modo["recortar"].shortcuts() == []
    assert editar.accion_abrir not in editar.barra.actions()
    assert not editar.acceptDrops() and ventana.acceptDrops()
    assert ventana.historial.parentWidget() is ventana.columna_historial


# --- una imagen, salidas al día (V17, V18) ---


def test_v17_semitonos_y_vectorizar_reciben_la_imagen(qtbot, abierta):
    assert abierta.elegir_modo("semitonos")
    semitonos = abierta.salidas["semitonos"]
    assert abierta.actual() is semitonos and semitonos.sesion.doc.size == (600, 400)
    _al_dia(qtbot, semitonos)
    assert abierta.elegir_modo("vectorizar")
    vectorizar = abierta.salidas["vectorizar"]
    assert vectorizar.sesion is not None and vectorizar.sesion.doc.size == (600, 400)
    _al_dia(qtbot, vectorizar)


def test_v18_la_salida_se_recalcula_con_sus_ajustes(qtbot, abierta):
    abierta.elegir_modo("semitonos")
    semitonos = abierta.salidas["semitonos"]
    semitonos.control_lpi.setValue(25)
    _al_dia(qtbot, semitonos)
    sesion = semitonos.sesion
    abierta.elegir_modo("tono")
    abierta.editar.panel_tono.control_saturacion.setValue(-100)
    assert abierta.elegir_modo("semitonos")  # responde "aplicar" al ajuste pendiente
    assert [p.nombre for p in abierta.editar.sesion.pasos] == ["Abrir", "Tono y saturación"]
    assert semitonos.sesion is sesion and semitonos.ajustes_actuales().lpi == 25
    rgb = semitonos.sesion.rgb
    assert (rgb[..., 0] == rgb[..., 1]).all()  # gris: lee la imagen editada
    _al_dia(qtbot, semitonos)


def test_cancelar_el_ajuste_pendiente_no_cambia_de_modo(abierta):
    abierta.elegir_modo("tono")
    abierta.editar.panel_tono.control_saturacion.setValue(-100)
    abierta.editar.responder_pendiente = lambda modo: "cancelar"
    assert not abierta.elegir_modo("semitonos")
    assert abierta.modo == "tono" and abierta.actual() is abierta.editar


# --- marcas e historial (V19, V20) ---


def test_v19_las_marcas_siguen_al_recorte_y_al_deshacer(qtbot, abierta):
    abierta.elegir_modo("semitonos")
    semitonos = abierta.salidas["semitonos"]
    sesion = semitonos.sesion
    sesion.borrador = Borrador(ModoBorrador.PROTEGER, 8)
    sesion.begin_stroke(300, 200)
    sesion.end_stroke()
    _recortar(abierta, 200, 100, 300, 250)
    abierta.elegir_modo("semitonos")
    assert sesion.forma == (250, 300)
    assert sesion.marcas[100, 100] == PROTEGER and sesion.marcas[0, 0] == 0
    abierta.deshacer()  # sin trazos que deshacer: vuelve el documento al paso anterior
    assert abierta.editar.sesion.indice == 0
    assert sesion.forma == (400, 600) and sesion.marcas[200, 300] == PROTEGER
    _al_dia(qtbot, semitonos)


def test_deshacer_en_semitonos_deshace_primero_el_trazo(abierta):
    abierta.elegir_modo("tono")
    abierta.editar.panel_tono.control_saturacion.setValue(-50)
    abierta.elegir_modo("semitonos")
    semitonos = abierta.salidas["semitonos"]
    semitonos.sesion.begin_stroke(10, 10)
    semitonos._trazo_fin()
    assert semitonos.sesion.marcas.any() and abierta.accion_deshacer.isEnabled()
    abierta.deshacer()
    assert not semitonos.sesion.marcas.any() and abierta.editar.sesion.indice == 1
    abierta.deshacer()
    assert abierta.editar.sesion.indice == 0
    abierta.rehacer()
    assert abierta.editar.sesion.indice == 1


def test_v20_clic_en_el_historial_desde_semitonos(abierta):
    _recortar(abierta, 0, 0, 300, 200)
    abierta.elegir_modo("semitonos")
    semitonos = abierta.salidas["semitonos"]
    assert semitonos.sesion.forma == (200, 300)
    abierta.historial.itemClicked.emit(abierta.historial.item(0))
    assert abierta.editar.sesion.indice == 0 and semitonos.sesion.forma == (400, 600)
    assert abierta.actual() is semitonos


def test_una_imagen_nueva_reinicia_las_marcas(abierta, tmp_path):
    abierta.elegir_modo("semitonos")
    semitonos = abierta.salidas["semitonos"]
    semitonos.sesion.begin_stroke(10, 10)
    semitonos._trazo_fin()
    assert abierta.abrir(_png(tmp_path / "otra.png", 300, 200))
    assert abierta.modo == "semitonos" and semitonos.sesion.forma == (200, 300)
    assert not semitonos.sesion.marcas.any()


# --- exportar (V21) ---


def test_v21_exportar_segun_el_modo(abierta, monkeypatch):
    llamadas = []
    for nombre, herramienta in (("editar", abierta.editar), *abierta.salidas.items()):
        monkeypatch.setattr(herramienta, "exportar_dialogo", lambda n=nombre: llamadas.append(n))
    abierta.exportar()
    abierta.elegir_modo("semitonos")
    abierta.exportar()
    abierta.elegir_modo("vectorizar")
    abierta.exportar()
    assert llamadas == ["editar", "semitonos", "vectorizar"]


def test_vectorizar_exporta_svg_o_png_segun_la_extension(qtbot, abierta, tmp_path):
    abierta.elegir_modo("vectorizar")
    vectorizar = abierta.salidas["vectorizar"]
    _al_dia(qtbot, vectorizar)
    assert vectorizar.exportar_en(tmp_path / "logo.png").suffix == ".png"
    assert vectorizar.exportar_en(tmp_path / "logo").suffix == ".svg"


# --- ventana ---


def test_mensajes_van_a_la_barra_de_estado(abierta):
    abierta.editar.informar("hola")
    assert abierta.statusBar().currentMessage() == "hola"


def test_muestra_el_equipo_en_la_barra_de_estado(ventana):
    ventana.mostrar_equipo("RTX 3050 (8 GB), 16 GB de RAM")
    assert ventana.etiqueta_equipo.text() == "RTX 3050 (8 GB), 16 GB de RAM"


def test_cerrar_detiene_las_herramientas(ventana, monkeypatch):
    detenidas = []
    for herramienta in ventana._herramientas:
        monkeypatch.setattr(herramienta, "detener", lambda h=herramienta: detenidas.append(h.id))
    ventana.close()
    assert detenidas == ["editar", "semitonos", "vectorizar"]


def test_v26_barra_sobre_la_imagen_de_solo_iconos(qtbot, abierta):
    from PySide6.QtCore import Qt

    for herramienta in abierta._herramientas:
        barra = herramienta.barra
        assert barra.objectName() == "barraLienzo"
        assert barra.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
        acciones = [a for a in barra.actions() if not a.isSeparator()]
        assert acciones and all(not a.icon().isNull() for a in acciones)
    borrar = abierta.salidas["semitonos"].accion_borrar
    assert borrar.toolTip() == "Borrar (E)"


@pytest.mark.parametrize("descartar", [True, False])
def test_cerrar_con_cambios_sin_exportar_pregunta(abierta, descartar):
    _recortar(abierta, 0, 0, 300, 200)
    preguntas = []
    abierta.editar.responder_descartar = lambda nombre: preguntas.append(nombre) or descartar
    assert abierta.close() is descartar
    assert preguntas == ["arte ñ.png"]


# --- cambios de las salidas al abrir, pegar o cerrar (spec 10.4) ---


def _marcar_semitonos(qtbot, ventana):
    from PySide6.QtCore import QPointF

    assert ventana.elegir_modo("semitonos")
    semitonos = ventana.salidas["semitonos"]
    _al_dia(qtbot, semitonos)
    semitonos.accion_proteger.trigger()
    semitonos._trazo_inicio(QPointF(50, 50))
    semitonos._trazo_fin()
    return semitonos


@pytest.mark.parametrize("descartar", [True, False])
def test_abrir_otra_imagen_con_marcas_de_semitonos_pregunta(qtbot, abierta, tmp_path, descartar):
    _marcar_semitonos(qtbot, abierta)
    preguntas = []
    abierta.editar.responder_descartar = lambda nombre: preguntas.append(nombre) or descartar
    assert abierta.abrir(_png(tmp_path / "otra.png", 50, 40)) is descartar
    assert preguntas == ["arte ñ.png"]
    assert "las marcas de Semitonos" in abierta.editar.ultimo_aviso_descarte
    assert "la imagen editada" not in abierta.editar.ultimo_aviso_descarte
    assert (abierta.editar.sesion.doc.path.name == "otra.png") is descartar


def test_pegar_con_paleta_editada_pregunta(qtbot, abierta):
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    assert abierta.elegir_modo("vectorizar")
    vectorizar = abierta.salidas["vectorizar"]
    _al_dia(qtbot, vectorizar)
    vectorizar.reemplazar_color(0, (9, 9, 9))
    QApplication.clipboard().setImage(QImage(10, 10, QImage.Format.Format_RGB32))
    preguntas = []
    abierta.editar.responder_descartar = lambda nombre: preguntas.append(nombre) or False
    assert not abierta.pegar()
    assert preguntas == ["arte ñ.png"]
    assert "la paleta editada de Vectorizar" in abierta.editar.ultimo_aviso_descarte


def test_cerrar_con_marcas_exportadas_no_pregunta(qtbot, abierta, tmp_path):
    semitonos = _marcar_semitonos(qtbot, abierta)
    assert semitonos.exportar_en(tmp_path / "s.png") is not None
    abierta.editar.responder_descartar = lambda nombre: pytest.fail("no debía preguntar")
    assert abierta.close()


# --- memoria al cambiar de documento ---


def test_abrir_otra_imagen_suelta_las_salidas_y_el_documento_anterior(qtbot, abierta, tmp_path):
    import gc
    import weakref

    assert abierta.elegir_modo("semitonos")
    _al_dia(qtbot, abierta.salidas["semitonos"])
    assert abierta.elegir_modo("vectorizar")
    _al_dia(qtbot, abierta.salidas["vectorizar"])
    assert abierta.elegir_modo("recortar")
    anterior = weakref.ref(abierta.editar.sesion)
    assert abierta.abrir(_png(tmp_path / "otra.png", 60, 40))
    assert abierta.salidas["semitonos"].sesion is None and abierta.salidas["vectorizar"].sesion is None
    assert abierta._origen == {}
    gc.collect()
    assert anterior() is None


def test_las_salidas_leen_el_documento_sin_copiarlo(qtbot, abierta):
    assert abierta.elegir_modo("semitonos")
    semitonos = abierta.salidas["semitonos"]
    assert semitonos.sesion.doc.rgb is abierta.editar.sesion.rgb
    _al_dia(qtbot, semitonos)


def test_con_poca_ram_dejar_semitonos_suelta_sus_caches(qtbot, abierta, monkeypatch):
    assert abierta.elegir_modo("semitonos")
    semitonos = abierta.salidas["semitonos"]
    _al_dia(qtbot, semitonos)
    assert semitonos.sesion.bytes_en_cache > 0
    monkeypatch.setattr("image_studio.ui.main_window.hay_holgura", lambda necesario: False)
    assert abierta.elegir_modo("recortar")
    assert semitonos.sesion.bytes_en_cache == 0
    assert abierta.elegir_modo("semitonos")
    semitonos.control_lpi.setValue(30)
    _al_dia(qtbot, semitonos)


# --- trabajo en segundo plano (fase 3) ---


def test_abrir_un_archivo_grande_no_bloquea_y_llega_a_recientes(qtbot, ventana, tmp_path):
    ruta = tmp_path / "grande.png"
    Image.fromarray(np.full((1800, 2400, 3), 90, np.uint8)).save(ruta, compress_level=1)
    assert ventana.abrir(ruta)
    assert ventana.editar.ocupado and ventana.editar.sesion is None
    assert not ventana.accion_abrir.isEnabled()
    qtbot.waitUntil(lambda: ventana.editar.sesion is not None and not ventana.editar.ocupado, timeout=30000)
    assert ventana.recientes.lista() == [ruta.resolve()]
    assert ventana.accion_abrir.isEnabled() and ventana.editar.sesion.forma == (1800, 2400)


def test_un_archivo_ilegible_grande_avisa(qtbot, ventana, tmp_path):
    ruta = tmp_path / "roto.png"
    Image.fromarray(np.zeros((1800, 2400, 3), np.uint8)).save(ruta, compress_level=1)
    datos = ruta.read_bytes()
    ruta.write_bytes(datos[: len(datos) // 2])  # cabecera buena, datos cortados
    assert ventana.abrir(ruta)
    qtbot.waitUntil(lambda: not ventana.editar.ocupado, timeout=30000)
    assert ventana.editar.sesion is None and ventana.recientes.lista() == []
    assert "roto.png" in ventana.editar.ultimo_mensaje


def test_con_una_salida_ocupada_no_se_abre_ni_se_cambia_de_modo(qtbot, abierta, tmp_path):
    assert abierta.elegir_modo("semitonos")
    semitonos = abierta.salidas["semitonos"]
    _al_dia(qtbot, semitonos)
    semitonos.ocupado = True
    semitonos.estado_cambio.emit()
    assert not abierta.accion_abrir.isEnabled() and not abierta.historial.isEnabled()
    assert not abierta.abrir(_png(tmp_path / "otra.png", 40, 30))
    assert not abierta.elegir_modo("recortar")
    assert "Espera a que termine" in abierta.statusBar().currentMessage()
    semitonos.ocupado = False
    semitonos.estado_cambio.emit()
    assert abierta.accion_abrir.isEnabled() and abierta.elegir_modo("recortar")


@pytest.mark.parametrize("cancelable", [False, True])
def test_el_aviso_de_ocupada_promete_esc_solo_si_cancela(qtbot, abierta, tmp_path, cancelable):
    # Preparar la imagen de un modo no se cancela: el aviso no debe prometer que Esc la cancela.
    assert abierta.elegir_modo("semitonos")
    semitonos = abierta.salidas["semitonos"]
    _al_dia(qtbot, semitonos)
    soltar = threading.Event()
    semitonos.en_segundo_plano("Trabajando...", soltar.wait, 10, al_terminar=lambda _: None,
                               cancelable=cancelable)
    try:
        assert semitonos.cancelable is cancelable
        assert not abierta.abrir(_png(tmp_path / "otra.png", 40, 30))
        mensaje = abierta.statusBar().currentMessage()
        assert mensaje.startswith("Espera a que termine la tarea en curso")
        assert ("Esc" in mensaje) is cancelable
        semitonos.accion_cancelar.trigger()  # Esc
        assert semitonos.ocupado is not cancelable
    finally:
        soltar.set()
    qtbot.waitUntil(lambda: not semitonos.ocupado, timeout=10000)
    assert not semitonos.cancelable
