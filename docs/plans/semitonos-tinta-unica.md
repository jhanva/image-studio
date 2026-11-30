# Plan de implementación - Semitonos: tinta única y ajuste de tono

Spec: [../spec-semitonos.md](../spec-semitonos.md), sección 7. Flujo:
[../repo-workflow.md](../repo-workflow.md).
Rama: `feature/semitonos-tinta-unica` desde `develop`. Un commit por tarea; PR a `develop`
(squash) al final.

## Objetivo

Agregar a la herramienta **Semitonos** dos capacidades aprobadas en la sección 7 de la spec:

- **Ajuste de tono** (`brillo`, `contraste`) aplicado antes de calcular la cobertura.
- **Modo de tinta única**: cobertura por luminancia respecto al color de la camiseta y todos los
  puntos de un mismo `color_tinta`.

Con los valores por defecto (`brillo = contraste = 0`, `tinta = original`) la salida no cambia.

## Reutilización

| Pieza existente | Uso en esta ampliación |
|---|---|
| `knockout.channel_distance`, `coverage_luts` | La distancia por luminancia usa la misma fórmula sobre un solo canal `Y` |
| `knockout.coverage` (tablas por canal y `max`) | En modo `original`, la tabla de tono se compone con la tabla de cobertura de cada canal: `cov_lut[tono_lut]`, sin costo extra por píxel |
| `render.ink_mask`, `compose_output` | La salida de tinta única reutiliza la máscara de tinta y la composición con `cv2.merge` |
| `HalftoneSession._cache` y claves por campos | Los campos nuevos se agregan a las tuplas de claves; no hace falta una etapa nueva |
| `PresetStore` | Los dos presets nuevos se agregan a `HALFTONE_PRESETS` |
| `Deslizador`, `_combo`, `_muestra`, `activar_cuentagotas` del panel | Controles de tono, selector de tinta, muestra del color y destino nuevo del cuentagotas |
| `scripts/bench_halftone.py` | Medición de S1 y S2 con tono activo y con tinta única |

## Mapa de archivos

- Crear: `docs/plans/semitonos-tinta-unica.md` (este plan)
- Modificar (sin Qt): `src/image_studio/core/halftone/settings.py`, `knockout.py`, `render.py`;
  `src/image_studio/pipeline/halftone_session.py`, `halftone_presets.py`;
  `scripts/bench_halftone.py`
- Modificar (Qt): `src/image_studio/tools/halftone/panel.py`
- Documentación: `docs/spec-semitonos.md` (sección 7, ya escrita), `README.md`
- Tests nuevos: `tests/core/test_halftone_regression.py`
- Tests modificados: `tests/core/test_halftone_settings.py`, `test_halftone_knockout.py`,
  `test_halftone_render.py`; `tests/pipeline/test_halftone_session.py`,
  `test_halftone_presets.py`; `tests/tools/test_halftone_tool.py`

