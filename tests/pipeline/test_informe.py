import numpy as np
import pytest
from PIL import Image

from image_studio.core.image_io import load_image
from image_studio.pipeline.informe import inspeccionar
from image_studio.pipeline.vistas import LADO_VISTA, reducir, rect_detalle, sobre_fondo


def test_inspeccionar_un_fondo_solido(tmp_path):
    rgb = np.full((100, 200, 3), 250, np.uint8)
    rgb[30:70, 50:150] = (200, 30, 40)
    ruta = tmp_path / "logo.png"
    Image.fromarray(rgb).save(ruta, dpi=(100, 100))
    datos = inspeccionar(load_image(ruta), (0.5, 0.5))
    assert (datos["ancho_px"], datos["alto_px"]) == (200, 100)
    assert datos["ancho_cm"] == pytest.approx(5.08, abs=0.01)
    assert datos["borde"] == {"color": [250, 250, 250], "fraccion_de_ese_color": 1.0, "camiseta_automatica": [255, 255, 255]}
    assert datos["alfa"]["contenido"] == [0, 0, 1, 1]
    assert not datos["alfa"]["tiene"] and not datos["tablero_dibujado"]
    assert datos["punto"]["color"] == [200, 30, 40] and datos["punto"]["pixel"] == [100, 50]


def test_inspeccionar_transparencias_y_trazos_finos(tmp_path):
    rgba = np.zeros((300, 300, 4), np.uint8)
    rgba[50:250, 50:200] = (255, 255, 255, 255)
    rgba[100:200, 250:252] = (255, 255, 255, 255)  # 0,17 mm a 300 DPI
    rgba[10:20, 10:20, 3] = 90
    ruta = tmp_path / "arte.png"
    Image.fromarray(rgba).save(ruta, dpi=(300, 300))
    datos = inspeccionar(load_image(ruta))
    assert datos["alfa"]["pixeles_semitransparentes"] == 100 and not datos["alfa"]["binario"]
    assert datos["alfa"]["con_tinta"] == pytest.approx((200 * 150 + 200 + 100) / 90000, abs=1e-4)
    assert datos["alfa"]["contenido"] == pytest.approx([10 / 300, 10 / 300, 252 / 300, 250 / 300], abs=1e-5)
    assert any("trazos" in a for a in datos["avisos"])


def test_imagen_totalmente_transparente(tmp_path):
    ruta = tmp_path / "vacia.png"
    Image.fromarray(np.zeros((20, 20, 4), np.uint8)).save(ruta)
    datos = inspeccionar(load_image(ruta))
    assert datos["borde"]["color"] is None and datos["alfa"]["con_tinta"] == 0 and datos["dpi"] is None
    assert datos["alfa"]["contenido"] is None


def test_vistas():
    rgb = np.full((600, 3200, 3), 100, np.uint8)
    alfa = np.zeros((600, 3200), np.float32)
    alfa[:, :1600] = 1.0
    compuesta = sobre_fondo(rgb, alfa, (10, 20, 30))
    assert tuple(compuesta[0, 0]) == (100, 100, 100) and tuple(compuesta[0, -1]) == (10, 20, 30)
    assert reducir(compuesta).shape == (300, LADO_VISTA, 3)
    assert set(np.unique(sobre_fondo(rgb, alfa, None)[:, 1600:])) == {200, 235}
    assert rect_detalle((0, 0, 1, 1), 3200, 600) == (800, 0, 2400, 600)
    assert rect_detalle((0.5, 0.5, 0.5001, 0.5001), 100, 100) == (50, 50, 51, 51)
