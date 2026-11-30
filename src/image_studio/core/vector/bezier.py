"""Ajuste de curvas Bézier cúbicas (método de Schneider, Graphics Gems) y aplanado.

Una curva es un array 4 x 2 con sus puntos de control. Coordenadas en píxeles (float64).
"""

from __future__ import annotations

import math

import numpy as np

_ITERACIONES = 12
_PROFUNDIDAD = 64


def bezier_points(c: np.ndarray, u: np.ndarray) -> np.ndarray:
    v = 1.0 - u
    return (
        (v**3)[:, None] * c[0] + (3 * v * v * u)[:, None] * c[1]
        + (3 * v * u * u)[:, None] * c[2] + (u**3)[:, None] * c[3]
    )


def _derivadas(c: np.ndarray, u: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    v = 1.0 - u
    d1 = 3 * ((v * v)[:, None] * (c[1] - c[0]) + (2 * v * u)[:, None] * (c[2] - c[1]) + (u * u)[:, None] * (c[3] - c[2]))
    d2 = 6 * (v[:, None] * (c[2] - 2 * c[1] + c[0]) + u[:, None] * (c[3] - 2 * c[2] + c[1]))
    return d1, d2


def _unitario(v: np.ndarray) -> np.ndarray:
    n = float(np.hypot(v[0], v[1]))
    return v / n if n > 1e-12 else np.array([1.0, 0.0])


def _por_cuerda(p: np.ndarray) -> np.ndarray:
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    return d / d[-1] if d[-1] > 0 else np.linspace(0.0, 1.0, len(p))


def _generar(p: np.ndarray, u: np.ndarray, ti: np.ndarray, tf: np.ndarray) -> np.ndarray:
    """Mínimos cuadrados para el largo de los manejadores, con las tangentes fijas."""
    v = 1.0 - u
    b0, b1, b2, b3 = v**3, 3 * v * v * u, 3 * v * u * u, u**3
    a1, a2 = b1[:, None] * ti, b2[:, None] * tf
    c00, c01, c11 = float((a1 * a1).sum()), float((a1 * a2).sum()), float((a2 * a2).sum())
    resto = p - (b0 + b1)[:, None] * p[0] - (b2 + b3)[:, None] * p[-1]
    x0, x1 = float((a1 * resto).sum()), float((a2 * resto).sum())
    det = c00 * c11 - c01 * c01
    largo = float(np.linalg.norm(p[-1] - p[0]))
    ai = af = 0.0
    if abs(det) > 1e-12:
        ai, af = (x0 * c11 - x1 * c01) / det, (c00 * x1 - c01 * x0) / det
    minimo = 1e-6 * largo
    if ai < minimo or af < minimo:
        # Heurística de Wu-Barsky: manejadores a un tercio de la cuerda.
        ai = af = largo / 3.0
    return np.array([p[0], p[0] + ti * ai, p[-1] + tf * af, p[-1]])


def _error(p: np.ndarray, c: np.ndarray, u: np.ndarray) -> tuple[float, int]:
    d = np.linalg.norm(bezier_points(c, u) - p, axis=1)
    i = int(d.argmax())
    return float(d[i]), i


def _reparametrizar(p: np.ndarray, c: np.ndarray, u: np.ndarray) -> np.ndarray:
    """Un paso de Newton-Raphson hacia el punto más cercano de la curva."""
    q = bezier_points(c, u) - p
    d1, d2 = _derivadas(c, u)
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
    c = _generar(p, u, ti, tf)
    maximo, corte = _error(p, c, u)
    if maximo < error:
        return [c]
    if maximo < 4 * error:
        for _ in range(_ITERACIONES):
            u = _reparametrizar(p, c, u)
            c = _generar(p, u, ti, tf)
            maximo, corte = _error(p, c, u)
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
