"""Cálculo en vivo compartido por los paneles (spec-semitonos 9.2).

Reglas:

1. Un cambio con el cálculo libre lanza de inmediato el cálculo parcial (la zona visible).
2. Un cambio con un cálculo en curso queda pendiente; al terminar se calcula solo el último.
3. El cálculo completo se lanza tras `espera_ms` sin cambios y nunca durante un gesto (arrastre
   de una barra o de una interacción del lienzo).

El panel aporta dos funciones que lanzan el trabajo en segundo plano y llama a `terminado()`
cuando ese trabajo acaba, haya servido o no. Sin función completa, el parcial es todo el cálculo.
Si un parcial resultó ser la imagen entera y sigue vigente, el panel llama antes a
`completo_listo()` y el completo no se repite.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer


class CalculoEnVivo(QObject):
    def __init__(
        self,
        parcial: Callable[[], None],
        completo: Callable[[], None] | None = None,
        espera_ms: int = 400,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._parcial = parcial
        self._completo = completo
        self.ocupado = False
        self._pendiente = False
        self._falta_completo = False
        self._gestos = 0
        self._espera = QTimer(self)
        self._espera.setSingleShot(True)
        self._espera.setInterval(espera_ms)
        self._espera.timeout.connect(self._tras_espera)

    @property
    def en_gesto(self) -> bool:
        return self._gestos > 0

    def cambio(self) -> None:
        """Los ajustes cambiaron: hace falta un parcial y, cuando todo se calme, un completo."""
        self._falta_completo = self._completo is not None
        self._espera.stop()
        if self.ocupado:
            self._pendiente = True
        else:
            self._lanzar_parcial()

    def terminado(self) -> None:
        """El trabajo lanzado acabó."""
        self.ocupado = False
        if self._pendiente:
            self._pendiente = False
            self._lanzar_parcial()
        elif self._falta_completo and not self.en_gesto and not self._espera.isActive():
            self._espera.start()

    def completo_listo(self) -> None:
        """El cálculo que acaba cubrió la imagen entera con lo vigente: el completo ya no hace falta.

        Pasa cuando se ve toda la imagen y el parcial es la imagen completa. Un cambio que llegó
        durante el cálculo sigue pendiente y vuelve a pedir el completo.
        """
        if not self._pendiente:
            self._falta_completo = False
            self._espera.stop()

    def iniciar_gesto(self) -> None:
        self._gestos += 1
        self._espera.stop()

    def terminar_gesto(self) -> None:
        self._gestos = max(0, self._gestos - 1)
        if not self.en_gesto and self._falta_completo and not self.ocupado:
            self._espera.start()

    def detener(self) -> None:
        """Descarta lo pendiente (al cerrar la herramienta o abrir otra imagen)."""
        self._espera.stop()
        self._pendiente = False
        self._falta_completo = False

    def _lanzar_parcial(self) -> None:
        self.ocupado = True
        self._parcial()

    def _tras_espera(self) -> None:
        if self.en_gesto or not self._falta_completo:
            return
        if self.ocupado:
            # Lo retoma terminado(): vuelve a esperar y, si nada cambió, lanza el completo.
            return
        self._falta_completo = False
        self.ocupado = True
        self._completo()
