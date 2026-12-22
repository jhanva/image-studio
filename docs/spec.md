# Image Studio - Spec del MVP: Quitar fondos

Estado: borrador para aprobación
Fecha: 2026-10-22
Autor: Johan (jhanva)

## 1. Problema y contexto

El uso principal es un negocio de productos sublimables (termos, pocillos, camisetas) que
necesita recortar fondos de dos tipos de imágenes con la misma frecuencia:

- **Fotos de producto** para catálogo y redes: bordes limpios y nítidos,
  exportación con fondo transparente o blanco.
- **Imágenes de clientes para sublimar** (personas, mascotas, logos): pelo, pelaje y bordes
  semitransparentes, con corrección manual cuando el modelo falla.

Se construye **Image Studio**, una aplicación de escritorio Windows de uso personal (un solo
usuario), concebida como una **suite de herramientas de imagen**. La primera
herramienta es quitar fondos con calidad profesional, procesando todo en local, sin servicios
externos.

Prioridad declarada: **calidad del resultado final** por encima de la estética de la interfaz y
del tiempo de desarrollo.

### Equipo objetivo

- GPU NVIDIA GeForce RTX 3050, CPU Intel Core i5-10400 (6 núcleos), 16 GB de RAM, Windows 10 Pro.
- La app debe funcionar también sin GPU (más lento).

## 2. Enfoque elegido y justificación

**PySide6 (Qt) con todo el código en Python**, en un solo proceso.

Se evaluaron tres enfoques (puntaje ponderado, prioridad en calidad):

| Enfoque | Puntaje | Motivo principal |
|---|---|---|
| A. PySide6 (Qt) | 9.0 | Editor nativo a resolución completa; un solo lenguaje que el mantenedor domina |
| B. Python (FastAPI) + front web en pywebview/Tauri | 7.8 | UI más moderna, pero edición de máscara en navegador suele hacerse sobre previews reducidos y suma un segundo stack |
| C. Flet / NiceGUI | 6.1 | Arranque rápido, pero lienzo insuficiente para retoque preciso |

La calidad del recorte automático es idéntica en los tres (mismos modelos). La diferencia está en
la precisión del retoque manual, que en A ocurre directamente sobre la máscara a resolución
completa: lo que se ve en el lienzo es lo que se exporta.

## 3. Diseño detallado

### 3.1 Stack

| Pieza | Elección |
|---|---|
| Lenguaje | Python 3.14 |
| UI | PySide6-Essentials + estilo Fusion con paleta oscura propia |
| Inferencia | ONNX Runtime: `onnxruntime-gpu[cuda,cudnn]` (CUDA) con respaldo a CPU; sesiones con `enable_mem_pattern = False` (con el patrón de memoria BiRefNet desborda 8 GB de VRAM y pasa de 1.5 s a 22 s) y CUDA con `cudnn_conv_algo_search = HEURISTIC` (con la búsqueda exhaustiva, unos 600 MB de VRAM usados por el escritorio bastan para desbordarla: de 1.3 s a 11-18 s por recorte; la máscara es idéntica). Un solo instalador con CUDA; DirectML descartado tras medirlo (no corre BiRefNet). |
| Imagen | numpy, opencv-python-headless, Pillow, pillow-heif |
| Limpieza de color y matting clásico | pymatting |
| Pruebas | pytest, pytest-qt |
| Exportación de modelos (solo desarrollo) | PyTorch en un script aparte, no es dependencia de la app |

PyTorch no se incluye en la app: ONNX Runtime pesa cientos de MB frente a varios GB.

### 3.2 Modelos

| Rol | Modelo | Licencia | Uso |
|---|---|---|---|
| Segmentación calidad (por defecto) | BiRefNet (general), ONNX, entrada 1024x1024 | MIT | Todas las imágenes |
| Segmentación intermedia | BiRefNet liviano (Swin tiny), ONNX, entrada 1024x1024 | MIT | PCs sin GPU NVIDIA de 8 GB: unos 13 s en CPU |
| Segmentación rápida | ISNet general-use, ONNX | Apache-2.0 | Previews y lotes grandes cuando se elija el modo rápido |
| Matting de borde | ViTMatte (small), exportado a ONNX | Ver riesgo R1 | No adoptado (ver R1): los pesos públicos se entrenaron con Composition-1k, de uso no comercial |
| Matting de respaldo | Matting clásico de pymatting (closed-form / learning-based) | MIT | Si ViTMatte no se adopta o falla |

