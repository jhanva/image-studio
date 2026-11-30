# Image Studio - Spec: Vectorizar

Estado: borrador para aprobación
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

**Cuantizar colores con un paso propio (numpy y OpenCV) y trazar con VTracer** (biblioteca en
Rust con bindings de Python, paquete `vtracer`).

| Enfoque | Resultado |
|---|---|
| A. Cuantización propia + VTracer | Elegido. VTracer traza imágenes a color con curvas spline y apila capas por color. La versión 0.6.x declara licencia MIT en su PyPI y su repositorio |
| B. Potrace | Descartado: licencia GPL-2, y solo traza imágenes de un color |
| C. Trazado propio con contornos de OpenCV y ajuste de Bézier | Descartado para la primera versión: mucho trabajo para igualar la calidad de curvas de VTracer. Queda como respaldo si VTracer no sirve |

**A verificar en la tarea 1 del plan, antes de comprometerse:**

1. La licencia MIT en el archivo LICENSE del wheel exacto que se fije en `requirements.txt`
   (0.6.x estable; la 1.0 está en alfa y no se usa).
2. Los nombres y rangos reales de los parámetros de la API de Python (`convert_raw_image_to_svg`
   o equivalente). La tabla de 3.3 usa los nombres documentados de VTracer y hay que
   confirmarlos.
3. Que el wheel funcione dentro del empaquetado con PyInstaller (`packaging/image_studio.spec`).
4. Que `PySide6-Essentials` incluya `QtSvg` para la vista previa y la exportación a PNG; si no,
   agregar el módulo necesario.

Si la verificación 1 o la 3 fallan, se vuelve a esta spec y se reevalúa el enfoque C.

## 3. Diseño detallado

### 3.1 Flujo

1. **Abrir** la imagen (mismos formatos que el quitafondos). El alfa original se respeta: lo
   transparente no se traza.
2. **Limpiar** (opcional, activo por defecto): filtro de mediana de 3 px y filtro bilateral para
   quitar artefactos JPEG sin redondear las esquinas.
3. **Quitar fondo sólido** (opcional): mismo criterio que Semitonos (3.3 de spec-semitonos): el
   color dominante del marco de 1 px, eliminado por inundación desde el borde con tolerancia.
4. **Cuantizar** a `colores` colores: k-means en Lab sobre los píxeles visibles (submuestreo a
   200 mil píxeles como máximo, semilla fija), y asignación de cada píxel al centro más cercano.
   La paleta resultante se muestra y cada color se puede reemplazar por otro o fusionar con
   otro.
5. **Trazar** la imagen cuantizada con VTracer en modo color, apilado, con curvas spline.
6. **Mostrar** el SVG renderizado sobre tablero o sobre un color, con zoom, y antes/después.
7. **Exportar** SVG, o PNG a 300 DPI al ancho de impresión elegido.

### 3.2 Componentes

```
src/image_studio/
  core/vector/              # Python puro, sin Qt
    quantize.py             # limpieza, k-means en Lab, paleta, fusionar y reemplazar colores
    settings.py             # VectorSettings y validación
  engines/
    tracer_vtracer.py       # envoltorio de vtracer: imagen cuantizada -> texto SVG
  pipeline/
    vector_session.py       # imagen, paleta, caché por etapas, generación, export SVG
  tools/vectorize/
    panel.py                # Tool "Vectorizar": controles, paleta, lienzo, exportar
    raster.py               # SVG -> imagen con QSvgRenderer (vista previa y PNG)
```

- El render del SVG a imagen usa Qt (`QSvgRenderer`) y por eso vive en `tools/`; `core`,
  `engines` y `pipeline` siguen sin importar PySide6.
- `pipeline/vector_session` reutiliza la limpieza de fondo de `core/halftone/cleanup.py`.
- `panel` reutiliza `ui.canvas.CanvasView` y `workers.ejecutar`.

### 3.3 Parámetros (`VectorSettings`)

| Parámetro | Por defecto | Rango | Uso |
|---|---|---|---|
| Limpiar artefactos | sí | sí / no | Paso 2 |
| Quitar fondo sólido | sí | sí / no | Paso 3 |
| Tolerancia del fondo | 8% | 0 a 50% | Paso 3 |
| Colores | 6 | 2 a 16 | Paso 4 |
| Quitar manchas | 4 px | 0 a 64 px | VTracer `filter_speckle` |
| Esquinas | 60° | 0 a 180° | VTracer `corner_threshold` |
| Largo mínimo de segmento | 4 | 3.5 a 10 | VTracer `length_threshold` |
| Empalme de curvas | 45° | 0 a 180° | VTracer `splice_threshold` |
| Precisión de coordenadas | 2 decimales | 0 a 4 | VTracer `path_precision` |

Los parámetros de VTracer se pasan con su nombre documentado (a verificar, sección 2). La paleta
editada (reemplazos y fusiones) es parte de la sesión, no de los ajustes.

### 3.4 Caché por etapas

