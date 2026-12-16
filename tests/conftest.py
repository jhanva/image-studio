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
