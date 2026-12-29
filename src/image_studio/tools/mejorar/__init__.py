"""Mejorar imagen. Interfaz compartida (sin Qt):

    from image_studio.tools.mejorar import mejorar

    mejorar(imagen, *, tipo="dibujo", intensidad="fuerte", escala=1,
            ancho=None, alto=None, progreso=None, cancelar=None) -> PIL.Image.Image

- imagen: PIL.Image; se aplica su giro EXIF y no se modifica.
- tipo: "dibujo" o "foto".
- intensidad: "suave", "media" o "fuerte"; el lado largo entra al modelo con un máximo de 1920,
  1440 o 960 px (Lanczos), sin agrandar.
- escala: 1, 2 o 4 sobre el tamaño original. Alternativa: ancho o alto en px (proporcional);
  no se combinan entre sí ni con escala.
- progreso(int): 0 a 100, sin retroceder; incluye la descarga del modelo, si está habilitada.
- cancelar() -> bool: True lanza InterruptedError.
- Devuelve RGB, o RGBA si había transparencia (alfa remuestreado con Lanczos, sin pasar por el
  modelo), con el perfil ICC RGB en info si lo había.
- Errores: ValueError (argumentos), ModelError de engines.model_manager (modelo ausente sin descarga disponible,
  descarga, hash o inferencia) y MemoryError (no cabe en la memoria libre).

En la ventana es un modo de Editar (tools.edit.panel).
"""

from image_studio.pipeline.mejorar import liberar_modelos, mejorar

__all__ = ["liberar_modelos", "mejorar"]
