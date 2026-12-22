"""Guarda en disco lo que detecta la IA para no repetirlo al ajustar una receta (spec-agente 5)."""

from __future__ import annotations

import hashlib
import json
import uuid
import zipfile
from pathlib import Path

import numpy as np

from image_studio import __version__
from image_studio.core.image_io import ImageDoc
from image_studio.pipeline.remove_bg import RemovalResult
from image_studio.pipeline.settings import PipelineSettings


class MotorEnDisco:
    """Un removedor con la misma interfaz `run` que RemoverCache.

    Solo se guarda el alfa: el color limpio sale de él y del original (`EditSession.resultado_final`).
    """

    def __init__(self, motor, carpeta: Path):
        self._motor = motor
        self._carpeta = Path(carpeta)
        self.aciertos = 0

    def run(self, doc: ImageDoc, ajustes: PipelineSettings, usar_alfa_existente: bool = False) -> RemovalResult:
        if usar_alfa_existente:
            return self._motor.run(doc, ajustes, usar_alfa_existente)
        ruta = self._carpeta / f"{_clave(doc.rgb, ajustes)}.npz"
        guardado = self._leer(ruta, doc)
        if guardado is not None:
            self.aciertos += 1
            return guardado
        resultado = self._motor.run(doc, ajustes)
        self._guardar(ruta, resultado)
        return resultado

    @staticmethod
    def _leer(ruta: Path, doc: ImageDoc) -> RemovalResult | None:
        try:
            with np.load(ruta, allow_pickle=False) as datos:
                alfa, baja = datos["alfa"], bool(datos["baja"])
                motivo, dispositivo = str(datos["motivo"]), str(datos["dispositivo"])
        except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
            return None  # no existe o quedó dañado: se calcula de nuevo
        if alfa.shape != doc.rgb.shape[:2]:
            return None
        return RemovalResult(doc.rgb, alfa, None, baja, motivo, {}, dispositivo)

    def _guardar(self, ruta: Path, resultado: RemovalResult) -> None:
        self._carpeta.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_name(f"{ruta.stem}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            with open(temporal, "wb") as archivo:
                np.savez(
                    archivo, alfa=resultado.alpha, baja=resultado.baja_confianza,
                    motivo=resultado.motivo_confianza, dispositivo=resultado.dispositivo,
                )
            temporal.replace(ruta)
        except OSError:
            temporal.unlink(missing_ok=True)  # sin caché se trabaja igual, solo que más lento


def _clave(rgb: np.ndarray, ajustes: PipelineSettings) -> str:
    huella = hashlib.blake2b(digest_size=16)
    huella.update(json.dumps([__version__, rgb.shape, ajustes.to_dict()], sort_keys=True).encode())
    huella.update(np.ascontiguousarray(rgb))
    return huella.hexdigest()
