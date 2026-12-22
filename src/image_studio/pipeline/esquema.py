"""Campos de una receta: qué se acepta, cómo se valida y cómo se describe (spec-agente 4)."""

from __future__ import annotations

import difflib
import math
from collections.abc import Mapping
from dataclasses import MISSING, dataclass, field, fields
from enum import Enum


class RecetaInvalida(ValueError):
    """La receta o los argumentos no sirven. `donde` señala el campo, por ejemplo `pasos[1].angulo`."""

    def __init__(self, mensaje: str, donde: str = ""):
        super().__init__(mensaje)
        self.donde = donde


def unir(donde: str, clave: str) -> str:
    return f"{donde}.{clave}" if donde else clave


def _sugerencia(clave: str, validas) -> str:
    validas = sorted(validas)
    parecidas = difflib.get_close_matches(str(clave), validas, 1)
    return f"¿Querías decir '{parecidas[0]}'?" if parecidas else f"Se acepta: {', '.join(validas)}"


@dataclass(frozen=True)
class Campo:
    """Un dato de la receta.

    Tipos: texto, opcion, booleano, entero, numero, color, colores, punto, puntos, zona, zonas,
    objeto (con `campos`), lista (objetos con `campos`), mapa (de `valores` a objetos o valores) y
    cualquiera (se valida aparte).
    Las posiciones van en fracciones de 0 a 1.
    """

    tipo: str
    inicial: object = None
    minimo: float | None = None
    maximo: float | None = None
    valores: tuple[str, ...] = ()
    campos: Mapping[str, Campo] = field(default_factory=dict)
    obligatorio: bool = False
    parcial: bool = False
    """En un objeto: devuelve solo lo que se escribió, sin completar con los valores iniciales."""
    ayuda: str = ""

    def leer(self, valor, donde: str):
        if valor is None and self.inicial is None and not self.obligatorio:
            return None
        return getattr(self, f"_leer_{self.tipo}")(valor, donde)

    @staticmethod
    def _leer_cualquiera(valor, donde):
        return valor

    # --- escalares ---

    def _leer_texto(self, valor, donde):
        if not isinstance(valor, str) or not valor.strip():
            raise RecetaInvalida("Debe ser un texto", donde)
        return valor

    def _leer_opcion(self, valor, donde):
        if not isinstance(valor, str) or valor not in self.valores:
            raise RecetaInvalida(f"Valor no admitido: {valor!r}. {_sugerencia(valor, self.valores)}", donde)
        return valor

    def _leer_booleano(self, valor, donde):
        if not isinstance(valor, bool):
            raise RecetaInvalida("Debe ser true o false", donde)
        return valor

    def _leer_entero(self, valor, donde):
        if isinstance(valor, bool) or not isinstance(valor, int):
            raise RecetaInvalida("Debe ser un número entero", donde)
        self._exigir_rango(valor, donde)
        return valor

    def _leer_numero(self, valor, donde):
        if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
            raise RecetaInvalida("Debe ser un número", donde)
        self._exigir_rango(valor, donde)
        return float(valor)

    def _exigir_rango(self, valor, donde):
        bajo = self.minimo is not None and valor < self.minimo
        alto = self.maximo is not None and valor > self.maximo
        if bajo or alto:
            if self.maximo is None:
                raise RecetaInvalida(f"Debe ser {self.minimo:g} o más", donde)
            raise RecetaInvalida(f"Debe estar entre {self.minimo:g} y {self.maximo:g}", donde)

    # --- colores y posiciones ---

    def _leer_color(self, valor, donde):
        valido = isinstance(valor, list) and len(valor) == 3
        if not valido or any(isinstance(c, bool) or not isinstance(c, int) or not 0 <= c <= 255 for c in valor):
            raise RecetaInvalida("Un color son tres enteros de 0 a 255: [rojo, verde, azul]", donde)
        return tuple(valor)

    def _leer_colores(self, valor, donde):
        return tuple(self._leer_color(v, f"{donde}[{i}]") for i, v in enumerate(self._una_lista(valor, donde)))

    def _leer_punto(self, valor, donde):
        return self._fracciones(valor, 2, "Un punto es [x, y] en fracciones de 0 a 1", donde)

    def _leer_puntos(self, valor, donde):
        puntos = tuple(self._leer_punto(v, f"{donde}[{i}]") for i, v in enumerate(self._una_lista(valor, donde)))
        if self.minimo is not None and len(puntos) < self.minimo:
            raise RecetaInvalida(f"Hacen falta al menos {self.minimo:g} puntos", donde)
        if self.maximo is not None and len(puntos) > self.maximo:
            raise RecetaInvalida(f"Se admiten como máximo {self.maximo:g} puntos", donde)
        return puntos

    def _leer_zona(self, valor, donde):
        texto = "Una zona es [x0, y0, x1, y1] en fracciones de 0 a 1"
        x0, y0, x1, y1 = zona = self._fracciones(valor, 4, texto, donde)
        if x0 >= x1 or y0 >= y1:
            raise RecetaInvalida(f"{texto}, con x0 menor que x1 e y0 menor que y1", donde)
        return zona

    def _leer_zonas(self, valor, donde):
        return tuple(self._leer_zona(v, f"{donde}[{i}]") for i, v in enumerate(self._una_lista(valor, donde)))

    @staticmethod
    def _una_lista(valor, donde) -> list:
        if not isinstance(valor, list):
            raise RecetaInvalida("Debe ser una lista", donde)
        return valor

    @staticmethod
    def _fracciones(valor, cuantas: int, texto: str, donde) -> tuple[float, ...]:
        if not isinstance(valor, list) or len(valor) != cuantas:
            raise RecetaInvalida(texto, donde)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1 for v in valor):
            raise RecetaInvalida(texto, donde)
        return tuple(float(v) for v in valor)

    # --- compuestos ---

    def _leer_objeto(self, valor, donde):
        return leer_objeto(self.campos, valor, donde, completar=not self.parcial)

    def _leer_lista(self, valor, donde):
        return tuple(leer_objeto(self.campos, v, f"{donde}[{i}]") for i, v in enumerate(self._una_lista(valor, donde)))

    def _leer_mapa(self, valor, donde):
        if not isinstance(valor, dict):
            raise RecetaInvalida("Debe ser un objeto", donde)
        for clave in valor:
            if self.valores and clave not in self.valores:
                raise RecetaInvalida(f"Clave desconocida: {clave!r}. {_sugerencia(clave, self.valores)}", unir(donde, clave))
        contenido = self.campos.get("*")
        if contenido is not None:  # los valores son escalares, con claves libres
            return {k: contenido.leer(v, unir(donde, k)) for k, v in valor.items()}
        return {k: leer_objeto(self.campos, v, unir(donde, k), completar=not self.parcial) for k, v in valor.items()}

    # --- descripción ---

    def describir(self) -> dict:
        datos: dict = {"tipo": self.tipo}
        if self.obligatorio:
            datos["obligatorio"] = True
        elif self.tipo not in ("objeto", "lista", "mapa"):
            datos["inicial"] = _en_json(self.inicial)
        for nombre in ("minimo", "maximo"):
            if getattr(self, nombre) is not None:
                datos[nombre] = getattr(self, nombre)
        if self.valores:
            datos["valores"] = list(self.valores)
        if self.ayuda:
            datos["ayuda"] = self.ayuda
        if self.campos:
            datos["campos"] = describir_campos(self.campos)
        return datos


