"""Ajuste de curvas Bézier cúbicas (método de Schneider, Graphics Gems) y aplanado.

Una curva es un array 4 x 2 con sus puntos de control. Coordenadas en píxeles (float64).
"""

from __future__ import annotations

import math

import numpy as np

_ITERACIONES = 4
_PROFUNDIDAD = 64


def _base(u: np.ndarray) -> np.ndarray:
    """Polinomios de Bernstein de grado 3 en u: n x 4."""
    v = 1.0 - u
    return np.stack([v * v * v, 3.0 * v * v * u, 3.0 * v * u * u, u * u * u], 1)


def bezier_points(c: np.ndarray, u: np.ndarray) -> np.ndarray:
    return _base(u) @ c


def _unitario(v: np.ndarray) -> np.ndarray:
    n = math.hypot(float(v[0]), float(v[1]))
    return v / n if n > 1e-12 else np.array([1.0, 0.0])


def _por_cuerda(p: np.ndarray) -> np.ndarray:
    paso = np.diff(p, axis=0)
    d = np.empty(len(p))
    d[0] = 0.0
    np.cumsum(np.sqrt((paso * paso).sum(1)), out=d[1:])
    return d / d[-1] if d[-1] > 0 else np.linspace(0.0, 1.0, len(p))


def _generar(p: np.ndarray, b: np.ndarray, ti: np.ndarray, tf: np.ndarray) -> np.ndarray:
    """Mínimos cuadrados para el largo de los manejadores, con las tangentes fijas. b: base n x 4."""
    b1, b2 = b[:, 1], b[:, 2]
    s11, s12, s22 = float(b1 @ b1), float(b1 @ b2), float(b2 @ b2)
    tt = float(ti @ tf)
    c00, c01, c11 = s11, s12 * tt, s22
    resto = p - np.outer(b[:, 0] + b1, p[0]) - np.outer(b2 + b[:, 3], p[-1])
    x0 = float(b1 @ (resto @ ti))
    x1 = float(b2 @ (resto @ tf))
    det = c00 * c11 - c01 * c01
    dx, dy = float(p[-1][0] - p[0][0]), float(p[-1][1] - p[0][1])
    largo = math.hypot(dx, dy)
    ai = af = 0.0
    if abs(det) > 1e-12:
        ai, af = (x0 * c11 - x1 * c01) / det, (c00 * x1 - c01 * x0) / det
    minimo = 1e-6 * largo
    if ai < minimo or af < minimo:
        # Heurística de Wu-Barsky: manejadores a un tercio de la cuerda.
        ai = af = largo / 3.0
    return np.array([p[0], p[0] + ti * ai, p[-1] + tf * af, p[-1]])


def _error(p: np.ndarray, c: np.ndarray, b: np.ndarray) -> tuple[float, int]:
    dif = b @ c - p
    d2 = (dif * dif).sum(1)
    i = int(d2.argmax())
    return math.sqrt(float(d2[i])), i


def _reparametrizar(p: np.ndarray, c: np.ndarray, u: np.ndarray) -> np.ndarray:
    """Un paso de Newton-Raphson hacia el punto más cercano de la curva."""
    v = 1.0 - u
    q = _base(u) @ c - p
    d1 = 3.0 * (np.outer(v * v, c[1] - c[0]) + np.outer(2.0 * v * u, c[2] - c[1]) + np.outer(u * u, c[3] - c[2]))
    d2 = 6.0 * (np.outer(v, c[2] - 2.0 * c[1] + c[0]) + np.outer(u, c[3] - 2.0 * c[2] + c[1]))
    num = (q * d1).sum(1)
    den = (d1 * d1).sum(1) + (q * d2).sum(1)
    paso = np.divide(num, den, out=np.zeros_like(num), where=np.abs(den) > 1e-12)
    nuevo = np.clip(u - paso, 0.0, 1.0)
    nuevo[0], nuevo[-1] = 0.0, 1.0
    return np.maximum.accumulate(nuevo)


def _ajustar(p: np.ndarray, ti: np.ndarray, tf: np.ndarray, error: float, profundidad: int) -> list[np.ndarray]:
    n = len(p)
    if n == 2 or profundidad > _PROFUNDIDAD:
        largo = float(np.linalg.norm(p[-1] - p[0])) / 3.0
        return [np.array([p[0], p[0] + ti * largo, p[-1] + tf * largo, p[-1]])]
    u = _por_cuerda(p)
    b = _base(u)
    c = _generar(p, b, ti, tf)
    maximo, corte = _error(p, c, b)
    if maximo < error:
        return [c]
    if maximo < 4 * error:
        for _ in range(_ITERACIONES):
            u = _reparametrizar(p, c, u)
            b = _base(u)
            c = _generar(p, b, ti, tf)
            maximo, corte = _error(p, c, b)
            if maximo < error:
                return [c]
    corte = min(max(corte, 1), n - 2)
    centro = _unitario(p[corte - 1] - p[corte + 1])
    return _ajustar(p[: corte + 1], ti, centro, error, profundidad + 1) + _ajustar(
        p[corte:], -centro, tf, error, profundidad + 1
    )


def _tangente(p: np.ndarray, desde_inicio: bool) -> np.ndarray:
    k = min(3, len(p) - 1)
    return _unitario(p[k] - p[0]) if desde_inicio else _unitario(p[-1 - k] - p[-1])


def fit_cubic(puntos: np.ndarray, error: float) -> list[np.ndarray]:
    """Curvas que pasan por los extremos y se apartan de los puntos menos que `error` px."""
    p = np.asarray(puntos, np.float64)
    if len(p) < 2:
        return []
    return _ajustar(p, _tangente(p, True), _tangente(p, False), error, 0)


def fit_closed(puntos: np.ndarray, error: float) -> list[np.ndarray]:
    """Curva cerrada (los puntos no repiten el primero al final), con tangente continua en el cierre."""
    p = np.asarray(puntos, np.float64)
    if len(p) < 3:
        return fit_cubic(p, error)
    k = min(3, len(p) // 2)
    tangente = _unitario(p[k] - p[-k])
    cerrado = np.vstack([p, p[:1]])
    return _ajustar(cerrado, tangente, -tangente, error, 0)


def flatten(curvas: list[np.ndarray], paso_px: float) -> np.ndarray:
    """Polilínea con puntos cada `paso_px` aproximadamente, sin repetir las uniones."""
    if not curvas:
        return np.zeros((0, 2))
    partes = []
    for i, c in enumerate(curvas):
        largo = float(np.linalg.norm(np.diff(c, axis=0), axis=1).sum())
        n = max(2, math.ceil(largo / max(paso_px, 1e-3)) + 1)
        u = np.linspace(0.0, 1.0, n)
        puntos = bezier_points(c, u)
        partes.append(puntos if i == 0 else puntos[1:])
    return np.vstack(partes)