Los modelos no se versionan en el repo. `model_manager` los descarga a
`%LOCALAPPDATA%\ImageStudio\models\`, verifica su SHA-256 y los cachea.

### 3.3 Estructura de datos

| Modelo | Contenido |
|---|---|
| `ImageDoc` | Imagen RGB `uint8` a resolución completa, alfa original si existía, ruta, DPI, perfil de color |
| `Mask` | Alfa `float32` en [0, 1], HxW a resolución completa. Fuente de verdad del recorte |
| `Trimap` | `uint8` HxW: 0 = fondo seguro, 128 = desconocido, 255 = frente seguro |
| `History` | Pila deshacer/rehacer con parches de máscara por tiles de 256x256; límite de 50 pasos o 1 GB |
| `PipelineSettings` | modelo, matting (sí/no), limpieza de color (sí/no), ancho de franja del trimap, suavizado y desplazamiento de borde |
| `Preset` | `PipelineSettings` con nombre. Incluidos: **Producto** (matting desactivado, borde nítido) y **Persona/mascota** (matting activado) |
| `ExportSettings` | formato (PNG, WebP, JPG), fondo (transparente, blanco, color), recorte al contenido (sí/no), margen en px, DPI |

### 3.4 Componentes

```
image-studio/
  src/image_studio/
    core/                 # Python puro, sin Qt
      image_io.py         # carga/normalización (EXIF, CMYK, 16-bit, HEIC) y guardado
      afin.py             # giros de imágenes de cualquier tamaño, por bloques si hace falta
      mask_ops.py         # suavizado, desplazamiento, umbral, recorte al contenido
      brush.py            # huella y estampado de pinceles
      history.py          # deshacer/rehacer por tiles
      export.py           # composición con fondo y escritura del archivo
      metrics.py          # IoU y SAD para comparar máscaras
    engines/              # IA, sin Qt
      base.py             # interfaces Segmenter y Matter
      onnx_segmenter.py   # base común: preproceso, inferencia y escalado
      segment_birefnet.py
      segment_isnet.py
      matting_vitmatte.py
      matting_classic.py  # pymatting
      decontaminate.py    # estimación del color del frente en bordes
      model_manager.py    # descarga, hash, caché, selección de proveedor CUDA > CPU
    pipeline/             # sin Qt
      settings.py         # PipelineSettings y presets
      factory.py          # construye el removedor desde los modelos
      session.py          # sesión de edición: máscara, historial, pinceles, exportar
      refine_region.py    # matting solo sobre la zona pintada con Refinar borde
      presets_store.py    # presets propios en %APPDATA%\ImageStudio\presets.json
      remover_cache.py    # un removedor por modelo, compartido por las herramientas
      remove_bg.py        # segmentar -> trimap -> matting -> limpieza de color
    tools/
      base.py             # Tool: QWidget con id, nombre, icono y mensajes de estado
      background_removal/ # herramienta 1: editor (Hito 2) con presets y exportación
    ui/                   # PySide6
      app.py              # arranque y tema
      main_window.py      # ventana de la suite: barra lateral de herramientas y estado
      qt_image.py         # buffers numpy que respaldan QImage sin copia
      canvas/             # QGraphicsView: capa de imagen, tablero, zoom, trazos
      export_dialog.py    # formato, fondo, color, recorte, margen y DPI
      preset_dialog.py    # crear presets propios
    workers/              # QThreadPool: tareas en segundo plano con señales
    cli.py                # `python -m image_studio diagnostico | preparar` y comandos para agentes
  scripts/
    export_models.py      # convierte pesos a ONNX (solo desarrollo, usa PyTorch)
  tests/
    fixtures/             # imágenes sintéticas o con licencia libre (versionadas)
  docs/spec.md
