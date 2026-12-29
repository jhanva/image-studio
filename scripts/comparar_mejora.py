"""Compara los ONNX de mejora contra realesrgan-ncnn-vulkan 20220424.

Usa solo imágenes sintéticas. Escribe las salidas, las hojas visuales y el informe
fuera del repositorio. El caso "video" es un fotograma degradado de 7680x5376 que se
reduce con Lanczos a 960x672, se amplía x4 (3840x2688) y vuelve con Lanczos a 7680x5376.
Se compara ncnn, ONNX con mosaicos como los de ncnn y el motor de la app, y se miden las costuras
del x4 sin fundido (antes) y con el fundido de la app (después).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

import image_studio.pipeline.mejorar as motor
from image_studio.core.mejorar import LADO_MOSAICO, tamano_entrada
from image_studio.engines.model_manager import create_session
from image_studio.engines.superresolucion import ampliar

CARPETA = Path(os.environ["LOCALAPPDATA"]) / "ImageStudio" / "prepare-onnx"
MARGEN = 10  # prepadding de realesrgan-ncnn-vulkan
MODELOS = {"dibujo": "realesrgan-x4plus-anime", "foto": "realesrgan-x4plus"}
ORIGINAL, ENTRADA = (7680, 5376), (960, 672)  # ancho, alto
ESCENA = (640, 448)  # el fotograma se compone chico para no gastar RAM en float
RECORTE = 384
BANDA = 512


def sintetica_dibujo(ancho: int, alto: int) -> np.ndarray:
    """Colores planos, contornos, texto y degradado (BGR)."""
    azar = np.random.default_rng(7)
    rampa = np.linspace(90, 230, ancho, dtype=np.uint8)
    img = np.dstack([np.tile(rampa, (alto, 1)), np.full((alto, ancho), 200, np.uint8),
                     np.tile(rampa[::-1], (alto, 1))])
    lado = min(ancho, alto)
    for _ in range(14):
        centro = (int(azar.integers(0, ancho)), int(azar.integers(0, alto)))
        radio = int(azar.integers(lado // 20 + 2, lado // 6 + 4))
        color = tuple(int(c) for c in azar.integers(0, 256, 3))
        cv2.circle(img, centro, radio, color, -1, cv2.LINE_AA)
        cv2.circle(img, centro, radio, (20, 20, 20), 2, cv2.LINE_AA)
    for paso in range(8, lado // 2, 12):
        cv2.line(img, (0, alto - paso), (paso, alto), (0, 0, 0), 1, cv2.LINE_AA)
    cv2.putText(img, "Prueba 0123", (ancho // 12, alto // 2), cv2.FONT_HERSHEY_SIMPLEX,
                lado / 320, (15, 15, 15), 2, cv2.LINE_AA)
    return img


def sintetica_foto(ancho: int, alto: int) -> np.ndarray:
    """Sombreado suave, textura, desenfoque, ruido y compresión JPEG (BGR)."""
    azar = np.random.default_rng(11)
    y, x = np.mgrid[0:alto, 0:ancho].astype(np.float32)
    lado = min(ancho, alto)
    img = np.dstack([60 + 120 * x / ancho, 80 + 100 * y / alto, 190 - 110 * x / ancho]).astype(np.float32)
    distancia = np.hypot(x - ancho * 0.55, y - alto * 0.45) / (lado * 0.3)
    esfera = np.clip(1 - distancia**2, 0, 1)[..., None]
    img += esfera * np.array([40, 70, 110], np.float32)
    for escala, fuerza in ((4, 14), (16, 22)):
        chico = azar.normal(0, 1, (alto // escala + 1, ancho // escala + 1)).astype(np.float32)
        img += cv2.resize(chico, (ancho, alto), interpolation=cv2.INTER_CUBIC)[..., None] * fuerza
    img = cv2.GaussianBlur(img, (0, 0), 0.9) + azar.normal(0, 3, img.shape)
    img = np.clip(img, 0, 255).astype(np.uint8)
    _, datos = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 72])
    return cv2.imdecode(datos, cv2.IMREAD_COLOR)


def inferir(sesion: ort.InferenceSession, bgr: np.ndarray, tesela: int) -> np.ndarray:
    """Teselado equivalente al de ncnn: margen de 10 px y bordes reflejados."""
    alto, ancho = bgr.shape[:2]
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    acolchada = np.pad(rgb, ((MARGEN, MARGEN), (MARGEN, MARGEN), (0, 0)), mode="reflect")
    salida = np.empty((alto * 4, ancho * 4, 3), np.uint8)
    for y in range(0, alto, tesela):
        for x in range(0, ancho, tesela):
            h, w = min(tesela, alto - y), min(tesela, ancho - x)
            trozo = acolchada[y : y + h + 2 * MARGEN, x : x + w + 2 * MARGEN]
            tensor = np.ascontiguousarray(trozo.transpose(2, 0, 1)[None])
            res = sesion.run(None, {"input": tensor})[0]
            assert res.shape == (1, 3, tensor.shape[2] * 4, tensor.shape[3] * 4), res.shape
            m = MARGEN * 4
            util = res[0, :, m : m + h * 4, m : m + w * 4].transpose(1, 2, 0)
            salida[y * 4 : (y + h) * 4, x * 4 : (x + w) * 4] = np.clip(util * 255 + 0.5, 0, 255)
    return cv2.cvtColor(salida, cv2.COLOR_RGB2BGR)


def video_degradado(generar) -> np.ndarray:
    """Fotograma de video de baja resolución y bitrate, estirado a 7680x5376 (BGR)."""
    escena = cv2.GaussianBlur(generar(*ESCENA), (0, 0), 0.8)
    _, datos = cv2.imencode(".jpg", escena, [cv2.IMWRITE_JPEG_QUALITY, 35])
    return cv2.resize(cv2.imdecode(datos, cv2.IMREAD_COLOR), ORIGINAL, interpolation=cv2.INTER_CUBIC)


def lanczos(img: np.ndarray, tamano: tuple[int, int]) -> np.ndarray:
    """El mismo remuestreo que usa la app (Pillow)."""
    return np.asarray(Image.fromarray(img).resize(tamano, Image.Resampling.LANCZOS))


def ampliar_app(tipo: str, bgr: np.ndarray, proveedor: str) -> np.ndarray:
    """El motor real de la app: catálogo, caché verificada, sesión propia y pipeline completo."""
    imagen = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    try:
        resultado = motor.mejorar(imagen, tipo=tipo, intensidad="fuerte")
        usados = [s.get_providers()[0] for s in motor._sesiones.values()]
        if proveedor == "CUDAExecutionProvider" and proveedor not in usados:
            raise SystemExit(f"La app usó {usados} en vez de {proveedor}")
    finally:
        motor.liberar_modelos()
    return cv2.cvtColor(np.asarray(resultado), cv2.COLOR_RGB2BGR)


def metricas(a: np.ndarray, b: np.ndarray) -> dict:
    """PSNR, SSIM, MAE y diferencia máxima, por franjas para no duplicar imágenes en float."""
    assert a.shape == b.shape, (a.shape, b.shape)
    alto, borde = a.shape[0], 5  # radio de la ventana del SSIM
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    cuadrados = absolutos = parecido = 0.0
    maximo = 0

    def suave(i):
        return cv2.GaussianBlur(i, (11, 11), 1.5)

    for y in range(0, alto, BANDA):
        arriba, abajo = max(0, y - borde), min(alto, y + BANDA + borde)
        util = slice(y - arriba, min(alto, y + BANDA) - arriba)
        dif = cv2.absdiff(a[arriba:abajo], b[arriba:abajo])[util]
        cuadrados += float(np.sum(dif.astype(np.float32) ** 2, dtype=np.float64))
        absolutos += float(np.sum(dif, dtype=np.float64))
        maximo = max(maximo, int(dif.max()))
        ga, gb = (cv2.cvtColor(i[arriba:abajo], cv2.COLOR_BGR2GRAY).astype(np.float32) for i in (a, b))
        ma, mb = suave(ga), suave(gb)
        va, vb, cov = suave(ga * ga) - ma * ma, suave(gb * gb) - mb * mb, suave(ga * gb) - ma * mb
        mapa = ((2 * ma * mb + c1) * (2 * cov + c2)) / ((ma**2 + mb**2 + c1) * (va + vb + c2))
        parecido += float(np.sum(mapa[util], dtype=np.float64))

    mse = cuadrados / a.size
    psnr = 10 * np.log10(255**2 / mse) if mse else float("inf")
    return {"psnr": round(float(psnr), 2), "ssim": round(parecido / (a.shape[0] * a.shape[1]), 5),
            "mae": round(absolutos / a.size, 4), "max": maximo}


def celda(img: np.ndarray, etiqueta: str) -> np.ndarray:
    escalada = cv2.resize(img, (RECORTE, round(img.shape[0] * RECORTE / img.shape[1])),
                          interpolation=cv2.INTER_AREA)
    barra = np.full((28, RECORTE, 3), 255, np.uint8)
    cv2.putText(barra, etiqueta, (6, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
    return np.vstack([barra, escalada])


def hoja(vistas: dict[str, np.ndarray], diferencias: list[tuple[str, str]],
         centros: dict[str, tuple[int, int]]) -> np.ndarray:
    """Vista completa y recortes 1:1 etiquetados; las diferencias van x8."""
    alto, ancho = next(iter(vistas.values())).shape[:2]
    lado = min(RECORTE, alto, ancho)
    filas = []
    for zona, centro in {"completa": None, **centros}.items():
        if centro is None:
            cortes = vistas
        else:
            x = min(max(centro[0] - lado // 2, 0), ancho - lado)
            y = min(max(centro[1] - lado // 2, 0), alto - lado)
            cortes = {n: i[y : y + lado, x : x + lado] for n, i in vistas.items()}
        celdas = [celda(i, f"{n} - {zona}") for n, i in cortes.items()]
        celdas += [celda(cv2.convertScaleAbs(cv2.absdiff(cortes[a], cortes[b]), alpha=8),
                         f"dif x8 {a}/{b} - {zona}") for a, b in diferencias]
        filas.append(np.hstack(celdas))
    return np.vstack(filas)


def costuras(antes: np.ndarray, despues: np.ndarray, paso: int) -> dict:
    """Salto en el corte y textura alrededor, promediados sobre todas las costuras del x4."""
    filas = []
    for transponer in (False, True):
        grises = [cv2.cvtColor(i, cv2.COLOR_BGR2GRAY).astype(np.float32) for i in (antes, despues)]
        if transponer:
            grises = [g.T for g in grises]
        saltos = [np.abs(np.diff(g, axis=1)).mean(axis=0) for g in grises]
        texturas = [np.abs(2 * g[:, 1:-1] - g[:, :-2] - g[:, 2:]).mean(axis=0) for g in grises]
        for k in range(paso, grises[0].shape[1], paso):
            cerca, lejos = slice(max(0, k - 41), k + 39), slice(max(0, k - 200), k + 200)
            a, d = (s[k - 1] / max(np.median(s[lejos]), 1e-6) for s in saltos)
            textura = texturas[1][cerca].mean() / max(texturas[0][cerca].mean(), 1e-6)
            filas.append((a, d, textura))
    a, d, textura = np.mean(filas, axis=0)
    return {"salto_antes": round(float(a), 3), "salto_despues": round(float(d), 3),
            "textura_despues_antes": round(float(textura), 3), "costuras": len(filas)}


def hoja_costuras(antes: np.ndarray, despues: np.ndarray, paso: int) -> np.ndarray:
    """Recortes del x4 ampliados x4 sin suavizar, centrados en costuras."""
    centros = {"vertical": (paso, paso // 2), "horizontal": (paso // 2, paso),
               "cruce": (paso * 2, paso * 2)}
    filas = []
    for zona, (x, y) in centros.items():
        cortes = {n: i[y - 48 : y + 48, x - 48 : x + 48]
                  for n, i in (("antes", antes), ("despues", despues))}
        cortes["dif x8"] = cv2.convertScaleAbs(cv2.absdiff(cortes["antes"], cortes["despues"]), alpha=8)
        filas.append(np.hstack([
            celda(cv2.resize(i, (RECORTE, RECORTE), interpolation=cv2.INTER_NEAREST), f"{n} - {zona}")
            for n, i in cortes.items()
        ]))
    return np.vstack(filas)


def guardar(ruta: Path, img: np.ndarray) -> None:
    ok, datos = cv2.imencode(".png", img)
    assert ok, ruta
    datos.tofile(ruta)


def ejecutar_ncnn(ejecutable: Path, entrada: Path, salida: Path, modelo: str, tesela: int) -> np.ndarray:
    salida.unlink(missing_ok=True)
    subprocess.run(
        [ejecutable, "-i", entrada, "-o", salida, "-n", modelo,
         "-m", ejecutable.parent / "models", "-s", "4", "-t", str(tesela), "-f", "png"],
        check=True,
    )
    return cv2.imdecode(np.fromfile(salida, np.uint8), cv2.IMREAD_COLOR)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--carpeta", type=Path, default=CARPETA)
    parser.add_argument("--proveedor", choices=("cuda", "cpu"), default="cuda")
    parser.add_argument("--tesela", type=int, default=200)
    parser.add_argument("--psnr-minimo", type=float, default=40.0)
    args = parser.parse_args()

    proveedor = {"cuda": "CUDAExecutionProvider", "cpu": "CPUExecutionProvider"}[args.proveedor]
    salidas = args.carpeta / "comparacion"
    if salidas.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        raise SystemExit("La carpeta de salida debe estar fuera del repositorio")
    salidas.mkdir(parents=True, exist_ok=True)
    ejecutable = args.carpeta / "ncnn" / "realesrgan-ncnn-vulkan.exe"
    assert tamano_entrada(*ORIGINAL, "fuerte") == ENTRADA, tamano_entrada(*ORIGINAL, "fuerte")

    informe = []

    def anotar(caso: str, par: str, a: np.ndarray, b: np.ndarray, exigido: bool) -> None:
        fila = {"caso": caso, "par": par, **metricas(a, b)}
        if exigido:
            fila["cumple"] = bool(fila["psnr"] >= args.psnr_minimo)
        informe.append(fila)
        print(fila)

    for nombre, modelo_ncnn in MODELOS.items():
        # Sesión del camino ONNX directo, creada como la de la app.
        sesion = create_session(args.carpeta / f"{nombre}.onnx", "cpu" if args.proveedor == "cpu" else "auto")
        if sesion.get_providers()[0] != proveedor:
            raise SystemExit(f"{proveedor} no disponible; use --proveedor cpu")
        entrada, salida = sesion.get_inputs()[0], sesion.get_outputs()[0]
        assert entrada.type == salida.type == "tensor(float)", (entrada.type, salida.type)
        assert all(isinstance(d, str) for d in (entrada.shape[2], entrada.shape[3])), entrada.shape

        generar = sintetica_dibujo if nombre == "dibujo" else sintetica_foto
        for ancho, alto in ((97, 131), (320, 240)):
            caso = f"{nombre}_{ancho}x{alto}"
            fuente = generar(ancho, alto)
            rutas = {s: salidas / f"{caso}_{s}.png" for s in ("entrada", "ncnn", "onnx", "hoja")}
            guardar(rutas["entrada"], fuente)
            referencia = ejecutar_ncnn(ejecutable, rutas["entrada"], rutas["ncnn"], modelo_ncnn, args.tesela)
            propia = inferir(sesion, fuente, args.tesela)
            guardar(rutas["onnx"], propia)
            anotar(caso, "ncnn/onnx x4", referencia, propia, True)
            guardar(rutas["hoja"], hoja({"ncnn": referencia, "onnx": propia}, [("ncnn", "onnx")],
                                        {"centro": (ancho * 2, alto * 2)}))

        caso = f"{nombre}_video_{ORIGINAL[0]}x{ORIGINAL[1]}"
        rutas = {s: salidas / f"{caso}_{s}.png" for s in
                 ("original", "entrada", "ncnn_x4", "onnx_x4", "app_x4", "ncnn", "onnx", "app",
                  "hoja", "costuras")}
        fuente = video_degradado(generar)
        guardar(rutas["original"], fuente)
        reducida = lanczos(fuente, ENTRADA)
        guardar(rutas["entrada"], reducida)
        x4_ncnn = ejecutar_ncnn(ejecutable, rutas["entrada"], rutas["ncnn_x4"], modelo_ncnn, args.tesela)
        x4_onnx = inferir(sesion, reducida, args.tesela)
        guardar(rutas["onnx_x4"], x4_onnx)
        anotar(caso, "ncnn/onnx x4", x4_ncnn, x4_onnx, True)
        x4_app = cv2.cvtColor(ampliar(sesion, cv2.cvtColor(reducida, cv2.COLOR_BGR2RGB)), cv2.COLOR_RGB2BGR)
        guardar(rutas["app_x4"], x4_app)
        paso = LADO_MOSAICO * 4
        fila = {"caso": caso, "par": "costuras antes/despues x4", **costuras(x4_onnx, x4_app, paso)}
        informe.append(fila)
        print(fila)
        guardar(rutas["costuras"], hoja_costuras(x4_onnx, x4_app, paso))
        finales = {"ncnn": lanczos(x4_ncnn, ORIGINAL), "onnx": lanczos(x4_onnx, ORIGINAL)}
        del x4_ncnn, x4_onnx, x4_app
        del sesion  # la app carga la suya
        finales["app"] = ampliar_app(nombre, fuente, proveedor)
        for clave, img in finales.items():
            guardar(rutas[clave], img)
        for a, b in (("ncnn", "onnx"), ("ncnn", "app"), ("onnx", "app")):
            anotar(caso, f"{a}/{b} final", finales[a], finales[b], False)
        # Coordenadas en la salida: el texto de la escena y el primer corte entre mosaicos.
        centros = {"centro": (ORIGINAL[0] // 2, ORIGINAL[1] // 2), "texto": (1600, 2600),
                   "costura": (1600, 1600)}
        guardar(rutas["hoja"], hoja({"original": fuente, **finales},
                                    [("ncnn", "onnx"), ("ncnn", "app")], centros))
        del fuente, finales

    (salidas / "informe.json").write_text(json.dumps(informe, indent=2), encoding="utf-8")
    return 0 if all(f.get("cumple", True) for f in informe) else 1


if __name__ == "__main__":
    raise SystemExit(main())
