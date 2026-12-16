"""Sesión de la herramienta Vectorizar: imagen, paleta editable y caché por etapas (spec-vectorizar 3.5).

El cálculo corre en otro hilo. Cada caché guarda la clave de lo que la produjo; un resultado solo
se guarda si su generación sigue siendo la actual.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path

import cv2
import numpy as np

from image_studio.core.color import a_srgb
from image_studio.core.edit.resize import remuestrear_premultiplicado
from image_studio.core.export import ExportSettings, guardar_atomico, ruta_definitiva, save
from image_studio.core.halftone.cleanup import cleanup_mask
from image_studio.core.halftone.settings import HalftoneSettings
from image_studio.core.image_io import ImageDoc
from image_studio.core.memoria import exigir
from image_studio.core.vector.quantize import (
    Color,
    apply_palette,
    clean,
    kmeans_lab,
    palette_mapping,
    posterization_warning,
)
from image_studio.core.vector.settings import VectorSettings
from image_studio.core.vector.svg import render, to_svg
from image_studio.core.vector.trace import Layer, trace
from image_studio.pipeline.etapas import SesionPorEtapas

MAX_PIXELES_TRAZADO = 4_000_000
DPI = 300

_LIMPIEZA = ("limpiar", "quitar_fondo", "fondo_interior", "tolerancia")
_TRAZADO = ("suavizado", "quitar_manchas", "esquinas", "precision")


@dataclass(frozen=True)
class VectorResult:
    capas: list[Layer]
    paleta: np.ndarray
    indices: np.ndarray
    error: float
    aviso_posterizacion: bool


def _clave(ajustes: VectorSettings, campos: tuple[str, ...]) -> tuple:
    return tuple(getattr(ajustes, c) for c in campos)


class VectorSession(SesionPorEtapas):
    def __init__(self, doc: ImageDoc, ajustes: VectorSettings | None = None):
        super().__init__()
        self.doc = doc
        self.ajustes = ajustes or VectorSettings()
        self.ultimo_fondo: Color | None = None
        self._reemplazos: dict[int, Color] = {}
        self._fusiones: dict[int, int] = {}
        rgb = doc.rgb
        alpha = doc.alpha.astype(np.float32) if doc.alpha is not None else np.ones(rgb.shape[:2], np.float32)
        alto, ancho = rgb.shape[:2]
        if alto * ancho > MAX_PIXELES_TRAZADO:
            escala = math.sqrt(MAX_PIXELES_TRAZADO / (alto * ancho))
            tamano = (max(1, int(ancho * escala)), max(1, int(alto * escala)))
            rgb, alpha = remuestrear_premultiplicado(rgb, alpha, tamano, cv2.INTER_LANCZOS4)
        self.rgb, self.alpha = rgb, alpha

    @property
    def forma(self) -> tuple[int, int]:
        return self.alpha.shape

    # --- ajustes, paleta y generación ---

    def set_ajustes(self, ajustes: VectorSettings) -> int:
        if ajustes.colores != self.ajustes.colores or _clave(ajustes, _LIMPIEZA) != _clave(self.ajustes, _LIMPIEZA):
            # La paleta cambia: las ediciones de la anterior ya no corresponden.
            self._reemplazos, self._fusiones = {}, {}
        self.ajustes = ajustes
        return self.nueva_generacion()

    def reemplazar(self, indice: int, color: Color) -> int:
        self._reemplazos[int(indice)] = tuple(int(c) for c in color)
        return self.nueva_generacion()

    def fusionar(self, origen: int, destino: int) -> int:
        if origen != destino:
            self._fusiones[int(origen)] = int(destino)
        return self.nueva_generacion()

    @property
    def paleta_editada(self) -> bool:
        return bool(self._reemplazos or self._fusiones)

    def base_de(self, mostrado: int) -> int:
        """Índice en la paleta base del color `mostrado` de la paleta compacta del último resultado."""
        guardada = self._guardada("cuantizacion")
        n = len(guardada[1][0]) if guardada is not None else 0
        return palette_mapping(n, self._fusiones)[mostrado]

    def restablecer_paleta(self) -> int:
        self._reemplazos, self._fusiones = {}, {}
        return self.nueva_generacion()

    # --- cálculo ---

    def _limpiar(self, ajustes: VectorSettings):
        rgb = clean(self.rgb) if ajustes.limpiar else self.rgb
        limpieza = cleanup_mask(
            rgb,
            self.alpha,
            HalftoneSettings(
                quitar_fondo=ajustes.quitar_fondo,
                fondo_interior=ajustes.fondo_interior,
                tolerancia=ajustes.tolerancia,
            ),
        )
        visible = (self.alpha > 0.5) & ~limpieza.eliminado
        return rgb, visible, limpieza.fondo

    def calcular(self, generacion: int | None = None) -> VectorResult | None:
        """Devuelve el resultado o None si la generación quedó vieja durante el cálculo."""
        ajustes = self.ajustes
        reemplazos, fusiones = dict(self._reemplazos), dict(self._fusiones)
        clave_limpieza = _clave(ajustes, _LIMPIEZA)
        rgb, visible, fondo = self._cache("limpieza", clave_limpieza, lambda: self._limpiar(ajustes), generacion)
        self.ultimo_fondo = fondo
        if not self._vigente(generacion):
            return None
        clave_cuant = (clave_limpieza, ajustes.colores)
        paleta, indices, error, aviso = self._cache(
            "cuantizacion", clave_cuant, lambda: self._cuantizar(rgb, visible, ajustes.colores, fondo), generacion
        )
        if not self._vigente(generacion):
            return None
        clave_paleta = (clave_cuant, tuple(sorted(reemplazos.items())), tuple(sorted(fusiones.items())))
        indices_p, paleta_p = self._cache(
            "paleta", clave_paleta, lambda: apply_palette(indices, paleta, reemplazos, fusiones), generacion
        )
        clave_trazado = (clave_paleta, _clave(ajustes, _TRAZADO))
        capas = self._cache("trazado", clave_trazado, lambda: trace(indices_p, paleta_p, ajustes), generacion)
        if not self._vigente(generacion):
            return None
        return VectorResult(capas, paleta_p, indices_p, error, aviso)

    @staticmethod
    def _cuantizar(rgb: np.ndarray, visible: np.ndarray, colores: int, fondo: Color | None):
        """Paleta, índices, error y el aviso de posterización, que depende de lo mismo: se guarda
        con la cuantización en vez de rehacerse en cada edición de la paleta o del trazado."""
        paleta, indices, error = kmeans_lab(rgb, visible, colores, fondo=fondo)
        return paleta, indices, error, posterization_warning(rgb, visible, error)

    # --- vista y exportación ---

    def tamano_impresion(self, ancho_pulgadas: float) -> tuple[int, int]:
        alto, ancho = self.forma
        ancho_px = max(1, round(ancho_pulgadas * DPI))
        alto_px = max(1, round(ancho_px * alto / ancho))
        return ancho_px, alto_px

    def render_impresion(self, ancho_pulgadas: float, resultado: VectorResult | None = None) -> np.ndarray:
        """RGBA del vector al ancho de impresión, a 300 DPI. Avisa antes si no cabe en memoria."""
        resultado = resultado or self.calcular()
        ancho_px, alto_px = self.tamano_impresion(ancho_pulgadas)
        # RGBA, la máscara de cada capa y la copia que hace el PNG.
        exigir(ancho_px * alto_px * 10, f"dibujar el vector a {ancho_pulgadas * 2.54:.1f} cm ({ancho_px}x{alto_px} px)")
        return render(resultado.capas, ancho_px, alto_px, ancho_px / self.forma[1])

    def export_png(self, ruta: str | Path, ancho_pulgadas: float, cancelado=None) -> Path:
        imagen = self.render_impresion(ancho_pulgadas)
        return save(imagen, ruta, ExportSettings(formato="png", dpi=DPI), self.doc.icc_profile, cancelado)

    def export_svg(self, ruta: str | Path, ancho_pulgadas: float, cancelado=None) -> Path:
        resultado = self.calcular()
        alto, ancho = self.forma
        # SVG no lleva perfil de color: sus colores se leen como sRGB. Con un perfil RGB distinto
        # (Adobe RGB, por ejemplo) se convierten, para que se vean como el PNG con su perfil.
        capas = resultado.capas
        if self.doc.icc_profile:
            colores = a_srgb(np.array([c.color for c in capas], np.uint8).reshape(-1, 3), self.doc.icc_profile)
            capas = [replace(c, color=tuple(int(v) for v in col)) for c, col in zip(capas, colores)]
        texto = to_svg(capas, ancho, alto, ancho_pulgadas)
        return guardar_atomico(
            ruta_definitiva(ruta, "svg"), lambda temporal: temporal.write_text(texto, encoding="utf-8"), cancelado
        )
