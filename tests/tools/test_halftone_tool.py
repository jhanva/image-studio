import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor

from image_studio.core.halftone.render import BORRAR, PROTEGER
from image_studio.core.halftone.settings import KnockoutMode, Pattern, TintMode
from image_studio.pipeline.halftone_presets import HalftonePresetStore
from image_studio.tools.halftone.panel import ESPERA_COMPLETO_MS, HalftoneTool


def _diseno(ruta, ancho=480, alto=320):
    """Fondo negro con un degradado rojo y un bloque blanco."""
    rgb = np.zeros((alto, ancho, 3), np.uint8)
    rgb[40:280, 40:440, 0] = np.linspace(0, 255, 400).astype(np.uint8)[None, :]
    rgb[120:200, 360:440] = 255
    Image.fromarray(rgb).save(ruta)
    return ruta


@pytest.fixture
def herramienta(qtbot):
    tool = HalftoneTool(HalftonePresetStore())
    qtbot.addWidget(tool)
    tool.resize(1100, 700)
    tool.show()
    return tool


@pytest.fixture
def abierta(herramienta, tmp_path, qtbot):
    assert herramienta.abrir(_diseno(tmp_path / "diseño ñ.png"))
    qtbot.waitUntil(lambda: herramienta.vista_al_dia, timeout=15000)
    return herramienta


def test_estado_inicial(herramienta):
    assert herramienta.id == "semitonos" and herramienta.nombre == "Semitonos"
    assert herramienta.sesion is None
    assert not herramienta.accion_exportar.isEnabled()
    assert herramienta.combo_preset.currentText() == "Fondo automático"
    ajustes = herramienta.ajustes_actuales()
    assert ajustes.knockout is KnockoutMode.AUTO and ajustes.quitar_fondo
    assert "35.1 LPI a 20.6°" in herramienta.etiqueta_trama.text()


def test_abrir_muestra_la_vista_previa(abierta):
    datos = abierta._datos
    assert datos.shape == (320, 480, 4)
    assert datos[0, 0, 3] == 0  # el negro de la camiseta se elimina
    assert datos[160, 400, 3] == 255  # el blanco queda sólido
    assert "Vista previa actualizada" in abierta.ultimo_mensaje


def test_con_la_imagen_entera_a_la_vista_no_se_calcula_dos_veces(abierta, qtbot):
    # El parcial de la imagen entera ya dejó la vista al día: el completo de después sobraba.
    salidas = abierta.sesion.contadores["salida"]
    abierta.control_lpi.setValue(30)
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    assert abierta.sesion.contadores["salida"] == salidas + 1
    qtbot.wait(ESPERA_COMPLETO_MS + 300)
    assert not abierta.calculando and abierta.sesion.contadores["salida"] == salidas + 1


def test_mover_un_control_recalcula(abierta, qtbot):
    generacion = abierta.generacion_completa
    antes = abierta._datos.copy()
    abierta.combo_patron.setCurrentIndex(abierta.combo_patron.findData(Pattern.LINEA.value))
    qtbot.waitUntil(lambda: abierta.vista_al_dia and abierta.generacion_completa != generacion, timeout=15000)
    assert abierta.sesion.ajustes.patron is Pattern.LINEA
    assert not np.array_equal(antes, abierta._datos)


def test_varios_cambios_seguidos_terminan_en_el_ultimo(abierta, qtbot):
    for lpi in (20, 30, 40, 50):
        abierta.control_lpi.setValue(lpi)
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    assert abierta.sesion.ajustes.lpi == 50
    _, esperado = abierta.sesion.render()
    np.testing.assert_array_equal(abierta._datos, esperado)


def test_pintar_proteger_y_deshacer(abierta, qtbot):
    abierta.accion_proteger.trigger()
    assert abierta.lienzo.pintura_habilitada
    abierta.casilla_pincel.setValue(0.25)
    abierta._trazo_inicio(QPointF(120, 160))
    abierta._trazo_mueve(QPointF(160, 160))
    abierta._trazo_fin()
    assert abierta.sesion.marcas[160, 140] == PROTEGER
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    assert abierta._datos[160, 140, 3] == 255
    assert abierta.accion_deshacer.isEnabled()
    abierta.deshacer()
    assert abierta.sesion.marcas[160, 140] == 0
    abierta.accion_borrar.trigger()
    abierta._trazo_inicio(QPointF(400, 160))
    abierta._trazo_fin()
    assert abierta.sesion.marcas[160, 400] == BORRAR
    abierta.limpiar_borradores()
    assert not abierta.sesion.marcas.any()


