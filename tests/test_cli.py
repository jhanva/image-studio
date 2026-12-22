import json

import numpy as np
import pytest
from PIL import Image

from image_studio.cli import main


def test_preparar(capsys):
    assert main(["preparar"]) == 0
    assert "Motor listo" in capsys.readouterr().out


def test_diagnostico_sin_modelos(tmp_path, monkeypatch, capsys):
    from image_studio.engines.hardware import Hardware

    monkeypatch.setenv("IMAGE_STUDIO_MODELS_DIR", str(tmp_path / "vacio"))
    assert main(["diagnostico"], hardware=Hardware(None, 0, 8192, 4)) == 0
    salida = capsys.readouterr().out
    assert "Sin GPU NVIDIA" in salida
    assert "birefnet_lite en CPU" in salida
    assert "no descargado" in salida


# --- comandos para agentes ---


def _json(capsys):
    return json.loads(capsys.readouterr().out)


@pytest.fixture
def receta(tmp_path, escribir_png):
    imagen = escribir_png(tmp_path / "diseño.png", 60, 40)

    def _receta(**cambios):
        ruta = tmp_path / "receta.json"
        datos = {"entrada": imagen.name, "salida": {"modo": "semitonos", "preset": "Camiseta negra"}, **cambios}
        ruta.write_text(json.dumps(datos), encoding="utf-8")
        return str(ruta)

    return _receta


def test_procesar_y_guardar(receta, tmp_path, capsys):
    trabajo, destino = str(tmp_path / "trabajo"), tmp_path / "entregado.png"
    assert main(["procesar", receta(), "--trabajo", trabajo]) == 0
    salida = capsys.readouterr()
    assert salida.out.isascii() and json.loads(salida.out)["resultado"]["alfa"]["binario"]
    assert "Salida: semitonos" in salida.err
    assert main(["guardar", trabajo, str(destino)]) == 0
    assert _json(capsys)["archivo"] == str(destino) and destino.exists()
    assert main(["guardar", trabajo, str(destino)]) == 2
    datos = _json(capsys)
    assert "Ya existe" in datos["error"] and datos["donde"] == "destino"
    assert main(["guardar", trabajo, str(destino), "--reemplazar"]) == 0


def test_errores_en_json_con_su_codigo(receta, tmp_path, capsys):
    trabajo = str(tmp_path / "trabajo")
    assert main(["procesar", receta(pasos=[{"paso": "recortar", "angulos": 3}]), "--trabajo", trabajo]) == 2
    assert _json(capsys)["donde"] == "pasos[0].angulos"
    assert not (tmp_path / "trabajo").exists()
    assert main(["procesar", receta(pasos=[{"paso": "quitar_tablero"}]), "--trabajo", trabajo]) == 1
    assert _json(capsys)["donde"] == "pasos[0]"
    assert main(["procesar"]) == 2
    assert _json(capsys)["donde"] == "argumentos"


def test_un_fallo_inesperado_tambien_es_json(receta, tmp_path, capsys):
    def roto(*args):
        raise KeyError("algo")

    argumentos = ["procesar", receta(pasos=[{"paso": "quitar_fondo"}]), "--trabajo", str(tmp_path / "trabajo")]
    assert main(argumentos, crear_removedor=roto) == 1
    salida = capsys.readouterr()
    assert "Error inesperado: KeyError" in json.loads(salida.out)["error"] and "Traceback" in salida.err


def test_inspeccionar(escribir_png, escribir_png_danado, tmp_path, capsys):
    imagen = escribir_png(tmp_path / "foto.png", 3200, 10)
    assert main(["inspeccionar", str(imagen), "--punto", "0.5,0.5", "--trabajo", str(tmp_path / "t")]) == 0
    datos = _json(capsys)
    assert datos["punto"]["color"] == [200, 40, 30] and datos["ancho_px"] == 3200
    with Image.open(datos["vista"]) as vista:
        assert vista.size == (1600, 5)
    assert main(["inspeccionar", str(imagen), "--punto", "50,20"]) == 2
    assert _json(capsys)["donde"] == "--punto"
    assert main(["inspeccionar", str(escribir_png_danado(tmp_path / "rota.png"))]) == 1
    assert "dañado" in _json(capsys)["error"]


def test_opciones_y_carta(tmp_path, capsys):
    assert main(["opciones"]) == 0
    assert set(_json(capsys)["salidas"]) == {"imagen", "semitonos", "vector"}
    assert main(["carta", str(tmp_path / "carta")]) == 0
    assert _json(capsys)["archivo"] == str(tmp_path / "carta.png")
    with Image.open(tmp_path / "carta.png") as carta:
        assert set(np.unique(np.asarray(carta)[..., 3])) == {0, 255}
    assert main(["carta", str(tmp_path / "carta.png")]) == 2
