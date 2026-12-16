"""Carga de imágenes normalizadas a RGB de 8 bits."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pillow_heif
from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

from image_studio.core.memoria import MemoriaInsuficiente, exigir

pillow_heif.register_heif_opener()

# Sin techo de tamaño: el límite de Pillow (178 MP) protege a servidores de archivos hostiles, no
# a una app de escritorio que abre lo que elige la persona. Si no hay memoria, se avisa.
Image.MAX_IMAGE_PIXELS = None

_SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))

FORMATOS_ENTRADA = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif"}
)
_MODOS_16_BITS = ("I;16", "I;16B", "I;16L", "I")
FILTRO_IMAGENES = "Imágenes (" + " ".join(f"*{e}" for e in sorted(FORMATOS_ENTRADA)) + ")"
"""Filtro de los diálogos de abrir: los formatos que load_image acepta."""


class ImageLoadError(Exception):
    """La imagen no se pudo leer o su formato no está soportado."""


@dataclass
class ImageDoc:
    path: Path
    rgb: np.ndarray
    """HxWx3 uint8."""
    alpha: np.ndarray | None
    """HxW float32 en [0, 1] si el archivo traía transparencia."""
    dpi: tuple[float, float] | None
    icc_profile: bytes | None

    @property
    def size(self) -> tuple[int, int]:
        alto, ancho = self.rgb.shape[:2]
        return ancho, alto


def bytes_para_cargar(ancho: int, alto: int, modo: str) -> int:
    """Memoria que usa cargar una imagen de ese tamaño y modo de Pillow, temporales incluidos.

    Decodificar ocupa una copia en el modo del archivo, girarla según el EXIF otra, y el
    documento queda en RGB de 8 bits más el alfa en float32 si lo hay.
    """
    try:
        bandas = Image.getmodebands(modo)
    except (KeyError, ValueError):
        bandas = 4
    if modo in _MODOS_16_BITS:
        por_pixel = 4 + 4 + 8 + 3  # decodificada, girada, float64 de la conversión y RGB
    else:
        alfa = 4 if modo in ("RGBA", "LA", "PA", "P") else 0
        por_pixel = 3 * bandas + 3 + alfa
    return ancho * alto * por_pixel


def load_image(path: str | Path, extra_por_pixel: int = 0) -> ImageDoc:
    """Carga la imagen. `extra_por_pixel` son los bytes por píxel que el llamador necesitará
    además (por ejemplo, los buffers de la vista): si el total no cabe en la memoria libre, se
    avisa antes de decodificar."""
    path = Path(path)
    if path.suffix.lower() not in FORMATOS_ENTRADA:
        raise ImageLoadError(f"Formato no soportado: {path.suffix or '(sin extensión)'}")
    try:
        with Image.open(path) as imagen:
            ancho, alto = imagen.size
            exigir(
                bytes_para_cargar(ancho, alto, imagen.mode) + ancho * alto * extra_por_pixel,
                f"abrir {path.name} ({ancho}x{alto})",
            )
            imagen.load()
            info = dict(imagen.info)
            orientada = ImageOps.exif_transpose(imagen)
            orientada, perfil = _a_perfil_rgb(orientada, info.get("icc_profile"))
            rgb, alpha = _a_rgb8(orientada)
    except MemoriaInsuficiente as exc:
        raise ImageLoadError(str(exc)) from exc
    except MemoryError as exc:
        raise ImageLoadError(f"No hay memoria suficiente para abrir {path.name}") from exc
    except (OSError, UnidentifiedImageError, ValueError) as exc:
        raise ImageLoadError(f"No se pudo leer {path.name}: {exc}") from exc
    return ImageDoc(
        path=path,
        rgb=rgb,
        alpha=alpha,
        dpi=_dpi(info.get("dpi")),
        icc_profile=perfil,
    )


def _a_perfil_rgb(imagen: Image.Image, icc: bytes | None) -> tuple[Image.Image, bytes | None]:
    """Si el perfil incrustado no es RGB (CMYK, gris), convierte los píxeles a sRGB con él.

    El documento siempre es RGB y el perfil viaja hasta el archivo exportado: un perfil CMYK
    pegado a píxeles RGB hace que los visores muestren colores equivocados. Tras convertir, el
    documento queda sin perfil, que equivale a sRGB. Un perfil RGB (sRGB, Adobe RGB) se conserva.
    """
    if not icc:
        return imagen, None
    try:
        origen = ImageCms.ImageCmsProfile(io.BytesIO(icc))
    except (OSError, ImageCms.PyCMSError):
        return imagen, None  # perfil ilegible: mejor ninguno que uno corrupto en la salida
    if origen.profile.xcolor_space.strip() == "RGB":
        return imagen, icc
    if imagen.mode not in ("CMYK", "L", "RGB"):
        return imagen, None  # 16 bits o con alfa: conversión directa, sin el perfil ajeno
    try:
        convertida = ImageCms.profileToProfile(imagen, origen, _SRGB, outputMode="RGB")
    except (OSError, ImageCms.PyCMSError):
        return imagen, None
    return convertida, None


def _a_rgb8(imagen: Image.Image) -> tuple[np.ndarray, np.ndarray | None]:
    if imagen.mode in _MODOS_16_BITS:
        valores = np.array(imagen, dtype=np.float64)
        gris = np.clip(valores / 257.0 + 0.5, 0, 255).astype(np.uint8)
        return np.repeat(gris[..., None], 3, axis=2), None
    tiene_alfa = imagen.mode in ("RGBA", "LA", "PA") or (
        imagen.mode == "P" and "transparency" in imagen.info
    )
    if tiene_alfa:
        rgba = np.array(imagen.convert("RGBA"))
        return np.ascontiguousarray(rgba[..., :3]), rgba[..., 3].astype(np.float32) / 255.0
    return np.array(imagen.convert("RGB")), None


def _dpi(valor) -> tuple[float, float] | None:
    if not valor:
        return None
    return float(valor[0]), float(valor[1])


def tamano_imagen(path: str | Path) -> tuple[int, int] | None:
    """(ancho, alto) leyendo solo la cabecera, o None si el archivo no se puede leer."""
    try:
        with Image.open(path) as imagen:
            return imagen.size
    except (OSError, UnidentifiedImageError, ValueError):
        return None


def load_thumbnail(path: str | Path, lado: int) -> np.ndarray:
    """Miniatura RGBA uint8 que cabe en un cuadrado de `lado` px, para la lista de recientes.

    Lanza ImageLoadError si el archivo no se puede leer.
    """
    path = Path(path)
    try:
        with Image.open(path) as imagen:
            imagen.draft("RGB", (lado, lado))  # JPG: decodifica reducido, mucho más rápido
            orientada = ImageOps.exif_transpose(imagen)
            orientada.thumbnail((lado, lado))
            return np.array(orientada.convert("RGBA"))
    except (OSError, UnidentifiedImageError, ValueError) as exc:
        raise ImageLoadError(f"No se pudo leer {path.name}: {exc}") from exc
