"""Mide las etapas de Vectorizar sobre un logo sintético (spec-vectorizar T3).

Uso: .\\.venv\\Scripts\\python.exe -X utf8 scripts\\bench_vector.py [--lado 2000 --colores 6]
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2
import numpy as np

from image_studio.core.image_io import ImageDoc
from image_studio.core.vector.settings import VectorSettings
from image_studio.core.vector.svg import render
from image_studio.pipeline.vector_session import VectorSession


def _logo(lado: int, colores: int) -> np.ndarray:
    rng = np.random.default_rng(0)
    grande = np.full((lado * 2, lado * 2, 3), (245, 245, 240), np.uint8)
    paleta = [tuple(int(v) for v in c) for c in rng.integers(0, 230, (colores - 1, 3))]
    for i in range(40):
        color = paleta[i % len(paleta)]
        x, y = (int(v) for v in rng.integers(0, lado * 2, 2))
        r = int(rng.integers(lado // 20, lado // 6))
        if i % 3 == 0:
            cv2.circle(grande, (x, y), r, color, -1)
        elif i % 3 == 1:
            cv2.rectangle(grande, (x, y), (x + r, y + r // 2), color, -1)
        else:
            mascara = np.zeros(grande.shape[:2], np.uint8)
            cv2.putText(mascara, "Abc", (x, y), cv2.FONT_HERSHEY_DUPLEX, r / 25, 255, max(2, r // 10))
            grande[mascara >= 128] = color
    return cv2.resize(grande, (lado, lado), interpolation=cv2.INTER_AREA)


def _medir(nombre: str, funcion):
    t0 = time.perf_counter()
    resultado = funcion()
    tiempo = time.perf_counter() - t0
    print(f"{nombre:42s} {tiempo * 1000:8.0f} ms")
    return resultado, tiempo


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lado", type=int, default=2000)
    parser.add_argument("--colores", type=int, default=6)
    args = parser.parse_args()
    rgb = _logo(args.lado, args.colores)
    print(f"Logo {args.lado}x{args.lado}, {args.colores} colores")
    doc = ImageDoc(Path("logo.png"), rgb, None, None, None)
    ajustes = VectorSettings(colores=args.colores)
    sesion = VectorSession(doc, ajustes)
    _, t_total = _medir("Primer cálculo completo (V1 a V4)", sesion.calcular)
    for etapa, n in sorted(sesion.contadores.items()):
        print(f"  {etapa}: {n}")
    sesion.set_ajustes(VectorSettings(colores=args.colores, precision=1.0))
    _, t_trazo = _medir("Cambiar precisión (solo V4)", sesion.calcular)
    sesion.set_ajustes(VectorSettings(colores=args.colores - 1, precision=1.0))
    _, t_colores = _medir("Cambiar colores (V2 a V4)", sesion.calcular)
    resultado = sesion.calcular()
    alto, ancho = sesion.forma
    _medir("Vista 1600 px", lambda: render(resultado.capas, 1600, 1600 * alto // ancho, 1600 / ancho))
    curvas = sum(len(c) for capa in resultado.capas for c in capa.contornos)
    print(f"Capas {len(resultado.capas)}, contornos {sum(len(c.contornos) for c in resultado.capas)}, curvas {curvas}")
    peor = max(t_total, t_colores, t_trazo)
    print("T3 (<= 5 s):", "cumple" if peor <= 5.0 else "NO cumple", f"(peor {peor:.2f} s)")


if __name__ == "__main__":
    main()
