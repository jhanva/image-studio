"""python -m image_studio [IMAGEN] abre el editor; los comandos de cli.py van a la línea de comandos."""

from __future__ import annotations

import sys

from image_studio.cli import COMANDOS
from image_studio.cli import main as cli_main


def principal(argv: list[str]) -> int:
    if argv and argv[0] in (*COMANDOS, "-h", "--help"):
        return cli_main(argv)
    from image_studio.ui import app

    return app.run(argv)


if __name__ == "__main__":
    raise SystemExit(principal(sys.argv[1:]))
