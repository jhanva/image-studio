import json

import pytest

from image_studio.core.vector.settings import VectorSettings


def test_valores_por_defecto():
    a = VectorSettings()
    assert a.limpiar and a.quitar_fondo and a.tolerancia == 8.0
    assert (a.colores, a.suavizado, a.quitar_manchas, a.esquinas, a.precision) == (6, 1.0, 16.0, 100.0, 0.5)


@pytest.mark.parametrize(
    "cambio",
    [{"colores": 1}, {"colores": 17}, {"colores": 4.5}, {"suavizado": 0.2}, {"suavizado": 3.1},
     {"quitar_manchas": -1}, {"quitar_manchas": 401}, {"esquinas": 181}, {"precision": 0.05},
     {"precision": 3.5}, {"tolerancia": 51}, {"colores": True}],
)
def test_rangos_invalidos(cambio):
    with pytest.raises(ValueError):
        VectorSettings(**cambio)


def test_ida_y_vuelta_por_json_y_claves_desconocidas():
    a = VectorSettings(limpiar=False, colores=3, esquinas=45, precision=1.2)
    assert VectorSettings.from_dict(json.loads(json.dumps(a.to_dict()))) == a
    assert VectorSettings.from_dict({"colores": 4, "otra": 1}).colores == 4
    with pytest.raises(ValueError):
        VectorSettings.from_dict({"colores": 99})
