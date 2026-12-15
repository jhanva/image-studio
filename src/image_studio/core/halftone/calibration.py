"""Carta de calibración imprimible: referencias sólidas frente a semitonos por peso (spec 8.3)."""

from __future__ import annotations

from dataclasses import replace

import cv2
import numpy as np

from image_studio.core.halftone.knockout import BLANCO, NEGRO, luma
from image_studio.core.halftone.render import render
from image_studio.core.halftone.settings import Color, HalftoneSettings, KnockoutMode, TintMode

PESOS = (-80, -60, -40, -20, 0, 20, 40)
COLUMNAS = tuple(round(0.1 * i, 1) for i in range(1, 10))
LADO = 180  # 0.6 pulgadas a 300 DPI
SEPARACION = 12
MARGEN_IZQUIERDO = 240
CABECERA = 120
FILA_ROTULOS = 60
_FUENTE = cv2.FONT_HERSHEY_SIMPLEX


def reference_ink(ajustes: HalftoneSettings, k: Color) -> Color:
    """Tinta de referencia: la de tinta única, o la opuesta a la camiseta en color original."""
    if ajustes.tinta is TintMode.UNICA:
        return ajustes.color_tinta
    return BLANCO if int(luma(np.array([[k]], np.uint8))[0, 0]) < 128 else NEGRO


def patch_origin(fila: int, columna: int) -> tuple[int, int]:
    """Esquina superior izquierda (x, y) del parche."""
    paso = LADO + SEPARACION
    return MARGEN_IZQUIERDO + columna * paso, CABECERA + FILA_ROTULOS + fila * paso


def _mezcla(k: Color, tinta: Color, p: float) -> Color:
    return tuple(int(round(kc + (tc - kc) * p)) for kc, tc in zip(k, tinta))


def _semitono(color: Color, ajustes: HalftoneSettings, k: Color, alfa: float = 1.0) -> np.ndarray:
    rgb = np.empty((LADO // 2, LADO, 3), np.uint8)
    rgb[...] = color
    forma = rgb.shape[:2]
    return render(
        rgb, np.full(forma, alfa, np.float32), np.zeros(forma, bool), np.zeros(forma, np.uint8), ajustes, k
    )


def _texto(carta: np.ndarray, texto: str, x: int, y: int, escala: float, color: Color) -> None:
    # Sin antialiasing: el alfa de la carta sigue siendo binario.
    mascara = np.zeros(carta.shape[:2], np.uint8)
    cv2.putText(mascara, texto, (x, y), _FUENTE, escala, 255, 2, cv2.LINE_8)
    carta[mascara > 0] = (*color, 255)


def calibration_chart(ajustes: HalftoneSettings, k: Color) -> np.ndarray:
    """RGBA uint8 a 300 DPI con 7 filas de peso y 9 parches del 10% al 90%.

    Usa los ajustes actuales salvo el peso; sin limpieza, borradores ni desgaste.
    """
    tinta = reference_ink(ajustes, k)
    ancho = MARGEN_IZQUIERDO + len(COLUMNAS) * (LADO + SEPARACION)
    alto = CABECERA + FILA_ROTULOS + len(PESOS) * (LADO + SEPARACION)
    carta = np.zeros((alto, ancho, 4), np.uint8)
    base = replace(ajustes, desgaste=0.0, quitar_fondo=False, fondo_interior=False, colores_borrar=())

    cabecera = (
        f"LPI {ajustes.lpi:.0f} | {ajustes.patron.value} | camiseta {k[0]},{k[1]},{k[2]} | "
        f"tinta {ajustes.tinta.value} | punto {ajustes.punto_minimo_mm:.2f} mm"
    )
    _texto(carta, cabecera, 20, 70, 1.1, tinta)
    for columna, p in enumerate(COLUMNAS):
        x, _ = patch_origin(0, columna)
        _texto(carta, f"{round(p * 100)}%", x + 50, CABECERA + 40, 1.0, tinta)
    for fila, peso in enumerate(PESOS):
        x0, y0 = patch_origin(fila, 0)
        _texto(carta, f"peso {peso}", 20, y0 + LADO // 2 + 12, 1.0, tinta)
        ajustes_fila = replace(base, peso=float(peso))
        for columna, p in enumerate(COLUMNAS):
            x, y = patch_origin(fila, columna)
            color = _mezcla(k, tinta, p)
            carta[y : y + LADO // 2, x : x + LADO] = (*color, 255)
            if ajustes.knockout is KnockoutMode.NINGUNO:
                # Spec 11.5: la tinta con alfa p se ve como la mezcla sobre la camiseta.
                semitono = _semitono(tinta, ajustes_fila, k, p)
            else:
                semitono = _semitono(color, ajustes_fila, k)
            carta[y + LADO // 2 : y + LADO, x : x + LADO] = semitono
    return carta