```

El repositorio es público: las pruebas usan solo imágenes sintéticas o con licencia libre.

Regla de fronteras: `core`, `engines` y `pipeline` no importan PySide6. Un test lo verifica.

Cada herramienta de la suite implementa `Tool` y se registra en `main_window`. Agregar una
herramienta nueva no requiere modificar `core` ni las demás herramientas.

El contrato público de `Tool` está en `tools/base.py` y la ventana no usa nada más de las
salidas (una prueba lo verifica): abrir, cambiar y soltar el documento, soltar cachés, decir qué
cambios se perderían, trabajo en segundo plano (`ocupado`, `cancelar_trabajo`, señal
`estado_cambio`), acciones comunes, `exportar_dialogo` y `puede_exportar`, y el deshacer propio
del modo. Lo que antes repetía cada panel (crear acciones, abrir, arrastrar y soltar, la zona
visible del lienzo, el filtro de formatos) vive en la base, en `CanvasView` o en `core`.

### 3.5 Flujo de datos

Una imagen:

1. **Cargar**: aplicar orientación EXIF, convertir a RGB 8-bit, conservar el alfa original si existe.
   Un perfil de color que no es RGB (CMYK, gris) se usa para convertir a sRGB y no se conserva; un
   perfil RGB viaja hasta la exportación: lo llevan el PNG, JPG o WebP de Editar y los PNG de
   Semitonos y Vectorizar; el SVG, que no admite perfil, recibe sus colores convertidos a sRGB.
   Un PNG sin canal alfa que declara un color transparente (tRNS) se abre con ese color como alfa.
   Un TIFF gris de punto flotante no dice qué valor es el blanco: se toma 1, 255 o 65535, el
   primero que alcance para su valor más alto (con margen hasta el doble), o ese mismo valor.
   No hay techo de tamaño (se quitó el límite de 178 MP de
   Pillow): lo que cabe depende de la memoria libre. Antes de decodificar se estima la memoria que
   necesitan la imagen y la vista y, si no cabe en lo que el sistema puede asignar, se avisa sin
   intentarlo; lo mismo antes de cambiar el ancho de impresión de Semitonos y de dibujar el vector
   al tamaño de impresión (`core/memoria.py`).
2. **Segmentar**: BiRefNet a 1024x1024 y máscara escalada a la resolución original.
3. **Trimap**: franja de incertidumbre alrededor del borde (ancho configurable) marcada como desconocido.
4. **Matting** (si el preset lo activa): a resolución completa, solo sobre la franja desconocida,
   en recortes alrededor del sujeto para no exceder la VRAM.
5. **Limpieza de color** (si el preset lo activa): estimar el color del frente en píxeles de borde.
6. **Mostrar** en el lienzo con vista de tablero y comparación antes/después.
7. **Retocar**:
   - **Conservar / Borrar**: pincel con tamaño y dureza, escribe directo en `Mask`, registra parche en `History`.
   - **Refinar borde**: marca la región pintada como desconocido en `Trimap` y re-ejecuta el matting solo en esa región.
8. **Exportar** según `ExportSettings`.

Lote: retirado en 0.6.0. Todas las herramientas trabajan una imagen a la vez (sección 8).

**Baja confianza**: más del 15% de los píxeles de la máscara gruesa con alfa entre 0.1 y 0.9, o
sujeto que ocupa menos del 2% o más del 98% de la imagen.

### 3.6 Casos límite

| Caso | Manejo |
|---|---|
| Termos y pocillos con brillo o vidrio | Preset Producto: matting desactivado para que los reflejos no queden semitransparentes |
| Producto blanco sobre fondo blanco | Se marca baja confianza; se corrige con pincel Refinar borde |
| Imagen mayor a 8000 px por lado | Matting por tiles; el lienzo dibuja solo la zona visible (medido: 8 ms por cuadro a 10000x8000), sin pirámide |
| La imagen ya trae alfa | Se ofrece usar ese alfa como máscara inicial en lugar de segmentar |
| Sin GPU o sin VRAM suficiente | Reintento con tiles más pequeños; si vuelve a fallar, CPU, con aviso en la barra de estado |
| Modelo no descargado | La app abre igual; descarga con progreso y verificación de hash al primer uso. Un modelo ya descargado se verifica una vez (marca `.verificado` al lado) y, si está dañado, se descarga de nuevo |
| Archivo corrupto o formato no soportado | Mensaje claro; en la lista de recientes queda sin miniatura y las demás se cargan |
| Varios sujetos y se quiere solo uno | Se resuelve con el pincel Borrar (selección por clic queda fuera del MVP) |

### 3.7 Entorno y convenciones

- Python y pip siempre desde `.venv` en la raíz del repo (`.\.venv\Scripts\python.exe -X utf8`).
- Dependencias en `requirements.txt` (app) y `requirements-dev.txt` (pruebas y exportación de modelos).
- Archivos de texto en UTF-8 sin BOM.
- Sin emojis en código, comentarios, mensajes de commit ni textos de la UI.
- La app se lanza con `python -m image_studio`. No hay instalador en el MVP.
- Ramas, commits, PR y versiones siguen [repo-workflow.md](repo-workflow.md) (Gitflow con
  `main` y `develop`, Conventional Commits en español, versión SemVer en `pyproject.toml`).
- Entregas por hitos: Hito 1 motor y CLI; Hito 2 editor (incluye guardar PNG transparente); Hito 3 suite (lotes en UI, retirados en 0.6.0; presets propios, exportación en UI). Planes en `docs/plans/`.
- Requisitos mínimos: Windows 10/11 de 64 bits, 8 GB de RAM, 4 GB libres en disco (2.3 GB la app y 1.3 GB los modelos). GPU NVIDIA de 8 GB opcional.
- Selección automática: con GPU NVIDIA de 8 GB o más, BiRefNet en GPU; en otro caso BiRefNet liviano en CPU. Si la GPU falla, se repite en CPU y se avisa; si el mismo error ocurre en CPU no era de la GPU: se muestra y la GPU se sigue usando.
- Al abrir la app, después de preparar el motor de matting, se precarga el modelo automático y se calienta con una inferencia, en segundo plano. Así el primer recorte no espera la carga (unos 15 s en una RTX 3050). La precarga nunca descarga el modelo.
- Solo corre una inferencia a la vez: dos juntas no caben en una GPU de 8 GB. Un recorte pedido durante la precarga espera a que termine, y la precarga no calienta el modelo si ya hay un recorte en curso.
- Tras 10 minutos sin quitar fondos, el modelo se descarga de la memoria (BiRefNet ocupa casi toda una GPU de 8 GB). Entrar en Quitar fondo lo vuelve a cargar en segundo plano; si se quita un fondo antes de que termine, ese recorte espera la carga (unos 13 s).
- La barra de estado da el tiempo real del recorte, incluida la carga del modelo si todavía no estaba listo.
- Los errores no previstos, los fallos de las tareas en segundo plano y los cierres abruptos de código nativo quedan en `%APPDATA%\ImageStudio\errores.log` y `fallos-nativos.log`; la barra de estado avisa.

## 4. Decisiones explícitas

### Incluido en el MVP

- Abrir una imagen (arrastrar y soltar, diálogo, pegar desde portapapeles).
- Formatos de entrada: JPG, PNG, WebP, BMP, TIFF, HEIC.
- Segmentación BiRefNet (calidad) e ISNet (rápido).
- Matting de borde y limpieza de color, activables por preset.
- Presets Producto y Persona/mascota, más presets propios guardados.
- Lienzo con zoom, desplazamiento, tablero de transparencia y antes/después.
- Pinceles Conservar, Borrar y Refinar borde; deshacer/rehacer.
- Exportación PNG, WebP y JPG con fondo transparente, blanco o color; recorte al contenido con margen; DPI.
- Arquitectura de suite (`Tool`) lista para nuevas herramientas.

### Excluido del MVP

- Capas, texto, formas o composición de diseños.
- Mockups de productos, upscaling, vectorizado.
- Selección de sujeto por clic (SAM) o por texto.
- Auto-actualización y sistema de licencias (el instalador llega en el Hito 4).
- Uso multiusuario, nube o API remota.
- Aceleración en GPU AMD/Intel: DirectML no corre BiRefNet (medido en el Hito 4); esos equipos usan CPU.

## 5. Riesgos

| Id | Riesgo | Mitigación |
|---|---|---|
| R1 | Los pesos de ViTMatte se entrenan con Composition-1k, cuya licencia restringe uso comercial; los resultados se usan en productos que se venden | Resuelto en el Hito 3: ViTMatte no se adopta y el matting es el clásico de pymatting (MIT). Se reevalúa si aparecen pesos con datos de licencia comercial |
| R2 | La exportación de BiRefNet o ViTMatte a ONNX falla o pierde precisión | `scripts/export_models.py` compara salida PyTorch vs ONNX (error absoluto medio < 0.01) antes de publicar el modelo |
| R3 | `onnxruntime-gpu` requiere DLLs de CUDA/cuDNN compatibles | Instalar las dependencias CUDA vía pip en `.venv`; respaldo automático a CPU |
| R4 | La VRAM de la RTX 3050 no alcanza para matting a resolución completa | Matting por recortes alrededor del sujeto y por tiles |

## 6. Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| V1 | Calidad en producto | Retirado en diciembre de 2026 junto con el golden set de fotos reales |
| V2 | Calidad en personas y mascotas | Retirado en diciembre de 2026 junto con el golden set de fotos reales |
| V3 | Sin regresiones | Retirado en diciembre de 2026 junto con el golden set de fotos reales |
| V4 | Rendimiento GPU | Imagen de 4000x3000 en el equipo objetivo, pipeline completo con matting: <= 5 s (sin contar la primera carga del modelo) |
| V5 | Rendimiento CPU | La misma imagen sin GPU: <= 60 s |
| V6 | Refinar borde | Re-ejecutar matting en una región de 500x500 px: <= 2 s en GPU |
| V7 | Fidelidad del retoque | Máscara exportada idéntica píxel a píxel a la máscara del lienzo (test automático) |
| V8 | Deshacer | 50 trazos de pincel en imagen de 6000x4000 y deshacer todos devuelve la máscara original exacta; memoria del historial < 1 GB |
| V9 | Lote | Retirado en 0.6.0 junto con el procesamiento por lotes |
| V10 | Fronteras | Test que falla si `core`, `engines` o `pipeline` importan PySide6 |
| V11 | Resiliencia | Retirado en 0.6.0; un archivo corrupto muestra un mensaje claro en el editor |
| V12 | Codificación | Rutas y nombres de archivo con tildes y ñ se cargan y exportan correctamente |

## 7. Siguiente paso

Con la spec aprobada, convertirla en un plan de implementación paso a paso con la skill `plan`.

## 8. Herramientas posteriores

- Semitonos para DTF y sublimación: [spec-semitonos.md](spec-semitonos.md).
- Vectorizar logos y arte plano: [spec-vectorizar.md](spec-vectorizar.md).
- Editar (recortar, tono y saturación, tamaño de imagen): [spec-editar.md](spec-editar.md).
- 0.6.0: se retira el procesamiento por lotes (panel Lotes y comando `batch`). Toda la suite
  trabaja una imagen a la vez.
- Exportar para DTF desde Quitar fondo: sección 9.
- Quitar fondo pasa a ser un modo de Editar y deja la barra lateral:
  [spec-editar.md](spec-editar.md), sección 8. El motor, los modelos, el pipeline y los presets de
  este documento siguen vigentes.
- Espacio de trabajo único: la barra lateral y **Abrir en** dan paso a una sola imagen con modos
  (sección 10).
- Aspecto: tema oscuro, íconos y barras agrupadas (sección 11).
- Revisiones para DTF: baja resolución, tablero falso, halo y líneas finas (sección 12).
- Comandos para que un agente procese una imagen sin abrir la ventana: [spec-agente.md](spec-agente.md).

## 9. Ampliación: exportar para DTF

Estado: aprobada. Fecha: 2026-11-30.

### 9.1 Motivo

`core/export.py` guarda el alfa tal como sale del matting. En DTF la base blanca se imprime
también bajo los píxeles semitransparentes y deja un halo claro alrededor del sujeto, sobre todo
en pelo y bordes suaves. Hoy la única salida es exportar el recorte, abrirlo en Semitonos y usar
Corte al 50% y Encoger borde: dos pasos y nada que lo sugiera.

### 9.2 Diseño

`ExportSettings` agrega:

| Campo | Valor por defecto | Rango |
|---|---|---|
| `alfa_dtf` | no | sí / no |
| `umbral_alfa` | 50% | 1 a 99% |
| `contraer_px` | 1 | 0 a 5 |
| `motas_mm` | 0.25 | 0 a 1 |

Con `alfa_dtf` activo y fondo transparente (PNG o WebP), `compose` aplica en orden:

1. **Binarizar**: alfa 255 donde `alpha >= umbral_alfa`, 0 en el resto.
2. **Contraer**: erosiona `contraer_px` píxeles lo opaco (elemento en cruz) para que la base
   blanca no asome por el borde.
3. **Quitar motas**: elimina los componentes opacos (vecindad de 8) cuya caja delimitadora tiene
   un lado mayor menor que `motas_mm * dpi / 25.4` píxeles, con el DPI de la exportación o 300
   si no se indica.

El RGB no cambia: la limpieza de color ya estimó el color del frente en el borde. Con fondo
blanco, de color o JPG, `alfa_dtf` no tiene efecto, porque el fondo ya es opaco.

Interfaz: en el diálogo de exportación, la casilla **Preparar para DTF (sin semitransparencias)**
y, debajo, Umbral, Contraer borde y Quitar motas, habilitados solo con la casilla activa. La
elección se recuerda como el resto de `ExportSettings`.

La vista del editor no cambia: muestra el alfa suave para seguir retocando. La exportación
informa en la barra de estado cuántos píxeles semitransparentes se binarizaron.

### 9.3 Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| V13 | Alfa binario | Con `alfa_dtf`, el PNG exportado solo contiene alfa 0 o 255 |
| V14 | Contraer | Con `contraer_px = n`, ningún píxel opaco de la exportación está a menos de `n` px (distancia en cruz) de un píxel que la binarización dejó transparente |
| V15 | Motas | Con `motas_mm` 0.25 a 300 DPI, no quedan componentes opacos con caja menor que 2.95 px |
| V16 | Sin cambio por defecto | Con `alfa_dtf` desactivado, la exportación es idéntica a la de 0.7.0 |

## 10. Ampliación: espacio de trabajo único

Estado: aprobada. Fecha: 2026-12-14. Las decisiones de 10.1 son del autor; 10.3 a 10.6 detallan
cómo se cumplen.

### 10.1 Decisiones

| Tema | Decisión |
|---|---|
| Alcance | Flujo y aspecto, por etapas: primero el flujo (esta sección), después el aspecto |
| Tecnología | Widgets de Qt con hoja de estilos propia; sin QML ni interfaz web |
| Organización | Un solo espacio de trabajo: una imagen, una barra de modos y un panel que cambia según el modo |
| Semitonos y Vectorizar | Son salidas: no modifican la imagen y se recalculan desde la imagen editada al volver a su modo |
| Marcas de Semitonos | Se ajustan solas cuando la imagen se recorta, cambia de tamaño o se endereza |
| Inicio | Pantalla de inicio con zona para arrastrar o abrir, pegar y archivos recientes con miniatura |
| Tema | Oscuro, modernizado (etapa de aspecto) |

### 10.2 Motivo

La suite tenía tres herramientas en una barra lateral, cada una con su propia imagen. Para tramar
un recorte había que usar **Abrir en**, y si después se corregía el recorte había que volver a
enviarlo y repetir los ajustes. Las barras mezclaban acciones, herramientas del lienzo y vistas.

### 10.3 Ventana

- **Barra principal**, igual en todos los modos: Abrir (con recientes en su menú), Pegar,
  Exportar, Deshacer y Rehacer; después los modos **Recortar**, **Tono y saturación**,
  **Tamaño de imagen**, **Quitar fondo**, **Semitonos** y **Vectorizar**, exclusivos.
- Debajo, el modo activo: su panel a la izquierda, su barra propia (solo herramientas del lienzo y
  vistas de ese modo) y el lienzo.
- **Historial** a la derecha, visible en todos los modos.
- Sin imagen se muestra la pantalla de inicio (10.6) y los modos están deshabilitados.
- La barra lateral de herramientas y **Abrir en** desaparecen: todos los modos trabajan sobre la
  misma imagen.
- Abrir, pegar o arrastrar una imagen la abre en el espacio de trabajo en el modo activo (Recortar
  si se venía de la pantalla de inicio).
- Atajos de la barra principal: Ctrl+O, Ctrl+V, Ctrl+Shift+S, Ctrl+Z, Ctrl+Y y los de los modos de
  Editar (C, Ctrl+U, Ctrl+Alt+I, Ctrl+R). Los atajos propios de cada modo no cambian.

### 10.4 Documento, historial y salidas

- El documento es el de Editar (`EditDocSession`). Recortar, Tono, Tamaño y Quitar fondo lo
  modifican y agregan un paso al historial.
- Salir de un modo de Editar con un ajuste sin aplicar pregunta si aplicarlo o descartarlo, como
  al cambiar entre modos de Editar.
- Abrir otra imagen, pegar o cerrar la ventana con cambios sin exportar pide confirmar antes de
  descartarlos, en un solo aviso que nombra lo que se pierde: la imagen editada (un ajuste sin
  aplicar o un paso distinto del último exportado), las marcas de Semitonos pintadas desde la
  última exportación y la paleta editada de Vectorizar (reemplazos o fusiones) sin exportar.
- Si el sistema rechaza el archivo de salida (solo lectura, abierto en otro programa, disco
  lleno), la barra de estado lo dice y nada se da por exportado.
- Al exportar, la barra de estado dice el tamaño real del archivo escrito: píxeles (con el recorte
  al contenido y el margen ya aplicados) y, si el formato guarda la resolución, centímetros y DPI
  (los del diálogo, o los del documento). WebP no guarda DPI y se dice.
- WebP admite hasta 16.383 px por lado y JPG hasta 65.500: si la imagen los supera, se avisa sin
  escribir nada y se sugiere PNG, que no tiene ese límite.
- Toda exportación (PNG, JPG, WebP, SVG y la carta de calibración) se escribe en un temporal de
  la misma carpeta que reemplaza al destino solo al terminar: un fallo o un cierre a mitad de
  camino nunca deja un archivo a medias ni borra el anterior.
- La extensión del formato se respeta si ya está (`.jpeg` vale para JPG), reemplaza a otra
  extensión de imagen y se agrega a cualquier otro nombre (`diseño.v2` pasa a `diseño.v2.png`).
  Si la ruta final no es la que confirmó el diálogo de guardar y ya existe, se pregunta antes de
  reemplazarla.
- Exportar desde el diálogo de Editar escribe en segundo plano (un WebP sin pérdida de 48 MP
  tarda unos 13 s) y el documento queda ocupado mientras tanto.
- Desde 4 MP, también corren fuera del hilo de la interfaz: abrir un archivo (decodificar,
  preparar la vista y buscar el tablero), preparar la imagen en Semitonos y Vectorizar (al
  abrirla o cuando cambia el paso del documento), cambiar el ancho de impresión de Semitonos,
  exportar en Semitonos y Vectorizar (calcular y escribir) y las revisiones de halo y líneas finas
  (al tamaño de impresión). Por debajo de 4 MP tardan decenas de ms y se hacen en el acto.
- Mientras una herramienta trabaja así queda ocupada: la barra de estado dice qué hace, sus
  ajustes no se pueden mover (lo exportado es lo pedido al hacer clic) y la ventana no abre,
  pega, cambia de modo ni se mueve en el historial. Un trabajo nuevo deja sin efecto el anterior
  (solo se muestra el último). Esc cancela una exportación (el destino queda como estaba) o un
  cambio de ancho (vuelve el ancho anterior). Preparar la imagen de un modo no se cancela; el
  aviso de tarea en curso solo menciona Esc cuando la tarea se puede cancelar.
- Aplicar cualquier ajuste de Editar (Recortar, Tono y saturación, Tamaño de imagen o Quitar
  fondo) corre en segundo plano si la imagen o el resultado tienen 4 MP o más, con el documento
  ocupado. Si se aplica al cambiar de modo, el cambio ocurre al terminar; si aplicar falla, se
  sigue en el mismo modo con el ajuste sin aplicar.
- Deshacer, rehacer, moverse en el historial y cambiar de modo sin nada que aplicar se hacen en
  el acto con cualquier tamaño (unos 150 a 250 ms con 24 MP): así no se pierden pulsaciones
  seguidas de Ctrl+Z.
- Cerrar con una tarea en curso oculta la ventana al instante y espera a que termine.
- **Semitonos** y **Vectorizar** leen la imagen del paso actual al activarse. Si el paso cambió
  desde la última vez, se recalculan con sus mismos ajustes; si no, muestran lo que ya tenían.
- **Exportar** entrega el resultado del modo activo: en los modos de Editar, el diálogo de
  exportación actual; en Semitonos, el PNG a 300 DPI; en Vectorizar, SVG o PNG según el tipo
  elegido en el diálogo de guardar.
- **Deshacer y Rehacer**: en Semitonos y Quitar fondo, Deshacer actúa primero sobre los trazos
  de pincel del modo y, cuando no quedan, sobre el historial del documento. En Semitonos, Rehacer
  repite en el orden inverso a lo deshecho. Hacer clic en un paso del historial vuelve a ese paso
  desde cualquier modo.
- La paleta editada de Vectorizar (reemplazar y fusionar colores) se reinicia cuando cambia la
  imagen; los demás ajustes se conservan.
- Abrir o pegar otra imagen suelta en el acto el documento anterior, su historial y lo calculado
  por Semitonos y Vectorizar. Las salidas leen la imagen del paso sin copiarla. Al dejar Semitonos
  o Vectorizar con menos de 2 GB de RAM libre, sus cachés de cálculo se sueltan (lo mostrado queda
  y se recalcula lo necesario al volver a cambiar un ajuste).

### 10.5 Marcas de Semitonos

Cada paso del historial guarda la transformación afín de sus píxeles a los del paso anterior:
identidad en Tono y Quitar fondo, la del marco (giro y traslación, más la escala a la medida de
impresión) en Recortar, y la escala en Tamaño de imagen. Al recalcular Semitonos:

1. Se compone la transformación entre el paso en que se pintaron las marcas y el paso actual,
   hacia adelante o hacia atrás en el historial.
2. Las marcas, que viven a la resolución de impresión, se llevan a la nueva imagen por vecino más
   cercano; lo que queda fuera de la imagen se pierde.
3. El ancho de impresión conserva las pulgadas por píxel de la imagen: sin cambios del usuario,
   sigue siendo el ancho en píxeles / 300; si el usuario lo cambió, un recorte mantiene el tamaño
   impreso del objeto.
4. El historial de trazos de Semitonos se reinicia cuando cambia la geometría. Si el paso de las
   marcas ya no está en el historial (se descartó al aplicar otra rama o por memoria), las marcas
   se borran y la barra de estado lo avisa.

### 10.6 Pantalla de inicio

- Zona grande para arrastrar una imagen, con los botones **Abrir...** y **Pegar**.
- **Recientes**: hasta 8 archivos con miniatura y nombre, el más reciente primero, guardados en
  `%APPDATA%\ImageStudio\recientes.json`. Un archivo que ya no existe se quita de la lista al
  mostrarla. Un clic lo abre.

### 10.7 Otros cambios

- El lienzo que está ajustado a la ventana se reajusta cuando cambia el tamaño de la ventana.
  Antes, abrir una imagen y maximizar dejaba la imagen diminuta.

### 10.8 Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| V17 | Una imagen | Abrir una imagen y pasar a Semitonos y a Vectorizar muestra esa imagen sin volver a abrirla |
| V18 | Salida al día | Quitar el fondo en Editar y volver a Semitonos recalcula con los mismos ajustes de Semitonos |
| V19 | Marcas | Una marca pintada en Semitonos sigue sobre el mismo objeto después de recortar, de cambiar el tamaño y de deshacer el recorte |
| V20 | Historial | Clic en un paso del historial desde Semitonos vuelve a ese paso y recalcula |
| V21 | Exportar | Exportar entrega el PNG de Semitonos, el SVG de Vectorizar y la imagen editada según el modo |
| V22 | Inicio | Sin imagen se ve la pantalla de inicio; abrir un archivo lo agrega a recientes |
| V23 | Ajuste | Con la vista ajustada, cambiar el tamaño de la ventana la reajusta |

## 11. Ampliación: aspecto

Fecha: 2026-12-14. Estado: aprobada. Segunda etapa de la mejora de interfaz; la primera es el
flujo de la sección 10.

### 11.1 Decisiones

| Tema | Decisión |
|------|----------|
| Tecnología | Qt Widgets con estilo Fusion, paleta y hoja de estilos; sin QML |
| Tema | Oscuro, con superficies en capas: barra, panel, tarjetas y lienzo |
| Acento | Azul `#4c8df6` para lo activo: modo, deslizadores, selección y botón principal |
| Íconos | Tabler Icons 3.58.0, contorno, licencia MIT; los SVG van en `ui/iconos` con su licencia |
| Nombres | Cortos en la barra de modos: Recortar, Tono, Tamaño, Fondo, Semitonos, Vectorizar |
| Agrupación | Modos en dos bloques (edición y salidas), barra de solo íconos sobre la imagen y tarjetas plegables en el panel |
| Ícono de la app | Esfera de puntos azules en semitono sobre fondo oscuro. Maestro en `ui/icono_app.png` (1024 px) para la ventana; `packaging/icono_app.ico` (16 a 256 px) para los ejecutables y el instalador |

