"""Preferencias sueltas de la app en %APPDATA%\\ImageStudio\\preferencias.json."""

from __future__ import annotations

import json
import math
from pathlib import Path

from image_studio.core.revision_dtf import MINIMO_FINO_MM
from image_studio.pipeline.presets_store import config_dir

MINIMO_FINO_RANGO = (0.1, 5.0)


class Preferencias:
    ARCHIVO = "preferencias.json"

    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta or config_dir() / self.ARCHIVO

    @property
    def minimo_fino_mm(self) -> float:
        """Mínimo de la revisión de líneas y huecos finos (spec 12.5)."""
        valor = self._leer().get("minimo_fino_mm")
        bajo, alto = MINIMO_FINO_RANGO
        if isinstance(valor, (int, float)) and math.isfinite(valor) and bajo <= valor <= alto:
            return float(valor)
        return MINIMO_FINO_MM

    @minimo_fino_mm.setter
    def minimo_fino_mm(self, valor: float) -> None:
        datos = self._leer()
        datos["minimo_fino_mm"] = round(float(valor), 2)
        self._escribir(datos)

    def _leer(self) -> dict:
        try:
            datos = json.loads(self.ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return datos if isinstance(datos, dict) else {}

    def _escribir(self, datos: dict) -> None:
        try:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            self.ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass  # sin guardar antes que fallar en la interfaz
