import json
from dataclasses import fields

import pytest

from image_studio.core.edit.settings import Gama, HueSaturationSettings
from image_studio.core.export import ExportSettings, Fondo
from image_studio.core.halftone.settings import HalftoneSettings, KnockoutMode
from image_studio.core.vector.settings import VectorSettings
from image_studio.pipeline.esquema import RecetaInvalida
from image_studio.pipeline.halftone_presets import HALFTONE_PRESETS, HalftonePresetStore
from image_studio.pipeline.receta import interpretar, leer_ajustes_de_carta, leer_receta, opciones
from image_studio.pipeline.settings import PRESETS, PipelineSettings


@pytest.fixture
def leer(escribir_png, tmp_path):
    escribir_png(tmp_path / "diseño.png")

    def _leer(pasos=(), salida=None, **otros):
        datos = {"entrada": "diseño.png", "pasos": list(pasos), "salida": salida or {"modo": "imagen"}, **otros}
        return interpretar(json.loads(json.dumps(datos)), tmp_path)

    return _leer


def _falla(leer, donde, texto, *args, **kwargs):
    with pytest.raises(RecetaInvalida, match=texto) as error:
        leer(*args, **kwargs)
    assert error.value.donde == donde


def test_receta_minima(leer, tmp_path):
    receta = leer()
    assert receta.entrada == tmp_path / "diseño.png" and receta.pasos == ()
    assert receta.salida.tipo == "imagen" and receta.salida.datos["ajustes"] == ExportSettings()
    assert receta.camiseta is None and receta.detalles == ()


def test_preset_con_cambios(leer):
    receta = leer(
        [{"paso": "quitar_fondo", "preset": "persona", "ajustes": {"banda_px": 20}}],
        {"modo": "semitonos", "preset": "Camiseta blanca", "ajustes": {"lpi": 25, "patron": "linea"}},
    )
    assert receta.pasos[0].datos["ajustes"] == PipelineSettings(matting=True, limpieza_color=True, banda_px=20)
    ajustes = receta.salida.datos["ajustes"]
    assert ajustes.knockout is KnockoutMode.BLANCO and ajustes.lpi == 25 and ajustes.patron.value == "linea"


def test_usa_los_presets_propios(leer):
    HalftonePresetStore().guardar("Mis gorras", HalftoneSettings(lpi=22))
    assert leer(salida={"modo": "semitonos", "preset": "Mis gorras"}).salida.datos["ajustes"].lpi == 22
    assert "Mis gorras" in opciones()["presets"]["semitonos"]


def test_tono_por_gamas_y_colorear(leer):
    receta = leer([
        {"paso": "tono_saturacion", "gamas": {"rojos": {"tono": 30}}, "rangos": {"rojos": {"centro": 10, "ancho": 20}}},
        {"paso": "tono_saturacion", "colorear": {"tono": 200}},
    ])
    primero, segundo = (p.datos["ajustes"] for p in receta.pasos)
    assert primero.ajuste(Gama.ROJOS) == (30, 0, 0) and primero.rango(Gama.ROJOS) == (10, 20)
    assert segundo == HueSaturationSettings(colorear=True, colorear_tono=200)


def test_fondo_de_color_llega_como_enumeracion(leer):
    ajustes = leer(salida={"modo": "imagen", "ajustes": {"fondo": "color", "color": [1, 2, 3]}}).salida.datos["ajustes"]
    assert ajustes.fondo is Fondo.COLOR and ajustes.color == (1, 2, 3)


def test_la_paleta_usa_indices(leer):
    salida = {"modo": "vector", "ancho_cm": 10, "reemplazos": {"2": [0, 0, 0]}, "fusiones": {"1": 0}}
    datos = leer(salida=salida).salida.datos
    assert datos["reemplazos"] == {2: (0, 0, 0)} and datos["fusiones"] == {1: 0}


SEMITONOS = {"modo": "semitonos"}