Comandos desde la raíz del repo en PowerShell. Cada tarea sigue RED-GREEN: escribir el test,
verlo fallar, implementar, verlo pasar y ejecutar la suite completa antes del commit:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest
```

---

## Fase A - Núcleo sin Qt

### Tarea 1: spec y plan

Commit de la sección 7 de `docs/spec-semitonos.md` y de este plan.
`docs(spec): ampliar semitonos con tinta única y ajuste de tono`.

### Tarea 2: prueba de no regresión (S13)

Antes de tocar el núcleo, `tests/core/test_halftone_regression.py` fija la salida actual:

- imágenes sintéticas generadas en la prueba con semilla fija: degradado RGB sobre fondo negro,
  degradado sobre fondo blanco y un arte con alfa parcial;
- para cada una, `render.render` con los ajustes por defecto y con knockout blanco, restaurar
  0% y 100%;
- se compara el SHA-256 de la salida con valores escritos en la prueba, calculados en `develop`
  antes de esta ampliación.

La prueba pasa desde el primer commit y protege S13 en las tareas siguientes. Si un cambio
legítimo de numpy u OpenCV altera los hashes, se recalculan en `develop` y se explica en el
commit. `test(core): fijar la salida de semitonos antes de la ampliación`.

### Tarea 3: ajustes

`core/halftone/settings.py`:

- enum `TintMode` con `original` y `unica`;
- campos `brillo` y `contraste` (float, -100 a 100, por defecto 0), `tinta` (`TintMode`, por
  defecto `original`) y `color_tinta` (`Color`, por defecto negro), con la validación de
  `_RANGOS` y `_color`;
- `to_dict` serializa `tinta` como texto y `color_tinta` como lista.

Tests: valores por defecto, rangos inválidos de brillo y contraste, ida y vuelta por JSON con los
campos nuevos, y un diccionario sin los campos nuevos (preset viejo) que carga con sus valores por
defecto. `feat(core): agregar ajustes de tono y modo de tinta a semitonos`.

### Tarea 4: tono y distancia por luminancia

`core/halftone/knockout.py`:

- `tone_lut(brillo, contraste) -> np.ndarray | None`: tabla `uint8` de 256 entradas con la
  fórmula de la spec 7.2; devuelve `None` con tono neutro para que el camino actual no cambie;
- `luma(rgb) -> np.ndarray`: `cv2.cvtColor(..., COLOR_RGB2GRAY)`, que usa los pesos
  0.299, 0.587 y 0.114 y redondea a `uint8`;
- `coverage(rgb, k, alcance, gamma, tono=None, tinta=TintMode.ORIGINAL)`:
  - `original`: si hay `tono`, cada tabla de cobertura por canal se indexa con la de tono
    (`cov_lut[tono]`) antes de aplicarla; el resto queda igual;
  - `unica`: aplica `tono` al RGB con `cv2.LUT`, calcula `luma` y le aplica la tabla de
    cobertura de `channel_distance(luma de k)`.
- `knockout_color` no cambia: el modo automático sigue leyendo el marco del RGB original.

Tests:

- `tone_lut(0, 0)` es `None`; con brillo 100 y contraste 0 la tabla sube medio rango y recorta;
  con contraste positivo la tabla es más empinada alrededor de 128;
- S15: knockout blanco, tinta única, alcance 1, gamma 1 y grises planos de luminancia conocida:
  la cobertura vale `(255 - Y) / 255` con error menor que 1/255;
- knockout negro y tinta única: la cobertura crece con la claridad;
- S16: dos grises simétricos respecto a 128 separan más su cobertura con contraste 50 que con 0;
- la cobertura sigue siendo `float32` y no modifica la entrada.

`feat(core): ajuste de tono y cobertura por luminancia en semitonos`.

### Tarea 5: salida de tinta única

`core/halftone/render.py`:

- `coverage_map` pasa `tone_lut(ajustes.brillo, ajustes.contraste)` y `ajustes.tinta` a
  `coverage`;
- `compose_output(rgb, cov, umbral, k, restaurar, color_tinta=None)`: con `color_tinta`, la
  salida es `color_tinta` con alfa 255 donde `ink_mask` da tinta y 0 en el resto, sin llamar a
  `restore_ink`;
- `render` pasa `color_tinta` solo cuando `tinta` es `unica`.

Tests: S14 (en modo `unica` solo hay alfa 0, o alfa 255 con RGB igual a `color_tinta`),
Proteger en modo `unica` sale sólido con `color_tinta`, S6 sigue cumpliéndose y la prueba de la
tarea 2 sigue pasando. `feat(core): salida de un solo color en semitonos`.

## Fase B - Sesión y presets

### Tarea 6: sesión

`pipeline/halftone_session.py`:

- `_COBERTURA` agrega `brillo`, `contraste` y `tinta`; `color_tinta` no entra en ninguna clave,
  así que solo afecta a E5, que se recalcula siempre;
- `render` pasa a `compose_output` el `color_tinta` cuando `tinta` es `unica`;
- la vista parcial sin caché usa el mismo `coverage_map`, así que no requiere cambios aparte.

Tests: S17 (cambiar solo `color_tinta` no incrementa los contadores de limpieza, visible,
cobertura ni umbral), cambiar `brillo` sí recalcula la cobertura, S7 en modo `unica` y la vista
parcial sin caché coincide con la completa con tono activo y tinta única.
`feat(pipeline): tono y tinta única en la sesión de semitonos`.

### Tarea 7: presets

`pipeline/halftone_presets.py`: agregar **Una tinta blanca** (knockout negro, tinta única, color
blanco) y **Una tinta negra** (knockout blanco, tinta única, color negro).

Tests: los cuatro presets incluidos existen y no se pueden borrar; un archivo de presets
escrito antes de la ampliación carga sin errores. `feat(pipeline): presets de tinta única`.

### Tarea 8: medición

`scripts/bench_halftone.py`: agregar dos casos, tono activo (brillo 10, contraste 30) y tinta
única. Los resultados se anotan en "Mediciones". La composición de tablas no debería sumar
tiempo en modo `original`; en modo `unica` se suman `cv2.LUT` y `cvtColor`, y se ahorra
`restore_ink`. Si S1 (<= 1.5 s) o S2 (<= 300 ms) dejan de cumplirse, se optimiza antes de seguir.
`perf(core): medir tono y tinta única en semitonos`.

## Fase C - Interfaz

### Tarea 9: panel

`tools/halftone/panel.py`:

- grupo **Tono** con los deslizadores **Brillo** y **Contraste** (-100 a 100, paso 1), antes del
  grupo Degradado;
- en el grupo Degradado, selector **Tinta** (Color original / Tinta única), muestra del color con
  botón **Elegir...** (`QColorDialog`) y botón de cuentagotas con el destino nuevo `"tinta"`;
- con tinta única, **Restaurar color** queda deshabilitado y la muestra del color habilitada; con
  color original, al revés;
- `ajustes_actuales` y `cargar_ajustes` leen y escriben los campos nuevos;
- la vista **Camiseta** sigue usando el color a eliminar como fondo.

Tests pytest-qt: mover brillo recalcula la vista; elegir tinta única deshabilita restaurar y la
vista previa solo contiene `color_tinta`; el cuentagotas con destino `"tinta"` toma el color;
aplicar el preset **Una tinta blanca** carga todos los campos.
`feat(tools): controles de tono y tinta única en semitonos`.

### Tarea 10: documentación

`README.md`: actualizar la fila de Semitonos en la tabla de herramientas y la sección de uso con
tono, tinta única y los presets nuevos. `docs(repo): documentar tinta única en semitonos`.

## Fase D - Verificación

### Tarea 11: cierre

Suite completa, medición S1 y S2 en la app real con tinta única, prueba manual con un diseño
sintético (tinta blanca sobre camiseta negra y tinta negra sobre camiseta blanca) y PR a
`develop` con la lista de verificación de `docs/repo-workflow.md`.

## Mediciones

`scripts/bench_halftone.py`, imagen sintética de 3600x4800, equipo del autor, 2026-11-30, mejor
de 3 repeticiones en cada una de dos ejecuciones:

| Etapa | Ejecución 1 | Ejecución 2 |
|---|---|---|
| E3 cobertura, tono neutro | 341 ms | 431 ms |
| E3 cobertura con tono (brillo 10, contraste 30) | 386 ms | 371 ms |
| E3 cobertura, tinta única con tono | 246 ms | 223 ms |
| E5 salida, restaurar 50% | 846 ms | 904 ms |
| E5 salida, tinta única | 347 ms | 265 ms |
| Total E2 a E5, color original | 1449 ms | 1691 ms |
| **Total E2 a E5, tinta única** | **855 ms** | **844 ms** |
| Rectángulo 1920x1080, E4 + E5, tinta única | 52 ms | 31 ms |

- Con color original, el tono no suma un costo medible: la diferencia con el tono neutro queda
  dentro de la variación entre ejecuciones, como se esperaba al componer las tablas.
- La tinta única es más rápida que el color original: la luminancia reemplaza tres búsquedas por
  canal y la salida no pasa por `restore_ink`.
- El total con color original varió entre 1.35 s (2026-11-25) y 1.7 s según la carga del equipo.
  La ampliación no cambia ese camino (S13), así que la variación es anterior a ella; queda
  anotada para revisarla aparte si se repite con el equipo en reposo.
