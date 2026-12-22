import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from image_studio.core.image_io import ImageDoc
from image_studio.engines.hardware import Hardware
from image_studio.pipeline.remove_bg import RemovalResult
from image_studio.pipeline.remover_cache import RemoverCache
from image_studio.pipeline.settings import PipelineSettings


def test_crea_una_vez_por_modelo_y_dispositivo():
    llamadas = []
    cache = RemoverCache(lambda modelo, dispositivo, progreso: llamadas.append((modelo, dispositivo)) or object())
    a = cache.get("birefnet")
    assert cache.get("birefnet") is a
    cache.get("isnet")
    cache.get("birefnet", "cpu")
    assert llamadas == [("birefnet", "auto"), ("isnet", "auto"), ("birefnet", "cpu")]


def test_hilos_simultaneos_cargan_el_modelo_una_sola_vez():
    llamadas = []

    def crear(modelo, dispositivo, progreso):
        llamadas.append(modelo)
        time.sleep(0.05)
        return object()

    cache = RemoverCache(crear)
    resultados = []
    hilos = [threading.Thread(target=lambda: resultados.append(cache.get("birefnet"))) for _ in range(5)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    assert llamadas == ["birefnet"]
    assert len({id(r) for r in resultados}) == 1


RTX_8GB = Hardware("RTX", 8192, 16384, 6)
SIN_GPU = Hardware(None, 0, 8192, 4)


class Removedor:
    def __init__(self, modelo, dispositivo, fallar=False):
        self.modelo, self.dispositivo, self.fallar = modelo, dispositivo, fallar

    def run(self, doc, ajustes, usar_alfa_existente=False):
        if self.fallar:
            raise RuntimeError("CUDA out of memory")
        alfa = np.ones(doc.rgb.shape[:2], np.float32)
        return RemovalResult(doc.rgb, alfa, None, False, "", {"segmentacion": 0.0})


def _doc():
    return ImageDoc(Path("x.png"), np.zeros((8, 8, 3), np.uint8), None, None, None)


def test_automatico_usa_la_eleccion_del_equipo():
    creados = []
    cache = RemoverCache(lambda m, d, p: creados.append((m, d)) or Removedor(m, d), hardware=SIN_GPU)
    resultado = cache.run(_doc(), PipelineSettings())
    assert creados == [("birefnet_lite", "cpu")]
    assert "birefnet_lite en CPU" in resultado.dispositivo


def test_si_la_gpu_falla_repite_en_cpu_y_lo_recuerda():
    creados = []

    def crear(modelo, dispositivo, progreso):
        creados.append((modelo, dispositivo))
        return Removedor(modelo, dispositivo, fallar=dispositivo == "auto")

    cache = RemoverCache(crear, hardware=RTX_8GB)
    resultado = cache.run(_doc(), PipelineSettings())
    assert creados == [("birefnet", "auto"), ("birefnet_lite", "cpu")]
    assert "la GPU no respondió" in resultado.dispositivo
    cache.run(_doc(), PipelineSettings())
    assert creados == [("birefnet", "auto"), ("birefnet_lite", "cpu")]


def test_detecta_el_equipo_una_sola_vez():
    cache = RemoverCache(lambda m, d, p: Removedor(m, d))
    assert cache.hardware is cache.hardware


class RemovedorEnCpu(Removedor):
    """ONNX Runtime pidió CUDA pero la sesión quedó en CPU sin lanzar error."""

    segmentador = SimpleNamespace(proveedor="CPUExecutionProvider")


def test_detecta_la_caida_silenciosa_a_cpu():
    creados = []

    def crear(modelo, dispositivo, progreso):
        creados.append((modelo, dispositivo))
        return RemovedorEnCpu(modelo, dispositivo) if dispositivo == "auto" else Removedor(modelo, dispositivo)

    resultado = RemoverCache(crear, hardware=RTX_8GB).run(_doc(), PipelineSettings())
    assert creados == [("birefnet", "auto"), ("birefnet_lite", "cpu")]
    assert "birefnet_lite en CPU (la GPU no respondió)" == resultado.dispositivo


def test_un_error_que_tambien_ocurre_en_cpu_no_apaga_la_gpu():
    class Roto(Removedor):
        def run(self, doc, ajustes, usar_alfa_existente=False):
            raise MemoryError("sin RAM en el matting")

    cache = RemoverCache(lambda m, d, p: Roto(m, d), hardware=RTX_8GB)
    with pytest.raises(MemoryError):
        cache.run(_doc(), PipelineSettings())
    assert cache.motivo_gpu is None
    assert cache._elegir("auto").dispositivo == "auto"  # sigue eligiendo la GPU


def test_anota_por_que_se_dejo_la_gpu():
    cache = RemoverCache(lambda m, d, p: Removedor(m, d, fallar=d == "auto"), hardware=RTX_8GB)
    cache.run(_doc(), PipelineSettings())
    assert cache.motivo_gpu == "RuntimeError: CUDA out of memory"


class ConSegmentador(Removedor):
    def __init__(self, modelo, dispositivo):
        super().__init__(modelo, dispositivo)
        self.predicciones = []
        self.segmentador = SimpleNamespace(proveedor="CUDAExecutionProvider", predict=self.predicciones.append)


def test_precargar_carga_y_calienta_el_modelo_elegido():
    creados = []
    cache = RemoverCache(lambda m, d, p: creados.append((m, d)) or ConSegmentador(m, d), hardware=RTX_8GB,
                         descargado=lambda modelo: True)
    assert cache.precargar() == "birefnet en GPU (RTX)"
    assert creados == [("birefnet", "auto")]
    assert len(cache.get("birefnet").predicciones) == 1
    cache.run(_doc(), PipelineSettings())
    assert creados == [("birefnet", "auto")]  # el recorte reutiliza lo precargado


def test_precargar_no_descarga_el_modelo():
    cache = RemoverCache(lambda m, d, p: pytest.fail("no debía cargar"), hardware=SIN_GPU,
                         descargado=lambda modelo: False)
    assert cache.precargar() is None


def _cache_para_liberar(creados, inactividad_s=None):
    return RemoverCache(lambda m, d, p: creados.append((m, d)) or Removedor(m, d), hardware=SIN_GPU,
                        inactividad_s=inactividad_s)


def test_liberar_descarga_el_modelo_y_el_siguiente_recorte_lo_carga():
    creados = []
    cache = _cache_para_liberar(creados)
    cache.run(_doc(), PipelineSettings())
    assert cache.cargado and cache.liberar() and not cache.cargado
    cache.run(_doc(), PipelineSettings())
    assert len(creados) == 2 and cache.cargado


def test_no_libera_mientras_un_recorte_lo_usa():
    entro, seguir = threading.Event(), threading.Event()

    class Lento(Removedor):
        def run(self, doc, ajustes, usar_alfa_existente=False):
            entro.set()
            seguir.wait(5)
            return super().run(doc, ajustes, usar_alfa_existente)

    cache = RemoverCache(lambda m, d, p: Lento(m, d), hardware=SIN_GPU, inactividad_s=None)
    hilo = threading.Thread(target=cache.run, args=(_doc(), PipelineSettings()))
    hilo.start()
    assert entro.wait(5)
    assert not cache.liberar() and cache.cargado
    seguir.set()
    hilo.join(5)
    assert cache.liberar()


def test_se_descarga_solo_tras_el_tiempo_sin_uso():
    cache = _cache_para_liberar([], inactividad_s=0.05)
    cache.run(_doc(), PipelineSettings())
    assert cache.cargado
    limite = time.monotonic() + 5
    while cache.cargado and time.monotonic() < limite:
        time.sleep(0.01)
    assert not cache.cargado


def test_usarlo_reinicia_la_cuenta():
    cache = _cache_para_liberar([], inactividad_s=0.3)
    for _ in range(4):
        cache.run(_doc(), PipelineSettings())
        time.sleep(0.1)
    assert cache.cargado


class QueSeSolapa(ConSegmentador):
    """Anota cuántas inferencias corren a la vez: dos juntas no caben en una GPU de 8 GB."""

    def __init__(self, modelo, dispositivo):
        super().__init__(modelo, dispositivo)
        self.activas = self.maximo = self.recortes = 0
        self.dentro = threading.Event()
        self._cuenta = threading.Lock()
        self.segmentador.predict = lambda imagen: self._inferir()

    def _inferir(self):
        with self._cuenta:
            self.activas += 1
            self.maximo = max(self.maximo, self.activas)
        self.dentro.set()
        time.sleep(0.1)
        with self._cuenta:
            self.activas -= 1

    def run(self, doc, ajustes, usar_alfa_existente=False):
        self._inferir()
        self.recortes += 1
        return super().run(doc, ajustes, usar_alfa_existente)


@pytest.mark.parametrize("primero", ["precarga", "recorte"])
def test_la_precarga_y_el_recorte_nunca_infieren_a_la_vez(primero):
    removedor = QueSeSolapa("birefnet", "auto")
    cache = RemoverCache(lambda m, d, p: removedor, hardware=RTX_8GB, descargado=lambda modelo: True)
    resultados = []
    precarga = threading.Thread(target=cache.precargar)
    recorte = threading.Thread(target=lambda: resultados.append(cache.run(_doc(), PipelineSettings())))
    hilos = [precarga, recorte] if primero == "precarga" else [recorte, precarga]
    hilos[0].start()
    assert removedor.dentro.wait(5)
    hilos[1].start()
    for hilo in hilos:
        hilo.join(5)
    assert removedor.maximo == 1 and removedor.recortes == 1
    assert resultados[0].dispositivo == "birefnet en GPU (RTX)" and cache.motivo_gpu is None


def test_la_precarga_no_hace_esperar_si_ya_hay_un_recorte():
    # El recorte en curso ya calienta el modelo: la precarga termina sin repetirlo.
    entro, seguir = threading.Event(), threading.Event()

    class Lento(ConSegmentador):
        def run(self, doc, ajustes, usar_alfa_existente=False):
            entro.set()
            seguir.wait(5)
            return super().run(doc, ajustes, usar_alfa_existente)

    cache = RemoverCache(lambda m, d, p: Lento(m, d), hardware=RTX_8GB, descargado=lambda modelo: True)
    hilo = threading.Thread(target=cache.run, args=(_doc(), PipelineSettings()))
    hilo.start()
    assert entro.wait(5)
    assert cache.precargar() == "birefnet en GPU (RTX)"
    assert cache.get("birefnet").predicciones == []
    seguir.set()
    hilo.join(5)