### 11.2 Tema

- `ui/tema.py` reúne los colores, la paleta, la hoja de estilos y los íconos. Las demás piezas
  de la interfaz no fijan colores propios, salvo los avisos.
- Los íconos se dibujan desde el SVG con el color del estado: texto normal, gris desactivado y,
  marcados, acento (barra sobre la imagen) o blanco (botones con fondo de acento).

### 11.3 Barra principal

- Abrir (con recientes), Pegar, Exportar, Deshacer y Rehacer con ícono; Abrir y Exportar
  también con texto.
- Los modos son dos bloques que se ven como un interruptor: Recortar, Tono, Tamaño y Fondo;
  Semitonos y Vectorizar. El consejo de cada modo dice su nombre completo y su atajo.

### 11.4 Modo activo

- La barra propia del modo queda sobre la imagen, solo con íconos; el consejo dice el nombre y
  el atajo.
- Cada grupo de controles del panel es una tarjeta plegable. Plegar solo oculta: los controles
  conservan su valor.
- Los pinceles de Quitar fondo muestran ícono y nombre; el marcado lleva el fondo de acento.

### 11.5 Criterios de verificación

| # | Área | Criterio |
|---|------|----------|
| V24 | Íconos | Todo ícono que usa el código existe en `ui/iconos`, junto a la licencia MIT, y toma el color de su estado |
| V25 | Modos | La barra muestra los nombres cortos con ícono, en dos bloques; el consejo da el nombre completo y el atajo |
| V26 | Barra del modo | Sobre la imagen, solo íconos, cada uno con consejo de nombre y atajo |

