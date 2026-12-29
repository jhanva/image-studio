import hashlib
import http.client
import urllib.error
import urllib.request
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from image_studio.engines import catalogo_mejorar
from image_studio.engines.model_manager import ModelError, ModelSpec
from image_studio.pipeline import mejorar as modulo
from image_studio.tools.mejorar import mejorar


class SesionVecino:
    def __init__(self):
        self.formas = []

    def get_inputs(self):
        return [SimpleNamespace(name="x")]

    def run(self, _, entradas):
        x = entradas["x"]
        self.formas.append(x.shape[2:])
        return [x.repeat(4, axis=2).repeat(4, axis=3)]


@pytest.fixture
def sesion(monkeypatch):
    falsa = SesionVecino()
    monkeypatch.setattr(modulo, "_sesion", lambda tipo, progreso: falsa)
    return falsa


def _imagen(modo="RGB", tamano=(30, 20)):
    return Image.new(modo, tamano, (200, 40, 30, 128)[: len(modo)])


@pytest.mark.parametrize(
    "argumentos,esperado",
    [({}, (30, 20)), ({"escala": 2}, (60, 40)), ({"escala": 4}, (120, 80)), ({"ancho": 45}, (45, 30)),
     ({"alto": 10}, (15, 10))],
)
def test_tamano_del_resultado(sesion, argumentos, esperado):
    salida = mejorar(_imagen(), **argumentos)
    assert salida.size == esperado and salida.mode == "RGB"


def test_la_intensidad_reduce_la_entrada_sin_cambiar_la_salida(sesion):
    salida = mejorar(_imagen(tamano=(1920, 96)), intensidad="fuerte")
    assert salida.size == (1920, 96)
    assert max(alto for alto, _ in sesion.formas) == 48 + 2 * 10  # margen de contexto


def test_conserva_la_transparencia(sesion):
    salida = mejorar(_imagen("RGBA"), escala=2)
    assert salida.mode == "RGBA" and salida.getchannel("A").getextrema() == (128, 128)


def test_progreso_creciente_hasta_100(sesion):
    avances = []
    mejorar(_imagen(), progreso=avances.append)
    assert avances == sorted(set(avances)) and avances[0] == 0 and avances[-1] == 100


def test_cancelar(sesion):
    with pytest.raises(InterruptedError):
        mejorar(_imagen(), cancelar=lambda: True)
    assert not sesion.formas


@pytest.mark.parametrize("argumentos", [{"tipo": "otro"}, {"intensidad": "otra"}, {"escala": 3}])
def test_argumentos_invalidos(sesion, argumentos):
    with pytest.raises(ValueError):
        mejorar(_imagen(), **argumentos)


def test_modelo_sin_publicar(monkeypatch):
    monkeypatch.setattr(catalogo_mejorar, "MODELOS_MEJORAR", {})
    with pytest.raises(ModelError, match="publicado"):
        mejorar(_imagen())


def test_cancelar_la_descarga_no_deja_archivos(tmp_path, monkeypatch):
    origen = tmp_path / "origen.onnx"
    origen.write_bytes(b"x" * 3_000_000)
    carpeta = tmp_path / "modelos"
    monkeypatch.setenv("IMAGE_STUDIO_MODELS_DIR", str(carpeta))
    spec = ModelSpec(
        "prueba", "dibujo.onnx", origen.as_uri(), hashlib.sha256(origen.read_bytes()).hexdigest(), 3_000_000
    )
    monkeypatch.setattr(catalogo_mejorar, "MODELOS_MEJORAR", {"dibujo": spec})
    llamadas = []
    with pytest.raises(InterruptedError):
        mejorar(_imagen(), cancelar=lambda: llamadas.append(None) or len(llamadas) > 1)
    assert not any(carpeta.iterdir())


def test_no_modifica_la_imagen_de_entrada(sesion):
    imagen = _imagen("RGBA")
    antes = np.array(imagen)
    mejorar(imagen)
    assert np.array_equal(np.array(imagen), antes)


