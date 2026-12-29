"""Catálogo de los modelos de Mejorar imagen (docs/modelos-mejora.md).

Se usan desde la caché de model_manager, verificados por tamaño y SHA-256. Si faltan, se descargan de
REPOSITORIO (Hugging Face) fijado al commit REVISION, con los archivos en la raíz.
"""

from __future__ import annotations

from image_studio.engines.model_manager import ModelError, ModelSpec

REPOSITORIO = "jarbey92/image-studio-models"
REVISION = "c0b6b5252b5b47eea17d850246da4facf33034e3"


def _url(archivo: str) -> str:
    if not (REPOSITORIO and REVISION):
        return ""
    return f"https://huggingface.co/{REPOSITORIO}/resolve/{REVISION}/{archivo}"


MODELOS_MEJORAR: dict[str, ModelSpec] = {
    tipo: ModelSpec(f"mejorar_{tipo}", f"{tipo}.onnx", _url(f"{tipo}.onnx"), sha256, tamano)
    for tipo, sha256, tamano in (
        ("dibujo", "e5b61615359c54a20bc7cff6309c20ef4d2543a5b19ac54a04fedbebf4868258", 17939969),
        ("foto", "91c54c6bc1edaf9ac7b1f21c7ebd00aad11e93face8a4e086f57e95adc50320c", 67051644),
    )
}


def modelo_de(tipo: str) -> ModelSpec:
    spec = MODELOS_MEJORAR.get(tipo)
    if spec is None:
        raise ModelError(f"El modelo de Mejorar imagen ({tipo}) todavía no está publicado")
    return spec