def test_cuentagotas_toma_el_color_a_eliminar_y_los_colores_a_borrar(abierta):
    abierta.activar_cuentagotas("knockout")
    assert abierta.lienzo.pintura_habilitada
    abierta._trazo_inicio(QPointF(400, 160))
    assert abierta.combo_knockout.currentData() == KnockoutMode.ELEGIDO
    assert abierta.ajustes_actuales().color_elegido == (255, 255, 255)
    abierta.activar_cuentagotas("borrar")
    abierta._trazo_inicio(QPointF(5, 5))
    assert abierta.ajustes_actuales().colores_borrar == ((0, 0, 0),)
    assert not abierta.lienzo.pintura_habilitada


def test_vista_sobre_camiseta(abierta):
    abierta.fijar_color_camiseta((10, 120, 30))
    assert abierta.lienzo._fondo == QColor(10, 120, 30)
    abierta.accion_camiseta.setChecked(False)
    abierta._actualizar_fondo()
    assert abierta.lienzo._fondo is None


def test_cambiar_ancho_remuestrea(abierta, qtbot):
    abierta.casilla_ancho.setValue(5.08)  # 2 in
    assert abierta.sesion.forma == (400, 600)
    assert abierta._datos.shape[:2] == (400, 600)
    assert abierta.etiqueta_pixeles.text() == "600 x 400"
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)


def test_presets_propios(abierta):
    abierta.control_lpi.setValue(45)
    abierta.guardar_preset("Mío")
    assert abierta.combo_preset.currentText() == "Mío"
    abierta.aplicar_preset("Camiseta blanca")
    assert abierta.combo_knockout.currentData() == KnockoutMode.BLANCO
    assert abierta.control_lpi.value() == 35
    abierta.aplicar_preset("Mío")
    assert abierta.control_lpi.value() == 45
    abierta.borrar_preset("Mío")
    assert abierta.combo_preset.findText("Mío") < 0
    assert abierta.combo_preset.currentText() == "Fondo automático"
    assert abierta.ajustes_actuales() == HalftonePresetStore().todos()["Fondo automático"]


def test_s37_abrir_y_exportar_quita_un_fondo_de_color(herramienta, tmp_path, qtbot):
    alto, ancho = 300, 300
    rgb = np.empty((alto, ancho, 3), np.uint8)
    rgb[:] = (70, 130, 200)
    y, x = np.mgrid[0:alto, 0:ancho]
    circulo = (x - 150) ** 2 + (y - 150) ** 2 < 90**2
    rgb[circulo & (x < 150)] = (230, 40, 40)
    rgb[circulo & (x >= 150)] = (250, 220, 60)
    rgb[circulo & (y > 190)] = (20, 20, 20)
    ruta = tmp_path / "cielo.png"
    Image.fromarray(rgb).save(ruta)
    assert herramienta.abrir(ruta)
    qtbot.waitUntil(lambda: herramienta.vista_al_dia, timeout=15000)
    salida = herramienta.exportar_en(tmp_path / "salida.png")
    with Image.open(salida) as imagen:
        alfa = np.asarray(imagen.convert("RGBA"))[..., 3]
    fondo = (x - 150) ** 2 + (y - 150) ** 2 > 95**2
    assert not alfa[fondo].any()
    assert alfa[circulo].any()


def test_exportar(abierta, tmp_path, qtbot):
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    ruta = abierta.exportar_en(tmp_path / "salida.png")
    with Image.open(ruta) as imagen:
        assert imagen.mode == "RGBA" and round(imagen.info["dpi"][0]) == 300
        np.testing.assert_array_equal(np.asarray(imagen), abierta._datos)


def test_exportar_sin_tinta_pide_confirmacion(herramienta, tmp_path, qtbot):
    Image.fromarray(np.zeros((50, 50, 3), np.uint8)).save(tmp_path / "negro.png")
    herramienta.abrir(tmp_path / "negro.png")
    assert herramienta.exportar_en(tmp_path / "x.png", confirmar_sin_tinta=lambda: False) is None
    assert not (tmp_path / "x.png").exists()
    assert herramienta.exportar_en(tmp_path / "x.png", confirmar_sin_tinta=lambda: True).exists()


