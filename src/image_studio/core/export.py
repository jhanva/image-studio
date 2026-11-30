"""Composición del recorte con su fondo y escritura del archivo final."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from image_studio.core.mask_ops import content_bbox

FORMATOS_SALIDA = {"png": "PNG", "webp": "WEBP", "jpg": "JPEG"}
BLANCO = (255, 255, 255)
DPI_DTF = 300
_CRUZ = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))


class Fondo(str, Enum):
    TRANSPARENTE = "transparente"
    BLANCO = "blanco"
    COLOR = "color"


@dataclass(frozen=True)
class ExportSettings:
    formato: str = "png"
    fondo: Fondo = Fondo.TRANSPARENTE
    color: tuple[int, int, int] = BLANCO
    recortar: bool = False
    margen_px: int = 0
    dpi: int | None = None
    # Preparar para DTF (spec 9): alfa sin semitransparencias, borde contraído y sin motas.
    alfa_dtf: bool = False
    umbral_alfa: float = 0.5
    contraer_px: int = 1
    motas_mm: float = 0.25

    def __post_init__(self) -> None:
        if self.formato not in FORMATOS_SALIDA:
            raise ValueError(f"Formato de salida no soportado: {self.formato}")
        if self.margen_px < 0:
            raise ValueError("margen_px debe ser >= 0")
        if not 0.01 <= self.umbral_alfa <= 0.99:
            raise ValueError("umbral_alfa debe estar entre 0.01 y 0.99")
        if isinstance(self.contraer_px, bool) or int(self.contraer_px) != self.contraer_px or not 0 <= self.contraer_px <= 5:
            raise ValueError("contraer_px debe ser un entero entre 0 y 5")
        if not 0.0 <= self.motas_mm <= 1.0:
            raise ValueError("motas_mm debe estar entre 0 y 1")

    @property
    def aplica_dtf(self) -> bool:
        """El paso DTF solo tiene sentido con fondo transparente en PNG o WebP."""
        return self.alfa_dtf and self.fondo is Fondo.TRANSPARENTE and self.formato in ("png", "webp")


def dtf_alpha(alpha: np.ndarray, umbral: float, contraer_px: int, motas_px: float) -> tuple[np.ndarray, int]:
    """Alfa uint8 binario para DTF y cuántos píxeles eran semitransparentes.

    Binariza con el umbral, erosiona contraer_px en cruz y quita los componentes opacos cuya
    caja tiene un lado mayor menor que motas_px.
    """
    alfa8 = np.clip(alpha * 255.0 + 0.5, 0, 255).astype(np.uint8)
    semitransparentes = int(np.count_nonzero((alfa8 > 0) & (alfa8 < 255)))
    binario = np.where(alpha >= umbral, np.uint8(255), np.uint8(0))
    if contraer_px > 0:
        binario = cv2.erode(binario, _CRUZ, iterations=int(contraer_px))
    if motas_px > 0:
        n, etiquetas, stats, _ = cv2.connectedComponentsWithStats(binario, connectivity=8)
        lado = np.maximum(stats[1:, cv2.CC_STAT_WIDTH], stats[1:, cv2.CC_STAT_HEIGHT])
        for i in np.flatnonzero(lado < motas_px) + 1:
            x, y, w, h = stats[i, :4]
            zona = binario[y : y + h, x : x + w]
            zona[etiquetas[y : y + h, x : x + w] == i] = 0
    return binario, semitransparentes


def compose(
    rgb: np.ndarray, alpha: np.ndarray, ajustes: ExportSettings, informe: dict | None = None
) -> np.ndarray:
    """Devuelve HxWx4 uint8 si el fondo es transparente, o HxWx3 uint8 con el fondo aplicado.

    Con el paso DTF, `informe["semitransparentes"]` recibe cuántos píxeles se binarizaron.
    """
    if ajustes.recortar:
        rgb, alpha = _recortar(rgb, alpha, ajustes.margen_px)
    fondo = ajustes.fondo
    if fondo is Fondo.TRANSPARENTE and ajustes.formato == "jpg":
        fondo = Fondo.BLANCO
    if fondo is Fondo.TRANSPARENTE:
        if ajustes.aplica_dtf:
            motas_px = ajustes.motas_mm * (ajustes.dpi or DPI_DTF) / 25.4
            alfa8, semitransparentes = dtf_alpha(alpha, ajustes.umbral_alfa, ajustes.contraer_px, motas_px)
            if informe is not None:
                informe["semitransparentes"] = semitransparentes
        else:
            alfa8 = np.clip(alpha * 255.0 + 0.5, 0, 255).astype(np.uint8)
        return np.dstack([rgb, alfa8])
    color = np.array(BLANCO if fondo is Fondo.BLANCO else ajustes.color, np.float32)
    peso = alpha[..., None].astype(np.float32)
    mezcla = rgb.astype(np.float32) * peso + color * (1.0 - peso)
    return np.clip(mezcla + 0.5, 0, 255).astype(np.uint8)


def save(
    imagen: np.ndarray, path: str | Path, ajustes: ExportSettings, icc_profile: bytes | None = None
) -> Path:
    destino = Path(path).with_suffix("." + ajustes.formato)
    destino.parent.mkdir(parents=True, exist_ok=True)
    opciones: dict = {}
    if ajustes.dpi:
        opciones["dpi"] = (ajustes.dpi, ajustes.dpi)
    if icc_profile:
        opciones["icc_profile"] = icc_profile
    if ajustes.formato == "webp":
        opciones["lossless"] = True
    if ajustes.formato == "jpg":
        opciones.update(quality=95, subsampling=0)
    Image.fromarray(imagen).save(destino, FORMATOS_SALIDA[ajustes.formato], **opciones)
    return destino


def _recortar(rgb: np.ndarray, alpha: np.ndarray, margen: int):
    caja = content_bbox(alpha)
    if caja is None:
        return rgb, alpha
    alto, ancho = alpha.shape
    x0, y0, x1, y1 = caja
    x0, y0 = max(0, x0 - margen), max(0, y0 - margen)
    x1, y1 = min(ancho, x1 + margen), min(alto, y1 + margen)
    return rgb[y0:y1, x0:x1], alpha[y0:y1, x0:x1]
