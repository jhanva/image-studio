"""Genera src/image_studio/core/halftone/_ruido_azul.py con la baldosa de ruido azul ya calculada.

La baldosa de 128x128 (semilla 0) es determinista y tarda unos 2 s en calcularse con numpy; la
app la carga desde este módulo en lugar de calcularla.

Uso: .\\.venv\\Scripts\\python.exe -X utf8 scripts\\generar_ruido_azul.py
"""

from __future__ import annotations

import base64
import textwrap
import zlib
from pathlib import Path

from image_studio.core.halftone.noise import generate_blue_noise

LADO = 128
DESTINO = Path(__file__).resolve().parents[1] / "src" / "image_studio" / "core" / "halftone" / "_ruido_azul.py"


def main() -> None:
    rangos = generate_blue_noise(LADO, 0).astype("<u2")
    datos = base64.b64encode(zlib.compress(rangos.tobytes(), 9)).decode("ascii")
    lineas = "\n".join(f'    "{trozo}"' for trozo in textwrap.wrap(datos, 92))
    DESTINO.write_text(
        '"""Baldosa de ruido azul de 128x128, semilla 0 (generado por scripts/generar_ruido_azul.py).\n\n'
        "Rangos 0..16383 en uint16 little-endian, comprimidos con zlib y en base64. No editar a mano.\n"
        '"""\n\n'
        f"LADO = {LADO}\n"
        "DATOS = (\n"
        f"{lineas}\n"
        ")\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"{DESTINO} ({DESTINO.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
