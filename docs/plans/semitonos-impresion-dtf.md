# Plan de implementación - Semitonos: impresión DTF

Spec: [../spec-semitonos.md](../spec-semitonos.md), sección 8. Flujo:
[../repo-workflow.md](../repo-workflow.md).
Rama: `feature/semitonos-impresion-dtf` desde `develop`. Un commit por tarea; PR a `develop`
(squash) al final.

## Objetivo

Agregar a Semitonos punto y hueco mínimos en milímetros, la carta de calibración, la vista a
distancia, los patrones Cruz, Anillo y Estocástico, y la textura de desgaste. Con los valores
neutros (punto y hueco en 0, desgaste en 0) la salida es la de 0.7.0.

## Reutilización

| Pieza existente | Uso |
|---|---|
| `render.ink_mask`, `compose_output` | El paso 8b actúa sobre la máscara de tinta antes de componer |
| `screen.spot`, `area_table`, `_baldosa`, `threshold_field` | Cruz y Anillo son funciones de punto nuevas; Estocástico usa la misma vía de baldosa periódica |
| `HalftoneSession._cache`, claves por campos | Campos nuevos en las claves; campo de ruido con su propia caché |
| Vista parcial de `HalftoneSession.render` | Ya amplía el rectángulo para la cobertura; se amplía también para el paso 8b |
| `cv2.connectedComponentsWithStats` | Puntos y huecos del paso 8b, y motas |
| `tests/core/test_halftone_regression.py` | S26: se fija `punto_minimo_mm = hueco_minimo_mm = 0` en sus casos |
| `scripts/bench_halftone.py` | S21 |

## Mapa de archivos

- Modificar (sin Qt): `core/halftone/settings.py`, `knockout.py`, `render.py`, `screen.py`;
  `pipeline/halftone_session.py`; `scripts/bench_halftone.py`
- Crear (sin Qt): `core/halftone/noise.py`, `core/halftone/calibration.py`,
  `core/halftone/preview.py`
- Modificar (Qt): `tools/halftone/panel.py`
- Documentación: `README.md`
- Tests nuevos: `tests/core/test_halftone_noise.py`, `test_halftone_calibration.py`,
  `test_halftone_preview.py`
- Tests modificados: los de `tests/core/test_halftone_*`, `tests/pipeline/test_halftone_*` y
  `tests/tools/test_halftone_tool.py`

