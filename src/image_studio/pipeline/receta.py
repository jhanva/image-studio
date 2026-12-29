"""Receta de un agente: una imagen, los pasos de Editar y una salida (spec-agente 4).

Se valida completa antes de calcular nada. `opciones()` describe el mismo esquema que valida, y los
ajustes salen de las clases de la app, así que no hay una segunda lista que mantener al día.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path

from image_studio import __version__
from image_studio.core.brush import Modo
from image_studio.core.edit.settings import (
    CM_POR_PULGADA,
    GAMAS,
    Gama,
    HueSaturationSettings,
    ResampleMethod,
    Unidad,
)
from image_studio.core.export import FORMATOS_SALIDA, ExportSettings, Fondo
from image_studio.core.halftone.knockout import BLANCO, NEGRO
from image_studio.core.halftone.settings import RANGOS as RANGOS_SEMITONOS
from image_studio.core.halftone.settings import HalftoneSettings, KnockoutMode
from image_studio.core.image_io import FORMATOS_ENTRADA
from image_studio.core.vector.settings import RANGOS as RANGOS_VECTOR
from image_studio.core.vector.settings import VectorSettings
from image_studio.pipeline.esquema import Campo, RecetaInvalida, campos_de, describir_campos, leer_objeto, unir
from image_studio.pipeline.halftone_presets import PRESET_INICIAL, HalftonePresetStore
from image_studio.pipeline.halftone_session import MARGEN_SUJETO_MM, ModoBorrador
from image_studio.pipeline.presets_store import PresetStore
from image_studio.pipeline.settings import MODELOS_SEGMENTACION, PRESET_FONDO, PipelineSettings

ANCHO_MIN_CM = CM_POR_PULGADA
RANGOS_FONDO = {"banda_px": (1, None), "suavizado_px": (0.0, None)}
RANGOS_EXPORTAR = {
    "margen_px": (0, None), "dpi": (1, 9600), "umbral_alfa": (0.01, 0.99), "contraer_px": (0, 5), "motas_mm": (0.0, 1.0),
}

_PUNTOS = Campo("puntos", minimo=1, obligatorio=True, ayuda="Recorrido del pincel; un solo punto es un toque")


@dataclass(frozen=True)
class Paso:
    tipo: str
    datos: dict


@dataclass(frozen=True)
class Receta:
    entrada: Path
    pasos: tuple[Paso, ...]
    salida: Paso
    camiseta: tuple[int, int, int] | None = None
    detalles: tuple[tuple[float, float, float, float], ...] = ()


# --- esquema ---


def esquema_pasos() -> dict[str, dict[str, Campo]]:
    return {
        "quitar_fondo": {
            "preset": Campo("opcion", PRESET_FONDO, valores=tuple(PresetStore().todos())),
            "ajustes": Campo(
                "objeto", {}, parcial=True, ayuda="Cambios sobre el preset",
                campos=campos_de(PipelineSettings, RANGOS_FONDO, {"modelo": MODELOS_SEGMENTACION}),
            ),
            "ia": Campo("booleano", True, ayuda="false: solo los pinceles, sin modelo"),
            "pinceles": Campo("lista", (), campos={
                "modo": Campo("opcion", obligatorio=True, valores=tuple(m.value for m in Modo)),
                "radio_px": Campo("numero", 30.0, 1, 500),
                "dureza": Campo("numero", 80.0, 0, 100),
                "puntos": _PUNTOS,
            }),
        },
        "quitar_tablero": {},
        "mejorar": {
            "tipo": Campo("opcion", "dibujo", valores=("dibujo", "foto")),
            "intensidad": Campo("opcion", "fuerte", valores=("suave", "media", "fuerte"),
                                ayuda="Cuánto se reduce el lado largo antes de reconstruir"),
            "escala": Campo("entero", 1, 1, 4, ayuda="1 (tamaño original), 2 o 4"),
            "ancho": Campo("entero", minimo=1, maximo=100000, ayuda="Ancho final en píxeles; mantiene la proporción"),
            "alto": Campo("entero", minimo=1, maximo=100000, ayuda="Alto final en píxeles; mantiene la proporción"),
        },
        "recortar": {
            "zona": Campo("zona", (0.0, 0.0, 1.0, 1.0)),
            "angulo": Campo("numero", 0.0, -180, 180, ayuda="Grados; positivo gira en sentido horario"),
            "enderezar": Campo("puntos", minimo=2, maximo=2, ayuda="Línea que debe quedar horizontal o vertical"),
            "medida": Campo("objeto", ayuda="Tamaño de impresión; la zona se ajusta a su proporción", campos={
                "ancho": Campo("numero", minimo=0.1, maximo=500, obligatorio=True),
                "alto": Campo("numero", minimo=0.1, maximo=500, obligatorio=True),
                "unidad": Campo("opcion", Unidad.CM.value, valores=(Unidad.CM.value, Unidad.PULGADAS.value)),
                "dpi": Campo("numero", 300.0, 1, 2400),
            }),
        },
        "tono_saturacion": {
            "gamas": Campo("mapa", {}, valores=tuple(g.value for g in GAMAS), campos={
                "tono": Campo("numero", 0.0, -180, 180),
                "saturacion": Campo("numero", 0.0, -100, 100),
                "luminosidad": Campo("numero", 0.0, -100, 100),
            }),
            "rangos": Campo("mapa", {}, valores=tuple(g.value for g in GAMAS if g is not Gama.TODOS), campos={
                "centro": Campo("numero", minimo=0, maximo=360, obligatorio=True),
                "ancho": Campo("numero", minimo=1, maximo=180, obligatorio=True),
            }),
            "colorear": Campo("objeto", campos={
                "tono": Campo("numero", 0.0, 0, 360),
                "saturacion": Campo("numero", 25.0, 0, 100),
                "luminosidad": Campo("numero", 0.0, -100, 100),
            }),
        },
        "tamano": {
            "ancho": Campo("numero", minimo=0.01, maximo=100000, ayuda="Con una sola medida se mantiene la proporción"),
            "alto": Campo("numero", minimo=0.01, maximo=100000),
            "unidad": Campo("opcion", Unidad.PX.value, valores=tuple(u.value for u in Unidad)),
            "dpi": Campo("numero", minimo=1, maximo=9600, ayuda="Sin indicarla, la de la imagen"),
            "remuestrear": Campo("booleano", True, ayuda="false: cambia la resolución y no los píxeles"),
            "metodo": Campo("opcion", ResampleMethod.AUTOMATICO.value, valores=tuple(m.value for m in ResampleMethod)),
        },
    }


def esquema_salidas() -> dict[str, dict[str, Campo]]:
    return {
        "imagen": {
            "ajustes": Campo(
                "objeto", {}, parcial=True, ayuda="alfa_dtf es Preparar para DTF",
                campos=campos_de(ExportSettings, RANGOS_EXPORTAR, {"formato": tuple(FORMATOS_SALIDA)}),
            ),
        },
        "semitonos": {
            "preset": Campo("opcion", PRESET_INICIAL, valores=tuple(HalftonePresetStore().todos())),
            "ajustes": Campo(
                "objeto", {}, parcial=True, ayuda="Cambios sobre el preset",
                campos=campos_de(HalftoneSettings, RANGOS_SEMITONOS),
            ),
            "ancho_cm": Campo("numero", minimo=ANCHO_MIN_CM, maximo=5080, ayuda="Sin indicarlo, el de la imagen a 300 DPI"),
            "proteger_sujeto": Campo("objeto", campos={
                "margen_mm": Campo("numero", 0.0, -MARGEN_SUJETO_MM, MARGEN_SUJETO_MM),
            }),
            "pinceles": Campo("lista", (), campos={
                "modo": Campo("opcion", obligatorio=True, valores=tuple(m.value for m in ModoBorrador)),
                "tamano_cm": Campo("numero", 0.8, 0.1, 7.5),
                "puntos": _PUNTOS,
            }),
        },
        "vector": {
            "formato": Campo("opcion", "png", valores=("png", "svg")),
            "ajustes": Campo("objeto", {}, parcial=True, campos=campos_de(VectorSettings, RANGOS_VECTOR)),
            "ancho_cm": Campo("numero", minimo=ANCHO_MIN_CM, maximo=5080, obligatorio=True),
            "reemplazos": Campo(
                "mapa", {}, campos={"*": Campo("color", obligatorio=True)},
                ayuda="Índice de la paleta del informe al color nuevo: {\"0\": [255, 255, 255]}",
            ),
            "fusiones": Campo(
                "mapa", {}, campos={"*": Campo("entero", minimo=0, obligatorio=True)},
                ayuda="Índice que desaparece al índice que lo absorbe: {\"3\": 1}",
            ),
        },
    }


ESQUEMA_VISTAS = {
    "camiseta": Campo("color", ayuda="Fondo de las vistas. Sin indicarlo: el color que se quita en semitonos, o un tablero"),
    "detalles": Campo("zonas", (), ayuda="Zonas del resultado que se guardan a tamaño real"),
}
_RAIZ = {
    "entrada": Campo("texto", obligatorio=True),
    "pasos": Campo("cualquiera", []),  # los pasos y la salida tienen un esquema por tipo
    "salida": Campo("cualquiera", obligatorio=True),
    "vistas": Campo("objeto", {"camiseta": None, "detalles": ()}, campos=ESQUEMA_VISTAS),
}


def opciones() -> dict:
    """Todo lo que admite una receta, con rangos, valores iniciales y presets."""
    return {
        "version": __version__,
        "posiciones": "fracciones de 0 a 1 de la imagen en ese paso, con el origen arriba a la izquierda",
        "formatos_de_entrada": sorted(FORMATOS_ENTRADA),
        "pasos": {tipo: describir_campos(campos) for tipo, campos in esquema_pasos().items()},
        "salidas": {modo: describir_campos(campos) for modo, campos in esquema_salidas().items()},
        "vistas": describir_campos(ESQUEMA_VISTAS),
        "presets": {
            "quitar_fondo": {n: a.to_dict() for n, a in PresetStore().todos().items()},
            "semitonos": {n: a.to_dict() for n, a in HalftonePresetStore().todos().items()},
        },
    }


# --- lectura ---


def leer_json(ruta: Path):
    def constante(nombre):
        raise RecetaInvalida(f"{nombre} no es un número admitido")

    def sin_repetir(pares):
        datos = dict(pares)
        if len(datos) != len(pares):
            repetida = next(k for i, (k, _) in enumerate(pares) if k in dict(pares[:i]))
            raise RecetaInvalida(f"La clave '{repetida}' está repetida")
        return datos

    try:
        texto = Path(ruta).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise RecetaInvalida(f"No se pudo leer {Path(ruta).name}: debe ser un archivo de texto UTF-8 que exista") from exc
    try:
        return json.loads(texto, parse_constant=constante, object_pairs_hook=sin_repetir)
    except json.JSONDecodeError as exc:
        raise RecetaInvalida(f"{Path(ruta).name} no es un JSON válido (línea {exc.lineno}, columna {exc.colno})") from exc


def leer_receta(ruta: str | Path) -> Receta:
    ruta = Path(ruta)
    return interpretar(leer_json(ruta), ruta.resolve().parent)


def interpretar(datos, carpeta: Path) -> Receta:
    """Valida la receta. Una `entrada` relativa parte de `carpeta`, la del archivo de la receta."""
    datos = leer_objeto(_RAIZ, datos, "")
    entrada = _entrada(datos["entrada"], carpeta)
    pasos = datos["pasos"]
    if not isinstance(pasos, list):
        raise RecetaInvalida("Debe ser una lista", "pasos")
    leidos = tuple(_por_tipo(p, "paso", esquema_pasos(), f"pasos[{i}]") for i, p in enumerate(pasos))
    salida = _por_tipo(datos["salida"], "modo", esquema_salidas(), "salida")
    return Receta(entrada, leidos, salida, datos["vistas"]["camiseta"], datos["vistas"]["detalles"])


def _entrada(valor: str, carpeta: Path) -> Path:
    ruta = Path(valor)
    ruta = ruta if ruta.is_absolute() else carpeta / ruta
    if ruta.is_dir():
        raise RecetaInvalida("Es una carpeta: cada receta procesa una sola imagen", "entrada")
    if not ruta.is_file():
        raise RecetaInvalida(f"No existe el archivo {ruta}", "entrada")
    if ruta.suffix.lower() not in FORMATOS_ENTRADA:
        raise RecetaInvalida(f"Formato no soportado: {ruta.suffix or '(sin extensión)'}", "entrada")
    return ruta


def _por_tipo(datos, clave: str, esquemas: dict[str, dict[str, Campo]], donde: str) -> Paso:
    if not isinstance(datos, dict):
        raise RecetaInvalida("Debe ser un objeto", donde)
    if clave not in datos:
        raise RecetaInvalida(f"Falta '{clave}'. Se acepta: {', '.join(esquemas)}", unir(donde, clave))
    tipo = Campo("opcion", obligatorio=True, valores=tuple(esquemas)).leer(datos[clave], unir(donde, clave))
    leidos = leer_objeto(esquemas[tipo], {k: v for k, v in datos.items() if k != clave}, donde)
    revisar = _REVISIONES.get(tipo)
    if revisar is not None:
        revisar(leidos, donde)
    return Paso(tipo, leidos)


def con_ajustes(base, cambios: dict, donde: str):
    """`base` con los cambios de la receta; lo que la clase de ajustes rechace señala su campo."""
    for nombre, valor in cambios.items():
        inicial = getattr(base, nombre)
        if isinstance(inicial, Fondo):
            valor = Fondo(valor)
        try:
            base = replace(base, **{nombre: valor})
        except (ValueError, TypeError) as exc:
            raise RecetaInvalida(str(exc), unir(donde, nombre)) from exc
    return base


def leer_ajustes_de_carta(ruta: Path | None) -> tuple[HalftoneSettings, tuple[int, int, int]]:
    """Los ajustes de la carta de calibración y el color de la camiseta. Sin imagen, el automático es negro."""
    semitonos = esquema_salidas()["semitonos"]
    campos = {"preset": semitonos["preset"], "ajustes": semitonos["ajustes"], "camiseta": Campo("color")}
    datos = leer_objeto(campos, {} if ruta is None else leer_json(ruta), "")
    ajustes = con_ajustes(HalftonePresetStore().todos()[datos["preset"]], datos["ajustes"], "ajustes")
    fijos = {KnockoutMode.BLANCO: BLANCO, KnockoutMode.ELEGIDO: ajustes.color_elegido}
    return ajustes, datos["camiseta"] or fijos.get(ajustes.knockout, NEGRO)


# --- lo que depende de más de un campo; deja los ajustes de la app ya construidos ---


def _revisar_fondo(datos: dict, donde: str) -> None:
    base = PresetStore().todos()[datos["preset"]]
    datos["ajustes"] = con_ajustes(base, datos["ajustes"], unir(donde, "ajustes"))
    if not datos["ia"] and not datos["pinceles"]:
        raise RecetaInvalida("Sin IA ni pinceles, este paso no hace nada", donde)


def _revisar_mejorar(datos: dict, donde: str) -> None:
    if datos["escala"] == 3:
        raise RecetaInvalida("La escala es 1, 2 o 4", unir(donde, "escala"))
    pedidos = [n for n in ("ancho", "alto") if datos[n] is not None]
    if len(pedidos) + (datos["escala"] != 1) > 1:
        raise RecetaInvalida("Usa una sola: 'escala', 'ancho' o 'alto'", donde)


def _revisar_recorte(datos: dict, donde: str) -> None:
    if datos["enderezar"] is not None and datos["angulo"] != 0:
        raise RecetaInvalida("Usa 'angulo' o 'enderezar', no los dos", unir(donde, "enderezar"))
    if datos["enderezar"] is not None and datos["enderezar"][0] == datos["enderezar"][1]:
        raise RecetaInvalida("La línea necesita dos puntos distintos", unir(donde, "enderezar"))


def _revisar_tono(datos: dict, donde: str) -> None:
    ajustes = HueSaturationSettings()
    for gama, valores in datos["gamas"].items():
        ajustes = ajustes.con_gama(Gama(gama), **valores)
    for gama, rango in datos["rangos"].items():
        ajustes = ajustes.con_rango(Gama(gama), rango["centro"], rango["ancho"])
    if datos["colorear"] is not None:
        c = datos["colorear"]
        ajustes = replace(
            ajustes, colorear=True, colorear_tono=c["tono"], colorear_saturacion=c["saturacion"],
            colorear_luminosidad=c["luminosidad"],
        )
    if ajustes.es_neutro:
        raise RecetaInvalida("Este paso no cambia ningún color", donde)
    datos["ajustes"] = ajustes


def _revisar_tamano(datos: dict, donde: str) -> None:
    medidas = [n for n in ("ancho", "alto") if datos[n] is not None]
    if datos["remuestrear"]:
        if not medidas and datos["dpi"] is None:
            raise RecetaInvalida("Falta 'ancho', 'alto' o 'dpi'", donde)
        if not medidas:
            raise RecetaInvalida("Para cambiar solo la resolución usa \"remuestrear\": false", unir(donde, "dpi"))
        return
    if medidas and datos["unidad"] not in (Unidad.CM.value, Unidad.PULGADAS.value):
        raise RecetaInvalida("Sin remuestrear, la medida va en cm o in", unir(donde, "unidad"))
    if len(medidas) + (datos["dpi"] is not None) != 1:
        raise RecetaInvalida("Sin remuestrear se indica una sola cosa: 'ancho', 'alto' o 'dpi'", donde)


def _revisar_imagen(datos: dict, donde: str) -> None:
    lugar = unir(donde, "ajustes")
    pedidos = datos["ajustes"]
    ajustes = datos["ajustes"] = con_ajustes(ExportSettings(), pedidos, lugar)
    # La ventana deshabilita estos controles; aquí se avisa en vez de ignorarlos.
    if ajustes.alfa_dtf and not ajustes.aplica_dtf:
        raise RecetaInvalida("Preparar para DTF necesita fondo transparente en PNG o WebP", unir(lugar, "alfa_dtf"))
    if "margen_px" in pedidos and not ajustes.recortar:
        raise RecetaInvalida("El margen solo se usa con \"recortar\": true", unir(lugar, "margen_px"))
    if "color" in pedidos and ajustes.fondo is not Fondo.COLOR:
        raise RecetaInvalida("El color solo se usa con \"fondo\": \"color\"", unir(lugar, "color"))
    for nombre in ("umbral_alfa", "contraer_px", "motas_mm"):
        if nombre in pedidos and not ajustes.alfa_dtf:
            raise RecetaInvalida("Solo se usa con \"alfa_dtf\": true", unir(lugar, nombre))


def _revisar_semitonos(datos: dict, donde: str) -> None:
    base = HalftonePresetStore().todos()[datos["preset"]]
    datos["ajustes"] = con_ajustes(base, datos["ajustes"], unir(donde, "ajustes"))


def _revisar_vector(datos: dict, donde: str) -> None:
    datos["ajustes"] = con_ajustes(VectorSettings(), datos["ajustes"], unir(donde, "ajustes"))
    for nombre in ("reemplazos", "fusiones"):
        try:
            datos[nombre] = {int(k): v for k, v in datos[nombre].items()}
        except ValueError as exc:
            raise RecetaInvalida("Las claves son índices de la paleta", unir(donde, nombre)) from exc


_REVISIONES = {
    "quitar_fondo": _revisar_fondo,
    "mejorar": _revisar_mejorar,
    "recortar": _revisar_recorte,
    "tono_saturacion": _revisar_tono,
    "tamano": _revisar_tamano,
    "imagen": _revisar_imagen,
    "semitonos": _revisar_semitonos,
    "vector": _revisar_vector,
}
