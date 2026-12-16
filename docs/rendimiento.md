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

Equipo: Intel Core i5-10400, 16 GB de RAM, Windows 11. GPU RTX 3050 sin usar: en el `.venv` de la
medición un `onnxruntime` de CPU tapaba al de GPU (lo detecta `scripts/verificar_entorno.py`) y
estos pasos no usan modelos. La memoria libre del equipo varió entre corridas (de 8,3 a 4,7 GB),
así que los tiempos totales de 48 MP tienen bastante ruido; el bloqueo y la memoria no.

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

Cambiar el ancho tarda más en total porque ahora remuestrea con el color premultiplicado por el
alfa (de 48 a 30 MP: 0,4 s antes, 1,2 s ahora), que evita el halo oscuro en los bordes
semitransparentes. Corre en otro hilo: la ventana no se traba. El total de exportar Semitonos a
48 MP no cambia en la medición aislada (100 MP: 6,1 s antes, 6,4 s después); la diferencia de la
tabla es ruido por la memoria libre.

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

El flujo completo con la ventana a 100 MP se omitió: con la memoria libre del equipo durante la
medición no cabía con margen. El golden set no se corrió (`IMAGE_STUDIO_GOLDEN_DIR` sin definir).
