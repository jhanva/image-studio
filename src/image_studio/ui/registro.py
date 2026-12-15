"""Registro de errores en %APPDATA%\\ImageStudio\\errores.log.

El ejecutable no tiene consola: sin esto, una excepción no prevista en la interfaz o un cierre
abrupto del motor no dejan rastro y no hay forma de saber qué pasó.
"""

from __future__ import annotations

import faulthandler
import logging
import sys
import traceback
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path

from image_studio.pipeline.presets_store import config_dir

NOMBRE = "image_studio"
ARCHIVO = "errores.log"
_registro = logging.getLogger(NOMBRE)
_fallos_nativos = None  # archivo abierto para faulthandler; debe vivir mientras corre la app


def ruta() -> Path:
    return config_dir() / ARCHIVO


def configurar() -> Path | None:
    """Envía el logger "image_studio" a errores.log (1 MB, con una copia anterior).

    También registra los cierres abruptos de código nativo (ONNX Runtime, CUDA) con faulthandler.
    Devuelve la ruta, o None si la carpeta no se puede escribir: sin registro antes que sin app.
    """
    global _fallos_nativos
    destino = ruta()
    if any(getattr(h, "baseFilename", None) == str(destino) for h in _registro.handlers):
        return destino
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        manejador = RotatingFileHandler(destino, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    except OSError:
        return None
    manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    _registro.addHandler(manejador)
    _registro.setLevel(logging.INFO)
    if _fallos_nativos is None:
        try:
            _fallos_nativos = open(destino.with_name("fallos-nativos.log"), "a", encoding="utf-8")
            faulthandler.enable(_fallos_nativos)
        except OSError:
            _fallos_nativos = None
    return destino


def cerrar() -> None:
    """Suelta errores.log y el archivo de faulthandler (lo usan las pruebas)."""
    global _fallos_nativos
    for manejador in list(_registro.handlers):
        if getattr(manejador, "baseFilename", None) == str(ruta()):
            _registro.removeHandler(manejador)
            manejador.close()
    if _fallos_nativos is not None:
        faulthandler.disable()
        _fallos_nativos.close()
        _fallos_nativos = None


def registrar_excepcion(contexto: str) -> None:
    """Llamar dentro de un except: guarda el traceback completo."""
    _registro.exception(contexto)


def instalar_manejador(avisar: Callable[[str], None]) -> None:
    """Toda excepción no capturada se registra y se avisa, en vez de perderse sin consola."""

    def manejador(tipo, valor, rastro) -> None:
        _registro.error("Error no controlado", exc_info=(tipo, valor, rastro))
        if sys.stderr is not None:  # desde el código fuente también se ve en la consola
            traceback.print_exception(tipo, valor, rastro)
        try:
            avisar(f"Error inesperado: {valor}. Detalles en {ruta()}")
        except Exception:
            pass  # el aviso es lo de menos; el error ya quedó registrado

    sys.excepthook = manejador
