# Plan de implementación - Editar

Spec: [../spec-editar.md](../spec-editar.md). Flujo: [../repo-workflow.md](../repo-workflow.md).
Rama: `feature/editar` desde `develop`. Un commit por tarea; PR a `develop` (squash) al final.

## Objetivo

Agregar a la suite la herramienta **Editar** con los modos Recortar, Tono y saturación y Tamaño de
imagen, panel contextual, vista previa en vivo, comparador, historial, exportación y el botón para
abrir la imagen en otra herramienta.

## Reutilización

| Pieza existente | Uso |
|---|---|
| `core.image_io.ImageDoc`, `load_image` | Documento y apertura |
| `core.export.ExportSettings`, `compose`, `save` | Exportar PNG, JPG o WebP con la resolución del documento |
| `ui/calculo_en_vivo.CalculoEnVivo` | Vista previa de tono y saturación durante el arrastre |
| `ui/canvas/interaccion.InteraccionLienzo` | Modo de recorte y ajuste sobre la imagen |
| `ui/canvas/superposicion` (`Rotulo`, `Manija`, `Guia`) | Marco, manijas, regla de tercios, rótulos |
| `ui/canvas/comparador.Comparador` | Antes y después (K) |
| `ui/widgets.Deslizador`, `muestra_color` | Controles del panel |
| `pipeline/etapas.SesionPorEtapas` | Generación y caché de la vista previa |
| `workers.ejecutar` | Cálculos en segundo plano |

## Mapa de archivos

- Crear (sin Qt): `src/image_studio/core/edit/__init__.py`, `settings.py`, `crop.py`,
  `hue_saturation.py`, `resize.py`; `src/image_studio/pipeline/edit_session.py`;
  `scripts/bench_editar.py`
- Crear (Qt): `src/image_studio/tools/edit/__init__.py`, `panel.py`, `controles.py`, `recortar.py`
- Modificar: `src/image_studio/tools/base.py` (`abrir_documento`),
  `src/image_studio/tools/background_removal/editor.py`, `src/image_studio/tools/halftone/panel.py`,
  `src/image_studio/tools/vectorize/panel.py`, `src/image_studio/ui/main_window.py`,
  `src/image_studio/ui/app.py`, `README.md`
- Tests nuevos: `tests/core/test_edit_crop.py`, `test_edit_hue_saturation.py`, `test_edit_resize.py`,
  `test_edit_settings.py`; `tests/pipeline/test_edit_session.py`; `tests/tools/test_edit_tool.py`
- Tests modificados: `tests/tools/test_editor.py`, `test_halftone_tool.py`, `test_vectorize_tool.py`
  (solo para `abrir_documento`), `tests/ui/test_app.py`, `tests/ui/test_main_window.py`

