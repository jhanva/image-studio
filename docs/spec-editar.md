# Image Studio - Spec: Editar (recortar, tono y saturación, tamaño de imagen)

Estado: borrador para aprobación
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
- Límite de 60 MP, como el resto de la suite.
- El remuestreo usa **alfa premultiplicado** para que los bordes transparentes no se oscurezcan.
- La vista previa del lienzo muestra el resultado a escala; los números se aplican al confirmar.

### 3.5 Historial y documento

- Cada paso aplicado guarda la imagen resultante (RGB, alfa, resolución). Deshacer y rehacer
  (Ctrl+Z, Ctrl+Y) recorren los pasos; aplicar uno nuevo descarta los posteriores.
- Memoria: hasta 20 pasos o 1.5 GB, lo que ocurra antes; los más viejos se descartan con aviso.
- La resolución (DPI) es parte del documento y se exporta en los metadatos.

### 3.6 Exportar y enviar

- **Exportar**: PNG, JPG o WebP con la resolución del documento (reutiliza `core.export`).
- **Abrir en Quitar fondo, Semitonos o Vectorizar**: botón que pasa la imagen actual a esa
  herramienta sin guardar un archivo intermedio. Requiere agregar a `Tool` un método
  `abrir_documento(doc)`, implementado por las tres herramientas con su `abrir` actual. Es el
  único cambio en otras herramientas y se puede dejar para después si se prefiere que sigan sin
  tocarse (ver 4).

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

## 4. Decisiones explícitas

### Incluido

- Herramienta **Editar** con los modos Recortar, Tono y saturación y Tamaño de imagen, panel
  contextual, vista previa en vivo, comparador, historial y exportación.
- Recorte con proporciones, medidas de impresión, rotación, enderezar y campos numéricos.
- Tono y saturación por gamas, colorear y ajuste directo sobre la imagen.
- Tamaño de imagen con unidades, resolución, remuestreo opcional, métodos y medidas rápidas.
- Abrir en otra herramienta (3.6), sujeto a aprobación porque toca las otras herramientas.

### Excluido

- Capas, máscaras, pinceles de retoque o ajustes por zonas.
- Curvas, niveles y balance de color (posible ampliación posterior).
- Ampliación con IA (spec aparte, en espera).
- Corrección de perspectiva.
- Lotes y línea de comandos.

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

Con la spec aprobada (incluida la decisión sobre 3.6), convertirla en un plan de implementación en
`docs/plans/`.
