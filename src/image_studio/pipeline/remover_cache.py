"""Un removedor por modelo y dispositivo, compartido por todas las herramientas."""

from __future__ import annotations

import gc
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace

import numpy as np

from image_studio.engines.hardware import Hardware, detect_hardware
from image_studio.engines.model_manager import MODELOS, models_dir
from image_studio.pipeline.device_choice import Eleccion, choose
from image_studio.pipeline.factory import build_remover


def proveedor_real(removedor) -> str | None:
    """Proveedor de ONNX Runtime que usa el removedor, o None si no se puede saber."""
    return getattr(getattr(removedor, "segmentador", None), "proveedor", None)


def modelo_descargado(modelo: str) -> bool:
    return (models_dir() / MODELOS[modelo].archivo).exists()


INACTIVIDAD_S = 600.0
"""Sin quitar fondos durante este tiempo, el modelo se descarga: BiRefNet ocupa casi toda una
GPU de 8 GB y unos 1,5 GB de RAM. Volver a cargarlo tarda unos 13 s."""


class RemoverCache:
    def __init__(self, crear=build_remover, hardware: Hardware | None = None,
                 descargado: Callable[[str], bool] = modelo_descargado,
                 inactividad_s: float | None = INACTIVIDAD_S):
        self._crear = crear
        self._hardware = hardware
        self._descargado = descargado
        self._removedores: dict[tuple[str, str], object] = {}
        self._gpu_no_responde = False
        # Por qué se dejó de usar la GPU, para el mensaje y el registro de errores.
        self.motivo_gpu: str | None = None
        # Cargar BiRefNet tarda unos 11 s; el candado evita cargarlo dos veces si la vista previa
        # y el recorte final lo piden a la vez.
        self._candado = threading.Lock()
        # Una inferencia a la vez: dos juntas no caben en una GPU de 8 GB, y la que se queda sin
        # memoria de video haría pasar la sesión entera a CPU.
        self._inferencia = threading.Lock()
        self._inactividad_s = inactividad_s
        self._en_uso = 0
        self._temporizador: threading.Timer | None = None

    @property
    def cargado(self) -> bool:
        return bool(self._removedores)

    @contextmanager
    def _uso(self) -> Iterator[None]:
        """Mientras dura, el modelo no se descarga; al terminar el último uso vuelve a contar."""
        with self._candado:
            self._en_uso += 1
            if self._temporizador is not None:
                self._temporizador.cancel()
                self._temporizador = None
        try:
            yield
        finally:
            with self._candado:
                self._en_uso -= 1
                if self._en_uso == 0 and self._inactividad_s is not None and self._removedores:
                    self._temporizador = threading.Timer(self._inactividad_s, self.liberar)
                    self._temporizador.daemon = True
                    self._temporizador.start()

    def liberar(self) -> bool:
        """Descarga los modelos si nadie los está usando; devuelve si los descargó."""
        with self._candado:
            if self._en_uso or not self._removedores:
                return False
            self._removedores.clear()
            self._temporizador = None
        gc.collect()  # la sesión de ONNX Runtime devuelve la memoria de video al destruirse
        logging.getLogger("image_studio").info("Modelo de recorte descargado por inactividad")
        return True

    @property
    def hardware(self) -> Hardware:
        with self._candado:
            if self._hardware is None:
                self._hardware = detect_hardware()
            return self._hardware

    def get(self, modelo: str, dispositivo: str = "auto", progreso=None):
        clave = (modelo, dispositivo)
        with self._candado:
            if clave not in self._removedores:
                self._removedores[clave] = self._crear(modelo, dispositivo, progreso)
            return self._removedores[clave]

    def precargar(self) -> str | None:
        """Carga el modelo automático y lo calienta con una inferencia, para que el primer recorte
        no espere unos 15 s (carga del modelo y primera pasada de cuDNN).

        Devuelve la descripción de la elección, o None si el modelo aún no está descargado: la
        precarga nunca descarga, eso queda para cuando la persona quite un fondo.

        Si ya hay un recorte en curso no hace falta calentar nada: lo hace el propio recorte.
        """
        eleccion = self._elegir("auto")
        if not self._descargado(eleccion.modelo):
            return None
        with self._uso():
            removedor = self.get(eleccion.modelo, eleccion.dispositivo)
            segmentador = getattr(removedor, "segmentador", None)
            if segmentador is not None and self._inferencia.acquire(blocking=False):
                try:
                    segmentador.predict(np.zeros((64, 64, 3), np.uint8))
                finally:
                    self._inferencia.release()
        return eleccion.descripcion

    def run(self, doc, ajustes, usar_alfa_existente: bool = False):
        """Resuelve el modelo automático, corre en GPU si conviene y, si la GPU no responde, sigue en CPU.

        Si la precarga u otro recorte están infiriendo, espera a que terminen.
        """
        with self._uso(), self._inferencia:
            return self._run(doc, ajustes, usar_alfa_existente)

    def _run(self, doc, ajustes, usar_alfa_existente: bool):
        eleccion = self._elegir(ajustes.modelo)
        if eleccion.dispositivo != "cpu":
            removedor = self.get(eleccion.modelo, eleccion.dispositivo)
            if proveedor_real(removedor) == "CPUExecutionProvider":
                self._gpu_no_responde = True  # ONNX Runtime cayó a CPU sin lanzar error
                self.motivo_gpu = "ONNX Runtime no pudo usar CUDA"
            else:
                try:
                    resultado = removedor.run(doc, replace(ajustes, modelo=eleccion.modelo), usar_alfa_existente)
                    return replace(resultado, dispositivo=eleccion.descripcion)
                except Exception as error_gpu:  # memoria de video insuficiente, driver viejo, DLL ausentes...
                    return self._repetir_en_cpu(doc, ajustes, usar_alfa_existente, error_gpu)
            eleccion = self._elegir(ajustes.modelo)
        removedor = self.get(eleccion.modelo, "cpu")
        resultado = removedor.run(doc, replace(ajustes, modelo=eleccion.modelo), usar_alfa_existente)
        return replace(resultado, dispositivo=eleccion.descripcion)

    def _repetir_en_cpu(self, doc, ajustes, usar_alfa_existente: bool, error_gpu: Exception):
        """Repite en CPU; solo si ahí funciona la culpa era de la GPU y se deja de usarla.

        Un error que se repite en CPU (por ejemplo, falta de RAM en el matting) no es de la GPU:
        se propaga para que la persona lo vea, en vez de pasar la sesión entera a CPU en silencio.
        """
        eleccion = choose(ajustes.modelo, replace(self.hardware, gpu=None, vram_mb=0))
        resultado = self.get(eleccion.modelo, "cpu").run(
            doc, replace(ajustes, modelo=eleccion.modelo), usar_alfa_existente
        )
        self._gpu_no_responde = True
        self.motivo_gpu = f"{type(error_gpu).__name__}: {error_gpu}"
        logging.getLogger("image_studio").warning("La GPU falló; se sigue en CPU", exc_info=error_gpu)
        return replace(resultado, dispositivo=f"{eleccion.modelo} en CPU (la GPU no respondió)")

    def _elegir(self, modelo: str) -> Eleccion:
        if not self._gpu_no_responde:
            return choose(modelo, self.hardware)
        # Con la GPU fuera de juego se elige como en un equipo sin GPU (modelo liviano si es automático).
        eleccion = choose(modelo, replace(self.hardware, gpu=None, vram_mb=0))
        return replace(eleccion, descripcion=f"{eleccion.modelo} en CPU (la GPU no respondió)")
