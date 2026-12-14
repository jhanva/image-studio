"""Archivos recientes de la pantalla de inicio (spec 10.6)."""

from pathlib import Path

from image_studio.pipeline.recientes import RecentStore


def _archivo(carpeta: Path, nombre: str) -> Path:
    ruta = carpeta / nombre
    ruta.write_bytes(b"x")
    return ruta


def test_el_mas_reciente_primero_sin_repetidos(tmp_path):
    store = RecentStore(tmp_path / "recientes.json")
    a, b = _archivo(tmp_path, "a.png"), _archivo(tmp_path, "ñandú.png")
    store.agregar(a)
    store.agregar(b)
    store.agregar(a)
    assert store.lista() == [a.resolve(), b.resolve()]


def test_maximo_y_olvida_los_que_ya_no_existen(tmp_path):
    store = RecentStore(tmp_path / "recientes.json", maximo=3)
    rutas = [_archivo(tmp_path, f"{i}.png") for i in range(5)]
    for ruta in rutas:
        store.agregar(ruta)
    assert store.lista() == [r.resolve() for r in rutas[:1:-1]]
    rutas[4].unlink()
    assert store.lista() == [rutas[3].resolve(), rutas[2].resolve()]
    assert RecentStore(tmp_path / "recientes.json").lista() == [rutas[3].resolve(), rutas[2].resolve()]


def test_archivo_danado_es_lista_vacia(tmp_path):
    ruta = tmp_path / "recientes.json"
    ruta.write_text("{no es json", encoding="utf-8")
    assert RecentStore(ruta).lista() == []
