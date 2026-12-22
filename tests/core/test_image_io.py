import struct
import zlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageCms

from image_studio.core.image_io import ImageLoadError, load_image, load_thumbnail, tamano_imagen


def test_carga_png_rgb(escribir_png, tmp_path):
    doc = load_image(escribir_png(tmp_path / "a.png", ancho=20, alto=10))
    assert doc.rgb.shape == (10, 20, 3)
    assert doc.rgb.dtype == np.uint8
    assert doc.alpha is None
    assert doc.size == (20, 10)


def test_conserva_alfa_existente(tmp_path):
    ruta = tmp_path / "alfa.png"
    Image.new("RGBA", (4, 4), (10, 20, 30, 128)).save(ruta)
    doc = load_image(ruta)
    assert doc.alpha.dtype == np.float32
    assert doc.alpha[0, 0] == pytest.approx(128 / 255)
    assert tuple(doc.rgb[0, 0]) == (10, 20, 30)


def test_aplica_orientacion_exif(tmp_path):
    ruta = tmp_path / "rotada.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (20, 10)).save(ruta, exif=exif)
    assert load_image(ruta).rgb.shape == (20, 10, 3)


def test_ruta_con_tildes_y_enie(escribir_png, tmp_path):
    doc = load_image(escribir_png(tmp_path / "canción ñandú.png"))
    assert doc.path.name == "canción ñandú.png"


def test_convierte_cmyk(tmp_path):
    ruta = tmp_path / "cmyk.jpg"
    Image.new("CMYK", (8, 8), (0, 0, 0, 0)).save(ruta)
    assert load_image(ruta).rgb.shape == (8, 8, 3)


def test_convierte_png_de_16_bits(tmp_path):
    ruta = tmp_path / "gris16.png"
    Image.new("I;16", (4, 4), 65535).save(ruta)
    doc = load_image(ruta)
    assert doc.rgb.shape == (4, 4, 3)
    assert (doc.rgb == 255).all()


def test_lee_dpi(tmp_path):
    ruta = tmp_path / "dpi.png"
    Image.new("RGB", (4, 4)).save(ruta, dpi=(300, 300))
    assert load_image(ruta).dpi == pytest.approx((300, 300), abs=0.01)


def test_archivo_corrupto(tmp_path):
    ruta = tmp_path / "roto.png"
    ruta.write_bytes(b"no es una imagen")
    with pytest.raises(ImageLoadError, match="roto.png"):
        load_image(ruta)


def test_formato_no_soportado(tmp_path):
    with pytest.raises(ImageLoadError, match="Formato no soportado"):
        load_image(tmp_path / "animacion.gif")


_PERFIL_CMYK = Path(r"C:\Windows\System32\spool\drivers\color\RSWOP.icm")


@pytest.mark.skipif(not _PERFIL_CMYK.exists(), reason="sin el perfil CMYK de Windows")
def test_cmyk_con_perfil_se_convierte_con_el_y_no_lo_arrastra(tmp_path):
    ruta = tmp_path / "cmyk_perfil.jpg"
    Image.new("CMYK", (8, 8), (0, 255, 255, 0)).save(ruta, icc_profile=_PERFIL_CMYK.read_bytes())
    doc = load_image(ruta)
    # El perfil CMYK no puede acompañar a píxeles RGB: se convierte a sRGB y se descarta.
    assert doc.icc_profile is None
    r, g, b = (int(c) for c in doc.rgb[0, 0])
    assert r > 180 and g < 80 and b < 80  # rojo de imprenta, no el rosa de la conversión ingenua


def test_conserva_un_perfil_rgb(tmp_path):
    ruta = tmp_path / "srgb.png"
    perfil = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    Image.new("RGB", (4, 4), (10, 20, 30)).save(ruta, icc_profile=perfil)
    doc = load_image(ruta)
    assert doc.icc_profile == perfil
    assert tuple(doc.rgb[0, 0]) == (10, 20, 30)


def test_descarta_un_perfil_ilegible(tmp_path):
    ruta = tmp_path / "perfil_roto.png"
    Image.new("RGB", (4, 4)).save(ruta, icc_profile=b"no es un perfil")
    assert load_image(ruta).icc_profile is None


def test_no_hay_techo_de_tamano():
    # El límite de Pillow (178 MP) rechazaba diseños de DTF reales de 195 MP.
    assert Image.MAX_IMAGE_PIXELS is None


def test_sin_memoria_da_un_error_claro(tmp_path, monkeypatch):
    ruta = tmp_path / "enorme.png"
    Image.new("RGB", (10, 10)).save(ruta)

    def sin_memoria(self):
        raise MemoryError

    monkeypatch.setattr(Image.Image, "load", sin_memoria)
    monkeypatch.setattr("PIL.ImageFile.ImageFile.load", sin_memoria)
    with pytest.raises(ImageLoadError, match="memoria"):
        load_image(ruta)


# --- PNG con un color transparente (tRNS) en vez de canal alfa ---


def _trozo(tipo: bytes, datos: bytes) -> bytes:
    return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos))


