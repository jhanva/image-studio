import json

import numpy as np
import pytest
from PIL import Image

from image_studio.pipeline.carpeta_trabajo import CarpetaTrabajo
from image_studio.pipeline.ejecutor import Ejecutor, ErrorDeProceso
from image_studio.pipeline.esquema import RecetaInvalida
from image_studio.pipeline.receta import interpretar
from image_studio.pipeline.remove_bg import RemovalResult


class Motor:
    def __init__(self, baja=False):
        self.llamadas, self.baja = 0, baja

    def run(self, doc, ajustes, usar_alfa_existente=False):
        self.llamadas += 1
        alfa = np.zeros(doc.rgb.shape[:2], np.float32)
        alfa[20:-20, 30:-30] = 1.0
        return RemovalResult(doc.rgb, alfa, None, self.baja, "borde incierto" if self.baja else "", {}, "falso en CPU")


@pytest.fixture
def arte(tmp_path):
    rgb = np.zeros((200, 300, 3), np.uint8)
    rgb[40:160, 40:260, 0] = np.linspace(0, 255, 220).astype(np.uint8)[None, :]
    rgb[60:100, 60:240] = 255
    ruta = tmp_path / "arte.png"
    Image.fromarray(rgb).save(ruta, dpi=(300, 300))
    return ruta


@pytest.fixture
def procesar(tmp_path, arte):
    def _procesar(salida, pasos=(), motor=None, entrada=arte, carpeta="trabajo", **otros):
        datos = json.loads(json.dumps({"entrada": str(entrada), "pasos": list(pasos), "salida": salida, **otros}))
        return Ejecutor(interpretar(datos, tmp_path), tmp_path / carpeta, motor or Motor()).ejecutar()

    return _procesar


SEMITONOS = {"modo": "semitonos", "preset": "Camiseta negra"}


def test_deja_resultado_vistas_e_informe(procesar, tmp_path, arte):
    original = arte.read_bytes()
    informe = procesar(SEMITONOS, vistas={"detalles": [[0.1, 0.1, 0.5, 0.5]]})
    trabajo = tmp_path / "trabajo"
    nombres = {p.name for p in trabajo.iterdir()}
    assert nombres == {".image-studio", "resultado.png", "vista.png", "distancia.png", "detalle-1.png", "informe.json"}
    assert json.loads((trabajo / "informe.json").read_text(encoding="utf-8")) == informe
    assert informe["resultado"]["alfa"]["binario"] and informe["resultado"]["dpi"] == pytest.approx(300, abs=0.1)
    assert informe["salida"]["color_eliminado"] == [0, 0, 0] and informe["vistas"]["camiseta"] == [0, 0, 0]
    with Image.open(trabajo / "detalle-1.png") as detalle, Image.open(trabajo / "resultado.png") as resultado:
        assert detalle.size == (120, 80)
        rgba = np.asarray(resultado)[20:100, 30:150]
        esperado = np.where(rgba[..., 3:] > 0, rgba[..., :3], 0)  # a tamaño real, sobre negro
        np.testing.assert_array_equal(np.asarray(detalle), esperado)
    assert arte.read_bytes() == original


@pytest.mark.parametrize("salida", [SEMITONOS, {"modo": "vector", "ajustes": {"colores": 3}}])
def test_con_el_contenido_se_calcula_el_ancho_real_del_diseno(procesar, salida):
    def ancho_del_diseno(ancho_cm):
        resultado = procesar({**salida, "ancho_cm": ancho_cm})["resultado"]
        x0, _, x1, _ = resultado["alfa"]["contenido"]
        return resultado["ancho_cm"] * (x1 - x0), x1 - x0

    medido, fraccion = ancho_del_diseno(10)
    assert medido < 8  # el ancho pedido incluye el margen vacío
    # El borde es un degradado y acaba en su último punto: a 35 LPI hay uno cada 0,07 cm.
    assert ancho_del_diseno(10 / fraccion)[0] == pytest.approx(10, abs=0.15)


def test_sin_color_a_eliminar_el_informe_no_inventa_uno(procesar):
    informe = procesar({"modo": "semitonos", "preset": "Humo y transparencias"})
    assert informe["salida"]["color_eliminado"] is None


def test_la_vista_usa_el_color_de_la_camiseta(procesar, tmp_path):
    procesar(SEMITONOS, vistas={"camiseta": [20, 40, 120]})
    with Image.open(tmp_path / "trabajo" / "vista.png") as vista:
        assert vista.getpixel((2, 2)) == (20, 40, 120)


def test_ajustar_la_trama_no_repite_la_ia(procesar):
    motor = Motor()
    pasos = [{"paso": "quitar_fondo"}]
    primero = procesar({**SEMITONOS, "proteger_sujeto": {}}, pasos, motor)
    llamadas = motor.llamadas
    assert llamadas == 2  # el recorte y el sujeto
    cambios = {"ajustes": {"lpi": 25}, "ancho_cm": 5, "pinceles": [{"modo": "borrar", "puntos": [[0.5, 0.5]]}]}
    segundo = procesar({**SEMITONOS, "proteger_sujeto": {}, **cambios}, pasos, motor)
    assert motor.llamadas == llamadas
    assert segundo["salida"]["motor"] == primero["salida"]["motor"] == "falso en CPU"
    repetido = procesar({**SEMITONOS, "proteger_sujeto": {}}, pasos, motor)
    assert repetido["resultado"]["sha256"] == primero["resultado"]["sha256"]
    procesar(SEMITONOS, [{"paso": "quitar_fondo", "preset": "persona"}], motor)
    assert motor.llamadas == llamadas + 1  # otros ajustes de la IA sí se calculan


