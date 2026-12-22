"""Lo que un agente necesita saber de un archivo: medidas, transparencia y avisos (spec-agente 6)."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

import numpy as np

from image_studio.core.edit.settings import CM_POR_PULGADA
from image_studio.core.halftone.cleanup import border_color, similar
from image_studio.core.halftone.knockout import auto_knockout, border_pixels
from image_studio.core.image_io import ImageDoc
from image_studio.core.mask_ops import content_bbox
from image_studio.core.revision_dtf import detectar_tablero, mascara_semitransparente, revisar_finos
from image_studio.pipeline.preferencias import Preferencias

TOLERANCIA_FONDO = 20.0  # la tolerancia inicial de Semitonos: 8 % de 255


def sha256(ruta: Path) -> str:
    with open(ruta, "rb") as archivo:
        return hashlib.file_digest(archivo, "sha256").hexdigest()


def medidas(ancho: int, alto: int, dpi: float | None) -> dict:
    def cm(px: int) -> float | None:
        return round(px / dpi * CM_POR_PULGADA, 2) if dpi else None

    return {
        "ancho_px": ancho, "alto_px": alto, "dpi": round(dpi, 2) if dpi else None,
        "ancho_cm": cm(ancho), "alto_cm": cm(alto),
    }


def describir_alfa(alpha: np.ndarray | None) -> dict:
    """Con `binario`, cada píxel es tinta sólida o nada, que es lo que necesita el DTF.

    `contenido` es la zona que ocupa el diseño, en fracciones de 0 a 1: el ancho en cm es el de toda
    la imagen, con su margen vacío.
    """
    if alpha is None:
        return {
            "tiene": False, "binario": True, "pixeles_semitransparentes": 0, "con_tinta": 1.0,
            "contenido": [0.0, 0.0, 1.0, 1.0],
        }
    semitransparentes = int(np.count_nonzero(mascara_semitransparente(alpha)))
    return {
        "tiene": True,
        "binario": semitransparentes == 0,
        "pixeles_semitransparentes": semitransparentes,
        "con_tinta": round(float(np.count_nonzero(alpha > 0) / alpha.size), 4),
        "contenido": _zona_con_contenido(alpha),
    }


def _zona_con_contenido(alpha: np.ndarray) -> list[float] | None:
    """Redondea hacia fuera: la zona nunca deja fuera un píxel del borde."""
    caja = content_bbox(alpha)
    if caja is None:
        return None
    alto, ancho = alpha.shape
    x0, y0, x1, y1 = caja
    escala = 10**6
    return [
        math.floor(x0 / ancho * escala) / escala, math.floor(y0 / alto * escala) / escala,
        math.ceil(x1 / ancho * escala) / escala, math.ceil(y1 / alto * escala) / escala,
    ]


def avisos_de_finos(alpha: np.ndarray | None, dpi: float | None) -> list[str]:
    """Los mismos que Líneas finas de la app, con el mínimo que la persona eligió ahí."""
    if alpha is None or not dpi:
        return []
    minimo = Preferencias().minimo_fino_mm
    finos = revisar_finos(alpha, dpi, minimo)
    avisos = []
    if finos.trazo_min_mm is not None:
        avisos.append(f"Hay trazos de {finos.trazo_min_mm:.2f} mm, más finos que {minimo:g} mm: pueden no imprimirse")
    if finos.hueco_min_mm is not None:
        avisos.append(f"Hay huecos de {finos.hueco_min_mm:.2f} mm, más finos que {minimo:g} mm: pueden cerrarse")
    return avisos


def inspeccionar(doc: ImageDoc, punto: tuple[float, float] | None = None) -> dict:
    """Describe una imagen abierta sin cambiarla."""
    ancho, alto = doc.size
    alpha = doc.alpha if doc.alpha is not None else np.ones((alto, ancho), np.float32)
    borde = border_color(doc.rgb, alpha)
    marco = border_pixels(doc.rgb, alpha)
    uniforme = 0.0 if borde is None else float(similar(marco[None], borde, TOLERANCIA_FONDO).mean())
    datos = {
        "archivo": str(doc.path),
        **medidas(ancho, alto, doc.dpi[0] if doc.dpi else None),
        "alfa": describir_alfa(doc.alpha),
        "borde": {
            "color": None if borde is None else list(borde),
            "fraccion_de_ese_color": round(uniforme, 3),
            "camiseta_automatica": list(auto_knockout(doc.rgb, alpha)),
        },
        "tablero_dibujado": detectar_tablero(doc.rgb, doc.alpha) is not None,
        "avisos": avisos_de_finos(doc.alpha, doc.dpi[0] if doc.dpi else None),
    }
    if punto is not None:
        x, y = pixel_en(punto, ancho, alto)
        datos["punto"] = {
            "posicion": list(punto), "pixel": [x, y], "color": [int(c) for c in doc.rgb[y, x]],
            "alfa": round(float(alpha[y, x]), 3),
        }
    return datos


def pixel_en(punto: tuple[float, float], ancho: int, alto: int) -> tuple[int, int]:
    return min(int(punto[0] * ancho), ancho - 1), min(int(punto[1] * alto), alto - 1)