def test_sin_origen_remoto_no_borra_la_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGE_STUDIO_MODELS_DIR", str(tmp_path))
    spec = replace(catalogo_mejorar.MODELOS_MEJORAR["dibujo"], url="")
    monkeypatch.setattr(catalogo_mejorar, "MODELOS_MEJORAR", {"dibujo": spec})
    ajeno = tmp_path / "dibujo.onnx"
    ajeno.write_bytes(b"ajeno")
    with pytest.raises(ModelError, match="descargar"):
        mejorar(_imagen())
    assert ajeno.read_bytes() == b"ajeno"


@pytest.fixture
def catalogo(tmp_path, monkeypatch):
    """Catálogo activo con un modelo sintético servido desde un archivo local."""
    origen = tmp_path / "origen.onnx"
    origen.write_bytes(b"x" * 100)
    carpeta = tmp_path / "modelos"
    monkeypatch.setenv("IMAGE_STUDIO_MODELS_DIR", str(carpeta))
    spec = ModelSpec("mejorar_dibujo", "dibujo.onnx", origen.as_uri(), hashlib.sha256(b"x" * 100).hexdigest(), 100)
    monkeypatch.setattr(catalogo_mejorar, "MODELOS_MEJORAR", {"dibujo": spec})
    monkeypatch.setattr(modulo, "create_session", lambda ruta: SesionVecino())
    modulo.liberar_modelos()
    yield carpeta
    modulo.liberar_modelos()


def _fallar_red(monkeypatch, error):
    def urlopen(*_, **__):
        raise error

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)


def test_primer_uso_descarga_y_despues_funciona_sin_red(catalogo, monkeypatch):
    assert mejorar(_imagen(), escala=2).size == (60, 40)
    assert (catalogo / "dibujo.onnx").read_bytes() == b"x" * 100
    _fallar_red(monkeypatch, AssertionError("no debe usar la red"))
    modulo.liberar_modelos()
    assert mejorar(_imagen()).size == (30, 20)


@pytest.mark.parametrize("error", [urllib.error.URLError("sin red"), http.client.IncompleteRead(b"")])
def test_error_de_descarga_no_deja_archivos(catalogo, monkeypatch, error):
    _fallar_red(monkeypatch, error)
    with pytest.raises(ModelError, match="No se pudo descargar"):
        mejorar(_imagen())
    assert not any(catalogo.iterdir())


def test_la_url_queda_fijada_a_la_revision(monkeypatch):
    monkeypatch.setattr(catalogo_mejorar, "REPOSITORIO", "usuario/repo")
    monkeypatch.setattr(catalogo_mejorar, "REVISION", "abc123")
    assert catalogo_mejorar._url("foto.onnx") == "https://huggingface.co/usuario/repo/resolve/abc123/foto.onnx"


def test_el_catalogo_publicado_esta_activo():
    base = "https://huggingface.co/jarbey92/image-studio-models/resolve/c0b6b5252b5b47eea17d850246da4facf33034e3"
    assert {t: s.url for t, s in catalogo_mejorar.MODELOS_MEJORAR.items()} == {
        "dibujo": f"{base}/dibujo.onnx",
        "foto": f"{base}/foto.onnx",
    }


def test_el_catalogo_conserva_los_modelos_verificados():
    catalogados = {t: (s.archivo, s.tamano, s.sha256) for t, s in catalogo_mejorar.MODELOS_MEJORAR.items()}
    assert catalogados == {
        "dibujo": ("dibujo.onnx", 17939969, "e5b61615359c54a20bc7cff6309c20ef4d2543a5b19ac54a04fedbebf4868258"),
        "foto": ("foto.onnx", 67051644, "91c54c6bc1edaf9ac7b1f21c7ebd00aad11e93face8a4e086f57e95adc50320c"),
    }
