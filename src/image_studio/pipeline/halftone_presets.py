"""Presets de la herramienta de semitonos en %APPDATA%\\ImageStudio\\halftone_presets.json."""

from __future__ import annotations

from image_studio.core.halftone.settings import AlphaMode, HalftoneSettings, KnockoutMode, TintMode
from image_studio.pipeline.presets_store import PresetStore

PRESET_INICIAL = "Fondo automático"

HALFTONE_PRESETS: dict[str, HalftoneSettings] = {
    # Abrir y exportar: quita el fondo sólido y trama contra negro o blanco según el borde (spec 10.2).
    PRESET_INICIAL: HalftoneSettings(knockout=KnockoutMode.AUTO, quitar_fondo=True),
    # Humo, luces y sombras difusas a puntos opacos; lo opaco queda sólido (spec 11.3).
    "Humo y transparencias": HalftoneSettings(knockout=KnockoutMode.NINGUNO, semitransparencia=AlphaMode.TRAMAR),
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