## 12. Ampliación: revisiones para DTF

Fecha: 2026-12-14. Estado: aprobada. Nace de una revisión de los problemas más
comunes al preparar diseños para DTF; las cifras de los proveedores consultados son puntos de
partida, no normas.

### 12.1 Decisiones

| Tema | Decisión |
|------|----------|
| Alcance | Cuatro revisiones: baja resolución, tablero de cuadros dibujado, halo y líneas finas |
| Fuera de alcance | Ampliar con IA (exigiría un modelo nuevo) y aviso de colores fuera de gama (sin el perfil de la impresora sería aproximado) |
| Baja resolución | Un solo umbral: menos de 150 DPI reales al tamaño de impresión; avisa solo al exportar, en todos los modos |
| Tablero falso | Al abrir o pegar, si se detecta, pregunta si quitarlo; quitarlo es un paso del historial |
| Halo | Botón sobre la imagen en los modos de Editar (Recortar, Tono, Tamaño y Fondo) |
| Líneas finas | Botón junto al de halo, en los modos de Editar y en Vectorizar; mínimo ajustable desde el menú del botón, 0,8 mm al empezar y recordado entre sesiones |

### 12.2 Baja resolución

- **DPI reales**: píxeles de la imagen editada divididos por las pulgadas de impresión. En
  Editar, la resolución del documento; en Semitonos y Vectorizar, el ancho en píxeles de la
  imagen editada dividido por el ancho de impresión elegido. Que la salida se dibuje a 300 DPI
  no agrega detalle: cuenta la imagen de origen.
