# Plan de implementación - Vectorizar

Spec: [../spec-vectorizar.md](../spec-vectorizar.md). Flujo: [../repo-workflow.md](../repo-workflow.md).
Rama: `feature/vectorizar` desde `develop`. Un commit por tarea; PR a `develop` (squash) al
final.

## Objetivo

Agregar a la suite la herramienta **Vectorizar** con trazado propio: limpia, cuantiza con paleta
editable, traza capas apiladas con esquinas y curvas Bézier, y exporta SVG o PNG a 300 DPI con
alfa binario. Sin dependencias nuevas.

## Verificación previa (hecha)

El 2026-11-30 se evaluó VTracer:

| Versión | Licencia | Resultado con Python 3.14 en Windows |
|---|---|---|
| 0.6.15 (wheel cp314, SHA-256 `acc2a266...e684958`) | MIT, archivo incluido en el wheel | Fallo de segmentación en `convert_raw_image_to_svg` y `convert_pixels_to_svg`, y en `convert_image_to_svg_py` al pasar parámetros |
| 1.0.0 (wheel abi3) | Declara "MIT OR Apache-2.0"; el repositorio solo tiene LICENSE MIT | Funcionó (en memoria, 4 hilos, paleta fija), pero se publicó ese mismo día y es una reescritura |

Un fallo nativo cierra la app sin posibilidad de capturarlo, así que se eligió el trazado propio
(spec, sección 2). VTracer se desinstaló y no queda en `requirements.txt`.

## Reutilización

| Pieza existente | Uso |
|---|---|
| `core.image_io.load_image`, `FORMATOS_ENTRADA` | Abrir la imagen |
| `core.halftone.cleanup.cleanup_mask` | Quitar fondo sólido por inundación |
| `core.export.save` | Escribir el PNG con 300 DPI |
| `ui.canvas.CanvasView`, `ui.qt_image.RgbaBuffer` | Lienzo con zoom y antes/después |
| `workers.ejecutar` | Cálculo en segundo plano |
| Patrón de generación y caché de `HalftoneSession` | Mismo esquema en `VectorSession` |
| `tests/test_boundaries.py` | Cubre `core/` y `pipeline/` |

## Mapa de archivos

- Crear (sin Qt): `src/image_studio/core/vector/__init__.py`, `settings.py`, `quantize.py`,
  `bezier.py`, `trace.py`, `svg.py`; `src/image_studio/pipeline/vector_session.py`;
  `scripts/bench_vector.py`
- Crear (Qt): `src/image_studio/tools/vectorize/__init__.py`, `panel.py`
- Modificar: `src/image_studio/ui/app.py`, `README.md`, `tests/ui/test_app.py`
- Tests nuevos: `tests/core/test_vector_settings.py`, `test_vector_quantize.py`,
  `test_vector_bezier.py`, `test_vector_trace.py`, `test_vector_svg.py`,
  `test_vector_quality.py`; `tests/pipeline/test_vector_session.py`;
  `tests/tools/test_vectorize_tool.py`

