# Image Studio - Spec: Editar (recortar, tono y saturación, tamaño de imagen)

Estado: aprobada (incluido 3.6)
Fecha: 2026-12-02
Autor: Johan (jhanva)

## 1. Problema y contexto

Antes de quitar un fondo, hacer semitonos o vectorizar, casi siempre hay tres pasos que hoy se
hacen en otro programa:

1. **Recortar** la imagen al motivo, a veces enderezándola o a una proporción o medida de impresión.
2. **Tono y saturación**: corregir o cambiar colores, de forma global o de una gama (los rojos, los
   azules) o colorear toda la imagen con un solo tono.
3. **Tamaño de imagen**: llevarla a las medidas y la resolución de impresión (por ejemplo, 10 x
   14.15 cm a 300 DPI), con o sin remuestrear.

La herramienta **Editar** los reúne en la suite, una imagen a la vez, con la vista previa en vivo y
los ajustes directos sobre la imagen que ya tiene Semitonos.

**Referencias de UX.** Los diálogos de tono y saturación y de tamaño de imagen de los editores
clásicos (campos numéricos, cadena de proporciones, unidades, remuestreo, gamas de color y el
ajuste con el cursor sobre la imagen), y los patrones actuales de editores modernos: propiedades
contextuales en un panel lateral en lugar de diálogos modales, vista previa en vivo en el lienzo,
recorte con regla de tercios y oscurecimiento de lo que queda afuera, enderezar arrastrando una
línea, proporciones y medidas de impresión predefinidas, historial visible y atajos de teclado.
No se copia la interfaz de ningún producto: se toma el flujo de trabajo.

## 2. Enfoque elegido y justificación

**Una herramienta nueva, Editar, con tres modos y un historial de pasos aplicados.**

| Enfoque | Resultado |
|---|---|
| A. Herramienta Editar con modos y panel contextual | **Elegido.** Un solo lugar para preparar la imagen; cada modo muestra solo sus controles; reutiliza el lienzo, sus modos de interacción y el cálculo en vivo |
| B. Diálogos modales como en los editores clásicos | Descartado: tapan la imagen y la vista previa queda detrás del diálogo |
| C. Los tres ajustes dentro de cada herramienta | Descartado: triplica código y controles, y cambia las otras herramientas |

El documento se edita de forma **destructiva con historial**: cada ajuste se ve en vivo y, al
aplicarlo (Enter o Aplicar), pasa a ser la imagen actual y queda como un paso del historial, que
se puede deshacer y rehacer.

## 3. Diseño detallado

### 3.1 Interfaz

- **Barra superior**: Abrir, Exportar, Deshacer, Rehacer, los tres modos (Recortar `C`, Tono y
  saturación `Ctrl+U`, Tamaño de imagen `Ctrl+Alt+I`), Comparar (`K`, el comparador de 9.7 de
  spec-semitonos), Ajustar y 100%.
- **Panel lateral contextual**: los controles del modo activo, con **Aplicar** (Enter) y **Cancelar**
  (Esc) al pie, y debajo el **Historial** (lista de pasos; un clic vuelve a ese paso).
- **Lienzo**: la imagen con la vista previa en vivo del ajuste en curso; el antes y después con el
  comparador.
- **Barra de estado**: tamaño en píxeles, tamaño de impresión a la resolución actual y megapíxeles.
- Cambiar de modo con un ajuste sin aplicar pregunta si aplicarlo o descartarlo.

### 3.2 Recortar (C)

Al entrar, un marco cubre toda la imagen:

- **Manijas** en las cuatro esquinas y los cuatro lados; arrastrar dentro del marco lo mueve.
- **Fuera del marco**, el cursor cambia a rotar y arrastrar gira la imagen bajo el marco (de -45 a
  45 grados), como en los editores actuales.
- Mientras se arrastra se ve la **regla de tercios**; lo que queda afuera se oscurece al 55%.
- **Shift** mantiene la proporción; **Alt** escala desde el centro.
- **Enderezar**: con el botón Enderezar, se traza una línea sobre algo que debería estar horizontal
  o vertical y la imagen gira para alinearla.

Panel:

