"""Descarga, verificación y carga de modelos ONNX."""

from __future__ import annotations

import hashlib
import http.client
import os
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

Progreso = Callable[[int, int], None]
_BASE_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"


@dataclass(frozen=True)
class ModelSpec:
    nombre: str
    archivo: str
    url: str
    sha256: str
    tamano: int


MODELOS = {
    "birefnet": ModelSpec(
        "birefnet",
        "BiRefNet-general-epoch_244.onnx",
        _BASE_URL + "BiRefNet-general-epoch_244.onnx",
        "58f621f00f5d756097615970a88a791584600dcf7c45b18a0a6267535a1ebd3c",
        972666916,
    ),
    "birefnet_lite": ModelSpec(
        "birefnet_lite",
        "BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx",
        _BASE_URL + "BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx",
        "5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333",
        224005088,
    ),
    "isnet": ModelSpec(
        "isnet",
        "isnet-general-use.onnx",
        _BASE_URL + "isnet-general-use.onnx",
        "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a",
        178648008,
    ),
}


class ModelError(Exception):
    """El modelo no se pudo descargar, verificar o cargar."""


def models_dir() -> Path:
    personalizado = os.environ.get("IMAGE_STUDIO_MODELS_DIR")
    if personalizado:
        return Path(personalizado)
    return Path(os.environ["LOCALAPPDATA"]) / "ImageStudio" / "models"


def ensure_model(spec: ModelSpec, progreso: Progreso | None = None) -> Path:
    """Devuelve la ruta local del modelo; lo descarga y verifica si falta."""
    destino = models_dir() / spec.archivo
    if destino.exists() and destino.stat().st_size == spec.tamano and _verificado(destino, spec):
        return destino
    if not spec.url:  # sin origen remoto no se borra lo que haya en la caché
        raise ModelError(
            f"{spec.archivo} no está en {destino.parent} o no coincide con su hash, "
            "y todavía no se puede descargar"
        )
    if destino.exists():
        destino.unlink()  # incompleto o dañado: se descarga de nuevo
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".part")
    try:
        _descargar(spec.url, parcial, spec.tamano, progreso)
        if _sha256(parcial) != spec.sha256:
            raise ModelError(f"Hash inválido para {spec.archivo}")
        parcial.replace(destino)
        _marcar_verificado(destino, spec)
    except ModelError:
        parcial.unlink(missing_ok=True)
        raise
    except (OSError, http.client.HTTPException) as exc:  # sin red o respuesta cortada
        parcial.unlink(missing_ok=True)
        raise ModelError(f"No se pudo descargar {spec.archivo}: {exc}") from exc
    except BaseException:  # cancelado desde `progreso` o interrumpido: no queda la descarga a medias
        parcial.unlink(missing_ok=True)
        raise
    return destino


def _marca(destino: Path) -> Path:
    return destino.with_name(destino.name + ".verificado")


def _verificado(destino: Path, spec: ModelSpec) -> bool:
    """El hash se comprueba una vez y queda anotado al lado del modelo (calcularlo sobre 1 GB tarda
    unos segundos). Un modelo del mismo tamaño pero dañado ya no se da por bueno."""
    try:
        if _marca(destino).read_text(encoding="utf-8").strip() == spec.sha256:
            return True
    except OSError:
        pass
    if _sha256(destino) != spec.sha256:
        _marca(destino).unlink(missing_ok=True)
        return False
    _marcar_verificado(destino, spec)
    return True


def _marcar_verificado(destino: Path, spec: ModelSpec) -> None:
    try:
        _marca(destino).write_text(spec.sha256, encoding="utf-8")
    except OSError:
        pass  # sin la marca se vuelve a comprobar el hash la próxima vez


def _descargar(url: str, destino: Path, tamano: int, progreso: Progreso | None) -> None:
    with urllib.request.urlopen(url, timeout=60) as respuesta, open(destino, "wb") as archivo:
        total = int(respuesta.headers.get("Content-Length") or tamano)
        leidos = 0
        while bloque := respuesta.read(1 << 20):
            archivo.write(bloque)
            leidos += len(bloque)
            if progreso:
                progreso(leidos, total)


def _sha256(ruta: Path) -> str:
    resumen = hashlib.sha256()
    with open(ruta, "rb") as archivo:
        while bloque := archivo.read(1 << 20):
            resumen.update(bloque)
    return resumen.hexdigest()


@cache
def available_providers() -> list[str]:
    """CUDA primero si está disponible y sus DLL cargan; CPU siempre al final."""
    import onnxruntime as ort

    if "CUDAExecutionProvider" not in ort.get_available_providers():
        return ["CPUExecutionProvider"]
    try:
        ort.preload_dlls()
    except Exception:  # DLL de CUDA/cuDNN ausentes o incompatibles: se usa CPU
        return ["CPUExecutionProvider"]
    return ["CUDAExecutionProvider", "CPUExecutionProvider"]


# Con la búsqueda exhaustiva por defecto, cuDNN pide memoria de trabajo para probar algoritmos y
# BiRefNet, que ya ocupa casi 8 GB, desborda la VRAM en cuanto el escritorio usa unos 600 MB
# (navegador, fondo animado): cada recorte pasaba de 1.3 s a 11-18 s. La búsqueda heurística da la
# misma máscara (diferencia máxima 0.0 medida en una RTX 3050) y además evita los 4-11 s de la
# primera pasada.
OPCIONES_CUDA = {"cudnn_conv_algo_search": "HEURISTIC"}


def proveedores_con_opciones() -> list:
    return [("CUDAExecutionProvider", OPCIONES_CUDA) if p == "CUDAExecutionProvider" else p
            for p in available_providers()]


def create_session(ruta: Path, dispositivo: str = "auto"):
    """Sesión ONNX Runtime; dispositivo es "auto" o "cpu"."""
    import onnxruntime as ort

    opciones = ort.SessionOptions()
    # Con el patrón de memoria, BiRefNet desborda 8 GB de VRAM y pasa de 1.5 s a 22 s.
    opciones.enable_mem_pattern = False
    opciones.log_severity_level = 3
    proveedores = ["CPUExecutionProvider"] if dispositivo == "cpu" else proveedores_con_opciones()
    try:
        return ort.InferenceSession(str(ruta), opciones, providers=proveedores)
    except Exception as exc:
        raise ModelError(f"No se pudo cargar {Path(ruta).name}: {exc}") from exc
