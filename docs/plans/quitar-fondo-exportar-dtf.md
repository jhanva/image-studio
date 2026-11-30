# Plan de implementación - Quitar fondo: exportar para DTF

Spec: [../spec.md](../spec.md), sección 9. Flujo: [../repo-workflow.md](../repo-workflow.md).
Rama: `feature/exportar-dtf` desde `develop`. Un commit por tarea; PR a `develop` (squash) al
final.

## Objetivo

Opción **Preparar para DTF** en la exportación de Quitar fondo: alfa binario con umbral,
contracción del borde y eliminación de motas. Desactivada por defecto, sin cambios en la salida
actual.

## Reutilización

| Pieza existente | Uso |
|---|---|
| `core.export.ExportSettings`, `compose`, `save` | Campos nuevos y el paso DTF dentro de `compose` |
| `pipeline.session.EditSession.export` | Ya compone y guarda; solo pasa el conteo de semitransparentes |
| `ui.export_dialog.ExportDialog` | Casilla y tres controles nuevos |
| `cv2.erode` con cruz y `cv2.connectedComponentsWithStats` | Contraer y quitar motas, igual que en Semitonos |

## Mapa de archivos

- Modificar: `src/image_studio/core/export.py`, `src/image_studio/pipeline/session.py`,
  `src/image_studio/ui/export_dialog.py`, `src/image_studio/tools/background_removal/editor.py`,
  `README.md`
- Tests modificados: `tests/core/test_export.py`, `tests/ui/test_export_dialog.py`,
  `tests/tools/test_editor.py`

Cada tarea sigue RED-GREEN y corre la suite completa antes del commit:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest
```

---

### Tarea 1: núcleo

`core/export.py`:

- `ExportSettings`: `alfa_dtf` (no), `umbral_alfa` (0.5, de 0.01 a 0.99), `contraer_px` (1, de 0
  a 5) y `motas_mm` (0.25, de 0 a 1), con validación;
- `dtf_alpha(alpha, umbral, contraer_px, motas_px) -> tuple[np.ndarray, int]`: binariza,
  erosiona en cruz, quita componentes opacos con caja menor que `motas_px`, y devuelve el alfa
  `uint8` y el número de píxeles que eran semitransparentes;
- `compose` lo aplica solo con fondo transparente y formato PNG o WebP; `motas_px` sale del DPI
  de la exportación o de 300.

Tests: V13, V14 y V15 con máscaras sintéticas (círculo con borde suave y motas sueltas); V16
(con `alfa_dtf` desactivado, la salida es idéntica byte a byte a la actual); con JPG o fondo
blanco no tiene efecto. `feat(core): exportación con alfa para DTF`.

### Tarea 2: sesión y conteo

`pipeline/session.py`: `export` devuelve también el conteo de semitransparentes binarizados
(o lo expone como `ultimo_conteo_dtf`) sin cambiar la firma que usa el editor hoy.

Tests: el conteo coincide con los píxeles con alfa entre 0 y 1 de la máscara.
`feat(pipeline): informar los semitransparentes binarizados`.

### Tarea 3: diálogo y editor

- `ExportDialog`: casilla **Preparar para DTF (sin semitransparencias)** y, debajo, **Umbral**
  (%), **Contraer borde** (px) y **Quitar motas** (mm), habilitados solo con la casilla activa y
  fondo transparente en PNG o WebP; `ajustes()` los incluye.
- Editor: recuerda la elección como el resto de `ExportSettings` e informa en la barra de
  estado el conteo de la tarea 2.

Tests pytest-qt: habilitación según formato y fondo; ida y vuelta de los ajustes; exportar con
la casilla activa produce alfa binario y muestra el mensaje.
`feat(ui): opción preparar para DTF al exportar`.

### Tarea 4: documentación y cierre

`README.md`: la opción y cuándo usarla. Suite completa, prueba manual con un recorte sintético
con borde suave y PR a `develop`. `docs(repo): documentar la exportación para DTF`.
