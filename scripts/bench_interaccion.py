"""Mide la interacción en pantalla de Semitonos con la herramienta real (spec-semitonos S27).

Abre una imagen sintética de 3600x4800, deja una zona visible de unos 800x600, simula un arrastre
del control de trama con un evento de ratón cada 16 ms durante 3 s, bajo un bucle de eventos real
(no QTest.qWait, que retiene el GIL), y mide el intervalo entre actualizaciones de la vista.

Uso: .\\.venv\\Scripts\\python.exe -X utf8 scripts\\bench_interaccion.py
"""

from __future__ import annotations

import math
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtCore import QEvent, QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench_halftone import _imagen  # noqa: E402

from image_studio.tools.halftone.panel import HalftoneTool  # noqa: E402

DURACION_S = 3.0
PASO_MS = 16


def medir(app: QApplication, tool: HalftoneTool, zoom: float, nombre: str) -> None:
    tool.lienzo.zoom_real()
    tool.lienzo.zoom(zoom)
    tool.lienzo.centerOn(1800, 2400)
    visible = tool.rect_visible()
    zona = "toda la imagen" if visible is None else f"{visible[2] - visible[0]}x{visible[3] - visible[1]}"
    actualizaciones: list[float] = []
    original = tool._mostrar

    def mostrar(*args):
        mostrado = original(*args)
        if mostrado:
            actualizaciones.append(time.perf_counter())
        return mostrado

    tool._mostrar = mostrar
    tool.accion_trama.trigger()
    vista = tool.lienzo.viewport()
    centro = QPointF(vista.rect().center())
    estado = {"inicio": 0.0, "paso": 0}

    def evento(tipo, punto, boton, botones):
        QApplication.sendEvent(vista, QMouseEvent(tipo, punto, punto, boton, botones, Qt.KeyboardModifier.NoModifier))

    def paso():
        t = time.perf_counter() - estado["inicio"]
        if t >= DURACION_S:
            evento(QEvent.Type.MouseButtonRelease, centro, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
            QTimer.singleShot(1500, app.quit)
            return
        # La manija describe un arco: el ángulo cambia de forma continua.
        a = 0.6 * t
        punto = centro + QPointF(60 * math.cos(a) - 60, 60 * math.sin(a))
        evento(QEvent.Type.MouseMove, punto, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
        QTimer.singleShot(PASO_MS, paso)

    def empezar():
        evento(QEvent.Type.MouseButtonPress, centro, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        estado["inicio"] = time.perf_counter()
        actualizaciones.append(estado["inicio"])
        QTimer.singleShot(PASO_MS, paso)

    QTimer.singleShot(200, empezar)
    app.exec()
    tool._mostrar = original
    tool.accion_mover.trigger()
    durante = [t for t in actualizaciones if t <= estado["inicio"] + DURACION_S]
    intervalos = np.diff(durante) * 1000 if len(durante) > 1 else np.array([float("nan")])
    print(
        f"{nombre:28s} zona {zona:15s} actualizaciones {len(durante) - 1:3d} | "
        f"intervalo mediano {np.median(intervalos):6.0f} ms, p95 {np.percentile(intervalos, 95):6.0f} ms, "
        f"máximo {np.max(intervalos):6.0f} ms, sobre 100 ms: {int((intervalos > 100).sum())}"
    )
    print("  intervalos (ms):", " ".join(f"{v:.0f}" for v in intervalos[:12]), "...")
    if visible is not None:
        print("S27 (máximo <= 100 ms):", "cumple" if np.max(intervalos) <= 100 else "NO cumple")


def main() -> None:
    app = QApplication(sys.argv)
    rgb, _ = _imagen(3600, 4800)
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / "sintetica.png"
        Image.fromarray(rgb).save(ruta)
        tool = HalftoneTool()
        tool.resize(420 + 820, 700)
        tool.show()
        tool.abrir(ruta)
        inicio = time.perf_counter()
        while not tool.vista_al_dia and time.perf_counter() - inicio < 60:
            app.processEvents()
            time.sleep(0.02)
        medir(app, tool, 1.0, "Con zoom al 100%")
        medir(app, tool, 0.08, "Imagen ajustada a la ventana")
        tool.close()


if __name__ == "__main__":
    main()
