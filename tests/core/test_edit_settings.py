import pytest

from image_studio.core.edit.settings import (
    GAMAS,
    CropSettings,
    Gama,
    HueSaturationSettings,
    ResampleMethod,
    ResizeSettings,
    Unidad,
    a_px,
    desde_px,
)


def test_recorte_por_defecto_y_rect():
    c = CropSettings(cx=50, cy=40, ancho=100, alto=80)
    assert c.angulo == 0 and c.medida is None
    assert c.rect == (0.0, 0.0, 100.0, 80.0)


@pytest.mark.parametrize("cambio", [{"ancho": 0}, {"alto": -1}, {"angulo": 400}])
def test_recorte_invalido(cambio):
    datos = dict(cx=50, cy=40, ancho=100, alto=80) | cambio
    with pytest.raises(ValueError):
        CropSettings(**datos)


def test_recorte_con_medida_de_impresion():
    c = CropSettings(cx=50, cy=40, ancho=100, alto=80, medida=(10, 15, Unidad.CM, 300))
    assert c.medida_px == (1181, 1772)
    with pytest.raises(ValueError):
        CropSettings(cx=0, cy=0, ancho=1, alto=1, medida=(10, 15, Unidad.PX, 300))


def test_tono_y_saturacion_neutro_y_por_gama():
    h = HueSaturationSettings()
    assert h.es_neutro and len(h.gamas) == len(GAMAS) == 7
    rojos = h.con_gama(Gama.ROJOS, saturacion=-100)
    assert not rojos.es_neutro and rojos.ajuste(Gama.ROJOS) == (0.0, -100.0, 0.0)
    assert rojos.ajuste(Gama.TODOS) == (0.0, 0.0, 0.0)
    assert rojos.rango(Gama.ROJOS) == (0.0, 30.0)
    movido = rojos.con_rango(Gama.ROJOS, centro=10, ancho=45)
    assert movido.rango(Gama.ROJOS) == (10.0, 45.0)
    with pytest.raises(ValueError):
        h.con_gama(Gama.AZULES, tono=200)
    with pytest.raises(ValueError):
        HueSaturationSettings(colorear=True, colorear_tono=400)
    assert not HueSaturationSettings(colorear=True).es_neutro


def test_tamano_valida_y_limita():
    r = ResizeSettings(ancho_px=1181, alto_px=1671, dpi=300)
    assert r.remuestrear and r.metodo is ResampleMethod.AUTOMATICO
    with pytest.raises(ValueError):
        ResizeSettings(ancho_px=10000, alto_px=10000, dpi=300)  # más de 60 MP
    with pytest.raises(ValueError):
        ResizeSettings(ancho_px=10, alto_px=10, dpi=0)


def test_e9_unidades():
    assert desde_px(1181, Unidad.CM, 300, 1181) == pytest.approx(10.0, abs=0.005)
    assert desde_px(1671, Unidad.CM, 300, 1671) == pytest.approx(14.15, abs=0.005)
    assert a_px(20, Unidad.CM, 300, 1181) == 2362
    assert a_px(50, Unidad.PORCENTAJE, 300, 1181) == 590
    assert a_px(2, Unidad.PULGADAS, 300, 1181) == 600
    assert a_px(640, Unidad.PX, 300, 1181) == 640
    assert desde_px(590, Unidad.PORCENTAJE, 300, 1181) == pytest.approx(49.96, abs=0.01)
