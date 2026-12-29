"""Cuentas de Mejorar imagen: tamaños, mosaicos y memoria. Sin Qt ni ONNX."""

from __future__ import annotations

TIPOS = ("dibujo", "foto")
TOPES = {"suave": 1920, "media": 1440, "fuerte": 960}
"""Lado largo máximo con que la imagen entra al modelo: cuanto menor, más reconstruye."""
ESCALAS = (1, 2, 4)
FACTOR = 4
LADO_MOSAICO = 200
MARGEN = 10
"""Mosaicos y contexto por lado como en realesrgan-ncnn-vulkan (la referencia)."""
SOLAPE = 4
"""Píxeles de entrada a cada lado de un corte en que los mosaicos vecinos se funden."""


def tamano_entrada(ancho: int, alto: int, intensidad: str) -> tuple[int, int]:
    """Tamaño con que la imagen entra al modelo; nunca la agranda."""
    if intensidad not in TOPES:
        raise ValueError(f"Intensidad no soportada: {intensidad}")
    razon = min(1.0, TOPES[intensidad] / max(ancho, alto))
    return max(1, round(ancho * razon)), max(1, round(alto * razon))


def tamano_salida(
    ancho: int, alto: int, escala: int = 1, ancho_salida: int | None = None, alto_salida: int | None = None
) -> tuple[int, int]:
    """Tamaño final: el original por `escala`, o proporcional a un ancho o un alto."""
    if escala not in ESCALAS:
        raise ValueError(f"Escala no soportada: {escala}")
    if ancho_salida is None and alto_salida is None:
        return ancho * escala, alto * escala
    if ancho_salida is not None and alto_salida is not None:
        raise ValueError("Se indica ancho o alto, no ambos")
    if escala != 1:
        raise ValueError("escala no se combina con ancho ni alto")
    pedido = ancho_salida if ancho_salida is not None else alto_salida
    if isinstance(pedido, bool) or int(pedido) != pedido or pedido < 1:
        raise ValueError("ancho y alto deben ser enteros positivos")
    pedido = int(pedido)
    if ancho_salida is not None:
        return pedido, max(1, round(alto * pedido / ancho))
    return max(1, round(ancho * pedido / alto)), pedido


def bytes_necesarios(
    original: tuple[int, int], entrada: tuple[int, int], salida: tuple[int, int], con_alfa: bool
) -> int:
    """Estimación de la memoria de trabajo, sin contar el modelo."""
    px_original = original[0] * original[1]
    px_ampliado = entrada[0] * entrada[1] * FACTOR**2
    px_salida = salida[0] * salida[1]
    # Ampliado: el arreglo RGB (3) y su copia en Pillow (4). Salida: la imagen (4) y la pasada
    # intermedia del remuestreo, de ancho de salida por alto ampliado (4).
    total = px_original * 8 + px_ampliado * 7 + px_salida * 4 + salida[0] * entrada[1] * FACTOR * 4
    franja = (LADO_MOSAICO + 2 * SOLAPE) * FACTOR * entrada[0] * FACTOR * 3 * 4  # float32 del motor
    total += franja
    if con_alfa:
        total += px_original * 5 + px_salida * 2
    return total