| Control | Valores |
|---|---|
| Proporción | Libre, Original, 1:1, 4:5, 3:2, 16:9, Personalizada (ancho : alto) e Intercambiar |
| Medida de impresión | Ninguna o ancho x alto en cm o pulgadas más resolución (por ejemplo, 10 x 15 cm a 300 DPI): fija la proporción y, al aplicar, remuestrea a esa medida |
| Ángulo | -45 a 45 grados, con paso de 0.1 |
| Posición y tamaño | x, y, ancho y alto en píxeles, editables |

Al aplicar: rotación con interpolación Lanczos sobre RGB y alfa premultiplicado, y recorte; lo que
la rotación deja fuera de la imagen original queda transparente.

### 3.3 Tono y saturación (Ctrl+U)

| Control | Rango | Efecto |
|---|---|---|
| Gama | Todos, Rojos, Amarillos, Verdes, Cianes, Azules, Magentas | A qué colores se aplica |
| Tono | -180 a 180 | Gira el matiz |
| Saturación | -100 a 100 | -100 deja gris; 100 duplica la saturación (con tope) |
| Luminosidad | -100 a 100 | Mezcla hacia negro o hacia blanco |
| Colorear | sí / no | Toda la imagen pasa a un solo tono (0 a 360) y saturación (0 a 100), conservando la luminosidad |

- **Gamas**: cada una cubre 60 grados de matiz alrededor de su centro (rojo 0, amarillo 60, verde
  120, cian 180, azul 240, magenta 300) con una transición suave de 30 grados a cada lado; los
  ajustes de varias gamas se suman. La barra de matices muestra el rango afectado y se puede
  arrastrar para ampliarlo o moverlo.
- **Ajuste sobre la imagen** (el patrón del cursor con la mano): con ese botón activo, presionar
  sobre un color elige la gama de ese píxel y arrastrar en horizontal cambia su saturación; con
  Ctrl, el tono. Usa los modos del lienzo de spec-semitonos 9.3, con Esc para cancelar.
- **Cuentagotas** de la gama: tomar, agregar y quitar matices del rango.
- Cálculo en HLS sobre `float32`; el alfa no cambia.

### 3.4 Tamaño de imagen (Ctrl+Alt+I)

| Control | Valores |
|---|---|
| Ancho y alto | En píxeles, porcentaje, centímetros o pulgadas |
| Cadena de proporciones | Activa por defecto: cambiar uno recalcula el otro |
| Resolución | Píxeles por pulgada o por centímetro |
| Remuestrear | Sí: cambia los píxeles. No: solo cambia la resolución y el tamaño de impresión, sin tocar los píxeles |
| Método | Automático (área para reducir, Lanczos para ampliar), Lanczos, Bicúbico, Bilineal, Vecino más cercano (pixel art) |
| Medidas rápidas | 10 x 15 cm, 13 x 18 cm, A5, A4, ancho de pecho de camiseta (28 cm), carta, todas a 300 DPI, y las medidas guardadas por el usuario |

- Se muestran el tamaño resultante en píxeles, en megapíxeles y en memoria, y el tamaño de impresión.
- **Aviso al ampliar** más de 150%: la imagen se verá suave (los detalles no se inventan).
- Sin techo de tamaño, como el resto de la suite: el límite es la memoria del equipo. Al girar,
  las imágenes con un lado de 32.767 px o más se calculan por bloques (OpenCV no las admite enteras).
- El remuestreo usa **alfa premultiplicado** para que los bordes transparentes no se oscurezcan.
- La vista previa del lienzo muestra el resultado a escala; los números se aplican al confirmar.

### 3.5 Historial y documento

- Cada paso aplicado guarda la imagen resultante (RGB, alfa, resolución). Deshacer y rehacer
  (Ctrl+Z, Ctrl+Y) recorren los pasos; aplicar uno nuevo descarta los posteriores.
- Memoria: hasta 20 pasos o 1.5 GB, lo que ocurra antes; los más viejos se descartan con aviso.
  El alfa del paso actual es `float32`; el de los demás se guarda en 16 bits (la mitad de
  memoria, sin cambio visible en un PNG de 8 bits) y vuelve a `float32` al ser el actual. Un
  arreglo que comparten varios pasos cuenta una sola vez.
- La resolución (DPI) es parte del documento y se exporta en los metadatos.

### 3.6 Exportar y enviar

Desde la sección 10 de [spec.md](spec.md) no hay **Abrir en**: todos los modos trabajan sobre la
misma imagen.

