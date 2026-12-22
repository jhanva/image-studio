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
from image_studio.core.edit.paralelo import por_franjas
from image_studio.core.edit.resize import resize, scale_matrix
from image_studio.core.edit.settings import CropSettings, HueSaturationSettings, ResizeSettings
from image_studio.core.export import FORMATOS_SALIDA, ExportSettings, compose, save
from image_studio.core.image_io import ImageDoc
from image_studio.core.revision_dtf import Tablero, quitar_tablero

DPI_POR_DEFECTO = 300.0
MAX_PASOS = 21  # Abrir más 20 pasos
MAX_BYTES = 1_500_000_000


_MAX_16 = 65535


@dataclass(eq=False)
class Paso:
    """Un estado del documento. Se compara por identidad: las marcas y lo exportado apuntan a pasos.

    El alfa del paso actual es float32. El de los demás se guarda en 16 bits (la mitad de memoria;
    error máximo 1/131070, muy por debajo de lo que distingue un PNG de 8 bits) y se expande al
    volver a ser el actual.
    """

    nombre: str
    rgb: np.ndarray
    _alpha: np.ndarray | None
    dpi: float
    matriz: np.ndarray | None = None
    """Afín 3x3 de índices de píxel de este paso a los del anterior; None si no mueve píxeles."""

    @property
    def alpha(self) -> np.ndarray | None:
        if self._alpha is None or self._alpha.dtype == np.float32:
            return self._alpha
        return _expandir(self._alpha)

    @property
    def comprimido(self) -> bool:
        return self._alpha is not None and self._alpha.dtype == np.uint16

    @property
    def bytes(self) -> int:
        return self.rgb.nbytes + (0 if self._alpha is None else self._alpha.nbytes)


def _comprimir(alpha: np.ndarray) -> np.ndarray:
    salida = np.empty(alpha.shape, np.uint16)

    def franja(y0: int, y1: int) -> None:
        salida[y0:y1] = np.rint(np.clip(alpha[y0:y1], 0.0, 1.0) * _MAX_16)

    por_franjas(*alpha.shape, franja)
    return salida


def _expandir(alpha16: np.ndarray) -> np.ndarray:
    salida = np.empty(alpha16.shape, np.float32)

    def franja(y0: int, y1: int) -> None:
        salida[y0:y1] = alpha16[y0:y1]
        salida[y0:y1] *= np.float32(1.0 / _MAX_16)

    por_franjas(*alpha16.shape, franja)
    return salida