def test_archivo_invalido(herramienta, tmp_path):
    (tmp_path / "roto.png").write_bytes(b"no es imagen")
    assert not herramienta.abrir(tmp_path / "roto.png")
    assert herramienta.sesion is None


def test_mover_el_brillo_recalcula(abierta, qtbot):
    generacion = abierta.generacion_completa
    abierta.control_brillo.setValue(40)
    qtbot.waitUntil(lambda: abierta.vista_al_dia and abierta.generacion_completa != generacion, timeout=15000)
    assert abierta.sesion.ajustes.brillo == 40
    abierta.control_contraste.setValue(-25)
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    assert abierta.sesion.ajustes.contraste == -25


def test_tinta_unica_deshabilita_restaurar_y_usa_un_solo_color(abierta, qtbot):
    assert abierta.control_restaurar.isEnabled() and not abierta.boton_elegir_tinta.isEnabled()
    abierta.fijar_color_tinta((255, 255, 255))
    abierta.combo_tinta.setCurrentIndex(abierta.combo_tinta.findData(TintMode.UNICA.value))
    assert not abierta.control_restaurar.isEnabled() and abierta.boton_elegir_tinta.isEnabled()
    qtbot.waitUntil(lambda: abierta.vista_al_dia and abierta.sesion.ajustes.tinta is TintMode.UNICA, timeout=15000)
    datos = abierta._datos
    con_tinta = datos[..., 3] == 255
    assert con_tinta.any() and (datos[con_tinta][:, :3] == 255).all()


def test_cuentagotas_toma_el_color_de_tinta(abierta):
    abierta.combo_tinta.setCurrentIndex(abierta.combo_tinta.findData(TintMode.UNICA.value))
    abierta.activar_cuentagotas("tinta")
    abierta._trazo_inicio(QPointF(400, 160))
    assert abierta.ajustes_actuales().color_tinta == (255, 255, 255)
    assert not abierta.lienzo.pintura_habilitada


def test_preset_de_una_tinta_carga_todos_los_campos(abierta):
    abierta.control_brillo.setValue(30)
    abierta.aplicar_preset("Una tinta blanca")
    ajustes = abierta.ajustes_actuales()
    assert ajustes == HalftonePresetStore().todos()["Una tinta blanca"]
    assert not abierta.control_restaurar.isEnabled()
    abierta.aplicar_preset("Camiseta negra")
    assert abierta.ajustes_actuales().tinta is TintMode.ORIGINAL
    assert abierta.control_restaurar.isEnabled()


def test_punto_minimo_y_desgaste_llegan_a_los_ajustes(abierta, qtbot):
    abierta.control_punto.setValue(0.4)
    abierta.control_hueco.setValue(0.3)
    abierta.control_desgaste.setValue(25)
    abierta.control_escala_desgaste.setValue(3)
    qtbot.waitUntil(lambda: abierta.vista_al_dia and abierta.sesion.ajustes.desgaste == 25, timeout=15000)
    ajustes = abierta.sesion.ajustes
    assert (ajustes.punto_minimo_mm, ajustes.hueco_minimo_mm, ajustes.escala_desgaste_mm) == (0.4, 0.3, 3.0)
    assert "4.7 px" in abierta.etiqueta_minimos.text()


def test_otra_semilla_cambia_el_desgaste(abierta, qtbot):
    abierta.control_desgaste.setValue(30)
    qtbot.waitUntil(lambda: abierta.vista_al_dia and abierta.sesion.ajustes.desgaste == 30, timeout=15000)
    antes, semilla = abierta._datos.copy(), abierta.casilla_semilla.value()
    abierta.boton_otra_semilla.click()
    assert abierta.casilla_semilla.value() != semilla
    qtbot.waitUntil(lambda: abierta.vista_al_dia and abierta.sesion.ajustes.semilla != semilla, timeout=15000)
    assert not np.array_equal(antes, abierta._datos)


