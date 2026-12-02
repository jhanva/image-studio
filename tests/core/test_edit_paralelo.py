import threading

import numpy as np

from image_studio.core.edit.hue_saturation import hue_saturation
from image_studio.core.edit.paralelo import por_franjas
from image_studio.core.edit.settings import Gama, HueSaturationSettings


def test_las_franjas_cubren_todas_las_filas_una_vez():
    vistas = np.zeros(3001, np.int32)
    candado = threading.Lock()

    def marcar(y0, y1):
        with candado:
            vistas[y0:y1] += 1

    por_franjas(3001, 1000, marcar)  # 3 MP: varios bloques en paralelo
    assert (vistas == 1).all()
    vistas[:] = 0
    por_franjas(7, 5, marcar)
    assert (vistas[:7] == 1).all()


def test_tono_por_franjas_igual_que_por_partes():
    rgb = np.random.default_rng(3).integers(0, 256, (1500, 800, 3), dtype=np.uint8)
    ajustes = HueSaturationSettings().con_gama(Gama.TODOS, tono=25, luminosidad=-10).con_gama(Gama.AZULES, saturacion=40)
    completo = hue_saturation(rgb, ajustes)
    partes = np.concatenate([hue_saturation(rgb[y : y + 7], ajustes) for y in range(0, 1500, 7)])
    np.testing.assert_array_equal(completo, partes)