Cada tarea sigue RED-GREEN y corre la suite completa antes del commit:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest
```

---

## Fase A - Núcleo

### Tarea 1: spec y plan

Commit de la spec aprobada y este plan. `docs(spec): herramienta editar con recorte, tono y saturación y tamaño`.

### Tarea 2: ajustes

`core/edit/settings.py`: `CropSettings` (rectángulo, ángulo, proporción, medida de impresión),
`HueSaturationSettings` (ajustes por gama, colorear con tono y saturación) y `ResizeSettings`
(ancho, alto, unidades, resolución, remuestrear, método), inmutables y validados.

Tests: valores por defecto, rangos inválidos, conversiones de unidades (E9).
`feat(core): ajustes de la herramienta editar`.

### Tarea 3: recorte

`core/edit/crop.py`: `rotate_and_crop(rgb, alpha, rect, angulo)` con alfa premultiplicado y Lanczos,
`straighten_angle(p0, p1)`, `rect_for_aspect(...)` y `print_size_px(ancho, alto, unidad, dpi)`.

Tests: E1, E2, E3, E4 y la parte de rotación de E7. `feat(core): recorte con rotación`.

### Tarea 4: tono y saturación

`core/edit/hue_saturation.py`: pesos de gama (60 grados más 30 de transición), tono, saturación,
luminosidad y colorear en HLS `float32`; funciona sobre cualquier recorte para la vista previa.

Tests: E5, E6; el alfa no cambia; ajustes neutros no cambian la imagen.
`feat(core): tono y saturación por gamas`.

### Tarea 5: tamaño de imagen

`core/edit/resize.py`: `resize(rgb, alpha, ancho, alto, metodo)` con alfa premultiplicado, método
automático (área al reducir, Lanczos al ampliar) y `set_resolution` sin remuestrear.

Tests: E7 (reducción), E8, E9, límite de 60 MP. `feat(core): tamaño de imagen`.

## Fase B - Sesión

### Tarea 6: sesión de edición

`pipeline/edit_session.py`: `EditDocSession(doc)` con el documento actual (RGB, alfa, DPI),
`vista_previa(modo, ajustes, rect, generacion)`, `aplicar(modo, ajustes)`, historial con límite de
20 pasos o 1.5 GB, `deshacer`, `rehacer`, `ir_a(paso)`, `documento()` (un `ImageDoc` para otras
herramientas) y `exportar(ruta, ajustes)`.

Tests: E10, límite de memoria, exportar con la resolución, `documento()` independiente del historial.
`feat(pipeline): sesión de la herramienta editar`.

## Fase C - Interfaz

### Tarea 7: abrir un documento en otra herramienta

`Tool.abrir_documento(doc) -> bool` (por defecto False) e implementación en Quitar fondo, Semitonos y
Vectorizar reutilizando su apertura actual; `MainWindow.abrir_en(id, doc)` muestra la herramienta y
le pasa el documento.

Tests: cada herramienta abre un `ImageDoc` en memoria; la ventana cambia a la herramienta.
`feat(tools): abrir un documento en memoria`.

### Tarea 8: panel de Editar

`tools/edit/panel.py`: barra (Abrir, Exportar, Deshacer, Rehacer, los tres modos, Comparar, Ajustar,
100%, Abrir en), panel contextual con Aplicar y Cancelar, lista de Historial, barra de estado con
píxeles, tamaño de impresión y megapíxeles, y la pregunta al cambiar de modo con un ajuste sin
aplicar.

Tests pytest-qt: abrir, deshacer y rehacer, historial con clic, exportar, abrir en Semitonos.
`feat(tools): herramienta editar`.

### Tarea 9: modo Recortar

`tools/edit/recortar.py`: marco con manijas, mover, rotar desde afuera, regla de tercios,
oscurecimiento, Shift y Alt, Enderezar, y sincronización con los campos del panel
(`tools/edit/controles.py`).

Tests: arrastrar una manija cambia el rectángulo; Shift mantiene la proporción; arrastrar afuera
rota; enderezar con una línea; Enter aplica y Esc cancela. `feat(tools): modo recortar`.

### Tarea 10: modo Tono y saturación

Panel con gama, tono, saturación, luminosidad, colorear y barra de matices; vista previa en vivo;
ajuste sobre la imagen (elige la gama del píxel, horizontal saturación, con Ctrl tono); cuentagotas
de gama.

Tests: la vista previa cambia durante el arrastre; el ajuste sobre la imagen elige la gama correcta;
Esc deja los ajustes como estaban. `feat(tools): modo tono y saturación`.

### Tarea 11: modo Tamaño de imagen

Panel con ancho, alto, unidades, cadena, resolución, remuestrear, método, medidas rápidas, aviso al
ampliar y datos del resultado; vista previa a escala.

Tests: cadena de proporciones, unidades, aviso al ampliar, aplicar con y sin remuestrear.
`feat(tools): modo tamaño de imagen`.

### Tarea 12: registro y documentación

Agregar `EditTool` en `crear_herramientas`, ajustar `tests/ui/test_app.py` y documentar en
`README.md`. `feat(ui): registrar la herramienta editar`.

## Fase D - Cierre

### Tarea 13: medición

`scripts/bench_editar.py`: imagen sintética de 24 MP; tiempos de la vista previa de tono y
saturación en la zona visible, de aplicar cada modo y del arrastre del marco de recorte (E11).
Resultados en "Mediciones".

### Tarea 14

Suite completa, prueba manual en la app con capturas de cada modo y PR a `develop`.

## Mediciones

`scripts/bench_editar.py` sobre una imagen sintética de 6000 x 4000 (24 MP) en el equipo de
referencia (Core i5-10400, 12 hilos), el mejor de varias repeticiones:

| Operación (E11) | Objetivo | Primera versión | Final |
|---|---|---|---|
| Tono, zona visible al 100% (1600 x 1000) | <= 100 ms | 186 ms | 51 a 64 ms |
| Tono, toda la imagen a la vista (reducida a 1.5 MP y ampliada) | <= 100 ms | 384 ms (a 3 MP) | 64 a 77 ms |
| Aplicar tono y saturación | <= 1 s | 2.77 s | 0.52 a 0.55 s |
| Mover o girar el marco (transformación y repintado, mediana) | <= 33 ms | 9 ms | 9 a 18 ms |
| Aplicar recorte con giro (80% de la imagen, 7.5 grados) | <= 1.5 s | 1.33 a 1.98 s | 0.70 s |
| Aplicar tamaño, reducir a la mitad | <= 1.5 s | 9 ms | 10 a 13 ms |
| Aplicar tamaño, ampliar a 150% (54 MP) | <= 1.5 s | 0.29 s | 0.29 a 0.46 s |

Lo que llevó tono y recorte al objetivo (mismo resultado, probado en
`tests/core/test_edit_paralelo.py`):

- Los pesos de las gamas se leen de tablas por matiz cada medio grado en lugar de calcularse por
  gama y por píxel.
- Las operaciones de numpy se hacen por franjas de unas 24 000 px, para que los temporales `float32`
  quepan en la caché, repartidas en bloques entre los hilos (`core/edit/paralelo.py`). Solo con
  franjas grandes (250 000 px) la ganancia era de 1.4 veces; con franjas que caben en la caché, de
  3.4 veces sobre una pasada.
- El recorte gira color premultiplicado y alfa en un solo `warpAffine` de 4 canales.
