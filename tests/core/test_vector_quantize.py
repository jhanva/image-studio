import cv2
import numpy as np
import pytest

from image_studio.core.vector.quantize import apply_palette, clean, kmeans_lab, posterization_warning

COLORES = [(230, 40, 40), (30, 90, 200), (250, 220, 40), (20, 20, 20)]


def _arte(n=300):
    rgb = np.full((n, n, 3), COLORES[3], np.uint8)
    cv2.circle(rgb, (100, 110), 70, COLORES[0], -1)
    cv2.rectangle(rgb, (170, 40), (280, 160), COLORES[1], -1)
    cv2.putText(rgb, "Ab", (60, 270), cv2.FONT_HERSHEY_DUPLEX, 3, COLORES[2], 8)
    return rgb


def _jpeg(rgb, calidad=60):
    ok, datos = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, calidad])
    return cv2.cvtColor(cv2.imdecode(datos, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def _lab(c):
    return cv2.cvtColor(np.array([[c]], np.float32) / 255.0, cv2.COLOR_RGB2LAB)[0, 0]


def test_t2_la_paleta_recupera_los_colores_planos_tras_jpeg():
    rgb = clean(_jpeg(_arte()))
    visible = np.ones(rgb.shape[:2], bool)
    paleta, indices, error = kmeans_lab(rgb, visible, 4)
    assert paleta.shape == (4, 3) and indices.dtype == np.int16
    for color in COLORES:
        de = min(np.linalg.norm(_lab(color) - _lab(p)) for p in paleta)
        assert de < 3.0, (color, de)
    assert error < 6.0


def test_semilla_reproducible_y_transparente_fuera():
    rgb = _arte()
    visible = np.ones(rgb.shape[:2], bool)
    visible[:, :50] = False
    a = kmeans_lab(rgb, visible, 4, semilla=1)
    b = kmeans_lab(rgb, visible, 4, semilla=1)
    np.testing.assert_array_equal(a[0], b[0])
    np.testing.assert_array_equal(a[1], b[1])
    assert (a[1][:, :50] == -1).all() and (a[1][:, 50:] >= 0).all()


def test_menos_colores_distintos_que_los_pedidos():
    rgb = np.zeros((40, 40, 3), np.uint8)
    rgb[:, 20:] = (255, 255, 255)
    paleta, indices, error = kmeans_lab(rgb, np.ones((40, 40), bool), 6)
    assert len(paleta) == 2 and error < 0.01
    assert set(np.unique(indices)) == {0, 1}


def test_fusionar_y_reemplazar():
    indices = np.array([[0, 1, 2, -1]], np.int16)
    paleta = np.array([(10, 10, 10), (20, 20, 20), (30, 30, 30)], np.uint8)
    nuevos, nueva = apply_palette(indices, paleta, reemplazos={2: (200, 0, 0)}, fusiones={1: 0})
    np.testing.assert_array_equal(nuevos, [[0, 0, 1, -1]])
    np.testing.assert_array_equal(nueva, [(10, 10, 10), (200, 0, 0)])


def test_aviso_de_posterizacion():
    rng = np.random.default_rng(0)
    foto = cv2.GaussianBlur(rng.integers(0, 256, (120, 120, 3), dtype=np.uint8), (0, 0), 2)
    visible = np.ones((120, 120), bool)
    _, _, error_foto = kmeans_lab(foto, visible, 6)
    assert posterization_warning(foto, visible, error_foto)
    arte = _arte()
    _, _, error_arte = kmeans_lab(arte, visible[:1, :1].repeat(300, 0).repeat(300, 1), 4)
    assert not posterization_warning(arte, np.ones((300, 300), bool), error_arte)


def test_pedir_mas_colores_no_crea_capas_de_borde():
    grande = np.full((1200, 1200, 3), (245, 245, 240), np.uint8)
    cv2.circle(grande, (400, 600), 300, (220, 40, 40), -1)
    cv2.rectangle(grande, (700, 200), (1100, 1000), (30, 90, 200), -1)
    suave = cv2.resize(grande, (300, 300), interpolation=cv2.INTER_AREA)
    paleta, indices, _ = kmeans_lab(suave, np.ones((300, 300), bool), 6)
    # Solo los tres colores reales: los píxeles de borde se reparten entre ellos.
    assert len(paleta) == 3, paleta


def test_asignar_por_bloques_coincide_con_una_sola_pasada(monkeypatch):
    from image_studio.core.vector import quantize

    rng = np.random.default_rng(3)
    lab = rng.uniform(0, 100, (97, 61, 3)).astype(np.float32)
    visible = rng.random((97, 61)) > 0.2
    centros = rng.uniform(0, 100, (9, 3)).astype(np.float32)
    puntos = lab[visible]
    d2 = ((puntos[:, None, :] - centros[None]) ** 2).sum(2)
    esperado = np.full(visible.shape, -1, np.int16)
    esperado[visible] = d2.argmin(1)
    monkeypatch.setattr(quantize, "_PUNTOS_BLOQUE", 500)  # varios bloques de 8 filas
    indices, error = quantize._asignar(lab, centros, visible)
    np.testing.assert_array_equal(indices, esperado)
    assert error == pytest.approx(float(np.sqrt(d2.min(1)).mean()), rel=1e-5)
    vacio, cero = quantize._asignar(lab, centros, np.zeros_like(visible))
    assert (vacio == -1).all() and cero == 0.0
