# Image Studio - Spec: Vectorizar

Estado: aprobada; enfoque revisado el 2026-11-30 (trazado propio, ver sección 2)
Fecha: 2026-11-30
Autor: Johan (jhanva)

## 1. Problema y contexto

Muchos logos y artes planos llegan como JPG pequeños, PNG sacados de redes o capturas de
pantalla: bordes pixelados, artefactos de compresión y colores sucios. Para imprimir en DTF a
300 DPI hay que redibujarlos o ampliarlos. Un vector limpio resuelve el problema de raíz: se
puede imprimir nítido a cualquier tamaño y sirve también para corte y bordado.

En el mercado, este trabajo se hace con servicios web de suscripción (unos 10 USD al mes) o con
el calco de Illustrator o CorelDRAW.

Usos:

- **Entrada**: logos, tipografía, ilustraciones planas con pocos colores (de 2 a 16), en PNG o
  JPG, de 200 a 3000 px.
- **No es para fotos**: una foto vectorizada se posteriza. La herramienta lo advierte, pero no
  lo impide.
- **Una imagen a la vez**, con vista previa y ajustes, como el resto de la suite.

La herramienta es independiente: el PNG que exporta se puede abrir después en Semitonos.

## 2. Enfoque elegido y justificación

**Trazado propio con numpy y OpenCV, sin dependencias nuevas**: cuantización a una paleta,
contornos subpíxel de cada capa de color, detección de esquinas y ajuste de curvas Bézier
cúbicas. El render de los trazados también es propio (`cv2.fillPoly`), así que la vista previa,
el PNG exportado y la medición de calidad dibujan exactamente lo mismo.

| Enfoque | Resultado |
|---|---|
| A. Trazado propio con OpenCV | **Elegido.** Sin dependencias nuevas ni código nativo de terceros: un error no puede cerrar la app. Control total del resultado |
| B. VTracer (Rust, paquete `vtracer`) | Descartado tras la verificación del 2026-11-30: la 0.6.15 (licencia MIT, archivo incluido) provoca un fallo de segmentación con Python 3.14 en sus funciones en memoria y en la de archivos con parámetros. La 1.0.0 funcionó en las pruebas, pero se publicó ese mismo día y es una reescritura completa. Un fallo nativo no se puede capturar y cerraría la app |
| C. Potrace | Descartado: licencia GPL-2 y solo un color |

Principios de diseño del trazado (sección 3.3): pila de capas para que no queden rendijas entre
colores vecinos, contorno subpíxel para que las formas no se encojan medio píxel, y esquinas
explícitas para que las letras y los logos geométricos conserven sus vértices.

## 3. Diseño detallado

### 3.1 Flujo

1. **Abrir** la imagen (mismos formatos que el quitafondos). El alfa original se respeta: lo
   transparente no se traza.
2. **Limpiar** (opcional, activo por defecto): dos pasadas de filtro bilateral para quitar
   artefactos JPEG sin redondear las esquinas. No se usa mediana: por canal inventa colores donde
   se tocan dos colores distintos.
3. **Quitar fondo sólido** (opcional): mismo criterio que Semitonos (`core/halftone/cleanup.py`):
   el color dominante del marco de 1 px, eliminado por inundación desde el borde con tolerancia.
4. **Cuantizar** a `colores` colores: k-means en Lab sobre los píxeles visibles (submuestreo a
   200 mil píxeles como máximo, semilla fija), y asignación de cada píxel al centro más cercano.
   Los grupos delgados (al erosionar 1 px queda menos del 20%) cuyo color es una mezcla de otros
   dos (en RGB, a menos de 30 del segmento entre ellos: el antialiasing mezcla en sRGB) son píxeles de borde y se reparten entre los
   demás. El color de cada entrada es la media del 50% de sus píxeles más cercanos al centro.
   La paleta resultante se muestra y cada color se puede reemplazar por otro o fusionar con
   otro.
5. **Trazar** cada capa de color (3.3) y obtener los trazados.
6. **Mostrar** el render de los trazados sobre tablero o sobre un color, con zoom y
   antes/después. La vista se renderiza hasta 4 veces el tamaño de la imagen (4 MP como
   máximo) para que se vea la suavidad del vector.
7. **Exportar** SVG, o PNG a 300 DPI al ancho de impresión elegido.

### 3.2 Componentes

```
src/image_studio/
  core/vector/              # Python puro, sin Qt
    settings.py             # VectorSettings y validación
    quantize.py             # limpieza, k-means en Lab, paleta, fusionar y reemplazar colores
    trace.py                # capas apiladas, contornos subpíxel, esquinas, ajuste de Bézier
    bezier.py               # ajuste de curvas cúbicas (Schneider) y aplanado
    svg.py                  # escritura del SVG y render de trazados a RGBA con cv2.fillPoly
  pipeline/
    vector_session.py       # imagen, paleta, caché por etapas, generación, exportar SVG y PNG
  tools/vectorize/
    panel.py                # Tool "Vectorizar": controles, paleta, lienzo, exportar
```