Cada tarea sigue RED-GREEN y corre la suite completa antes del commit:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest
```

---

## Fase A - Núcleo

### Tarea 1: spec y plan revisados

Commit de la spec y este plan con el enfoque propio.
`docs(spec): vectorizar con trazado propio`.

### Tarea 2: ajustes

`core/vector/settings.py`: `VectorSettings` inmutable con la tabla 3.4, validación, `to_dict`
y `from_dict`.

Tests: valores por defecto, rangos inválidos, ida y vuelta por JSON.
`feat(core): ajustes de la herramienta vectorizar`.

### Tarea 3: limpieza y cuantización

`core/vector/quantize.py`:

- `clean(rgb)`: mediana de 3 px y bilateral;
- `kmeans_lab(rgb, visible, colores, semilla=0, max_muestras=200_000)`: centros en Lab con
  `cv2.kmeans`, asignación vectorizada; devuelve paleta RGB e índices (`int16`, -1 en lo
  invisible);
- `apply_palette(indices, paleta, reemplazos, fusiones)`;
- `posterization_warning(rgb, visible, error)`.

Tests: T2, fusionar y reemplazar, semilla reproducible, lo transparente queda fuera.
`feat(core): cuantización con paleta para vectorizar`.

### Tarea 4: curvas Bézier

`core/vector/bezier.py`: `fit_cubic(puntos, error)` (Schneider: tangentes en los extremos,
parametrización por longitud de cuerda, mínimos cuadrados, Newton-Raphson, división en el punto
de mayor error), `fit_closed(puntos, error)` y `flatten(curvas, paso_px)`.

Tests: recta y arco dentro del error; extremos conservados; curva cerrada sin salto en el
inicio. `feat(core): ajuste de curvas bézier`.

### Tarea 5: trazado

`core/vector/trace.py`: `layer_order`, `stacked_masks`, `subpixel_contours(mascara, suavizado)`,
`find_corners(puntos, esquinas, suavizado)` y `trace(indices, paleta, ajustes) -> list[Layer]`
(color y lista de contornos, cada uno una lista de segmentos cúbicos).

Tests: cuadrado con cuatro esquinas; círculo sin esquinas; anillo con exterior y hueco; quitar
manchas; T8 (render de las capas sin rendijas). `feat(core): trazado propio por capas`.

### Tarea 6: SVG y render

`core/vector/svg.py`: `to_svg(capas, ancho_px, alto_px, ancho_pulgadas)` y
`render(capas, ancho, alto, escala) -> RGBA uint8` con `cv2.fillPoly` (coordenadas con
`shift`, regla par-impar por capa, sin antialiasing).

Tests: el SVG se parsea como XML con un `path` por capa y su color; render de un cuadrado
exacto; T5. `feat(core): svg y render de trazados`.

### Tarea 7: calidad

`tests/core/test_vector_quality.py`: T1 con círculos, letras y polígonos de 3 colores a 400 px,
render a 4x frente a las formas dibujadas a 1600 px. Si no llega a 0.95, se ajustan valores por
defecto o el trazado antes de seguir. `test(core): calidad del trazado`.

## Fase B - Sesión

### Tarea 8: sesión

`pipeline/vector_session.py`: `VectorSession(doc)` con las etapas V1 a V4, contadores,
generación con abandono entre etapas, reducción a 4 MP como máximo, paleta editable,
`render_vista(ancho, alto)`, `export_svg(ruta, ancho_pulgadas)` y
`export_png(ruta, ancho_pulgadas)`.

Tests: cambiar solo la precisión no recalcula la cuantización; generación vieja descartada;
T4; SVG y PNG con ruta con ñ. `feat(pipeline): sesión de vectorizar`.

### Tarea 9: medición

`scripts/bench_vector.py`: logo sintético de 2000x2000 con 6 colores, tiempo por etapa y total
(T3 <= 5 s). Resultados en "Mediciones"; si no se cumple, optimizar antes de seguir.
`perf(core): medir vectorizar`.

## Fase C - Interfaz

### Tarea 10: panel

`tools/vectorize/panel.py`: `VectorizeTool(Tool)`, id `vectorizar`, con abrir (diálogo y
arrastrar), controles de 3.4, paleta con reemplazar (diálogo de color) y fusionar, aviso de
posterización, vista sobre tablero o color, antes/después, exportar SVG y exportar PNG con
ancho de impresión.

Tests pytest-qt: abrir, cambiar colores y recibir la vista, reemplazar y fusionar, exportar SVG
y PNG, archivo inválido. `feat(tools): herramienta vectorizar`.

### Tarea 11: registro y documentación

Agregar `VectorizeTool` en `crear_herramientas` (`ui/app.py`), ajustar `tests/ui/test_app.py` y
documentar el uso en `README.md`. `feat(ui): registrar la herramienta vectorizar`.

## Fase D - Cierre

### Tarea 12

Suite completa, prueba manual en la app con un logo sintético y PR a `develop`.

## Mediciones

`scripts/bench_vector.py`, logo sintético de 2000x2000 con 6 colores (círculos, rectángulos y
texto con antialiasing), equipo del autor, 2026-11-30, dos ejecuciones:

| Paso | Ejecución 1 | Ejecución 2 |
|---|---|---|
| Primer cálculo completo (V1 a V4) | 4535 ms | 4587 ms |
| Cambiar la precisión (solo V4) | 1489 ms | 1601 ms |
| Cambiar los colores (V2 a V4) | 1973 ms | 2226 ms |
| Vista a 1600 px | 232 ms | 196 ms |
| **T3 (<= 5 s), peor caso** | **4.53 s** | **4.59 s** |

Resultado: 5 capas, 184 contornos, unas 1700 curvas.

Tras las correcciones de calidad de la tarea 10 (suavizado del contorno antes de ajustar), la
misma medición dio: primer cálculo 2615 ms, cambiar la precisión 1134 ms, cambiar los colores
1586 ms y 1341 curvas. El suavizado quita la ondulación del ruido y el ajuste necesita menos
curvas.

La primera medición dio 9.7 s. Optimizaciones aplicadas:

- asignación de colores con producto de matrices y distancia al cuadrado, en lugar de un array
  de distancias de cuatro dimensiones;
- conteo de colores distintos con RGB empaquetado en un entero y una muestra previa, en lugar
  de `np.unique` por filas;
- color de cada entrada de la paleta calculado sobre una muestra de 200 mil píxeles;
- base de Bernstein calculada una vez por parametrización y reutilizada con productos de
  matrices; Newton-Raphson con 4 iteraciones en lugar de 12. T1 sigue cumpliéndose.

Calidad (T1), IoU mínimo por color a 4x: círculos 0.989, polígonos 0.991, letras 0.974.

Decisiones tomadas durante la implementación y reflejadas en la spec:

- **Sin mediana en la limpieza**: por canal inventaba colores donde se tocan dos colores (un
  magenta entre un rojo y un azul). Quedan dos pasadas de bilateral.
- **Grupos de borde**: al pedir más colores de los que tiene el logo, k-means creaba grupos con
  los píxeles de borde, que se trazaban como contornos finos de color falso. Se reparten entre
  los demás.
- **Esquinas**: el giro se mide en los tramos que rodean el punto, saltando la zona redondeada,
  y el vértice se restaura intersecando esos tramos. Valor por defecto 95 grados.
- **Render**: los contornos se desplazan medio píxel hacia la tinta para compensar el redondeo
  de `fillPoly`; el margen de la máscara repite el borde para que las formas que tocan el marco
  lo cubran.
- **Prueba en la app con un JPEG** (tarea 10): aparecieron tres problemas que las pruebas
  sintéticas no mostraban y se corrigieron:
  - el interior de las letras quedaba del color del fondo: opción **Quitar también ese color
    dentro del arte**, como en Semitonos;
  - los bordes entre el arte y el fondo quitado dejaban capas de color de mezcla: la prueba de
    mezcla se hace en RGB (tolerancia 30) y considera también el color de fondo detectado;
  - la vista a la resolución de la imagen se veía pixelada y el ruido del JPEG daba facetas en
    los arcos: la vista se renderiza hasta 4x (4 MP como máximo) y el contorno se suaviza con una
    gaussiana de 1.5 puntos antes de ajustar las curvas.
- El cálculo en segundo plano parecía tardar más de 30 s en un script de prueba: era el bucle
  `QTest.qWait` del propio script, que retenía el GIL. Con un bucle de eventos real la vista
  queda lista en 0.6 s.
