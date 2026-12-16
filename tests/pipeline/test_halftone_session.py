from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from image_studio.core.halftone.render import BORRAR, PROTEGER
from image_studio.core.halftone.settings import AlphaMode, HalftoneSettings, KnockoutMode
from image_studio.core.image_io import ImageDoc
from image_studio.pipeline.halftone_session import HalftoneSession, ModoBorrador


def _doc(ancho=300, alto=200, alpha=None):
    rgb = np.zeros((alto, ancho, 3), np.uint8)
    rgb[..., 0] = np.linspace(0, 255, ancho).astype(np.uint8)[None, :]
    rgb[..., 1] = 60
    return ImageDoc(Path("arte.png"), rgb, alpha, None, None)


def test_por_defecto_conserva_los_pixeles_a_300_dpi():
    sesion = HalftoneSession(_doc())
    assert sesion.forma == (200, 300) and sesion.ancho_pulgadas == 1.0
    assert sesion.rgb is sesion.doc.rgb


def test_cambiar_ancho_remuestrea_imagen_y_marcas_y_reinicia_historial():
    sesion = HalftoneSession(_doc())
    sesion.borrador.radio = 10
    sesion.begin_stroke(150, 100)
    sesion.end_stroke()
    assert sesion.history.puede_deshacer
    sesion.set_ancho(2.0)
    assert sesion.forma == (400, 600)
    assert sesion.marcas[200, 300] == PROTEGER
    assert not sesion.history.puede_deshacer


def test_el_ancho_no_tiene_techo():
    sesion = HalftoneSession(_doc(ancho=60, alto=40))
    sesion.set_ancho(40)  # más de las antiguas 30 pulgadas
    assert sesion.ancho_pulgadas == 40 and sesion.forma == (8000, 12000)
    sesion.set_ancho(0.1)
    assert sesion.ancho_pulgadas == 1.0


def test_una_imagen_enorme_se_abre_a_30_pulgadas_y_se_puede_agrandar():
    sesion = HalftoneSession(_doc(ancho=12000, alto=60))
    assert sesion.ancho_pulgadas == 30 and sesion.forma[1] == 9000
    sesion.set_ancho(40)
    assert sesion.forma[1] == 12000


def test_s7_la_exportacion_es_igual_a_la_vista_previa(tmp_path):
    sesion = HalftoneSession(_doc(), HalftoneSettings(patron="diamante", lpi=45))
    _, vista = sesion.render()
    ruta = sesion.export(tmp_path / "salida ñ.png")
    with Image.open(ruta) as imagen:
        assert imagen.mode == "RGBA"
        assert round(imagen.info["dpi"][0]) == 300
        np.testing.assert_array_equal(np.asarray(imagen), vista)
    assert set(np.unique(vista[..., 3])) <= {0, 255}


def test_un_rectangulo_coincide_con_la_imagen_completa():
    sesion = HalftoneSession(_doc(), HalftoneSettings(angulo=45))
    _, todo = sesion.render()
    rect, parte = sesion.render((40, 30, 170, 120))
    assert rect == (40, 30, 170, 120)
    np.testing.assert_array_equal(parte, todo[30:120, 40:170])
    assert sesion.render((400, 400, 500, 500)) is None


def test_s10_cambiar_solo_el_lpi_no_recalcula_las_etapas_anteriores():
    sesion = HalftoneSession(_doc())
    sesion.render()
    antes = dict(sesion.contadores)
    sesion.set_ajustes(HalftoneSettings(lpi=45))
    sesion.render()
    for etapa in ("imagen", "limpieza", "visible", "cobertura"):
        assert sesion.contadores[etapa] == antes.get(etapa, 0), etapa
    assert sesion.contadores["umbral"] == antes["umbral"] + 1
    sesion.set_ajustes(HalftoneSettings(lpi=45, alcance=50))
    sesion.render()
    assert sesion.contadores["cobertura"] == antes["cobertura"] + 1
    assert sesion.contadores["limpieza"] == antes["limpieza"]


def test_un_resultado_de_generacion_vieja_se_descarta_y_no_queda_en_cache():
    sesion = HalftoneSession(_doc())
    vieja = sesion.nueva_generacion()
    sesion.nueva_generacion()
    assert sesion.render(generacion=vieja) is None
    assert sesion.render(generacion=sesion.generacion) is not None