- `core/vector` reutiliza `core/halftone/cleanup.py` para quitar el fondo sólido.
- `panel` reutiliza `ui.canvas.CanvasView` y `workers.ejecutar`.
- No hay módulo en `engines/`: el trazado no usa IA ni modelos.
- La asignación de cada píxel a su color de la paleta mide distancias LAB por bloques de filas
  (unos 260 000 píxeles por bloque) y no con una matriz de todos los píxeles por todos los
  colores: con 4 MP y 16 colores, el pico de memoria de la cuantización bajó de 590 a 132 MB con
  la misma paleta y los mismos índices. El aviso de posterización se guarda con la cuantización
  y no se rehace al editar la paleta o el trazado.

### 3.3 Trazado

Entrada: índices de color por píxel (`int16`, -1 en lo transparente) y la paleta.

1. **Orden de capas**: los colores se ordenan por área de mayor a menor.
2. **Pila**: la máscara de la capa `i` es la unión de los píxeles de los colores `i` en adelante.
   Cada capa cubre también lo que se pinta encima, así que al apilarlas no quedan rendijas entre
   colores vecinos y las capas grandes quedan con formas simples.
3. **Contorno subpíxel**: la máscara se suaviza con una gaussiana de `suavizado` px, se amplía
   `K` veces con interpolación lineal (`K` = 4 hasta 1 MP y 2 por encima) y se umbraliza al 50%;
   `cv2.findContours` con `RETR_CCOMP` y `CHAIN_APPROX_NONE` da contornos exteriores y huecos,
   que se llevan a coordenadas de la imagen (un píxel `i` ocupa `[i, i + 1]`).
4. **Manchas**: se descartan los contornos (exteriores y huecos) de área menor que
   `quitar_manchas` px².
5. **Esquinas**: sobre el contorno remuestreado a 1 px de paso, el giro en cada punto es el
   ángulo entre los tramos que lo rodean, saltando la zona que redondea el suavizado
   (`ceil(2 * suavizado)` px) y tomando 4 px a cada lado. Los puntos con giro mayor que
   `180 - esquinas` grados que son máximos locales son esquinas. Así una esquina de 90 grados
   mide 90 con cualquier suavizado, y un círculo de 6 px de radio mide unos 81.
6. **Curvas**: cada tramo entre esquinas se ajusta con Bézier cúbicas por el método de
   Schneider (mínimos cuadrados con reparametrización de Newton y división recursiva) con un
   error máximo de `precision` px. Un contorno sin esquinas se ajusta como curva cerrada.
7. **Salida**: un trazado por capa (`M ... C ... Z` de todos sus contornos) con el color de la
   capa y `fill-rule="evenodd"`, que resuelve los huecos y las islas dentro de huecos.

### 3.4 Parámetros (`VectorSettings`)

| Parámetro | Por defecto | Rango | Uso |
|---|---|---|---|
| Limpiar artefactos | sí | sí / no | 3.1, paso 2 |
| Quitar fondo sólido | sí | sí / no | 3.1, paso 3 |
| Quitar ese color dentro del arte | no | sí / no | 3.1, paso 3: también los huecos encerrados (interior de letras) |
| Tolerancia del fondo | 8% | 0 a 50% | 3.1, paso 3 |
| Colores | 6 | 2 a 16 | 3.1, paso 4 |
| Suavizado | 1.0 px | 0.3 a 3 px | 3.3, paso 3 |
| Quitar manchas | 16 px² | 0 a 400 px² | 3.3, paso 4 |
| Esquinas | 95° | 0 a 180° | 3.3, paso 5 (0: ninguna esquina, todo curvo; 180: toda dirección que gira es esquina) |
| Precisión | 0.5 px | 0.1 a 3 px | 3.3, paso 6 |

La paleta editada (reemplazos y fusiones) es parte de la sesión, no de los ajustes.

### 3.5 Caché por etapas

| Etapa | Se recalcula cuando cambia |
|---|---|
| V1 Limpieza | Imagen, limpiar artefactos, quitar fondo, tolerancia |
| V2 Cuantización | V1, colores |
| V3 Paleta aplicada | V2, reemplazos y fusiones |
| V4 Trazados | V3, suavizado, quitar manchas, esquinas, precisión |
| V5 Vista | V4, tamaño de la vista |

Cada cambio incrementa una generación y lanza el cálculo tras 300 ms sin nuevos cambios; un
resultado de generación vieja se descarta, como en Semitonos.

### 3.6 Exportación

