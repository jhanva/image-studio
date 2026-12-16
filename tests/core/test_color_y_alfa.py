"""Fase 6: alfa premultiplicado al remuestrear, perfil de color y tamaño real exportado."""

import io
import xml.etree.ElementTree as ET

import cv2
import numpy as np
import pytest
from PIL import Image, ImageCms

from image_studio.core.color import a_srgb
from image_studio.core.edit.resize import remuestrear_premultiplicado
from image_studio.core.export import describir_tamano
from image_studio.core.image_io import ImageDoc


def _borde_sobre_basura(n: int = 64):
    """Mitad izquierda blanca opaca; mitad derecha transparente con color rojo sin sentido."""
    rgb = np.zeros((n, n, 3), np.uint8)
    rgb[:, : n // 2] = 255
    rgb[:, n // 2 :] = (255, 0, 0)
    alpha = np.zeros((n, n), np.float32)
    alpha[:, : n // 2] = 1.0
    return rgb, alpha


@pytest.mark.parametrize("interpolacion", [cv2.INTER_LANCZOS4, cv2.INTER_AREA, cv2.INTER_LINEAR])
def test_premultiplicado_no_tine_los_bordes(interpolacion):
    rgb, alpha = _borde_sobre_basura()
    color, alfa = remuestrear_premultiplicado(rgb, alpha, (27, 27), interpolacion)
    borde = (alfa > 0.02) & (alfa < 0.98)
    assert borde.any()
    assert (color[borde] >= 250).all()  # blanco, no rosado
    ingenuo = cv2.resize(rgb, (27, 27), interpolation=interpolacion)
    assert (ingenuo[borde][:, 1] < 240).any()  # sin premultiplicar sí se tiñe


def test_premultiplicado_opaco_es_el_remuestreo_directo():
    rgb = np.random.default_rng(1).integers(0, 256, (50, 70, 3), dtype=np.uint8)
    color, alfa = remuestrear_premultiplicado(rgb, np.ones((50, 70), np.float32), (35, 25), cv2.INTER_LANCZOS4)
    np.testing.assert_array_equal(color, cv2.resize(rgb, (35, 25), interpolation=cv2.INTER_LANCZOS4))
    assert alfa.dtype == np.float32 and (alfa == 1.0).all()


def test_premultiplicado_por_franjas_es_igual_a_una_pasada(monkeypatch):
    from image_studio.core.edit import resize as modulo

    rng = np.random.default_rng(2)
    rgb = rng.integers(0, 256, (90, 80, 3), dtype=np.uint8)
    alpha = rng.random((90, 80)).astype(np.float32)
    entero = remuestrear_premultiplicado(rgb, alpha, (61, 47), cv2.INTER_LANCZOS4)
    monkeypatch.setattr(modulo, "_FILAS_TROZO", 7)
    franjas = remuestrear_premultiplicado(rgb, alpha, (61, 47), cv2.INTER_LANCZOS4)
    np.testing.assert_array_equal(entero[0], franjas[0])
    np.testing.assert_array_equal(entero[1], franjas[1])


def test_semitonos_remuestrea_premultiplicado():
    from image_studio.pipeline.halftone_session import HalftoneSession

    rgb, alpha = _borde_sobre_basura(1200)
    sesion = HalftoneSession(ImageDoc("x.png", rgb, alpha, None, None))
    sesion.set_ancho(1.71)  # 513 px: el borde cae a mitad de un píxel
    borde = (sesion.alpha > 0.02) & (sesion.alpha < 0.98)
    assert borde.any() and (sesion.rgb[borde] >= 250).all()


# --- perfil de color ---


def test_a_srgb_sin_perfil_o_con_srgb_no_cambia_nada():
    colores = np.array([[10, 200, 30], [128, 128, 128]], np.uint8)
    np.testing.assert_array_equal(a_srgb(colores, None), colores)
    np.testing.assert_array_equal(a_srgb(colores, b"no es un perfil"), colores)
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    np.testing.assert_array_equal(a_srgb(colores, srgb), colores)


def test_a_srgb_convierte_desde_un_perfil_amplio(perfil_rgb_amplio):
    colores = np.array([[60, 150, 60]], np.uint8)
    convertido = a_srgb(colores, perfil_rgb_amplio)
    assert not np.array_equal(convertido, colores)
    assert convertido[0, 1] > colores[0, 1]  # el verde de Adobe RGB es más saturado en sRGB


def test_png_de_semitonos_y_vector_llevan_el_perfil_y_el_svg_va_en_srgb(tmp_path, perfil_rgb_amplio):
    from image_studio.pipeline.halftone_session import HalftoneSession
    from image_studio.pipeline.vector_session import VectorSession

    rgb = np.full((80, 80, 3), (245, 245, 240), np.uint8)
    rgb[20:60, 20:60] = (60, 150, 60)
    doc = ImageDoc(tmp_path / "x.png", rgb, None, (300.0, 300.0), perfil_rgb_amplio)
    with Image.open(HalftoneSession(doc).export(tmp_path / "s.png")) as imagen:
        assert imagen.info.get("icc_profile") == perfil_rgb_amplio
    vector = VectorSession(doc)
    with Image.open(vector.export_png(tmp_path / "v.png", 1.0)) as imagen:
        assert imagen.info.get("icc_profile") == perfil_rgb_amplio
    svg = ET.parse(vector.export_svg(tmp_path / "v.svg", 1.0)).getroot()
    rellenos = {p.get("fill") for p in svg.iter("{http://www.w3.org/2000/svg}path")}
    esperado = "#{:02x}{:02x}{:02x}".format(*a_srgb(np.array([[60, 150, 60]]), perfil_rgb_amplio)[0])
    assert esperado in rellenos and "#3c963c" not in rellenos


# --- tamaño real ---


def test_describir_tamano():
    assert describir_tamano(3543, 2362, 300) == "3543x2362 px, 30.00 x 20.00 cm a 300 DPI"
    assert describir_tamano(100, 160, 300, "webp") == "100x160 px, sin DPI en WebP"


def test_editar_informa_el_tamano_recortado_y_los_dpi_pedidos(tmp_path):
    from image_studio.core.export import ExportSettings
    from image_studio.pipeline.edit_session import EditDocSession

    alpha = np.zeros((100, 200), np.float32)
    alpha[10:50, 20:120] = 1.0
    sesion = EditDocSession(ImageDoc(tmp_path / "x.png", np.zeros((100, 200, 3), np.uint8), alpha, (72.0, 72.0), None))
    ruta = sesion.exportar(tmp_path / "r.png", ExportSettings(recortar=True, margen_px=2, dpi=150))
    assert sesion.ultima_exportacion == (104, 44, 150, "png")
    with Image.open(ruta) as imagen:
        assert imagen.size == (104, 44) and round(imagen.info["dpi"][0]) == 150
    ruta = sesion.exportar(tmp_path / "r.jpg")
    with Image.open(ruta) as imagen:
        assert imagen.info["dpi"] == (72, 72)
