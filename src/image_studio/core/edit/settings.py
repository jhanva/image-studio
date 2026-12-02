"""Ajustes de la herramienta Editar (spec-editar 3.2 a 3.4) y conversión de unidades."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum

MAX_PIXELES = 60_000_000
CM_POR_PULGADA = 2.54


class Unidad(str, Enum):
    PX = "px"
    PORCENTAJE = "%"
    CM = "cm"
    PULGADAS = "in"


class ResampleMethod(str, Enum):
    AUTOMATICO = "automatico"
    LANCZOS = "lanczos"
    BICUBICO = "bicubico"
    BILINEAL = "bilineal"
    VECINO = "vecino"


def a_px(valor: float, unidad: Unidad, dpi: float, original_px: int) -> int:
    """Una medida en `unidad` a píxeles; el porcentaje es sobre `original_px`."""
    unidad = Unidad(unidad)
    if unidad is Unidad.PX:
        px = valor
    elif unidad is Unidad.PORCENTAJE:
        px = original_px * valor / 100.0
    elif unidad is Unidad.CM:
        px = valor / CM_POR_PULGADA * dpi
    else:
        px = valor * dpi
    return max(1, round(px))


def desde_px(px: float, unidad: Unidad, dpi: float, original_px: int) -> float:
    unidad = Unidad(unidad)
    if unidad is Unidad.PX:
        return float(px)
    if unidad is Unidad.PORCENTAJE:
        return 100.0 * px / original_px
    if unidad is Unidad.CM:
        return px / dpi * CM_POR_PULGADA
    return px / dpi


# --- Recortar ---

Medida = tuple[float, float, Unidad, float]  # ancho, alto, unidad (cm o in), resolución en píxeles por pulgada


@dataclass(frozen=True)
class CropSettings:
    """Marco de recorte en coordenadas de la imagen (un píxel i ocupa [i, i + 1]).

    `angulo` es el giro de la imagen bajo el marco, en grados; positivo, en sentido horario.
    Con `medida`, el recorte se remuestrea a ese tamaño de impresión y declara esa resolución.
    """

    cx: float
    cy: float
    ancho: float
    alto: float
    angulo: float = 0.0
    medida: Medida | None = None

    def __post_init__(self) -> None:
        if self.ancho < 1 or self.alto < 1:
            raise ValueError("El recorte debe medir al menos 1 x 1 px")
        if not -180.0 <= self.angulo <= 180.0:
            raise ValueError("angulo debe estar entre -180 y 180")
        if self.medida is not None:
            ancho, alto, unidad, dpi = self.medida
            unidad = Unidad(unidad)
            if unidad not in (Unidad.CM, Unidad.PULGADAS) or ancho <= 0 or alto <= 0 or dpi <= 0:
                raise ValueError("La medida de impresión va en cm o pulgadas, con valores positivos")
            object.__setattr__(self, "medida", (float(ancho), float(alto), unidad, float(dpi)))

    @property
    def rect(self) -> tuple[float, float, float, float]:
        return self.cx - self.ancho / 2, self.cy - self.alto / 2, self.cx + self.ancho / 2, self.cy + self.alto / 2

    @property
    def medida_px(self) -> tuple[int, int] | None:
        if self.medida is None:
            return None
        ancho, alto, unidad, dpi = self.medida
        return a_px(ancho, unidad, dpi, 1), a_px(alto, unidad, dpi, 1)


# --- Tono y saturación ---


class Gama(str, Enum):
    TODOS = "todos"
    ROJOS = "rojos"
    AMARILLOS = "amarillos"
    VERDES = "verdes"
    CIANES = "cianes"
    AZULES = "azules"
    MAGENTAS = "magentas"


GAMAS = tuple(Gama)
CENTROS = {Gama.ROJOS: 0.0, Gama.AMARILLOS: 60.0, Gama.VERDES: 120.0, Gama.CIANES: 180.0, Gama.AZULES: 240.0, Gama.MAGENTAS: 300.0}
MEDIO_ANCHO = 30.0  # cada gama cubre 60 grados de matiz
TRANSICION = 30.0
Ajuste = tuple[float, float, float]  # tono, saturación, luminosidad
NEUTRO: Ajuste = (0.0, 0.0, 0.0)


def _validar_ajuste(tono: float, saturacion: float, luminosidad: float) -> Ajuste:
    if not -180 <= tono <= 180 or not -100 <= saturacion <= 100 or not -100 <= luminosidad <= 100:
        raise ValueError("Tono va de -180 a 180; saturación y luminosidad, de -100 a 100")
    return float(tono), float(saturacion), float(luminosidad)


@dataclass(frozen=True)
class HueSaturationSettings:
    gamas: tuple[Ajuste, ...] = tuple(NEUTRO for _ in GAMAS)
    rangos: tuple[tuple[float, float], ...] = tuple((CENTROS.get(g, 0.0), MEDIO_ANCHO) for g in GAMAS)
    colorear: bool = False
    colorear_tono: float = 0.0
    colorear_saturacion: float = 25.0
    colorear_luminosidad: float = 0.0

    def __post_init__(self) -> None:
        if len(self.gamas) != len(GAMAS) or len(self.rangos) != len(GAMAS):
            raise ValueError("Hace falta un ajuste y un rango por gama")
        object.__setattr__(self, "gamas", tuple(_validar_ajuste(*a) for a in self.gamas))
        rangos = []
        for centro, ancho in self.rangos:
            if not 0 < ancho <= 180:
                raise ValueError("El ancho de una gama va de 0 a 180 grados")
            rangos.append((float(centro) % 360.0, float(ancho)))
        object.__setattr__(self, "rangos", tuple(rangos))
        if not 0 <= self.colorear_tono <= 360 or not 0 <= self.colorear_saturacion <= 100:
            raise ValueError("Colorear: tono de 0 a 360 y saturación de 0 a 100")
        if not -100 <= self.colorear_luminosidad <= 100:
            raise ValueError("Colorear: luminosidad de -100 a 100")

    @property
    def es_neutro(self) -> bool:
        return not self.colorear and all(a == NEUTRO for a in self.gamas)

    def ajuste(self, gama: Gama) -> Ajuste:
        return self.gamas[GAMAS.index(Gama(gama))]

    def rango(self, gama: Gama) -> tuple[float, float]:
        return self.rangos[GAMAS.index(Gama(gama))]

    def con_gama(self, gama: Gama, **cambios) -> HueSaturationSettings:
        tono, saturacion, luminosidad = self.ajuste(gama)
        nuevo = (cambios.get("tono", tono), cambios.get("saturacion", saturacion), cambios.get("luminosidad", luminosidad))
        gamas = list(self.gamas)
        gamas[GAMAS.index(Gama(gama))] = _validar_ajuste(*nuevo)
        return replace(self, gamas=tuple(gamas))

    def con_rango(self, gama: Gama, centro: float, ancho: float) -> HueSaturationSettings:
        rangos = list(self.rangos)
        rangos[GAMAS.index(Gama(gama))] = (centro, ancho)
        return replace(self, rangos=tuple(rangos))


# --- Tamaño de imagen ---


@dataclass(frozen=True)
class ResizeSettings:
    ancho_px: int
    alto_px: int
    dpi: float
    remuestrear: bool = True
    metodo: ResampleMethod = ResampleMethod.AUTOMATICO

    def __post_init__(self) -> None:
        if self.ancho_px < 1 or self.alto_px < 1:
            raise ValueError("El tamaño debe ser de al menos 1 x 1 px")
        if self.ancho_px * self.alto_px > MAX_PIXELES:
            raise ValueError("El tamaño supera el máximo de 60 MP")
        if self.dpi <= 0:
            raise ValueError("La resolución debe ser positiva")
        object.__setattr__(self, "metodo", ResampleMethod(self.metodo))
