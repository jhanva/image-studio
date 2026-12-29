"""Una receta y la ventana, con los mismos ajustes, dan el mismo archivo (spec-agente 12.1)."""

import json
from dataclasses import replace
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPointF, QRectF

from image_studio.core.edit.settings import Gama, Unidad
from image_studio.core.export import ExportSettings
from image_studio.core.halftone.settings import Pattern
from image_studio.pipeline.ejecutor import Ejecutor
from image_studio.pipeline import mejorar as modulo_mejorar
from image_studio.pipeline.halftone_presets import HALFTONE_PRESETS, HalftonePresetStore
from image_studio.pipeline.receta import interpretar
from image_studio.pipeline.recientes import RecentStore
from image_studio.pipeline.remove_bg import RemovalResult
from image_studio.tools.edit.panel import EditTool
from image_studio.tools.halftone.panel import HalftoneTool
from image_studio.tools.vectorize.panel import VectorizeTool
from image_studio.ui.main_window import MainWindow

ANCHO, ALTO = 480, 320


class Motor:
    """Un sujeto elíptico de borde suave, sin cargar modelos."""

    def run(self, doc, ajustes, usar_alfa_existente=False):
        alto, ancho = doc.rgb.shape[:2]
        y, x = np.mgrid[:alto, :ancho]
        d = np.hypot((x - ancho / 2) / (ancho * 0.35), (y - alto / 2) / (alto * 0.35))
        alfa = np.clip((1.1 - d) * 6, 0, 1).astype(np.float32)
        return RemovalResult(doc.rgb, alfa, None, False, "", {}, "falso en CPU")


class Matter:
    def refine(self, rgb, trimap, grueso):
        return np.full(grueso.shape, 0.42, np.float32)


@pytest.fixture
def arte(tmp_path):
    """Degradado sobre negro, un bloque, un círculo y una zona semitransparente."""
    rgba = np.zeros((ALTO, ANCHO, 4), np.uint8)
    rgba[..., 3] = 255
    rgba[40:280, 40:440, 0] = np.linspace(0, 255, 400).astype(np.uint8)[None, :]
    rgba[60:140, 60:200, :3] = (40, 90, 220)
    cv2.circle(rgba, (340, 200), 50, (250, 220, 60, 255), -1, cv2.LINE_AA)
    rgba[240:300, 100:300, 3] = np.linspace(0, 255, 200).astype(np.uint8)[None, :]
    ruta = tmp_path / "arte ñ.png"
    Image.fromarray(rgba).save(ruta, dpi=(200, 200))
    return ruta


@pytest.fixture
def ventana(qtbot, tmp_path, arte):
    motor = Motor()
    v = MainWindow(
        EditTool(motor, matter=Matter()), HalftoneTool(HalftonePresetStore(), motor), VectorizeTool(),
        RecentStore(tmp_path / "recientes.json"),
    )
    v.editar.responder_pendiente = lambda modo: "aplicar"
    qtbot.addWidget(v)
    v.show()
    assert v.abrir(arte)
    return v


@pytest.fixture
def procesar(tmp_path, arte):
    def _procesar(pasos, salida, **otros):
        datos = json.loads(json.dumps({"entrada": str(arte), "pasos": pasos, "salida": salida, **otros}))
        ejecutor = Ejecutor(interpretar(datos, tmp_path), tmp_path / "trabajo", Motor(), Matter())
        return ejecutor.ejecutar()

    return _procesar


def _mismo_archivo(informe, ruta):
    with Image.open(informe["resultado"]["archivo"]) as a, Image.open(ruta) as b:
        assert (a.size, a.mode, a.info.get("dpi")) == (b.size, b.mode, b.info.get("dpi"))
        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))


def _trazo(tool, *puntos):
    alto, ancho = tool.fondo.alpha.shape if isinstance(tool, EditTool) else tool.sesion.forma
    primero, *resto = (QPointF(x * ancho, y * alto) for x, y in puntos)
    tool._trazo_inicio(primero)
    for punto in resto:
        tool._trazo_mueve(punto)
    tool._trazo_fin()


def _exportar_edicion(ventana, tmp_path, ajustes=None):
    ruta = ventana.editar.exportar_en(tmp_path / "ventana.png", ajustes)
    assert ruta is not None
    return ruta


def test_recortar_con_giro(ventana, procesar, tmp_path):
    ventana.editar.recorte.set_marco(QRectF(48, 32, 336, 240), 7.0)
    assert ventana.editar.aplicar()
    informe = procesar([{"paso": "recortar", "zona": [0.1, 0.1, 0.8, 0.85], "angulo": 7}], {"modo": "imagen"})
    _mismo_archivo(informe, _exportar_edicion(ventana, tmp_path))


