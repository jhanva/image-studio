import numpy as np
import pytest

from image_studio.core.halftone.knockout import NEGRO
from image_studio.core.halftone.render import (
    BORRAR,
    PROTEGER,
    compose_output,
    coverage_map,
    render,
    visible_alpha,
)
from image_studio.core.halftone.settings import AlphaMode, HalftoneSettings


def _degradado(alto=64, ancho=256):
    rgb = np.zeros((alto, ancho, 3), np.uint8)
    rgb[..., 0] = np.linspace(0, 255, ancho).astype(np.uint8)[None, :]
    return rgb


def _render(rgb, alpha=None, marcas=None, **ajustes):
    alto, ancho = rgb.shape[:2]
    alpha = np.ones((alto, ancho), np.float32) if alpha is None else alpha
    marcas = np.zeros((alto, ancho), np.uint8) if marcas is None else marcas
    return render(rgb, alpha, np.zeros((alto, ancho), bool), marcas, HalftoneSettings(**ajustes), NEGRO)


def test_s6_alfa_binario_y_rgb_cero_sin_tinta():
    salida = _render(_degradado())
    assert salida.dtype == np.uint8 and salida.shape == (64, 256, 4)
    assert set(np.unique(salida[..., 3])) <= {0, 255}
    assert (salida[salida[..., 3] == 0][:, :3] == 0).all()


def test_el_degradado_tiene_mas_tinta_lejos_del_color_de_la_camiseta():
    salida = _render(_degradado(), descartar=0, bordes_limpios_px=0)
    tinta = (salida[..., 3] > 0).mean(axis=0)
    assert tinta[:10].mean() < 0.06 and tinta[-10:].mean() > 0.94
    assert tinta[100:130].mean() < tinta[150:180].mean()


def test_cobertura_uno_siempre_y_cero_nunca():
    umbral = np.array([[0, 65535, 30000]], np.uint16)
    rgb = np.full((1, 3, 3), 200, np.uint8)
    llena = compose_output(rgb, np.ones((1, 3), np.float32), umbral, NEGRO, 0.0)
    vacia = compose_output(rgb, np.zeros((1, 3), np.float32), umbral, NEGRO, 0.0)
    assert (llena[..., 3] == 255).all() and (vacia[..., 3] == 0).all()


def test_s8_proteger_sale_solido_con_el_color_original():
    rgb = np.full((20, 20, 3), 30, np.uint8)
    marcas = np.zeros((20, 20), np.uint8)
    marcas[5:10, 5:10] = PROTEGER
    salida = _render(rgb, marcas=marcas)
    assert (salida[5:10, 5:10, 3] == 255).all()
    assert (salida[5:10, 5:10, :3] == 30).all()


def test_borrar_y_limpieza_quitan_la_tinta():
    rgb = np.full((10, 10, 3), 255, np.uint8)
    marcas = np.zeros((10, 10), np.uint8)
    marcas[:, :5] = BORRAR
    salida = _render(rgb, marcas=marcas)
    assert (salida[:, :5, 3] == 0).all() and (salida[:, 5:, 3] == 255).all()


def test_modos_de_semitransparencia():
    alfa = np.full((4, 4), 0.4, np.float32)
    cero = np.zeros((4, 4), bool)
    marcas = np.zeros((4, 4), np.uint8)
    np.testing.assert_allclose(visible_alpha(alfa, cero, marcas, AlphaMode.TRAMAR), 0.4)
    assert (visible_alpha(alfa, cero, marcas, AlphaMode.CORTAR) == 0).all()
    rgb = np.full((4, 4, 3), 255, np.uint8)
    cov = coverage_map(rgb, np.full((4, 4), 0.4, np.float32), marcas, HalftoneSettings(), NEGRO)
    np.testing.assert_allclose(cov, 0.4)


def test_s14_tinta_unica_solo_tiene_el_color_de_tinta():
    salida = _render(_degradado(), tinta="unica", color_tinta=(250, 240, 10), descartar=0)
    alfa = salida[..., 3]
    assert set(np.unique(alfa)) == {0, 255}
    assert (salida[alfa == 255][:, :3] == (250, 240, 10)).all()
    assert (salida[alfa == 0] == 0).all()


def test_tinta_unica_no_restaura_color():
    rgb = np.full((8, 8, 3), 120, np.uint8)
    umbral = np.zeros((8, 8), np.uint16)
    cov = np.full((8, 8), 0.5, np.float32)
    salida = compose_output(rgb, cov, umbral, NEGRO, 1.0, color_tinta=(255, 255, 255))
    assert (salida == 255).all()


def test_s8_proteger_en_tinta_unica_sale_solido_con_el_color_de_tinta():
    rgb = np.full((20, 20, 3), 30, np.uint8)
    marcas = np.zeros((20, 20), np.uint8)
    marcas[5:10, 5:10] = PROTEGER
    salida = _render(rgb, marcas=marcas, tinta="unica", color_tinta=(255, 255, 255))
    assert (salida[5:10, 5:10] == 255).all()


def test_el_tono_cambia_la_tinta_y_no_su_color():
    rgb = np.full((32, 32, 3), (90, 0, 0), np.uint8)
    base = _render(rgb, descartar=0, bordes_limpios_px=0, restaurar=0)
    clara = _render(rgb, descartar=0, bordes_limpios_px=0, restaurar=0, brillo=40)
    assert (clara[..., 3] > 0).sum() > (base[..., 3] > 0).sum()
    assert (clara[clara[..., 3] > 0][:, :3] == (90, 0, 0)).all()