- **Editar**: el diálogo de exportar muestra el aviso en su propia línea, sin impedir exportar.
- **Semitonos y Vectorizar**: antes del diálogo de archivo, una pregunta con los DPI reales y el
  tamaño de impresión: **Exportar igual** o **Cancelar**.
- Texto del aviso: los DPI reales, el tamaño de impresión y que a ese tamaño la imagen se verá
  borrosa o pixelada; sugiere reducir el tamaño de impresión.

### 12.3 Tablero de cuadros dibujado

- **Detección** (al abrir y al pegar): la imagen no tiene transparencia útil (sin canal alfa, o
  alfa 255 en todo el borde) y el borde está cubierto en su mayoría por dos tonos claros
  (blanco y gris) que alternan en celdas cuadradas regulares. Calibrado con ejemplos sintéticos:
  cada tono con todos sus canales en 140 o más y no más de 24 de diferencia entre canales; los
  dos tonos con al menos 12 de diferencia de brillo; celdas de 3 px o más, con al menos cuatro
  por lado (admite tamaños no enteros, como las imágenes escaladas); y al menos el 60 % de una
  franja del ancho de una celda junto al borde siguiendo el patrón, con tolerancia de color 24.
- **Pregunta**: "El fondo parece un tablero de transparencia dibujado en la imagen, no
  transparencia real. Se imprimiría." con **Quitar tablero** y **Dejar así**.
