"""Mide tiempos, bloqueo de la interfaz y memoria del flujo completo con la ventana real.

Para cada tamaño (en megapíxeles) se crea una imagen sintética con transparencia en una carpeta
temporal del sistema (fuera del repositorio) y, en un proceso aparte para que la memoria de un
tamaño no contamine el siguiente, se mide:

- abrir: abrir el archivo en la ventana hasta que la vista está lista
- semitonos: pasar al modo Semitonos hasta que la vista completa está al día
- ancho: cambiar el ancho de impresión hasta que la vista vuelve a estar al día
- exportar semitonos, vectorizar, exportar SVG y PNG del vector, exportar Editar (PNG con DTF)
- cambio de documento: abrir una segunda imagen y la memoria que queda tras liberar la primera

De cada paso se informa el tiempo total y el bloqueo máximo del hilo de la interfaz (el mayor
intervalo sin atender eventos, medido con un temporizador de 10 ms). El pico de memoria es el
del proceso (peak working set de Windows).

Uso: .\\.venv\\Scripts\\python.exe -X utf8 scripts\\bench_estabilidad.py [--mp 2 12 24 48 100]
"""

from __future__ import annotations

import argparse
import ctypes
import gc
import json
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

LIMITE_ESPERA_S = 600.0


class _Contadores(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def memoria_mb() -> tuple[float, float]:
    """(actual, pico) del working set del proceso en MB. Solo Windows."""
    c = _Contadores()
    c.cb = ctypes.sizeof(c)
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.WinDLL("psapi")
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Contadores), wintypes.DWORD]
    psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.WorkingSetSize / 2**20, c.PeakWorkingSetSize / 2**20


def memoria_libre_mb() -> float:
    class _Estado(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
            ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
            ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
            ("ullAvailExtendedVirtual", ctypes.c_uint64),
        ]

    e = _Estado()
    e.dwLength = ctypes.sizeof(e)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e))
    return e.ullAvailPhys / 2**20