def test_estocastico_deshabilita_los_controles_de_trama(abierta, qtbot):
    assert abierta.control_lpi.isEnabled()
    abierta.combo_patron.setCurrentIndex(abierta.combo_patron.findData(Pattern.ESTOCASTICO.value))
    assert not abierta.control_lpi.isEnabled() and not abierta.control_angulo.isEnabled()
    assert not abierta.casilla_rejilla.isEnabled()
    assert "grano" in abierta.etiqueta_trama.text()
    abierta.combo_patron.setCurrentIndex(abierta.combo_patron.findData(Pattern.CRUZ.value))
    assert abierta.control_lpi.isEnabled()
    qtbot.waitUntil(lambda: abierta.vista_al_dia and abierta.sesion.ajustes.patron is Pattern.CRUZ, timeout=15000)


def test_exportar_carta_de_calibracion(herramienta, tmp_path):
    ruta = herramienta.exportar_carta(tmp_path / "carta ñ.png")
    with Image.open(ruta) as imagen:
        assert imagen.mode == "RGBA" and round(imagen.info["dpi"][0]) == 300
        assert imagen.size == (1968, 1524)


def test_vista_a_distancia_solo_cambia_lo_que_se_muestra(abierta, qtbot, tmp_path):
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    abierta.accion_distancia.setChecked(True)
    qtbot.waitUntil(lambda: abierta.vista_distancia_lista, timeout=15000)
    assert abierta.lienzo.capa._despues is abierta._vista_distancia
    ruta = abierta.exportar_en(tmp_path / "salida.png")
    with Image.open(ruta) as imagen:
        np.testing.assert_array_equal(np.asarray(imagen), abierta._datos)
    abierta.accion_distancia.setChecked(False)
    assert abierta.lienzo.capa._despues is abierta._vista


def test_la_vista_cambia_mientras_se_arrastra_la_barra(abierta, qtbot):
    # Con zoom, el cálculo parcial cubre solo la zona visible.
    abierta.lienzo.zoom_real()
    abierta.lienzo.zoom(4.0)
    abierta.lienzo.centerOn(400, 160)
    completa = abierta.generacion_completa
    antes = abierta._datos.copy()
    abierta.control_alcance.gesto_inicio.emit()
    for valor in (90, 70, 50, 30):
        abierta.control_alcance.setValue(valor)
    qtbot.waitUntil(lambda: not np.array_equal(antes, abierta._datos), timeout=15000)
    qtbot.wait(700)  # más que la espera del cálculo completo
    assert abierta.generacion_completa == completa  # sin cálculo completo durante el gesto
    abierta.control_alcance.gesto_fin.emit()
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    assert abierta.sesion.ajustes.alcance == 30


def test_con_cambios_mas_rapidos_que_el_calculo_la_vista_avanza(abierta, qtbot):
    import time

    abierta.lienzo.zoom_real()
    abierta.lienzo.zoom(4.0)
    abierta.lienzo.centerOn(400, 160)
    render = abierta.sesion.render

    def render_lento(*args, **kwargs):
        time.sleep(0.05)  # cada cálculo tarda más que el intervalo entre cambios
        return render(*args, **kwargs)

    abierta.sesion.render = render_lento
    antes = abierta._datos.copy()
    abierta.control_alcance.gesto_inicio.emit()
    for i in range(12):
        abierta.control_alcance.setValue(90 - 5 * i)
        qtbot.wait(15)
    # Antes de terminar los cambios ya se mostró al menos un resultado parcial.
    assert not np.array_equal(antes, abierta._datos)
    abierta.control_alcance.gesto_fin.emit()
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    assert abierta.sesion.ajustes.alcance == 35


def _marcados(tool) -> list[int]:
    return [valor for valor, boton in tool.botones_lpi.items() if boton.isChecked()]


def test_s39_botones_de_frecuencia(herramienta):
    assert list(herramienta.botones_lpi) == [20, 25, 30, 35, 40, 45]
    assert _marcados(herramienta) == [35]
    herramienta.botones_lpi[30].click()
    assert herramienta.ajustes_actuales().lpi == 30
    assert _marcados(herramienta) == [30]
    herramienta.control_lpi.setValue(33)
    assert _marcados(herramienta) == []
    herramienta.fijar_ajustes(lpi=45)  # como el control de trama del lienzo
    assert _marcados(herramienta) == [45]
    herramienta.combo_patron.setCurrentIndex(herramienta.combo_patron.findData(Pattern.ESTOCASTICO.value))
    assert not any(boton.isEnabled() for boton in herramienta.botones_lpi.values())
    herramienta.combo_patron.setCurrentIndex(herramienta.combo_patron.findData(Pattern.REDONDO.value))
    assert all(boton.isEnabled() for boton in herramienta.botones_lpi.values())