def leer_objeto(campos: Mapping[str, Campo], datos, donde: str, completar: bool = True) -> dict:
    """Lee un objeto JSON. Una clave desconocida es un error: un nombre mal escrito nunca se ignora."""
    if not isinstance(datos, dict):
        raise RecetaInvalida("Debe ser un objeto", donde)
    for clave in datos:
        if clave not in campos:
            raise RecetaInvalida(f"Clave desconocida: {clave!r}. {_sugerencia(clave, campos)}", unir(donde, clave))
    leido = {}
    for nombre, campo in campos.items():
        if nombre in datos:
            leido[nombre] = campo.leer(datos[nombre], unir(donde, nombre))
        elif campo.obligatorio:
            raise RecetaInvalida(f"Falta '{nombre}'", unir(donde, nombre))
        elif completar:
            leido[nombre] = campo.inicial
    return leido


def describir_campos(campos: Mapping[str, Campo]) -> dict:
    return {nombre: campo.describir() for nombre, campo in campos.items()}


def _en_json(valor):
    if isinstance(valor, Enum):
        return valor.value
    if isinstance(valor, tuple):
        return [_en_json(v) for v in valor]
    return valor


def campos_de(clase, rangos: Mapping[str, tuple] | None = None, valores: Mapping[str, tuple] | None = None) -> dict:
    """Un Campo por cada campo de una clase de ajustes, según su valor inicial.

    Un ajuste nuevo de la app queda disponible en las recetas sin escribir nada más.
    """
    rangos, valores = rangos or {}, valores or {}
    campos = {}
    for f in fields(clase):
        inicial = f.default
        if inicial is MISSING:
            raise TypeError(f"{clase.__name__}.{f.name} no tiene valor inicial")
        minimo, maximo = rangos.get(f.name, (None, None))
        if f.name in valores:
            campos[f.name] = Campo("opcion", inicial, valores=tuple(valores[f.name]))
        elif isinstance(inicial, Enum):
            campos[f.name] = Campo("opcion", inicial.value, valores=tuple(m.value for m in type(inicial)))
        elif isinstance(inicial, bool):
            campos[f.name] = Campo("booleano", inicial)
        elif isinstance(inicial, int) or (inicial is None and "int" in str(f.type)):
            campos[f.name] = Campo("entero", inicial, minimo, maximo)
        elif isinstance(inicial, float):
            campos[f.name] = Campo("numero", inicial, minimo, maximo)
        elif isinstance(inicial, tuple):
            campos[f.name] = Campo("color" if len(inicial) == 3 else "colores", inicial)
        else:
            raise TypeError(f"{clase.__name__}.{f.name}: tipo sin campo de receta")
    return campos
