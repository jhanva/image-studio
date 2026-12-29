"""Línea de comandos: mantenimiento del equipo y trabajo de un agente con una imagen (spec-agente 3).

Los comandos para agentes responden un JSON por la salida estándar, en ASCII para no depender de la
consola. Códigos de salida: 0 correcto, 1 fallo al ejecutar, 2 receta o argumentos inválidos.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import platform
import sys
import traceback
from dataclasses import replace
from pathlib import Path
from time import perf_counter

import numpy as np

from image_studio import __version__
from image_studio.core.export import ExportSettings, ruta_definitiva, save
from image_studio.core.halftone.calibration import calibration_chart
from image_studio.core.halftone.settings import DPI_IMPRESION
from image_studio.core.image_io import ImageDoc, ImageLoadError, load_image
from image_studio.core.memoria import MemoriaInsuficiente
from image_studio.engines.catalogo_mejorar import MODELOS_MEJORAR
from image_studio.engines.hardware import Hardware, detect_hardware
from image_studio.engines.model_manager import MODELOS, ModelError, available_providers, models_dir
from image_studio.engines.warmup import prepare_engines
from image_studio.pipeline.carpeta_trabajo import CarpetaTrabajo, comprobar_destino
from image_studio.pipeline.device_choice import choose
from image_studio.pipeline.ejecutor import Ejecutor, ErrorDeProceso
from image_studio.pipeline.esquema import RecetaInvalida
from image_studio.pipeline.factory import build_remover
from image_studio.pipeline.informe import inspeccionar
from image_studio.pipeline.receta import leer_ajustes_de_carta, leer_receta, opciones
from image_studio.pipeline.remover_cache import RemoverCache, modelo_descargado
from image_studio.pipeline.settings import PRESETS
from image_studio.pipeline.vistas import escribir_entrada

COMANDOS = ("preparar", "diagnostico", "opciones", "inspeccionar", "procesar", "guardar", "carta")


class _Analizador(argparse.ArgumentParser):
    """Un argumento equivocado también se responde en JSON."""

    def error(self, message):
        raise RecetaInvalida(f"Argumentos inválidos: {message}. Uso: {self.format_usage().strip()}", "argumentos")


def build_parser() -> argparse.ArgumentParser:
    parser = _Analizador(prog="image_studio", description="Image Studio")
    comandos = parser.add_subparsers(dest="comando", required=True)
    comandos.add_parser("preparar", help="Compilar el motor de matting (lo usa el instalador)")
    comandos.add_parser("diagnostico", help="Mostrar el equipo, la elección automática y probar el motor")
    comandos.add_parser("opciones", help="Listar todo lo que admite una receta (JSON)")
    ver = comandos.add_parser("inspeccionar", help="Describir una imagen sin modificarla (JSON)")
    ver.add_argument("imagen", type=Path)
    ver.add_argument("--punto", metavar="X,Y", help="Color de un punto, en fracciones de 0 a 1")
    ver.add_argument("--trabajo", type=Path, metavar="CARPETA", help="Dejar ahí una vista reducida, entrada.png")
    procesar = comandos.add_parser("procesar", help="Ejecutar una receta sobre una imagen (JSON)")
    procesar.add_argument("receta", type=Path)
    procesar.add_argument("--trabajo", type=Path, metavar="CARPETA", required=True, help="Dónde dejar el resultado y las vistas")
    guardar = comandos.add_parser("guardar", help="Entregar el resultado ya revisado (JSON)")
    guardar.add_argument("carpeta", type=Path)
    guardar.add_argument("destino", type=Path)
    guardar.add_argument("--reemplazar", action="store_true", help="Permitir que reemplace un archivo existente")
    carta = comandos.add_parser("carta", help="Exportar la carta de calibración de Semitonos (JSON)")
    carta.add_argument("destino", type=Path)
    carta.add_argument("--ajustes", type=Path, metavar="ARCHIVO", help="JSON con preset, ajustes y camiseta")
    carta.add_argument("--reemplazar", action="store_true")
    return parser


def main(argv: list[str] | None = None, crear_removedor=build_remover, hardware: Hardware | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except RecetaInvalida as exc:
        return _responder({"error": str(exc), "donde": exc.donde}, 2)
    if args.comando == "preparar":
        print(f"Motor listo en {prepare_engines():.1f} s")
        return 0
    if args.comando == "diagnostico":
        return _diagnostico(hardware or detect_hardware(), crear_removedor)
    return _para_agente(args, lambda: RemoverCache(crear_removedor, hardware=hardware))


def _para_agente(args, crear_motor) -> int:
    try:
        # Lo que escriba cualquier biblioteca va a la salida de errores: la estándar es solo el JSON.
        with contextlib.redirect_stdout(sys.stderr):
            datos = _AGENTE[args.comando](args, crear_motor)
    except RecetaInvalida as exc:
        return _responder({"error": str(exc), "donde": exc.donde}, 2)
    except ErrorDeProceso as exc:
        return _responder({"error": str(exc), "donde": exc.donde}, 1)
    except (ImageLoadError, MemoriaInsuficiente, ModelError, OSError) as exc:
        return _responder({"error": str(exc)}, 1)
    except MemoryError:
        return _responder({"error": "No hay memoria suficiente para esta operación"}, 1)
    except Exception as exc:  # un fallo de la app: el detalle va a la salida de errores
        traceback.print_exc()
        return _responder({"error": f"Error inesperado: {type(exc).__name__}: {exc}"}, 1)
    return _responder(datos, 0)


def _responder(datos: dict, codigo: int) -> int:
    print(json.dumps(datos, ensure_ascii=True, indent=2))
    return codigo


def _avisar(texto: str) -> None:
    print(texto, file=sys.stderr)


def _opciones(args, crear_motor) -> dict:
    return opciones()


def _inspeccionar(args, crear_motor) -> dict:
    punto = None
    if args.punto is not None:
        try:
            x, y = (float(v) for v in args.punto.split(","))
        except ValueError as exc:
            raise RecetaInvalida("El punto se escribe X,Y con punto decimal: 0.5,0.25", "--punto") from exc
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise RecetaInvalida("El punto va en fracciones de 0 a 1", "--punto")
        punto = x, y
    if args.trabajo is not None:
        carpeta = CarpetaTrabajo(args.trabajo)
        carpeta.preparar(args.imagen)
    doc = load_image(args.imagen)
    datos = inspeccionar(doc, punto)
    if args.trabajo is not None:
        datos["vista"] = str(escribir_entrada(doc, carpeta.ruta))
    return datos


def _procesar(args, crear_motor) -> dict:
    receta = leer_receta(args.receta)
    antes = _en_cache()
    informe = Ejecutor(receta, args.trabajo, crear_motor(), avisar=_avisar).ejecutar()
    descargados = sorted(_en_cache() - antes)
    if descargados:
        informe["avisos"].append(f"Se descargó el modelo {', '.join(descargados)}")
    return informe


def _en_cache() -> set[str]:
    """Nombres de los modelos presentes en la caché, de recorte y de mejora."""
    mejora = {s.nombre for s in MODELOS_MEJORAR.values() if (models_dir() / s.archivo).exists()}
    return {m for m in MODELOS if modelo_descargado(m)} | mejora


def _guardar(args, crear_motor) -> dict:
    carpeta = CarpetaTrabajo(args.carpeta)
    destino = carpeta.entregar(args.destino, args.reemplazar)
    return {"archivo": str(destino), "bytes": destino.stat().st_size}


def _carta(args, crear_motor) -> dict:
    ajustes, camiseta = leer_ajustes_de_carta(args.ajustes)
    ruta = ruta_definitiva(args.destino.resolve(), "png")
    comprobar_destino(ruta, args.reemplazar)
    salida = save(calibration_chart(ajustes, camiseta), ruta, ExportSettings(formato="png", dpi=DPI_IMPRESION))
    return {"archivo": str(salida), "camiseta": list(camiseta), "ajustes": ajustes.to_dict()}


_AGENTE = {
    "opciones": _opciones, "inspeccionar": _inspeccionar, "procesar": _procesar, "guardar": _guardar, "carta": _carta,
}


def _diagnostico(equipo: Hardware, crear_removedor) -> int:
    print(f"Image Studio {__version__} en Python {platform.python_version()}")
    print(f"Ejecutable: {'sí' if getattr(sys, 'frozen', False) else 'no'}")
    print(f"Equipo: {equipo.describir()}")
    print(f"Proveedores ONNX: {', '.join(available_providers())}")
    eleccion = choose("auto", equipo)
    print(f"Automático: {eleccion.descripcion}")
    print(f"Motor de matting listo en {prepare_engines():.1f} s")
    if not (models_dir() / MODELOS[eleccion.modelo].archivo).exists():
        print(f"Modelo {eleccion.modelo} no descargado: se descargará al primer uso")
        return 0
    cache = RemoverCache(crear_removedor, hardware=equipo)
    filas, columnas = np.mgrid[:600, :800]
    rgb = np.full((600, 800, 3), 235, np.uint8)
    rgb[np.hypot(filas - 300, columnas - 400) <= 180] = (200, 40, 30)
    ajustes = replace(PRESETS["persona"], modelo="auto")
    inicio = perf_counter()
    resultado = cache.run(ImageDoc(Path("diagnostico.png"), rgb, None, None, None), ajustes)
    print(f"Prueba de recorte: {perf_counter() - inicio:.1f} s con {resultado.dispositivo}, alfa medio {resultado.alpha.mean():.3f}")
    return 0
