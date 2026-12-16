"""Dependencias declaradas y verificación del entorno (fase 8)."""

import ast
import importlib.util
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
_ESPEC = importlib.util.spec_from_file_location("verificar_entorno", RAIZ / "scripts" / "verificar_entorno.py")
verificar_entorno = importlib.util.module_from_spec(_ESPEC)
_ESPEC.loader.exec_module(verificar_entorno)

# Módulo importado -> paquete que lo instala.
_PAQUETE = {
    "PIL": "pillow", "cv2": "opencv-python-headless", "numpy": "numpy", "pillow_heif": "pillow-heif",
    "pymatting": "pymatting", "onnxruntime": "onnxruntime-gpu", "PySide6": "pyside6-essentials",
    "shiboken6": "pyside6-essentials", "numba": "numba",
}


def test_requirements_fija_todo_lo_que_importa_la_app():
    fijados = verificar_entorno.leer_fijados(RAIZ / "requirements.txt")
    importados = set()
    for archivo in (RAIZ / "src" / "image_studio").rglob("*.py"):
        for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            if isinstance(nodo, ast.Import):
                importados |= {a.name.split(".")[0] for a in nodo.names}
            elif isinstance(nodo, ast.ImportFrom) and nodo.module and nodo.level == 0:
                importados.add(nodo.module.split(".")[0])
    terceros = {m for m in importados if m not in sys.stdlib_module_names and m != "image_studio"}
    assert terceros <= set(_PAQUETE), terceros - set(_PAQUETE)
    assert {_PAQUETE[m] for m in terceros} <= set(fijados)
    assert fijados["onnxruntime-gpu"][1] == {"cuda", "cudnn"}


def test_requirements_dev_incluye_los_de_la_app():
    app = verificar_entorno.leer_fijados(RAIZ / "requirements.txt")
    dev = verificar_entorno.leer_fijados(RAIZ / "requirements-dev.txt")
    assert set(app) < set(dev) and {"pytest", "pytest-qt", "pyinstaller"} <= set(dev)


class _Dist:
    def __init__(self, nombre, version, requires=()):
        self.metadata = {"Name": nombre}
        self.version = version
        self.requires = list(requires)


def test_detecta_faltantes_versiones_onnxruntime_doble_y_sobrantes():
    fijados = {"numpy": ("2.0", set()), "onnxruntime-gpu": ("1.31.0", {"cuda"}), "pytest": ("9.0", set())}
    todos = {
        "numpy": _Dist("numpy", "2.1"),
        "onnxruntime-gpu": _Dist("onnxruntime-gpu", "1.31.0", ["numpy", 'nvidia-cublas; extra == "cuda"']),
        "nvidia-cublas": _Dist("nvidia-cublas", "13"),
        "onnxruntime": _Dist("onnxruntime", "1.32.0", ["numpy"]),
        "visor-pdf": _Dist("visor-pdf", "1.0", ["onnxruntime"]),
        "pip": _Dist("pip", "26"),
    }
    errores, avisos = verificar_entorno.revisar_paquetes(fijados, todos)
    assert any("numpy 2.1 instalado, se fijó 2.0" in e for e in errores)
    assert any("Falta pytest==9.0" in e for e in errores)
    assert any("Hay dos onnxruntime" in e and "lo pide visor-pdf" in e for e in errores)
    assert avisos == ["Paquetes que no pide ningún requirements: onnxruntime, visor-pdf"]


def test_un_entorno_coherente_no_da_errores():
    fijados = {"numpy": ("2.0", set())}
    errores, avisos = verificar_entorno.revisar_paquetes(fijados, {"numpy": _Dist("numpy", "2.0")})
    assert errores == [] and avisos == []


@pytest.mark.parametrize("ruta", ["scripts/verificar.ps1", "scripts/build.ps1"])
def test_los_ps1_van_en_crlf(ruta):
    datos = (RAIZ / ruta).read_bytes()
    assert b"\r\n" in datos and datos.count(b"\n") == datos.count(b"\r\n")
