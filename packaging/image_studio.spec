# Construye dist\ImageStudio con dos ejecutables que comparten las mismas bibliotecas:
#   ImageStudio.exe        interfaz, sin consola
#   image-studio-cli.exe   preparar y diagnostico, con consola
# Uso: .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --distpath dist --workpath build packaging\image_studio.spec
import sysconfig
from pathlib import Path

from PyInstaller.utils.hooks import copy_metadata

RAIZ = Path(SPECPATH).parent
SITE = Path(sysconfig.get_paths()["purelib"])
DLLS_NVIDIA = [(str(p), str(p.parent.relative_to(SITE))) for p in (SITE / "nvidia").rglob("*.dll")]

a = Analysis(
    [str(RAIZ / "packaging" / "lanzador.py")],
    pathex=[str(RAIZ / "src")],
    binaries=DLLS_NVIDIA,
    # Íconos de la interfaz (Tabler Icons, MIT) junto a su licencia.
    datas=copy_metadata("pymatting") + copy_metadata("image-studio")
    + [(str(RAIZ / "src" / "image_studio" / "ui" / "iconos"), "image_studio/ui/iconos")]
    + [(str(RAIZ / "src" / "image_studio" / "ui" / "icono_app.png"), "image_studio/ui")],
    hiddenimports=["image_studio.ui.app"],
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "PyInstaller"],
    # pymatting se carga desde sus .py en disco: dentro del PYZ la ruta del código es relativa, numba la
    # completa con el directorio de trabajo y cada carpeta desde la que se abre la app recompila (40 s).
    module_collection_mode={"pymatting": "py"},
)
# El proveedor TensorRT depende de DLL que no se distribuyen.
a.binaries = [b for b in a.binaries if "tensorrt" not in b[0].lower()]
pyz = PYZ(a.pure)
# Equivale a python -X utf8, como exige AGENTS.md.
OPCIONES = [("X utf8", None, "OPTION")]
# Ícono de la app (packaging/icono_app.ico, generado desde src/image_studio/ui/icono_app.png).
ICONO = str(RAIZ / "packaging" / "icono_app.ico")
interfaz = EXE(pyz, a.scripts, OPCIONES, exclude_binaries=True, name="ImageStudio", console=False, icon=ICONO)
consola = EXE(pyz, a.scripts, OPCIONES, exclude_binaries=True, name="image-studio-cli", console=True, icon=ICONO)
COLLECT(interfaz, consola, a.binaries, a.datas, name="ImageStudio")
