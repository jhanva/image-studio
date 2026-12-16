from pathlib import Path
import pytest

import cv2
import numpy as np
from PIL import Image

from image_studio.core.image_io import ImageDoc
from image_studio.core.vector.settings import VectorSettings
from image_studio.core.vector.svg import render
from image_studio.pipeline.vector_session import VectorSession

FONDO = (245, 245, 240)


def _doc(n=300, alpha=None):
    rgb = np.full((n, n, 3), FONDO, np.uint8)
    cv2.circle(rgb, (110, 120), 70, (220, 40, 40), -1)
    cv2.rectangle(rgb, (180, 60), (280, 200), (30, 90, 200), -1)
    return ImageDoc(Path("logo.png"), rgb, alpha, None, None)


def test_resultado_con_fondo_quitado_y_tres_colores():
    sesion = VectorSession(_doc(), VectorSettings(colores=3))
    r = sesion.calcular()
    # Quitar fondo sólido (activo por defecto) deja solo el círculo y el rectángulo.
    assert len(r.paleta) == 2 and len(r.capas) == 2
    assert not r.aviso_posterizacion
    assert sesion.ultimo_fondo == FONDO


def test_cambiar_solo_la_precision_no_recalcula_la_cuantizacion():
    sesion = VectorSession(_doc())
    sesion.calcular()
    antes = dict(sesion.contadores)
    sesion.set_ajustes(VectorSettings(precision=1.5))
    sesion.calcular()
    assert sesion.contadores["limpieza"] == antes["limpieza"]
    assert sesion.contadores["cuantizacion"] == antes["cuantizacion"]
    assert sesion.contadores["trazado"] == antes["trazado"] + 1


def test_generacion_vieja_se_descarta():
    sesion = VectorSession(_doc())
    vieja = sesion.set_ajustes(VectorSettings(colores=4))
    sesion.set_ajustes(VectorSettings(colores=5))
    assert sesion.calcular(vieja) is None
    assert sesion.calcular(sesion.generacion) is not None


def test_reemplazar_y_fusionar_colores():
    sesion = VectorSession(_doc(), VectorSettings(quitar_fondo=False, colores=3))
    r = sesion.calcular()
    rojo = int(np.argmin(np.abs(r.paleta.astype(int) - (220, 40, 40)).sum(1)))
    sesion.reemplazar(rojo, (0, 200, 0))
    r2 = sesion.calcular()
    assert (0, 200, 0) in [tuple(int(v) for v in c) for c in r2.paleta]
    azul = int(np.argmin(np.abs(r.paleta.astype(int) - (30, 90, 200)).sum(1)))
    sesion.fusionar(azul, rojo)
    assert len(sesion.calcular().paleta) == 2
    sesion.restablecer_paleta()
    assert len(sesion.calcular().paleta) == 3


def test_t4_t5_exportar_png_igual_al_render_y_svg(tmp_path):
    sesion = VectorSession(_doc())
    r = sesion.calcular()
    ruta = sesion.export_png(tmp_path / "logo ñ.png", 2.0)
    with Image.open(ruta) as imagen:
        assert round(imagen.info["dpi"][0]) == 300 and imagen.size == (600, 600)
        datos = np.asarray(imagen)
    np.testing.assert_array_equal(datos, render(r.capas, 600, 600, 2.0))
    assert set(np.unique(datos[..., 3])) <= {0, 255}
    svg = sesion.export_svg(tmp_path / "logo ñ.svg", 2.0).read_text(encoding="utf-8")
    assert 'width="2.000in"' in svg and svg.count("<path") == len(r.capas)


def test_imagen_grande_se_reduce_a_4_mp():
    rgb = np.zeros((3000, 2000, 3), np.uint8)
    rgb[1000:2000, 500:1500] = (255, 255, 255)
    sesion = VectorSession(ImageDoc(Path("g.png"), rgb, None, None, None), VectorSettings(quitar_fondo=False))
    alto, ancho = sesion.forma
    assert alto * ancho <= 4_000_000 and abs(ancho / alto - 2 / 3) < 0.01


