# Plan de implementación - Editar: Quitar fondo como modo

Spec: [../spec-editar.md](../spec-editar.md), sección 8. Flujo:
[../repo-workflow.md](../repo-workflow.md).
Rama: `feature/editar-quitar-fondo` desde `develop`. Un commit por tarea; PR a `develop`
(squash) al final.

## Objetivo

Que Quitar fondo sea el cuarto modo de Editar, con Aplicar y Cancelar como los otros modos, y que
la herramienta Quitar fondo deje la barra lateral. El motor, los modelos, el pipeline de recorte y
los presets no cambian.

## Reutilización

| Pieza existente | Uso |
|---|---|
| `pipeline/session.EditSession` | Máscara, pinceles, refinado e historial de trazos del modo |
| `pipeline/remover_cache.RemoverCache` | Ejecuta el pipeline con el preset; la primera vez carga el modelo |
| `pipeline/presets_store.PresetStore`, `ui/preset_dialog.PresetDialog` | Presets del modo |
| `engines/decontaminate.decontaminate` | Limpieza de color al aplicar |
| `ui/canvas` (`PincelInteraccion`, vista de refinar, `set_show_before`) | Pinceles y Ver original |
| `ui/export_dialog.ExportDialog`, `core/export` | Exportación de Editar |
| `EditDocSession` y su historial | El paso "Quitar fondo" |
| `tests/tools/test_editor.py` | Se traslada a las pruebas del modo (E21) |

## Mapa de archivos

- Crear: `src/image_studio/tools/edit/quitar_fondo.py` (panel del modo),
  `tests/tools/test_edit_quitar_fondo.py`
- Modificar: `src/image_studio/pipeline/session.py`, `src/image_studio/pipeline/edit_session.py`,
  `src/image_studio/tools/edit/panel.py`, `src/image_studio/ui/app.py`, `README.md`
- Eliminar: `src/image_studio/tools/background_removal/`, `tests/tools/test_editor.py`
- Tests modificados: `tests/pipeline/test_edit_session.py`,
  `tests/pipeline/test_session.py`, `tests/tools/test_edit_tool.py`,
  `tests/tools/test_abrir_documento.py`, `tests/ui/test_app.py`

Cada tarea sigue RED-GREEN y corre la suite completa antes del commit:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest
```

---

## Fase A - Pipeline

### Tarea 1: spec y plan

Commit de la sección 8 aprobada y este plan. `docs(spec): quitar fondo como modo de editar`.

### Tarea 2: resultado de la máscara y paso del historial

- `EditSession.resultado_final(limpiar_color) -> (rgb, alpha)`: el RGB limpiado con el alfa final
  (`decontaminate(doc.rgb, alpha)`) si se pide y hubo quitado de fondo, o el RGB del documento; el
  alfa es una copia. `export` pasa a usarlo, sin cambiar su salida.
- `EditDocSession.quitar_fondo(rgb, alpha)`: agrega el paso "Quitar fondo" con la resolución
  actual; valida que la forma coincida con la imagen actual.

Tests: el RGB limpiado coincide con `decontaminate` y el original sin limpieza; la exportación de
`EditSession` no cambia (pruebas existentes); el paso nuevo se deshace y rehace; forma distinta
lanza `ValueError`. `feat(pipeline): resultado de la máscara como paso de editar`.

## Fase B - Modo

### Tarea 3: panel y modo Quitar fondo

`tools/edit/quitar_fondo.py`: `PanelQuitarFondo` con preset, Guardar preset, Borrar preset, botón
Quitar fondo, pinceles Mover (V), Conservar (A), Borrar (E) y Refinar borde (R), Radio y Dureza.

`EditTool(cache, presets, matter=None)`:

- `MODOS` suma `quitar_fondo` (Ctrl+R); entrar crea la `EditSession` del modo con
  `sesion.documento()`; la vista muestra su alfa.
- Quitar fondo en segundo plano con `RemoverCache`; el modo queda ocupado mientras corre o refina.
- Pinceles con las señales de trazo del lienzo; refinado en segundo plano con el `Matter`.
- `hay_pendiente`: hubo quitado de fondo o hay trazos deshacibles en el modo.
- Deshacer y Rehacer: con cambios pendientes, los del `MaskHistory`; sin ellos, los de Editar.
- Aplicar: `resultado_final(limpieza_color del preset)` y `EditDocSession.quitar_fondo`.
- Cancelar: descarta la sesión del modo.
- Ver original (B) dentro del modo.

Tests (`test_edit_quitar_fondo.py`, trasladando los de `test_editor.py` con removedor y matter
falsos): E14, E15, E16, E20, presets, ocupado durante el quitado y el refinado, error del removedor,
cambio de modo con pendiente. `feat(tools): quitar fondo como modo de editar`.

### Tarea 4: Pegar, exportar y Abrir en

- Acción Pegar (Ctrl+V) en Editar, con `qimage_to_arrays`.
- Exportar con `ExportDialog` (formato, fondo, margen, Preparar para DTF), con `dpi` del documento
  y el informe de semitransparentes binarizados en la barra de estado.
- `DESTINOS` sin Quitar fondo.

Tests: E18, E19, Abrir en solo ofrece Semitonos y Vectorizar; las pruebas de exportación de
Editar siguen pasando. `feat(tools): pegar y exportación completa en editar`.

## Fase C - Suite

### Tarea 5: retirar la herramienta Quitar fondo

- `ui/app.crear_herramientas`: `[EditTool(cache, presets), HalftoneTool(), VectorizeTool()]`; abrir
  con una ruta carga en Editar.
- Eliminar `tools/background_removal/` y `tests/tools/test_editor.py` (sus casos ya están en la
  Tarea 3).
- Ajustar `test_app.py` y `test_abrir_documento.py`.

Tests: E13, E17, E22 (prueba de fronteras existente).
`refactor(tools): retirar la herramienta quitar fondo de la barra lateral`.

### Tarea 6: documentación

`README.md`: Quitar fondo como modo de Editar, atajos (Ctrl+R, Conservar A), inicio rápido,
estructura de carpetas y tabla de herramientas. `docs(repo): documentar quitar fondo en editar`.

### Tarea 7

Suite completa, prueba manual en la app real (quitar fondo con el modelo, pinceles, refinar,
aplicar, deshacer, encadenar recorte, quitar fondo y tamaño, exportar para DTF, pegar) y PR a
`develop`.
