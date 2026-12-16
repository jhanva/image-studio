"""Conversión de colores sueltos entre el perfil del documento y sRGB."""

from __future__ import annotations

import io
from functools import lru_cache

import numpy as np
from PIL import Image, ImageCms

_SRGB = ImageCms.createProfile("sRGB")


@lru_cache(maxsize=8)
def _transformacion(icc: bytes):
    """Transformación del perfil RGB `icc` a sRGB, o None si el perfil no sirve para eso."""
    try:
        origen = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        if origen.profile.xcolor_space.strip() != "RGB":
            return None
        return ImageCms.buildTransform(origen, ImageCms.ImageCmsProfile(_SRGB), "RGB", "RGB")
    except (OSError, ImageCms.PyCMSError):
        return None


def a_srgb(colores: np.ndarray, icc: bytes | None) -> np.ndarray:
    """Colores RGB uint8 (N x 3) del perfil `icc` llevados a sRGB.

    Sin perfil, con uno ilegible o que no es RGB, los colores se devuelven tal cual: es lo que
    ya se supone al no tener perfil.
    """
    colores = np.asarray(colores, np.uint8).reshape(-1, 3)
    if not icc or len(colores) == 0:
        return colores.copy()
    transformacion = _transformacion(bytes(icc))
    if transformacion is None:
        return colores.copy()
    imagen = Image.fromarray(colores.reshape(1, -1, 3), "RGB")
    return np.asarray(ImageCms.applyTransform(imagen, transformacion)).reshape(-1, 3).copy()