- **Exportar**: PNG, JPG o WebP con la resolución del documento (reutiliza `core.export`).
- **Abrir en Quitar fondo, Semitonos o Vectorizar**: botón que pasa la imagen actual a esa
  herramienta sin guardar un archivo intermedio. Requiere agregar a `Tool` un método
  `abrir_documento(doc)`, implementado por las tres herramientas con su `abrir` actual. Es el
  único cambio en otras herramientas, aprobado con la spec.

### 3.7 Componentes

```
src/image_studio/
  core/edit/                # Python puro, sin Qt
    crop.py                 # rotación con alfa premultiplicado y recorte; enderezar desde una línea
    hue_saturation.py       # gamas de matiz, tono, saturación, luminosidad y colorear (HLS)
    resize.py               # unidades, métodos de remuestreo y alfa premultiplicado
    settings.py             # ajustes de cada modo y validación
  pipeline/
    edit_session.py         # documento, vista previa en vivo, historial de pasos, exportar
  tools/edit/
    panel.py                # Tool "Editar": barra, panel contextual, historial
    recortar.py             # modo de lienzo del recorte (marco, manijas, rotar, enderezar)
    controles.py            # paneles de cada modo
```

Reutiliza `ui/calculo_en_vivo.py`, `ui/canvas/interaccion.py`, `ui/canvas/superposicion.py`,
`ui/canvas/comparador.py`, `ui/widgets.py` y `pipeline/etapas.py`.

### 3.8 Rendimiento

| Operación | Objetivo en el equipo objetivo, imagen de 24 MP |
|---|---|
| Vista previa de tono y saturación durante un arrastre (zona visible) | <= 100 ms por actualización |
| Aplicar tono y saturación a toda la imagen | <= 1 s |
| Vista previa del recorte al mover o rotar el marco | <= 33 ms (solo superposición y transformación de la vista; los píxeles se calculan al aplicar) |
| Aplicar recorte con rotación | <= 1.5 s |
| Aplicar tamaño de imagen | <= 1.5 s |

Aplicar corre en segundo plano desde 4 MP (de la imagen o del resultado): la ventana sigue
respondiendo mientras tanto.

## 4. Decisiones explícitas

### Incluido

- Herramienta **Editar** con los modos Recortar, Tono y saturación y Tamaño de imagen, panel
  contextual, vista previa en vivo, comparador, historial y exportación.
- Recorte con proporciones, medidas de impresión, rotación, enderezar y campos numéricos.
- Tono y saturación por gamas, colorear y ajuste directo sobre la imagen.
- Tamaño de imagen con unidades, resolución, remuestreo opcional, métodos y medidas rápidas.
- Abrir en otra herramienta (3.6): agrega `abrir_documento` a `Tool` y a las tres herramientas.

### Excluido

- Capas, máscaras, pinceles de retoque o ajustes por zonas.
- Curvas, niveles y balance de color (posible ampliación posterior).
- Ampliación con IA (spec aparte, en espera).
- Corrección de perspectiva.
- Lotes. La línea de comandos se agregó después para agentes: [spec-agente.md](spec-agente.md).

## 5. Riesgos

| Id | Riesgo | Mitigación |
|---|---|---|
| R1 | Memoria del historial con imágenes grandes | Límite de pasos y de memoria (3.5) |
| R2 | Bordes oscuros al rotar o remuestrear con transparencia | Alfa premultiplicado; prueba específica (E7) |
| R3 | Tono y saturación lentos en imágenes grandes | Vista previa sobre la zona visible con el cálculo en vivo; tablas por matiz |
| R4 | Diferencias con el resultado de otros editores | Las fórmulas se documentan y se prueban con colores conocidos; no se promete igualdad exacta con ningún producto |

