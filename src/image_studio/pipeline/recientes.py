"""Archivos abiertos hace poco, en %APPDATA%\\ImageStudio\\recientes.json (spec 10.6)."""

from __future__ import annotations

import json
from pathlib import Path

from image_studio.pipeline.presets_store import config_dir

MAX_RECIENTES = 8


class RecentStore:
    def __init__(self, ruta: Path | None = None, maximo: int = MAX_RECIENTES):
        self.ruta = ruta or config_dir() / "recientes.json"
        self.maximo = maximo

    def lista(self) -> list[Path]:
        """Los que todavía existen, el más reciente primero. Los que ya no existen se olvidan."""
        guardados = self._leer()
        existentes = [r for r in guardados if r.is_file()]
        if len(existentes) != len(guardados):
            self._escribir(existentes)
        return existentes

    def agregar(self, ruta: Path) -> None:
        ruta = Path(ruta).resolve()
        rutas = [ruta, *(r for r in self._leer() if r != ruta)]
        self._escribir(rutas[: self.maximo])

    def _leer(self) -> list[Path]:
        try:
            datos = json.loads(self.ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(datos, list):
            return []
        return [Path(r) for r in datos if isinstance(r, str)]

    def _escribir(self, rutas: list[Path]) -> None:
        try:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            self.ruta.write_text(json.dumps([str(r) for r in rutas], ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass  # sin recientes antes que fallar al abrir una imagen
