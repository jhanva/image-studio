"""Presupuesto de memoria: anticipar si una operación cabe antes de empezarla.

No hay un techo fijo de píxeles (spec 3.5): lo que cabe depende de la memoria libre del equipo en
ese momento. Antes de una operación grande (abrir, cambiar el ancho de impresión, dibujar el
vector al tamaño de impresión) se estima lo que necesita y, si no cabe, se avisa con un mensaje
claro en vez de quedarse sin memoria a mitad de camino.
"""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass

# Margen que se deja libre para el sistema y el resto de la app.
RESERVA_BYTES = 256 * 2**20


class MemoriaInsuficiente(MemoryError):
    """La operación no cabe en la memoria libre; el mensaje está escrito para la persona."""


@dataclass(frozen=True)
class EstadoMemoria:
    fisica_libre: int
    """Bytes de RAM libres: lo que se usa sin paginar a disco."""
    asignable: int
    """Bytes que el sistema todavía puede asignar (RAM más archivo de paginación)."""


def estado_memoria() -> EstadoMemoria | None:
    """Memoria libre del equipo, o None si no se puede saber en este sistema."""
    if sys.platform == "win32":
        return _estado_windows()
    try:
        import os

        pagina = os.sysconf("SC_PAGE_SIZE")
        libres = os.sysconf("SC_AVPHYS_PAGES") * pagina
        return EstadoMemoria(libres, libres)
    except (AttributeError, ValueError, OSError):
        return None


def _estado_windows() -> EstadoMemoria | None:
    class _Estado(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_uint32),
            ("dwMemoryLoad", ctypes.c_uint32),
            ("ullTotalPhys", ctypes.c_uint64),
            ("ullAvailPhys", ctypes.c_uint64),
            ("ullTotalPageFile", ctypes.c_uint64),
            ("ullAvailPageFile", ctypes.c_uint64),
            ("ullTotalVirtual", ctypes.c_uint64),
            ("ullAvailVirtual", ctypes.c_uint64),
            ("ullAvailExtendedVirtual", ctypes.c_uint64),
        ]

    estado = _Estado()
    estado.dwLength = ctypes.sizeof(estado)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(estado)):
        return None
    return EstadoMemoria(int(estado.ullAvailPhys), int(estado.ullAvailPageFile))


def legible(n: float) -> str:
    """Bytes en MB o GB, con un decimal en GB."""
    if n >= 2**30:
        return f"{n / 2**30:.1f} GB"
    return f"{max(1, round(n / 2**20))} MB"


def exigir(necesario: float, que: str) -> None:
    """Lanza MemoriaInsuficiente si `necesario` bytes no caben en lo que el sistema puede asignar.

    `que` completa la frase "No hay memoria suficiente para ...". Sin datos del sistema no se
    bloquea nada: la operación lo intenta y, si falla, el MemoryError se avisa igual.
    """
    estado = estado_memoria()
    if estado is None:
        return
    if necesario + RESERVA_BYTES > estado.asignable:
        raise MemoriaInsuficiente(
            f"No hay memoria suficiente para {que}: hacen falta unos {legible(necesario)} "
            f"y quedan {legible(max(0, estado.asignable - RESERVA_BYTES))} libres. "
            "Cierra otros programas o usa una imagen o un tamaño de impresión menor."
        )


def hay_holgura(necesario: float) -> bool:
    """True si `necesario` bytes caben en la RAM libre sin paginar (o si no se puede saber)."""
    estado = estado_memoria()
    return estado is None or necesario + RESERVA_BYTES <= estado.fisica_libre
