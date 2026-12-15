from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from image_studio.core.edit.settings import CropSettings, Gama, HueSaturationSettings, ResizeSettings
from image_studio.core.image_io import ImageDoc
from image_studio.pipeline.edit_session import EditDocSession


def _doc(ancho=120, alto=80, dpi=(72.0, 72.0)):
    rgb = np.random.default_rng(0).integers(0, 256, (alto, ancho, 3), dtype=np.uint8)
    return ImageDoc(Path("foto.png"), rgb, None, dpi, None)


def test_abrir_crea_el_primer_paso():
    s = EditDocSession(_doc())
    assert [p.nombre for p in s.pasos] == ["Abrir"] and s.indice == 0
    assert s.dpi == 72.0 and s.forma == (80, 120)
    assert EditDocSession(_doc(dpi=None)).dpi == 300.0


def test_aplicar_los_tres_modos_y_el_historial():
    s = EditDocSession(_doc())
    s.recortar(CropSettings(cx=60, cy=40, ancho=100, alto=60))
    assert s.forma == (60, 100)
    s.tono_saturacion(HueSaturationSettings().con_gama(Gama.TODOS, saturacion=-100))
    assert (s.rgb[..., 0] == s.rgb[..., 1]).all()
    s.tamano(ResizeSettings(ancho_px=50, alto_px=30, dpi=150))
    assert s.forma == (30, 50) and s.dpi == 150.0
    assert [p.nombre for p in s.pasos] == ["Abrir", "Recortar", "Tono y saturación", "Tamaño de imagen"]
    s.deshacer()
    assert s.forma == (60, 100) and s.puede_rehacer
    s.ir_a(0)
    assert s.forma == (80, 120)
    s.rehacer()
    assert s.forma == (60, 100)
    # Aplicar algo nuevo descarta lo que se podía rehacer.
    s.tamano(ResizeSettings(ancho_px=10, alto_px=6, dpi=72))
    assert len(s.pasos) == 3 and not s.puede_rehacer


def test_e8_tamano_sin_remuestrear():
    s = EditDocSession(_doc(dpi=(300.0, 300.0)))
    antes = s.rgb.copy()
    s.tamano(ResizeSettings(ancho_px=120, alto_px=80, dpi=150, remuestrear=False))
    np.testing.assert_array_equal(s.rgb, antes)
    assert s.dpi == 150.0


def test_medida_de_impresion_fija_la_resolucion():
    from image_studio.core.edit.settings import Unidad

    s = EditDocSession(_doc())
    s.recortar(CropSettings(cx=60, cy=40, ancho=40, alto=60, medida=(10, 15, Unidad.CM, 300)))
    assert s.forma == (1772, 1181) and s.dpi == 300.0


def test_e10_veinte_pasos_y_deshacer_todo():
    s = EditDocSession(_doc())
    original = s.rgb.copy()
    for i in range(20):
        s.tono_saturacion(HueSaturationSettings().con_gama(Gama.TODOS, tono=5 + i))
    while s.puede_deshacer:
        s.deshacer()
    np.testing.assert_array_equal(s.rgb, original)


def test_limite_del_historial_descarta_los_mas_viejos():
    s = EditDocSession(_doc(), max_pasos=5)
    for i in range(8):
        s.tono_saturacion(HueSaturationSettings().con_gama(Gama.TODOS, tono=i + 1))
    assert len(s.pasos) == 5 and s.descartados == 4
    assert s.pasos[0].nombre != "Abrir"


def test_vista_previa_de_un_recorte_de_la_imagen():
    s = EditDocSession(_doc())
    ajustes = HueSaturationSettings().con_gama(Gama.TODOS, tono=90)
    parte = s.vista_previa_tono(ajustes, (10, 20, 50, 60))
    completa = s.vista_previa_tono(ajustes)
    np.testing.assert_array_equal(parte, completa[20:60, 10:50])
    assert len(s.pasos) == 1  # la vista previa no aplica nada


