"""La carpeta donde un agente prepara un resultado antes de entregarlo (spec-agente 5 y 8)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from image_studio.core.export import guardar_atomico, ruta_definitiva
from image_studio.pipeline.esquema import RecetaInvalida
from image_studio.pipeline.informe import sha256

MARCA = ".image-studio"
INFORME = "informe.json"
_PROPIOS = ("resultado.*", "vista.png", "distancia.png", "detalle-*.png")


class CarpetaTrabajo:
    def __init__(self, ruta: str | Path):
        self.ruta = Path(ruta).resolve()

    def preparar(self, entrada: Path) -> None:
        """Crea la carpeta o comprueba que es de un trabajo anterior: aquí se borran archivos por
        su nombre, así que nunca se usa una con archivos de la persona."""
        if self.ruta.exists() and not self.ruta.is_dir():
            raise RecetaInvalida(f"{self.ruta} es un archivo, no una carpeta", "--trabajo")
        if entrada.resolve().is_relative_to(self.ruta):
            raise RecetaInvalida("La imagen de entrada no puede estar en la carpeta de trabajo", "--trabajo")
        if not (self.ruta / MARCA).exists():
            if self.ruta.exists() and any(self.ruta.iterdir()):
                raise RecetaInvalida("Esa carpeta tiene otros archivos: usa una vacía o que no exista", "--trabajo")
            self.ruta.mkdir(parents=True, exist_ok=True)
            (self.ruta / MARCA).write_text("Carpeta de trabajo de Image Studio\n", encoding="utf-8")

    @property
    def ia(self) -> Path:
        return self.ruta / "ia"

    def retirar_anterior(self) -> None:
        """El informe primero: sin él, un resultado a medias no se puede entregar."""
        (self.ruta / INFORME).unlink(missing_ok=True)
        for patron in _PROPIOS:
            for archivo in self.ruta.glob(patron):
                archivo.unlink()

    def escribir_informe(self, informe: dict) -> None:
        texto = json.dumps(informe, ensure_ascii=False, indent=2)
        guardar_atomico(self.ruta / INFORME, lambda t: t.write_text(texto + "\n", encoding="utf-8", newline="\n"))

    def leer_informe(self) -> dict:
        try:
            return json.loads((self.ruta / INFORME).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RecetaInvalida("Esa carpeta no tiene un resultado terminado", "carpeta") from exc

    def entregar(self, destino: str | Path, reemplazar: bool = False) -> Path:
        """Copia el resultado tal como se revisó. Nunca escribe sobre la imagen original."""
        informe = self.leer_informe()
        resultado, original = Path(informe["resultado"]["archivo"]), Path(informe["entrada"])
        resultado = self.ruta / resultado.name
        if not resultado.is_file() or sha256(resultado) != informe["resultado"]["sha256"]:
            raise RecetaInvalida("El resultado cambió después de procesarlo: vuelve a procesar la receta", "carpeta")
        ruta = ruta_definitiva(Path(destino).resolve(), informe["resultado"]["formato"])
        comprobar_destino(ruta, reemplazar, original)
        return guardar_atomico(ruta, lambda temporal: shutil.copyfile(resultado, temporal))


def comprobar_destino(ruta: Path, reemplazar: bool, original: Path | None = None) -> None:
    if ruta.is_dir():
        raise RecetaInvalida(f"{ruta} es una carpeta", "destino")
    if not ruta.exists():
        return
    if original is not None and original.exists() and ruta.samefile(original):
        raise RecetaInvalida("El destino es la imagen original, que nunca se reemplaza", "destino")
    if not reemplazar:
        raise RecetaInvalida(f"Ya existe {ruta}. Elige otro nombre o usa --reemplazar", "destino")