def test_grupos_plegables_y_su_estado_inicial(herramienta):
    titulos = [grupo.titulo() for grupo in herramienta.grupos.values()]
    assert titulos == [
        "Color a eliminar (color de la camiseta)", "Limpieza", "Trama", "Degradado", "Ajuste fino",
        "Tono", "Desgaste", "Impresión", "Borradores",
    ]
    plegados = {nombre for nombre, grupo in herramienta.grupos.items() if grupo.plegado()}
    assert plegados == {"Ajuste fino", "Tono", "Desgaste", "Borradores"}
    fino = herramienta.grupos["Ajuste fino"].contenido()
    assert herramienta.control_descartar.parent() is fino and herramienta.control_punto.parent() is fino
    degradado = herramienta.grupos["Degradado"].contenido()
    assert herramienta.control_alcance.parent() is degradado and herramienta.combo_tinta.parent() is degradado


def test_s40_plegar_no_cambia_los_ajustes(herramienta):
    herramienta.control_desgaste.setValue(20)
    antes = herramienta.ajustes_actuales()
    for grupo in herramienta.grupos.values():
        grupo.set_plegado(not grupo.plegado())
    assert herramienta.ajustes_actuales() == antes
    for grupo in herramienta.grupos.values():
        grupo.set_plegado(not grupo.plegado())
    assert herramienta.ajustes_actuales() == antes


def test_s41_marca_de_ajustes_ocultos(herramienta):
    assert not any(grupo.tiene_marca() for grupo in herramienta.grupos.values())
    herramienta.control_desgaste.setValue(25)
    assert herramienta.grupos["Desgaste"].tiene_marca()
    assert not herramienta.grupos["Tono"].tiene_marca()
    herramienta.control_desgaste.setValue(0)
    assert not herramienta.grupos["Desgaste"].tiene_marca()
    herramienta.aplicar_preset("Camiseta negra")
    # Camiseta negra no quita el fondo; comparado con ese preset, Limpieza queda sin marca.
    assert not herramienta.grupos["Limpieza"].tiene_marca()
    herramienta.fijar_ajustes(brillo=10)
    assert herramienta.grupos["Tono"].tiene_marca()


def test_los_botones_de_frecuencia_no_ensanchan_el_panel(herramienta):
    """El panel tiene ancho fijo: la fila de seis botones no debe ser lo que fija su ancho mínimo.

    Se compara con los otros grupos porque las métricas de fuente de la plataforma offscreen de las
    pruebas no son las de Windows.
    """
    anchos = {nombre: grupo.minimumSizeHint().width() for nombre, grupo in herramienta.grupos.items()}
    trama = anchos.pop("Trama")
    assert trama <= max(anchos.values())


def _dialogo_de_archivo(monkeypatch) -> list:
    from image_studio.tools.halftone import panel

    llamadas = []
    monkeypatch.setattr(panel.QFileDialog, "getSaveFileName", lambda *a, **k: llamadas.append(a) or ("", ""))
    return llamadas


def test_v27_v28_aviso_de_baja_resolucion(abierta, monkeypatch, qtbot):
    """V27 y V28: 480 px a 5 in son 96 DPI reales; Cancelar no abre el diálogo de archivo."""
    llamadas = _dialogo_de_archivo(monkeypatch)
    avisos = []
    abierta.casilla_ancho.setValue(12.7)  # 5 in
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    abierta.responder_resolucion = lambda texto: avisos.append(texto) or False
    abierta.exportar_dialogo()
    assert len(avisos) == 1 and "96 DPI" in avisos[0]
    assert llamadas == []
    abierta.responder_resolucion = lambda texto: True
    abierta.exportar_dialogo()
    assert len(llamadas) == 1


def test_sin_aviso_con_resolucion_suficiente(abierta, monkeypatch, qtbot):
    llamadas = _dialogo_de_archivo(monkeypatch)
    abierta.casilla_ancho.setValue(5.08)  # 2 in: 240 DPI reales
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    abierta.responder_resolucion = lambda texto: pytest.fail("no debía avisar")
    abierta.exportar_dialogo()
    assert len(llamadas) == 1


