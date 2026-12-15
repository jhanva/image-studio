import hashlib
import json

import numpy as np
import pytest

from image_studio.core.halftone.cleanup import cleanup_mask
from image_studio.core.halftone.knockout import knockout_color
from image_studio.core.halftone.render import render
from image_studio.core.halftone.settings import AlphaMode, HalftoneSettings, KnockoutMode, Pattern, TintMode
from image_studio.pipeline.halftone_presets import HALFTONE_PRESETS, PRESET_INICIAL, HalftonePresetStore
from image_studio.pipeline.presets_store import PresetStore


def test_incluidos():
    todos = HalftonePresetStore().todos()
    assert list(todos) == [
        "Fondo automático", "Humo y transparencias", "Camiseta negra", "Camiseta blanca",
        "Una tinta blanca", "Una tinta negra",
    ]
    humo = todos["Humo y transparencias"]
    assert (humo.knockout, humo.semitransparencia) == (KnockoutMode.NINGUNO, AlphaMode.TRAMAR)
    assert todos["Camiseta blanca"].knockout is KnockoutMode.BLANCO
    blanca, negra = todos["Una tinta blanca"], todos["Una tinta negra"]
    assert (blanca.knockout, blanca.tinta, blanca.color_tinta) == (KnockoutMode.NEGRO, TintMode.UNICA, (255, 255, 255))
    assert (negra.knockout, negra.tinta, negra.color_tinta) == (KnockoutMode.BLANCO, TintMode.UNICA, (0, 0, 0))
    for nombre in todos:
        with pytest.raises(ValueError):
            HalftonePresetStore().borrar(nombre)


def test_fondo_automatico_es_el_inicial():
    assert PRESET_INICIAL == "Fondo automático"
    esperado = HalftoneSettings(knockout=KnockoutMode.AUTO, quitar_fondo=True)
    assert HalftonePresetStore().todos()[PRESET_INICIAL] == esperado


def test_guardar_releer_y_borrar(tmp_path):
    ajustes = HalftoneSettings(patron=Pattern.ELIPSE, colores_borrar=[(1, 2, 3)])
    HalftonePresetStore().guardar("Vintage ñ", ajustes)
    assert HalftonePresetStore().todos()["Vintage ñ"] == ajustes
    texto = (tmp_path / "config" / "halftone_presets.json").read_text(encoding="utf-8")
    assert json.loads(texto)["presets"]["Vintage ñ"]["patron"] == "elipse"
    HalftonePresetStore().borrar("Vintage ñ")
    assert "Vintage ñ" not in HalftonePresetStore().todos()


def test_no_se_mezcla_con_los_presets_del_quitafondos():
    HalftonePresetStore().guardar("x", HalftoneSettings())
    assert "x" not in PresetStore().todos()


def test_nombres_invalidos_y_archivo_corrupto(tmp_path):
    with pytest.raises(ValueError):
        HalftonePresetStore().guardar("Camiseta negra", HalftoneSettings())
    with pytest.raises(ValueError):
        HalftonePresetStore().borrar("Camiseta blanca")
    ruta = tmp_path / "config" / "halftone_presets.json"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text("{roto", encoding="utf-8")
    assert HalftonePresetStore().todos() == HALFTONE_PRESETS


def test_un_archivo_anterior_a_la_ampliacion_carga(tmp_path):
    viejo = HalftoneSettings(lpi=40).to_dict()
    for clave in ("brillo", "contraste", "tinta", "color_tinta"):
        del viejo[clave]
    ruta = tmp_path / "config" / "halftone_presets.json"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps({"presets": {"Viejo": viejo}}), encoding="utf-8")
    assert HalftonePresetStore().todos()["Viejo"] == HalftoneSettings(lpi=40)


# S38 (spec 10.6): con los ajustes de los presets anteriores a "Fondo automático", la salida es la
# de 0.9.0. Hashes calculados en `develop` antes de agregar ese preset.
_HASHES_0_9_0 = {
    ("Camiseta negra", 0): "53d4681259b11af3fdeafbbfd7260bf6f63db851488b6e35bb84c46cc2c506d1",
    ("Camiseta negra", 255): "90956f643844e87d70e7e947c51adaf9f191dd9cdb0eec961f8adc991b1568b0",
    ("Camiseta blanca", 0): "e450b79cc758f4fbeeabf39d40b2475cd54ae3b839401e63cc84ce288747a6a7",
    ("Camiseta blanca", 255): "205b6757a85c3b40b203aca51d7d6590c51a92f377dac17de23039f81c422f8b",
    ("Una tinta blanca", 0): "55bac5af1e2ed4153bae91f67190674e927115ca370d711e4afd2bcc7d30f881",
    ("Una tinta blanca", 255): "af0c8356294bce86c0aa433a68d2702cf7077811ff7e3bb40a731d4dda2ab1f0",
    ("Una tinta negra", 0): "3fa621b30b2e731a8f82dc0840beca1d7dbea9a6f608360e5c8d7517603ed91a",
    ("Una tinta negra", 255): "4def7c5ac595aa1308463b4947db1fbd0a93e158c9ebab0672580f02b0d4a81e",
}


def _imagen_regresion(fondo: int) -> tuple[np.ndarray, np.ndarray]:
    alto, ancho = 96, 160
    y, x = np.mgrid[0:alto, 0:ancho].astype(np.float32)
    rgb = np.empty((alto, ancho, 3), np.uint8)
    rgb[..., 0] = (x * 255 / (ancho - 1)).astype(np.uint8)
    rgb[..., 1] = (y * 255 / (alto - 1)).astype(np.uint8)
    rgb[..., 2] = ((x + y) * 255 / (ancho + alto - 2)).astype(np.uint8)
    rgb[:12] = fondo
    alpha = np.ones((alto, ancho), np.float32)
    alpha[:, -16:] = np.linspace(1.0, 0.0, 16, dtype=np.float32)[None, :]
    return rgb, alpha


@pytest.mark.parametrize("caso", list(_HASHES_0_9_0), ids=lambda c: f"{c[0]}-{c[1]}")
def test_s38_presets_anteriores_sin_regresion(caso):
    nombre, fondo = caso
    ajustes = HALFTONE_PRESETS[nombre]
    rgb, alpha = _imagen_regresion(fondo)
    eliminado = cleanup_mask(rgb, alpha, ajustes).eliminado
    marcas = np.zeros(alpha.shape, np.uint8)
    salida = render(rgb, alpha, eliminado, marcas, ajustes, knockout_color(ajustes, rgb, alpha))
    assert hashlib.sha256(np.ascontiguousarray(salida).tobytes()).hexdigest() == _HASHES_0_9_0[caso]
