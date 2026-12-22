# Rendimiento y estabilidad: mediciones

Mediciones de la ronda de estabilización (fases 0 a 8). Solo imágenes sintéticas generadas por
`scripts/bench_estabilidad.py`: degradados, círculos, texto y un fondo transparente con borde
suave, en proporción 4:3. Ninguna foto real.

## Cómo se mide

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\bench_estabilidad.py --mp 2 12 24 48 --json $env:TEMP\bench.json
```

Cada tamaño corre en un proceso propio con la ventana real (sin pantalla). De cada paso se toma el
tiempo total hasta que el resultado está listo y el **bloqueo máximo**: el mayor intervalo en que
el hilo de la interfaz no atendió eventos (un temporizador de 10 ms). Por encima de unos 100 ms la
ventana se siente trabada. El pico de memoria es el *peak working set* del proceso. Las imágenes
van a la carpeta temporal del sistema. Un tamaño que no cabe en la memoria libre se omite.

Equipo: Intel Core i5-10400, 16 GB de RAM, Windows 11, GPU NVIDIA RTX 3050 de 8 GB. Estos pasos no
usan modelos. Durante las tablas de antes y después, en el `.venv` de la medición un `onnxruntime`
de CPU tapaba al de GPU (lo detecta `scripts/verificar_entorno.py`); después se corrigió el
entorno y los modelos se midieron aparte con GPU (sección "Modelos de segmentación con GPU"). La
memoria libre del equipo varió entre corridas (de 8,3 a 4,7 GB), así que los tiempos totales de
48 MP tienen bastante ruido; el bloqueo y la memoria no.

## Bloqueo máximo de la interfaz (ms, antes -> después)

| Paso | 2 MP | 12 MP | 24 MP | 48 MP |
|---|---|---|---|---|
| Abrir | 129 -> 161 | 609 -> 58 | 1261 -> 243 | 2642 -> 82 |
| Pasar a Semitonos | 51 -> 52 | 269 -> 39 | 672 -> 38 | 1106 -> 108 |
| Cambiar el ancho | 44 -> 64 | 206 -> 31 | 508 -> 106 | 902 -> 98 |
| Exportar Semitonos | 162 -> 20 | 874 -> 26 | 2019 -> 42 | 3269 -> 125 |
| Pasar a Vectorizar | 76 -> 70 | 312 -> 46 | 393 -> 61 | 583 -> 42 |
| Exportar SVG | 140 -> 31 | 255 -> 45 | 215 -> 38 | 223 -> 51 |
| Exportar PNG del vector | 916 -> 24 | 1042 -> 28 | 1056 -> 60 | 986 -> 27 |
| Revisar líneas finas del vector | 1260 -> 25 | 1285 -> 25 | 1311 -> 24 | 1305 -> 24 |
| Exportar Editar (PNG con DTF) | 34 -> 23 | 23 -> 23 | 26 -> 27 | 35 -> 35 |
| Abrir otra imagen con Semitonos activo | 197 -> 145 | 977 -> 90 | 2028 -> 166 | 3907 -> 192 |

## Tiempo total (ms, antes -> después)

| Paso | 2 MP | 12 MP | 24 MP | 48 MP |
|---|---|---|---|---|
| Abrir | 129 -> 161 | 609 -> 563 | 1261 -> 1152 | 2642 -> 2399 |
| Pasar a Semitonos | 774 -> 767 | 2320 -> 1087 | 4879 -> 2446 | 7918 -> 7447 |
| Cambiar el ancho | 165 -> 180 | 945 -> 944 | 2168 -> 3107 | 3837 -> 7729 |
| Exportar Semitonos | 163 -> 198 | 875 -> 943 | 2020 -> 2027 | 3270 -> 4512 |
| Pasar a Vectorizar | 3877 -> 3823 | 6389 -> 5381 | 6370 -> 5840 | 6974 -> 6221 |
| Exportar SVG | 140 -> 34 | 255 -> 62 | 215 -> 50 | 224 -> 54 |
| Exportar PNG del vector | 917 -> 697 | 1043 -> 889 | 1057 -> 1036 | 987 -> 845 |
| Revisar líneas finas del vector | 1261 -> 946 | 1285 -> 1088 | 1311 -> 1099 | 1306 -> 1111 |
| Exportar Editar | 206 -> 178 | 946 -> 907 | 1782 -> 1579 | 3201 -> 2979 |
| Abrir otra imagen con Semitonos activo | 381 -> 283 | 2073 -> 2196 | 4272 -> 3814 | 8258 -> 6887 |

Esta tabla no alcanza para atribuir a una sola causa la subida de cambiar el ancho y de exportar
Semitonos a 24 y 48 MP: cada tamaño se midió una vez y la memoria libre varió entre corridas. Lo
que sí se midió aparte se resume en la sección siguiente.

## Cambiar el ancho y exportar Semitonos a 48 MP

Desglose medido en este equipo, sin ventana, con la imagen sintética de 48 MP (8000x6000) llevada
a 6400x4800 (el 80 % del ancho inicial, como el bench); mínimo de 3 repeticiones:

| Parte | ms |
|---|---|
| Remuestreo anterior (color sin premultiplicar y alfa, Lanczos) | 398 |
| Remuestreo actual (color premultiplicado por el alfa) | 863 |
| de eso: premultiplicar / remuestrear el color / remuestrear el alfa / despremultiplicar | 307 / 183 / 72 / 288 |
| Cálculo completo de Semitonos con las etapas en frío | 3671 |

El remuestreo premultiplicado (evita el halo oscuro en los bordes semitransparentes) suma unos
0,5 s a 48 MP; no explica por sí solo la diferencia de la tabla anterior.

Trazando la ventana real apareció trabajo repetido: cuando la imagen entera está a la vista, el
cálculo parcial ya es la imagen completa y deja la vista al día, pero 400 ms después se lanzaba
igual un cálculo completo idéntico. En el bench ese cálculo sobrante caía dentro de los pasos
siguientes: al cambiar el ancho corría sobre la imagen anterior a la par del remuestreo y
retrasaba el cálculo de la nueva; al exportar corría a la par del cálculo de la exportación. Ahora
no se repite (`CalculoEnVivo.completo_listo`); la imagen calculada es la misma.

Tiempo total con el bench, antes y después de esa corrección, corridas consecutivas en el mismo
equipo (antes: solo 48 MP, con unos 7,7 GB libres; después: 5,4 a 5,3 GB libres):

| Paso | 2 MP | 12 MP | 24 MP | 48 MP |
|---|---|---|---|---|
| Cambiar el ancho | 305 | 1322 | 2350 | 6283 -> 3756 |
| Exportar Semitonos | 205 | 957 | 2029 | 3544 -> 2684 |

Con la corrección, los totales de 48 MP quedan cerca de los de antes de la ronda (3837 y 3270 ms
en la primera tabla). El resto de la corrida no cambió de forma apreciable, salvo el bloqueo de
Abrir a 48 MP, que dio 522 ms en esta corrida y entre 54 y 82 ms en las anteriores: la
corrección no toca ese paso (ocurre antes de que exista Semitonos), así que se toma como
variación entre corridas sin poder afirmarlo con una sola medición.

## Memoria (MB, antes -> después)

| | 2 MP | 12 MP | 24 MP | 48 MP |
|---|---|---|---|---|
| Pico del proceso | 491 -> 463 | 1094 -> 901 | 1933 -> 1535 | 3612 -> 2862 |
| Con el documento abierto en las tres herramientas | 316 -> 287 | 832 -> 637 | 1409 -> 1008 | 2560 -> 1749 |
| Tras abrir una segunda imagen | 342 -> 239 | 1022 -> 685 | 1766 -> 1051 | 3098 -> 2058 |

## Mediciones puntuales

| Medición | Antes | Después |
|---|---|---|
| Semitonos, parcial de 1920x1080 durante un trazo, 48 MP | 273 ms | 121 ms (mismo resultado) |
| Semitonos, color automático a eliminar (en cada cambio de control) | 68 ms | 1 ms |
| Semitonos, sonda bajo el cursor | 140 ms | 1 ms |
| Vectorizar, cuantización de 4 MP a 16 colores: pico de memoria | 590 MB | 132 MB (misma paleta) |
| 100 MP solo núcleo (cargar, Semitonos, cálculo y PNG): pico | 3196 MB | 2815 MB |

En la primera ronda el flujo completo con la ventana a 100 MP se omitió porque con la memoria
libre de ese momento no cabía con margen; se midió después (sección "Flujo completo a 100 MP").

## Repetición a 48 MP

Tres corridas adicionales del bench a 48 MP, para ver la variación entre
corridas que las tablas anteriores (una corrida por tamaño) no muestran:

| Corrida | Abrir: tiempo total (ms) | Abrir: bloqueo máximo (ms) | Pico del proceso (MB) |
|---|---|---|---|
| 1 | 1772 | 65 | 2798 |
| 2 | 1731 | 48 | 2799 |
| 3 | 1781 | 60 | 2799 |

El bloqueo de Abrir queda entre 48 y 65 ms en las tres; los 522 ms de la corrida aislada de la
sección anterior no se repitieron. El pico de memoria varía menos de 1 MB.

## Flujo completo a 100 MP

Una corrida aislada y supervisada del bench con una imagen sintética de 100 MP, la ventana real
con la plataforma `offscreen` de Qt (sin pantalla). Pico del proceso: 4894 MiB.

| Paso | Tiempo total (ms) | Bloqueo máximo (ms) |
|---|---|---|
| Abrir | 4591 | 85 |
| Pasar a Semitonos | 7153 | 43 |
| Cambiar el ancho | 5041 | 85 |
| Exportar Semitonos | 3394 | 34 |
| Pasar a Vectorizar | 5801 | 51 |
| Exportar SVG | 44 | 41 |
| Exportar PNG del vector | 769 | 20 |
| Revisar líneas finas del vector | 902 | 24 |
| Exportar Editar | 5122 | 46 |
| Abrir otra imagen con Semitonos activo | 11470 | 259 |

Todos los pasos quedan por debajo de unos 100 ms de bloqueo salvo abrir otra imagen con
Semitonos activo (259 ms). Es una sola corrida: los tiempos totales no indican variación.

## Aplicar, historial y cambio de modo en Editar

Bloqueo máximo de la interfaz (ms) con una imagen sintética de 24 MP con transparencia, medido
después de la ronda anterior con el mismo criterio. Una corrida del código anterior y una del nuevo
(historial: de 3 pasadas); los tiempos varían entre corridas.

| Paso | Antes | Después |
|---|---|---|
| Aplicar recorte girado | 1225 | 186 |
| Aplicar tono y saturación | 554 | 129 |
| Aplicar tamaño de imagen | 1728 | 111 |
| Deshacer | 349 a 422 | 143 a 190 |
| Rehacer | 381 a 462 | 144 a 248 |
| Entrar en Quitar fondo | 468 | 82 |
| Salir de Quitar fondo | 222 | 32 |

Aplicar pasó a segundo plano. El resto sigue en el hilo de la interfaz, pero la vista y los alfas
del historial se convierten por franjas en paralelo y sin pedir memoria nueva; el resultado es
idéntico.

## Modelos de segmentación con GPU

Con el entorno corregido: `onnxruntime-gpu` 1.31 con el proveedor CUDA activo y sin caída a CPU.
Imagen sintética de 2000x1500, cuatro pasadas seguidas por modelo; la primera incluye la
preparación de la sesión.

| Modelo | Pasada 1 (s) | Pasada 2 (s) | Pasada 3 (s) | Pasada 4 (s) | VRAM total observada (MiB) |
|---|---|---|---|---|---|
| BiRefNet liviano | 1,177 | 0,667 | 0,668 | 0,667 | 6710 |
| BiRefNet (general) | 1,750 | 1,318 | 1,318 | 1,346 | 7630 |
| ISNet | 0,613 | 0,169 | 0,160 | 0,161 | 1496 |

La VRAM es la ocupación total de la GPU observada durante cada modelo, incluidos otros procesos
del equipo; no es el consumo aislado del modelo. No se cambió ningún modelo.

El golden set no se corrió (`IMAGE_STUDIO_GOLDEN_DIR` sin definir).