def test_alfa_original_queda_fuera():
    alpha = np.ones((300, 300), np.float32)
    alpha[:, :150] = 0.0
    sesion = VectorSession(_doc(alpha=alpha), VectorSettings(quitar_fondo=False))
    r = sesion.calcular()
    assert (r.indices[:, :150] == -1).all()


def test_base_de_traduce_los_colores_mostrados_tras_fusionar():
    sesion = VectorSession(_doc(), VectorSettings(quitar_fondo=False, colores=3))
    sesion.calcular()
    sesion.fusionar(0, 1)
    r = sesion.calcular()
    assert len(r.paleta) == 2
    # El segundo color mostrado es el índice 2 de la base (el 0 se fusionó en el 1).
    assert [sesion.base_de(i) for i in range(2)] == [1, 2]


def test_quitar_el_fondo_tambien_dentro_del_arte():
    rgb = np.full((200, 200, 3), FONDO, np.uint8)
    cv2.circle(rgb, (100, 100), 80, (20, 20, 20), -1)
    cv2.circle(rgb, (100, 100), 35, FONDO, -1)  # hueco encerrado del color del fondo
    doc = ImageDoc(Path("o.png"), rgb, None, None, None)
    sin = VectorSession(doc, VectorSettings(colores=2)).calcular()
    assert len(sin.paleta) == 2 and sin.indices[100, 100] >= 0
    con = VectorSession(doc, VectorSettings(colores=2, fondo_interior=True)).calcular()
    assert len(con.paleta) == 1 and con.indices[100, 100] == -1


def test_el_png_de_impresion_no_tiene_techo():
    # 40 pulgadas de un cuadrado: 12000 x 12000 = 144 MP, antes se reducía en silencio a 60 MP.
    assert VectorSession(_doc()).tamano_impresion(40) == (12000, 12000)


def test_png_que_no_cabe_en_memoria_avisa_antes_de_dibujar(tmp_path, monkeypatch):
    from image_studio.core import memoria
    from image_studio.core.memoria import EstadoMemoria, MemoriaInsuficiente

    sesion = VectorSession(ImageDoc(tmp_path / "x.png", np.zeros((40, 40, 3), np.uint8), None, None, None))
    monkeypatch.setattr(memoria, "estado_memoria", lambda: EstadoMemoria(2**28, 2**28))
    with pytest.raises(MemoriaInsuficiente, match="dibujar el vector"):
        sesion.export_png(tmp_path / "enorme.png", 500.0)
    assert not (tmp_path / "enorme.png").exists()


def test_imagen_que_es_toda_fondo_no_falla(tmp_path):
    sesion = VectorSession(ImageDoc(tmp_path / "x.png", np.full((30, 30, 3), 90, np.uint8), None, None, None))
    resultado = sesion.calcular()
    assert resultado.capas == [] and len(resultado.paleta) == 0
    assert sesion.export_svg(tmp_path / "vacio.svg", 1.0).exists()


def test_el_aviso_de_posterizacion_no_se_rehace_al_editar_la_paleta(tmp_path, monkeypatch):
    from image_studio.pipeline import vector_session

    llamadas = []
    original = vector_session.posterization_warning
    monkeypatch.setattr(vector_session, "posterization_warning", lambda *a: llamadas.append(1) or original(*a))
    rgb = np.zeros((60, 60, 3), np.uint8)
    rgb[10:50, 10:30] = (200, 30, 30)
    rgb[10:50, 30:50] = (30, 30, 200)
    sesion = VectorSession(ImageDoc(tmp_path / "x.png", rgb, None, None, None))
    sesion.calcular()
    sesion.reemplazar(0, (1, 2, 3))
    sesion.calcular()
    assert llamadas == [1]
