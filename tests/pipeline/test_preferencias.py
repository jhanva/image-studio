"""Preferencias sueltas de la app (spec 12.5: mínimo de líneas finas recordado)."""

import pytest

from image_studio.core.revision_dtf import MINIMO_FINO_MM
from image_studio.pipeline.preferencias import Preferencias


def test_valor_inicial(tmp_path):
    assert Preferencias(tmp_path / "p.json").minimo_fino_mm == MINIMO_FINO_MM


def test_se_conserva_entre_instancias(tmp_path):
    ruta = tmp_path / "p.json"
    Preferencias(ruta).minimo_fino_mm = 1.25
    assert Preferencias(ruta).minimo_fino_mm == 1.25


@pytest.mark.parametrize("contenido", ["no es json", "[1, 2]", '{"minimo_fino_mm": "x"}', '{"minimo_fino_mm": 90}'])
def test_archivo_danado_vuelve_al_inicial(tmp_path, contenido):
    ruta = tmp_path / "p.json"
    ruta.write_text(contenido, encoding="utf-8")
    assert Preferencias(ruta).minimo_fino_mm == MINIMO_FINO_MM
