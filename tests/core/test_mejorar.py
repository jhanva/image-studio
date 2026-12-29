import pytest

from image_studio.core.mejorar import tamano_entrada, tamano_salida


@pytest.mark.parametrize("intensidad,tope", [("suave", 1920), ("media", 1440), ("fuerte", 960)])
def test_tope_del_lado_largo(intensidad, tope):
    assert tamano_entrada(4000, 2000, intensidad) == (tope, tope // 2)
    assert tamano_entrada(300, 200, intensidad) == (300, 200)


def test_tamano_de_salida():
    assert tamano_salida(30, 20) == (30, 20)
    assert tamano_salida(30, 20, 4) == (120, 80)
    assert tamano_salida(30, 20, ancho_salida=60) == (60, 40)
    assert tamano_salida(30, 20, alto_salida=10) == (15, 10)


@pytest.mark.parametrize(
    "argumentos",
    [{"escala": 3}, {"ancho_salida": 10, "alto_salida": 10}, {"escala": 2, "ancho_salida": 10}, {"alto_salida": 0}],
)
def test_tamano_de_salida_invalido(argumentos):
    with pytest.raises(ValueError):
        tamano_salida(30, 20, **argumentos)
