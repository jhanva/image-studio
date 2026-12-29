"""Carga de imágenes normalizadas a RGB de 8 bits."""

from __future__ import annotations

import io
import struct
from dataclasses import dataclass
from pathlib import Path

import cv2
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
_MODO_FLOTANTE = "F"
# Lo que lanzan Pillow y sus decodificadores con un archivo dañado, además de OSError.
_ERRORES_DE_LECTURA = (OSError, ValueError, SyntaxError, EOFError, RuntimeError, LookupError, TypeError, struct.error)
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


def _error_de_lectura(path: Path, exc: Exception) -> ImageLoadError:
    """El motivo en español; el detalle de Pillow llega en inglés y queda en la causa."""
    if isinstance(exc, UnidentifiedImageError):
        motivo = "no es una imagen o el archivo está dañado"
    elif isinstance(exc, FileNotFoundError):
        motivo = "el archivo ya no existe"
    elif isinstance(exc, PermissionError):
        motivo = "no hay permiso para leerlo"
    elif isinstance(exc, OSError) and exc.errno is not None:
        motivo = str(exc.strerror or exc)
    else:
        motivo = "el archivo está dañado o incompleto"
    return ImageLoadError(f"No se pudo leer {path.name}: {motivo}")


def bytes_para_cargar(ancho: int, alto: int, modo: str, color_transparente: bool = False) -> int:
    """Memoria que usa cargar una imagen de ese tamaño y modo de Pillow, temporales incluidos.

    Decodificar ocupa una copia en el modo del archivo, girarla según el EXIF otra, y el
    documento queda en RGB de 8 bits más el alfa en float32 si lo hay (`color_transparente`: el
    archivo lo trae como un color y no como un canal).
    """
    try:
        bandas = Image.getmodebands(modo)
    except (KeyError, ValueError):
        bandas = 4
    if modo in _MODOS_16_BITS or modo == _MODO_FLOTANTE:
        por_pixel = 4 + 4 + 8 + 3  # decodificada, girada, temporales de la conversión y RGB
    else:
        alfa = 4 if modo in ("RGBA", "LA", "PA", "P") else 0
        por_pixel = 3 * bandas + 3 + alfa
    if color_transparente and modo != "P":
        por_pixel += 4 + 1  # el alfa y la máscara de donde sale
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
            clave = _color_transparente(imagen)
            exigir(
                bytes_para_cargar(ancho, alto, imagen.mode, clave is not None) + ancho * alto * extra_por_pixel,
                f"abrir {path.name} ({ancho}x{alto})",
            )
            imagen.load()
            info = dict(imagen.info)
            orientada = ImageOps.exif_transpose(imagen)
            # Antes de convertir el perfil, que cambia los colores y ya no dejaría reconocerlo.
            transparente = None if clave is None else _alfa_de_color(orientada, clave)
            orientada, perfil = _a_perfil_rgb(orientada, info.get("icc_profile"))
            rgb, alpha = _a_rgb8(orientada)
            if alpha is None:
                alpha = transparente
    except MemoriaInsuficiente as exc:
        raise ImageLoadError(str(exc)) from exc
    except MemoryError as exc:
        raise ImageLoadError(f"No hay memoria suficiente para abrir {path.name}") from exc
    except _ERRORES_DE_LECTURA as exc:
        raise _error_de_lectura(path, exc) from exc
    return ImageDoc(
        path=path,
        rgb=rgb,
        alpha=alpha,
        dpi=_dpi(info.get("dpi")),
        icc_profile=perfil,
    )


def desde_pil(imagen: Image.Image) -> tuple[np.ndarray, np.ndarray | None, bytes | None]:
    """RGB uint8, alfa float32 (None si no hay) y perfil ICC RGB de una imagen ya abierta.

    Aplica el giro EXIF y las mismas conversiones que load_image, sin modificar la original.
    """
    if imagen.mode in ("RGBa", "La"):
        imagen = imagen.convert("RGBA" if imagen.mode == "RGBa" else "LA")
    clave = _color_transparente(imagen)
    imagen.load()
    info = dict(imagen.info)
    orientada = ImageOps.exif_transpose(imagen)
    transparente = None if clave is None else _alfa_de_color(orientada, clave)
    orientada, perfil = _a_perfil_rgb(orientada, info.get("icc_profile"))
    rgb, alpha = _a_rgb8(orientada)
    return rgb, transparente if alpha is None else alpha, perfil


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