def test_documento_independiente_y_exportar(tmp_path):
    s = EditDocSession(_doc())
    doc = s.documento()
    doc.rgb[...] = 0
    assert s.rgb.any()
    assert doc.dpi == (72.0, 72.0)
    ruta = s.exportar(tmp_path / "salida ñ.png")
    with Image.open(ruta) as imagen:
        assert imagen.size == (120, 80) and round(imagen.info["dpi"][0]) == 72
    jpg = s.exportar(tmp_path / "salida.jpg")
    assert jpg.suffix == ".jpg"


def test_la_rotacion_agrega_alfa_y_se_conserva():
    s = EditDocSession(_doc())
    assert s.alpha is None
    s.recortar(CropSettings(cx=60, cy=40, ancho=120, alto=80, angulo=20))
    assert s.alpha is not None and s.alpha[0, 0] == pytest.approx(0.0)
    assert s.documento().alpha is not None


def test_quitar_fondo_agrega_un_paso_con_alfa():
    sesion = EditDocSession(_doc())
    alto, ancho = sesion.forma
    alfa = np.zeros((alto, ancho), np.float32)
    alfa[5:20, 5:20] = 1.0
    rgb = np.full((alto, ancho, 3), 9, np.uint8)
    sesion.quitar_fondo(rgb, alfa)
    assert sesion.actual.nombre == "Quitar fondo"
    np.testing.assert_array_equal(sesion.alpha, alfa)
    np.testing.assert_array_equal(sesion.rgb, rgb)
    sesion.deshacer()
    assert sesion.alpha is None
    sesion.rehacer()
    assert sesion.actual.nombre == "Quitar fondo"
    with pytest.raises(ValueError):
        sesion.quitar_fondo(rgb[:-1], alfa[:-1])


def test_exportar_con_ajustes_para_dtf(tmp_path):
    from image_studio.core.export import ExportSettings

    s = EditDocSession(_doc(dpi=(150.0, 150.0)))
    alto, ancho = s.forma
    alfa = np.zeros((alto, ancho), np.float32)
    alfa[10:60, 10:90] = 1.0
    alfa[10:60, 8:10] = 0.6
    s.quitar_fondo(s.rgb.copy(), alfa)
    ruta = s.exportar(tmp_path / "dtf.png", ExportSettings(alfa_dtf=True, contraer_px=0, motas_mm=0))
    with Image.open(ruta) as imagen:
        assert set(np.unique(np.asarray(imagen)[..., 3])) <= {0, 255}
        assert round(imagen.info["dpi"][0]) == 150
    assert s.ultimo_conteo_dtf == 100
    s.exportar(tmp_path / "normal.png")
    assert s.ultimo_conteo_dtf is None


# --- transformación entre pasos (spec 10.5) ---


def test_transformacion_entre_pasos_hacia_adelante_y_hacia_atras():
    s = EditDocSession(_doc())
    abrir = s.actual
    s.recortar(CropSettings(cx=60, cy=40, ancho=100, alto=60))  # esquina en (10, 10)
    s.tono_saturacion(HueSaturationSettings().con_gama(Gama.TODOS, saturacion=-50))
    s.tamano(ResizeSettings(ancho_px=50, alto_px=30, dpi=150))  # mitad
    final = s.actual
    adelante = s.transformacion(abrir, final)
    # El píxel 0 del final cubre los píxeles 0 y 1 del recorte: su centro está en 0.5.
    assert np.allclose(adelante @ [0, 0, 1], [10.5, 10.5, 1])
    atras = s.transformacion(final, abrir)
    assert np.allclose(atras @ [10.5, 10.5, 1], [0, 0, 1])
    assert np.allclose(s.transformacion(final, final), np.eye(3))


def test_tono_no_mueve_pixeles():
    s = EditDocSession(_doc())
    abrir = s.actual
    s.tono_saturacion(HueSaturationSettings().con_gama(Gama.TODOS, saturacion=-50))
    assert s.actual.matriz is None
    assert np.allclose(s.transformacion(abrir, s.actual), np.eye(3))


