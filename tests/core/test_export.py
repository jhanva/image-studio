import numpy as np
import pytest
from PIL import Image

from image_studio.core.export import ExportSettings, Fondo, compose, save


def _rojo_con_cuadro(n: int = 10):
    rgb = np.zeros((n, n, 3), np.uint8)
    rgb[...] = (255, 0, 0)
    alfa = np.zeros((n, n), np.float32)
    alfa[2:5, 2:5] = 1.0
    return rgb, alfa


def test_transparente_agrega_canal_alfa():
    salida = compose(*_rojo_con_cuadro(), ExportSettings())
    assert salida.shape == (10, 10, 4)
    assert salida[3, 3, 3] == 255 and salida[0, 0, 3] == 0


def test_fondo_blanco():
    salida = compose(*_rojo_con_cuadro(), ExportSettings(fondo=Fondo.BLANCO))
    assert salida.shape == (10, 10, 3)
    assert tuple(salida[0, 0]) == (255, 255, 255)
    assert tuple(salida[3, 3]) == (255, 0, 0)


def test_fondo_de_color():
    salida = compose(*_rojo_con_cuadro(), ExportSettings(fondo=Fondo.COLOR, color=(0, 128, 0)))
    assert tuple(salida[0, 0]) == (0, 128, 0)


def test_jpg_transparente_usa_blanco():
    salida = compose(*_rojo_con_cuadro(), ExportSettings(formato="jpg"))
    assert salida.shape == (10, 10, 3)
    assert tuple(salida[0, 0]) == (255, 255, 255)


def test_recorta_al_contenido_con_margen():
    salida = compose(*_rojo_con_cuadro(), ExportSettings(recortar=True, margen_px=1))
    assert salida.shape == (5, 5, 4)


def test_recortar_mascara_vacia_no_recorta():
    rgb, _ = _rojo_con_cuadro()
    salida = compose(rgb, np.zeros((10, 10), np.float32), ExportSettings(recortar=True))
    assert salida.shape == (10, 10, 4)


def test_png_conserva_mascara_pixel_a_pixel(tmp_path):
    rng = np.random.default_rng(0)
    rgb = rng.integers(0, 256, (32, 32, 3), dtype=np.uint8)
    alfa = rng.random((32, 32)).astype(np.float32)
    ruta = save(compose(rgb, alfa, ExportSettings()), tmp_path / "v7.png", ExportSettings())
    with Image.open(ruta) as imagen:
        guardado = np.array(imagen)
    esperado = np.clip(alfa * 255.0 + 0.5, 0, 255).astype(np.uint8)
    assert np.array_equal(guardado[..., 3], esperado)
    assert np.array_equal(guardado[..., :3], rgb)


def test_cambia_la_extension_segun_formato(tmp_path):
    ruta = save(compose(*_rojo_con_cuadro(), ExportSettings()), tmp_path / "a.jpg", ExportSettings())
    assert ruta.name == "a.png" and ruta.exists()


def test_ruta_con_tildes_y_dpi(tmp_path):
    ajustes = ExportSettings(dpi=300)
    ruta = save(compose(*_rojo_con_cuadro(), ajustes), tmp_path / "salida ñ" / "canción.png", ajustes)
    with Image.open(ruta) as imagen:
        assert imagen.info["dpi"] == pytest.approx((300, 300), abs=0.01)


def test_formato_invalido():
    with pytest.raises(ValueError):
        ExportSettings(formato="gif")


def _recorte_suave(n: int = 120):
    """Círculo con borde suave de 6 px y motas sueltas, sobre transparente."""
    import cv2

    rgb = np.zeros((n, n, 3), np.uint8)
    rgb[...] = (200, 150, 100)
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    r = np.hypot(x - n / 2, y - n / 2)
    alfa = np.clip((40 - r) / 6 + 0.5, 0, 1).astype(np.float32)
    alfa[5, 5] = 1.0  # mota de 1 px
    alfa[10:12, 100:102] = 1.0  # mota de 2 px
    alfa[100:106, 10:16] = 1.0  # cuadro de 6 px, se conserva
    return rgb, alfa


def test_v13_alfa_binario_para_dtf(tmp_path):
    rgb, alfa = _recorte_suave()
    ajustes = ExportSettings(alfa_dtf=True)
    ruta = save(compose(rgb, alfa, ajustes), tmp_path / "dtf.png", ajustes)
    with Image.open(ruta) as imagen:
        assert set(np.unique(np.asarray(imagen)[..., 3])) <= {0, 255}


def test_v14_contraer_aleja_lo_opaco_del_borde():
    import cv2

    rgb, alfa = _recorte_suave()
    for n in (1, 3):
        salida = compose(rgb, alfa, ExportSettings(alfa_dtf=True, contraer_px=n, motas_mm=0))
        binario = (alfa >= 0.5).astype(np.uint8)
        distancia = cv2.distanceTransform(binario, cv2.DIST_L1, 3)
        assert (distancia[salida[..., 3] == 255] > n).all()


def test_v15_quita_motas_menores_que_el_minimo():
    rgb, alfa = _recorte_suave()
    salida = compose(rgb, alfa, ExportSettings(alfa_dtf=True, contraer_px=0, dpi=300))
    assert salida[5, 5, 3] == 0 and (salida[10:12, 100:102, 3] == 0).all()
    assert (salida[100:106, 10:16, 3] == 255).all()