def _color_transparente(imagen: Image.Image) -> tuple[int, ...] | None:
    """El color que un PNG sin canal alfa declara transparente (tRNS), en los valores con que
    Pillow entrega los píxeles; None si no hay. Se llama antes de decodificar.

    La paleta no pasa por aquí: Pillow ya resuelve su transparencia.
    """
    valor = imagen.info.get("transparency")
    if valor is None or imagen.mode not in ("1", "L", "RGB", *_MODOS_16_BITS):
        return None
    clave = tuple(valor) if isinstance(valor, (tuple, list)) else (int(valor),)
    argumentos = imagen.tile[0].args if getattr(imagen, "tile", None) else ""
    crudo = argumentos if isinstance(argumentos, str) else str(argumentos[0]) if argumentos else ""
    if crudo == "RGB;16B":
        # Pillow reduce el color de 16 bits al byte alto: dos tonos que solo difieren en el bajo no
        # se distinguen.
        return tuple(v >> 8 for v in clave)
    # Los grises de 2 y 4 bits llegan ampliados a 0-255, pero el color transparente no.
    factor = {"L;2": 85, "L;4": 17}.get(crudo, 1)
    return tuple(v * factor for v in clave)


def _alfa_de_color(imagen: Image.Image, clave: tuple[int, ...]) -> np.ndarray | None:
    """Alfa float32 con 0 donde la imagen tiene ese color; None si no aparece."""
    datos = np.array(imagen.convert("L") if imagen.mode == "1" else imagen)
    if datos.ndim == 3:
        iguales = cv2.inRange(datos, clave, clave) > 0
    else:
        iguales = datos == clave[0]
    return np.where(iguales, np.float32(0.0), np.float32(1.0)) if iguales.any() else None


def _flotante_a_8_bits(valores: np.ndarray) -> np.ndarray:
    """Gris uint8 de una imagen de punto flotante.

    El archivo no dice qué valor es el blanco. Los usos habituales son 1, 255 y 65535: se toma el
    primero que alcance para el valor más alto, con margen porque un remuestreo puede pasarse un
    poco. Más allá, el blanco es el valor más alto. NaN (píxel sin dato) queda en negro.
    """
    finitos = valores[np.isfinite(valores)]
    tope = float(finitos.max()) if finitos.size else 0.0
    blanco = next((b for b in (1.0, 255.0, 65535.0) if tope <= 2 * b), tope)
    gris = np.nan_to_num(valores, nan=0.0, posinf=blanco, neginf=0.0)
    np.clip(gris, 0.0, blanco, out=gris)
    gris *= 255.0 / blanco
    gris += 0.5
    return gris.astype(np.uint8)


def _a_rgb8(imagen: Image.Image) -> tuple[np.ndarray, np.ndarray | None]:
    if imagen.mode in _MODOS_16_BITS:
        valores = np.array(imagen, dtype=np.float64)
        gris = np.clip(valores / 257.0 + 0.5, 0, 255).astype(np.uint8)
        return np.repeat(gris[..., None], 3, axis=2), None
    if imagen.mode == _MODO_FLOTANTE:
        return np.repeat(_flotante_a_8_bits(np.array(imagen, np.float32))[..., None], 3, axis=2), None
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
    except _ERRORES_DE_LECTURA:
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
            if orientada.mode in _MODOS_16_BITS or orientada.mode == _MODO_FLOTANTE:
                orientada = Image.fromarray(_a_rgb8(orientada)[0])  # Pillow los cortaría en 255
            return np.array(orientada.convert("RGBA"))
    except MemoryError as exc:
        raise ImageLoadError(f"No hay memoria suficiente para abrir {path.name}") from exc
    except _ERRORES_DE_LECTURA as exc:
        raise _error_de_lectura(path, exc) from exc
