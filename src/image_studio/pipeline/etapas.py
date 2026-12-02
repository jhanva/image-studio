"""Base de las sesiones con caché por etapas y número de generación.

El cálculo corre en otro hilo. Cada caché guarda la clave de lo que la produjo; un resultado solo
se guarda si su generación sigue siendo la actual, así que un cálculo viejo nunca contamina la
caché. Los contadores registran cuántas veces se calculó cada etapa (las pruebas los usan para
comprobar qué se recalcula).
"""

from __future__ import annotations

import threading
from collections import Counter
from collections.abc import Callable
from typing import Any


class SesionPorEtapas:
    def __init__(self) -> None:
        self.contadores: Counter[str] = Counter()
        self.generacion = 0
        self._lock = threading.Lock()
        self._caches: dict[str, tuple[tuple, Any]] = {}

    def nueva_generacion(self) -> int:
        """Invalida los cálculos en curso: los que terminen con la generación anterior se descartan."""
        with self._lock:
            self.generacion += 1
            return self.generacion

    def _vigente(self, generacion: int | None) -> bool:
        return generacion is None or generacion == self.generacion

    def _guardada(self, nombre: str) -> tuple[tuple, Any] | None:
        """(clave, valor) de la etapa, o None si nunca se guardó."""
        return self._caches.get(nombre)

    def _cache(self, nombre: str, clave: tuple, calcular: Callable[[], Any], generacion: int | None) -> Any:
        """Valor de la etapa para esa clave: el guardado si coincide, o uno nuevo."""
        guardado = self._caches.get(nombre)
        if guardado is not None and guardado[0] == clave:
            return guardado[1]
        valor = calcular()
        self.contadores[nombre] += 1
        with self._lock:
            if self._vigente(generacion):
                self._caches[nombre] = (clave, valor)
        return valor
