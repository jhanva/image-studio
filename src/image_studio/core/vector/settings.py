"""Parámetros de la herramienta Vectorizar (spec-vectorizar 3.4)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields

_RANGOS: dict[str, tuple[float, float]] = {
    "tolerancia": (0.0, 50.0),
    "colores": (2, 16),
    "suavizado": (0.3, 3.0),
    "quitar_manchas": (0.0, 400.0),
    "esquinas": (0.0, 180.0),
    "precision": (0.1, 3.0),
}


@dataclass(frozen=True)
class VectorSettings:
    limpiar: bool = True
    quitar_fondo: bool = True
    fondo_interior: bool = False
    tolerancia: float = 8.0
    colores: int = 6
    suavizado: float = 1.0
    quitar_manchas: float = 16.0
    esquinas: float = 95.0
    precision: float = 0.5

    def __post_init__(self) -> None:
        for nombre, (minimo, maximo) in _RANGOS.items():
            valor = getattr(self, nombre)
            if isinstance(valor, bool) or not minimo <= valor <= maximo:
                raise ValueError(f"{nombre} debe estar entre {minimo} y {maximo}")
        if int(self.colores) != self.colores:
            raise ValueError("colores debe ser entero")
        object.__setattr__(self, "colores", int(self.colores))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, datos: dict) -> VectorSettings:
        """Ignora claves desconocidas; un valor inválido lanza ValueError."""
        conocidos = {f.name for f in fields(cls)}
        try:
            return cls(**{k: v for k, v in datos.items() if k in conocidos})
        except TypeError as exc:
            raise ValueError(str(exc)) from exc