def test_transformacion_de_un_paso_descartado_es_none():
    s = EditDocSession(_doc())
    s.recortar(CropSettings(cx=60, cy=40, ancho=100, alto=60))
    descartado = s.actual
    s.deshacer()
    s.tamano(ResizeSettings(ancho_px=60, alto_px=40, dpi=72))  # otra rama
    assert s.transformacion(descartado, s.actual) is None


def test_la_matriz_del_recorte_girado_sigue_al_contenido():
    rgb = np.zeros((80, 120, 3), np.uint8)
    rgb[20:30, 30:40] = 255
    s = EditDocSession(ImageDoc(Path("a.png"), rgb, None, None, None))
    abrir = s.actual
    s.recortar(CropSettings(cx=60, cy=40, ancho=120, alto=80, angulo=30.0))
    ys, xs = np.nonzero(s.rgb[..., 0] > 128)
    centro = s.transformacion(abrir, s.actual) @ [xs.mean(), ys.mean(), 1]
    assert np.allclose(centro[:2], [34.5, 24.5], atol=1.0)


def test_quitar_tablero_es_un_paso_que_se_deshace():
    """V29: el tablero dibujado pasa a transparente y Deshacer lo restaura."""
    from image_studio.core.revision_dtf import detectar_tablero

    ys, xs = np.mgrid[0:120, 0:160]
    gris = np.where((xs // 10 + ys // 10) % 2 == 0, 255, 204).astype(np.uint8)
    rgb = np.repeat(gris[..., None], 3, axis=2)
    rgb[40:80, 50:110] = (200, 30, 40)
    s = EditDocSession(ImageDoc(Path("ia.png"), rgb, None, None, None))
    s.quitar_tablero(detectar_tablero(s.rgb, s.alpha))
    assert [p.nombre for p in s.pasos] == ["Abrir", "Quitar tablero"]
    assert s.alpha[0, 0] == 0.0 and s.alpha[60, 80] == 1.0
    s.deshacer()
    assert s.alpha is None


def _alfa_degradado(sesion):
    alto, ancho = sesion.forma
    return np.tile(np.linspace(0.0, 1.0, ancho, dtype=np.float32), (alto, 1))


def test_el_alfa_de_los_pasos_viejos_ocupa_la_mitad():
    sesion = EditDocSession(_doc())
    alfa = _alfa_degradado(sesion)
    sesion.quitar_fondo(np.zeros((*sesion.forma, 3), np.uint8), alfa)
    viejo = sesion.actual
    sesion.recortar(CropSettings(0, 0, 60, 40))
    assert viejo.comprimido and viejo.bytes == viejo.rgb.nbytes + alfa.size * 2
    assert not sesion.actual.comprimido and sesion.alpha.dtype == np.float32


def test_volver_a_un_paso_comprimido_recupera_su_alfa():
    sesion = EditDocSession(_doc())
    alfa = _alfa_degradado(sesion)
    sesion.quitar_fondo(np.zeros((*sesion.forma, 3), np.uint8), alfa)
    sesion.recortar(CropSettings(0, 0, 60, 40))
    sesion.deshacer()
    assert not sesion.actual.comprimido and sesion.alpha.dtype == np.float32
    np.testing.assert_allclose(sesion.alpha, alfa, atol=1 / 65535)
    # El error no cambia ningún valor de 8 bits del PNG exportado.
    np.testing.assert_array_equal(np.rint(sesion.alpha * 255), np.rint(alfa * 255))
    sesion.ir_a(0)
    sesion.ir_a(1)
    np.testing.assert_allclose(sesion.alpha, alfa, atol=1 / 65535)


def test_el_alfa_compartido_con_el_paso_actual_no_se_duplica():
    sesion = EditDocSession(_doc())
    sesion.quitar_fondo(np.zeros((*sesion.forma, 3), np.uint8), _alfa_degradado(sesion))
    sesion.tono_saturacion(HueSaturationSettings().con_gama(Gama.TODOS, tono=10))
    anterior, actual = sesion.pasos[-2:]
    assert not anterior.comprimido and anterior._alpha is actual._alpha
    assert sesion.bytes_usados == sum(p.rgb.nbytes for p in sesion.pasos) + actual._alpha.nbytes
