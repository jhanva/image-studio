import json

import pytest

from image_studio.core.halftone.settings import HalftoneSettings, KnockoutMode, Pattern, TintMode
from image_studio.pipeline.halftone_presets import HALFTONE_PRESETS, PRESET_INICIAL, HalftonePresetStore
from image_studio.pipeline.presets_store import PresetStore


def test_incluidos():
    todos = HalftonePresetStore().todos()
    assert list(todos) == [
        "Fondo automático", "Camiseta negra", "Camiseta blanca", "Una tinta blanca", "Una tinta negra",
    ]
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
