# Plan de implementación - Semitonos: interacción en pantalla

Spec: [../spec-semitonos.md](../spec-semitonos.md), sección 9. Flujo:
[../repo-workflow.md](../repo-workflow.md).
Rama: `feature/semitonos-interaccion` desde `develop`. Un commit por tarea; PR a `develop`
(squash) al final.

## Objetivo

Que Semitonos se ajuste en vivo y directamente sobre la imagen: cálculo en vivo durante el
arrastre, modos de interacción del lienzo, control de trama, ajuste directo de tono, lupa al
100%, comparador, sonda y tolerancia desde el cuentagotas, con el panel reorganizado para
sostenerlo.

## Reutilización

| Pieza existente | Uso |
|---|---|
| `HalftoneSession.render(rect, generacion)` y su vista parcial | Zona visible, lupa y comparador |
| `pipeline/etapas.py` (`SesionPorEtapas`) | Generación y abandono entre etapas, base del cálculo en vivo |
| `CanvasView`: zoom, paneo, señales de trazo | Se conserva; el pincel pasa a ser un modo que emite las mismas señales |
| `ImageLayer` | Dibuja el comparador recortando cada imagen a su lado de la línea |
| `screen_for`, `snap_screen` | Valores efectivos del control de trama |
| `cleanup.similar` | Resaltado de la tolerancia sobre la zona visible |
| `workers.ejecutar` | Cálculos en segundo plano |
| `ui/widgets.Deslizador` | Señales de inicio y fin de arrastre de las barras (gesto) |

## Mapa de archivos

- Crear: `src/image_studio/ui/calculo_en_vivo.py`, `src/image_studio/ui/canvas/interaccion.py`,
  `src/image_studio/ui/canvas/superposicion.py`, `src/image_studio/tools/halftone/controles.py`,
  `src/image_studio/tools/halftone/interacciones.py`, `scripts/bench_interaccion.py`
- Modificar: `src/image_studio/ui/canvas/view.py`, `src/image_studio/ui/canvas/layer.py`,
  `src/image_studio/ui/widgets.py`, `src/image_studio/tools/halftone/panel.py`,
  `src/image_studio/tools/vectorize/panel.py`, `src/image_studio/pipeline/halftone_session.py`,
  `README.md`
- Tests nuevos: `tests/ui/test_calculo_en_vivo.py`, `tests/ui/test_interaccion.py`,
  `tests/tools/test_halftone_interacciones.py`
- Tests modificados: `tests/ui/test_view.py`, `tests/ui/test_layer.py`,
  `tests/pipeline/test_halftone_session.py`, `tests/tools/test_halftone_tool.py`,
  `tests/tools/test_vectorize_tool.py`
- Sin cambios: `tests/tools/test_editor.py` (S35)

