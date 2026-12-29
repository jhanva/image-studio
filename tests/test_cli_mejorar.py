"""El paso Mejorar de una receta, con un modelo falso y arte sintético (spec-mejorar 5)."""

import json

import numpy as np
import pytest
from PIL import Image

from image_studio.cli import main
from image_studio.engines.model_manager import ModelError


@pytest.fixture
def llamadas(monkeypatch):
    """Sustituye a la función real: ni descarga ni carga modelos."""
    hechas = []

    def falso(imagen, *, tipo="dibujo", intensidad="fuerte", escala=1, ancho=None, alto=None,
              progreso=None, cancelar=None):
        hechas.append({"modo": imagen.mode, "tipo": tipo, "intensidad": intensidad, "escala": escala,
                       "ancho": ancho, "alto": alto})
        progreso(100)
        w, h = imagen.size
        if ancho is not None:
            destino = ancho, round(h * ancho / w)
        elif alto is not None:
            destino = round(w * alto / h), alto
        else:
            destino = w * escala, h * escala
        return imagen.resize(destino, Image.Resampling.LANCZOS)

    monkeypatch.setattr("image_studio.tools.mejorar.mejorar", falso)
    return hechas


@pytest.fixture
def procesar(tmp_path):
    def _procesar(paso, rgba=False):
        forma = (40, 60, 4 if rgba else 3)
        datos = np.full(forma, 200, np.uint8)
        if rgba:
            datos[:, :30, 3] = 0
        Image.fromarray(datos).save(tmp_path / "arte.png")
        receta = tmp_path / "receta.json"
        receta.write_text(json.dumps({
            "entrada": "arte.png", "pasos": [{"paso": "mejorar", **paso}], "salida": {"modo": "imagen"},
        }), encoding="utf-8")
        return main(["procesar", str(receta), "--trabajo", str(tmp_path / "trabajo")])

    return _procesar


def test_valores_iniciales(procesar, llamadas, capsys):
    assert procesar({}) == 0
    salida = capsys.readouterr()
    informe = json.loads(salida.out)
    assert llamadas == [{"modo": "RGB", "tipo": "dibujo", "intensidad": "fuerte", "escala": 1,
                         "ancho": None, "alto": None}]
    assert (informe["resultado"]["ancho_px"], informe["resultado"]["alto_px"]) == (60, 40)
    assert "Mejorar: 100 %" in salida.err


@pytest.mark.parametrize(
    ("paso", "tamano"),
    [({"escala": 2}, (120, 80)), ({"escala": 4}, (240, 160)), ({"ancho": 90}, (90, 60)), ({"alto": 100}, (150, 100))],
)
def test_medidas_y_alfa(procesar, llamadas, capsys, paso, tamano):
    assert procesar({"tipo": "foto", "intensidad": "suave", **paso}, rgba=True) == 0
    resultado = json.loads(capsys.readouterr().out)["resultado"]
    assert llamadas[0]["modo"] == "RGBA"
    assert (resultado["ancho_px"], resultado["alto_px"]) == tamano
    with Image.open(resultado["archivo"]) as imagen:
        assert imagen.getpixel((0, 0))[3] == 0


@pytest.mark.parametrize(
    ("paso", "donde"),
    [
        ({"escala": 3}, "pasos[0].escala"),
        ({"escala": 2, "ancho": 90}, "pasos[0]"),
        ({"ancho": 90, "alto": 60}, "pasos[0]"),
        ({"tipo": "anime"}, "pasos[0].tipo"),
        ({"intensidad": "maxima"}, "pasos[0].intensidad"),
    ],
)
def test_errores_de_receta(procesar, llamadas, capsys, paso, donde):
    assert procesar(paso) == 2
    assert json.loads(capsys.readouterr().out)["donde"] == donde
    assert not llamadas


def test_cancelado_responde_en_json(procesar, monkeypatch, capsys):
    def cancelado(imagen, **opciones):
        raise InterruptedError("Cancelado")

    monkeypatch.setattr("image_studio.tools.mejorar.mejorar", cancelado)
    assert procesar({}) == 1
    assert "Cancelado" in json.loads(capsys.readouterr().out)["error"]


def test_descarga_fallida_responde_en_json(procesar, monkeypatch, capsys):
    def sin_red(imagen, **opciones):
        raise ModelError("No se pudo descargar dibujo.onnx")

    monkeypatch.setattr("image_studio.tools.mejorar.mejorar", sin_red)
    assert procesar({}) == 1
    assert "descargar" in json.loads(capsys.readouterr().out)["error"]


def test_avisa_la_descarga_del_modelo(tmp_path, monkeypatch, procesar, capsys):
    carpeta = tmp_path / "modelos"
    carpeta.mkdir()
    monkeypatch.setenv("IMAGE_STUDIO_MODELS_DIR", str(carpeta))

    def descarga(imagen, **_):
        (carpeta / "dibujo.onnx").write_bytes(b"x")
        return imagen

    monkeypatch.setattr("image_studio.tools.mejorar.mejorar", descarga)
    assert procesar({}) == 0
    assert "Se descargó el modelo mejorar_dibujo" in json.loads(capsys.readouterr().out)["avisos"]