def test_recortar_a_una_medida(ventana, procesar, tmp_path):
    panel = ventana.editar.panel_recorte
    panel.casilla_medida.setChecked(True)
    panel.medida_ancho.setValue(5)
    panel.medida_alto.setValue(5)
    # Cada casilla encoge el marco: se deja el más grande que cabe, que es el que usa la receta.
    ventana.editar.recorte.set_marco(QRectF(80, 0, 320, 320), 0.0)
    assert ventana.editar.aplicar()
    medida = {"ancho": 5, "alto": 5, "unidad": "cm", "dpi": 300}
    informe = procesar([{"paso": "recortar", "medida": medida}], {"modo": "imagen"})
    _mismo_archivo(informe, _exportar_edicion(ventana, tmp_path))
    assert informe["resultado"]["ancho_cm"] == pytest.approx(5, abs=0.01)


def test_tono_y_saturacion(ventana, procesar, tmp_path):
    editar = ventana.editar
    assert editar.pedir_modo("tono")
    editar.panel_tono.control_saturacion.setValue(-20)
    editar.panel_tono.elegir_gama(Gama.AZULES)
    editar.panel_tono.control_tono.setValue(60)
    assert editar.aplicar()
    pasos = [{"paso": "tono_saturacion", "gamas": {"todos": {"saturacion": -20}, "azules": {"tono": 60}}}]
    _mismo_archivo(procesar(pasos, {"modo": "imagen"}), _exportar_edicion(ventana, tmp_path))


def test_tamano_en_cm_y_solo_resolucion(ventana, procesar, tmp_path):
    editar = ventana.editar
    assert editar.pedir_modo("tamano")
    panel = editar.panel_tamano
    panel.set_unidad(Unidad.CM)
    panel.caja_ancho.setValue(4)
    assert editar.aplicar()
    panel.casilla_remuestrear.setChecked(False)
    panel.caja_resolucion.setValue(150)
    assert editar.aplicar()
    pasos = [
        {"paso": "tamano", "ancho": 4, "unidad": "cm"},
        {"paso": "tamano", "dpi": 150, "remuestrear": False},
    ]
    informe = procesar(pasos, {"modo": "imagen"})
    _mismo_archivo(informe, _exportar_edicion(ventana, tmp_path))
    assert informe["resultado"]["dpi"] == pytest.approx(150, abs=0.1)


class SesionVecino:
    """Amplía x4 por vecino más próximo, sin cargar modelos."""

    def get_inputs(self):
        return [SimpleNamespace(name="x")]

    def run(self, _, entradas):
        return [entradas["x"].repeat(4, axis=2).repeat(4, axis=3)]