def test_cache_danada_se_recalcula(procesar, tmp_path):
    motor = Motor()
    pasos = [{"paso": "quitar_fondo"}]
    primero = procesar({"modo": "imagen"}, pasos, motor)
    for archivo in (tmp_path / "trabajo" / "ia").iterdir():
        archivo.write_bytes(b"roto")
    assert procesar({"modo": "imagen"}, pasos, motor)["resultado"]["sha256"] == primero["resultado"]["sha256"]
    assert motor.llamadas == 2


def test_avisos(procesar):
    informe = procesar({**SEMITONOS, "ancho_cm": 20}, [{"paso": "quitar_fondo"}], Motor(baja=True))
    assert any("borde incierto" in a for a in informe["avisos"])
    assert any("Resolución baja" in a for a in informe["avisos"])
    borrar = {"modo": "borrar", "tamano_cm": 7.5, "puntos": [[0, 0.5], [1, 0.5]]}
    assert any("no tiene tinta" in a for a in procesar({**SEMITONOS, "pinceles": [borrar]})["avisos"])


def test_un_resultado_nuevo_retira_los_archivos_del_anterior(procesar, tmp_path):
    procesar(SEMITONOS, vistas={"detalles": [[0, 0, 1, 1]]})
    procesar({"modo": "vector", "formato": "svg", "ancho_cm": 10})
    nombres = {p.name for p in (tmp_path / "trabajo").iterdir()}
    assert nombres == {".image-studio", "resultado.svg", "vista.png", "informe.json"}


def test_un_fallo_conserva_el_resultado_anterior(procesar, tmp_path):
    informe = procesar(SEMITONOS)
    with pytest.raises(ErrorDeProceso, match="tablero") as error:
        procesar(SEMITONOS, [{"paso": "quitar_tablero"}])
    assert error.value.donde == "pasos[0]"
    assert CarpetaTrabajo(tmp_path / "trabajo").leer_informe() == informe


def test_indice_de_paleta_que_no_existe(procesar):
    with pytest.raises(ErrorDeProceso, match="índices de 0 a") as error:
        procesar({"modo": "vector", "ancho_cm": 10, "fusiones": {"40": 0}})
    assert error.value.donde == "salida.fusiones.40"


def test_no_usa_una_carpeta_con_archivos_de_la_persona(procesar, tmp_path):
    ajena = tmp_path / "disenos"
    ajena.mkdir()
    (ajena / "resultado.png").write_bytes(b"mio")
    with pytest.raises(RecetaInvalida, match="otros archivos"):
        procesar(SEMITONOS, carpeta="disenos")
    assert (ajena / "resultado.png").read_bytes() == b"mio"


def test_la_entrada_no_puede_estar_en_la_carpeta_de_trabajo(procesar, tmp_path):
    procesar(SEMITONOS)
    resultado = tmp_path / "trabajo" / "resultado.png"
    with pytest.raises(RecetaInvalida, match="entrada"):
        procesar(SEMITONOS, entrada=resultado)
    assert resultado.exists()


# --- entregar ---


def test_entregar_copia_los_mismos_bytes(procesar, tmp_path):
    procesar(SEMITONOS)
    destino = CarpetaTrabajo(tmp_path / "trabajo").entregar(tmp_path / "salida" / "final")
    assert destino == tmp_path / "salida" / "final.png"
    assert destino.read_bytes() == (tmp_path / "trabajo" / "resultado.png").read_bytes()


def test_entregar_no_reemplaza_sin_permiso_ni_toca_el_original(procesar, tmp_path, arte):
    procesar(SEMITONOS)
    carpeta, original = CarpetaTrabajo(tmp_path / "trabajo"), arte.read_bytes()
    ocupado = tmp_path / "ocupado.png"
    ocupado.write_bytes(b"x")
    with pytest.raises(RecetaInvalida, match="Ya existe"):
        carpeta.entregar(ocupado)
    assert ocupado.read_bytes() == b"x"
    assert carpeta.entregar(ocupado, reemplazar=True) == ocupado and ocupado.read_bytes() != b"x"
    with pytest.raises(RecetaInvalida, match="imagen original"):
        carpeta.entregar(arte, reemplazar=True)
    assert arte.read_bytes() == original


def test_entregar_exige_el_resultado_que_se_reviso(procesar, tmp_path):
    with pytest.raises(RecetaInvalida, match="resultado terminado"):
        CarpetaTrabajo(tmp_path / "nada").entregar(tmp_path / "a.png")
    procesar(SEMITONOS)
    (tmp_path / "trabajo" / "resultado.png").write_bytes(b"otro")
    with pytest.raises(RecetaInvalida, match="cambió"):
        CarpetaTrabajo(tmp_path / "trabajo").entregar(tmp_path / "a.png")
    assert not (tmp_path / "a.png").exists()
