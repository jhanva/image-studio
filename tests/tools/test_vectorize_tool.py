import xml.etree.ElementTree as ET

import cv2
import numpy as np
import pytest
from PIL import Image

from image_studio.tools.vectorize.panel import VectorizeTool

FONDO = (245, 245, 240)


def _logo(ruta, n=300):
    rgb = np.full((n, n, 3), FONDO, np.uint8)
    cv2.circle(rgb, (110, 120), 70, (220, 40, 40), -1)
    cv2.rectangle(rgb, (180, 60), (280, 200), (30, 90, 200), -1)
    cv2.circle(rgb, (230, 240), 40, (250, 200, 30), -1)
    Image.fromarray(rgb).save(ruta)
    return ruta


@pytest.fixture
def herramienta(qtbot):
    tool = VectorizeTool()
    qtbot.addWidget(tool)
    tool.resize(1100, 700)
    tool.show()
    return tool


@pytest.fixture
def abierta(herramienta, tmp_path, qtbot):
    assert herramienta.abrir(_logo(tmp_path / "logo ñ.png"))
    qtbot.waitUntil(lambda: herramienta.vista_al_dia, timeout=15000)
    return herramienta


def test_estado_inicial(herramienta):
    assert herramienta.id == "vectorizar" and herramienta.nombre == "Vectorizar"
    assert herramienta.sesion is None
    assert not herramienta.accion_exportar_svg.isEnabled() and not herramienta.accion_exportar_png.isEnabled()


def test_abrir_muestra_la_vista_y_la_paleta(abierta):
    # 300 px se muestran a 4x para que se vea la suavidad del vector.
    assert abierta.escala_vista == 4.0 and abierta._datos.shape == (1200, 1200, 4)
    assert abierta._datos[0, 0, 3] == 0  # el fondo sólido se quita
    assert tuple(abierta._datos[480, 440, :3]) == (220, 40, 40)
    assert abierta.lista_paleta.count() == 3
    assert "capas" in abierta.ultimo_mensaje
    assert abierta.accion_exportar_svg.isEnabled()


def test_cambiar_colores_recalcula(abierta, qtbot):
    generacion = abierta.generacion_vista
    abierta.control_colores.setValue(2)
    qtbot.waitUntil(lambda: abierta.vista_al_dia and abierta.generacion_vista != generacion, timeout=15000)
    assert abierta.sesion.ajustes.colores == 2
    assert abierta.lista_paleta.count() == 2


def test_reemplazar_y_fusionar(abierta, qtbot):
    rojo = next(i for i in range(abierta.lista_paleta.count()) if abierta.color_mostrado(i) == (220, 40, 40))
    abierta.reemplazar_color(rojo, (0, 160, 0))
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    assert tuple(abierta._datos[480, 440, :3]) == (0, 160, 0)
    abierta.fusionar_colores(0, 1)
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    assert abierta.lista_paleta.count() == 2
    abierta.restablecer_paleta()
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    assert abierta.lista_paleta.count() == 3


def test_exportar_svg_y_png(abierta, tmp_path):
    abierta.casilla_ancho.setValue(2.0)
    svg = abierta.exportar_svg_en(tmp_path / "salida ñ.svg")
    raiz = ET.fromstring(svg.read_text(encoding="utf-8"))
    assert raiz.get("width") == "2.000in" and len(raiz) == 3
    png = abierta.exportar_png_en(tmp_path / "salida ñ.png")
    with Image.open(png) as imagen:
        assert imagen.size == (600, 600) and round(imagen.info["dpi"][0]) == 300
        assert set(np.unique(np.asarray(imagen)[..., 3])) <= {0, 255}


def test_aviso_de_posterizacion_con_una_foto(herramienta, tmp_path, qtbot):
    rng = np.random.default_rng(0)
    foto = cv2.GaussianBlur(rng.integers(0, 256, (200, 200, 3), dtype=np.uint8), (0, 0), 2)
    Image.fromarray(foto).save(tmp_path / "foto.png")
    herramienta.abrir(tmp_path / "foto.png")
    qtbot.waitUntil(lambda: herramienta.vista_al_dia, timeout=30000)
    assert not herramienta.aviso.isHidden()


def test_archivo_invalido(herramienta, tmp_path):
    (tmp_path / "roto.png").write_bytes(b"no es imagen")
    assert not herramienta.abrir(tmp_path / "roto.png")
    assert herramienta.sesion is None


def test_quitar_el_fondo_dentro_del_arte(abierta, qtbot):
    assert not abierta.casilla_interior.isChecked()
    abierta.casilla_interior.setChecked(True)
    qtbot.waitUntil(lambda: abierta.vista_al_dia and abierta.sesion.ajustes.fondo_interior, timeout=15000)