- **Quitar**: vuelve transparentes los píxeles del tablero conectados al borde: los que tienen
  el tono que el patrón espera en su sitio o, junto a una arista de celda, una mezcla de los dos
  tonos. Queda como el paso **Quitar tablero** del historial y se deshace como cualquier otro.
- Los píxeles del borde del arte que mezclan su color con el tablero quedan opacos y claros:
  se ven con la revisión de halo (fondo oscuro) y **Contraer borde** los quita al exportar.
- Los cuadros del tablero que el arte rodea por completo (por ejemplo, dentro de una letra) no
  se tocan en esta versión.

### 12.4 Revisión de halo

- Botón con ícono en la barra sobre la imagen, en los modos de Editar (atajo H). Mientras está
  activo, la vista muestra la imagen sobre fondo oscuro y resalta en ámbar los píxeles con
  alfa entre 1 y 254.
- La barra de estado dice cuántos píxeles semitransparentes hay y recuerda que **Preparar para
  DTF**, en Exportar, los deja en opaco o transparente.
- En Fondo, la revisión usa la máscara en edición, sin aplicar.
- Solo cambia la vista: no modifica la imagen ni el historial.

### 12.5 Líneas y huecos finos

- Botón con ícono junto al de halo, en los modos de Editar y en Vectorizar (atajo F); su flecha
  abre un menú con el **mínimo en mm** (0,8 al empezar, recordado entre sesiones).