## 6. Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| E1 | Recorte exacto | Recortar sin rotación un rectángulo dado devuelve exactamente esos píxeles |
| E2 | Rotación | Rotar 90 grados un patrón conocido coincide con `np.rot90` salvo el borde de 1 px; 0 grados no cambia la imagen |
| E3 | Enderezar | Una línea a 5 grados de la horizontal da un ángulo de -5 grados |
| E4 | Medida de impresión | Recortar a 10 x 15 cm a 300 DPI produce 1181 x 1772 px y declara 300 DPI |
| E5 | Tono | Tono +120 con gama Todos lleva rojo puro a verde puro (error <= 1 nivel); saturación -100 da grises iguales a la luminosidad HLS |
| E6 | Gamas | Saturación -100 en Rojos deja gris un rojo puro y no cambia un azul puro; en el borde de la transición el efecto es parcial |
| E7 | Alfa premultiplicado | Reducir y rotar un círculo blanco sobre transparente no deja en el borde píxeles visibles más oscuros que el blanco |
| E8 | Tamaño sin remuestrear | Cambiar de 300 a 150 DPI sin remuestrear deja los píxeles idénticos y duplica el tamaño de impresión |
| E9 | Tamaño | 1181 x 1671 px a 300 DPI son 10 x 14.15 cm; pedir 20 cm de ancho con la cadena activa da 2362 x 3342 px |
| E10 | Historial | 20 pasos y deshacer todos devuelve la imagen original exacta |
| E11 | Rendimiento | Los objetivos de 3.8 en el equipo objetivo |
| E12 | Fronteras | `core/edit` y `pipeline/edit_session.py` no importan PySide6 |

## 7. Siguiente paso

Implementar según `docs/plans/editar.md`.

## 8. Ampliación: Quitar fondo como modo de Editar

Estado: aprobada. Fecha: 2026-12-07.

### 8.1 Motivo

Quitar el fondo es una edición más de la imagen, como recortar o cambiar el tamaño, pero hoy es
una herramienta aparte en la barra lateral, con su propio documento, historial y exportación.
Para recortar una foto y luego quitarle el fondo hay que abrirla en Editar, recortarla, enviarla
con **Abrir en** a Quitar fondo, quitar el fondo allí y exportar desde allí. Y si después hace
falta cambiar el tamaño, hay que exportar y volver a abrir en Editar.

Esta ampliación convierte Quitar fondo en el **cuarto modo de Editar** y retira la herramienta de
la barra lateral. El motor, los modelos, el pipeline, los presets y los pinceles no cambian: cambia
dónde viven en la interfaz y cómo entran en el historial.

### 8.2 Enfoque

| Enfoque | Resultado |
|---|---|
| A. Modo de Editar que reutiliza `EditSession` (máscara, pinceles e historial de trazos) mientras está activo, y que al aplicar agrega un paso al historial de Editar | **Elegido.** Mismo modelo de Aplicar y Cancelar que los otros modos; los pinceles conservan su deshacer fino; ningún cambio en `core/`, `engines/` ni en el pipeline de recorte |
| B. Mover todo el código de `tools/background_removal/editor.py` a Editar tal cual, con su historial propio | Descartado: dos historiales visibles en la misma herramienta y Aplicar sin sentido |
| C. Mantener la herramienta y agregar un modo que la abra | Descartado por decisión del usuario: dos lugares con lo mismo |

### 8.3 Modo Quitar fondo (Ctrl+R)

Al entrar, la imagen actual del documento (su RGB y su alfa, si tiene) pasa a una `EditSession`
del modo. Panel:

| Control | Uso |
|---|---|
| Preset | Los presets actuales de Quitar fondo (`producto`, `persona` y los propios), con Guardar preset y Borrar preset |
| **Quitar fondo** (Ctrl+R dentro del modo) | Ejecuta el pipeline en segundo plano con el preset elegido, como hoy. El primer uso carga el modelo |
| Pinceles | Mover (V), **Conservar (A)**, Borrar (E) y Refinar borde (R), con Radio y Dureza |
| Ver original (B) | Muestra la imagen del modo sin la máscara |
| Aplicar (Enter) y Cancelar (Esc) | Como en los otros modos |

- **Atajo de Conservar**: pasa de K a **A**, porque en Editar K es Comparar. Es el único atajo que
  cambia.
- **Deshacer dentro del modo**: mientras el modo tiene cambios sin aplicar, Ctrl+Z y Ctrl+Y
  recorren los trazos y el quitado de fondo (el `MaskHistory` actual). Sin cambios pendientes,
  recorren el historial de Editar como en los otros modos.
- **Aplicar** agrega el paso **Quitar fondo** al historial de Editar con el RGB y el alfa del modo.
  Si el preset tiene limpieza de color, el RGB del paso es el limpiado (`decontaminate`), que hoy
  se calcula al exportar; así, los pasos siguientes y la exportación parten del color correcto
  del borde.
