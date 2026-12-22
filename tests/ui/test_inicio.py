import numpy as np
from PIL import Image

from image_studio.ui.inicio import LADO_MINIATURA, PantallaInicio


def test_reciente_ocupa_el_tamano_de_la_miniatura(qtbot, tmp_path):
    # La lista usa tamaños uniformes: si mide el elemento antes de la miniatura, queda diminuto.
    ruta = tmp_path / "uno.png"
    Image.fromarray(np.full((40, 30, 3), 200, np.uint8)).save(ruta)
    pantalla = PantallaInicio()
    qtbot.addWidget(pantalla)
    pantalla.resize(900, 600)
    pantalla.show()
    pantalla.mostrar_recientes([ruta])
    lista = pantalla.lista_recientes
    assert lista.visualItemRect(lista.item(0)).height() >= LADO_MINIATURA
    qtbot.waitUntil(lambda: not lista.item(0).icon().pixmap(8, 8).toImage().pixelColor(4, 4).name() == "#26272c", timeout=5000)


def test_un_reciente_danado_no_corta_las_demas_miniaturas(qtbot, tmp_path, escribir_png, escribir_png_danado):
    rota, sana = escribir_png_danado(tmp_path / "rota.png"), escribir_png(tmp_path / "sana.png", 40, 40)
    pantalla = PantallaInicio()
    qtbot.addWidget(pantalla)
    pantalla.mostrar_recientes([rota, sana])
    marcador = pantalla._marcador.cacheKey()
    qtbot.waitUntil(lambda: pantalla.lista_recientes.item(1).icon().cacheKey() != marcador, timeout=5000)
    assert pantalla.lista_recientes.item(0).icon().cacheKey() == marcador