def _cajas(mascara, conectividad):
    import cv2

    n, etiquetas, stats, _ = cv2.connectedComponentsWithStats(mascara.astype(np.uint8), connectivity=conectividad)
    lados = np.maximum(stats[1:, cv2.CC_STAT_WIDTH], stats[1:, cv2.CC_STAT_HEIGHT])
    return etiquetas, lados


def test_s18_no_quedan_puntos_menores_que_el_minimo():
    salida = _render(_degradado(128, 512), descartar=0, bordes_limpios_px=0, punto_minimo_mm=0.25, hueco_minimo_mm=0)
    tinta = salida[..., 3] > 0
    _, lados = _cajas(tinta, 8)
    assert len(lados) > 0 and (lados >= 2.95).all()
    sin = _render(_degradado(128, 512), descartar=0, bordes_limpios_px=0, punto_minimo_mm=0, hueco_minimo_mm=0)
    _, lados_sin = _cajas(sin[..., 3] > 0, 8)
    assert (lados_sin < 2.95).any()


def test_s19_no_quedan_huecos_menores_que_el_minimo():
    salida = _render(_degradado(128, 512), descartar=0, bordes_limpios_px=0, punto_minimo_mm=0, hueco_minimo_mm=0.15)
    huecos = salida[..., 3] == 0
    etiquetas, lados = _cajas(huecos, 4)
    borde = np.unique(np.concatenate([etiquetas[0], etiquetas[-1], etiquetas[:, 0], etiquetas[:, -1]]))
    interiores = np.setdiff1d(np.arange(1, len(lados) + 1), borde)
    assert (lados[interiores - 1] >= 1.77).all()


def test_el_punto_minimo_no_borra_detalle_solido():
    rgb = np.zeros((40, 40, 3), np.uint8)
    rgb[20, 5:35] = 255  # línea sólida de 1 px
    rgb[5, 5] = 255  # punto sólido de 1 px
    salida = _render(rgb, punto_minimo_mm=0.5, bordes_limpios_px=0)
    assert (salida[20, 5:35, 3] == 255).all() and salida[5, 5, 3] == 255


def test_el_hueco_minimo_no_rellena_lo_transparente():
    rgb = np.full((30, 30, 3), 255, np.uint8)
    alpha = np.ones((30, 30), np.float32)
    alpha[14:16, 14:16] = 0.0  # agujero transparente de 2 px dentro de un sólido
    rgb[5:7, 5:7] = 0  # hueco de color de camiseta de 2 px, visible
    salida = _render(rgb, alpha=alpha, hueco_minimo_mm=0.3, punto_minimo_mm=0, bordes_limpios_px=0, descartar=0)
    assert (salida[14:16, 14:16, 3] == 0).all()
    assert (salida[5:7, 5:7, 3] == 255).all()


def test_tinta_unica_rellena_huecos_con_el_color_de_tinta():
    rgb = np.full((30, 30, 3), 255, np.uint8)
    rgb[5:7, 5:7] = 0
    salida = _render(rgb, tinta="unica", color_tinta=(200, 10, 10), hueco_minimo_mm=0.3, bordes_limpios_px=0, descartar=0)
    assert (salida[5:7, 5:7] == (200, 10, 10, 255)).all()


def test_s25_desgaste_quita_la_fraccion_pedida_y_respeta_proteger():
    rgb = np.full((300, 300, 3), 255, np.uint8)
    marcas = np.zeros((300, 300), np.uint8)
    marcas[:50, :50] = PROTEGER
    # Escala de 1 mm (12 px): la zona libre contiene cientos de manchas y la fracción es estable.
    base = dict(punto_minimo_mm=0, hueco_minimo_mm=0, bordes_limpios_px=0, descartar=0, escala_desgaste_mm=1)
    for desgaste in (10, 30, 60):
        salida = _render(rgb, marcas=marcas, desgaste=desgaste, semilla=3, **base)
        libre = salida[50:, 50:, 3] == 0
        assert abs(libre.mean() - desgaste / 100) < 0.03, desgaste
        assert (salida[:50, :50, 3] == 255).all()
    a = _render(rgb, desgaste=30, semilla=3, **base)
    np.testing.assert_array_equal(a, _render(rgb, desgaste=30, semilla=3, **base))
    assert not np.array_equal(a, _render(rgb, desgaste=30, semilla=4, **base))
    assert (_render(rgb, desgaste=0, **base)[..., 3] == 255).all()


@pytest.mark.parametrize("d_hueco", [1.5, 1.77, 2.0])
def test_el_camino_rapido_de_huecos_equivale_al_etiquetado(d_hueco):
    import cv2

    from image_studio.core.halftone.render import min_feature

    rng = np.random.default_rng(4)
    tinta = rng.random((120, 160)) < 0.8
    visible = np.ones_like(tinta)
    visible[50:60, 50:60] = False
    cov = np.full(tinta.shape, 0.5, np.float32)
    rapido = min_feature(tinta, cov, visible, 0.0, d_hueco)
    # Referencia con etiquetado: componentes sin tinta (vecindad 4) de lado < d, visibles y sin
    # tocar el borde.
    esperado = tinta.copy()
    n, etiquetas, stats, _ = cv2.connectedComponentsWithStats((~tinta).astype(np.uint8), connectivity=4)
    alto, ancho = tinta.shape
    for i in range(1, n):
        x, y, w, h = stats[i, :4]
        propio = etiquetas == i
        if max(w, h) < d_hueco and x > 0 and y > 0 and x + w < ancho and y + h < alto and visible[propio].all():
            esperado |= propio
    assert np.array_equal(rapido, esperado)