def imagen_sintetica(mp: float, semilla: int = 0):
    """RGB uint8 y alfa uint8 4:3 de unos `mp` megapíxeles: degradados, figuras, texto y fondo
    transparente con borde suave, como un diseño para DTF."""
    import cv2
    import numpy as np

    ancho = int(round((mp * 1e6 * 4 / 3) ** 0.5))
    alto = int(round(ancho * 3 / 4))
    x = np.linspace(0, 255, ancho, dtype=np.float32)[None, :]
    y = np.linspace(0, 255, alto, dtype=np.float32)[:, None]
    rgb = np.empty((alto, ancho, 3), np.uint8)
    rgb[..., 0] = x.astype(np.uint8)
    rgb[..., 1] = y.astype(np.uint8)
    rgb[..., 2] = (127 + 120 * np.sin(x / 9 + semilla) * np.cos(y / 7)).astype(np.uint8)
    rng = np.random.default_rng(semilla)
    for i in range(24):
        cx, cy = int(rng.integers(0, ancho)), int(rng.integers(0, alto))
        r = int(rng.integers(ancho // 40, ancho // 8))
        color = tuple(int(c) for c in rng.integers(0, 255, 3))
        if i % 2:
            cv2.circle(rgb, (cx, cy), r, color, -1, cv2.LINE_AA)
        else:
            cv2.putText(rgb, "DTF", (cx, cy), cv2.FONT_HERSHEY_DUPLEX, r / 30, color, max(2, r // 12), cv2.LINE_AA)
    alfa = np.zeros((alto, ancho), np.uint8)
    cv2.ellipse(alfa, (ancho // 2, alto // 2), (int(ancho * 0.45), int(alto * 0.45)), 0, 0, 360, 255, -1, cv2.LINE_AA)
    alfa = cv2.GaussianBlur(alfa, (0, 0), max(1.0, ancho / 2000))
    return rgb, alfa


def escribir_png(ruta: Path, mp: float, semilla: int) -> None:
    import numpy as np
    from PIL import Image

    rgb, alfa = imagen_sintetica(mp, semilla)
    Image.fromarray(np.dstack([rgb, alfa])).save(ruta, compress_level=1)


def medir_tamano(mp: float, carpeta: Path) -> dict:
    """Corre en un proceso propio: mide el flujo de un tamaño y devuelve las cifras."""
    from PySide6.QtCore import QElapsedTimer, QTimer
    from PySide6.QtWidgets import QApplication

    from image_studio.pipeline.remover_cache import RemoverCache
    from image_studio.ui.app import crear_herramientas
    from image_studio.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    resultados: dict = {"mp": mp}
    ruta_a = carpeta / f"sintetica-{mp:g}mp-a.png"
    ruta_b = carpeta / f"sintetica-{mp:g}mp-b.png"
    for ruta, semilla in ((ruta_a, 0), (ruta_b, 1)):
        if not ruta.exists():
            escribir_png(ruta, mp, semilla)
    gc.collect()
    resultados["memoria_inicial_mb"] = round(memoria_mb()[0])

    herramientas = crear_herramientas(RemoverCache())
    ventana = MainWindow(*herramientas)
    for herramienta in herramientas:
        herramienta.responder_resolucion = lambda _texto: True
    ventana.editar.responder_tablero = lambda: False
    ventana.editar.responder_descartar = lambda _nombre: True
    ventana.resize(1400, 900)
    ventana.show()
    reloj = QElapsedTimer()
    estado = {"ultimo": 0, "max_ms": 0}

    def latido():
        ahora = reloj.elapsed()
        estado["max_ms"] = max(estado["max_ms"], ahora - estado["ultimo"])
        estado["ultimo"] = ahora

    temporizador = QTimer()
    temporizador.setInterval(10)
    temporizador.timeout.connect(latido)

    def medir(nombre: str, accion, listo) -> None:
        app.processEvents()
        reloj.start()
        estado["ultimo"], estado["max_ms"] = 0, 0
        temporizador.start()
        inicio = time.perf_counter()
        accion()
        latido()
        while not listo():
            if time.perf_counter() - inicio > LIMITE_ESPERA_S:
                resultados[nombre] = {"error": "tiempo agotado"}
                temporizador.stop()
                return
            app.processEvents()
            time.sleep(0.002)
        total = (time.perf_counter() - inicio) * 1000
        temporizador.stop()
        resultados[nombre] = {
            "total_ms": round(total), "bloqueo_max_ms": round(estado["max_ms"]),
            "memoria_mb": round(memoria_mb()[0]),
        }

    editar = ventana.editar
    semitonos = ventana.salidas["semitonos"]
    vectorizar = ventana.salidas["vectorizar"]

    def libre(herramienta) -> bool:
        return not getattr(herramienta, "ocupado", False) and not getattr(herramienta, "exportando", False)

    medir(
        "abrir", lambda: ventana.abrir(ruta_a),
        lambda: editar.sesion is not None and editar.sesion.doc.path == ruta_a and libre(editar),
    )
    medir(
        "semitonos", lambda: ventana.elegir_modo("semitonos"),
        lambda: semitonos.sesion is not None and semitonos.vista_al_dia and libre(semitonos),
    )
    cm = semitonos.casilla_ancho.value()
    medir(
        "ancho", lambda: semitonos.casilla_ancho.setValue(cm * 0.8),
        lambda: semitonos.vista_al_dia and not getattr(semitonos, "redimensionando", False) and libre(semitonos),
    )
    salida = carpeta / f"salida-{mp:g}mp"
    salida.mkdir(exist_ok=True)
    destino = salida / "semitonos.png"
    # Lo que hace el diálogo de exportar: en segundo plano si la herramienta lo permite.
    exportar_s = getattr(semitonos, "exportar_en_segundo_plano", semitonos.exportar_en)
    medir(
        "exportar_semitonos", lambda: exportar_s(destino, lambda: True),
        lambda: destino.exists() and libre(semitonos),
    )
    medir(
        "vectorizar", lambda: ventana.elegir_modo("vectorizar"),
        lambda: vectorizar.sesion is not None and vectorizar.vista_al_dia and libre(vectorizar),
    )
    exportar_v = getattr(vectorizar, "exportar_en_segundo_plano", vectorizar.exportar_en)
    svg = salida / "vector.svg"
    medir("exportar_svg", lambda: exportar_v(svg), lambda: svg.exists() and libre(vectorizar))
    png_v = salida / "vector.png"
    medir("exportar_png_vector", lambda: exportar_v(png_v), lambda: png_v.exists() and libre(vectorizar))
    medir(
        "finos_vector", lambda: vectorizar.revision.accion_finos.setChecked(True),
        lambda: not getattr(vectorizar.revision, "calculando", False),
    )
    vectorizar.revision.accion_finos.setChecked(False)
    ventana.elegir_modo("recortar")
    from image_studio.core.export import ExportSettings

    png_e = salida / "editar.png"
    medir(
        "exportar_editar",
        lambda: editar.exportar_en_segundo_plano(png_e, ExportSettings(formato="png", alfa_dtf=True)),
        lambda: png_e.exists() and libre(editar),
    )
    ventana.elegir_modo("semitonos")
    for _ in range(50):
        app.processEvents()
    gc.collect()
    resultados["memoria_con_documento_mb"] = round(memoria_mb()[0])
    # Abrir puede ser en segundo plano: listo cuando Semitonos muestra la imagen nueva al día.
    medir(
        "cambio_documento", lambda: ventana.abrir(ruta_b),
        lambda: libre(editar) and editar.sesion is not None and editar.sesion.doc.path == ruta_b
        and semitonos.sesion is not None and semitonos.sesion.doc.path == ruta_b
        and semitonos.vista_al_dia and libre(semitonos),
    )
    for _ in range(50):
        app.processEvents()
        time.sleep(0.01)
    gc.collect()
    resultados["memoria_tras_cambio_mb"] = round(memoria_mb()[0])
    resultados["pico_mb"] = round(memoria_mb()[1])
    ventana.close()
    return resultados


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mp", type=float, nargs="+", default=[2, 12, 24, 48, 100])
    parser.add_argument("--hijo", type=float, help=argparse.SUPPRESS)
    parser.add_argument("--carpeta", help=argparse.SUPPRESS)
    parser.add_argument("--json", help="Guarda los resultados en este archivo")
    args = parser.parse_args()
    if args.hijo is not None:
        print(json.dumps(medir_tamano(args.hijo, Path(args.carpeta))))
        return
    todos = []
    with tempfile.TemporaryDirectory(prefix="image-studio-bench-") as carpeta:
        # Ni recientes ni preferencias en el %APPDATA% real.
        os.environ["IMAGE_STUDIO_CONFIG_DIR"] = str(Path(carpeta) / "config")
        for mp in args.mp:
            # Margen: el flujo completo llegó a unos 75 bytes por píxel antes de esta versión.
            necesario = mp * 1e6 * 80 / 2**20
            libre = memoria_libre_mb()
            if necesario > libre:
                print(f"{mp:g} MP: omitido, hacen falta unos {necesario:.0f} MB y hay {libre:.0f} MB libres")
                continue
            proceso = subprocess.run(
                [sys.executable, "-X", "utf8", __file__, "--hijo", str(mp), "--carpeta", carpeta],
                capture_output=True, text=True, encoding="utf-8",
            )
            if proceso.returncode != 0:
                print(f"{mp:g} MP: falló\n{proceso.stderr[-2000:]}")
                continue
            datos = json.loads(proceso.stdout.strip().splitlines()[-1])
            todos.append(datos)
            print(f"\n{mp:g} MP  pico {datos['pico_mb']} MB  con documento {datos['memoria_con_documento_mb']} MB  "
                  f"tras cambiar de documento {datos['memoria_tras_cambio_mb']} MB")
            for clave, valor in datos.items():
                if isinstance(valor, dict):
                    if "error" in valor:
                        print(f"  {clave:22s} {valor['error']}")
                    else:
                        print(f"  {clave:22s} total {valor['total_ms']:7d} ms  bloqueo máx {valor['bloqueo_max_ms']:7d} ms  "
                              f"memoria {valor['memoria_mb']:6d} MB")
    if args.json:
        Path(args.json).write_text(json.dumps(todos, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