def test_v16_sin_dtf_la_salida_no_cambia():
    rgb, alfa = _recorte_suave()
    esperado = np.dstack([rgb, np.clip(alfa * 255.0 + 0.5, 0, 255).astype(np.uint8)])
    np.testing.assert_array_equal(compose(rgb, alfa, ExportSettings()), esperado)


def test_dtf_no_aplica_con_fondo_opaco_ni_jpg():
    rgb, alfa = _recorte_suave()
    for ajustes in (ExportSettings(alfa_dtf=True, fondo=Fondo.BLANCO), ExportSettings(alfa_dtf=True, formato="jpg")):
        base = ExportSettings(fondo=ajustes.fondo, formato=ajustes.formato)
        np.testing.assert_array_equal(compose(rgb, alfa, ajustes), compose(rgb, alfa, base))


def test_informe_de_semitransparentes():
    rgb, alfa = _recorte_suave()
    informe = {}
    compose(rgb, alfa, ExportSettings(alfa_dtf=True), informe)
    alfa8 = np.clip(alfa * 255.0 + 0.5, 0, 255).astype(np.uint8)
    assert informe["semitransparentes"] == int(((alfa8 > 0) & (alfa8 < 255)).sum()) > 0


@pytest.mark.parametrize(
    "cambio", [{"umbral_alfa": 0}, {"umbral_alfa": 1}, {"contraer_px": 6}, {"contraer_px": -1}, {"motas_mm": 1.5}]
)
def test_rangos_de_dtf(cambio):
    with pytest.raises(ValueError):
        ExportSettings(**cambio)


# --- ruta definitiva y guardado atómico ---


@pytest.mark.parametrize(
    ("pedida", "formato", "esperada"),
    [
        ("foto.png", "png", "foto.png"),
        ("foto.PNG", "png", "foto.PNG"),
        ("foto.jpeg", "jpg", "foto.jpeg"),
        ("foto.webp", "png", "foto.png"),
        ("foto", "png", "foto.png"),
        ("diseño.v2", "png", "diseño.v2.png"),
        ("logo.final", "svg", "logo.final.svg"),
        ("logo.png", "svg", "logo.svg"),
    ],
)
def test_ruta_definitiva(tmp_path, pedida, formato, esperada):
    from image_studio.core.export import ruta_definitiva

    assert ruta_definitiva(tmp_path / pedida, formato) == tmp_path / esperada


def test_un_fallo_al_escribir_deja_el_archivo_anterior_intacto(tmp_path):
    from image_studio.core.export import guardar_atomico

    destino = tmp_path / "salida.png"
    destino.write_bytes(b"anterior")

    def escribir_a_medias(temporal):
        temporal.write_bytes(b"a medi")
        raise OSError(28, "No space left on device")

    with pytest.raises(OSError):
        guardar_atomico(destino, escribir_a_medias)
    assert destino.read_bytes() == b"anterior"
    assert list(tmp_path.iterdir()) == [destino]  # sin temporales


def test_cancelar_antes_de_reemplazar_no_toca_el_destino(tmp_path):
    from image_studio.core.export import ExportacionCancelada, guardar_atomico

    destino = tmp_path / "salida.png"
    destino.write_bytes(b"anterior")
    with pytest.raises(ExportacionCancelada):
        guardar_atomico(destino, lambda t: t.write_bytes(b"nuevo"), cancelado=lambda: True)
    assert destino.read_bytes() == b"anterior" and list(tmp_path.iterdir()) == [destino]


def test_save_reemplaza_el_archivo_completo(tmp_path):
    destino = tmp_path / "salida.png"
    destino.write_bytes(b"viejo")
    ruta = save(compose(*_rojo_con_cuadro(), ExportSettings()), destino, ExportSettings())
    assert ruta == destino and Image.open(ruta).size == (10, 10)
    assert list(tmp_path.iterdir()) == [destino]


def test_save_respeta_jpeg(tmp_path):
    ruta = save(compose(*_rojo_con_cuadro(), ExportSettings(formato="jpg")), tmp_path / "a.jpeg", ExportSettings(formato="jpg"))
    assert ruta.name == "a.jpeg" and Image.open(ruta).format == "JPEG"


@pytest.mark.parametrize(("formato", "limite", "nombre"), [("webp", 16383, "WebP"), ("jpg", 65500, "JPG")])
def test_un_formato_con_limite_de_tamano_lo_dice_antes_de_escribir(tmp_path, formato, limite, nombre):
    destino = tmp_path / f"larga.{formato}"
    destino.write_bytes(b"anterior")
    ajustes = ExportSettings(formato=formato)
    with pytest.raises(OSError, match=f"{nombre} admite hasta {limite} px por lado y la imagen mide {limite + 1}x2"):
        save(np.zeros((2, limite + 1, 3), np.uint8), destino, ajustes)
    assert destino.read_bytes() == b"anterior"
    save(np.zeros((2, limite, 3), np.uint8), destino, ajustes)
    with Image.open(destino) as imagen:
        assert imagen.size == (limite, 2)