def test_borradores_y_s11_deshacer_50_trazos():
    sesion = HalftoneSession(_doc())
    original = sesion.marcas.copy()
    rng = np.random.default_rng(1)
    modos = list(ModoBorrador)
    for i in range(50):
        sesion.borrador.modo = modos[i % 3]
        sesion.borrador.radio = float(rng.integers(3, 20))
        x, y = rng.integers(0, 300), rng.integers(0, 200)
        sesion.begin_stroke(x, y)
        sesion.move_stroke(x + 30, y + 10)
        sesion.end_stroke()
    assert (sesion.marcas == BORRAR).any() and (sesion.marcas == PROTEGER).any()
    while sesion.history.puede_deshacer:
        sesion.undo()
    np.testing.assert_array_equal(sesion.marcas, original)


def test_borrar_quita_la_tinta_y_limpiar_todo_la_devuelve():
    doc = _doc()
    doc.rgb[...] = 255
    sesion = HalftoneSession(doc)
    sesion.borrador.modo = ModoBorrador.BORRAR
    sesion.borrador.radio = 20
    sesion.begin_stroke(100, 100)
    sesion.end_stroke()
    _, salida = sesion.render()
    assert salida[100, 100, 3] == 0 and salida[10, 10, 3] == 255
    sesion.clear_marks()
    _, salida = sesion.render()
    assert salida[100, 100, 3] == 255
    sesion.undo()
    assert sesion.marcas[100, 100] == BORRAR


def test_hay_tinta():
    doc = _doc()
    doc.rgb[...] = 0
    sesion = HalftoneSession(doc)
    _, salida = sesion.render()
    assert not HalftoneSession.hay_tinta(salida)


def test_alfa_original_y_fondo_detectado():
    alfa = np.ones((200, 300), np.float32)
    alfa[:, :20] = 0.0
    sesion = HalftoneSession(_doc(alpha=alfa), HalftoneSettings(quitar_fondo=True))
    _, salida = sesion.render()
    assert (salida[:, :20, 3] == 0).all()
    assert sesion.ultimo_fondo is not None


def test_vista_parcial_sin_cache_coincide_con_la_completa():
    doc = _doc()
    doc.rgb[90:110, :, :] = 255  # franja sólida para que bordes limpios actúe en el borde del rectángulo
    ajustes = HalftoneSettings(bordes_limpios_px=4, alcance=60)
    parcial = HalftoneSession(doc, ajustes)
    parcial.borrador.radio = 6
    parcial.begin_stroke(120, 60)
    parcial.end_stroke()
    rect, zona = parcial.render((100, 50, 200, 100))
    assert parcial.contadores["cobertura_parcial"] == 1 and parcial.contadores["cobertura"] == 0
    _, todo = parcial.render()
    np.testing.assert_array_equal(zona, todo[50:100, 100:200])


def test_s17_cambiar_solo_el_color_de_tinta_no_recalcula_las_etapas_anteriores():
    sesion = HalftoneSession(_doc(), HalftoneSettings(tinta="unica"))
    sesion.render()
    antes = dict(sesion.contadores)
    sesion.set_ajustes(HalftoneSettings(tinta="unica", color_tinta=(255, 255, 255)))
    _, salida = sesion.render()
    for etapa in ("imagen", "limpieza", "visible", "cobertura", "umbral"):
        assert sesion.contadores[etapa] == antes.get(etapa, 0), etapa
    assert (salida[salida[..., 3] > 0][:, :3] == 255).all()


@pytest.mark.parametrize("cambio", [{"brillo": 20}, {"contraste": -30}, {"tinta": "unica"}])
def test_tono_y_modo_de_tinta_recalculan_la_cobertura(cambio):
    sesion = HalftoneSession(_doc())
    sesion.render()
    antes = sesion.contadores["cobertura"]
    sesion.set_ajustes(HalftoneSettings(**cambio))
    sesion.render()
    assert sesion.contadores["cobertura"] == antes + 1


def test_s7_en_tinta_unica(tmp_path):
    ajustes = HalftoneSettings(tinta="unica", color_tinta=(10, 200, 30), brillo=15, contraste=40)
    sesion = HalftoneSession(_doc(), ajustes)
    _, vista = sesion.render()
    ruta = sesion.export(tmp_path / "una tinta.png")
    with Image.open(ruta) as imagen:
        np.testing.assert_array_equal(np.asarray(imagen), vista)
    assert (vista[vista[..., 3] > 0][:, :3] == (10, 200, 30)).all()


