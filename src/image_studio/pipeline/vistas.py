"""Imágenes reducidas para que un agente, y la persona, vean el resultado (spec-agente 5)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from image_studio.core.export import guardar_atomico
from image_studio.core.image_io import ImageDoc

LADO_VISTA = 1600
CLARO, OSCURO = 235, 200
CELDA = 16
_FILAS = 256
Zona = tuple[float, float, float, float]


def _damero(y0: int, y1: int, ancho: int) -> np.ndarray:
    filas, columnas = np.arange(y0, y1)[:, None] // CELDA, np.arange(ancho)[None, :] // CELDA
    gris = np.where((filas + columnas) % 2 == 0, CLARO, OSCURO).astype(np.float32)
    return np.repeat(gris[..., None], 3, axis=2)


def sobre_fondo(rgb: np.ndarray, alpha: np.ndarray | None, camiseta: tuple[int, int, int] | None) -> np.ndarray:
    """RGB del resultado sobre el color de la camiseta, o sobre un tablero gris si no se indica."""
    if alpha is None:
        return rgb
    alto, ancho = alpha.shape
    salida = np.empty_like(rgb)
    for y0 in range(0, alto, _FILAS):  # por franjas: en float32 ocuparía doce veces la imagen
        y1 = min(alto, y0 + _FILAS)
        fondo = _damero(y0, y1, ancho) if camiseta is None else np.asarray(camiseta, np.float32)
        peso = alpha[y0:y1, :, None]
        salida[y0:y1] = (rgb[y0:y1] * peso + fondo * (1.0 - peso) + 0.5).astype(np.uint8)
    return salida


def reducir(rgb: np.ndarray, lado: int = LADO_VISTA) -> np.ndarray:
    alto, ancho = rgb.shape[:2]
    escala = lado / max(alto, ancho)
    if escala >= 1:
        return rgb
    tamano = max(1, round(ancho * escala)), max(1, round(alto * escala))
    return cv2.resize(rgb, tamano, interpolation=cv2.INTER_AREA)


def rect_de(zona: Zona, ancho: int, alto: int) -> tuple[int, int, int, int]:
    """Una zona en fracciones a píxeles enteros, con al menos 1 px por lado."""
    izq, arr = min(round(zona[0] * ancho), ancho - 1), min(round(zona[1] * alto), alto - 1)
    return izq, arr, max(izq + 1, round(zona[2] * ancho)), max(arr + 1, round(zona[3] * alto))


def rect_detalle(zona: Zona, ancho: int, alto: int, lado: int = LADO_VISTA) -> tuple[int, int, int, int]:
    """Lo que se muestra de una zona sin reducirla: si no cabe en `lado`, su centro."""

    def recortar(a: int, b: int) -> tuple[int, int]:
        sobra = max(0, b - a - lado)
        return a + sobra // 2, b - (sobra - sobra // 2)

    x0, y0, x1, y1 = rect_de(zona, ancho, alto)
    (x0, x1), (y0, y1) = recortar(x0, x1), recortar(y0, y1)
    return x0, y0, x1, y1


def escribir_vista(rgb: np.ndarray, ruta: Path, perfil: bytes | None) -> Path:
    opciones = {"icc_profile": perfil} if perfil else {}
    pil = Image.fromarray(rgb)
    return guardar_atomico(ruta, lambda temporal: pil.save(temporal, "PNG", **opciones))


def escribir_entrada(doc: ImageDoc, carpeta: Path) -> Path:
    """La imagen original reducida, sobre un tablero gris si tiene transparencia."""
    return escribir_vista(reducir(sobre_fondo(doc.rgb, doc.alpha, None)), carpeta / "entrada.png", doc.icc_profile)
