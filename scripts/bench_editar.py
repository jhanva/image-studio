"""Mide la herramienta Editar sobre una imagen sintética de 24 MP (spec-editar 3.8, E11).

Uso: .\\.venv\\Scripts\\python.exe -X utf8 scripts\\bench_editar.py [--ancho 6000 --alto 4000]
"""

from __future__ import annotations

import argparse
import os
import time

import cv2
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from image_studio.core.edit.crop import crop  # noqa: E402
from image_studio.core.edit.hue_saturation import hue_saturation  # noqa: E402
from image_studio.core.edit.resize import resize  # noqa: E402
from image_studio.core.edit.settings import CropSettings, Gama, HueSaturationSettings, ResampleMethod  # noqa: E402

OBJETIVOS_MS = {
    "tono, zona visible al 100%": 100,
    "tono, toda la imagen a la vista (reducida)": 100,
    "aplicar tono": 1000,
    "mover o girar el marco (vista)": 33,
    "aplicar recorte con giro": 1500,
    "aplicar tamaño (reducir a la mitad)": 1500,
    "aplicar tamaño (ampliar a 150%)": 1500,
}
PROXY_PIXELES = 1_500_000  # igual que tools/edit/panel.py


def _imagen(ancho: int, alto: int) -> np.ndarray:
    yy, xx = np.mgrid[:alto, :ancho].astype(np.float32)
    rgb = np.empty((alto, ancho, 3), np.uint8)
    rgb[..., 0] = (xx / ancho * 255).astype(np.uint8)
    rgb[..., 1] = (yy / alto * 255).astype(np.uint8)
    rgb[..., 2] = ((np.sin(xx / 97) * np.cos(yy / 53) + 1) * 127).astype(np.uint8)
    return rgb


def _medir(nombre: str, funcion, repeticiones: int = 3) -> float:
    mejor = float("inf")
    for _ in range(repeticiones):
        t0 = time.perf_counter()
        funcion()
        mejor = min(mejor, time.perf_counter() - t0)
    ms = mejor * 1000
    objetivo = OBJETIVOS_MS[nombre]
    estado = "ok" if ms <= objetivo else "SOBRE EL OBJETIVO"
    print(f"{nombre:45s} {ms:8.0f} ms  (objetivo <= {objetivo} ms: {estado})")
    return ms


def _proxy(rgb: np.ndarray, ajustes: HueSaturationSettings) -> np.ndarray:
    alto, ancho = rgb.shape[:2]
    f = (PROXY_PIXELES / (ancho * alto)) ** 0.5
    chico = cv2.resize(rgb, (round(ancho * f), round(alto * f)), interpolation=cv2.INTER_AREA)
    return cv2.resize(hue_saturation(chico, ajustes), (ancho, alto), interpolation=cv2.INTER_LINEAR)


def _marco(rgb: np.ndarray) -> float:
    """Tiempo por cuadro al girar el marco: transformación de la capa más el repintado del lienzo."""
    from PySide6.QtCore import QRectF
    from PySide6.QtWidgets import QApplication

    from image_studio.core.image_io import ImageDoc
    from image_studio.tools.edit.panel import EditTool

    app = QApplication.instance() or QApplication([])
    tool = EditTool()
    tool.resize(1600, 1000)
    tool.show()
    app.processEvents()
    alto, ancho = rgb.shape[:2]
    tool.abrir_documento(ImageDoc(__import__("pathlib").Path("bench.png"), rgb, None, (300.0, 300.0), None))
    app.processEvents()
    rect = QRectF(ancho * 0.1, alto * 0.1, ancho * 0.8, alto * 0.8)
    tiempos = []
    for i in range(30):
        t0 = time.perf_counter()
        tool.recorte.set_marco(rect.translated(i * 3, 0), -10 + i * 0.7)
        tool.lienzo.viewport().repaint()
        tiempos.append(time.perf_counter() - t0)
    tool.close()
    return float(np.median(tiempos))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ancho", type=int, default=6000)
    parser.add_argument("--alto", type=int, default=4000)
    args = parser.parse_args()
    rgb = _imagen(args.ancho, args.alto)
    print(f"Imagen {args.ancho}x{args.alto} ({args.ancho * args.alto / 1e6:.0f} MP)")
    ajustes = HueSaturationSettings().con_gama(Gama.TODOS, tono=20, saturacion=30).con_gama(Gama.ROJOS, saturacion=-40)

    visible = rgb[1000:2000, 1500:3100]  # viewport de 1600 x 1000 al 100%
    _medir("tono, zona visible al 100%", lambda: hue_saturation(visible, ajustes), 5)
    _medir("tono, toda la imagen a la vista (reducida)", lambda: _proxy(rgb, ajustes), 5)
    _medir("aplicar tono", lambda: hue_saturation(rgb, ajustes))

    cuadro = _marco(rgb) * 1000
    objetivo = OBJETIVOS_MS["mover o girar el marco (vista)"]
    estado = "ok" if cuadro <= objetivo else "SOBRE EL OBJETIVO"
    print(f"{'mover o girar el marco (vista)':45s} {cuadro:8.0f} ms  (objetivo <= {objetivo} ms: {estado}, mediana de 30 cuadros)")

    giro = CropSettings(cx=args.ancho / 2, cy=args.alto / 2, ancho=args.ancho * 0.8, alto=args.alto * 0.8, angulo=7.5)
    _medir("aplicar recorte con giro", lambda: crop(rgb, None, giro))
    _medir("aplicar tamaño (reducir a la mitad)", lambda: resize(rgb, None, args.ancho // 2, args.alto // 2, ResampleMethod.AUTOMATICO))
    ancho15, alto15 = int(args.ancho * 1.5), int(args.alto * 1.5)
    if ancho15 * alto15 <= 60_000_000:
        _medir("aplicar tamaño (ampliar a 150%)", lambda: resize(rgb, None, ancho15, alto15, ResampleMethod.AUTOMATICO), 2)


if __name__ == "__main__":
    main()
