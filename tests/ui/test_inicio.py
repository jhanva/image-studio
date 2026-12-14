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
