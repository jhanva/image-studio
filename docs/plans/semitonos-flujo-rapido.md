# Plan de implementación - Semitonos: flujo rápido

Spec: [../spec-semitonos.md](../spec-semitonos.md), sección 10. Flujo:
[../repo-workflow.md](../repo-workflow.md).
Rama: `feature/semitonos-flujo-rapido` desde `develop`. Un commit por tarea; PR a `develop`
(squash) al final.

## Objetivo

Que el caso habitual en Semitonos sea abrir y exportar: preset de fondo automático como preset
inicial, botones de frecuencia y un panel con los grupos avanzados plegados. El algoritmo, los
ajustes y la caché no cambian.

## Reutilización

| Pieza existente | Uso |
|---|---|
| `HalftoneSettings` (`knockout = auto`, `quitar_fondo`) | El preset nuevo no necesita campos nuevos |
| `PresetStore` / `HalftonePresetStore` | Lista de presets incluidos; el nuevo entra en `HALFTONE_PRESETS` |
| `HalftoneTool.preset_activo()` | Referencia del indicador de valores modificados |
| `controles.ControlesSemitonos` | Construcción de los grupos e ida y vuelta con los ajustes |
| Habilitación de LPI, ángulo y rejilla en Estocástico (`panel.py`) | Se extiende a los botones de frecuencia |
| `tests/core/test_halftone_regression.py` | Hashes de no regresión (S38) |

## Mapa de archivos

- Modificar: `src/image_studio/pipeline/halftone_presets.py`, `src/image_studio/ui/widgets.py`,
  `src/image_studio/tools/halftone/controles.py`, `src/image_studio/tools/halftone/panel.py`,
  `README.md` (el `CHANGELOG.md` se escribe al publicar la versión)
- Tests nuevos: `tests/ui/test_grupo_plegable.py`
- Tests modificados: `tests/pipeline/test_halftone_presets.py`,
  `tests/tools/test_halftone_tool.py`, `tests/core/test_halftone_regression.py` (solo si hace
  falta un caso por preset para S38)

Cada tarea sigue RED-GREEN y corre la suite completa antes del commit:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest
```

---

## Fase A - Preset

### Tarea 1: spec y plan

Commit de la sección 10 aprobada y este plan. `docs(spec): flujo rápido para semitonos`.

### Tarea 2: preset Fondo automático

`halftone_presets.py`:

- `"Fondo automático": HalftoneSettings(knockout=KnockoutMode.AUTO, quitar_fondo=True)` como
  primera entrada de `HALFTONE_PRESETS`;
- constante `PRESET_INICIAL = "Fondo automático"`.

`panel.py`: usar `PRESET_INICIAL` en `__init__` y en `borrar_preset` en lugar del literal
"Camiseta negra".

Tests:

- `test_halftone_presets.py`: la lista de incluidos empieza por Fondo automático y conserva los
  cuatro anteriores en su orden; el preset vale `knockout = auto`, `quitar_fondo = True` y el resto
  por defecto.
- `test_halftone_tool.py`: S36 (preset inicial al crear la herramienta y tras borrar un preset
  propio); adaptar la aserción que esperaba "Camiseta negra" (S42).
- S37: arte sintético (un círculo de varios colores sobre fondo sólido de color medio, por ejemplo
  `(70, 130, 200)`), abrir con el preset inicial y exportar: ningún píxel del fondo con tinta y
  algún píxel del círculo con tinta.

`feat(pipeline): preset de fondo automático en semitonos`.

### Tarea 3: no regresión de los presets anteriores

S38: con los ajustes de cada uno de los cuatro presets anteriores, la salida sobre las imágenes
sintéticas de `test_halftone_regression.py` es idéntica a la de 0.9.0. Si los casos actuales ya
cubren esos ajustes, basta con documentarlo en el test; si no, agregar los casos con hashes
calculados sobre `develop` antes de la Tarea 2. `test(core): no regresión de presets de semitonos`.

## Fase B - Panel

### Tarea 4: botones de frecuencia

`controles.py`: fila de seis botones marcables (20, 25, 30, 35, 40, 45) en un `QButtonGroup`
exclusivo, bajo la barra Frecuencia.

- El clic llama a `control_lpi.setValue(valor)`, que ya lanza `_cambio()`.
- Al cambiar el LPI (barra, control de trama, preset) se marca el botón que coincide o se
  desmarcan todos (`setExclusive(False)` mientras se desmarca).
- `panel.py`: se habilitan y deshabilitan junto con la barra de LPI según el patrón.

Tests: S39 (clic en 30; barra en 33 sin ninguno marcado; Estocástico los deshabilita; el control
de trama también actualiza la marca). `feat(tools): botones de frecuencia en semitonos`.

### Tarea 5: componente GrupoPlegable

`ui/widgets.py`: `GrupoPlegable(QWidget)` con:

- botón de título plano con flecha (`QToolButton` con `setArrowType`), que pliega o despliega un
  `QWidget` de contenido;
- `plegado()` / `set_plegado(bool)` y señal `plegado_cambio(bool)`;
- `set_marca(bool)`: punto junto al título;
- `contenido()` para agregarle un layout, de modo que los grupos actuales cambien
  `QGroupBox(titulo)` por `GrupoPlegable(titulo).contenido()` con poco código.

Tests en `tests/ui/test_grupo_plegable.py` con `qtbot`: clic en el título alterna la visibilidad
del contenido; `set_plegado` emite la señal; la marca se muestra y se oculta.
`feat(ui): grupo plegable`.

### Tarea 6: panel con grupos plegables y Ajuste fino

`controles.py`:

- Color a eliminar, Limpieza, Trama, Degradado, Ajuste fino, Tono, Desgaste, Impresión y
  Borradores pasan a `GrupoPlegable`; Preset sigue como `QGroupBox`.
- Degradado conserva alcance, peso, tinta y color de tinta; Ajuste fino recibe descartar,
  semitransparentes, bordes limpios, restaurar, punto y hueco mínimos y su etiqueta.
- Estado inicial según la tabla de 10.4.
- Indicador: cada grupo declara los nombres de campo de `HalftoneSettings` que contiene; tras cada
  cambio y al aplicar un preset, `set_marca` compara esos campos de `ajustes_actuales()` con
  `preset_activo()` o, si es `None`, con `HalftoneSettings()`. Impresión y Borradores no
  contienen campos de ajustes y no llevan marca.

Tests: S40 (plegar y desplegar todos deja `ajustes_actuales()` igual); S41 (desgaste con el grupo
plegado marca Desgaste; volver al valor del preset desmarca); el modo Tono (A) cambia alcance con
Degradado plegado; S42 (las pruebas del panel pasan sin otros cambios).
`feat(tools): panel de semitonos con grupos plegables`.

## Fase C - Cierre

### Tarea 7: documentación

`README.md`: preset Fondo automático como inicial y el flujo de abrir y exportar, botones de
frecuencia y grupos plegables. `docs(repo): documentar el flujo rápido de semitonos`.

### Tarea 8

Suite completa, prueba manual en la app (arte sobre fondo de color, foto sin fondo sólido, botones
de frecuencia con cada patrón, plegar y desplegar con valores modificados) y PR a `develop`.
