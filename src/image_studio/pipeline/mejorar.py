"""Mejorar imagen: reducir, reconstruir x4 con el modelo y llevar al tamaño pedido."""

from __future__ import annotations

import threading
from collections.abc import Callable

import numpy as np
from PIL import Image

from image_studio.core.image_io import desde_pil
from image_studio.core.mejorar import TIPOS, bytes_necesarios, tamano_entrada, tamano_salida
from image_studio.core.memoria import exigir
from image_studio.engines.catalogo_mejorar import modelo_de
from image_studio.engines.model_manager import create_session, ensure_model
from image_studio.engines.superresolucion import ampliar

_sesiones: dict[str, object] = {}
_candado = threading.Lock()


class _Cancelado(Exception):
    """Interna: no es OSError (InterruptedError sí) para que ensure_model no la trate como fallo."""


def liberar_modelos() -> None:
    """Suelta las sesiones ONNX cargadas."""
    with _candado:
        _sesiones.clear()


def _sesion(tipo: str, progreso: Callable[[int, int], None]):
    ruta = ensure_model(modelo_de(tipo), progreso)
    with _candado:
        if str(ruta) not in _sesiones:
            _sesiones[str(ruta)] = create_session(ruta)
        return _sesiones[str(ruta)]


def mejorar(
    imagen: Image.Image,
    *,
    tipo: str = "dibujo",
    intensidad: str = "fuerte",
    escala: int = 1,
    ancho: int | None = None,
    alto: int | None = None,
    progreso: Callable[[int], None] | None = None,
    cancelar: Callable[[], bool] | None = None,
) -> Image.Image:
    """Contrato en image_studio.tools.mejorar."""
    if tipo not in TIPOS:
        raise ValueError(f"Tipo no soportado: {tipo}")
    # Valida los argumentos antes de convertir o descargar nada.
    tamano_entrada(1, 1, intensidad)
    tamano_salida(1, 1, escala, ancho, alto)

    ultimo = -1

    def revisar() -> None:
        if cancelar is not None and cancelar():
            raise _Cancelado

    def avisar(valor: int) -> None:
        nonlocal ultimo
        if progreso is not None and valor > ultimo:
            ultimo = valor
            progreso(valor)

    def descargado(leidos: int, total: int) -> None:
        revisar()
        avisar(min(20, 20 * leidos // max(1, total)))

    try:
        revisar()
        avisar(0)
        # Conversión a RGB y alfa. El giro EXIF cambia los lados, no el área.
        exigir(imagen.width * imagen.height * 20, "preparar la imagen")
        rgb, alfa, perfil = desde_pil(imagen)
        original = (rgb.shape[1], rgb.shape[0])
        entrada = tamano_entrada(*original, intensidad)
        salida = tamano_salida(*original, escala, ancho, alto)
        exigir(
            bytes_necesarios(original, entrada, salida, alfa is not None),
            f"mejorar la imagen a {salida[0]}x{salida[1]}",
        )
        sesion = _sesion(tipo, descargado)
        revisar()
        avisar(20)

        if entrada != original:
            rgb = np.asarray(Image.fromarray(rgb).resize(entrada, Image.Resampling.LANCZOS))
        ampliada = ampliar(
            sesion, rgb, al_avanzar=lambda hechos, total: avisar(20 + 75 * hechos // total), revisar=revisar
        )
        revisar()
        resultado = Image.fromarray(ampliada)
        del ampliada
        if resultado.size != salida:
            resultado = resultado.resize(salida, Image.Resampling.LANCZOS)
        if alfa is not None:
            revisar()
            canal = Image.fromarray((alfa * 255.0 + 0.5).astype(np.uint8))
            if canal.size != salida:
                canal = canal.resize(salida, Image.Resampling.LANCZOS)
            resultado.putalpha(canal)
        revisar()
        if perfil:
            resultado.info["icc_profile"] = perfil
        avisar(100)
        return resultado
    except _Cancelado:
        raise InterruptedError("Mejora cancelada") from None
