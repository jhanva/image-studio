"""Trazado propio por capas apiladas (spec-vectorizar 3.3)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from image_studio.core.vector.bezier import fit_closed, fit_cubic
from image_studio.core.vector.settings import VectorSettings

_MARGEN = 3  # px de margen alrededor de la máscara


@dataclass(frozen=True)
class Layer:
    color: tuple[int, int, int]
    contornos: list[list[np.ndarray]]  # cada contorno: curvas cúbicas 4 x 2 que se cierran
    huecos: list[bool]  # True si el contorno del mismo índice es un hueco


def layer_order(indices: np.ndarray, n: int) -> list[int]:
    """Índices de la paleta de mayor a menor área (los grandes van abajo)."""
    areas = np.bincount(indices[indices >= 0].ravel(), minlength=n)
    return [int(i) for i in np.argsort(-areas, kind="stable") if areas[i] > 0]


def subpixel_contours(mascara: np.ndarray, suavizado: float) -> list[tuple[np.ndarray, bool]]:
    """Contornos (puntos N x 2 en coordenadas de imagen, es_hueco) del borde suavizado al 50%."""
    alto, ancho = mascara.shape
    k = 4 if alto * ancho <= 1_000_000 else 2
    # El margen repite el borde: una forma que toca el marco sigue más allá y cubre los píxeles del
    # borde; findContours la cierra en el límite del margen.
    campo = cv2.copyMakeBorder(mascara.astype(np.float32), *(4 * [_MARGEN]), cv2.BORDER_REPLICATE)
    campo = cv2.GaussianBlur(campo, (0, 0), suavizado)
    ampliado = cv2.resize(campo, (campo.shape[1] * k, campo.shape[0] * k), interpolation=cv2.INTER_LINEAR)
    binario = (ampliado >= 0.5).astype(np.uint8)
    contornos, jerarquia = cv2.findContours(binario, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    salida = []
    for i, c in enumerate(contornos):
        if len(c) < 3:
            continue
        # El centro del píxel ampliado j está en (j + 0.5) / k; un píxel i de la imagen ocupa [i, i + 1].
        puntos = (c[:, 0, :].astype(np.float64) + 0.5) / k - _MARGEN
        salida.append((puntos, bool(jerarquia[0][i][3] != -1)))
    return salida


def _area(puntos: np.ndarray) -> float:
    x, y = puntos[:, 0], puntos[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def resample(puntos: np.ndarray, paso: float = 1.0) -> np.ndarray:
    """Contorno cerrado remuestreado a `paso` px por longitud de arco (sin repetir el primero)."""
    cerrado = np.vstack([puntos, puntos[:1]])
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(cerrado, axis=0), axis=1))])
    total = d[-1]
    n = max(4, int(round(total / paso)))
    t = np.linspace(0.0, total, n, endpoint=False)
    return np.stack([np.interp(t, d, cerrado[:, 0]), np.interp(t, d, cerrado[:, 1])], 1)


def find_corners(puntos: np.ndarray, esquinas: float, suavizado: float) -> list[int]:
    """Índices de las esquinas de un contorno cerrado remuestreado a 1 px."""
    if esquinas <= 0:
        return []
    n = len(puntos)
    # Se compara la dirección de los tramos a cada lado, saltando la zona que el suavizado
    # redondea (unos 2 * suavizado px): así una esquina de 90 grados mide 90 con cualquier suavizado.
    salto = max(1, math.ceil(2 * suavizado))
    k = salto + 4
    if n < 2 * k + 1:
        return []
    a = np.roll(puntos, salto, axis=0) - np.roll(puntos, k, axis=0)
    b = np.roll(puntos, -k, axis=0) - np.roll(puntos, -salto, axis=0)
    coseno = (a * b).sum(1) / np.maximum(np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-12)
    giro = np.degrees(np.arccos(np.clip(coseno, -1.0, 1.0)))
    umbral = 180.0 - esquinas
    resultado: list[int] = []
    for i in np.flatnonzero(giro > umbral):
        ventana = giro[[(i + j) % n for j in range(-k, k + 1)]]
        cerca = any(min(abs(i - r), n - abs(i - r)) <= k for r in resultado)
        if giro[i] >= ventana.max() and not cerca:
            resultado.append(int(i))
    return sorted(resultado)


def _vertice(p: np.ndarray, c: int, salto: int, k: int) -> np.ndarray:
    """Vértice nítido de la esquina c: intersección de las rectas de los tramos a cada lado."""
    n = len(p)
    a0, a1 = p[(c - k) % n], p[(c - salto) % n]
    b0, b1 = p[(c + salto) % n], p[(c + k) % n]
    da, db = a1 - a0, b1 - b0
    det = da[0] * db[1] - da[1] * db[0]
    if abs(det) < 1e-9:
        return p[c]
    t = ((b0[0] - a0[0]) * db[1] - (b0[1] - a0[1]) * db[0]) / det
    v = a0 + t * da
    # Una intersección lejana (tramos casi paralelos) no es un vértice fiable.
    return v if np.linalg.norm(v - p[c]) <= 2 * k else p[c]


def _suavizar(p: np.ndarray, sigma: float = 1.5) -> np.ndarray:
    """Gaussiana circular sobre los puntos de un contorno cerrado: quita la ondulación del ruido."""
    radio = max(1, math.ceil(3 * sigma))
    if len(p) <= 2 * radio:
        return p
    t = np.arange(-radio, radio + 1)
    nucleo = np.exp(-0.5 * (t / sigma) ** 2)
    nucleo /= nucleo.sum()
    extendido = np.vstack([p[-radio:], p, p[:radio]])
    return np.stack([np.convolve(extendido[:, i], nucleo, mode="valid") for i in range(2)], 1)


def _ajustar_contorno(puntos: np.ndarray, ajustes: VectorSettings) -> list[np.ndarray]:
    original = resample(puntos)
    esquinas = find_corners(original, ajustes.esquinas, ajustes.suavizado)
    # Las curvas se ajustan sobre el contorno suavizado; esquinas y vértices salen del original.
    p = _suavizar(original)
    if not esquinas:
        return fit_closed(p, ajustes.precision)
    n = len(p)
    salto = max(1, math.ceil(2 * ajustes.suavizado))
    vertices = [_vertice(original, c, salto, salto + 4) for c in esquinas]
    curvas: list[np.ndarray] = []
    for i, c in enumerate(esquinas):
        siguiente = esquinas[(i + 1) % len(esquinas)]
        fin = siguiente if siguiente > c else siguiente + n
        # Entre dos vértices van los puntos del tramo sin la zona que el suavizado redondea.
        interior = [p[j % n] for j in range(c + salto, fin - salto + 1)]
        tramo = np.array([vertices[i], *interior, vertices[(i + 1) % len(esquinas)]])
        curvas += fit_cubic(tramo, ajustes.precision)
    return curvas


def trace(indices: np.ndarray, paleta: np.ndarray, ajustes: VectorSettings) -> list[Layer]:
    """Capas de abajo hacia arriba; la capa i cubre su color y todos los que van encima."""
    orden = layer_order(indices, len(paleta))
    if not orden:
        return []
    # Una entrada extra al final: el índice -1 (invisible) cae ahí y tiene rango -1.
    rango = np.full(len(paleta) + 1, -1, np.int32)
    for posicion, indice in enumerate(orden):
        rango[indice] = posicion
    rangos = rango[indices]
    capas = []
    for posicion, indice in enumerate(orden):
        mascara = rangos >= posicion
        contornos, huecos = [], []
        for puntos, hueco in subpixel_contours(mascara, ajustes.suavizado):
            if len(puntos) < 4 or _area(puntos) < ajustes.quitar_manchas:
                continue
            curvas = _ajustar_contorno(puntos, ajustes)
            if curvas:
                contornos.append(curvas)
                huecos.append(hueco)
        if contornos:
            capas.append(Layer(tuple(int(c) for c in paleta[indice]), contornos, huecos))
    return capas
