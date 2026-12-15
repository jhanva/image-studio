"""Preparar el motor: importar pymatting para que numba compile (o lea su caché)."""

from __future__ import annotations

import os
from pathlib import Path
from time import perf_counter


def configurar_cache_numba(base: Path, ejecutable: Path) -> Path:
    """Caché de numba propia de cada ejecutable empaquetado; hay que llamarla antes de importar numba.

    Empaquetado, numba 0.68 sella la caché con el ejecutable que la creó (`sys.executable`): la que
    deja image-studio-cli.exe no le sirve a ImageStudio.exe y cada uno invalida la del otro, así que
    la app recompilaba el motor (unos 45 s de CPU) al abrirse. Con una carpeta por ejecutable dentro
    de `base` (la carpeta _internal) ninguno pisa la del otro. Respeta NUMBA_CACHE_DIR si ya existe.
    """
    return Path(os.environ.setdefault("NUMBA_CACHE_DIR", str(base / "numba_cache" / ejecutable.stem)))


def prepare_engines() -> float:
    """Devuelve los segundos que tardó; unos 40 s la primera vez en un equipo nuevo y menos de 1 s después."""
    from image_studio.engines import decontaminate, matting_classic

    inicio = perf_counter()
    matting_classic._cargar_pymatting()
    decontaminate._cargar_pymatting()
    return perf_counter() - inicio