def test_ninguno_deshabilita_el_color_y_avisa_sin_semitransparencias(abierta, qtbot):
    generacion = abierta.generacion_completa
    abierta.combo_knockout.setCurrentIndex(abierta.combo_knockout.findData(KnockoutMode.NINGUNO.value))
    for control in (abierta.control_restaurar, abierta.control_brillo, abierta.control_contraste):
        assert not control.isEnabled()
    qtbot.waitUntil(lambda: abierta.vista_al_dia and abierta.generacion_completa != generacion, timeout=15000)
    assert abierta.sesion.ajustes.knockout is KnockoutMode.NINGUNO
    # El diseño es opaco: lo que no quita la limpieza sale sólido, sin trama.
    assert (abierta._datos[60:260, 200:440, 3] == 255).all()
    assert "no tiene semitransparencias" in abierta.ultimo_mensaje


def test_preset_humo_y_transparencias_trama_solo_el_humo(herramienta, tmp_path, qtbot):
    rgb = np.zeros((200, 300, 3), np.uint8)
    rgb[...] = (180, 200, 255)
    alfa = np.zeros((200, 300), np.uint8)
    alfa[:, :150] = 255
    alfa[:, 150:] = 102  # humo al 40%
    Image.fromarray(np.dstack([rgb, alfa])).save(tmp_path / "humo.png")
    herramienta.aplicar_preset("Humo y transparencias")
    assert herramienta.abrir(tmp_path / "humo.png")
    qtbot.waitUntil(lambda: herramienta.vista_al_dia, timeout=15000)
    datos = herramienta._datos
    assert (datos[:, :140, 3] == 255).all()
    assert 0.3 < (datos[20:-20, 170:-20, 3] > 0).mean() < 0.5
    assert "no tiene semitransparencias" not in herramienta.ultimo_mensaje


class _MotorFalso:
    """Doble de RemoverCache (spec 12, S55): el sujeto es el rectángulo del degradado."""

    def __init__(self, falla=False):
        self.falla = falla
        self.llamadas = 0

    def run(self, doc, ajustes):
        from image_studio.pipeline.remove_bg import RemovalResult

        self.llamadas += 1
        if self.falla:
            raise RuntimeError("sin memoria de video")
        alfa = np.zeros(doc.rgb.shape[:2], np.float32)
        alfa[40:280, 40:440] = 1.0
        return RemovalResult(doc.rgb, alfa, None, False, "", dispositivo="falso en CPU")


def _con_motor(qtbot, tmp_path, motor):
    tool = HalftoneTool(HalftonePresetStore(), motor=motor)
    qtbot.addWidget(tool)
    tool.resize(1100, 700)
    tool.show()
    assert tool.abrir(_diseno(tmp_path / "diseño.png"))
    qtbot.waitUntil(lambda: tool.vista_al_dia, timeout=15000)
    return tool


def test_s55_proteger_sujeto_con_ia(qtbot, tmp_path):
    motor = _MotorFalso()
    tool = _con_motor(qtbot, tmp_path, motor)
    zona = (slice(60, 260), slice(120, 440))
    assert (tool._datos[zona][..., 3] == 0).any()  # el rojo oscuro sale tramado
    tool.boton_proteger_ia.click()
    qtbot.waitUntil(lambda: tool.sesion.sujeto_ia is not None and tool.vista_al_dia, timeout=15000)
    assert (tool._datos[zona][..., 3] == 255).all()
    assert (tool._datos[:30, :, 3] == 0).all()
    assert (tool.sesion.marcas[40:280, 40:440] == PROTEGER).all()
    assert "Sujeto protegido" in tool.ultimo_mensaje and "falso en CPU" in tool.ultimo_mensaje
    # Con la imagen entera a la vista llega un segundo cálculo completo: el aviso sigue.
    generacion = tool.sesion.generacion
    with qtbot.waitSignal(tool.mensaje, timeout=15000):
        tool._lanzar_completo()
    assert tool.sesion.generacion == generacion
    assert "Sujeto protegido" in tool.ultimo_mensaje
    assert tool.accion_deshacer.isEnabled()
    tool.deshacer()
    assert not tool.sesion.marcas.any()
    tool.casilla_margen_ia.setValue(-1.0)
    tool.boton_proteger_ia.click()  # misma imagen: sin volver a llamar a la IA
    assert motor.llamadas == 1
    assert (tool.sesion.marcas[40:280, 40:440] == 0).any()  # el margen encoge la zona
    assert (tool.sesion.marcas[100:220, 100:380] == PROTEGER).all()