- **SVG**: escrito por `core/vector/svg.py`, con `width` y `height` en pulgadas según el ancho
  de impresión elegido, `viewBox` en píxeles de la imagen y coordenadas con 2 decimales.
- **PNG**: render de los trazados con `cv2.fillPoly` (curvas aplanadas, coordenadas subpíxel)
  al ancho de impresión a 300 DPI (la casilla está en centímetros: desde 2,54 cm, sin máximo; 25 cm por defecto), sin antialiasing:
  el alfa es binario, como necesita el DTF; 300 DPI en los metadatos.
- Exportación a PDF: excluida de esta versión.

### 3.7 Casos límite

| Caso | Manejo |
|---|---|
| Foto o degradado | Aviso si la imagen tiene más de 64 colores distintos después de la limpieza y el error medio de cuantización es alto: el resultado se verá posterizado |
| Texto muy pequeño (menos de 10 px de alto) | Quitar manchas y Suavizado pueden borrarlo; la ayuda sugiere bajarlos |
| Imagen muy grande (más de 4 MP) | Se traza a 4 MP como máximo (Lanczos con el color premultiplicado por el alfa) para mantener el tiempo; el vector no pierde nitidez al imprimirse |
| Imagen con alfa | Lo transparente queda fuera de la cuantización y del trazado |
| Rutas con tildes y ñ | Se cargan y exportan correctamente |

### 3.8 Pruebas

- **Unidad**: cuantización sobre imágenes sintéticas (formas planas con ruido JPEG simulado): la
  paleta recupera los colores originales con un error de menos de 3 ΔE; fusionar y reemplazar.
- **Bézier**: el ajuste de un arco y de una recta queda dentro de la precisión pedida; aplanar
  una curva conserva sus extremos.
- **Trazado**: un cuadrado conserva sus cuatro esquinas; un círculo sale sin esquinas; un anillo
  tiene exterior y hueco; las capas apiladas no dejan píxeles sin cubrir entre colores vecinos.
- **Calidad**: formas sintéticas (círculos, letras dibujadas con OpenCV, polígonos de 3 colores)
  a 400 px, vectorizadas y renderizadas a 4 veces su tamaño, frente a las mismas formas
  dibujadas a ese tamaño: IoU por color >= 0.95.
- **Interfaz (pytest-qt)**: abrir, cambiar colores, recibir la vista, exportar SVG y PNG.
- El test de fronteras cubre `core/vector` y `pipeline/vector_session.py`.

## 4. Decisiones explícitas

### Incluido

- Herramienta **Vectorizar** en la barra lateral, una imagen a la vez.
- Limpieza de artefactos, quitar fondo sólido, cuantización con paleta editable.
- Trazado propio a color con capas apiladas, esquinas y curvas Bézier.
- Exportación SVG y PNG a 300 DPI con alfa binario.

### Excluido

- Edición de nodos o curvas.
- Reconocimiento de texto o sustitución por fuentes.
- Vectorización con IA.
- Exportación PDF, EPS o DXF.
- Lotes. La línea de comandos se agregó después para agentes: [spec-agente.md](spec-agente.md).

## 5. Riesgos

| Id | Riesgo | Mitigación |
|---|---|---|
| R1 | La calidad de curvas queda por debajo de las herramientas comerciales | Criterio T1 medido con formas conocidas; los cuatro parámetros del trazado se exponen en la interfaz |
| R2 | El ajuste de Bézier en Python es lento con muchos contornos | Remuestreo a 1 px antes de ajustar, numpy por tramo y límite de 4 MP; medición T3 |
| R3 | La cuantización con k-means es lenta en imágenes grandes | Submuestreo para entrenar y asignación vectorizada |
| R4 | Resultados pobres en arte con degradados | Aviso de posterización; está fuera del uso previsto |

## 6. Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| T1 | Calidad de forma | IoU por color >= 0.95 en el conjunto sintético de 3.8 |
| T2 | Paleta | Error de cuantización < 3 ΔE en colores planos con ruido JPEG simulado |
| T3 | Tiempo | Logo de 2000x2000 con 6 colores en el equipo objetivo: <= 5 s desde el último cambio hasta la vista actualizada |
| T4 | Fidelidad | El PNG exportado es idéntico al render de los trazados del SVG exportado con los mismos parámetros |
| T5 | Alfa binario | El PNG exportado solo contiene alfa 0 o 255 y declara 300 DPI |
| T6 | Fronteras | `core/vector` y `pipeline/vector_session.py` no importan PySide6 |
| T7 | Codificación | Rutas con tildes y ñ funcionan |
| T8 | Sin rendijas | Al renderizar las capas apiladas, ningún píxel visible del original queda sin color |

## 7. Siguiente paso

Implementar según `docs/plans/vectorizar.md`, revisado para el trazado propio.