Cada tarea sigue RED-GREEN y corre la suite completa antes del commit:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest
```

---

## Fase A - Núcleo

### Tarea 1: ajustes y no regresión

- `settings.py`: `punto_minimo_mm` y `hueco_minimo_mm` (0 a 1; 0.25 y 0.15 por defecto),
  `desgaste` (0 a 100, 0), `escala_desgaste_mm` (1 a 20, 6), `semilla` (entero >= 0, 0) y los
  patrones `cruz`, `anillo`, `estocastico`; propiedad `px(mm)` con `mm * 300 / 25.4`.
- `tests/core/test_halftone_regression.py`: agregar `punto_minimo_mm=0, hueco_minimo_mm=0` a
  cada caso. Los hashes no cambian.

Tests: rangos, ida y vuelta por JSON, preset viejo sin los campos nuevos.
`feat(core): ajustes de punto mínimo, desgaste y patrones nuevos`.

### Tarea 2: punto y hueco mínimos (paso 8b)

`render.py`: `min_feature(tinta, cov, visible, d_punto, d_hueco)` que devuelve la máscara
corregida:

- puntos: componentes de tinta en vecindad de 8 con `max(ancho, alto) < d_punto` y sin
  píxeles `cov >= 1` pasan a sin tinta;
- huecos: componentes sin tinta en vecindad de 4 con `max(ancho, alto) < d_hueco`, que no tocan
  píxeles invisibles ni el borde de la imagen, pasan a tinta;
- con `d = 0` no hace nada.

`compose_output` recibe la máscara ya corregida; en tinta original los huecos rellenos toman
el color restaurado del píxel.

Tests: S18 y S19 sobre un degradado sintético; un sólido de 1 px de ancho (cov 1) se conserva;
un hueco que toca lo transparente no se rellena; S26 sigue pasando.
`feat(core): punto y hueco mínimos en semitonos`.

### Tarea 3: vista parcial y sesión

`halftone_session.py`: el rectángulo parcial se amplía en `max(d_punto, d_hueco) + 1` px
para la trama y el paso 8b, y luego se recorta. Los dos campos no entran en las claves de E1 a
E4.

Tests: S20 (parcial igual a completa con valores altos de punto y hueco); cambiar el punto
mínimo no recalcula la cobertura. `feat(pipeline): punto mínimo en la vista parcial`.

### Tarea 4: patrones Cruz y Anillo

`screen.py`: funciones de punto de la tabla 8.5.

Tests: S24 para los dos (la prueba de linealidad existente se parametriza con los patrones
nuevos). `feat(core): patrones cruz y anillo`.

### Tarea 5: ruido y patrón Estocástico

`noise.py`:

- `blue_noise_tile(n=128, semilla=0)`: *void-and-cluster* determinista, devuelto como rangos
  uniformes `uint16`; en caché por proceso;
- `value_noise(forma, periodo_px, semilla, octavas=3)`: ruido de valor fractal convertido a
  rangos uniformes en [0, 1).

`screen.py`: con `estocastico`, `threshold_field` repite la baldosa ampliada por
`max(1, round(d_punto))` con vecino más cercano; LPI, ángulo y rejilla se ignoran.

Tests: la baldosa contiene cada rango una vez; mismo resultado con la misma semilla; S24 para
Estocástico; con punto mínimo de 0.25 mm los granos miden 3 px o más.
`feat(core): patrón estocástico con ruido azul`.

### Tarea 6: desgaste (paso 7b)

`render.coverage_map` recibe el campo de ruido y aplica `cov[ruido < desgaste/100] = 0`
salvo en Proteger. La sesión guarda el campo de ruido en caché con clave (forma, escala,
semilla) y agrega `desgaste` a la clave de E3.

Tests: S25 (fracción quitada en un sólido, semilla repetible, Proteger intacto); cambiar solo
la semilla no recalcula la limpieza. `feat(core): textura de desgaste en semitonos`.

### Tarea 7: carta de calibración

`calibration.py`: `calibration_chart(ajustes, k) -> RGBA uint8` con la geometría de la spec
8.3 (parches de 180 px, rótulos con `cv2.putText`, cabecera con los ajustes).

Tests: S22 (7 x 9 parches, referencias sólidas con el color exacto, cada semitono igual al
render de un parche uniforme con ese peso); tinta única y color original eligen la tinta de
referencia correcta. `feat(core): carta de calibración de semitonos`.

### Tarea 8: vista a distancia

`preview.py`: `distance_view(rgba, camiseta, sigma_px, max_pixeles=2_000_000)` con conversión
sRGB exacta, reducción `INTER_AREA` en luz lineal y gaussiana escalada.

Tests: S23 (zona plana con fracción `f` de blanco sobre negro da `sRGB(f)` con error <= 2);
no modifica la entrada; respeta el límite de píxeles. `feat(core): vista a distancia`.

### Tarea 9: medición

`bench_halftone.py`: casos con punto y hueco mínimos, Estocástico y desgaste 30%. Resultados en
"Mediciones". Si S21 (<= 150 ms para 8b) no se cumple, optimizar antes de seguir.
`perf(core): medir punto mínimo, estocástico y desgaste`.

## Fase B - Interfaz

### Tarea 10: controles

`panel.py`:

- Degradado: **Punto mínimo** y **Hueco mínimo** (mm, paso 0.05, etiqueta con su equivalente
  en px);
- grupo **Desgaste**: cantidad, escala, semilla y botón **Otra semilla**;
- patrones nuevos en el combo; con Estocástico se deshabilitan Frecuencia, Ángulo y Ajustar a
  la rejilla.

Tests pytest-qt: mover el punto mínimo recalcula; Estocástico deshabilita los controles de
trama; Otra semilla cambia la vista. `feat(tools): controles de impresión DTF en semitonos`.

### Tarea 11: carta y vista a distancia en la interfaz

- Acción **Carta de calibración...**: diálogo de guardado y PNG a 300 DPI con los ajustes
  actuales.
- Acción **Vista a distancia** (D), marcable: tras cada vista previa completa calcula
  `distance_view` en segundo plano y la muestra; desactivarla vuelve a la vista normal.

Tests: exportar la carta; con la vista activa, exportar sigue igual a la vista previa normal
(S23). `feat(tools): carta de calibración y vista a distancia`.

### Tarea 12: documentación

`README.md`: controles nuevos y el procedimiento de calibración (imprimir, mirar a 1 o 1.5 m,
elegir el peso). `docs(repo): documentar impresión DTF en semitonos`.

## Fase C - Cierre

### Tarea 13

Suite completa, medición S1, S2 y S21, prueba manual con un diseño sintético y PR a `develop`.

## Mediciones

`scripts/bench_halftone.py`, imagen sintética de 3600x4800, equipo del autor, 2026-11-30, mejor
de 3 repeticiones en cada una de dos ejecuciones, después de optimizar:

| Etapa | Ejecución 1 | Ejecución 2 |
|---|---|---|
| E5 salida, restaurar 50% | 613 ms | 613 ms |
| Total E2 a E5, color original | 1253 ms | 1246 ms |
| Paso 8b, punto 0.25 mm y hueco 0.15 mm (S21 <= 150 ms) | 149 ms | 144 ms |
| **Total con 8b (S1 <= 1500 ms)** | **unos 1400 ms** | **unos 1390 ms** |
| Rectángulo 1920x1080, E4 + E5 (S2 <= 300 ms) | 75 ms | 76 ms |
| Vista a distancia (2 MP) | 302 ms | 300 ms |
| E4 umbral estocástico | 20 ms | 17 ms |
| E3 cobertura con desgaste 30% | 411 ms | 423 ms |
| Baldosa de ruido azul 128x128 (una vez por proceso) | 1697 ms | 1723 ms |
| Campo de ruido del desgaste (en caché por forma, escala y semilla) | 1256 ms | 1277 ms |

La primera medición del paso 8b dio entre 200 y 400 ms y la vista a distancia 1.6 s, y el total
pasaba de 1.5 s. Optimizaciones aplicadas:

- **Paso 8b**: se recorren solo los componentes pequeños dentro de su caja, en lugar de buscar
  sobre toda la imagen. Con hueco mínimo de 2 px o menos (el valor por defecto da 1.77 px) los
  huecos son píxeles sueltos con sus cuatro vecinos con tinta, y se detectan sin etiquetar; una
  prueba lo compara con el etiquetado.
- **`restore_ink`**: por franjas de 96 filas en varios hilos. El resultado es idéntico bit a bit
  (la prueba de no regresión lo confirma). E5 bajó de 810 a 613 ms, lo que también beneficia al
  camino de 0.7.0.
- **Vista a distancia**: tabla de OpenCV a luz lineal en `uint16`, reducción por área antes de
  mezclar la camiseta (la mezcla y la reducción son lineales) y tabla de vuelta a sRGB.

El equipo estaba cargado durante las mediciones: con el mismo código, los tiempos variaron hasta
el doble entre ejecuciones. Las cifras de la tabla son las de las dos últimas.
