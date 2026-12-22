import os
import stat

# Los tests de interfaz corren sin ventana visible; debe fijarse antes de crear la QApplication.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from image_studio.pipeline.remove_bg import RemovalResult


@pytest.fixture
def escribir_png():
    """Crea un PNG RGB sintético y devuelve su ruta."""

    def _escribir(ruta: Path, ancho: int = 8, alto: int = 8, color=(200, 40, 30)) -> Path:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.full((alto, ancho, 3), color, np.uint8)).save(ruta)
        return ruta

    return _escribir


@pytest.fixture
def escribir_png_danado():
    """Crea un PNG con la cabecera sana y los datos partidos: Pillow lo abre y falla al decodificar
    con un SyntaxError, que no es de los errores habituales de lectura."""

    def _escribir(ruta: Path) -> Path:
        ruido = np.random.default_rng(0).integers(0, 255, (8, 8, 3), np.uint8)
        Image.fromarray(ruido).save(ruta)
        datos = bytearray(ruta.read_bytes())
        largo = datos.index(b"IDAT") - 4
        declarado = int.from_bytes(datos[largo : largo + 4], "big")
        datos[largo : largo + 4] = (declarado - 40).to_bytes(4, "big")
        ruta.write_bytes(bytes(datos))
        return ruta

    return _escribir


class RemovedorFalso:
    """Devuelve un alfa casi completo sin cargar modelos."""

    def run(self, doc, ajustes, usar_alfa_existente=False):
        alfa = np.ones(doc.rgb.shape[:2], np.float32)
        alfa[0, 0] = 0.0
        return RemovalResult(doc.rgb, alfa, None, False, "", {})


@pytest.fixture
def removedor_falso():
    return RemovedorFalso()


@pytest.fixture(autouse=True)
def sin_precarga_al_entrar_en_fondo(monkeypatch):
    """Entrar en Quitar fondo carga el modelo en segundo plano: en las pruebas sería el modelo
    real (1 GB) o un hilo que sigue vivo al terminar. Las pruebas de la precarga la restauran."""
    monkeypatch.setattr("image_studio.tools.edit.panel.EditTool._precargar_motor", lambda self: None)


@pytest.fixture(autouse=True)
def sin_dialogo_de_descarte(monkeypatch):
    """El aviso de cambios sin exportar es modal y bloquearía la prueba (o el cierre de la
    ventana al terminar). Por defecto se descartan; las pruebas del aviso fijan responder_descartar."""
    monkeypatch.setattr(
        "image_studio.tools.edit.panel.EditTool._preguntar_descartar", lambda self, nombre: True
    )


@pytest.fixture(autouse=True)
def config_temporal(tmp_path, monkeypatch):
    """Ningún test escribe en el %APPDATA% real."""
    monkeypatch.setenv("IMAGE_STUDIO_CONFIG_DIR", str(tmp_path / "config"))


@pytest.fixture
def archivo_bloqueado(tmp_path):
    """Un PNG de solo lectura: exportar encima falla como si estuviera abierto en otro programa."""
    ruta = tmp_path / "bloqueado.png"
    ruta.write_bytes(b"x")
    ruta.chmod(stat.S_IREAD)
    yield ruta
    ruta.chmod(stat.S_IREAD | stat.S_IWRITE)


@pytest.fixture(autouse=True)
def sin_tareas_vivas():
    """Ninguna tarea en segundo plano sobrevive a su prueba: una que termina después de cerrar la
    aplicación escribe en señales ya borradas, y una que sigue corriendo compite con la siguiente."""
    yield
    from PySide6.QtCore import QThreadPool

    QThreadPool.globalInstance().waitForDone(30000)


def _perfil_rgb(primarios, gamma: float = 2.2, nombre: str = "Prueba RGB amplio") -> bytes:
    """Perfil ICC v2 RGB mínimo (matriz y curvas), como un Adobe RGB, sin archivos externos."""
    import struct

    def s15(v):
        return struct.pack(">i", round(v * 65536))

    def xyz(x, y, z):
        return b"XYZ " + b"\0" * 4 + s15(x) + s15(y) + s15(z)

    curva = b"curv" + b"\0" * 4 + struct.pack(">IH", 1, round(gamma * 256)) + b"\0\0"
    texto = nombre.encode("ascii") + b"\0"
    desc = b"desc" + b"\0" * 4 + struct.pack(">I", len(texto)) + texto + b"\0" * 78
    tags = [(b"desc", desc), (b"wtpt", xyz(0.9642, 1.0, 0.8249))]
    tags += [(e, xyz(*p)) for e, p in zip((b"rXYZ", b"gXYZ", b"bXYZ"), primarios)]
    tags += [(e, curva) for e in (b"rTRC", b"gTRC", b"bTRC")]
    tags.append((b"cprt", b"text" + b"\0" * 4 + b"libre\0"))
    tabla, cuerpo = struct.pack(">I", len(tags)), b""
    inicio = 128 + 4 + 12 * len(tags)
    for etiqueta, datos in tags:
        datos += b"\0" * (-len(datos) % 4)
        tabla += etiqueta + struct.pack(">II", inicio + len(cuerpo), len(datos))
        cuerpo += datos
    cabecera = (
        struct.pack(">I", 128 + len(tabla) + len(cuerpo)) + b"lcms" + bytes([2, 0x10, 0, 0])
        + b"mntrRGB XYZ " + b"\0" * 12 + b"acspMSFT" + b"\0" * 24 + s15(0.9642) + s15(1.0) + s15(0.8249)
        + b"\0" * 48
    )
    return cabecera + tabla + cuerpo


@pytest.fixture
def perfil_rgb_amplio() -> bytes:
    """Primarios de Adobe RGB (1998) adaptados a D50: un perfil RGB que no es sRGB."""
    return _perfil_rgb(((0.6097, 0.3111, 0.0195), (0.2053, 0.6257, 0.0609), (0.1492, 0.0632, 0.7446)))
