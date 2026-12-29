# Modelos de mejora: conversión a ONNX

## Origen

Releases oficiales de `github.com/xinntao/Real-ESRGAN`. La API de GitHub no publica digest para
estos archivos: el tamaño coincide con el publicado y el SHA-256 es el calculado en la primera
descarga (confianza en HTTPS y en la release).

| Archivo | Release | Bytes | SHA-256 |
| --- | --- | --- | --- |
| `RealESRGAN_x4plus_anime_6B.pth` | v0.2.2.4 | 17938799 | `f872d837d3c90ed2e05227bed711af5671a6fd1c9f7d7e91c911a61f155e99da` |
| `RealESRGAN_x4plus.pth` | v0.1.0 | 67040989 | `4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1` |
| `realesrgan-ncnn-vulkan-20220424-windows.zip` (solo referencia) | v0.2.5.0 | 45474481 | `abc02804e17982a3be33675e4d471e91ea374e65b70167abc09e31acb412802d` |

## Licencias

- Real-ESRGAN: BSD-3-Clause, Copyright (c) 2021 Xintao Wang. Al redistribuir los ONNX hay que
  incluir el aviso y el texto de la licencia.
- Los pesos no traen una licencia separada en la release; se asume la del repositorio. Los datos de
  entrenamiento tienen condiciones propias que no se han verificado.
- Arquitectura RRDBNet según BasicSR (Apache-2.0), reescrita en el script sin depender del paquete.
- Real-ESRGAN-ncnn-vulkan: MIT (incluye realsr-ncnn-vulkan, MIT). No se distribuye.

## Salida

Entrada `input` y salida `output`, RGB float32 NCHW, rango nominal 0..1 (la salida no se recorta),
x4, lote, alto y ancho dinámicos, opset 17. Carpeta: `%LOCALAPPDATA%\ImageStudio\prepare-onnx`.

| Archivo | Bytes | SHA-256 |
| --- | --- | --- |
| `dibujo.onnx` | 17939969 | `e5b61615359c54a20bc7cff6309c20ef4d2543a5b19ac54a04fedbebf4868258` |
| `foto.onnx` | 67051644 | `91c54c6bc1edaf9ac7b1f21c7ebd00aad11e93face8a4e086f57e95adc50320c` |

Con torch 2.14.1 y onnx 1.23.0. Otra versión puede cambiar el hash de salida.

## Publicación

La app descarga ambos ONNX al primer uso desde la raíz de
`huggingface.co/jarbey92/image-studio-models`, revisión
`c0b6b5252b5b47eea17d850246da4facf33034e3`, y verifica tamaño y SHA-256 con los valores de la tabla.
El catálogo está en `engines/catalogo_mejorar.py`: otra publicación exige actualizar la revisión y,
si cambian los archivos, sus hashes y tamaños.

## Comandos

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -X utf8 scripts\exportar_mejora_onnx.py
.\.venv\Scripts\python.exe -X utf8 scripts\comparar_mejora.py
```

La comparación requiere el zip de ncnn extraído en `prepare-onnx\ncnn` y los ONNX exportados.
Genera `prepare-onnx\comparacion` (fuera del repositorio) con `informe.json`, las salidas y hojas
visuales etiquetadas.

Casos, todos sintéticos y con los dos modelos:

- 97x131 y 320x240: ncnn contra ONNX en x4.
- Video degradado de 7680x5376: Lanczos a 960x672, x4 a 3840x2688 y Lanczos a 7680x5376. Compara
  ncnn (Vulkan), ONNX con teselas como las de ncnn y el motor de la app (`pipeline.mejorar`,
  intensidad `fuerte`, mosaicos de 200 px con margen de 10 px y fundido de 4 px por lado) usando los pesos locales, sin descarga.
  El fotograma se compone a 640x448, se desenfoca, se comprime en JPEG 35 y se estira con bicúbica.

Las hojas del video muestran vista completa y recortes 1:1 (centro, texto y costura de mosaicos),
con diferencias x8. El umbral de 40 dB de PSNR es un criterio inicial propio (`--psnr-minimo`) y
solo se exige a ncnn contra ONNX en x4: ncnn calcula en fp16. Las métricas en 7680x5376 y las de la
app en el tamaño final son informativas. No hay referencia de verdad: se mide el parecido entre
motores, no la calidad de la restauración.

El motor de la app parte del teselado de ncnn (celdas de 200 px, margen de 10 px, bordes
reflejados) y además funde los mosaicos vecinos: cada uno cubre 4 px más hacia el vecino y en la
banda de 8 px (32 en x4) se mezclan con una rampa lineal. La salida del margen se descarta siempre.
La banda es angosta porque promediar mosaicos borra textura. La referencia ONNX de la comparación
no funde: sirve de contraste independiente con ncnn y de "antes" del fundido.

En x4 del fotograma de video se mide en cada costura el salto entre los dos píxeles del corte
(relativo a la mediana de los saltos vecinos; 1 es indistinguible) y la textura (laplaciano medio
en 40 px a cada lado, relativo al resultado sin fundido). Las cifras quedan en `informe.json` y los
recortes etiquetados en `*_costuras.png`.

Con RTX 3050 los casos sintéticos ncnn contra ONNX cumplen salvo `foto` en el fotograma de video x4:
39,97 dB. En un diagnóstico con el mismo ONNX convertido en memoria a fp16 subió a 41,52 dB, así
que la precisión explica parte de la diferencia. ncnn tampoco coincide consigo mismo al cambiar el
tamaño de mosaico (32 o 64 contra 200 px en 97x131: unos 33 dB).