@pytest.mark.parametrize(
    ("donde", "texto", "pasos", "salida"),
    [
        ("salida.ajustes.lpis", "¿Querías decir 'lpi'", [], {**SEMITONOS, "ajustes": {"lpis": 30}}),
        ("salida.ajustes.lpi", "entre 10 y 85", [], {**SEMITONOS, "ajustes": {"lpi": 200}}),
        ("salida.ajustes.lpi", "número", [], {**SEMITONOS, "ajustes": {"lpi": "35"}}),
        ("salida.ajustes.ajustar_rejilla", "true o false", [], {**SEMITONOS, "ajustes": {"ajustar_rejilla": 1}}),
        ("salida.ajustes.color_tinta", "tres enteros", [], {**SEMITONOS, "ajustes": {"color_tinta": [0, 0, 300]}}),
        ("salida.preset", "no admitido", [], {**SEMITONOS, "preset": "Camiseta azul"}),
        ("salida.ancho_cm", "entre 2.54", [], {**SEMITONOS, "ancho_cm": 1}),
        ("salida.pinceles[0].puntos[1]", "fracciones", [],
         {**SEMITONOS, "pinceles": [{"modo": "proteger", "puntos": [[0, 0], [300, 20]]}]}),
        ("salida.pinceles[0].puntos", "al menos 1", [], {**SEMITONOS, "pinceles": [{"modo": "borrar", "puntos": []}]}),
        ("salida.modo", "Se acepta", [], {"modo": "pdf"}),
        ("salida.modo", "Falta 'modo'", [], {"ancho_cm": 3}),
        ("salida.ancho_cm", "Falta", [], {"modo": "vector"}),
        ("salida.fusiones", "índices", [], {"modo": "vector", "ancho_cm": 9, "fusiones": {"rojo": 1}}),
        ("salida.ajustes.alfa_dtf", "transparente", [], {"modo": "imagen", "ajustes": {"alfa_dtf": True, "formato": "jpg"}}),
        ("salida.ajustes.margen_px", "recortar", [], {"modo": "imagen", "ajustes": {"margen_px": 4}}),
        ("salida.ajustes.motas_mm", "alfa_dtf", [], {"modo": "imagen", "ajustes": {"motas_mm": 0.3}}),
        ("salida.ajustes.color", "fondo", [], {"modo": "imagen", "ajustes": {"color": [0, 0, 0]}}),
        ("pasos[0].paso", "Se acepta", [{"paso": "desenfocar"}], None),
        ("pasos[0]", "no hace nada", [{"paso": "quitar_fondo", "ia": False}], None),
        ("pasos[0].pinceles[0].modo", "Falta", [{"paso": "quitar_fondo", "pinceles": [{"puntos": [[0, 0]]}]}], None),
        ("pasos[1].zona", "x0 menor", [{"paso": "quitar_tablero"}, {"paso": "recortar", "zona": [0.5, 0, 0.2, 1]}], None),
        ("pasos[0].enderezar", "no los dos", [{"paso": "recortar", "angulo": 3, "enderezar": [[0, 0], [1, 1]]}], None),
        ("pasos[0].medida.alto", "Falta", [{"paso": "recortar", "medida": {"ancho": 10}}], None),
        ("pasos[0]", "ningún color", [{"paso": "tono_saturacion"}], None),
        ("pasos[0].gamas.rosas", "desconocida", [{"paso": "tono_saturacion", "gamas": {"rosas": {}}}], None),
        ("pasos[0]", "Falta 'ancho'", [{"paso": "tamano"}], None),
        ("pasos[0].dpi", "remuestrear", [{"paso": "tamano", "dpi": 300}], None),
        ("pasos[0].unidad", "cm o in", [{"paso": "tamano", "ancho": 100, "remuestrear": False}], None),
        ("pasos[0]", "una sola cosa", [{"paso": "tamano", "ancho": 9, "unidad": "cm", "dpi": 90, "remuestrear": False}], None),
    ],
)
def test_errores_con_su_lugar(leer, donde, texto, pasos, salida):
    _falla(leer, donde, texto, pasos, salida)