| Etapa | Se recalcula cuando cambia |
|---|---|
| V1 Limpieza | Imagen, limpiar artefactos, quitar fondo, tolerancia |
| V2 Cuantización | V1, colores |
| V3 Paleta aplicada | V2, reemplazos y fusiones |
| V4 SVG | V3, parámetros de VTracer |
| V5 Vista | V4, zoom o tamaño de la vista |

Cada cambio incrementa una generación y lanza el cálculo tras 300 ms sin nuevos cambios; un
resultado de generación vieja se descarta, como en Semitonos.

### 3.5 Exportación

- **SVG**: el texto que produce VTracer, con `width` y `height` en pulgadas según el ancho de
  impresión elegido y el `viewBox` en píxeles de la imagen.
- **PNG**: render del SVG con `QSvgRenderer` al ancho de impresión a 300 DPI (1 a 30 pulgadas,
  60 MP como máximo), con antialiasing y luego alfa binario al 50% para DTF; 300 DPI en los
  metadatos.
- Exportación a PDF: excluida de esta versión.

### 3.6 Casos límite

| Caso | Manejo |
|---|---|
| Foto o degradado | Aviso si la imagen tiene más de 64 colores distintos después de la limpieza con un error medio de cuantización alto: el resultado se verá posterizado |
| Texto muy pequeño (menos de 10 px de alto) | Quitar manchas y Largo mínimo pueden borrarlo; la ayuda sugiere bajarlos |
| Imagen muy grande (más de 4 MP) | Se traza a 4 MP como máximo (Lanczos) para mantener el tiempo; el vector no pierde nitidez al imprimirse |
| Imagen con alfa | Lo transparente queda fuera de la cuantización y del trazado |
| VTracer falla o tarda más de 30 s | Mensaje claro; la sesión sigue usable |
| Rutas con tildes y ñ | Se cargan y exportan correctamente |

### 3.7 Pruebas

- **Unidad**: cuantización sobre imágenes sintéticas (formas planas con ruido JPEG simulado): la
  paleta recupera los colores originales con un error de menos de 3 ΔE; fusionar y reemplazar.
- **Motor**: el envoltorio de VTracer devuelve un SVG válido (se parsea como XML con `path` y
  `fill`) para una forma conocida.
- **Calidad**: formas sintéticas (círculos, letras dibujadas con OpenCV, polígonos de 3 colores)
  a 400 px, vectorizadas y renderizadas a 4 veces su tamaño, frente a las mismas formas dibujadas
  a ese tamaño: IoU por color >= 0.95.
- **Interfaz (pytest-qt)**: abrir, cambiar colores, recibir la vista, exportar SVG y PNG.
- El test de fronteras cubre `core/vector` y los módulos nuevos de `pipeline` y `engines`.

## 4. Decisiones explícitas

### Incluido

- Herramienta **Vectorizar** en la barra lateral, una imagen a la vez.
- Limpieza de artefactos, quitar fondo sólido, cuantización con paleta editable.
- Trazado a color con VTracer y ajustes de curvas y manchas.
- Exportación SVG y PNG a 300 DPI con alfa binario.

### Excluido

- Edición de nodos o curvas.
- Reconocimiento de texto o sustitución por fuentes.
- Vectorización con IA.
- Exportación PDF, EPS o DXF.
- Lotes y línea de comandos.

## 5. Riesgos

| Id | Riesgo | Mitigación |
|---|---|---|
| R1 | La licencia o el empaquetado de VTracer no sirven | Verificación en la tarea 1; respaldo con el enfoque C |
| R2 | `QSvgRenderer` no soporta algo del SVG de VTracer | VTracer produce rutas simples con relleno; se prueba en la tarea 1 |
| R3 | La cuantización con k-means es lenta en imágenes grandes | Submuestreo para entrenar y asignación vectorizada; límite de 4 MP |
| R4 | Resultados pobres en arte con degradados | Aviso de posterización; está fuera del uso previsto |

## 6. Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| T1 | Calidad de forma | IoU por color >= 0.95 en el conjunto sintético de 3.7 |
| T2 | Paleta | Error de cuantización < 3 ΔE en colores planos con ruido JPEG simulado |
| T3 | Tiempo | Logo de 2000x2000 con 6 colores en el equipo objetivo: <= 5 s desde el último cambio hasta la vista actualizada |
| T4 | Fidelidad | El PNG exportado es idéntico al render del SVG exportado con los mismos parámetros |
| T5 | Alfa binario | El PNG exportado solo contiene alfa 0 o 255 y declara 300 DPI |
| T6 | Fronteras | `core/vector`, `engines/tracer_vtracer.py` y `pipeline/vector_session.py` no importan PySide6 |
| T7 | Codificación | Rutas con tildes y ñ funcionan |

## 7. Siguiente paso

Con la spec aprobada, la tarea 1 del plan verifica los cuatro puntos de la sección 2 antes de
escribir código de la herramienta.
