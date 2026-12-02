"""Ruido para semitonos: ruido azul (patrón estocástico) y ruido de valor (desgaste). Spec 8.5."""

from __future__ import annotations

import base64
import math
import zlib
from functools import cache

import cv2
import numpy as np

from image_studio.core.halftone import _ruido_azul

_SIGMA = 1.5
_FRACCION_INICIAL = 0.1


def _nucleo(n: int) -> np.ndarray:
    d = np.minimum(np.arange(n), n - np.arange(n)).astype(np.float64)
    return np.exp(-(d[:, None] ** 2 + d[None, :] ** 2) / (2 * _SIGMA**2))


@cache
def blue_noise_tile(n: int = 128, semilla: int = 0) -> np.ndarray:
    """Rangos 0..n*n-1 de una baldosa toroidal de ruido azul; int32 n x n, cada rango una vez.

    La de 128x128 con semilla 0, la que usa el patrón estocástico, viene ya calculada en
    `_ruido_azul.py`: calcularla tarda unos 2 s y retiene el GIL. Las demás se calculan.
    """
    if (n, semilla) == (_ruido_azul.LADO, 0):
        datos = zlib.decompress(base64.b64decode("".join(_ruido_azul.DATOS)))
        return np.frombuffer(datos, "<u2").astype(np.int32).reshape(n, n)
    return generate_blue_noise(n, semilla)


def generate_blue_noise(n: int, semilla: int) -> np.ndarray:
    """Void-and-cluster (Ulichney), determinista para cada (n, semilla)."""
    total = n * n
    nucleo = _nucleo(n)
    fft_nucleo = np.fft.rfft2(nucleo)
    iy, ix = np.arange(n), np.arange(n)

    def energia(patron: np.ndarray) -> np.ndarray:
        return np.fft.irfft2(np.fft.rfft2(patron.astype(np.float64)) * fft_nucleo, s=(n, n))

    def sumar(e: np.ndarray, indice: int, signo: float) -> None:
        y, x = divmod(int(indice), n)
        e += signo * nucleo[(iy - y) % n][:, (ix - x) % n]

    def cumulo(patron: np.ndarray, e: np.ndarray) -> int:
        return int(np.argmax(np.where(patron, e, -np.inf)))

    def vacio(patron: np.ndarray, e: np.ndarray) -> int:
        return int(np.argmin(np.where(patron, np.inf, e)))

    rng = np.random.default_rng(semilla)
    unos = max(1, int(total * _FRACCION_INICIAL))
    patron = np.zeros((n, n), bool)
    patron.flat[rng.choice(total, unos, replace=False)] = True
    e = energia(patron)
    # Fase 0: mover el punto más apretado al hueco más grande hasta que no cambie nada.
    for _ in range(10 * total):
        c = cumulo(patron, e)
        patron.flat[c] = False
        sumar(e, c, -1.0)
        v = vacio(patron, e)
        patron.flat[v] = True
        sumar(e, v, 1.0)
        if v == c:
            break
    prototipo, e_prototipo = patron.copy(), e.copy()
    rango = np.empty(total, np.int32)

    # Fase 1: quitar del prototipo los puntos más apretados, con rangos decrecientes.
    p, ep = prototipo.copy(), e_prototipo.copy()
    for r in range(unos - 1, -1, -1):
        c = cumulo(p, ep)
        p.flat[c] = False
        sumar(ep, c, -1.0)
        rango[c] = r
    # Fase 2: agregar al prototipo los huecos más grandes hasta la mitad.
    p, ep = prototipo.copy(), e_prototipo.copy()
    r = unos
    while r < total // 2:
        v = vacio(p, ep)
        p.flat[v] = True
        sumar(ep, v, 1.0)
        rango[v] = r
        r += 1
    # Fase 3: con el patrón invertido, quitar los ceros más apretados.
    q = ~p
    eq = energia(q)
    while r < total:
        c = cumulo(q, eq)
        q.flat[c] = False
        sumar(eq, c, -1.0)
        rango[c] = r
        r += 1
    return rango.reshape(n, n)


def _uniforme(valores: np.ndarray, niveles: int = 4096) -> np.ndarray:
    """Convierte a una distribución uniforme en [0, 1) con la función de distribución empírica."""
    minimo, maximo = float(valores.min()), float(valores.max())
    if maximo - minimo < 1e-12:
        return np.zeros(valores.shape, np.float32)
    t = (valores - minimo) * (niveles / (maximo - minimo))
    idx = np.clip(t.astype(np.int32), 0, niveles - 1)
    cuenta = np.bincount(idx.ravel(), minlength=niveles).astype(np.float64)
    previas = np.concatenate([[0.0], cuenta.cumsum()[:-1]])
    frac = np.clip(t - idx, 0.0, 1.0)
    u = (previas[idx] + frac * cuenta[idx]) / valores.size
    return np.minimum(u.astype(np.float32), np.nextafter(np.float32(1.0), np.float32(0.0)))


def value_noise(forma: tuple[int, int], periodo_px: float, semilla: int, octavas: int = 3) -> np.ndarray:
    """Ruido de valor fractal en rangos uniformes [0, 1), float32 HxW. Depende solo de sus argumentos."""
    alto, ancho = forma
    total = np.zeros((alto, ancho), np.float32)
    amplitud = 1.0
    for octava in range(octavas):
        p = max(2.0, periodo_px / 2**octava)
        filas, columnas = math.ceil(alto / p) + 2, math.ceil(ancho / p) + 2
        rejilla = np.random.default_rng([semilla, octava]).random((filas, columnas), dtype=np.float32)
        ampliada = cv2.resize(
            rejilla, (round(columnas * p), round(filas * p)), interpolation=cv2.INTER_CUBIC
        )
        total += np.float32(amplitud) * ampliada[:alto, :ancho]
        amplitud *= 0.5
    return _uniforme(total)
