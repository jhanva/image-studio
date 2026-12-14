"""Revisiones para DTF (spec 12): resolución, tablero dibujado, halo y líneas o huecos finos.

Solo miden y marcan: ninguna función cambia la imagen salvo `quitar_tablero`, que devuelve un
alfa nuevo.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

UMBRAL_DPI = 150.0
MINIMO_FINO_MM = 0.8
MM_POR_PULGADA = 25.4
CM_POR_PULGADA = 2.54

# Tablero dibujado (spec 12.3).
TOLERANCIA_TONO = 24.0  # distancia RGB máxima a un tono del tablero
CELDA_MIN_PX = 3.0
CELDAS_MIN = 4  # celdas como mínimo a lo largo de cada lado
COBERTURA_MIN = 0.6  # fracción de la franja del borde que debe seguir el patrón
CLARIDAD_MIN = 140  # cada canal de los dos tonos
GRIS_MAX = 24  # diferencia máxima entre canales de un tono
CONTRASTE_MIN = 12.0  # diferencia mínima de brillo entre los dos tonos
ARTE_ALFA = 0.5  # spec 12.5: arte es alfa de 128 o más


# --- resolución (spec 12.2) ---


def dpi_reales(ancho_px: int, ancho_pulgadas: float) -> float:
    """Píxeles de la imagen por pulgada de impresión."""
    if ancho_pulgadas <= 0:
        return math.inf
    return ancho_px / ancho_pulgadas


def aviso_resolucion(dpi: float, tamano_px: tuple[int, int]) -> str | None:
    """Texto del aviso si los DPI reales quedan bajo el umbral; None si alcanzan."""
    if dpi >= UMBRAL_DPI:
        return None
    ancho, alto = tamano_px
    ancho_cm = ancho / dpi * CM_POR_PULGADA
    alto_cm = alto / dpi * CM_POR_PULGADA
    return (
        f"Resolución baja: {dpi:.0f} DPI reales a {ancho_cm:.1f} x {alto_cm:.1f} cm. "
        "A ese tamaño la imagen se verá borrosa o pixelada; reduce el tamaño de impresión."
    )


# --- halo (spec 12.4) ---


def alfa8(alpha: np.ndarray) -> np.ndarray:
    return np.clip(alpha * 255.0 + 0.5, 0, 255).astype(np.uint8)


def mascara_semitransparente(alpha: np.ndarray | None, forma: tuple[int, int] | None = None) -> np.ndarray:
    """Píxeles con alfa entre 1 y 254, igual que cuenta Preparar para DTF."""
    if alpha is None:
        if forma is None:
            raise ValueError("Sin alfa hace falta la forma de la imagen")
        return np.zeros(forma, bool)
    a = alfa8(alpha)
    return (a > 0) & (a < 255)


# --- tablero dibujado (spec 12.3) ---


@dataclass(frozen=True)
class Tablero:
    """Tablero de transparencia dibujado: dos tonos que alternan en celdas regulares."""

    tonos: tuple[tuple[float, float, float], tuple[float, float, float]]
    celda: tuple[float, float]  # ancho y alto de una celda, en px
    origen: tuple[float, float]  # x e y donde empieza una celda
    paridad: int  # el tono 0 va en las celdas cuya suma de índices tiene esta paridad
    cobertura: float  # fracción de la franja del borde que sigue el patrón

    def esperado(self, forma: tuple[int, int]) -> np.ndarray:
        """Índice del tono que el patrón espera en cada píxel (0 o 1)."""
        alto, ancho = forma
        kx = np.floor((np.arange(ancho) + 0.5 - self.origen[0]) / self.celda[0]).astype(np.int64)
        ky = np.floor((np.arange(alto) + 0.5 - self.origen[1]) / self.celda[1]).astype(np.int64)
        return ((ky[:, None] + kx[None, :] + self.paridad) % 2).astype(np.uint8)

    def junto_a_arista(self, forma: tuple[int, int], margen: float = 1.5) -> np.ndarray:
        """Píxeles a menos de `margen` de una arista de celda, donde los tonos se mezclan."""
        alto, ancho = forma

        def cerca(n: int, origen: float, celda: float) -> np.ndarray:
            resto = np.mod(np.arange(n) + 0.5 - origen, celda)
            return (resto < margen) | (resto > celda - margen)

        return cerca(alto, self.origen[1], self.celda[1])[:, None] | cerca(ancho, self.origen[0], self.celda[0])[None, :]


def _borde(imagen: np.ndarray) -> np.ndarray:
    """Los píxeles del contorno de la imagen, en un arreglo plano."""
    return np.concatenate([imagen[0], imagen[-1], imagen[1:-1, 0], imagen[1:-1, -1]])


def _dos_tonos(pixeles: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """Los dos colores claros y grises más frecuentes del borde, o None."""
    cuantizados = (pixeles // 16).astype(np.int32)
    claves = cuantizados[:, 0] * 256 + cuantizados[:, 1] * 16 + cuantizados[:, 2]
    valores, cuentas = np.unique(claves, return_counts=True)
    orden = np.argsort(cuentas)[::-1]
    tonos: list[np.ndarray] = []
    for clave in valores[orden]:
        miembros = pixeles[claves == clave].astype(np.float64)
        tono = miembros.mean(axis=0)
        if any(np.linalg.norm(tono - t) < TOLERANCIA_TONO for t in tonos):
            continue
        tonos.append(tono)
        if len(tonos) == 2:
            break
    if len(tonos) < 2:
        return None
    for tono in tonos:
        if tono.min() < CLARIDAD_MIN or tono.max() - tono.min() > GRIS_MAX:
            return None
    if abs(float(tonos[0].mean()) - float(tonos[1].mean())) < CONTRASTE_MIN:
        return None
    return tonos[0], tonos[1]


def _clase(pixeles: np.ndarray, tonos: tuple[np.ndarray, np.ndarray], tolerancia: float) -> np.ndarray:
    """0 o 1 según el tono más cercano; -1 si ninguno está dentro de la tolerancia."""
    d0 = np.linalg.norm(pixeles.astype(np.float64) - tonos[0], axis=-1)
    d1 = np.linalg.norm(pixeles.astype(np.float64) - tonos[1], axis=-1)
    clase = np.where(d0 <= d1, 0, 1)
    clase[np.minimum(d0, d1) > tolerancia] = -1
    return clase


def _rejilla(clase: np.ndarray) -> tuple[float, float] | None:
    """Tamaño de celda y origen a partir de los cambios de tono a lo largo de una línea.

    Las coordenadas son de centros de píxel: el píxel i ocupa [i, i + 1) y un cambio en el píxel b
    pone la arista de celda cerca de b.
    """
    validos = clase >= 0
    cambios = np.flatnonzero(validos[1:] & validos[:-1] & (clase[1:] != clase[:-1])) + 1
    if len(cambios) < CELDAS_MIN - 1:
        return None
    pasos = np.diff(cambios)
    celda = float(np.median(pasos))
    if celda < CELDA_MIN_PX:
        return None
    tramo = float(cambios[-1] - cambios[0])
    n = round(tramo / celda)
    if n < 1:
        return None
    celda = tramo / n
    # Origen: el que mejor ajusta todos los cambios, no solo el primero.
    fases = np.mod(cambios - cambios[0] + celda / 2, celda) - celda / 2
    origen = float(cambios[0] + np.median(fases))
    return celda, origen


def detectar_tablero(rgb: np.ndarray, alpha: np.ndarray | None) -> Tablero | None:
    """Un tablero de transparencia dibujado en la imagen, si el borde lo muestra (spec 12.3)."""
    alto, ancho = rgb.shape[:2]
    if alto < 2 * CELDAS_MIN or ancho < 2 * CELDAS_MIN:
        return None
    if alpha is not None and alfa8(_borde(alpha)).min() < 255:
        return None  # ya tiene transparencia real en el borde
    pixeles = _borde(rgb)
    tonos = _dos_tonos(pixeles)
    if tonos is None:
        return None
    rejilla_x = _rejilla(_clase(rgb[0], tonos, TOLERANCIA_TONO))
    if rejilla_x is None:
        rejilla_x = _rejilla(_clase(rgb[-1], tonos, TOLERANCIA_TONO))
    rejilla_y = _rejilla(_clase(rgb[:, 0], tonos, TOLERANCIA_TONO))
    if rejilla_y is None:
        rejilla_y = _rejilla(_clase(rgb[:, -1], tonos, TOLERANCIA_TONO))
    if rejilla_x is None or rejilla_y is None:
        return None
    (celda_x, origen_x), (celda_y, origen_y) = rejilla_x, rejilla_y
    if ancho / celda_x < CELDAS_MIN or alto / celda_y < CELDAS_MIN:
        return None
    # Franja del ancho de una celda junto al borde: siempre incluye centros de celda.
    franja = np.zeros((alto, ancho), bool)
    t = int(math.ceil(max(celda_x, celda_y)))
    franja[:t] = franja[-t:] = True
    franja[:, :t] = franja[:, -t:] = True
    ys, xs = np.nonzero(franja)
    clase = _clase(rgb[franja], tonos, TOLERANCIA_TONO)
    kx = np.floor((xs + 0.5 - origen_x) / celda_x).astype(np.int64)
    ky = np.floor((ys + 0.5 - origen_y) / celda_y).astype(np.int64)
    paridad_celda = (kx + ky) % 2
    # Lejos de las aristas de celda, donde el tono es claro.
    resto_x = np.mod(xs + 0.5 - origen_x, celda_x)
    resto_y = np.mod(ys + 0.5 - origen_y, celda_y)
    interior = (np.minimum(resto_x, celda_x - resto_x) > 1.0) & (np.minimum(resto_y, celda_y - resto_y) > 1.0)
    if not interior.any():
        return None
    mejor = None
    for paridad in (0, 1):
        esperado = (paridad_celda + paridad) % 2
        acierto = float(np.mean(clase[interior] == esperado[interior]))
        if mejor is None or acierto > mejor[1]:
            mejor = (paridad, acierto)
    paridad, cobertura = mejor
    if cobertura < COBERTURA_MIN:
        return None
    return Tablero(
        tonos=(tuple(float(v) for v in tonos[0]), tuple(float(v) for v in tonos[1])),
        celda=(celda_x, celda_y),
        origen=(origen_x, origen_y),
        paridad=paridad,
        cobertura=cobertura,
    )


def _cerca_de_segmento(pixeles: np.ndarray, a: np.ndarray, b: np.ndarray, tolerancia: float) -> np.ndarray:
    """Colores a menos de `tolerancia` del segmento entre `a` y `b` (mezclas de los dos tonos)."""
    ab = b - a
    t = np.clip(((pixeles - a) @ ab) / float(ab @ ab), 0.0, 1.0)
    resto = pixeles - a - t[:, None] * ab
    return np.einsum("ij,ij->i", resto, resto) <= tolerancia**2


def quitar_tablero(rgb: np.ndarray, alpha: np.ndarray | None, tablero: Tablero) -> np.ndarray:
    """Alfa nuevo con los píxeles del tablero conectados al borde en 0 (spec 12.3).

    Un píxel es del tablero si tiene el tono que el patrón espera en su sitio o, junto a una
    arista de celda, una mezcla de los dos tonos. Los cuadros que el arte encierra no se tocan.
    """
    alto, ancho = rgb.shape[:2]
    tonos = np.array(tablero.tonos, np.float32)
    esperado = tablero.esperado((alto, ancho))
    coincide = np.zeros((alto, ancho), bool)
    limite = TOLERANCIA_TONO**2
    for indice in (0, 1):
        sitio = esperado == indice
        diferencia = rgb[sitio].astype(np.float32) - tonos[indice]
        coincide[sitio] = np.einsum("ij,ij->i", diferencia, diferencia) <= limite
    aristas = tablero.junto_a_arista((alto, ancho)) & ~coincide
    coincide[aristas] = _cerca_de_segmento(rgb[aristas].astype(np.float32), tonos[0], tonos[1], TOLERANCIA_TONO)
    _, etiquetas = cv2.connectedComponents(coincide.astype(np.uint8), connectivity=4)
    en_borde = np.unique(_borde(etiquetas))
    en_borde = en_borde[en_borde > 0]
    tabla = np.zeros(int(etiquetas.max()) + 1, bool)
    tabla[en_borde] = True
    nuevo = np.ones((alto, ancho), np.float32) if alpha is None else alpha.astype(np.float32, copy=True)
    nuevo[tabla[etiquetas]] = 0.0
    return nuevo


# --- líneas y huecos finos (spec 12.5) ---


@dataclass(frozen=True)
class Finos:
    trazos: np.ndarray  # bool: partes del arte más finas que el mínimo
    huecos: np.ndarray  # bool: espacios entre partes del arte más estrechos que el mínimo
    trazo_min_mm: float | None  # grosor del trazo marcado más fino
    hueco_min_mm: float | None

    @property
    def hay(self) -> bool:
        return self.trazo_min_mm is not None or self.hueco_min_mm is not None


def minimo_px(minimo_mm: float, dpi: float) -> float:
    return minimo_mm / MM_POR_PULGADA * dpi


def _angostos(region: np.ndarray, radio: float) -> tuple[np.ndarray, float | None]:
    """Partes de `region` donde no cabe un disco de `radio` px, sin las esquinas.

    Apertura por discos con transformadas de distancia: queda cubierto todo píxel a menos de
    `radio` de un centro con más de `radio` hasta el exterior. Lo no cubierto se marca si alguna
    de sus partes queda a más de `radio` de lo cubierto: así no cuentan las esquinas, que solo
    pierden una punta corta. Devuelve la máscara y el ancho más angosto marcado, en px.
    """
    alto, ancho = region.shape
    hacia_fuera = cv2.distanceTransform(region.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    centros = hacia_fuera > radio
    if centros.any():
        hasta_centro = cv2.distanceTransform((~centros).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
        cubierto = centros | (hasta_centro <= radio)
    else:
        cubierto = np.zeros_like(region)
    resto = region & ~cubierto
    if not resto.any():
        return np.zeros_like(region), None
    if cubierto.any():
        hasta_cubierto = cv2.distanceTransform((~cubierto).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    else:
        hasta_cubierto = np.full(region.shape, np.float32(alto + ancho))
    n, etiquetas = cv2.connectedComponents(resto.astype(np.uint8), connectivity=8)
    lejos = np.zeros(n, np.float32)
    grueso = np.zeros(n, np.float32)
    seleccion = etiquetas[resto]
    np.maximum.at(lejos, seleccion, hasta_cubierto[resto])
    np.maximum.at(grueso, seleccion, hacia_fuera[resto])
    marcados = np.flatnonzero(lejos > radio)
    marcados = marcados[marcados > 0]
    if len(marcados) == 0:
        return np.zeros_like(region), None
    mascara = np.isin(etiquetas, marcados)
    # El centro de un trazo de w píxeles queda a (w + 1) / 2 del exterior si w es impar y a w / 2 si
    # es par: 2 d - 0,5 lo estima con medio píxel de error.
    angosto = float(max(1.0, 2.0 * grueso[marcados].min() - 0.5))
    return mascara, angosto


def revisar_finos(alpha: np.ndarray | None, dpi: float, minimo_mm: float = MINIMO_FINO_MM,
                  forma: tuple[int, int] | None = None) -> Finos:
    """Trazos y huecos más finos que `minimo_mm` al tamaño de impresión (spec 12.5)."""
    if alpha is None:
        if forma is None:
            raise ValueError("Sin alfa hace falta la forma de la imagen")
        vacio = np.zeros(forma, bool)
        return Finos(vacio, vacio.copy(), None, None)
    arte = alpha >= ARTE_ALFA
    radio = minimo_px(minimo_mm, dpi) / 2.0
    trazos, trazo_px = _angostos(arte, radio)
    # El exterior de la imagen cuenta como espacio abierto: un margen de fondo alrededor.
    margen = int(math.ceil(radio)) + 2
    fondo = np.pad(~arte, margen, constant_values=True)
    huecos, hueco_px = _angostos(fondo, radio)
    huecos = huecos[margen:-margen, margen:-margen]
    a_mm = MM_POR_PULGADA / dpi
    return Finos(
        trazos=trazos,
        huecos=huecos,
        trazo_min_mm=None if trazo_px is None else trazo_px * a_mm,
        hueco_min_mm=None if hueco_px is None or not huecos.any() else hueco_px * a_mm,
    )