def test_claves_de_la_raiz_y_vistas(leer):
    _falla(leer, "entradas", "desconocida", entradas=["a.png"])
    _falla(leer, "vistas.camiseta", "tres enteros", vistas={"camiseta": "negra"})


def test_una_sola_imagen(leer, tmp_path):
    base = {"salida": {"modo": "imagen"}}
    for entrada, texto in ((["a.png", "b.png"], "texto"), (str(tmp_path), "una sola imagen"), ("*.png", "No existe")):
        with pytest.raises(RecetaInvalida, match=texto) as error:
            interpretar({"entrada": entrada, **base}, tmp_path)
        assert error.value.donde == "entrada"


@pytest.mark.parametrize(
    ("texto", "mensaje"),
    [('{"entrada": ', "línea 1"), ('{"salida": 1, "salida": 2}', "repetida"), ('{"entrada": NaN}', "NaN"), ("[]", "objeto")],
)
def test_json_danado(tmp_path, texto, mensaje):
    ruta = tmp_path / "receta.json"
    ruta.write_text(texto, encoding="utf-8")
    with pytest.raises(RecetaInvalida, match=mensaje):
        leer_receta(ruta)


def test_acepta_la_marca_de_utf8_de_powershell(escribir_png, tmp_path):
    escribir_png(tmp_path / "a.png")
    ruta = tmp_path / "receta.json"
    ruta.write_text('{"entrada": "a.png", "salida": {"modo": "imagen"}}', encoding="utf-8-sig")
    assert leer_receta(ruta).entrada == tmp_path / "a.png"


@pytest.mark.parametrize(
    ("grupo", "tipo", "clase"),
    [
        ("pasos", "quitar_fondo", PipelineSettings),
        ("salidas", "semitonos", HalftoneSettings),
        ("salidas", "vector", VectorSettings),
        ("salidas", "imagen", ExportSettings),
    ],
)
def test_opciones_cubre_cada_ajuste_de_la_app(grupo, tipo, clase):
    descritos = opciones()[grupo][tipo]["ajustes"]["campos"]
    assert set(descritos) == {f.name for f in fields(clase)}


def test_todo_valor_inicial_descrito_se_acepta(leer):
    """Lo que `opciones` ofrece como valor inicial de un ajuste sirve tal cual en una receta."""
    datos = json.loads(json.dumps(opciones()))
    for tipo in ("semitonos", "vector"):
        iniciales = {n: c["inicial"] for n, c in datos["salidas"][tipo]["ajustes"]["campos"].items()}
        salida = {"modo": tipo, "ajustes": iniciales, "ancho_cm": 10}
        assert leer(salida=salida).salida.datos["ajustes"] == (HalftoneSettings() if tipo == "semitonos" else VectorSettings())


def test_cada_preset_incluido_se_puede_escribir_como_ajustes(leer):
    presets = json.loads(json.dumps(opciones()["presets"]))
    for nombre, ajustes in HALFTONE_PRESETS.items():
        assert leer(salida={"modo": "semitonos", "ajustes": presets["semitonos"][nombre]}).salida.datos["ajustes"] == ajustes
    for nombre, ajustes in PRESETS.items():
        paso = {"paso": "quitar_fondo", "ajustes": presets["quitar_fondo"][nombre]}
        assert leer([paso]).pasos[0].datos["ajustes"] == ajustes


def test_ajustes_de_la_carta(tmp_path):
    ajustes, camiseta = leer_ajustes_de_carta(None)
    assert ajustes == HALFTONE_PRESETS["Fondo automático"] and camiseta == (0, 0, 0)
    ruta = tmp_path / "carta.json"
    ruta.write_text('{"preset": "Camiseta blanca", "ajustes": {"lpi": 25}}', encoding="utf-8")
    ajustes, camiseta = leer_ajustes_de_carta(ruta)
    assert ajustes.lpi == 25 and camiseta == (255, 255, 255)