def test_vista_parcial_con_tono_y_tinta_unica_coincide_con_la_completa():
    ajustes = HalftoneSettings(tinta="unica", knockout="blanco", brillo=-10, contraste=50, angulo=45)
    sesion = HalftoneSession(_doc(), ajustes)
    rect, zona = sesion.render((37, 21, 211, 133))
    assert sesion.contadores["cobertura_parcial"] == 1
    _, todo = sesion.render()
    np.testing.assert_array_equal(zona, todo[21:133, 37:211])


def test_s20_vista_parcial_con_punto_y_hueco_minimos_coincide_con_la_completa():
    ajustes = HalftoneSettings(punto_minimo_mm=0.6, hueco_minimo_mm=0.5, descartar=0, angulo=33, lpi=20)
    for rect in ((37, 21, 211, 133), (0, 0, 64, 64), (250, 150, 300, 200)):
        sesion = HalftoneSession(_doc(), ajustes)
        _, zona = sesion.render(rect)
        assert sesion.contadores["cobertura_parcial"] == 1
        _, todo = sesion.render()
        x0, y0, x1, y1 = rect
        np.testing.assert_array_equal(zona, todo[y0:y1, x0:x1])


def test_la_exportacion_aplica_el_punto_minimo(tmp_path):
    sesion = HalftoneSession(_doc(), HalftoneSettings(punto_minimo_mm=0.5, descartar=0))
    _, vista = sesion.render()
    sin = HalftoneSession(_doc(), HalftoneSettings(punto_minimo_mm=0, descartar=0)).render()[1]
    assert (vista[..., 3] > 0).sum() < (sin[..., 3] > 0).sum()


def test_cambiar_el_punto_minimo_no_recalcula_la_cobertura():
    sesion = HalftoneSession(_doc())
    sesion.render()
    antes = dict(sesion.contadores)
    sesion.set_ajustes(HalftoneSettings(punto_minimo_mm=0.5, hueco_minimo_mm=0.3))
    sesion.render()
    for etapa in ("limpieza", "visible", "cobertura", "umbral"):
        assert sesion.contadores[etapa] == antes.get(etapa, 0), etapa


def test_desgaste_en_la_sesion_parcial_y_caches():
    ajustes = HalftoneSettings(desgaste=40, escala_desgaste_mm=2, semilla=1)
    sesion = HalftoneSession(_doc(), ajustes)
    _, zona = sesion.render((37, 21, 211, 133))
    _, todo = sesion.render()
    np.testing.assert_array_equal(zona, todo[21:133, 37:211])
    antes = dict(sesion.contadores)
    sesion.set_ajustes(HalftoneSettings(desgaste=40, escala_desgaste_mm=2, semilla=2))
    _, otra = sesion.render()
    assert sesion.contadores["limpieza"] == antes["limpieza"]
    assert sesion.contadores["cobertura"] == antes["cobertura"] + 1
    assert not np.array_equal(todo, otra)


def test_estocastico_recalcula_la_trama_al_cambiar_el_punto_minimo():
    sesion = HalftoneSession(_doc(), HalftoneSettings(patron="estocastico", punto_minimo_mm=0.1))
    _, a = sesion.render()
    sesion.set_ajustes(HalftoneSettings(patron="estocastico", punto_minimo_mm=0.5))
    _, b = sesion.render()
    esperado = HalftoneSession(_doc(), HalftoneSettings(patron="estocastico", punto_minimo_mm=0.5)).render()[1]
    np.testing.assert_array_equal(b, esperado)
    assert not np.array_equal(a, b)


@pytest.mark.parametrize(
    "ajustes",
    [HalftoneSettings(), HalftoneSettings(desgaste=30, escala_desgaste_mm=2, bordes_limpios_px=3, punto_minimo_mm=0.4)],
)
def test_s33_la_sonda_coincide_con_la_salida_completa(ajustes):
    sesion = HalftoneSession(_doc(), ajustes)
    _, salida = sesion.render()
    cov = sesion._guardada("cobertura")[1]
    rng = np.random.default_rng(0)
    alto, ancho = sesion.forma
    for x, y in zip(rng.integers(0, ancho, 1000), rng.integers(0, alto, 1000)):
        s = sesion.sondear(int(x), int(y))
        assert s.tinta == (salida[y, x, 3] > 0), (x, y)
        assert s.cobertura == pytest.approx(float(cov[y, x]), abs=1e-6), (x, y)
    assert sesion.sondear(-1, 0) is None and sesion.sondear(ancho, 0) is None


