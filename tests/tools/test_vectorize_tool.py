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
    abierta.casilla_ancho.setValue(5.08)  # 2 in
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


def _dialogo_de_archivo(monkeypatch) -> list:
    from image_studio.tools.vectorize import panel

    llamadas = []
    monkeypatch.setattr(panel.QFileDialog, "getSaveFileName", lambda *a, **k: llamadas.append(a) or ("", ""))
    return llamadas


def test_v27_v28_aviso_de_baja_resolucion(abierta, monkeypatch):
    """V27 y V28: 300 px a 10 in son 30 DPI reales; Cancelar no abre el diálogo de archivo."""
    llamadas = _dialogo_de_archivo(monkeypatch)
    avisos = []
    abierta.casilla_ancho.setValue(25.4)  # 10 in
    abierta.responder_resolucion = lambda texto: avisos.append(texto) or False
    for dialogo in (abierta._exportar_dialogo, abierta._exportar_svg_dialogo, abierta._exportar_png_dialogo):
        dialogo()
    assert len(avisos) == 3 and "30 DPI" in avisos[0]
    assert llamadas == []
    abierta.responder_resolucion = lambda texto: True
    abierta._exportar_dialogo()
    assert len(llamadas) == 1


def test_sin_aviso_con_resolucion_suficiente(abierta, monkeypatch):
    llamadas = _dialogo_de_archivo(monkeypatch)
    abierta.casilla_ancho.setValue(3.81)  # 1,5 in: 200 DPI reales
    abierta.responder_resolucion = lambda texto: pytest.fail("no debía avisar")
    abierta._exportar_dialogo()
    assert len(llamadas) == 1


def test_v32_lineas_finas_sobre_el_resultado(qtbot, tmp_path):
    """La revisión mira el vector dibujado al ancho de impresión, a 300 DPI."""
    rgb = np.full((300, 300, 3), FONDO, np.uint8)
    rgb[40:260, 60:64] = (20, 20, 20)  # 4 px de 300 a 1 in: 0,34 mm
    rgb[40:260, 150:250] = (20, 20, 20)
    Image.fromarray(rgb).save(tmp_path / "trazo.png")
    tool = VectorizeTool()
    qtbot.addWidget(tool)
    tool.show()
    assert tool.abrir(tmp_path / "trazo.png")
    tool.casilla_ancho.setValue(2.54)  # 1 in
    qtbot.waitUntil(lambda: tool.vista_al_dia, timeout=15000)
    assert not tool.revision.accion_halo.isVisible()
    tool.revision.accion_finos.setChecked(True)
    assert tool.revision.finos is not None and tool.revision.finos.trazos.shape == (300, 300)
    assert tool.revision.finos.trazos[150, 60:64].any()
    assert not tool.revision.finos.trazos[150, 160:240].any()
    tool.casilla_ancho.setValue(10.16)  # 4 in: el trazo pasa a 1,4 mm
    assert tool.revision.finos.trazos.shape == (1200, 1200)
    assert not tool.revision.finos.trazos.any()


def test_exportar_a_un_archivo_bloqueado_avisa(abierta, archivo_bloqueado):
    assert abierta.exportar_png_en(archivo_bloqueado) is None
    assert abierta.ultimo_mensaje.startswith("No se pudo guardar bloqueado.png")
    svg = archivo_bloqueado.with_suffix(".svg")
    svg.write_text("x", encoding="utf-8")
    svg.chmod(0o444)
    try:
        assert abierta.exportar_svg_en(svg) is None
    finally:
        svg.chmod(0o666)


def test_el_ancho_se_ve_en_centimetros(abierta):
    assert abierta.casilla_ancho.suffix() == " cm"
    abierta.casilla_ancho.setValue(30.0)
    assert abierta.ancho_pulgadas == pytest.approx(30 / 2.54)
    assert abierta.sesion.tamano_impresion(abierta.ancho_pulgadas)[0] == 3543


def test_svg_con_un_nombre_con_punto_no_pisa_otro_archivo(abierta, tmp_path):
    otro = tmp_path / "logo.svg"
    otro.write_text("de otra persona", encoding="utf-8")
    destino = abierta.exportar_en(tmp_path / "logo.v2")
    assert destino == tmp_path / "logo.v2.svg" and destino.exists()
    assert otro.read_text(encoding="utf-8") == "de otra persona"


@pytest.mark.parametrize("reemplazar", [True, False])
def test_ruta_corregida_que_ya_existe_pregunta(abierta, tmp_path, reemplazar):
    existente = tmp_path / "logo.svg"
    existente.write_text("x", encoding="utf-8")
    preguntas = []
    abierta.responder_sobrescribir = lambda ruta: preguntas.append(ruta.name) or reemplazar
    destino = abierta.exportar_svg_en(tmp_path / "logo.png")
    assert preguntas == ["logo.svg"]
    assert (destino == existente) is reemplazar
    assert (existente.read_text(encoding="utf-8") != "x") is reemplazar


def test_paleta_editada_cuenta_como_cambio_sin_exportar(abierta, tmp_path, qtbot):
    assert abierta.cambios_sin_exportar() is None
    abierta.reemplazar_color(0, (1, 2, 3))
    qtbot.waitUntil(lambda: abierta.vista_al_dia, timeout=15000)
    assert abierta.cambios_sin_exportar() == "la paleta editada de Vectorizar"
    assert abierta.exportar_en(tmp_path / "logo.svg") is not None
    assert abierta.cambios_sin_exportar() is None
    abierta.fusionar_colores(0, 1)
    assert abierta.cambios_sin_exportar() is not None
    abierta.restablecer_paleta()
    assert abierta.cambios_sin_exportar() is None