def test_s55_fallo_de_la_ia_no_cambia_las_marcas(qtbot, tmp_path):
    tool = _con_motor(qtbot, tmp_path, _MotorFalso(falla=True))
    tool.boton_proteger_ia.click()
    qtbot.waitUntil(lambda: tool.boton_proteger_ia.isEnabled(), timeout=15000)
    assert "Error al detectar el sujeto" in tool.ultimo_mensaje
    assert "sin memoria de video" in tool.ultimo_mensaje
    assert not tool.sesion.marcas.any() and tool.sesion.sujeto_ia is None


def test_sin_imagen_el_boton_esta_deshabilitado(herramienta):
    assert not herramienta.boton_proteger_ia.isEnabled()


def test_exportar_a_un_archivo_bloqueado_avisa(abierta, archivo_bloqueado):
    assert abierta.exportar_en(archivo_bloqueado) is None
    assert abierta.ultimo_mensaje.startswith("No se pudo guardar bloqueado.png")
    assert abierta.exportar_carta(archivo_bloqueado) is None


def test_el_ancho_y_el_pincel_se_ven_en_centimetros(abierta, qtbot):
    assert abierta.casilla_ancho.suffix() == " cm" and abierta.casilla_pincel.suffix() == " cm"
    abierta.casilla_ancho.setValue(30.0)  # 8 MP: se remuestrea en otro hilo
    assert abierta.ocupado
    qtbot.waitUntil(lambda: not abierta.ocupado and abierta.vista_al_dia, timeout=30000)
    assert abierta.sesion.ancho_pulgadas == pytest.approx(30 / 2.54)
    assert abierta.sesion.forma[1] == 3543  # 30 cm a 300 DPI
    abierta.casilla_pincel.setValue(2.54)
    assert abierta._radio_px() == pytest.approx(150)  # 1 in de diámetro


def test_marcas_cuentan_como_cambio_sin_exportar(abierta, tmp_path, qtbot):
    assert abierta.cambios_sin_exportar() is None
    abierta.accion_proteger.trigger()
    abierta._trazo_inicio(QPointF(100, 100))
    abierta._trazo_fin()
    assert abierta.cambios_sin_exportar() == "las marcas de Semitonos"
    assert abierta.exportar_en(tmp_path / "salida.png") is not None
    assert abierta.cambios_sin_exportar() is None
    abierta.deshacer()
    assert abierta.cambios_sin_exportar() is None  # deshacer dejó la imagen sin marcas


def test_exportar_con_nombre_con_punto_agrega_la_extension(abierta, tmp_path):
    destino = abierta.exportar_en(tmp_path / "diseño.v2")
    assert destino == tmp_path / "diseño.v2.png" and destino.exists()


# --- la vista sigue al día después de exportar ---


@pytest.mark.parametrize("en_hilo", [False, True])
def test_exportar_deja_la_vista_al_dia(abierta, qtbot, tmp_path, en_hilo):
    exportar = abierta.exportar_en_segundo_plano if en_hilo else abierta.exportar_en
    assert exportar(tmp_path / "salida.png")
    qtbot.waitUntil(lambda: not abierta.ocupado, timeout=15000)
    assert abierta.vista_al_dia and not abierta.calculando
    assert "calculando" not in abierta.texto_sonda(400, 160)
    abierta.accion_distancia.setChecked(True)
    qtbot.waitUntil(lambda: abierta.vista_distancia_lista, timeout=15000)
    assert abierta.lienzo.capa._despues is abierta._vista_distancia


def test_exportar_con_un_trazo_abierto_recalcula_la_vista(abierta, qtbot, tmp_path):
    abierta.accion_proteger.trigger()
    abierta._trazo_inicio(QPointF(200, 150))
    assert abierta.sesion.trazo_abierto
    assert abierta.exportar_en(tmp_path / "salida.png")
    assert not abierta.sesion.trazo_abierto
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    abierta._trazo_fin()  # al soltar el botón ya no queda nada que cerrar
    assert abierta.vista_al_dia
    with Image.open(tmp_path / "salida.png") as imagen:
        np.testing.assert_array_equal(np.asarray(imagen), abierta._datos)