- **Cancelar** descarta la máscara y los trazos y deja el documento como estaba.
- **Cambiar de modo** con cambios sin aplicar pregunta si aplicarlos o descartarlos (3.1).
- **Volver a entrar** sobre un documento que ya tiene alfa permite retocarlo con los pinceles sin
  volver a quitar el fondo. Conservar restaura el color del paso actual: si la limpieza de color
  ya cambió el borde, para recuperar el color original exacto hay que deshacer el paso.
- Mientras el pipeline o el refinado corren, el modo queda ocupado: no se puede aplicar, cambiar de
  modo ni abrir otra imagen, como hoy en Quitar fondo.

### 8.4 Cambios en Editar fuera del modo

- **Pegar (Ctrl+V)** una imagen del portapapeles, que hoy solo tiene Quitar fondo.
- **Exportar** usa el diálogo de exportación de Quitar fondo (`ui/export_dialog.py`): formato,
  fondo transparente, blanco o de color, recortar al contenido con margen y **Preparar para DTF**
  (spec principal, 9). La resolución exportada sigue siendo la del documento. Sin alfa en el
  documento, las opciones de fondo y DTF no cambian el resultado.
- **Abrir en** ofrece Semitonos y Vectorizar; Quitar fondo deja de ser un destino.
- La barra de modos queda: Recortar (C), Tono y saturación (Ctrl+U), Tamaño de imagen
  (Ctrl+Alt+I) y Quitar fondo (Ctrl+R).

### 8.5 Cambios en la suite

| Lugar | Cambio |
|---|---|
| Barra lateral | Editar, Semitonos y Vectorizar, en ese orden. Editar es la herramienta inicial |
| Abrir la app con una ruta | Carga la imagen en Editar (hoy, en Quitar fondo) |
| `tools/background_removal/` | Se elimina. El modo vive en `tools/edit/quitar_fondo.py` (panel del modo y pinceles) |
| `pipeline/session.py` (`EditSession`), `pipeline/remover_cache.py`, presets | Sin cambios; los usa el modo |
| `EditTool` | Recibe `RemoverCache` y `PresetStore`, como hoy `EditorTool` |
| Preparación del motor al iniciar | Sin cambios |
| Presets guardados (`%APPDATA%\ImageStudio\presets.json`) | Se conservan y se cargan en el modo |

`core/`, `engines/` y `pipeline/` no cambian, salvo lo que haga falta para que `EditSession`
reciba un RGB y un alfa en lugar de solo un `ImageDoc`, si resulta necesario.

### 8.6 Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| E13 | Barra lateral | La ventana tiene Editar, Semitonos y Vectorizar; abrir la app con una ruta carga la imagen en Editar |
| E14 | Quitar fondo y aplicar | Con un removedor falso que devuelve un alfa conocido, quitar fondo y aplicar agrega un paso "Quitar fondo" cuyo alfa es ese alfa y cuyo RGB es el limpiado si el preset tiene limpieza de color, y el original si no |
| E15 | Cancelar | Quitar fondo, pintar y cancelar deja el documento idéntico y el historial sin pasos nuevos |
| E16 | Deshacer fino | Dentro del modo, tres trazos y tres Ctrl+Z devuelven la máscara inicial sin tocar el historial de Editar; sin cambios pendientes, Ctrl+Z deshace el último paso de Editar |
| E17 | Encadenar | Recortar, quitar fondo y cambiar el tamaño en la misma sesión exporta un PNG con alfa y la medida pedida |
| E18 | Exportar para DTF | Desde Editar, con Preparar para DTF, el PNG exportado solo tiene alfa 0 o 255 (V13 de la spec principal) |
| E19 | Pegar | Ctrl+V con una imagen en el portapapeles abre un documento nuevo en Editar |
| E20 | Retocar después | Volver a entrar al modo sobre un documento con alfa y pintar Borrar cambia solo la zona pintada |
| E21 | Pruebas del editor | Las pruebas actuales de Quitar fondo (`tests/tools/test_editor.py`) se trasladan al modo y pasan con el cambio de atajo de Conservar |
| E22 | Fronteras | `core/`, `engines/` y `pipeline/` siguen sin importar PySide6 |

### 8.7 Excluido de esta ampliación

- Cambios en el motor, los modelos o el pipeline de recorte.
- Quitar fondo en Semitonos o Vectorizar: siguen recibiendo la imagen con **Abrir en**.
- Máscaras no destructivas o capas: el alfa aplicado es parte del documento, como en el resto de
  Editar.
- Unificar los presets de Quitar fondo con otros presets de la suite.
