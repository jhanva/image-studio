"""Presets de la herramienta de semitonos en %APPDATA%\\ImageStudio\\halftone_presets.json."""

from __future__ import annotations

from image_studio.core.halftone.settings import HalftoneSettings, KnockoutMode, TintMode
from image_studio.pipeline.presets_store import PresetStore

HALFTONE_PRESETS: dict[str, HalftoneSettings] = {
    "Camiseta negra": HalftoneSettings(knockout=KnockoutMode.NEGRO),
    "Camiseta blanca": HalftoneSettings(knockout=KnockoutMode.BLANCO),
    "Una tinta blanca": HalftoneSettings(
        knockout=KnockoutMode.NEGRO, tinta=TintMode.UNICA, color_tinta=(255, 255, 255)
    ),
    "Una tinta negra": HalftoneSettings(
        knockout=KnockoutMode.BLANCO, tinta=TintMode.UNICA, color_tinta=(0, 0, 0)
    ),
}


class HalftonePresetStore(PresetStore):
    ARCHIVO = "halftone_presets.json"
    INCLUIDOS = HALFTONE_PRESETS
    TIPO = HalftoneSettings
