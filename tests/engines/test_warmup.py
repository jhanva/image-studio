import os
import subprocess
import sys
from pathlib import Path

from image_studio.engines.warmup import configurar_cache_numba


def test_importar_los_motores_no_carga_pymatting():
    codigo = (
        "import sys\n"
        "import image_studio.engines.matting_classic, image_studio.engines.decontaminate\n"
        "import image_studio.pipeline.session\n"
        "print('pymatting' in sys.modules)\n"
    )
    salida = subprocess.run([sys.executable, "-X", "utf8", "-c", codigo], capture_output=True, text=True, check=True)
    assert salida.stdout.strip() == "False"


def test_preparar_carga_pymatting():
    from image_studio.engines import decontaminate, matting_classic
    from image_studio.engines.warmup import prepare_engines

    assert prepare_engines() >= 0.0
    assert matting_classic.estimate_alpha_cf is not None
    assert matting_classic.ichol is not None
    assert decontaminate.estimate_foreground_ml is not None


def test_cache_de_numba_propia_de_cada_ejecutable(monkeypatch, tmp_path):
    monkeypatch.delenv("NUMBA_CACHE_DIR", raising=False)
    carpeta = configurar_cache_numba(tmp_path, Path("C:/App/ImageStudio.exe"))
    assert carpeta == tmp_path / "numba_cache" / "ImageStudio"
    assert os.environ["NUMBA_CACHE_DIR"] == str(carpeta)
    monkeypatch.delenv("NUMBA_CACHE_DIR")
    assert configurar_cache_numba(tmp_path, Path("image-studio-cli.exe")).name == "image-studio-cli"


def test_cache_de_numba_respeta_la_variable(monkeypatch, tmp_path):
    monkeypatch.setenv("NUMBA_CACHE_DIR", str(tmp_path / "propia"))
    assert configurar_cache_numba(tmp_path, Path("ImageStudio.exe")) == tmp_path / "propia"


def test_configurar_la_cache_no_importa_numba():
    codigo = (
        "import sys\n"
        "from image_studio.engines.warmup import configurar_cache_numba\n"
        "print('numba' in sys.modules)\n"
    )
    salida = subprocess.run([sys.executable, "-X", "utf8", "-c", codigo], capture_output=True, text=True, check=True)
    assert salida.stdout.strip() == "False"