# --- cambiar la imagen desde el espacio de trabajo (spec 10.5) ---


def _trazo(sesion, x, y, radio=10):
    sesion.borrador.radio = radio
    sesion.begin_stroke(x, y)
    sesion.end_stroke()


def test_cambiar_imagen_lleva_las_marcas_con_el_recorte():
    sesion = HalftoneSession(_doc(900, 600), HalftoneSettings(lpi=20))
    _trazo(sesion, 450, 300)
    recorte = _doc(450, 300)
    traslacion = np.array([[1.0, 0, 300], [0, 1.0, 200], [0, 0, 1]])
    assert sesion.cambiar_imagen(recorte, traslacion)
    assert sesion.forma == (300, 450) and sesion.ancho_pulgadas == 1.5
    assert sesion.marcas[100, 150] == PROTEGER and sesion.marcas[0, 0] == 0
    assert sesion.ajustes.lpi == 20 and sesion.rgb is recorte.rgb
    assert not sesion.history.puede_deshacer


def test_cambiar_imagen_conserva_la_escala_de_impresion_elegida():
    sesion = HalftoneSession(_doc(600, 400))
    sesion.set_ancho(4.0)  # 1200 px de impresión para 600 de imagen
    _trazo(sesion, 300, 200)  # en píxeles de impresión: centro de la imagen 600x400 a 2x
    traslacion = np.array([[1.0, 0, 150], [0, 1.0, 100], [0, 0, 1]])
    sesion.cambiar_imagen(_doc(300, 200), traslacion)
    assert sesion.ancho_pulgadas == 2.0 and sesion.forma == (400, 600)
    # El punto (300, 200) de impresión vieja es (149.75, 99.75) en la imagen vieja.
    assert sesion.marcas[0, 0] == PROTEGER


def test_cambiar_imagen_sin_mover_pixeles_conserva_marcas_e_historial():
    sesion = HalftoneSession(_doc())
    _trazo(sesion, 150, 100)
    marcas = sesion.marcas.copy()
    otra = _doc()
    otra.rgb[...] = 128
    assert sesion.cambiar_imagen(otra, np.eye(3))
    assert np.array_equal(sesion.marcas, marcas) and sesion.history.puede_deshacer
    assert sesion.rgb is otra.rgb


def test_cambiar_imagen_sin_transformacion_borra_las_marcas():
    sesion = HalftoneSession(_doc())
    _trazo(sesion, 150, 100)
    assert not sesion.cambiar_imagen(_doc(), None)
    assert not sesion.marcas.any()


def test_s47_hay_semitransparencias():
    assert not HalftoneSession(_doc()).hay_semitransparencias
    binaria = np.ones((200, 300), np.float32)
    binaria[:, :100] = 0.0
    assert not HalftoneSession(_doc(alpha=binaria)).hay_semitransparencias
    humo = binaria.copy()
    humo[50:60, 150:160] = 0.4
    assert HalftoneSession(_doc(alpha=humo)).hay_semitransparencias


def test_ninguno_un_rectangulo_coincide_con_la_imagen_completa():
    alpha = np.tile(np.linspace(0, 1, 300, dtype=np.float32), (200, 1))
    sesion = HalftoneSession(_doc(alpha=alpha), HalftoneSettings(knockout="ninguno", restaurar=80))
    _, todo = sesion.render()
    _, parte = sesion.render((40, 30, 220, 170))
    np.testing.assert_array_equal(parte, todo[30:170, 40:220])


class _MotorFalso:
    """Doble de RemoverCache: devuelve un sujeto fijo y cuenta las llamadas."""

    def __init__(self, alfa):
        self.alfa = alfa
        self.llamadas = []

    def run(self, doc, ajustes):
        from image_studio.pipeline.remove_bg import RemovalResult

        self.llamadas.append(ajustes)
        return RemovalResult(doc.rgb, self.alfa, None, False, "", dispositivo="falso en CPU")


def _sujeto(alto=200, ancho=300):
    alfa = np.zeros((alto, ancho), np.float32)
    alfa[50:150, 100:200] = 1.0
    return alfa


def test_detectar_sujeto_usa_birefnet_sin_matting():
    from image_studio.pipeline.halftone_session import detectar_sujeto

    motor = _MotorFalso(_sujeto())
    alfa, dispositivo = detectar_sujeto(motor, _doc())
    ajustes = motor.llamadas[0]
    assert (ajustes.modelo, ajustes.matting, ajustes.limpieza_color) == ("birefnet", False, False)
    assert alfa.dtype == np.float32 and dispositivo == "falso en CPU"