- **Trazos finos**: partes del arte (alfa de 128 o más) cuyo grosor local es menor que el
  mínimo al tamaño de impresión. **Huecos finos**: espacios entre partes del arte más
  estrechos que el mínimo. Se miden con la distancia al borde del arte; el mínimo en píxeles
  sale de los DPI reales. Lo que no cubren los discos del mínimo se marca solo si alguna parte
  queda a más de medio mínimo de lo cubierto: así no cuentan las esquinas en ángulo recto o más
  abiertas, que solo pierden una punta corta, y sí las puntas agudas (de unos 60 grados o menos),
  que también se rompen.
- La vista resalta los trazos en rojo y los huecos en cian; la barra de estado dice si hay
  trazos o huecos bajo el mínimo y su tamaño más fino en mm (con medio píxel de error).
- En Vectorizar se revisa el resultado vectorizado, dibujado al ancho de impresión elegido.
- Solo cambia la vista: no modifica la imagen ni el historial.

### 12.6 Criterios de verificación

| # | Área | Criterio |
|---|------|----------|
| V27 | Resolución | Exportar una imagen de 100 DPI reales muestra el aviso en Editar, Semitonos y Vectorizar; con 150 DPI o más no aparece |
| V28 | Resolución | En Semitonos y Vectorizar, Cancelar en el aviso no abre el diálogo de archivo |
| V29 | Tablero | Un PNG sintético con un tablero gris y blanco dibujado alrededor del arte provoca la pregunta; Quitar tablero deja el fondo transparente y el arte intacto, y Deshacer lo restaura |
| V30 | Tablero | Una imagen con fondo blanco liso o con transparencia real no provoca la pregunta |
| V31 | Halo | Con la revisión activa, los píxeles semitransparentes se resaltan y la barra de estado da su número; al desactivarla, la imagen no cambió |
| V32 | Líneas finas | En una imagen sintética con trazos de 0,5 y 1,5 mm a su tamaño de impresión, con mínimo 0,8 mm, solo se resalta el de 0,5 mm; lo mismo con huecos |
| V33 | Líneas finas | El mínimo elegido en el menú se conserva al cerrar y abrir la app |