def test_mejorar_con_transparencia(ventana, procesar, qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(modulo_mejorar, "_sesion", lambda tipo, progreso: SesionVecino())
    editar = ventana.editar
    assert editar.pedir_modo("quitar_fondo")
    editar.quitar_fondo()
    qtbot.waitUntil(lambda: not editar.ocupado, timeout=10000)
    assert editar.aplicar()
    assert editar.pedir_modo("mejorar")
    panel = editar.panel_mejorar
    panel.combo_salida.setCurrentIndex(panel.combo_salida.findData(2))
    editar.previsualizar_mejora()
    qtbot.waitUntil(lambda: not editar.ocupado, timeout=15000)
    assert editar.aplicar()
    qtbot.waitUntil(lambda: not editar.ocupado, timeout=15000)
    informe = procesar([{"paso": "quitar_fondo"}, {"paso": "mejorar", "escala": 2}], {"modo": "imagen"})
    _mismo_archivo(informe, _exportar_edicion(ventana, tmp_path))
    with Image.open(informe["resultado"]["archivo"]) as imagen:
        assert imagen.size == (ANCHO * 2, ALTO * 2) and imagen.getchannel("A").getextrema() == (0, 255)


def test_quitar_fondo_con_los_tres_pinceles_y_dtf(ventana, procesar, qtbot, tmp_path):
    editar = ventana.editar
    assert editar.pedir_modo("quitar_fondo")
    editar.quitar_fondo()
    qtbot.waitUntil(lambda: not editar.ocupado, timeout=10000)
    trazos = [
        ("conservar", 12, 80, [[0.1, 0.1], [0.3, 0.2]]),
        ("borrar", 9, 100, [[0.5, 0.5], [0.6, 0.5], [0.6, 0.7]]),
        ("refinar", 15, 50, [[0.8, 0.5]]),
    ]
    for modo, radio, dureza, puntos in trazos:
        editar.acciones_pincel[modo].setChecked(True)
        editar.panel_fondo.spin_radio.setValue(radio)
        editar.panel_fondo.spin_dureza.setValue(dureza)
        _trazo(editar, *puntos)
        qtbot.waitUntil(lambda: not editar.ocupado, timeout=10000)
    assert editar.aplicar()
    ruta = _exportar_edicion(ventana, tmp_path, ExportSettings(alfa_dtf=True, recortar=True, margen_px=5))
    pinceles = [{"modo": m, "radio_px": r, "dureza": d, "puntos": p} for m, r, d, p in trazos]
    informe = procesar(
        [{"paso": "quitar_fondo", "pinceles": pinceles}],
        {"modo": "imagen", "ajustes": {"alfa_dtf": True, "recortar": True, "margen_px": 5}},
    )
    _mismo_archivo(informe, ruta)
    assert informe["resultado"]["alfa"]["binario"] and informe["salida"]["semitransparentes_binarizados"] > 0


@pytest.mark.parametrize("preset", list(HALFTONE_PRESETS))
def test_semitonos_con_cada_preset(ventana, procesar, qtbot, tmp_path, preset):
    assert ventana.elegir_modo("semitonos")
    semitonos = ventana.herramienta("semitonos")
    semitonos.combo_preset.setCurrentText(preset)
    semitonos.aplicar_preset(preset)
    qtbot.waitUntil(lambda: semitonos.vista_al_dia, timeout=15000)
    ruta = semitonos.exportar_en(tmp_path / "ventana.png", lambda: True)
    _mismo_archivo(procesar([], {"modo": "semitonos", "preset": preset}), ruta)


def test_recorte_y_semitonos_con_ancho_ia_y_pinceles(ventana, procesar, qtbot, tmp_path):
    ventana.editar.recorte.set_marco(QRectF(24, 16, 432, 288), 0.0)
    assert ventana.editar.aplicar()
    assert ventana.elegir_modo("semitonos")
    semitonos = ventana.herramienta("semitonos")
    ajustes = replace(HALFTONE_PRESETS["Camiseta negra"], lpi=25, patron=Pattern.DIAMANTE, peso=-10)
    semitonos.cargar_ajustes(ajustes)
    semitonos._cambio()
    semitonos.casilla_ancho.setValue(6)
    qtbot.waitUntil(lambda: not semitonos.ocupado and semitonos.vista_al_dia, timeout=15000)
    semitonos.casilla_margen_ia.setValue(-0.5)
    semitonos.boton_proteger_ia.click()
    qtbot.waitUntil(lambda: semitonos.sesion.marcas.any(), timeout=15000)
    semitonos.casilla_pincel.setValue(0.5)
    trazos = [("borrar", [[0.2, 0.2], [0.5, 0.25]]), ("proteger", [[0.1, 0.9], [0.9, 0.9]]), ("quitar", [[0.5, 0.5]])]
    for modo, puntos in trazos:
        next(a for a, m in semitonos._herramientas if m is not None and m.value == modo).setChecked(True)
        _trazo(semitonos, *puntos)
    ruta = semitonos.exportar_en(tmp_path / "ventana.png")
    salida = {
        "modo": "semitonos", "preset": "Camiseta negra", "ajustes": {"lpi": 25, "patron": "diamante", "peso": -10},
        "ancho_cm": 6, "proteger_sujeto": {"margen_mm": -0.5},
        "pinceles": [{"modo": m, "tamano_cm": 0.5, "puntos": p} for m, p in trazos],
    }
    informe = procesar([{"paso": "recortar", "zona": [0.05, 0.05, 0.95, 0.95]}], salida)
    _mismo_archivo(informe, ruta)
    assert informe["salida"]["sujeto_protegido"] > 0


@pytest.mark.parametrize("formato", ["png", "svg"])
def test_vectorizar_con_la_paleta_editada(ventana, procesar, qtbot, tmp_path, formato):
    assert ventana.elegir_modo("vectorizar")
    vector = ventana.herramienta("vectorizar")
    vector.control_colores.setValue(5)
    vector.casilla_ancho.setValue(8)
    qtbot.waitUntil(lambda: vector.vista_al_dia, timeout=20000)
    vector.reemplazar_color(0, (10, 200, 30))
    qtbot.waitUntil(lambda: vector.vista_al_dia, timeout=20000)
    vector.fusionar_colores(2, 1)
    qtbot.waitUntil(lambda: vector.vista_al_dia, timeout=20000)
    ruta = vector.exportar_en(tmp_path / f"ventana.{formato}")
    salida = {
        "modo": "vector", "formato": formato, "ancho_cm": 8, "ajustes": {"colores": 5},
        "reemplazos": {"0": [10, 200, 30]}, "fusiones": {"2": 1},
    }
    informe = procesar([], salida)
    if formato == "png":
        _mismo_archivo(informe, ruta)
    else:
        with open(informe["resultado"]["archivo"], encoding="utf-8") as a:
            assert a.read() == ruta.read_text(encoding="utf-8")
    assert informe["resultado"]["ancho_cm"] == pytest.approx(8, abs=0.01)
