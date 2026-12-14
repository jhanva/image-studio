import re
from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QIcon

from image_studio.ui.tema import ACENTO, CARPETA_ICONOS, DESACTIVADO, TEXTO, icono

RAIZ_SRC = Path(__file__).resolve().parents[2] / "src" / "image_studio"


def _color_central(ic: QIcon, modo=QIcon.Mode.Normal, estado=QIcon.State.Off) -> set[str]:
    imagen = ic.pixmap(QSize(48, 48), modo, estado).toImage()
    colores = set()
    for y in range(48):
        for x in range(48):
            c = imagen.pixelColor(x, y)
            if c.alpha() == 255:
                colores.add(QColor(c.red(), c.green(), c.blue()).name())
    return colores


def test_v24_todos_los_iconos_usados_existen(qapp):
    usados = set()
    for archivo in RAIZ_SRC.rglob("*.py"):
        texto = archivo.read_text(encoding="utf-8")
        usados |= set(re.findall(r'icono\(\s*"([a-z0-9-]+)"', texto))
        usados |= set(re.findall(r'\(self\.\w+, "([a-z0-9-]+)"\)', texto))
        for dic in re.findall(r"ICONOS_\w+ = \{([^}]*)\}", texto):
            usados |= set(re.findall(r':\s*"([a-z0-9-]+)"', dic))
    assert usados, "no se encontraron íconos"
    faltan = sorted(n for n in usados if not (CARPETA_ICONOS / f"{n}.svg").exists())
    assert faltan == []
    assert (CARPETA_ICONOS / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")


def test_v24_el_icono_toma_el_color_del_estado(qapp):
    ic = icono("crop")
    assert TEXTO.name() in _color_central(ic)
    assert DESACTIVADO.name() in _color_central(ic, QIcon.Mode.Disabled)
    assert ACENTO.name() in _color_central(ic, estado=QIcon.State.On)