def test_s52_suma_respeta_borrar_y_conserva_proteger():
    sesion = HalftoneSession(_doc())
    assert sesion.forma == (200, 300)
    sesion.marcas[60:70, 110:120] = BORRAR
    sesion.marcas[0:10, 0:10] = PROTEGER
    sesion.sujeto_ia = _sujeto()
    fraccion = sesion.proteger_sujeto(0.0)
    assert fraccion == pytest.approx(100 * 100 / (200 * 300))
    assert (sesion.marcas[60:70, 110:120] == BORRAR).all()
    assert (sesion.marcas[0:10, 0:10] == PROTEGER).all()
    dentro = np.zeros((200, 300), bool)
    dentro[50:150, 100:200] = True
    dentro[60:70, 110:120] = False
    assert (sesion.marcas[dentro] == PROTEGER).all()
    fuera = ~dentro
    fuera[0:10, 0:10] = False
    fuera[60:70, 110:120] = False
    assert not sesion.marcas[fuera].any()


def test_s53_un_solo_paso_del_historial():
    sesion = HalftoneSession(_doc())
    antes = sesion.marcas.copy()
    sesion.sujeto_ia = _sujeto()
    sesion.proteger_sujeto(1.0)
    assert sesion.marcas.any()
    sesion.undo()
    assert np.array_equal(sesion.marcas, antes)
    assert not sesion.history.puede_deshacer


def test_margen_encoge_lo_protegido():
    sesion = HalftoneSession(_doc())
    sesion.sujeto_ia = _sujeto()
    normal = sesion.proteger_sujeto(0.0)
    sesion.undo()
    encogido = sesion.proteger_sujeto(-1.0)  # 12 px a 300 DPI
    assert encogido == pytest.approx((100 - 24) ** 2 / (200 * 300), rel=0.05)
    assert encogido < normal


def test_sujeto_vacio_no_agrega_paso():
    sesion = HalftoneSession(_doc())
    sesion.sujeto_ia = np.zeros((200, 300), np.float32)
    assert sesion.proteger_sujeto(0.0) == 0.0
    assert not sesion.history.puede_deshacer and not sesion.marcas.any()


def test_s54_cambiar_imagen_descarta_la_mascara():
    sesion = HalftoneSession(_doc())
    sesion.sujeto_ia = _sujeto()
    sesion.cambiar_imagen(_doc(), np.eye(3))
    assert sesion.sujeto_ia is None


def test_sujeto_protegido_sale_solido_en_ninguno():
    alpha = np.full((200, 300), 0.3, np.float32)
    sesion = HalftoneSession(_doc(alpha=alpha), HalftoneSettings(knockout=KnockoutMode.NINGUNO, semitransparencia=AlphaMode.TRAMAR))
    sesion.sujeto_ia = _sujeto()
    sesion.proteger_sujeto(0.0)
    _, salida = sesion.render()
    assert (salida[50:150, 100:200, 3] == 255).all()
    fuera = salida[:, :90, 3]
    assert 0.1 < (fuera > 0).mean() < 0.6


# --- fase 4: los parciales no rehacen trabajo de la imagen completa ---


def test_un_trazo_no_recalcula_el_alfa_visible_de_toda_la_imagen():
    sesion = HalftoneSession(_doc())
    sesion.render()
    antes = dict(sesion.contadores)
    sesion.borrador.radio = 6
    sesion.begin_stroke(120, 60)
    sesion.move_stroke(140, 70)
    rect, zona = sesion.render((100, 50, 200, 100))
    assert sesion.contadores["visible"] == antes["visible"]
    assert sesion.contadores["visible_parcial"] == antes.get("visible_parcial", 0) + 1
    assert sesion.contadores["limpieza"] == antes["limpieza"]
    sesion.end_stroke()
    _, todo = sesion.render()
    np.testing.assert_array_equal(zona, todo[50:100, 100:200])


def test_la_sonda_no_depende_de_la_cache_completa():
    sesion = HalftoneSession(_doc())
    sesion.render()
    antes = [sesion.sondear(x, y) for x, y in ((0, 0), (100, 60), (200, 120))]
    sesion.liberar_caches()
    despues = [sesion.sondear(x, y) for x, y in ((0, 0), (100, 60), (200, 120))]
    assert despues == antes
    assert sesion.contadores["visible"] == 1  # solo el del render completo inicial
