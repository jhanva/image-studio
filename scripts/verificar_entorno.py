"""Comprueba que el entorno de .venv coincide con requirements.txt y requirements-dev.txt.

Errores (salida 1): no es el Python de .venv, falta un paquete o su versión no es la fijada, pip
check encuentra dependencias rotas, o hay dos onnxruntime instalados (el de CPU tapa al de GPU y
CUDA deja de estar disponible).
Avisos (salida 0): paquetes que no pide ningún requirements ni sus dependencias, y GPU sin CUDA.

No instala ni desinstala nada: dice qué hacer.

Uso: .\\.venv\\Scripts\\python.exe -X utf8 scripts\\verificar_entorno.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
_LINEA = re.compile(r"^\s*([A-Za-z0-9_.\-]+)(\[[^\]]*\])?\s*==\s*([^\s;#]+)")
# Herramientas del propio entorno que no son dependencias de la app.
_BASE = {"pip", "setuptools", "wheel", "image-studio"}


def normalizar(nombre: str) -> str:
    return re.sub(r"[-_.]+", "-", nombre).lower()


def leer_fijados(archivo: Path) -> dict[str, tuple[str, set[str]]]:
    """{paquete: (versión, extras)} de un requirements, siguiendo los -r."""
    fijados: dict[str, tuple[str, set[str]]] = {}
    for linea in archivo.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if linea.startswith("-r "):
            fijados.update(leer_fijados(archivo.parent / linea[3:].strip()))
            continue
        coincide = _LINEA.match(linea)
        if coincide:
            extras = {normalizar(e) for e in (coincide.group(2) or "[]")[1:-1].split(",") if e.strip()}
            fijados[normalizar(coincide.group(1))] = (coincide.group(3), extras)
    return fijados


def instalados() -> dict[str, metadata.Distribution]:
    return {normalizar(d.metadata["Name"]): d for d in metadata.distributions()}


def _requeridos(dist: metadata.Distribution, extras: set[str]) -> list[str]:
    nombres = []
    for req in dist.requires or []:
        nombre, _, marcador = req.partition(";")
        nombre = normalizar(re.split(r"[\s\[<>=!~(]", nombre.strip(), maxsplit=1)[0])
        marcador = marcador.strip()
        extra = re.search(r"extra\s*==\s*['\"]([^'\"]+)['\"]", marcador)
        if extra and normalizar(extra.group(1)) not in extras:
            continue
        if marcador and not extra and not _marcador_vale(marcador):
            continue
        nombres.append(nombre)
    return nombres


def _marcador_vale(marcador: str) -> bool:
    """Evalúa los marcadores de plataforma más comunes; ante la duda, cuenta la dependencia."""
    try:
        from packaging.markers import Marker

        return Marker(marcador).evaluate()
    except Exception:
        return True


def cierre(raices: dict[str, set[str]], todos: dict[str, metadata.Distribution]) -> set[str]:
    """Las raíces y todas sus dependencias instaladas, con los extras pedidos."""
    vistos: set[str] = set()
    pendientes = list(raices.items())
    while pendientes:
        nombre, extras = pendientes.pop()
        if nombre in vistos or nombre not in todos:
            continue
        vistos.add(nombre)
        pendientes.extend((dep, set()) for dep in _requeridos(todos[nombre], extras))
    return vistos


def revisar_paquetes(
    fijados: dict[str, tuple[str, set[str]]], todos: dict[str, metadata.Distribution]
) -> tuple[list[str], list[str]]:
    """Faltantes, versiones distintas, onnxruntime duplicado y paquetes sobrantes."""
    errores: list[str] = []
    avisos: list[str] = []
    for nombre, (version, _) in sorted(fijados.items()):
        dist = todos.get(nombre)
        if dist is None:
            errores.append(f"Falta {nombre}=={version}: pip install -r requirements-dev.txt")
        elif dist.version != version:
            errores.append(f"{nombre} {dist.version} instalado, se fijó {version}")
    if "onnxruntime" in todos and "onnxruntime-gpu" in todos:
        quien = sorted(
            n for n, d in todos.items() if "onnxruntime" in _requeridos(d, set()) and n != "onnxruntime-gpu"
        )
        errores.append(
            "Hay dos onnxruntime: el de CPU (" + todos["onnxruntime"].version + ", lo pide "
            + (", ".join(quien) or "nadie") + ") tapa a onnxruntime-gpu y CUDA no está disponible. "
            "Desinstala el paquete que lo pide y luego onnxruntime y onnxruntime-gpu, y vuelve a "
            "instalar con pip install -r requirements-dev.txt"
        )
    necesarios = cierre({n: extras for n, (_, extras) in fijados.items()}, todos) | _BASE
    sobrantes = sorted(n for n in todos if n not in necesarios)
    if sobrantes:
        avisos.append("Paquetes que no pide ningún requirements: " + ", ".join(sobrantes))
    return errores, avisos


def verificar() -> tuple[list[str], list[str]]:
    errores: list[str] = []
    venv = (RAIZ / ".venv").resolve()
    if Path(sys.prefix).resolve() != venv:
        errores.append(f"No es el Python de .venv: {sys.executable}. Usa .\\.venv\\Scripts\\python.exe -X utf8")
    errores_paquetes, avisos = revisar_paquetes(leer_fijados(RAIZ / "requirements-dev.txt"), instalados())
    errores += errores_paquetes
    pip = subprocess.run([sys.executable, "-m", "pip", "check"], capture_output=True, text=True)
    if pip.returncode != 0:
        errores.append("pip check: " + pip.stdout.strip())
    try:
        import onnxruntime

        proveedores = onnxruntime.get_available_providers()
        if "CUDAExecutionProvider" not in proveedores:
            avisos.append("ONNX Runtime sin CUDA (" + ", ".join(proveedores) + "): Quitar fondo usará la CPU")
    except Exception as exc:  # un onnxruntime roto no debe ocultar el resto del informe
        errores.append(f"No se pudo importar onnxruntime: {exc}")
    return errores, avisos


def main() -> int:
    errores, avisos = verificar()
    for texto in errores:
        print("ERROR:", texto)
    for texto in avisos:
        print("AVISO:", texto)
    if not errores:
        print("Entorno coherente con requirements.")
    return 1 if errores else 0


if __name__ == "__main__":
    raise SystemExit(main())
