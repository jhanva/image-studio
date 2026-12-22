"""Composición del recorte con su fondo y escritura del archivo final."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from image_studio.core.mask_ops import content_bbox

FORMATOS_SALIDA = {"png": "PNG", "webp": "WEBP", "jpg": "JPEG"}
# Extensiones aceptadas por formato; la primera es la que se agrega si falta.
EXTENSIONES = {"png": (".png",), "webp": (".webp",), "jpg": (".jpg", ".jpeg"), "svg": (".svg",)}
# Extensiones que se reemplazan (y no se conservan) cuando no coinciden con el formato elegido.
_EXTENSIONES_CONOCIDAS = frozenset(
    {".png", ".webp", ".jpg", ".jpeg", ".svg", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".gif"}
)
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


FORMATOS_SIN_DPI = frozenset({"webp"})
"""Pillow no escribe la resolución en WebP: quien lo abra no sabrá el tamaño de impresión."""


def describir_tamano(ancho: int, alto: int, dpi: float | None, formato: str = "png") -> str:
    """Tamaño real de lo exportado: píxeles y, si el formato guarda la resolución, centímetros."""
    texto = f"{ancho}x{alto} px"
    if formato in FORMATOS_SIN_DPI or not dpi:
        return texto + (", sin DPI en WebP" if formato in FORMATOS_SIN_DPI else "")
    return f"{texto}, {ancho / dpi * 2.54:.2f} x {alto / dpi * 2.54:.2f} cm a {dpi:.0f} DPI"


class ExportacionCancelada(Exception):
    """Se pidió cancelar antes de reemplazar el archivo de destino; el destino no cambió."""


def ruta_definitiva(ruta: str | Path, formato: str) -> Path:
    """La ruta que de verdad se escribe para ese formato.

    Si la extensión ya es del formato (`.jpeg` vale para jpg) se respeta. Una extensión de imagen
    de otro formato se reemplaza; cualquier otra (`diseño.v2`) se conserva y se agrega la del
    formato, para no pisar otro archivo con un nombre que la persona no eligió.
    """
    ruta = Path(ruta)
    extensiones = EXTENSIONES[formato]
    sufijo = ruta.suffix.lower()
    if sufijo in extensiones:
        return ruta
    if sufijo in _EXTENSIONES_CONOCIDAS:
        return ruta.with_suffix(extensiones[0])
    return ruta.with_name(ruta.name + extensiones[0])


def guardar_atomico(
    destino: str | Path, escribir: Callable[[Path], None], cancelado: Callable[[], bool] | None = None
) -> Path:
    """Escribe con `escribir(temporal)` en la misma carpeta y luego reemplaza el destino.

    Un fallo a mitad de camino (disco lleno, memoria, cierre) nunca deja el destino a medias: o
    queda el archivo anterior intacto o el nuevo completo. El temporal se borra si algo falla.
    `cancelado` se consulta justo antes de reemplazar; si devuelve True, el destino no cambia y
    se lanza ExportacionCancelada.
    """
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(f".{destino.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        escribir(temporal)
        if cancelado is not None and cancelado():
            raise ExportacionCancelada(destino.name)
        os.replace(temporal, destino)
    except BaseException:
        temporal.unlink(missing_ok=True)
        raise
    return destino


LADO_MAXIMO = {"webp": ("WebP", 16383), "jpg": ("JPG", 65500)}
"""Límite de px por lado de cada formato; PNG no tiene uno que importe."""


class LimiteDeFormato(OSError):
    """La imagen no cabe en ese formato. Es un OSError para avisarse como los demás fallos al guardar."""


def _exigir_que_quepa(imagen: np.ndarray, formato: str) -> None:
    alto, ancho = imagen.shape[:2]
    nombre, limite = LADO_MAXIMO.get(formato, ("", max(ancho, alto)))
    if max(ancho, alto) > limite:
        raise LimiteDeFormato(
            f"{nombre} admite hasta {limite} px por lado y la imagen mide {ancho}x{alto}. Usa PNG"
        )


def save(
    imagen: np.ndarray,
    path: str | Path,
    ajustes: ExportSettings,
    icc_profile: bytes | None = None,
    cancelado: Callable[[], bool] | None = None,
) -> Path:
    destino = ruta_definitiva(path, ajustes.formato)
    _exigir_que_quepa(imagen, ajustes.formato)
    opciones: dict = {}
    if ajustes.dpi:
        opciones["dpi"] = (ajustes.dpi, ajustes.dpi)
    if icc_profile:
        opciones["icc_profile"] = icc_profile
    if ajustes.formato == "webp":
        opciones["lossless"] = True
    if ajustes.formato == "jpg":
        opciones.update(quality=95, subsampling=0)
    pil = Image.fromarray(imagen)
    return guardar_atomico(
        destino, lambda temporal: pil.save(temporal, FORMATOS_SALIDA[ajustes.formato], **opciones), cancelado
    )


def _recortar(rgb: np.ndarray, alpha: np.ndarray, margen: int):
    caja = content_bbox(alpha)
    if caja is None:
        return rgb, alpha
    alto, ancho = alpha.shape
    x0, y0, x1, y1 = caja
    x0, y0 = max(0, x0 - margen), max(0, y0 - margen)
    x1, y1 = min(ancho, x1 + margen), min(alto, y1 + margen)
    return rgb[y0:y1, x0:x1], alpha[y0:y1, x0:x1]
