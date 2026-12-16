"""Sesión de la herramienta de semitonos: imagen de impresión, borradores y caché por etapas.

El cálculo corre en otro hilo. Cada caché guarda la clave de lo que la produjo; un resultado solo se
guarda si su generación sigue siendo la actual, así que un cálculo viejo nunca contamina la caché.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import cv2
import numpy as np

from image_studio.core.brush import Rect, brush_profile, footprint_rect, huella_en, stroke_points, union
from image_studio.core.export import ExportSettings, save
from image_studio.core.halftone.cleanup import CleanupResult, cleanup_mask
from image_studio.core.halftone.knockout import knockout_color
from image_studio.core.halftone.render import (
    BORRAR,
    PROTEGER,
    compose_output,
    coverage_map,
    ink_color,
    min_feature_px,
    restore_strength,
    visible_alpha,
    wear_noise,
)
from image_studio.core.halftone.screen import grano_estocastico, threshold_field
from image_studio.core.halftone.settings import DPI_IMPRESION, HalftoneSettings, Pattern
from image_studio.core.halftone.subject import mm_a_px, subject_marks
from image_studio.core.history import MaskHistory
from image_studio.core.image_io import ImageDoc
from image_studio.core.memoria import exigir
from image_studio.pipeline.etapas import SesionPorEtapas
from image_studio.pipeline.settings import PipelineSettings

ANCHO_MIN_PULGADAS = 1.0
ANCHO_INICIAL_MAX_PULGADAS = 30.0
"""Ancho con que se abre una imagen más grande. Es solo el valor inicial: no hay techo."""
ANCHO_MAX_CASILLA = 2000.0
"""Máximo de la casilla de ancho (50 m): Qt exige uno; en la práctica no limita."""
BYTES_POR_PIXEL_IMPRESION = 36
"""Memoria por píxel de impresión medida con la herramienta abierta: imagen y alfa remuestreados,
marcas, cachés de las etapas (limpieza, alfa visible, cobertura y umbral), los dos buffers de la
vista y los temporales del cálculo completo."""

_LIMPIEZA = ("quitar_fondo", "fondo_interior", "colores_borrar", "tolerancia", "encoger_px")
_COBERTURA = (
    "knockout", "color_elegido", "alcance", "peso", "descartar", "bordes_limpios_px",
    "brillo", "contraste", "tinta", "desgaste", "escala_desgaste_mm", "semilla",
)
# color_tinta, restaurar y punto y hueco mínimos no entran en ninguna clave: solo afectan a la
# salida (E5), que se recalcula siempre.
_TRAMA = ("lpi", "angulo", "ajustar_rejilla", "patron")

# Spec 12.2: el modelo de mayor calidad, solo la máscara (sin matting ni limpieza de color).
AJUSTES_SUJETO = PipelineSettings(modelo="birefnet", matting=False, limpieza_color=False)
MARGEN_SUJETO_MM = 5.0


def detectar_sujeto(motor, doc: ImageDoc) -> tuple[np.ndarray, str]:
    """Alfa del sujeto a resolución del documento y el modelo y dispositivo usados.

    `motor` es el RemoverCache compartido con Quitar fondo (o un doble con `run`).
    """
    resultado = motor.run(doc, AJUSTES_SUJETO)
    return resultado.alpha.astype(np.float32, copy=False), getattr(resultado, "dispositivo", "")


class ModoBorrador(str, Enum):
    BORRAR = "borrar"
    PROTEGER = "proteger"
    QUITAR = "quitar"


_VALOR = {ModoBorrador.BORRAR: BORRAR, ModoBorrador.PROTEGER: PROTEGER, ModoBorrador.QUITAR: 0}


@dataclass
class Borrador:
    modo: ModoBorrador = ModoBorrador.PROTEGER
    radio: float = 45.0
    """En píxeles de impresión."""


def _alfa_de(doc: ImageDoc) -> np.ndarray:
    """Alfa float32 del documento sin copiarlo si ya lo es; opaco si no tiene."""
    if doc.alpha is None:
        return np.ones(doc.rgb.shape[:2], np.float32)
    return doc.alpha.astype(np.float32, copy=False)


def forma_impresion(tamano_doc: tuple[int, int], pulgadas: float) -> tuple[float, tuple[int, int]]:
    """Pulgadas efectivas (con el mínimo) y forma (alto, ancho) de la imagen de impresión."""
    pulgadas = max(pulgadas, ANCHO_MIN_PULGADAS)
    ancho_src, alto_src = tamano_doc
    ancho = max(1, round(pulgadas * DPI_IMPRESION))
    alto = max(1, round(ancho * alto_src / ancho_src))
    return pulgadas, (alto, ancho)


def exigir_memoria_impresion(forma: tuple[int, int], forma_actual: tuple[int, int] | None = None) -> None:
    """Avisa antes de remuestrear si la imagen de impresión no cabe en la memoria libre.

    Solo cuenta lo que crece respecto de la imagen actual: achicarla siempre se puede.
    """
    actual = 0 if forma_actual is None else forma_actual[0] * forma_actual[1]
    crecimiento = forma[0] * forma[1] - actual
    if crecimiento > 0:
        alto, ancho = forma
        cm = ancho / DPI_IMPRESION * 2.54
        exigir(crecimiento * BYTES_POR_PIXEL_IMPRESION, f"un ancho de {cm:.1f} cm ({ancho}x{alto} px)")


@dataclass(frozen=True)
class ImagenImpresion:
    """La imagen remuestreada a la resolución de impresión, lista para instalar en la sesión."""

    pulgadas: float
    rgb: np.ndarray
    alpha: np.ndarray

    @property
    def forma(self) -> tuple[int, int]:
        return self.alpha.shape


def remuestrear(rgb: np.ndarray, alpha: np.ndarray, pulgadas: float) -> ImagenImpresion:
    """Función pura: no toca ninguna sesión, así que puede correr en otro hilo."""
    alto_src, ancho_src = alpha.shape
    pulgadas, (alto, ancho) = forma_impresion((ancho_src, alto_src), pulgadas)
    if (ancho, alto) == (ancho_src, alto_src):
        return ImagenImpresion(pulgadas, rgb, alpha)
    rgb_r = cv2.resize(rgb, (ancho, alto), interpolation=cv2.INTER_LANCZOS4)
    alfa = cv2.resize(alpha, (ancho, alto), interpolation=cv2.INTER_LANCZOS4)
    return ImagenImpresion(pulgadas, rgb_r, np.clip(alfa, 0.0, 1.0, out=alfa))


@dataclass(frozen=True)
class CambioImagen:
    """Todo lo que cambia al pasar a otra imagen, calculado sin tocar la sesión (spec 10.5)."""

    doc: ImageDoc
    alpha_origen: np.ndarray
    impresion: ImagenImpresion
    marcas: np.ndarray | None
    """Marcas llevadas a la imagen nueva; None si se conservan tal cual, con su historial."""
    conservadas: bool


def _doc_a_impresion(forma_impresion: tuple[int, int], forma_doc: tuple[int, int]) -> np.ndarray:
    """Afín 3x3 de índices de píxel del documento a los de la imagen de impresión remuestreada."""
    sx = forma_impresion[1] / forma_doc[1]
    sy = forma_impresion[0] / forma_doc[0]
    return np.array([[sx, 0.0, 0.5 * sx - 0.5], [0.0, sy, 0.5 * sy - 0.5], [0.0, 0.0, 1.0]])


def _clave(ajustes: HalftoneSettings, campos: tuple[str, ...]) -> tuple:
    return tuple(getattr(ajustes, c) for c in campos)


@dataclass(frozen=True)
class Sonda:
    rgb: tuple[int, int, int]
    cobertura: float
    tinta: bool
    visible: bool


class HalftoneSession(SesionPorEtapas):
    def __init__(self, doc: ImageDoc, ajustes: HalftoneSettings | None = None):
        super().__init__()
        self.doc = doc
        self.ajustes = ajustes or HalftoneSettings()
        self.borrador = Borrador()
        self.ultimo_fondo = None
        self._version_imagen = 0
        self._version_marcas = 0
        self._ultimo: tuple[float, float] | None = None
        self._huella: np.ndarray | None = None
        self._semitransparencias: tuple[np.ndarray, bool] | None = None
        # Spec 12.2: máscara de la IA a resolución del documento, válida mientras la imagen no cambie.
        self.sujeto_ia: np.ndarray | None = None
        self._alpha_origen = _alfa_de(doc)
        pulgadas = min(doc.size[0] / DPI_IMPRESION, ANCHO_INICIAL_MAX_PULGADAS)
        exigir_memoria_impresion(forma_impresion(doc.size, pulgadas)[1])
        impresion = remuestrear(doc.rgb, self._alpha_origen, pulgadas)
        self.rgb, self.alpha = impresion.rgb, impresion.alpha
        self.ancho_pulgadas = impresion.pulgadas
        self.marcas = np.zeros(self.alpha.shape, np.uint8)
        self.history = MaskHistory(self.marcas)

    @property
    def hay_semitransparencias(self) -> bool:
        """Algún píxel con alfa entre 0 y 1 en la imagen original (spec 11.2).

        Se mira el alfa original y no el remuestreado, que siempre suaviza los contornos.
        Se calcula una vez por imagen.
        """
        origen = self._alpha_origen
        if self._semitransparencias is None or self._semitransparencias[0] is not origen:
            self._semitransparencias = (origen, bool(((origen > 0) & (origen < 1)).any()))
        return self._semitransparencias[1]

    # --- tamaño de impresión ---

    @property
    def forma(self) -> tuple[int, int]:
        return self.alpha.shape

    @property
    def rect_completo(self) -> Rect:
        alto, ancho = self.forma
        return 0, 0, ancho, alto

    def preparar_ancho(self, pulgadas: float) -> ImagenImpresion | None:
        """La imagen de impresión para ese ancho, o None si la forma no cambia.

        No toca la sesión: el remuestreo, lo caro, puede correr en otro hilo mientras la vista
        sigue con la imagen actual. Lanza MemoriaInsuficiente si la imagen nueva no cabe.
        """
        pulgadas, forma = forma_impresion(self.doc.size, pulgadas)
        if forma == self.forma:
            return None
        exigir_memoria_impresion(forma, self.forma)
        return remuestrear(self.doc.rgb, self._alpha_origen, pulgadas)

    def aplicar_ancho(self, impresion: ImagenImpresion | None, pulgadas: float) -> None:
        """Instala lo que dio preparar_ancho. Las marcas se llevan por vecino más cercano y su
        historial se reinicia si la forma cambia."""
        if self.trazo_abierto:
            raise RuntimeError("Hay un trazo en curso")
        if impresion is not None and impresion.forma != self.forma:
            self._instalar_impresion(impresion)
            alto, ancho = impresion.forma
            self.marcas = cv2.resize(self.marcas, (ancho, alto), interpolation=cv2.INTER_NEAREST)
            self.history = MaskHistory(self.marcas)
        self.ancho_pulgadas = max(pulgadas, ANCHO_MIN_PULGADAS)

    def set_ancho(self, pulgadas: float) -> None:
        """Remuestrea a la resolución de impresión (sin máximo; el mínimo es ANCHO_MIN_PULGADAS)."""
        if self.trazo_abierto:
            raise RuntimeError("Hay un trazo en curso")
        self.aplicar_ancho(self.preparar_ancho(pulgadas), pulgadas)

    def _instalar_impresion(self, impresion: ImagenImpresion) -> None:
        self.rgb, self.alpha = impresion.rgb, impresion.alpha
        self.ancho_pulgadas = impresion.pulgadas
        self._version_imagen += 1
        self._version_marcas += 1
        self.contadores["imagen"] += 1
        self.nueva_generacion()

    def preparar_cambio(self, doc: ImageDoc, matriz: np.ndarray | None) -> CambioImagen:
        """Calcula el cambio a otra imagen sin tocar la sesión (puede correr en otro hilo).

        `matriz` es la afín 3x3 de índices de píxel de la imagen nueva a los de la anterior, o None
        si no hay forma de relacionarlas: entonces las marcas se borran. El ancho de impresión
        conserva las pulgadas por píxel de la imagen. Mientras corre, las marcas no deben cambiar.
        """
        marcas = self.marcas
        forma_vieja = self.forma
        ancho_doc_viejo, alto_doc_viejo = self.doc.size
        pulgadas = doc.size[0] * self.ancho_pulgadas / ancho_doc_viejo
        exigir_memoria_impresion(forma_impresion(doc.size, pulgadas)[1], forma_vieja)
        alpha_origen = _alfa_de(doc)
        impresion = remuestrear(doc.rgb, alpha_origen, pulgadas)
        alto, ancho = impresion.forma
        identidad = matriz is not None and np.allclose(matriz, np.eye(3)) and doc.size == (ancho_doc_viejo, alto_doc_viejo)
        hay_marcas = bool(marcas.any())
        if identidad and impresion.forma == forma_vieja:
            nuevas = None
        elif matriz is None or not hay_marcas:
            nuevas = np.zeros((alto, ancho), np.uint8)
        else:
            # Impresión nueva -> documento nuevo -> documento viejo -> impresión vieja.
            total = (
                _doc_a_impresion(forma_vieja, (alto_doc_viejo, ancho_doc_viejo))
                @ matriz
                @ np.linalg.inv(_doc_a_impresion((alto, ancho), doc.rgb.shape[:2]))
            )
            nuevas = cv2.warpAffine(
                marcas,
                total[:2],
                (ancho, alto),
                flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=0,
            )
        return CambioImagen(doc, alpha_origen, impresion, nuevas, matriz is not None or not hay_marcas)

    def aplicar_cambio(self, cambio: CambioImagen) -> bool:
        """Instala lo que dio preparar_cambio. Devuelve True si las marcas se conservaron."""
        if self.trazo_abierto:
            self.end_stroke()
        self.doc = cambio.doc
        self.sujeto_ia = None
        self._alpha_origen = cambio.alpha_origen
        self._instalar_impresion(cambio.impresion)
        if cambio.marcas is not None:
            self.marcas = cambio.marcas
            self.history = MaskHistory(self.marcas)
        self._version_marcas += 1
        self.nueva_generacion()
        return cambio.conservadas

    def cambiar_imagen(self, doc: ImageDoc, matriz: np.ndarray | None) -> bool:
        """Cambia la imagen conservando ajustes y marcas (espacio de trabajo, spec 10.5).

        Devuelve True si las marcas se conservaron.
        """
        if self.trazo_abierto:
            self.end_stroke()
        return self.aplicar_cambio(self.preparar_cambio(doc, matriz))

    # --- ajustes y generación ---

    def set_ajustes(self, ajustes: HalftoneSettings) -> int:
        self.ajustes = ajustes
        return self.nueva_generacion()

    # --- cálculo ---

    def render(self, rect: Rect | None = None, generacion: int | None = None, ajustes: HalftoneSettings | None = None):
        """Devuelve (rect, RGBA) o None si la generación quedó vieja durante el cálculo.

        `ajustes` fija con qué se calcula (la exportación usa los del momento del clic aunque
        luego cambien); sin ellos, los actuales de la sesión.
        """
        ajustes = ajustes or self.ajustes
        rgb, alpha, marcas = self.rgb, self.alpha, self.marcas
        v_img, v_marcas = self._version_imagen, self._version_marcas
        alto, ancho = alpha.shape
        if rect is None:
            rect = (0, 0, ancho, alto)
        x0, y0, x1, y1 = max(0, rect[0]), max(0, rect[1]), min(ancho, rect[2]), min(alto, rect[3])
        if x0 >= x1 or y0 >= y1:
            return None
        rect = (x0, y0, x1, y1)

        clave_limpieza = (v_img, _clave(ajustes, _LIMPIEZA))
        limpieza: CleanupResult = self._cache(
            "limpieza", clave_limpieza, lambda: cleanup_mask(rgb, alpha, ajustes), generacion
        )
        self.ultimo_fondo = limpieza.fondo
        clave_visible = (clave_limpieza, v_marcas, ajustes.semitransparencia)
        k = knockout_color(ajustes, rgb, alpha)
        clave_cov = (clave_visible, _clave(ajustes, _COBERTURA), k)
        completo = rect == (0, 0, ancho, alto)
        guardada = self._guardada("cobertura")
        con_cache = completo or (guardada is not None and guardada[0] == clave_cov)
        if con_cache:
            visible = self._cache(
                "visible",
                clave_visible,
                lambda: visible_alpha(alpha, limpieza.eliminado, marcas, ajustes.semitransparencia),
                generacion,
            )
        if not self._vigente(generacion):
            return None
        # El paso 8b mira hasta d px alrededor: la salida parcial se calcula sobre un rectángulo
        # ampliado y se recorta, así coincide con la imagen completa.
        d_punto, d_hueco = min_feature_px(ajustes)
        m8 = math.ceil(max(d_punto, d_hueco)) + 1 if max(d_punto, d_hueco) > 0 else 0
        ax0, ay0, ax1, ay1 = max(0, x0 - m8), max(0, y0 - m8), min(ancho, x1 + m8), min(alto, y1 + m8)
        amplio = (ax0, ay0, ax1, ay1)
        zona = (slice(ay0, ay1), slice(ax0, ax1))
        ruido = None
        if ajustes.desgaste > 0:
            clave_ruido = ((alto, ancho), ajustes.escala_desgaste_mm, ajustes.semilla)
            ruido = self._cache("ruido", clave_ruido, lambda: wear_noise((alto, ancho), ajustes), generacion)
        if con_cache:
            cov = self._cache(
                "cobertura", clave_cov, lambda: coverage_map(rgb, visible, marcas, ajustes, k, ruido), generacion
            )[zona]
            visible_zona = visible[zona]
        else:
            # Vista parcial sin caché: la cobertura solo depende de vecinos a bordes_limpios px, y
            # el alfa visible es píxel a píxel; los dos se calculan solo en la zona ampliada. Antes
            # el alfa visible se rehacía en toda la imagen en cada trazo de pincel.
            m = ajustes.bordes_limpios_px + 1
            ex0, ey0, ex1, ey1 = max(0, ax0 - m), max(0, ay0 - m), min(ancho, ax1 + m), min(alto, ay1 + m)
            extendida = (slice(ey0, ey1), slice(ex0, ex1))
            visible_ext = self._visible_en(extendida, clave_visible, alpha, limpieza, marcas, ajustes)
            cov = coverage_map(
                rgb[extendida], visible_ext, marcas[extendida], ajustes, k,
                None if ruido is None else ruido[extendida],
            )
            interior = (slice(ay0 - ey0, ay1 - ey0), slice(ax0 - ex0, ax1 - ex0))
            cov = cov[interior]
            visible_zona = visible_ext[interior]
            self.contadores["cobertura_parcial"] += 1
        if not self._vigente(generacion):
            return None
        # En el patrón estocástico el punto mínimo fija el grano de la trama.
        grano = grano_estocastico(ajustes) if ajustes.patron is Pattern.ESTOCASTICO else None
        clave_umbral = (v_img, _clave(ajustes, _TRAMA), grano)
        if completo:
            umbral = self._cache(
                "umbral", clave_umbral, lambda: threshold_field(rect, ajustes), generacion
            )
        else:
            umbral = threshold_field(amplio, ajustes)
            self.contadores["umbral_parcial"] += 1
        salida = compose_output(
            rgb[zona], cov, umbral, k, restore_strength(ajustes), ink_color(ajustes),
            visible_zona > 0, d_punto, d_hueco,
        )
        salida = salida[y0 - ay0 : y1 - ay0, x0 - ax0 : x1 - ax0]
        self.contadores["salida"] += 1
        if not self._vigente(generacion):
            return None
        return rect, salida

    def _visible_en(self, zona, clave_visible, alpha, limpieza, marcas, ajustes) -> np.ndarray:
        """Alfa visible de una zona: del caché si está al día, si no calculado solo ahí."""
        guardada = self._guardada("visible")
        if guardada is not None and guardada[0] == clave_visible:
            return guardada[1][zona]
        self.contadores["visible_parcial"] += 1
        return visible_alpha(alpha[zona], limpieza.eliminado[zona], marcas[zona], ajustes.semitransparencia)

    def sondear(self, x: int, y: int) -> Sonda | None:
        """Lo que pasa en un píxel (spec 9.8): coincide con la salida completa.

        La tinta sale del render de 1x1 (la vista parcial ya coincide con la completa, incluido el
        punto mínimo) y la cobertura, de una ventana de `bordes_limpios_px` alrededor.
        """
        alto, ancho = self.forma
        if not (0 <= x < ancho and 0 <= y < alto):
            return None
        ajustes, rgb, alpha, marcas = self.ajustes, self.rgb, self.alpha, self.marcas
        _, rgba = self.render((x, y, x + 1, y + 1), ajustes=ajustes)
        m = ajustes.bordes_limpios_px + 1
        ex0, ey0, ex1, ey1 = max(0, x - m), max(0, y - m), min(ancho, x + m + 1), min(alto, y + m + 1)
        ventana = (slice(ey0, ey1), slice(ex0, ex1))
        # El render de 1x1 dejó la limpieza en caché; el alfa visible y la cobertura se miran solo
        # en la ventana, sin depender de que la imagen completa siga en caché.
        clave_limpieza = (self._version_imagen, _clave(ajustes, _LIMPIEZA))
        limpieza = self._cache("limpieza", clave_limpieza, lambda: cleanup_mask(rgb, alpha, ajustes), None)
        clave_visible = (clave_limpieza, self._version_marcas, ajustes.semitransparencia)
        visible = self._visible_en(ventana, clave_visible, alpha, limpieza, marcas, ajustes)
        ruido = None
        if ajustes.desgaste > 0:
            clave_ruido = ((alto, ancho), ajustes.escala_desgaste_mm, ajustes.semilla)
            ruido = self._cache("ruido", clave_ruido, lambda: wear_noise((alto, ancho), ajustes), None)[ventana]
        k = knockout_color(ajustes, rgb, alpha)
        cov = coverage_map(rgb[ventana], visible, marcas[ventana], ajustes, k, ruido)
        return Sonda(
            rgb=tuple(int(c) for c in rgb[y, x]),
            cobertura=float(cov[y - ey0, x - ex0]),
            tinta=bool(rgba[0, 0, 3] > 0),
            visible=bool(visible[y - ey0, x - ex0] > 0),
        )

    def export(self, ruta: str | Path, cancelado=None) -> Path:
        _, salida = self.render()
        return self.guardar(salida, ruta, cancelado)

    def guardar(self, salida: np.ndarray, ruta: str | Path, cancelado=None) -> Path:
        """PNG a 300 DPI con el perfil de color del documento, como la exportación de Editar."""
        return save(salida, ruta, ExportSettings(formato="png", dpi=DPI_IMPRESION), self.doc.icc_profile, cancelado)

    @staticmethod
    def hay_tinta(salida: np.ndarray) -> bool:
        return bool(salida[..., 3].any())

    # --- borradores ---

    @property
    def trazo_abierto(self) -> bool:
        return self._ultimo is not None

    def begin_stroke(self, x: float, y: float) -> Rect | None:
        if self.trazo_abierto:
            raise RuntimeError("Hay un trazo en curso")
        self.history.begin()
        self._huella = brush_profile(self.borrador.radio, 1.0) > 0.5
        self._ultimo = (x, y)
        return self._aplicar(x, y)

    def move_stroke(self, x: float, y: float) -> Rect | None:
        if self._ultimo is None:
            return None
        rect = None
        for px, py in stroke_points(self._ultimo, (x, y), paso=max(1.0, self.borrador.radio / 4)):
            rect = union(rect, self._aplicar(px, py))
        self._ultimo = (x, y)
        return rect

    def end_stroke(self) -> None:
        if self._ultimo is None:
            return
        self._ultimo = None
        self._huella = None
        self.history.end()
        self._marcas_cambiaron()

    def clear_marks(self) -> None:
        if self.trazo_abierto:
            raise RuntimeError("Hay un trazo en curso")
        if not self.marcas.any():
            return
        self.history.begin()
        self.history.touch(*self.rect_completo)
        self.marcas[...] = 0
        self.history.end()
        self._marcas_cambiaron()

    def proteger_sujeto(self, margen_mm: float = 0.0) -> float:
        """Suma la máscara de `sujeto_ia` como Proteger en un solo paso del historial (spec 12.2).

        Respeta las marcas Borrar. Devuelve la fracción de la imagen que quedó dentro del sujeto;
        0 si la máscara, tras el margen, queda vacía (entonces no se agrega ningún paso).
        """
        if self.trazo_abierto:
            raise RuntimeError("Hay un trazo en curso")
        if self.sujeto_ia is None:
            raise RuntimeError("No hay máscara del sujeto")
        margen = max(-MARGEN_SUJETO_MM, min(MARGEN_SUJETO_MM, margen_mm))
        sujeto = subject_marks(self.sujeto_ia, self.forma, mm_a_px(margen))
        if not sujeto.any():
            return 0.0
        self.history.begin()
        self.history.touch(*self.rect_completo)
        self.marcas[sujeto & (self.marcas != BORRAR)] = PROTEGER
        self.history.end()
        self._marcas_cambiaron()
        return float(sujeto.mean())

    def undo(self) -> list[Rect]:
        if self.trazo_abierto:
            raise RuntimeError("Hay un trazo en curso")
        rects = self.history.undo()
        self._marcas_cambiaron()
        return rects

    def redo(self) -> list[Rect]:
        if self.trazo_abierto:
            raise RuntimeError("Hay un trazo en curso")
        rects = self.history.redo()
        self._marcas_cambiaron()
        return rects

    def _marcas_cambiaron(self) -> None:
        self._version_marcas += 1
        self.nueva_generacion()

    def _aplicar(self, x: float, y: float) -> Rect | None:
        rect = footprint_rect(x, y, self._huella, self.forma)
        if rect is None:
            return None
        self.history.touch(*rect)
        x0, y0, x1, y1 = rect
        zona = self.marcas[y0:y1, x0:x1]
        zona[huella_en(x, y, self._huella, rect)] = _VALOR[self.borrador.modo]
        self._version_marcas += 1
        return rect
