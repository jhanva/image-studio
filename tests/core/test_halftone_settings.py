import json

import pytest

from image_studio.core.halftone.settings import (
    AlphaMode,
    HalftoneSettings,
    KnockoutMode,
    Pattern,
    TintMode,
    mm_a_px,
)


def test_valores_por_defecto():
    a = HalftoneSettings()
    assert a.knockout is KnockoutMode.NEGRO
    assert (a.lpi, a.angulo, a.descartar, a.bordes_limpios_px, a.restaurar) == (35.0, 22.5, 3.0, 2, 50.0)
    assert a.patron is Pattern.REDONDO and a.semitransparencia is AlphaMode.TRAMAR
    assert a.ajustar_rejilla
    assert (a.brillo, a.contraste) == (0.0, 0.0)
    assert a.tinta is TintMode.ORIGINAL and a.color_tinta == (0, 0, 0)
    assert (a.punto_minimo_mm, a.hueco_minimo_mm) == (0.25, 0.15)
    assert (a.desgaste, a.escala_desgaste_mm, a.semilla) == (0.0, 6.0, 0)


@pytest.mark.parametrize(
    "cambio",
    [{"lpi": 5}, {"angulo": 181}, {"alcance": 0}, {"peso": 101}, {"descartar": 21},
     {"bordes_limpios_px": 11}, {"encoger_px": 1.5}, {"color_elegido": (0, 0, 256)},
     {"patron": "estrella"}, {"tolerancia": True}, {"brillo": 101}, {"contraste": -101},
     {"tinta": "doble"}, {"color_tinta": (0, -1, 0)}, {"punto_minimo_mm": 1.1},
     {"hueco_minimo_mm": -0.1}, {"desgaste": 101}, {"escala_desgaste_mm": 0.5}, {"semilla": -1},
     {"semilla": 1.5}],
)
def test_rangos_invalidos(cambio):
    with pytest.raises(ValueError):
        HalftoneSettings(**cambio)


def test_gamma():
    assert HalftoneSettings(peso=0).gamma == 1.0
    assert HalftoneSettings(peso=100).gamma == 0.25
    assert HalftoneSettings(peso=-100).gamma == 4.0


def test_ida_y_vuelta_por_json():
    a = HalftoneSettings(
        knockout="elegido", color_elegido=(10, 20, 30), colores_borrar=[(1, 2, 3)],
        patron=Pattern.LINEAS_ONDULADAS, semitransparencia="cortar", lpi=45,
        brillo=-20, contraste=35, tinta="unica", color_tinta=(255, 255, 255),
        punto_minimo_mm=0.4, hueco_minimo_mm=0, desgaste=25, escala_desgaste_mm=3, semilla=7,
    )
    assert HalftoneSettings.from_dict(json.loads(json.dumps(a.to_dict()))) == a


def test_from_dict_ignora_claves_desconocidas_y_rechaza_invalidas():
    assert HalftoneSettings.from_dict({"lpi": 40, "otra": 1}).lpi == 40
    with pytest.raises(ValueError):
        HalftoneSettings.from_dict({"lpi": 500})


def test_un_preset_anterior_a_la_ampliacion_carga_con_los_valores_por_defecto():
    viejo = HalftoneSettings().to_dict()
    for clave in ("brillo", "contraste", "tinta", "color_tinta", "punto_minimo_mm",
                  "hueco_minimo_mm", "desgaste", "escala_desgaste_mm", "semilla"):
        del viejo[clave]
    a = HalftoneSettings.from_dict(viejo)
    assert a == HalftoneSettings()


def test_milimetros_a_pixeles():
    assert mm_a_px(25.4) == 300.0
    assert round(mm_a_px(0.25), 2) == 2.95