Cada tarea sigue RED-GREEN y corre la suite completa antes del commit:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest
```

---

## Fase A - Cálculo en vivo

### Tarea 1: spec y plan

Commit de la sección 9 aprobada y este plan. `docs(spec): interacción en pantalla para semitonos`.

### Tarea 2: componente de cálculo en vivo

`ui/calculo_en_vivo.py`: `CalculoEnVivo(QObject)` con:

- `cambio()`: calcula la zona visible de inmediato si está libre; si no, marca pendiente;
- `iniciar_gesto()` y `terminar_gesto()`: durante un gesto no se lanza el cálculo completo;
- un temporizador de 400 ms sin cambios para el cálculo completo;
- funciones inyectadas `calcular_parcial(generacion)` y `calcular_completo(generacion)`, para
  probarlo sin la herramienta.

Tests con funciones falsas y `qtbot`: S29 (diez cambios durante un cálculo dan un solo cálculo
más, con los últimos ajustes), S28 (sin cálculo completo durante el gesto; empieza 400 ms después
del último cambio). `feat(ui): cálculo en vivo compartido`.

### Tarea 3: gestos de las barras

`ui/widgets.Deslizador`: señales `gesto_inicio` y `gesto_fin` con `sliderPressed` y
`sliderReleased`. Test de las señales. `feat(ui): gestos en el deslizador`.

### Tarea 4: Semitonos y Vectorizar con cálculo en vivo

Reemplazar el temporizador de espera de los dos paneles por `CalculoEnVivo`. En Vectorizar, la
regla de "el más reciente gana" con la imagen completa.

Tests: mover una barra de forma continua actualiza la vista antes de soltarla; las pruebas
existentes de los dos paneles siguen pasando. `feat(tools): semitonos y vectorizar en vivo`.

## Fase B - Lienzo

### Tarea 5: modos de interacción

`ui/canvas/interaccion.py`: `InteraccionLienzo` (presionar, mover, soltar, sobrevolar, tecla,
cancelar) y `PincelInteraccion`, que emite `trazo_inicio`, `trazo_mueve` y `trazo_fin`.
`CanvasView.set_interaccion(modo)` delega en el modo y conserva zoom, paneo (botón central y
espacio más arrastre) y ajuste. `pintura_habilitada` queda como atajo del modo pincel.

Tests: un modo de prueba recibe los eventos en coordenadas de escena; el paneo con espacio
funciona con cualquier modo; S35 (`tests/tools/test_editor.py` sin cambios).
`refactor(ui): modos de interacción del lienzo`.

### Tarea 6: superposición

`ui/canvas/superposicion.py`: `Rotulo` (texto con fondo, tamaño fijo en pantalla), `Manija`
(círculo arrastrable) y `Guia` (líneas cosméticas). Tests de que ignoran el zoom.
`feat(ui): rótulos y manijas sobre el lienzo`.

## Fase C - Semitonos

### Tarea 7: dividir el panel

Mover a `controles.py` los grupos del panel, `ajustes_actuales` y `cargar_ajustes`; dejar en
`panel.py` la herramienta, la sesión, el cálculo y la exportación. Sin cambios de comportamiento:
las pruebas del panel pasan igual. `refactor(tools): dividir el panel de semitonos`.

### Tarea 8: control de trama (G)

`interacciones.py`: `TramaInteraccion` según 9.4 (ángulo por el giro, LPI logarítmico de 40 a
240 px, Shift a pasos, rótulo con valor pedido y efectivo, celdas guía, doble clic al preset, Esc).

Tests: S31 (girar 90 grados desde 22.5 da 112.5; con Shift, múltiplo de 7.5); S30 (Esc deja los
ajustes como al empezar); las barras siguen al gesto. `feat(tools): control de trama sobre la imagen`.

### Tarea 9: ajuste directo de tono (A)

`TonoInteraccion` según 9.5 (alcance y peso; con Alt, brillo y contraste; Shift fino; rótulo).

Tests: escalas de 4 y 3 px; Alt y Shift; S30. `feat(tools): ajuste directo de tono`.

### Tarea 10: lupa (L)

Lupa de 256x256 px de pantalla según 9.6, con `HalftoneSession.render` del rectángulo bajo el
cursor y "el más reciente gana"; oculta con zoom de 100% o más.

Tests: S32 (la lupa muestra exactamente el render del rectángulo); se oculta con zoom real.
`feat(tools): lupa al 100%`.

### Tarea 11: comparador (K)

`ImageLayer.set_division(x | None)`: dibuja el original a la izquierda y el resultado a la derecha;
línea arrastrable en el lienzo.

Tests: con la división en x, los píxeles pintados a cada lado vienen de la imagen correcta.
`feat(ui): comparador antes y después`.

### Tarea 12: sonda

`HalftoneSession.sondear(x, y) -> Sonda` (RGB, cobertura, tinta, visible) según 9.8; la barra de
estado se actualiza a 10 por segundo como máximo.

Tests: S33 (coincide con la salida completa en 1000 píxeles al azar, con la cobertura en caché y
sin ella). `feat(pipeline): sonda de un píxel en semitonos`.

### Tarea 13: tolerancia desde el cuentagotas

En el modo de **Agregar color a borrar**: arrastre que fija la tolerancia (1% cada 3 px, de 0 a
50%) con resaltado de la zona visible; al soltar agrega el color y recalcula; un clic sin arrastre
se comporta como hoy.

Tests: S34 (el resaltado coincide con lo que borra la limpieza en la zona visible); clic sin
arrastre igual que antes. `feat(tools): tolerancia desde el cuentagotas`.

## Fase D - Cierre

### Tarea 14: medición

`scripts/bench_interaccion.py`: abre la imagen de 3600x4800 en la herramienta real con zoom para
una zona de 800x600, simula un arrastre del control de trama con eventos de mouse cada 16 ms
durante 3 s bajo un bucle de eventos real (no `QTest.qWait`, que retiene el GIL) y mide el
intervalo entre actualizaciones de la vista. S27: intervalo máximo de 100 ms. Resultados en
"Mediciones". `perf(tools): medir la interacción en pantalla`.

### Tarea 15: documentación

`README.md`: modos y atajos (G, A, L, K), sonda, tolerancia desde el cuentagotas y cálculo en
vivo. `docs(repo): documentar la interacción en pantalla`.

### Tarea 16

Suite completa, prueba manual en la app (cada interacción, con zoom y ajustada a la ventana) y PR
a `develop`.

## Mediciones

`scripts/bench_interaccion.py`, herramienta real con la imagen sintética de 3600x4800, arrastre
del control de trama con un evento de ratón cada 16 ms durante 3 s, bajo un bucle de eventos
real; equipo del autor, 2026-12-02, dos ejecuciones:

| Vista | Actualizaciones en 3 s | Intervalo mediano | p95 | Máximo |
|---|---|---|---|---|
| Zoom al 100% (zona de 813x643) | 93 / 109 | 31 / 26 ms | 36 / 36 ms | 55 / 44 ms |
| Ajustada a la ventana (toda la imagen) | 3 / 3 | 799 / 782 ms | 808 / 808 ms | 809 / 811 ms |

**S27 se cumple** (máximo de 100 ms con la zona de 800x600): unos 35 cuadros por segundo.

La primera medición mostró un defecto de diseño: con eventos cada 16 ms y cálculos de 22 ms,
cada cambio dejaba viejo al cálculo en curso. `render` lo abandonaba entre etapas y el panel
descartaba los que terminaban, así que durante un arrastre continuo la vista podía no cambiar
nunca (con la imagen entera visible no cambió ni una vez en 3 s). Corrección: el cálculo parcial
no se abandona y la vista muestra cualquier resultado más nuevo que el que está en pantalla; el
cálculo completo sí se abandona, y "vista al día" solo se marca con la imagen completa de la
generación actual.

Con la imagen entera visible, el cálculo parcial es la imagen completa (unos 0.8 s); para ver los
puntos en vivo a ese zoom está la lupa (9.6), que calcula 256x256 px.
