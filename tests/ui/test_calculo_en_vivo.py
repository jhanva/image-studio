from image_studio.ui.calculo_en_vivo import CalculoEnVivo


class Registro:
    """Funciones falsas: anotan qué se lanzó; la prueba decide cuándo termina cada cálculo."""

    def __init__(self):
        self.lanzados: list[str] = []

    def parcial(self):
        self.lanzados.append("parcial")

    def completo(self):
        self.lanzados.append("completo")


def _vivo(qtbot, espera_ms=40, con_completo=True):
    r = Registro()
    vivo = CalculoEnVivo(r.parcial, r.completo if con_completo else None, espera_ms)
    return vivo, r


def test_un_cambio_con_el_calculo_libre_lanza_de_inmediato(qtbot):
    vivo, r = _vivo(qtbot)
    vivo.cambio()
    assert r.lanzados == ["parcial"] and vivo.ocupado


def test_s29_el_mas_reciente_gana(qtbot):
    vivo, r = _vivo(qtbot, espera_ms=10_000)
    vivo.cambio()
    for _ in range(10):
        vivo.cambio()
    assert r.lanzados == ["parcial"]
    vivo.terminado()
    assert r.lanzados == ["parcial", "parcial"]
    vivo.terminado()
    assert r.lanzados == ["parcial", "parcial"] and not vivo.ocupado


def test_completo_tras_la_espera_sin_cambios(qtbot):
    vivo, r = _vivo(qtbot, espera_ms=40)
    vivo.cambio()
    vivo.terminado()
    qtbot.waitUntil(lambda: r.lanzados == ["parcial", "completo"], timeout=2000)
    vivo.terminado()
    assert not vivo.ocupado


def test_s28_sin_completo_durante_el_gesto(qtbot):
    vivo, r = _vivo(qtbot, espera_ms=40)
    vivo.iniciar_gesto()
    vivo.cambio()
    vivo.terminado()
    qtbot.wait(150)
    assert r.lanzados == ["parcial"]
    vivo.terminar_gesto()
    qtbot.waitUntil(lambda: r.lanzados == ["parcial", "completo"], timeout=2000)


def test_un_cambio_durante_el_completo_lanza_otro_parcial(qtbot):
    vivo, r = _vivo(qtbot, espera_ms=30)
    vivo.cambio()
    vivo.terminado()
    qtbot.waitUntil(lambda: r.lanzados[-1] == "completo", timeout=2000)
    vivo.cambio()
    assert r.lanzados == ["parcial", "completo"]  # ocupado: queda pendiente
    vivo.terminado()
    assert r.lanzados[-1] == "parcial"


def test_un_parcial_que_cubrio_todo_no_pide_completo(qtbot):
    # Con la imagen entera a la vista el parcial ya es el cálculo completo: repetirlo solo compite
    # por la CPU con lo que la persona haga después (cambiar el ancho, exportar).
    vivo, r = _vivo(qtbot, espera_ms=20)
    vivo.cambio()
    vivo.completo_listo()
    vivo.terminado()
    qtbot.wait(100)
    assert r.lanzados == ["parcial"] and not vivo.ocupado


def test_completo_listo_no_descarta_un_cambio_pendiente(qtbot):
    vivo, r = _vivo(qtbot, espera_ms=20)
    vivo.cambio()
    vivo.cambio()  # llegó durante el cálculo: queda pendiente
    vivo.completo_listo()
    vivo.terminado()
    assert r.lanzados == ["parcial", "parcial"]
    vivo.terminado()
    qtbot.waitUntil(lambda: r.lanzados == ["parcial", "parcial", "completo"], timeout=2000)


def test_sin_calculo_completo_el_parcial_es_todo(qtbot):
    vivo, r = _vivo(qtbot, espera_ms=20, con_completo=False)
    vivo.cambio()
    vivo.terminado()
    qtbot.wait(100)
    assert r.lanzados == ["parcial"]


def test_detener_descarta_lo_pendiente(qtbot):
    vivo, r = _vivo(qtbot, espera_ms=20)
    vivo.cambio()
    vivo.cambio()
    vivo.detener()
    vivo.terminado()
    qtbot.wait(100)
    assert r.lanzados == ["parcial"]


def test_gestos_anidados(qtbot):
    vivo, r = _vivo(qtbot, espera_ms=20)
    vivo.iniciar_gesto()
    vivo.iniciar_gesto()
    vivo.cambio()
    vivo.terminado()
    vivo.terminar_gesto()
    qtbot.wait(80)
    assert r.lanzados == ["parcial"]
    vivo.terminar_gesto()
    qtbot.waitUntil(lambda: r.lanzados[-1] == "completo", timeout=2000)
