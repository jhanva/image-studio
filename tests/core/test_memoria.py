"""Presupuesto de memoria (sin techo fijo de píxeles: depende de la memoria libre)."""

import numpy as np
import pytest
from PIL import Image

from image_studio.core import memoria
from image_studio.core.image_io import ImageDoc, ImageLoadError, bytes_para_cargar, load_image
from image_studio.core.memoria import EstadoMemoria, MemoriaInsuficiente, exigir, legible


@pytest.fixture
def poca_memoria(monkeypatch):
    """Un equipo con 300 MB asignables y 200 MB de RAM libre."""
    estado = EstadoMemoria(fisica_libre=200 * 2**20, asignable=300 * 2**20)
    monkeypatch.setattr(memoria, "estado_memoria", lambda: estado)
    return estado


def test_el_estado_real_es_coherente():
    estado = memoria.estado_memoria()
    assert estado is None or (estado.fisica_libre > 0 and estado.asignable > 0)


def test_legible():
    assert legible(512 * 2**20) == "512 MB"
    assert legible(3.25 * 2**30) == "3.2 GB"


def test_exigir_deja_pasar_lo_que_cabe(poca_memoria):
    exigir(10 * 2**20, "algo pequeño")


def test_exigir_avisa_lo_que_no_cabe(poca_memoria):
    with pytest.raises(MemoriaInsuficiente, match=r"No hay memoria suficiente para abrir x: hacen falta unos 1\.0 GB"):
        exigir(2**30, "abrir x")


def test_sin_datos_del_sistema_no_bloquea(monkeypatch):
    monkeypatch.setattr(memoria, "estado_memoria", lambda: None)
    exigir(10**15, "lo que sea")
    assert memoria.hay_holgura(10**15)


def test_bytes_para_cargar_crece_con_el_alfa():
    assert bytes_para_cargar(100, 100, "RGBA") > bytes_para_cargar(100, 100, "RGB") > 0
    assert bytes_para_cargar(100, 100, "I;16") > bytes_para_cargar(100, 100, "L")


def test_abrir_una_imagen_que_no_cabe_avisa_antes_de_decodificar(tmp_path, poca_memoria, monkeypatch):
    ruta = tmp_path / "grande.png"
    Image.new("RGB", (64, 64)).save(ruta)
    decodificada = []
    monkeypatch.setattr("PIL.ImageFile.ImageFile.load", lambda self: decodificada.append(1))
    with pytest.raises(ImageLoadError, match="No hay memoria suficiente para abrir grande.png"):
        load_image(ruta, extra_por_pixel=10**6)
    assert decodificada == []


def test_ancho_de_impresion_que_no_cabe(poca_memoria):
    from image_studio.pipeline.halftone_session import HalftoneSession

    doc = ImageDoc(__file__, np.zeros((300, 300, 3), np.uint8), None, None, None)
    sesion = HalftoneSession(doc)
    forma, generacion = sesion.forma, sesion.generacion
    with pytest.raises(MemoriaInsuficiente, match="un ancho de"):
        sesion.set_ancho(400.0)  # 120000 px de ancho
    assert sesion.forma == forma and sesion.generacion == generacion
    sesion.set_ancho(0.5)  # achicar siempre se puede
    assert sesion.forma == (300, 300)  # el mínimo es 1 pulgada


def test_liberar_caches_devuelve_los_bytes():
    from image_studio.pipeline.halftone_session import HalftoneSession

    doc = ImageDoc(__file__, np.zeros((200, 300, 3), np.uint8), None, None, None)
    sesion = HalftoneSession(doc)
    sesion.render()
    assert sesion.bytes_en_cache > 200 * 300 * 4
    assert sesion.liberar_caches() > 0 and sesion.bytes_en_cache == 0
    assert sesion.render() is not None  # se recalcula
