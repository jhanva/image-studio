"""Sesión de la herramienta Editar: documento, operaciones aplicadas e historial (spec-editar 3.5).

Cada operación aplicada guarda la imagen resultante como un paso. Deshacer y rehacer recorren los
pasos; aplicar uno nuevo descarta los que se podían rehacer. El historial guarda hasta `max_pasos`
pasos o `max_bytes` bytes; los más viejos se descartan.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from image_studio.core.edit.crop import crop, crop_matrix
from image_studio.core.edit.hue_saturation import hue_saturation
from image_studio.core.edit.resize import resize, scale_matrix
from image_studio.core.edit.settings import CropSettings, HueSaturationSettings, ResizeSettings
from image_studio.core.export import FORMATOS_SALIDA, ExportSettings, compose, save
from image_studio.core.image_io import ImageDoc
from image_studio.core.revision_dtf import Tablero, quitar_tablero

DPI_POR_DEFECTO = 300.0
MAX_PASOS = 21  # Abrir más 20 pasos
MAX_BYTES = 1_500_000_000


@dataclass(frozen=True)
class Paso:
    nombre: str
    rgb: np.ndarray
    alpha: np.ndarray | None
    dpi: float
    matriz: np.ndarray | None = None
    """Afín 3x3 de índices de píxel de este paso a los del anterior; None si no mueve píxeles."""

    @property
    def bytes(self) -> int:
        return self.rgb.nbytes + (0 if self.alpha is None else self.alpha.nbytes)


class EditDocSession:
    def __init__(self, doc: ImageDoc, max_pasos: int = MAX_PASOS, max_bytes: int = MAX_BYTES):
        self.doc = doc
        self.max_pasos = max_pasos
        self.max_bytes = max_bytes
        self.descartados = 0
        self.ultimo_conteo_dtf: int | None = None
        dpi = float(doc.dpi[0]) if doc.dpi else DPI_POR_DEFECTO
        alpha = None if doc.alpha is None else doc.alpha.astype(np.float32)
        self.pasos: list[Paso] = [Paso("Abrir", doc.rgb.copy(), alpha, dpi)]
        self.indice = 0

    # --- estado actual ---

    @property
    def actual(self) -> Paso:
        return self.pasos[self.indice]

    @property
    def rgb(self) -> np.ndarray:
        return self.actual.rgb

    @property
    def alpha(self) -> np.ndarray | None:
        return self.actual.alpha

    @property
    def dpi(self) -> float:
        return self.actual.dpi

    @property
    def forma(self) -> tuple[int, int]:
        return self.rgb.shape[:2]

    # --- operaciones ---

    def recortar(self, ajustes: CropSettings) -> None:
        rgb, alpha = crop(self.rgb, self.alpha, ajustes)
        dpi = ajustes.medida[3] if ajustes.medida is not None else self.dpi
        self._agregar(Paso("Recortar", rgb, alpha, dpi, crop_matrix(ajustes)))

    def tono_saturacion(self, ajustes: HueSaturationSettings) -> None:
        self._agregar(Paso("Tono y saturación", hue_saturation(self.rgb, ajustes), self.alpha, self.dpi))

    def tamano(self, ajustes: ResizeSettings) -> None:
        matriz = None
        if ajustes.remuestrear:
            alto, ancho = self.forma
            rgb, alpha = resize(self.rgb, self.alpha, ajustes.ancho_px, ajustes.alto_px, ajustes.metodo)
            matriz = scale_matrix((ancho, alto), (ajustes.ancho_px, ajustes.alto_px))
        else:
            rgb, alpha = self.rgb, self.alpha  # solo cambia la resolución
        self._agregar(Paso("Tamaño de imagen", rgb, alpha, float(ajustes.dpi), matriz))

    def quitar_fondo(self, rgb: np.ndarray, alpha: np.ndarray) -> None:
        """Agrega el resultado del modo Quitar fondo (spec-editar 8.3) con la resolución actual."""
        if rgb.shape[:2] != self.forma or alpha.shape != self.forma:
            raise ValueError("El resultado de quitar fondo no tiene el tamaño de la imagen actual")
        self._agregar(Paso("Quitar fondo", rgb, alpha.astype(np.float32, copy=False), self.dpi))

    def quitar_tablero(self, tablero: Tablero) -> None:
        """Vuelve transparente el tablero dibujado en la imagen (spec 12.3)."""
        alpha = quitar_tablero(self.rgb, self.alpha, tablero)
        self._agregar(Paso("Quitar tablero", self.rgb, alpha, self.dpi))

    def vista_previa_tono(
        self, ajustes: HueSaturationSettings, rect: tuple[int, int, int, int] | None = None
    ) -> np.ndarray:
        """Tono y saturación sobre la imagen actual o un rectángulo (x0, y0, x1, y1), sin aplicar."""
        if rect is None:
            return hue_saturation(self.rgb, ajustes)
        x0, y0, x1, y1 = rect
        return hue_saturation(self.rgb[y0:y1, x0:x1], ajustes)

    # --- historial ---

    def _agregar(self, paso: Paso) -> None:
        del self.pasos[self.indice + 1 :]
        self.pasos.append(paso)
        while len(self.pasos) > self.max_pasos or (
            len(self.pasos) > 1 and sum(p.bytes for p in self.pasos) > self.max_bytes
        ):
            self.pasos.pop(0)
            self.descartados += 1
        self.indice = len(self.pasos) - 1

    @property
    def puede_deshacer(self) -> bool:
        return self.indice > 0

    @property
    def puede_rehacer(self) -> bool:
        return self.indice < len(self.pasos) - 1

    def deshacer(self) -> None:
        if self.puede_deshacer:
            self.indice -= 1

    def rehacer(self) -> None:
        if self.puede_rehacer:
            self.indice += 1

    def ir_a(self, indice: int) -> None:
        if 0 <= indice < len(self.pasos):
            self.indice = indice

    def transformacion(self, desde: Paso, hasta: Paso) -> np.ndarray | None:
        """Afín 3x3 de índices de píxel de `hasta` a los de `desde` (espacio de trabajo, spec 10.5).

        Recorre el historial hacia adelante o hacia atrás. None si alguno de los dos pasos ya no
        está en el historial (se descartó al aplicar otra rama o por memoria).
        """
        try:
            i_desde = next(i for i, p in enumerate(self.pasos) if p is desde)
            i_hasta = next(i for i, p in enumerate(self.pasos) if p is hasta)
        except StopIteration:
            return None
        matriz = np.eye(3)
        for paso in self.pasos[min(i_desde, i_hasta) + 1 : max(i_desde, i_hasta) + 1]:
            if paso.matriz is not None:
                matriz = matriz @ paso.matriz
        # matriz lleva del paso más nuevo al más viejo; hacia atrás se invierte.
        return matriz if i_hasta >= i_desde else np.linalg.inv(matriz)

    # --- salida ---

    def documento(self) -> ImageDoc:
        """Copia de la imagen actual para abrirla en otra herramienta."""
        alpha = None if self.alpha is None else self.alpha.copy()
        return ImageDoc(self.doc.path, self.rgb.copy(), alpha, (self.dpi, self.dpi), self.doc.icc_profile)

    def exportar(self, ruta: str | Path, ajustes: ExportSettings | None = None) -> Path:
        """Sin ajustes: PNG, JPG o WebP según la extensión. Con ajustes (diálogo de exportación,
        spec-editar 8.4): fondo, margen y Preparar para DTF. La resolución es la del documento salvo
        que los ajustes pidan otra. `ultimo_conteo_dtf` queda con los semitransparentes binarizados
        por el paso DTF, o en None."""
        ruta = Path(ruta)
        if ajustes is None:
            formato = ruta.suffix.lower().lstrip(".").replace("jpeg", "jpg")
            if formato not in FORMATOS_SALIDA:
                formato = "png"
            ajustes = ExportSettings(formato=formato)
        if ajustes.dpi is None:
            ajustes = replace(ajustes, dpi=round(self.dpi))
        alpha = self.alpha if self.alpha is not None else np.ones(self.forma, np.float32)
        informe: dict = {}
        imagen = compose(self.rgb, alpha, ajustes, informe)
        self.ultimo_conteo_dtf = informe.get("semitransparentes")
        return save(imagen, ruta, ajustes, self.doc.icc_profile)