def _png(ruta: Path, tipo: int, bits: int, ancho: int, fila: bytes, clave: bytes) -> Path:
    """PNG de una fila escrito a mano: Pillow no guarda todas estas profundidades."""
    ruta.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + _trozo(b"IHDR", struct.pack(">IIBBBBB", ancho, 1, bits, tipo, 0, 0, 0))
        + _trozo(b"tRNS", clave)
        + _trozo(b"IDAT", zlib.compress(b"\0" + fila))
        + _trozo(b"IEND", b"")
    )
    return ruta


@pytest.mark.parametrize(
    ("tipo", "bits", "fila", "clave"),
    [
        (2, 8, bytes([255, 0, 0, 255, 0, 1]), (255, 0, 0)),
        (2, 16, struct.pack(">6H", 0x1234, 0, 0, 0x5678, 0, 0), (0x1234, 0, 0)),
        (0, 8, bytes([200, 201]), (200,)),
        (0, 4, bytes([0xA3]), (0xA,)),
        (0, 2, bytes([0b10010000]), (0b10,)),
        (0, 1, bytes([0b10000000]), (1,)),
        (0, 16, struct.pack(">2H", 60000, 60001), (60000,)),
    ],
    ids=["rgb8", "rgb16", "gris8", "gris4", "gris2", "gris1", "gris16"],
)
def test_el_color_transparente_de_un_png_es_alfa(tmp_path, tipo, bits, fila, clave):
    doc = load_image(_png(tmp_path / "clave.png", tipo, bits, 2, fila, struct.pack(f">{len(clave)}H", *clave)))
    assert doc.alpha is not None and doc.alpha.dtype == np.float32
    assert doc.alpha.tolist() == [[0.0, 1.0]]


def test_un_color_transparente_que_no_aparece_no_agrega_alfa(tmp_path):
    ruta = tmp_path / "opaca.png"
    Image.new("RGB", (4, 4), (10, 20, 30)).save(ruta, transparency=(1, 2, 3))
    assert load_image(ruta).alpha is None


def test_el_color_transparente_sigue_la_orientacion_exif(tmp_path):
    imagen = Image.new("RGB", (3, 2), (10, 20, 30))
    imagen.putpixel((0, 0), (255, 0, 0))
    exif = Image.Exif()
    exif[0x0112] = 6
    imagen.save(tmp_path / "girada.png", transparency=(255, 0, 0), exif=exif)
    doc = load_image(tmp_path / "girada.png")
    assert doc.alpha.shape == (3, 2) and np.argwhere(doc.alpha == 0).tolist() == [[0, 1]]


# --- TIFF de punto flotante ---


@pytest.mark.parametrize("blanco", [1.0, 255.0, 65535.0, 1e6])
def test_tiff_de_punto_flotante_se_lleva_a_8_bits(tmp_path, blanco):
    ruta = tmp_path / "flotante.tif"
    Image.fromarray(np.array([[0.0, 0.5, 1.0]], np.float32) * np.float32(blanco)).save(ruta)
    assert load_image(ruta).rgb[0, :, 0].tolist() == pytest.approx([0, 128, 255], abs=1)


def test_tiff_flotante_con_valores_fuera_de_rango(tmp_path):
    # Un remuestreo deja valores algo por encima del blanco, y NaN marca píxeles sin dato.
    ruta = tmp_path / "flotante.tif"
    Image.fromarray(np.array([[-0.1, 0.5, 1.1, np.nan, np.inf]], np.float32)).save(ruta)
    assert load_image(ruta).rgb[0, :, 0].tolist() == [0, 128, 255, 0, 255]


@pytest.mark.parametrize("datos", [np.full((8, 8), 0.5, np.float32), np.full((8, 8), 32896, np.uint16)])
def test_miniatura_de_16_bits_y_punto_flotante(tmp_path, datos):
    ruta = tmp_path / "gris.tif"
    Image.fromarray(datos).save(ruta)
    assert load_thumbnail(ruta, 4)[2, 2].tolist() == [128, 128, 128, 255]


# --- archivos dañados ---


def test_un_png_danado_da_un_error_claro(escribir_png_danado, tmp_path):
    ruta = escribir_png_danado(tmp_path / "roto.png")
    for leer in (load_image, lambda r: load_thumbnail(r, 16)):
        with pytest.raises(ImageLoadError, match="No se pudo leer roto.png: el archivo está dañado o incompleto"):
            leer(ruta)
    assert tamano_imagen(ruta) == (8, 8)  # la cabecera está bien


@pytest.mark.parametrize("error", [SyntaxError, EOFError, RuntimeError, struct.error, IndexError])
def test_cualquier_fallo_del_decodificador_es_un_error_de_lectura(tmp_path, monkeypatch, error):
    ruta = tmp_path / "rara.heic"
    ruta.write_bytes(b"x")

    def fallar(*_args, **_kw):
        raise error("detalle interno")

    monkeypatch.setattr(Image, "open", fallar)
    with pytest.raises(ImageLoadError, match="dañado"):
        load_image(ruta)
    with pytest.raises(ImageLoadError, match="dañado"):
        load_thumbnail(ruta, 16)
    assert tamano_imagen(ruta) is None


def test_un_archivo_que_ya_no_existe_se_dice_asi(tmp_path):
    with pytest.raises(ImageLoadError, match="el archivo ya no existe"):
        load_image(tmp_path / "movida.png")
