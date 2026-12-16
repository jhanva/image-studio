import gc
import logging
import threading
import weakref

from image_studio.workers.tasks import ejecutar


def test_devuelve_el_resultado_en_el_hilo_principal(qtbot):
    recibidos, hilos = [], []

    def sumar(a, b):
        hilos.append(threading.current_thread())
        return a + b

    ejecutar(sumar, 2, 3, al_terminar=recibidos.append, al_fallar=recibidos.append)
    qtbot.waitUntil(lambda: recibidos == [5])
    assert hilos[0] is not threading.main_thread()


def test_reporta_el_error(qtbot):
    errores = []

    def fallar():
        raise ValueError("malo")

    ejecutar(fallar, al_terminar=errores.append, al_fallar=errores.append)
    qtbot.waitUntil(lambda: bool(errores))
    assert errores == ["ValueError: malo"]


def test_reporta_avance_antes_del_resultado(qtbot):
    eventos = []

    def contar(hasta, reportar):
        for i in range(1, hasta + 1):
            reportar(i)
        return "listo"

    ejecutar(
        contar,
        3,
        al_terminar=eventos.append,
        al_fallar=eventos.append,
        al_avanzar=eventos.append,
    )
    qtbot.waitUntil(lambda: "listo" in eventos)
    assert eventos == [1, 2, 3, "listo"]


class _Grande:
    """Representa una imagen: solo importa saber si sigue viva."""


def _vivo_tras_la_tarea(qtbot, fallar):
    objeto, hecho = _Grande(), []
    referencia = weakref.ref(objeto)

    def trabajar(_objeto):
        if fallar:
            raise ValueError("malo")
        return 1

    # Los avisos capturan el objeto, como los de la herramienta capturan la sesión o el documento.
    ejecutar(trabajar, objeto, al_terminar=lambda _r, _o=objeto: hecho.append(1),
             al_fallar=lambda _m, _o=objeto: hecho.append(1))
    del objeto
    qtbot.waitUntil(lambda: hecho == [1])
    gc.collect()
    return referencia() is not None


def test_al_terminar_suelta_los_argumentos_y_lo_que_capturan_los_avisos(qtbot):
    assert not _vivo_tras_la_tarea(qtbot, fallar=False)


def test_al_fallar_tambien_los_suelta(qtbot, monkeypatch):
    # El registro de pytest guarda la excepción, y con ella el objeto; el de la app no la guarda.
    monkeypatch.setattr(logging.getLogger("image_studio"), "propagate", False)
    assert not _vivo_tras_la_tarea(qtbot, fallar=True)


def test_la_falta_de_memoria_se_dice_en_espanol():
    from image_studio.core.memoria import MemoriaInsuficiente
    from image_studio.workers.tasks import mensaje_de_error

    assert mensaje_de_error(MemoryError()) == "No hay memoria suficiente para terminar la tarea"
    assert mensaje_de_error(MemoriaInsuficiente("No hay memoria suficiente para x")) == "No hay memoria suficiente para x"
    assert mensaje_de_error(ValueError("y")) == "ValueError: y"