class EditDocSession:
    def __init__(self, doc: ImageDoc, max_pasos: int = MAX_PASOS, max_bytes: int = MAX_BYTES):
        self.doc = doc
        self.max_pasos = max_pasos
        self.max_bytes = max_bytes
        self.descartados = 0
        self.ultimo_conteo_dtf: int | None = None
        # (ancho, alto, dpi, formato) de lo último exportado: el tamaño real, con recorte y margen.
        self.ultima_exportacion: tuple[int, int, int, str] | None = None
        dpi = float(doc.dpi[0]) if doc.dpi else DPI_POR_DEFECTO
        # Sin copias: el documento recién abierto es solo de esta sesión y ningún paso se modifica
        # en el lugar (cada operación crea arreglos nuevos). Con 48 MP, copiar costaba 137 MB.
        alpha = None if doc.alpha is None else doc.alpha.astype(np.float32, copy=False)
        self.pasos: list[Paso] = [Paso("Abrir", doc.rgb, alpha, dpi)]
        self.indice = 0
        # Del documento solo se usan la ruta y el perfil: sin su alfa, comprimir el del paso Abrir
        # libera la memoria de verdad.
        self.doc = replace(doc, alpha=None)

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
    #
    # Cada una tiene dos partes: paso_*() calcula el resultado sin tocar la sesión (sirve en otro
    # hilo mientras nadie cambie el paso actual) y agregar() lo suma al historial.

    def recortar(self, ajustes: CropSettings) -> None:
        self.agregar(self.paso_recortar(ajustes))

    def tono_saturacion(self, ajustes: HueSaturationSettings) -> None:
        self.agregar(self.paso_tono(ajustes))

    def tamano(self, ajustes: ResizeSettings) -> None:
        self.agregar(self.paso_tamano(ajustes))

    def quitar_fondo(self, rgb: np.ndarray, alpha: np.ndarray) -> None:
        self.agregar(self.paso_quitar_fondo(rgb, alpha))

    def paso_recortar(self, ajustes: CropSettings) -> Paso:
        rgb, alpha = crop(self.rgb, self.alpha, ajustes)
        dpi = ajustes.medida[3] if ajustes.medida is not None else self.dpi
        return Paso("Recortar", rgb, alpha, dpi, crop_matrix(ajustes))

    def paso_tono(self, ajustes: HueSaturationSettings) -> Paso:
        return Paso("Tono y saturación", hue_saturation(self.rgb, ajustes), self.alpha, self.dpi)

    def paso_tamano(self, ajustes: ResizeSettings) -> Paso:
        matriz = None
        if ajustes.remuestrear:
            alto, ancho = self.forma
            rgb, alpha = resize(self.rgb, self.alpha, ajustes.ancho_px, ajustes.alto_px, ajustes.metodo)
            matriz = scale_matrix((ancho, alto), (ajustes.ancho_px, ajustes.alto_px))
        else:
            rgb, alpha = self.rgb, self.alpha  # solo cambia la resolución
        return Paso("Tamaño de imagen", rgb, alpha, float(ajustes.dpi), matriz)

    def paso_quitar_fondo(self, rgb: np.ndarray, alpha: np.ndarray) -> Paso:
        """El resultado del modo Quitar fondo (spec-editar 8.3) con la resolución actual."""
        if rgb.shape[:2] != self.forma or alpha.shape != self.forma:
            raise ValueError("El resultado de quitar fondo no tiene el tamaño de la imagen actual")
        return Paso("Quitar fondo", rgb, alpha.astype(np.float32, copy=False), self.dpi)

    def quitar_tablero(self, tablero: Tablero) -> None:
        """Vuelve transparente el tablero dibujado en la imagen (spec 12.3)."""
        alpha = quitar_tablero(self.rgb, self.alpha, tablero)
        self.agregar(Paso("Quitar tablero", self.rgb, alpha, self.dpi))

    def vista_previa_tono(
        self, ajustes: HueSaturationSettings, rect: tuple[int, int, int, int] | None = None
    ) -> np.ndarray:
        """Tono y saturación sobre la imagen actual o un rectángulo (x0, y0, x1, y1), sin aplicar."""
        if rect is None:
            return hue_saturation(self.rgb, ajustes)
        x0, y0, x1, y1 = rect
        return hue_saturation(self.rgb[y0:y1, x0:x1], ajustes)

    # --- historial ---

    def agregar(self, paso: Paso) -> None:
        """Suma un paso calculado sobre el actual; descarta los que se podían rehacer."""
        del self.pasos[self.indice + 1 :]
        self.pasos.append(paso)
        self._activar(len(self.pasos) - 1)
        while len(self.pasos) > self.max_pasos or (len(self.pasos) > 1 and self.bytes_usados > self.max_bytes):
            self.pasos.pop(0)
            self.descartados += 1
        self.indice = len(self.pasos) - 1

    @property
    def bytes_usados(self) -> int:
        """Memoria del historial; un arreglo compartido entre pasos cuenta una sola vez."""
        vistos: dict[int, int] = {}
        for paso in self.pasos:
            for arreglo in (paso.rgb, paso._alpha):
                if arreglo is not None:
                    vistos[id(arreglo)] = arreglo.nbytes
        return sum(vistos.values())

    def _activar(self, indice: int) -> None:
        """Pasa a `indice`: su alfa vuelve a float32 y el de los demás queda en 16 bits.

        Los pasos que comparten un mismo alfa (Tono y saturación no lo cambia) comparten también
        el comprimido, y el que comparte el alfa del paso actual no se comprime: tenerlo dos veces
        costaría más que no comprimirlo.
        """
        self.indice = indice
        actual = self.pasos[indice]
        if actual.comprimido:
            actual._alpha = _expandir(actual._alpha)
        comprimidos: dict[int, np.ndarray] = {}
        for paso in self.pasos:
            alfa = paso._alpha
            if paso is actual or alfa is None or alfa is actual._alpha or alfa.dtype != np.float32:
                continue
            if id(alfa) not in comprimidos:
                comprimidos[id(alfa)] = _comprimir(alfa)
            paso._alpha = comprimidos[id(alfa)]

    @property
    def puede_deshacer(self) -> bool:
        return self.indice > 0

    @property
    def puede_rehacer(self) -> bool:
        return self.indice < len(self.pasos) - 1

    def deshacer(self) -> None:
        if self.puede_deshacer:
            self._activar(self.indice - 1)

    def rehacer(self) -> None:
        if self.puede_rehacer:
            self._activar(self.indice + 1)

    def ir_a(self, indice: int) -> None:
        if 0 <= indice < len(self.pasos) and indice != self.indice:
            self._activar(indice)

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

    def documento_compartido(self) -> ImageDoc:
        """La imagen actual sin copiar, para quien solo la lee (el modo Quitar fondo copia el alfa
        que pinta). Con 48 MP evita unos 320 MB frente a documento()."""
        return ImageDoc(self.doc.path, self.rgb, self.alpha, (self.dpi, self.dpi), self.doc.icc_profile)

    def documento(self) -> ImageDoc:
        """Copia de la imagen actual para abrirla en otra herramienta."""
        alpha = None if self.alpha is None else self.alpha.copy()
        return ImageDoc(self.doc.path, self.rgb.copy(), alpha, (self.dpi, self.dpi), self.doc.icc_profile)

    def ajustes_para(self, ruta: str | Path, ajustes: ExportSettings | None = None) -> ExportSettings:
        """Los ajustes con que se exporta a `ruta`: sin ajustes, el formato sale de la extensión
        (PNG si no es una conocida); sin DPI, el del documento."""
        if ajustes is None:
            formato = Path(ruta).suffix.lower().lstrip(".").replace("jpeg", "jpg")
            if formato not in FORMATOS_SALIDA:
                formato = "png"
            ajustes = ExportSettings(formato=formato)
        if ajustes.dpi is None:
            ajustes = replace(ajustes, dpi=round(self.dpi))
        return ajustes

    def exportar(self, ruta: str | Path, ajustes: ExportSettings | None = None) -> Path:
        """Sin ajustes: PNG, JPG o WebP según la extensión. Con ajustes (diálogo de exportación,
        spec-editar 8.4): fondo, margen y Preparar para DTF. La resolución es la del documento salvo
        que los ajustes pidan otra. `ultimo_conteo_dtf` queda con los semitransparentes binarizados
        por el paso DTF, o en None."""
        ajustes = self.ajustes_para(ruta, ajustes)
        alpha = self.alpha if self.alpha is not None else np.ones(self.forma, np.float32)
        informe: dict = {}
        imagen = compose(self.rgb, alpha, ajustes, informe)
        self.ultimo_conteo_dtf = informe.get("semitransparentes")
        destino = save(imagen, ruta, ajustes, self.doc.icc_profile)
        self.ultima_exportacion = (imagen.shape[1], imagen.shape[0], ajustes.dpi, ajustes.formato)
        return destino
