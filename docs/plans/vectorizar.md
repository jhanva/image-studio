# Plan de implementación - Vectorizar

Spec: [../spec-vectorizar.md](../spec-vectorizar.md). Flujo: [../repo-workflow.md](../repo-workflow.md).
Rama: `feature/vectorizar` desde `develop`. Un commit por tarea; PR a `develop` (squash) al
final.

## Objetivo

Agregar a la suite la herramienta **Vectorizar**: limpia, cuantiza con paleta editable, traza a
color con VTracer y exporta SVG o PNG a 300 DPI con alfa binario.

## Reutilización

| Pieza existente | Uso |
|---|---|
| `core.image_io.load_image`, `FORMATOS_ENTRADA` | Abrir la imagen |
| `core.halftone.cleanup.cleanup_mask` | Quitar fondo sólido por inundación |
| `core.export.save` | Escribir el PNG con 300 DPI |
| `ui.canvas.CanvasView`, `ui.qt_image.RgbaBuffer` | Lienzo con zoom y antes/después |
| `workers.ejecutar` | Cálculo en segundo plano |
| Patrón de generación y caché de `HalftoneSession` | Mismo esquema en `VectorSession` |
| `tests/test_boundaries.py` | Cubre `core/`, `engines/` y `pipeline/` |

## Mapa de archivos

- Crear (sin Qt): `src/image_studio/core/vector/__init__.py`, `settings.py`, `quantize.py`;
  `src/image_studio/engines/tracer_vtracer.py`; `src/image_studio/pipeline/vector_session.py`
- Crear (Qt): `src/image_studio/tools/vectorize/__init__.py`, `panel.py`, `raster.py`
- Modificar: `requirements.txt`, `packaging/image_studio.spec` (si hace falta),
  `src/image_studio/ui/app.py`, `README.md`, `tests/ui/test_app.py`
- Tests nuevos: `tests/core/test_vector_settings.py`, `test_vector_quantize.py`;
  `tests/engines/test_tracer_vtracer.py`; `tests/pipeline/test_vector_session.py`;
  `tests/tools/test_vectorize_tool.py`

Cada tarea sigue RED-GREEN y corre la suite completa antes del commit:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest
```

---

## Fase A - Verificación previa (bloqueante)

### Tarea 1: comprobar VTracer y QtSvg

Antes de cualquier código de la herramienta, y con permiso explícito para agregar la
dependencia:

1. Instalar en `.venv` la última `vtracer` 0.6.x estable y leer el archivo LICENSE del wheel
   instalado; anotar versión y licencia en este plan.
2. Listar la firma real de la función de conversión desde memoria (`convert_raw_image_to_svg` o
   la que exista) y sus parámetros; corregir la tabla 3.3 de la spec si los nombres o rangos
   difieren.
3. Comprobar `from PySide6.QtSvg import QSvgRenderer` con `PySide6-Essentials`; si no está,
   anotar qué paquete hace falta.
4. Construir el empaquetado con `packaging/image_studio.spec` y ejecutar desde el ejecutable un
   script mínimo que vectoriza una forma sintética.

Resultado en la sección "Verificación" de este plan. Si falla la licencia o el empaquetado, se
detiene el plan y se vuelve a la spec (enfoque C). Si todo pasa: fijar la versión en
`requirements.txt`. `build(deps): agregar vtracer para la herramienta vectorizar`.

## Fase B - Núcleo y motor

### Tarea 2: ajustes

`core/vector/settings.py`: `VectorSettings` inmutable con la tabla 3.3, validación,
`to_dict` y `from_dict`.

Tests: valores por defecto, rangos inválidos, ida y vuelta por JSON.
`feat(core): ajustes de la herramienta vectorizar`.

### Tarea 3: limpieza y cuantización

`core/vector/quantize.py`:

- `clean(rgb)`: mediana de 3 px y bilateral;
- `kmeans_lab(rgb, visible, colores, semilla=0, max_muestras=200_000)`: centros en Lab con
  `cv2.kmeans`, asignación vectorizada; devuelve paleta RGB e índices;
- `apply_palette(indices, paleta, reemplazos, fusiones)`;
- `posterization_warning(rgb, visible)`: True con más de 64 colores y error medio alto.

Tests: T2 (formas planas con ruido JPEG simulado: error < 3 ΔE), fusionar y reemplazar,
semilla reproducible, lo transparente queda fuera.
`feat(core): cuantización con paleta para vectorizar`.

### Tarea 4: envoltorio de VTracer

`engines/tracer_vtracer.py`: `trace(indices, paleta, visible, ajustes) -> str`, que convierte la
imagen cuantizada a píxeles RGBA, llama a VTracer en modo color, apilado y spline con los
parámetros de 3.3, y devuelve el texto SVG. Tiempo máximo de 30 s con error claro.

Tests: SVG válido (XML con `path` y `fill`) para una forma conocida; tantos colores de relleno
como colores visibles. `feat(engines): trazado con vtracer`.

### Tarea 5: sesión

`pipeline/vector_session.py`: `VectorSession(doc)` con las etapas V1 a V4 de 3.4, contadores,
generación con abandono entre etapas, reducción a 4 MP como máximo, paleta editable y
`export_svg(ruta, ancho_pulgadas)` con `width` y `height` en pulgadas y `viewBox` en píxeles.

Tests: cambiar solo un parámetro de VTracer no recalcula la cuantización; generación vieja
descartada; SVG exportado con las dimensiones correctas y ruta con ñ.
`feat(pipeline): sesión de vectorizar`.

## Fase C - Interfaz

### Tarea 6: render del SVG

`tools/vectorize/raster.py`: `render_svg(texto, ancho_px, alto_px) -> RGBA uint8` con
`QSvgRenderer` y antialiasing; `binarize(rgba)` con alfa al 50%.

Tests: T4 (el PNG exportado es igual al render del SVG exportado); T5 (alfa 0 o 255, 300 DPI).
`feat(tools): render de SVG para vectorizar`.

### Tarea 7: panel

`tools/vectorize/panel.py`: `VectorizeTool(Tool)`, id `vectorizar`, con abrir (diálogo y
arrastrar), controles de 3.3, paleta con reemplazar (diálogo de color) y fusionar, aviso de
posterización, vista sobre tablero o color, antes/después, exportar SVG y exportar PNG con
ancho de impresión (1 a 30 pulgadas, 60 MP como máximo).

Tests pytest-qt: abrir, cambiar colores y recibir la vista, reemplazar un color, exportar SVG y
PNG, archivo inválido. `feat(tools): herramienta vectorizar`.

### Tarea 8: registro y documentación

Agregar `VectorizeTool` en `crear_herramientas` (`ui/app.py`), ajustar `tests/ui/test_app.py` y
documentar el uso en `README.md`, incluida la licencia de VTracer en la tabla de dependencias.
`feat(ui): registrar la herramienta vectorizar`.

## Fase D - Verificación

### Tarea 9: cierre

- Prueba de calidad T1: formas sintéticas a 400 px, vectorizadas y renderizadas a 4 veces,
  frente a las mismas formas dibujadas a ese tamaño (IoU por color >= 0.95).
- Medición T3 (logo sintético de 2000x2000 con 6 colores, <= 5 s).
- Suite completa, prueba manual en la app y en el ejecutable empaquetado, y PR a `develop`.

## Verificación

Pendiente (tarea 1).

## Mediciones

Pendiente (tarea 9).
