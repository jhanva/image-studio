"""Convierte los pesos oficiales de Real-ESRGAN a ONNX (RGB float32, NCHW, 0..1, x4).

Los pesos se descargan de las releases oficiales y se verifican por SHA-256. Los
artefactos quedan fuera del repositorio. Procedencia y licencias: docs/modelos-mejora.md.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import urllib.request
from pathlib import Path

import onnx
import torch
from torch import nn
from torch.nn import functional as F

OPSET = 17
RELEASES = "https://github.com/xinntao/Real-ESRGAN/releases/download"
CARPETA = Path(os.environ["LOCALAPPDATA"]) / "ImageStudio" / "prepare-onnx"

# nombre de salida -> (URL oficial, bytes, SHA-256, bloques RRDB)
MODELOS = {
    "dibujo": (
        f"{RELEASES}/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth",
        17938799,
        "f872d837d3c90ed2e05227bed711af5671a6fd1c9f7d7e91c911a61f155e99da",
        6,
    ),
    "foto": (
        f"{RELEASES}/v0.1.0/RealESRGAN_x4plus.pth",
        67040989,
        "4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1",
        23,
    ),
}


# RRDBNet x4, con los mismos nombres de capa que BasicSR (Apache-2.0).
class BloqueDenso(nn.Module):
    def __init__(self, canales: int = 64, crecimiento: int = 32) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(canales, crecimiento, 3, 1, 1)
        self.conv2 = nn.Conv2d(canales + crecimiento, crecimiento, 3, 1, 1)
        self.conv3 = nn.Conv2d(canales + 2 * crecimiento, crecimiento, 3, 1, 1)
        self.conv4 = nn.Conv2d(canales + 3 * crecimiento, crecimiento, 3, 1, 1)
        self.conv5 = nn.Conv2d(canales + 4 * crecimiento, canales, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(0.2, inplace=True)

    def forward(self, x):
        x1 = self.lrelu(self.conv1(x))
        x2 = self.lrelu(self.conv2(torch.cat((x, x1), 1)))
        x3 = self.lrelu(self.conv3(torch.cat((x, x1, x2), 1)))
        x4 = self.lrelu(self.conv4(torch.cat((x, x1, x2, x3), 1)))
        x5 = self.conv5(torch.cat((x, x1, x2, x3, x4), 1))
        return x5 * 0.2 + x


class RRDB(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.rdb1 = BloqueDenso()
        self.rdb2 = BloqueDenso()
        self.rdb3 = BloqueDenso()

    def forward(self, x):
        return self.rdb3(self.rdb2(self.rdb1(x))) * 0.2 + x


class RRDBNet(nn.Module):
    def __init__(self, bloques: int) -> None:
        super().__init__()
        self.conv_first = nn.Conv2d(3, 64, 3, 1, 1)
        self.body = nn.Sequential(*(RRDB() for _ in range(bloques)))
        self.conv_body = nn.Conv2d(64, 64, 3, 1, 1)
        self.conv_up1 = nn.Conv2d(64, 64, 3, 1, 1)
        self.conv_up2 = nn.Conv2d(64, 64, 3, 1, 1)
        self.conv_hr = nn.Conv2d(64, 64, 3, 1, 1)
        self.conv_last = nn.Conv2d(64, 3, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(0.2, inplace=True)

    def forward(self, x):
        rasgos = self.conv_first(x)
        rasgos = rasgos + self.conv_body(self.body(rasgos))
        rasgos = self.lrelu(self.conv_up1(F.interpolate(rasgos, scale_factor=2, mode="nearest")))
        rasgos = self.lrelu(self.conv_up2(F.interpolate(rasgos, scale_factor=2, mode="nearest")))
        return self.conv_last(self.lrelu(self.conv_hr(rasgos)))


def sha256(ruta: Path) -> str:
    with ruta.open("rb") as archivo:
        return hashlib.file_digest(archivo, "sha256").hexdigest()


def obtener_pesos(url: str, tamano: int, huella: str, carpeta: Path) -> Path:
    ruta = carpeta / url.rsplit("/", 1)[1]
    if not ruta.exists():
        carpeta.mkdir(parents=True, exist_ok=True)
        parcial = ruta.with_suffix(".parcial")
        urllib.request.urlretrieve(url, parcial)
        parcial.replace(ruta)
    if ruta.stat().st_size != tamano or sha256(ruta) != huella:
        raise SystemExit(f"Pesos no coinciden con el hash fijado: {ruta}")
    return ruta


def exportar(nombre: str, destino: Path) -> Path:
    url, tamano, huella, bloques = MODELOS[nombre]
    pesos = obtener_pesos(url, tamano, huella, destino / "pesos")
    estado = torch.load(pesos, map_location="cpu", weights_only=True)
    red = RRDBNet(bloques)
    red.load_state_dict(estado["params_ema" if "params_ema" in estado else "params"], strict=True)
    red.eval()

    salida = destino / f"{nombre}.onnx"
    parcial = destino / f"{nombre}.onnx.parcial"
    torch.onnx.export(
        red,
        torch.zeros(1, 3, 64, 64),
        str(parcial),
        input_names=["input"],
        output_names=["output"],
        dynamic_axes={
            "input": {0: "lote", 2: "alto", 3: "ancho"},
            "output": {0: "lote", 2: "alto_x4", 3: "ancho_x4"},
        },
        opset_version=OPSET,
        dynamo=False,
    )
    onnx.checker.check_model(str(parcial))
    parcial.replace(salida)
    return salida


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destino", type=Path, default=CARPETA)
    destino = parser.parse_args().destino
    for nombre in MODELOS:
        salida = exportar(nombre, destino)
        print(f"{salida} bytes={salida.stat().st_size} sha256={sha256(salida)}")


if __name__ == "__main__":
    main()
