# Image Studio - Spec: Semitonos para DTF y sublimación

Estado: borrador para aprobación
Fecha: 2026-11-25
Autor: Johan (jhanva)

## 1. Problema y contexto

Al imprimir un diseño sobre una camiseta, las zonas del arte cercanas al color de la tela se ven
mejor si no llevan tinta: la camiseta hace de color. En DTF esto además ablanda el tacto y ahorra
tinta y polvo; en sublimación evita que el borde del diseño se vea como un parche. La técnica
consiste en:

1. **Knockout**: eliminar el color de la camiseta del arte.
2. **Degradado con semitonos**: convertir los colores cercanos al de la camiseta en puntos cuyo
   tamaño crece a medida que el color se aleja, hasta volverse tinta sólida.

La referencia de mercado es DTF-TONES Web, que hace esto en el navegador. Se estudió su
funcionamiento (ver sección 2) y se construye una herramienta propia, sin copiar su código ni
sus tablas, a partir de la teoría clásica de semitonos (función de punto, umbral por píxel y
trama de tangente racional).

Usos:

- **DTF y sublimación**, sobre camisetas oscuras o claras.
- **Entrada**: diseños gráficos (logos, ilustraciones, tipografía, arte con fondo sólido en PNG o
  JPG) y fotos ya recortadas con el quitafondos, con la misma frecuencia.
- **Una imagen a la vez**: la persona mueve los controles mirando la vista previa hasta que el
  resultado le gusta, y entonces exporta. La vista previa es el criterio de calidad.

La herramienta es independiente del quitafondos: para usarla sobre un recorte se exporta el PNG
desde el quitafondos y se abre en Semitonos. No hay botón de envío ni paso en el pipeline.

## 2. Enfoque elegido y justificación

**Trama por umbral calculada con numpy sobre la imagen completa (enfoque A)**, recalculada en
segundo plano por etapas con caché.

| Enfoque | Resultado |
|---|---|
| A. Umbral por píxel con numpy | Elegido. Una sola implementación: la vista previa es exactamente lo que se exporta |
| B. Puntos geométricos dibujados por celda | Descartado: unas 200 mil celdas por imagen; dibujarlas en Python tarda segundos |
| C. Vista previa en shader GPU y exportación con numpy | Descartado: dos implementaciones que deben coincidir píxel a píxel y un stack nuevo (GLSL) |

Lo observado en DTF-TONES Web confirma el enfoque A: su motor es JavaScript en un worker, sin GPU
ni IA, y procesa cada píxel con una tabla de umbrales. Un recálculo completo de 3600x4875 tarda
entre 0.8 y 1.3 s en el equipo del autor. Esa es la experiencia de referencia: mover un control
y ver el resultado en alrededor de un segundo.

## 3. Diseño detallado

### 3.1 Algoritmo por píxel

Entrada: imagen RGB `uint8` y alfa `float32` en [0, 1], ya a la resolución de impresión.

1. **Limpieza**: los píxeles marcados por la limpieza (3.3) o por el borrador **Borrar** quedan
   con alfa 0.
2. **Distancia al color de la camiseta** `k = (kr, kg, kb)`: para cada canal `c`,
   `d_c = (c - k_c) / (255 - k_c)` si `c > k_c`, y `d_c = (k_c - c) / k_c` si `c < k_c`
   (0 si el denominador es 0). La distancia es `d = max(d_r, d_g, d_b)`, en [0, 1].
3. **Cobertura**: `cov = min(1, d / alcance) ** gamma`, con `alcance` en (0, 1] y
   `gamma = 2 ** (-peso / 50)` para `peso` en [-100, 100]. Peso positivo pone más tinta.
4. **Semitransparencia**: modo **Tramar**: `cov *= alfa`. Modo **Corte al 50%**: los píxeles con
   alfa < 0.5 quedan eliminados y el resto ignora su alfa.
5. **Descartar puntos pequeños** con umbral `t`: `cov < t` pasa a 0 y `cov > 1 - t` pasa a 1.
6. **Bordes limpios** de `n` px: la zona con `cov == 1` se dilata `n` px (elemento en cruz) y
   esa dilatación, dentro de los píxeles visibles, pasa a `cov = 1`.
7. **Proteger**: los píxeles pintados con el borrador **Proteger** pasan a `cov = 1`.
8. **Trama**: el píxel lleva tinta si `cov > umbral(x, y)` (3.2). Los píxeles con `cov == 1`
   siempre llevan tinta y los de `cov == 0` nunca.
9. **Restaurar color de tinta** con fuerza `r` en [0, 1]: en píxeles con tinta y `cov < 1`,
   `color = k + (color - k) * (1 + (1 / cov - 1) * r)`, recortado a [0, 255]. Supone que el
   píxel original es una mezcla de tinta y camiseta y la deshace en la proporción `r`.
10. **Salida**: RGBA `uint8` con alfa binario (255 con tinta, 0 sin tinta) y RGB 0 donde no hay
    tinta. No hay alfa intermedio, como exige el film DTF.

### 3.2 Trama

- **Celda**: lado `L = dpi / lpi` px. Coordenadas de trama:
  `u = (x cos a + y sin a) / L`, `v = (-x sin a + y cos a) / L`, con `a` el ángulo.
- **Función de punto** `s(fu, fv)` sobre la parte fraccionaria centrada `fu, fv` en [-0.5, 0.5)
  (los patrones ondulados usan también `u` para la onda):

| Patrón | Función de punto (mayor valor = se entinta antes) |
|---|---|
| Redondo | `cos(2π fu) + cos(2π fv)` |
| Diamante | `-(abs(fu) + abs(fv))` |
| Elipse | `-(fu² + (1.6 fv)²)` |
| Cuadrado | `-max(abs(fu), abs(fv))` |
| Línea | `-abs(fv)` |
| Líneas onduladas | `-abs(fw)`, con `w = v - 0.15 sin(2π u / 4)` y `fw` su parte fraccionaria centrada |
| Puntos ondulados | `cos(2π fu) + cos(2π fw)`, con el mismo `w` |

Los patrones ondulados tienen un periodo de 4 celdas en `u`; los demás, de 1 celda.

- **Umbral**: `umbral = CDF_patrón(s)`, donde `CDF_patrón` es la fracción del área de un periodo
  completo del patrón con valor de punto mayor que `s`. Se precalcula una vez por patrón con un
  muestreo de 512x512 por periodo y se guarda como tabla de 4096 entradas. Así, en una zona de
  color plano, la fracción de píxeles con tinta es igual a la cobertura en todos los patrones.
- **Ajustar a la rejilla** (opción, activa por defecto): reemplaza el vector de celda por el
  vector entero `(p, q)` más cercano en ángulo cuyo largo difiere de `L` menos del 7%. La trama
  queda periódica sobre los píxeles y no genera moiré. La interfaz muestra el LPI y el ángulo
  efectivos (por ejemplo, 35 LPI a 22.5° pasa a 35.1 LPI a 20.6°).
- No se incluye curva de ganancia de punto propia de otro producto.

### 3.3 Limpieza

- **Quitar fondo sólido**: detecta el color dominante del borde de la imagen (moda de los píxeles
  opacos del marco de 1 px) y lo elimina con relleno por inundación desde el borde, con
  tolerancia por canal (componentes conexas de los píxeles parecidos que tocan el borde; lo
  transparente también deja pasar la inundación).
- **Quitar también ese color dentro del arte**: elimina ese color en toda la imagen, incluidas
  zonas encerradas como el interior de las letras.
- **Borrar colores**: lista de colores elegidos con el cuentagotas; se eliminan en toda la imagen.
- **Tolerancia** en %: diferencia máxima por canal, `tolerancia * 255 / 100`.
- **Encoger borde** de `n` px: erosiona `n` px el contorno de lo visible.

### 3.4 Datos

| Modelo | Contenido |
|---|---|
| `HalftoneSettings` | Todos los parámetros de 3.1 a 3.3. Inmutable, serializable a JSON. El ancho de impresión vive en la sesión porque depende de la imagen y no se guarda en los presets |
| `KnockoutMode` | `negro`, `blanco`, `auto` (negro o blanco, el más cercano al color medio del marco de 1 px) o `elegido` (color tomado con el cuentagotas) |
| `Pattern` | `redondo`, `diamante`, `elipse`, `cuadrado`, `linea`, `lineas_onduladas`, `puntos_ondulados` |
| `AlphaMode` | `tramar` o `cortar` |
| `EraseMask` | `uint8` HxW a resolución de impresión: 0 sin marca, 1 Borrar, 2 Proteger |
| `HalftonePreset` | `HalftoneSettings` con nombre. Incluidos: **Camiseta negra** (knockout negro) y **Camiseta blanca** (knockout blanco) |

Valores por defecto de `HalftoneSettings`:

| Parámetro | Valor | Rango |
|---|---|---|
| Color a eliminar | negro | ver `KnockoutMode` |
| Quitar fondo sólido | no | sí / no |
| Quitar ese color dentro del arte | no | sí / no |
| Tolerancia | 8% | 0 a 50% |
| Encoger borde | 0 px | 0 a 10 px |
| LPI | 35 | 10 a 85 |
| Ángulo | 22.5° | 0 a 180° |
| Ajustar a la rejilla | sí | sí / no |
| Patrón | redondo | ver `Pattern` |
| Alcance | 100% | 1 a 100% |
| Peso del punto | 0 | -100 a 100 |
| Descartar puntos pequeños | 3% | 0 a 20% |
| Semitransparencia | tramar | ver `AlphaMode` |
| Bordes limpios | 2 px | 0 a 10 px |
| Restaurar color de tinta | 50% | 0 a 100% |
| Ancho de impresión | ancho en px / 300 (los píxeles del archivo, sin remuestrear; muchos JPG declaran 72 DPI y tomarlo multiplicaría el tamaño) | Se muestra en centímetros. Desde 2,54 cm (1 pulgada), sin máximo. Una imagen de más de 76,2 cm (30 pulgadas) se abre a 76,2; es solo el valor inicial |
| DPI de impresión | 300 | fijo |

### 3.5 Componentes

```
src/image_studio/
  core/halftone/            # Python puro, sin Qt
    screen.py               # funciones de punto, tablas CDF, ajuste a la rejilla, campo de umbral
    knockout.py             # distancia, cobertura, descartar, bordes limpios, restaurar color
    cleanup.py              # fondo por inundación, borrar colores, tolerancia, encoger borde
    render.py               # combina las etapas sobre un rectángulo y devuelve RGBA binario
    settings.py             # HalftoneSettings, enums y validación de rangos
  pipeline/
    halftone_session.py     # imagen a resolución de impresión, EraseMask, historial, caché por etapas
    halftone_presets.py     # presets propios en %APPDATA%\ImageStudio\halftone_presets.json
  tools/halftone/
    panel.py                # Tool "Semitonos": controles, lienzo, cuentagotas, borradores, exportar
```

- `halftone_session` reutiliza `core.history.MaskHistory` sobre la `EraseMask` y
  `core.brush` para estampar los trazos.
- `panel` reutiliza `ui.canvas.CanvasView` (zoom, tablero, antes/después, cursor de pincel) y
  `workers.ejecutar` para el cálculo en segundo plano.
- `ui/app.py` agrega la herramienta en `crear_herramientas`. Ninguna otra herramienta cambia.

### 3.6 Caché por etapas

| Etapa | Contenido | Se recalcula cuando cambia |
|---|---|---|
| E1 Imagen de impresión | RGB y alfa remuestreados (Lanczos, con el color premultiplicado por el alfa para que lo transparente no tiña los bordes) al ancho de impresión a 300 DPI | Ancho de impresión |
| E2 Visible | Alfa tras limpieza, Borrar y modo de semitransparencia | E1, limpieza, `EraseMask` (zona tocada), semitransparencia |
| E3 Cobertura | `cov` `float32` tras pasos 2 a 7 de 3.1 | E2, color a eliminar, alcance, peso, descartar, bordes limpios, Proteger |
| E4 Umbral | Campo de umbral `uint16` HxW | Tamaño de E1, LPI, ángulo, patrón, ajustar a la rejilla |
| E5 Salida | RGBA binario con color restaurado | Cualquiera de las anteriores o restaurar color |

Mover un control recalcula solo desde su etapa. Al cambiar el ancho de impresión, la
`EraseMask` se remuestrea por vecino más cercano y el historial se reinicia.

### 3.7 Flujo en la interfaz

1. **Abrir** una imagen (diálogo o arrastrar y soltar), con los mismos formatos de entrada que el
   quitafondos.
2. **Ajustar** controles agrupados como en 3.4. Cada cambio incrementa un número de generación y
   lanza el cálculo tras 150 ms sin nuevos cambios.
3. **Calcular en segundo plano**: primero el rectángulo visible del lienzo (más un margen igual a
   bordes limpios) y luego la imagen completa. Un resultado con generación vieja se descarta. El
   cálculo comprueba la generación entre etapas y abandona si quedó vieja.
   El parcial solo hace trabajo global cuando la etapa lo exige (la limpieza del fondo inunda
   desde el borde): el alfa visible y la cobertura se calculan en la zona ampliada si su caché no
   está al día, y el color automático a eliminar lee solo el marco de 1 px. Con 48 MP, un parcial
   de 1920x1080 durante un trazo de pincel bajó de 273 a 121 ms; el resultado es idéntico al de la
   imagen completa (pruebas S20 y de fase 4).
4. **Ver** en modo **Camiseta** (fondo del color de la camiseta, editable, por defecto el color a
   eliminar) o **Transparente** (tablero), con antes/después, zoom y ajuste a la ventana.
5. **Cuentagotas**: un clic en el lienzo toma el color a eliminar o agrega un color a borrar.
6. **Borradores**: pinceles **Borrar**, **Proteger** y **Quitar marca** (vuelve a 0), con tamaño en
   centímetros de impresión (teclas `[` y `]`, de 0,1 en 0,1 cm), deshacer y rehacer (Ctrl+Z, Ctrl+Y) y **Limpiar
   todo**.
7. **Presets**: elegir, guardar con nombre y borrar presets propios. Guardan solo
   `HalftoneSettings`, no los trazos.
8. **Exportar** PNG RGBA con 300 DPI en los metadatos, a la resolución de impresión y sin
   recorte. Si el resultado no tiene ningún píxel con tinta, se avisa antes de guardar.
   Desde 4 MP se calcula y escribe en otro hilo, con los ajustes del momento del clic; el PNG
   lleva el perfil de color del documento y se escribe en un temporal que reemplaza al destino
   al terminar. Esc cancela sin tocar el destino. Exportar no cambia la vista previa: la vista a
   distancia y la sonda siguen disponibles.

### 3.8 Casos límite

| Caso | Manejo |
|---|---|
| Arte JPG con artefactos alrededor del fondo | Subir tolerancia; encoger borde para quitar el halo |
| Foto recortada con bordes semitransparentes | Modo Tramar degrada el borde; modo Corte al 50% lo deja nítido |
| Texto pequeño o caras que no deben tramarse | Borrador Proteger |
| Color de camiseta igual a todo el arte | La salida queda sin tinta y la exportación lo avisa |
| Cambiar el ancho después de pintar | La `EraseMask` se remuestrea; el historial se reinicia con aviso |
| Imagen sin fondo sólido en el borde | Quitar fondo sólido no elimina nada y lo informa |
| Rutas con tildes y ñ | Se cargan y exportan correctamente (como V12 de la spec principal) |

### 3.9 Pruebas

- **Unidad (`core/halftone`)**, con imágenes sintéticas generadas en la prueba:
  - fracción de tinta en zonas planas igual a la cobertura para cada patrón;
  - distancia y cobertura en colores conocidos;
  - descartar, bordes limpios, Proteger y restaurar color;
  - periodicidad entera del campo de umbral con ajuste a la rejilla;
  - limpieza por inundación frente a colores encerrados.
- **Sesión**: caché por etapas (qué se recalcula según el parámetro que cambia), descarte por
  generación, deshacer de borradores y remuestreo de la `EraseMask`.
- **Interfaz (pytest-qt)**: abrir, mover un control, recibir la vista previa, pintar, deshacer
  y exportar.
- **Rendimiento**: script de medición en el equipo objetivo; no forma parte de `pytest`.
- El test de fronteras existente cubre `core/halftone` y los módulos nuevos de `pipeline`.

## 4. Decisiones explícitas

### Incluido

- Herramienta **Semitonos** en la barra lateral de la suite, una imagen a la vez.
- Knockout con modos negro, blanco, automático y elegido.
- Degradado con alcance, peso, descartar puntos pequeños, semitransparencia, bordes limpios y
  restaurar color.
- Trama con LPI, ángulo, ajuste a la rejilla y siete patrones.
- Limpieza: fondo sólido, color dentro del arte, colores elegidos, tolerancia y encoger borde.
- Borradores Borrar, Proteger y Quitar marca con deshacer.
- Vista previa en camiseta o transparente, recalculada en segundo plano.
- Presets incluidos y propios.
- Exportación PNG RGBA a 300 DPI con alfa binario.

### Excluido

- Integración con el quitafondos (botón de envío o paso de pipeline).
- Lotes. La línea de comandos se agregó después para agentes: [spec-agente.md](spec-agente.md).
- Exportación vectorial, separación de colores o tramas por canal (CMYK).
- Curva de ganancia de punto de otro producto.
- Aceleración por GPU.
- Exportación JPG o WebP (el film necesita PNG con alfa).

## 5. Riesgos

| Id | Riesgo | Mitigación |
|---|---|---|
| R1 | El recálculo completo con numpy supera el objetivo de S1 en imágenes grandes | Etapas con caché, cálculo del rectángulo visible primero y `float32`; si aun así no alcanza, campo de umbral con `numba` como cambio aislado en `screen.py` |
| R2 | Moiré en la vista previa con zoom de ajuste | La vista reduce con suavizado; la exportación es a resolución completa. Se recomienda revisar al 100% |
| R3 | Memoria con imágenes grandes (varias matrices HxW) | Tipos compactos (`uint8`, `uint16`, `float32`); sin techo de tamaño (195 MP a 30 pulgadas usa unos 7 GB de RAM) |

## 6. Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| S1 | Vista previa completa | 3600x4800 en el equipo objetivo: <= 1.5 s desde el último cambio hasta la imagen completa actualizada (referencia: 0.8 a 1.3 s de DTF-TONES Web) |
| S2 | Vista previa al 100% | Rectángulo visible de 1920x1080: <= 300 ms desde el último cambio |
| S3 | Linealidad | En zonas planas de 512x512, la fracción de píxeles con tinta difiere de la cobertura en menos de 0.02 para cada patrón y cobertura de 0.1 a 0.9 |
| S4 | Knockout | Píxeles con el color exacto de la camiseta: 0 píxeles con tinta |
| S5 | Puntos pequeños | Zona plana con cobertura menor que el umbral de descartar: 0 píxeles con tinta |
| S6 | Alfa binario | La exportación solo contiene alfa 0 o 255 y declara 300 DPI |
| S7 | Fidelidad | La exportación es idéntica píxel a píxel a la última vista previa completa |
| S8 | Proteger | Los píxeles visibles pintados con Proteger salen sólidos (alfa 255, color original) |
| S9 | Rejilla | Con ajuste a la rejilla, el campo de umbral se repite exactamente al desplazarse un periodo del patrón: el vector `(p, q)` en los patrones de 1 celda y `4 (p, q)` en los ondulados |
| S10 | Caché | Cambiar solo el LPI no recalcula E1, E2 ni E3 (test con contadores) |
| S11 | Deshacer | 50 trazos de borrador deshechos devuelven la `EraseMask` original exacta |
| S12 | Fronteras | `core/halftone` y los módulos nuevos de `pipeline` no importan PySide6 |

## 7. Ampliación: tinta única y ajuste de tono

Estado: aprobada. Fecha: 2026-11-30.

### 7.1 Motivo

La herramienta convierte en puntos la distancia al color de la camiseta y conserva el color
original del arte. Las plantillas comerciales de semitono "knockout" para Photoshop resuelven
otro caso frecuente: una foto o un arte pasa a **una sola tinta** sobre fondo transparente, con
el tamaño del punto según la luminosidad. Ese caso sirve para serigrafía de una pantalla, para
DTF de un color y para fotos sobre camisetas oscuras con tinta blanca. Hoy se puede aproximar
con knockout blanco y restaurar 0%, pero los puntos salen del color original y la distancia
por canal (`max(d_r, d_g, d_b)`) no sigue la luminosidad percibida.

Esas plantillas también ajustan **brillo y contraste** antes de tramar. `alcance` y `peso`
cubren parte de eso, pero una foto con poco contraste necesita estirar los tonos medios antes
de calcular la cobertura.

### 7.2 Ajuste de tono

Dos parámetros nuevos, `brillo` y `contraste`, en [-100, 100], los dos con 0 por defecto. Se
aplican al RGB antes del paso 2 de 3.1, con la misma tabla de 256 entradas para cada canal:

```
f = 2 ** (contraste / 50)                      # de 0.25 a 4
v' = clip((v / 255 - 0.5) * f + 0.5 + brillo / 200, 0, 1) * 255
```

- El RGB ajustado solo alimenta la distancia y la cobertura (pasos 2 y 3). El color de los
  puntos en el modo de color original y la restauración del paso 9 usan el RGB sin ajustar, así
  que el tono cambia dónde hay tinta y no el color de la tinta.
- Con `brillo = contraste = 0` la tabla es la identidad y el resultado es idéntico al actual.
- El knockout se mide sobre la imagen ajustada. Con tono distinto de 0, un píxel del color
  exacto de la camiseta puede llevar tinta; S4 se exige solo con el tono neutro.

### 7.3 Modo de tinta

Parámetro nuevo `tinta` (`TintMode`): `original` (por defecto, comportamiento actual) o `unica`.
En modo `unica`, más el color `color_tinta`:

1. **Distancia por luminancia** en lugar del paso 2: `Y = 0.299 R + 0.587 G + 0.114 B` sobre el
   RGB ajustado (7.2), y `Y_k` la luminancia del color de la camiseta `k`.
   `d = (Y - Y_k) / (255 - Y_k)` si `Y > Y_k`, y `d = (Y_k - Y) / Y_k` si `Y < Y_k` (0 si el
   denominador es 0). Con knockout blanco, `d` es la oscuridad de la imagen; con knockout
   negro, su claridad, que es lo que pide una tinta blanca sobre camiseta negra.
2. Los pasos 3 a 8 no cambian (cobertura, semitransparencia, descartar, bordes limpios,
   Proteger y trama).
3. **Salida**: todo píxel con tinta toma `color_tinta`; el paso 9 (restaurar) no se aplica y
   su control queda deshabilitado. Los píxeles con Proteger salen sólidos con `color_tinta`.
   El alfa sigue siendo binario como en el paso 10.

`color_tinta` se elige con un botón de color o con el cuentagotas; por defecto es negro.

### 7.4 Cambios en datos, caché e interfaz

| Lugar | Cambio |
|---|---|
| `HalftoneSettings` (3.4) | Campos `brillo`, `contraste`, `tinta` y `color_tinta` con rangos y validación. Los presets guardados antes de la ampliación siguen cargando: `from_dict` ignora claves desconocidas y los campos nuevos toman su valor por defecto |
| `TintMode` (3.4) | Enum nuevo: `original` o `unica` |
| Presets incluidos | **Una tinta blanca** (knockout negro, tinta única blanca) y **Una tinta negra** (knockout blanco, tinta única negra) |
| Caché (3.6) | `brillo`, `contraste` y `tinta` recalculan desde E3. `color_tinta` solo recalcula E5 |
| `knockout.py` | Tabla de tono y distancia por luminancia |
| `render.py` | Salida de un solo color cuando `tinta` es `unica` |
| Panel (3.7) | Grupo **Tono** con brillo y contraste; selector **Tinta** (Color original / Tinta única) con su color. El cuentagotas suma el destino "color de tinta" |

Ninguna otra herramienta cambia y `core/halftone` sigue sin importar PySide6.

### 7.5 Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| S13 | Tono neutro | Con `brillo = contraste = 0`, la salida es idéntica píxel a píxel a la de antes de la ampliación para las imágenes sintéticas de las pruebas existentes |
| S14 | Tinta única | En modo `unica`, la exportación solo contiene píxeles con alfa 0 o píxeles con alfa 255 y RGB igual a `color_tinta` |
| S15 | Linealidad por luminancia | Knockout blanco, tinta única, `alcance` 100%, `peso` 0 y descartar 0: en zonas grises planas de 512x512 con luminancia `Y`, la fracción de píxeles con tinta difiere de `(255 - Y) / 255` en menos de 0.02 |
| S16 | Contraste | Con `contraste > 0`, la distancia entre la cobertura de dos grises planos simétricos respecto a 128 crece frente a `contraste = 0` |
| S17 | Caché | Cambiar solo `color_tinta` no recalcula E1 a E4 (test con contadores) |

### 7.6 Excluido de la ampliación

- Más patrones decorativos: los siete actuales cubren la producción y cada patrón nuevo exige
  su tabla CDF y su prueba de linealidad. Se reconsidera aparte si hace falta.
- Curvas de tono libres o niveles por canal.
- Varias tintas o separación por colores.

## 8. Ampliación: impresión DTF

Estado: aprobada. Fecha: 2026-11-30.

### 8.1 Motivo

Una auditoría con cartas sintéticas a 300 DPI (valores por defecto, camiseta negra) encontró:

- **Puntos que el DTF no retiene**: 82 manchas de tinta de 2 px o menos y puntos de 1 px al
  inicio de los degradados. Por debajo de unos 0.2 a 0.25 mm (3 px) el punto no sujeta el polvo
  y se pierde en el lavado. También quedan 91 huecos de 3 px o menos que la ganancia de punto
  cierra. `descartar` está en % de cobertura, así que el tamaño real del punto mínimo depende
  del LPI.
- **Tono sin calibrar**: al mezclar la salida en luz lineal (mezcla óptica física), los tonos
  medios se ven entre 20 y 30 puntos de L* más claros que el original; al mezclar en sRGB, el
  restaurar por defecto (50%) da ΔE medio 9.8. La ganancia de punto real del DTF empuja en
  sentido contrario y solo una impresión dice cuál domina. `peso` puede compensarlo (peso -57
  equivale a la conversión a luz lineal), pero no hay forma de elegir su valor.
- **La vista previa no muestra el tono percibido**: el lienzo reduce en sRGB y no simula la
  distancia de visión.

Además, la investigación de mercado mostró patrones decorativos y texturas de desgaste como
funciones habituales de las herramientas pagas.

Esta ampliación agrega punto y hueco mínimos en milímetros (8.2), una carta de calibración
(8.3), una vista a distancia (8.4) y patrones y desgaste (8.5). La protección automática del
detalle fino queda para una ampliación posterior, después de calibrar con impresiones reales.

### 8.2 Punto y hueco mínimos

Parámetros nuevos `punto_minimo_mm` y `hueco_minimo_mm`, en [0, 1], con 0.25 y 0.15 por
defecto. En píxeles de impresión: `d = mm * 300 / 25.4` (0.25 mm son 2.95 px).

Paso nuevo **8b**, después de la trama (paso 8 de 3.1) y antes de restaurar el color:

1. **Puntos**: cada componente conexo de tinta (vecindad de 8) cuya caja delimitadora tiene un
   lado mayor menor que `d_punto` se queda sin tinta, salvo que contenga algún píxel con
   `cov == 1` (zonas sólidas y Proteger no pierden detalle).
2. **Huecos**: cada componente conexo sin tinta (vecindad de 4) que está completamente dentro de
   lo visible y cuya caja tiene un lado mayor menor que `d_hueco` pasa a tener tinta, con el
   color restaurado de cada píxel (o `color_tinta` en tinta única).

El criterio usa la caja delimitadora y no el área para que sea local: un componente afectado
nunca se extiende más de `d` píxeles. La vista parcial (3.7, paso 3) calcula el paso 8b sobre el
rectángulo ampliado en `max(d_punto, d_hueco) + 1` píxeles y recorta, así que coincide con la
imagen completa.

`descartar` se conserva: ajusta los extremos del tono, mientras que el punto mínimo garantiza
que lo impreso se sostenga.

Con `punto_minimo_mm = hueco_minimo_mm = 0` el paso 8b no se aplica y la salida es la de la
versión 0.7.0. La prueba de no regresión (S13) fija esos dos valores en 0 y conserva sus hashes.

Interfaz: dos controles en el grupo Degradado, **Punto mínimo** y **Hueco mínimo**, en mm con
paso 0.05, mostrando al lado su equivalente en píxeles.

### 8.3 Carta de calibración

Acción **Carta de calibración...** en la barra de Semitonos. Exporta un PNG a 300 DPI, generado
en `core/halftone/calibration.py` sin Qt:

- **Filas**: un valor de peso por fila: -80, -60, -40, -20, 0, 20 y 40.
- **Columnas**: nueve parches de 10% a 90%. El color de cada parche es la mezcla
  `k + (tinta - k) * p` entre el color de la camiseta `k` y un color de tinta de referencia:
  `color_tinta` en tinta única; en color original, blanco si la luminancia de `k` es menor que
  128 y negro si no.
- **Parche** de 0.6 x 0.6 pulgadas: la mitad superior es el color de la mezcla impreso sólido
  (referencia) y la inferior es el semitono de ese mismo color con los ajustes actuales y el peso
  de su fila.
- **Rótulos** con `cv2.putText`: el peso de cada fila, el porcentaje de cada columna y una
  cabecera con LPI, patrón, color a eliminar, modo de tinta y punto mínimo.

La carta usa los ajustes actuales salvo el peso, sin limpieza ni borradores. El README explica
el uso: imprimir la carta, mirarla a 1 o 1.5 m y elegir la fila cuyo semitono se parece más a su
referencia sólida en los tonos medios; ese es el peso para esa combinación de camiseta, tinta y
trama.

### 8.4 Vista a distancia

Opción **Vista a distancia** en la barra (tecla D), que solo cambia lo que se muestra; la
exportación no cambia.

`core/halftone/preview.py`, `distance_view(rgba, camiseta, sigma_px)`:

1. Compone la salida sobre el color de la camiseta de la vista, en luz lineal (conversión sRGB
   exacta).
2. Reduce la imagen en luz lineal a 2 MP como máximo (`cv2.INTER_AREA`).
3. Desenfoca con una gaussiana de `sigma = 0.5 * L` (lado de la celda, 3.2), escalada a la
   resolución reducida.
4. Vuelve a sRGB.

Se recalcula en segundo plano tras cada vista previa completa, mientras la opción esté activa.

### 8.5 Patrones nuevos y desgaste

Tres patrones nuevos en la tabla de 3.2:

| Patrón | Función de punto |
|---|---|
| Cruz | `-min(abs(fu), abs(fv))` |
| Anillo | `-abs(sqrt(fu² + fv²) - 0.3)` |
| Estocástico | Sin función de punto: el umbral sale de una baldosa de ruido azul de 128x128 generada una vez por *void-and-cluster* con semilla fija y convertida a rangos uniformes |

- Cruz y Anillo usan la tabla CDF de 3.2, así que mantienen la linealidad (S3).
- En Estocástico cada celda de la baldosa ocupa `max(1, round(d_punto))` píxeles para que el
  grano respete el punto mínimo. LPI, ángulo y ajuste a la rejilla no se aplican y sus
  controles se deshabilitan. Su linealidad viene de los rangos uniformes.

**Desgaste** (textura vintage generada, sin imágenes de terceros):

- Parámetros: `desgaste` en [0, 100]% (0 por defecto), `escala_desgaste_mm` en [1, 20] (6 por
  defecto) y `semilla` entera.
- Campo de ruido: ruido de valor fractal de 3 octavas con periodo base de
  `escala_desgaste_mm` en píxeles de impresión, convertido a rangos uniformes en [0, 1).
  Depende solo de la forma de la imagen, la escala y la semilla, y se guarda en caché como el
  campo de umbral.
- Paso nuevo **7b**, después de Proteger: los píxeles con `ruido < desgaste / 100` pasan a
  `cov = 0`, salvo los pintados con Proteger. En una zona sólida se pierde una fracción igual a
  `desgaste`.

### 8.6 Cambios en datos, caché e interfaz

| Lugar | Cambio |
|---|---|
| `HalftoneSettings` | `punto_minimo_mm`, `hueco_minimo_mm`, `desgaste`, `escala_desgaste_mm`, `semilla`. Presets anteriores cargan con los valores por defecto |
| `Pattern` | `cruz`, `anillo`, `estocastico` |
| Caché (3.6) | `desgaste`, `escala_desgaste_mm` y `semilla` recalculan desde E3; el campo de ruido se guarda aparte con clave (forma, escala, semilla). `punto_minimo_mm` y `hueco_minimo_mm` solo afectan a E5. En Estocástico, el campo de umbral depende también de `punto_minimo_mm` |
| `knockout.py` / `render.py` | Pasos 7b y 8b |
| `screen.py` | Patrones Cruz, Anillo y la baldosa estocástica |
| Módulos nuevos | `core/halftone/calibration.py`, `core/halftone/preview.py` y `core/halftone/noise.py` |
| Panel | Punto y hueco mínimos en Degradado; grupo **Desgaste** (cantidad, escala, semilla y botón Otra semilla); acciones Carta de calibración y Vista a distancia |

### 8.7 Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| S18 | Punto mínimo | Con `punto_minimo_mm` 0.25, la salida no tiene componentes de tinta sin píxeles de `cov == 1` cuya caja tenga un lado mayor menor que 2.95 px |
| S19 | Hueco mínimo | Con `hueco_minimo_mm` 0.15, no quedan huecos dentro de lo visible con caja menor que 1.77 px |
| S20 | Parcial con 8b | Una vista parcial con punto y hueco mínimos coincide píxel a píxel con la imagen completa |
| S21 | Costo de 8b | El paso 8b suma <= 150 ms a la imagen de 3600x4800 (script de medición) |
| S22 | Carta | 7 filas y 9 columnas; las referencias son sólidas (alfa 255) con el color exacto de la mezcla y cada semitono coincide con el render de un parche uniforme con ese peso |
| S23 | Vista a distancia | En una zona plana con fracción `f` de tinta blanca sobre negro, la vista vale `sRGB(f)` con error <= 2; la exportación es idéntica con la vista activa o no |
| S24 | Linealidad de patrones | S3 se cumple para Cruz, Anillo y Estocástico |
| S25 | Desgaste | En una zona sólida, la fracción sin tinta es `desgaste` con error <= 0.03; la misma semilla repite el resultado; Proteger no pierde tinta |
| S26 | Sin regresión | Con punto y hueco mínimos en 0 y desgaste 0, la salida es la de 0.7.0 (S13) |

### 8.8 Excluido de esta ampliación

- Protección automática de detalle fino (siguiente ampliación).
- Curvas de ganancia de punto por canal o perfiles de impresora.
- Texturas a partir de imágenes.
- Ampliar con IA (spec aparte, en espera).

## 9. Ampliación: interacción en pantalla

Estado: aprobada. Fecha: 2026-12-01.

### 9.1 Motivo

Hoy todo se ajusta con barras en el panel lateral, y ni siquiera eso se ve en vivo: el panel
espera 150 ms sin cambios antes de calcular (`programar` reinicia el temporizador con cada
cambio), así que mientras se arrastra una barra la vista no cambia hasta que se suelta.

Medición sobre una imagen de 3600x4800 (equipo del autor, 2026-12-01, mediana de tres cambios),
tiempo desde el cambio hasta la zona visible actualizada:

| Control | Zona de 800x600 (con zoom) | Zona de 1920x1080 (ajustada a la ventana) |
|---|---|---|
| Ángulo | 28 ms | 143 ms |
| LPI | 69 ms | 120 ms |
| Alcance | 39 ms | 188 ms |
| Peso | 54 ms | 172 ms |
| Restaurar color, punto mínimo | 30 a 34 ms | 120 a 123 ms |
| Tolerancia de limpieza | 529 ms | 556 ms |

Con zoom, que es como se trabaja el detalle, los controles de trama, cobertura y salida admiten
arrastre continuo a 15 a 30 cuadros por segundo; con la imagen entera visible, a unos 6 a 8. La
tolerancia recalcula la inundación sobre toda la imagen y no admite arrastre continuo.

Esta ampliación agrega cálculo en vivo (9.2), modos de interacción del lienzo (9.3) y seis
interacciones directas sobre la imagen (9.4 a 9.9), y reorganiza el panel para sostenerlas (9.10).

### 9.2 Cálculo en vivo

Componente compartido `ui/calculo_en_vivo.py` (`CalculoEnVivo`), que reemplaza el temporizador
de espera de los paneles de Semitonos y Vectorizar:

1. **Un cambio con el cálculo libre** lanza de inmediato el cálculo del rectángulo visible.
2. **Un cambio con un cálculo en curso** lo marca pendiente; al terminar se calcula solo el
   último (el más reciente gana; los intermedios se descartan).
3. **La imagen completa** se calcula solo tras 400 ms sin cambios y nunca durante un gesto en
   curso (arrastre de una barra o de una interacción del lienzo). Un cambio la abandona entre
   etapas, como ya ocurre con la generación (3.7). Si se ve toda la imagen, el cálculo del
   rectángulo visible ya es la imagen completa: si sigue vigente al terminar, no se repite.
4. Mientras dura un gesto, la barra de estado no muestra tiempos, para no distraer.

Vectorizar no tiene cálculo parcial: usa la regla 2 (el más reciente gana) con la imagen
completa.

### 9.3 Modos de interacción del lienzo

`ui/canvas/interaccion.py` define `InteraccionLienzo`, con los métodos `presionar`, `mover`,
`soltar`, `sobrevolar`, `tecla` y `cancelar`, y con elementos de superposición propios
(manijas, rótulos, resaltados) como ítems de la escena.

- `CanvasView` conserva para todos los modos el zoom con la rueda, el desplazamiento con el botón
  central o con espacio más arrastre, y el ajuste a la ventana.
- El pincel actual pasa a ser un modo (`PincelInteraccion`), que emite las mismas señales
  `trazo_inicio`, `trazo_mueve` y `trazo_fin`: el editor de Quitar fondo no cambia.
- Un solo modo activo a la vez. Esc cancela el gesto en curso y devuelve los ajustes que había al
  empezarlo.

Modos y atajos de Semitonos (los actuales se conservan):

| Modo | Tecla | Qué hace |
|---|---|---|
| Mover | V | Desplazar y hacer zoom |
| Borrar, Proteger, Quitar marca | E, P, Q | Pinceles (sin cambios) |
| **Trama** | G | Control de ángulo y LPI sobre la imagen (9.4) |
| **Tono** | A | Ajuste directo de alcance y peso (9.5) |

La lupa (L), el comparador (K) y la sonda funcionan con cualquier modo.

### 9.4 Control de trama (G)

Al presionar sobre la imagen aparece en ese punto un círculo con una manija:

- **Girar la manija** cambia el ángulo; **alejarla o acercarla al centro** cambia el LPI en escala
  logarítmica, de 10 LPI a 40 px de pantalla del centro a 85 LPI a 240 px.
- **Shift** ajusta el ángulo a pasos de 7.5 grados y el LPI a enteros.
- Un rótulo junto a la manija muestra el valor pedido y, con ajuste a la rejilla, el efectivo
  (por ejemplo, "35 LPI · 22.5°, efectivo 35.1 · 20.6°").
- Dentro del círculo se dibujan tres celdas de la trama a la escala de la vista, como guía.
- Doble clic vuelve a los valores del preset activo.
- Las barras del panel siguen a los valores en todo momento.

### 9.5 Ajuste directo de tono (A)

Presionar y arrastrar sobre la imagen:

- **Horizontal**: alcance, 1% cada 4 px de pantalla.
- **Vertical** (hacia arriba, más tinta): peso, 1 punto cada 3 px.
- **Alt más arrastre**: brillo (horizontal) y contraste (vertical), con la misma escala.
- **Shift**: ajuste fino, a la cuarta parte de la velocidad.
- Un rótulo junto al cursor muestra los dos valores ("Alcance 82% · Peso +15").

### 9.6 Lupa al 100% (L)

Activa o desactiva una lupa que sigue al cursor cuando el zoom es menor que 100%:

- Un cuadro de 256x256 px de pantalla, desplazado del cursor para no taparlo, muestra la salida a
  resolución de impresión (1 px de impresión por px de pantalla) alrededor del punto.
- Se calcula con `HalftoneSession.render` sobre ese rectángulo (menos de 50 ms con la cobertura en
  caché), con la regla de "el más reciente gana".
- Con zoom de 100% o más se oculta, porque la vista ya muestra los puntos reales.

Resuelve la confusión del moiré de la vista reducida (riesgo R2).

### 9.7 Comparador antes y después (K)

Activa o desactiva una línea vertical sobre la imagen que se arrastra con el mouse: a la izquierda
se ve el original y a la derecha el resultado. `ImageLayer` dibuja cada imagen recortada a su
lado de la línea. El interruptor B (ver original) se conserva.

### 9.8 Sonda

Al pasar el mouse sobre la imagen, una etiqueta bajo el lienzo muestra, a 10 actualizaciones por
segundo como máximo: posición, RGB del original, cobertura y si el píxel lleva tinta (por ejemplo,
"x 1204, y 880 · RGB 182, 40, 52 · cobertura 37% · con tinta"). Va en una etiqueta propia y no en
la barra de estado para no tapar sus avisos (errores, resultado sin tinta). Mientras la vista se
recalcula muestra "calculando...": la sonda lee las etapas en caché.

`HalftoneSession.sondear(x, y)` lo calcula para un píxel: la tinta sale del render de un
rectángulo de 1x1 (la vista parcial coincide con la completa, incluido el punto mínimo) y la
cobertura, de una ventana de `bordes_limpios_px` alrededor del píxel.

### 9.9 Tolerancia desde el cuentagotas

En el modo de cuentagotas de **Agregar color a borrar**, presionar sobre un color y arrastrar
hacia afuera fija la tolerancia (1% cada 3 px de pantalla, de 0 a 50%):

- Mientras se arrastra, un resaltado semitransparente marca, en la zona visible, los píxeles que
  se borrarían (comparación por canal con `cleanup.similar` sobre el rectángulo visible).
- Al soltar se agrega el color con esa tolerancia y se recalcula la limpieza completa.
- Un clic sin arrastre conserva el comportamiento actual.

### 9.10 Organización del código

- `tools/halftone/panel.py` (hoy 971 líneas) se divide en `panel.py` (la herramienta y su
  coordinación), `controles.py` (grupos del panel y la ida y vuelta entre controles y ajustes) e
  `interacciones.py` (los modos Trama y Tono, la lupa, el comparador, la sonda y la tolerancia).
- Componentes compartidos nuevos: `ui/calculo_en_vivo.py`, `ui/canvas/interaccion.py` y
  `ui/canvas/superposicion.py` (rótulos y manijas que no se escalan con el zoom).
- Vectorizar adopta `CalculoEnVivo`. Los modos del lienzo para Vectorizar quedan fuera de esta
  ampliación.
- Las sesiones usan la base `pipeline/etapas.py` (`SesionPorEtapas`), incorporada con la
  limpieza de código (#28).

### 9.11 Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| S27 | Vivo durante el arrastre | Con una zona visible de 800x600 sobre la imagen de 3600x4800, al arrastrar el ángulo con el control de trama la vista se actualiza al menos cada 100 ms en el equipo objetivo |
| S28 | Sin cálculo completo en el gesto | Durante un gesto no empieza ningún cálculo de la imagen completa; empieza 400 ms después del último cambio (prueba con contadores) |
| S29 | El más reciente gana | Diez cambios seguidos durante un cálculo producen exactamente un cálculo más, con los últimos ajustes |
| S30 | Esc | Esc durante un gesto de trama o de tono deja los ajustes exactamente como estaban al empezar |
| S31 | Trama | Girar la manija 90 grados desde 22.5 deja el ángulo en 112.5; con Shift, el valor es múltiplo de 7.5 |
| S32 | Lupa | La lupa muestra exactamente `render` del rectángulo bajo el cursor |
| S33 | Sonda | `sondear` coincide con la salida completa en 1000 píxeles al azar (tinta y cobertura) |
| S34 | Tolerancia | El resaltado durante el arrastre marca exactamente los píxeles que borra la limpieza al soltar, dentro de la zona visible |
| S35 | Editor intacto | Las pruebas del editor de Quitar fondo pasan sin cambios |

### 9.12 Excluido de esta ampliación

- Deshacer y rehacer de los cambios de ajustes (Esc cubre el gesto en curso; los borradores
  conservan su historial).
- Gestos táctiles y de lápiz.
- Modos del lienzo para Vectorizar y Quitar fondo, salvo el cálculo en vivo en Vectorizar.
- Ajuste directo de la tolerancia del fondo sólido (sigue en el panel).

## 10. Ampliación: flujo rápido

Estado: aprobada. Fecha: 2026-12-06.

### 10.1 Motivo

La herramienta ya cubre lo que ofrece la referencia de mercado (sección 1) y bastante más, pero
el camino corto no es evidente. En la referencia, el caso habitual son dos acciones: abrir el arte
y exportar, porque el color de fondo se elimina solo. Aquí:

- El preset inicial es **Camiseta negra**: elimina negro y deja apagado **Quitar el fondo sólido**.
  Con un arte sobre fondo de color (por ejemplo, un cielo azul), la primera vista previa trama el
  fondo en lugar de quitarlo, y la persona tiene que saber qué casilla activar y qué color elegir.
- El panel muestra unos 30 controles en 9 grupos a la vez. Los esenciales (color a eliminar,
  frecuencia, alcance, peso) quedan mezclados con los de ajuste fino y producción (punto mínimo,
  desgaste, semilla).
- La frecuencia solo se cambia con una barra de 10 a 85 LPI o con el control de trama (9.4).
  Las frecuencias habituales en DTF son pocas y conviene tenerlas a un clic.

Esta ampliación agrega un preset de fondo automático que pasa a ser el inicial (10.2), botones de
frecuencia (10.3) y grupos plegables en el panel (10.4). No cambia el algoritmo: con los mismos
ajustes, la salida es idéntica.

### 10.2 Preset "Fondo automático"

Preset incluido nuevo en `HALFTONE_PRESETS`:

| Ajuste | Valor |
|---|---|
| Color a eliminar | `auto` (negro o blanco, el más cercano al color medio del marco, 3.4) |
| Quitar fondo sólido | sí |
| Resto | valores por defecto de 3.4 |

- Aparece primero en la lista de presets.
- Pasa a ser el **preset inicial** de la herramienta y el que se vuelve a seleccionar al borrar un
  preset propio (hoy, en los dos casos, **Camiseta negra**). Los cuatro presets incluidos
  actuales no cambian.
- Con un arte sobre fondo sólido, abrir y exportar da el resultado sin tocar nada: el fondo se
  elimina por inundación desde el borde (3.3) y el resto se trama contra negro o blanco según el
  marco.
- Con una imagen sin fondo sólido (una foto sin recortar) o con el fondo ya transparente, la
  limpieza no elimina nada y lo informa (3.8); el color a eliminar automático vale negro si el
  marco no tiene píxeles opacos. El comportamiento es el de hoy con esos ajustes.
- La vista Camiseta usa, como hoy, el color a eliminar resuelto (`_knockout_mostrado`) mientras la
  persona no elija otro.

No se agrega un modo nuevo de color a eliminar: tomar el color del fondo como color de la
camiseta mezclaría dos decisiones distintas (qué se quita y sobre qué se imprime) y ya existe el
cuentagotas para elegirlo.

### 10.3 Botones de frecuencia

Una fila de botones en el grupo Trama, bajo la barra **Frecuencia**: **20**, **25**, **30**,
**35**, **40** y **45** LPI.

- Un clic fija el LPI pedido en ese valor, igual que mover la barra: lanza el cálculo en vivo
  (9.2) y la etiqueta **Efectiva** muestra el valor tras ajustar a la rejilla.
- El botón cuyo valor coincide con el LPI pedido aparece marcado; con cualquier otro valor
  (barra o control de trama) ninguno lo está. Son botones exclusivos y marcables (`QButtonGroup`)
  que siguen al valor y no guardan estado propio.
- En el patrón Estocástico se deshabilitan junto con la barra, el ángulo y el ajuste a la rejilla
  (8.5).

### 10.4 Grupos plegables

Componente compartido nuevo `ui/widgets.py` `GrupoPlegable`: un título con una flecha que pliega
o despliega su contenido con un clic, con la misma apariencia de grupo que `QGroupBox`.

El grupo Degradado se divide en dos y el panel queda así:

| Grupo | Contenido | Estado inicial |
|---|---|---|
| Preset | sin cambios | siempre visible (no plegable) |
| Color a eliminar | sin cambios | desplegado |
| Limpieza | sin cambios | desplegado |
| Trama | frecuencia, botones (10.3), ángulo, rejilla, efectiva, patrón | desplegado |
| **Degradado** | alcance, peso, tinta y color de tinta | desplegado |
| **Ajuste fino** (nuevo) | descartar puntos, semitransparentes, bordes limpios, restaurar color, punto y hueco mínimos | plegado |
| Tono | sin cambios | plegado |
| Desgaste | sin cambios | plegado |
| Impresión | sin cambios | desplegado |
| Borradores | sin cambios | plegado |

- Plegar un grupo solo lo oculta: sus controles conservan su valor y siguen aplicándose.
- Un grupo plegado con algún valor distinto del preset activo muestra un punto junto al título,
  para que un ajuste oculto no pase desapercibido. Se compara con `preset_activo()`; sin preset
  activo (ajustes modificados a mano), con los valores por defecto de 3.4.
- El estado plegado o desplegado dura lo que la sesión de la app; no se guarda entre ejecuciones.
- Los atajos y las interacciones del lienzo no dependen de que su grupo esté desplegado: por
  ejemplo, el modo Tono (A) cambia alcance y peso aunque Degradado esté plegado.

### 10.5 Cambios en datos e interfaz

| Lugar | Cambio |
|---|---|
| `pipeline/halftone_presets.py` | Preset **Fondo automático** y constante del preset inicial, usada al abrir la herramienta y al borrar un preset |
| `ui/widgets.py` | `GrupoPlegable` |
| `tools/halftone/controles.py` | Botones de frecuencia; grupo Ajuste fino; grupos plegables con su indicador de valores modificados |
| `tools/halftone/panel.py` | Preset inicial y habilitación de los botones de frecuencia junto a la barra de LPI |

`HalftoneSettings`, `core/halftone` y la caché no cambian. Ninguna otra herramienta cambia.

### 10.6 Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| S36 | Preset inicial | Al crear la herramienta, el preset seleccionado es Fondo automático y los ajustes valen `knockout = auto` y `quitar_fondo = True`, con el resto por defecto; al borrar un preset propio se vuelve a seleccionar |
| S37 | Dos acciones | Arte sintético sobre fondo sólido de color medio: con el preset inicial, la exportación no tiene tinta en ningún píxel del fondo y sí en el arte |
| S38 | Sin regresión | Con los ajustes de cualquiera de los cuatro presets anteriores, la salida es idéntica píxel a píxel a la de 0.9.0 |
| S39 | Botones de frecuencia | Un clic en 30 deja el LPI pedido en 30 y marca solo ese botón; con 33 en la barra no hay ninguno marcado; en Estocástico están deshabilitados |
| S40 | Plegar no cambia ajustes | Plegar y desplegar todos los grupos deja `ajustes_actuales()` igual |
| S41 | Indicador | Cambiar el desgaste con su grupo plegado muestra el punto en Desgaste; volver al valor del preset lo quita |
| S42 | Interfaz existente | Las pruebas actuales del panel de Semitonos pasan, adaptadas solo al nuevo preset inicial donde lo asumían |

### 10.7 Excluido de esta ampliación

- Un modo "simple" que oculte controles o un asistente paso a paso: los grupos plegables cubren la
  necesidad sin dos interfaces que mantener.
- Recordar el preset elegido o el estado de los grupos entre ejecuciones.
- Tomar el color del fondo como color de la camiseta (ver 10.2).
- Botones de valores fijos para otros controles (ángulo, alcance, peso).
- Exportación JPG o WebP (sigue excluida, 4).

## 11. Ampliación: solo transparencias

Estado: aprobada. Fecha: 2026-12-15.

### 11.1 Motivo

En DTF la base blanca se imprime al 100% bajo todo píxel con algo de alfa: el film no admite tinta
semitransparente. Un humo, un resplandor, una sombra difusa o un borde suavizado al 30% de opacidad
recibe la misma base blanca que un píxel sólido y sale como una neblina clara, un halo o un borde
plateado tras el planchado. La práctica habitual del sector es entregar solo píxeles sólidos o
transparentes y convertir los efectos suaves en semitono de puntos opacos, dejando sólidos el
contorno, el texto y el arte plano. Es el dolor que atacan los plugins de pago para Photoshop.

Las alternativas comunes resuelven solo una parte:

| Solución | Resultado con un humo al 40% |
|---|---|
| Umbral de alfa (Preparar para DTF de Exportar, 9; Corte al 50%) | Desaparece entero o queda como una mancha sólida |
| Choke de la base blanca en el RIP | Recorta el halo del borde; el humo sigue con base blanca |
| Semitonos actual con Tramar | Pasa a puntos, pero el arte opaco también se trama según su parecido con la camiseta |

Medición con una imagen sintética (fracción de la zona con tinta; 1.00 es sólido):

| Ajustes | Sombra oscura opaca | Luz opaca | Humo con alfa 40% | Humo pintado sobre negro |
|---|---|---|---|---|
| Camiseta negra | 0.19 | 1.00 | 0.40 | 0.40 |
| Camiseta negra con alcance 1% | 1.00 | 1.00 | 0.40 | 1.00 |

Ningún ajuste actual deja sólido todo lo opaco y trama solo lo semitransparente sin quitar algún
color del arte. Esta ampliación agrega ese modo.

### 11.2 Color a eliminar: Ninguno

Valor nuevo `ninguno` en `KnockoutMode`, con el nombre **Ninguno (solo transparencias)** en el
panel. No se elimina ningún color: la cobertura sale del alfa visible (E2) y no del color.

Paso 2 a 4 de 3.1 en este modo, con `a` el alfa visible tras limpieza, Borrar y semitransparencia:

```
cov = min(1, a / alcance) ** gamma
```

- Lo opaco (`a = 1`) tiene `cov = 1`: siempre lleva tinta, con su color, sin importar cuál sea.
- Lo semitransparente pasa a puntos opacos cuya cobertura es su alfa. **Alcance** fija desde qué
  alfa el punto ya es sólido (100%: proporción directa) y **Peso** engorda o adelgaza los puntos,
  igual que hoy sobre la distancia al color.
- Con **Corte al 50%** el alfa ya es 0 o 1 y todo lo visible sale sólido.
- Los pasos 5 a 8b no cambian: descartar quita los restos casi invisibles, **Bordes limpios**
  vuelve sólido el antialias de los contornos (los n px junto a lo opaco) para que el borde no
  quede dentado, y punto y hueco mínimos garantizan que lo impreso se sostenga.
- **Color de los puntos**: el RGB original del píxel. En un PNG con alfa sin premultiplicar ese RGB
  ya es el color puro del humo, así que **Restaurar color de tinta** no se aplica (su control se
  deshabilita). Con **Tinta única**, todos los puntos toman `color_tinta` como hoy.
- **Brillo** y **Contraste** actúan sobre el color, no sobre el alfa: no se aplican y sus controles
  se deshabilitan.
- La limpieza (3.3) no cambia: quitar fondo sólido, borrar colores y encoger borde siguen
  disponibles y se aplican antes.
- El color de la camiseta de la vista (3.7, paso 4) y de la carta es el automático: negro o blanco
  según el marco (negro si el marco es transparente). La vista sigue siendo editable.

Aviso: si el modo está activo y la imagen no tiene ningún píxel visible con alfa entre 0 y 1, la
barra de estado lo dice al terminar la vista previa ("La imagen no tiene semitransparencias: todo
sale sólido"). Es el caso del humo pintado sobre un fondo negro opaco, que se trata con el preset
**Camiseta negra** (11.4).

### 11.3 Preset "Humo y transparencias"

Preset incluido nuevo: color a eliminar `ninguno`, semitransparencia `tramar` y el resto por
defecto (3.4). Queda después de **Fondo automático** en la lista. El preset inicial no cambia.

### 11.4 Humo sin transparencia real

Un humo pintado sobre fondo negro opaco no tiene alfa que leer. Convertir la claridad sobre negro
en alfa (*unmultiply*) volvería semitransparentes también las líneas negras y las sombras oscuras
del arte, que en ilustraciones con contorno negro son justamente lo que debe salir sólido. Por eso
no se incluye. Ese caso ya se resuelve con **Camiseta negra** (la tabla de 11.1 lo muestra en 0.40)
o recortando antes con Quitar fondo para obtener alfa real.

### 11.5 Carta de calibración

En modo `ninguno`, cada parche usa el color de tinta de referencia (8.3) con alfa `p`: la mitad
superior es la mezcla sólida `k + (tinta - k) * p` (cómo se vería el humo semitransparente sobre
la camiseta) y la inferior el semitono de ese color con alfa `p`. Así el peso se calibra sobre lo
que este modo trama.

### 11.6 Cambios en datos, caché e interfaz

| Lugar | Cambio |
|---|---|
| `KnockoutMode` | Valor `ninguno`. Presets guardados antes cargan igual |
| `knockout.py` | `alpha_coverage` y color automático para `ninguno` |
| `render.py` | E3 usa la cobertura por alfa en `ninguno`; la fuerza de restaurar es 0 en ese modo |
| `calibration.py` | Parches por alfa en `ninguno` (11.5) |
| `halftone_session.py` | `hay_semitransparencias`, calculado una vez por imagen |
| `halftone_presets.py` | Preset **Humo y transparencias** |
| Panel | Opción en Color a eliminar; restaurar, brillo y contraste deshabilitados en `ninguno`; aviso de 11.2 |

La caché no cambia de forma: `knockout` ya forma parte de la clave de E3.

### 11.7 Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| S43 | Opaco sólido | En `ninguno`, todo píxel visible con alfa 1 lleva tinta y conserva su RGB, sea del color que sea (negro y blanco incluidos) |
| S44 | Linealidad por alfa | Alcance 100%, peso 0, descartar 0 y punto y hueco mínimos 0: en zonas planas de 512x512 con alfa `a` de 0.1 a 0.9, la fracción de píxeles con tinta difiere de `a` en menos de 0.02 |
| S45 | Sin semitransparencia de salida | La exportación en `ninguno` solo contiene alfa 0 o 255 (S6) |
| S46 | Color de los puntos | Con color original, los puntos de un humo azul semitransparente tienen exactamente su RGB |
| S47 | Aviso | `hay_semitransparencias` es falso con alfa solo 0 o 1 y verdadero con algún alfa intermedio visible |
| S48 | Preset | **Humo y transparencias** existe, con `knockout = ninguno` y `semitransparencia = tramar` |
| S49 | Sin regresión | Los demás modos dan la salida idéntica a la de 0.13.0 (pruebas de regresión existentes) |

### 11.8 Excluido

- Extraer alfa de un fondo negro o blanco opaco (*unmultiply*), por 11.4.
- Detectar el modo automáticamente al abrir una imagen.
- Choke de la base blanca: es tarea del RIP, que conoce su propia base.

## 12. Ampliación: proteger el sujeto con IA

Estado: aprobada. Fecha: 2026-12-15.

### 12.1 Motivo

Muchas imágenes llegan aplanadas: el personaje y un resplandor, humo o fondo difuso en una sola
capa opaca. Sin alfa, **Humo y transparencias** (11) deja todo sólido, y los modos por color traman
también las zonas oscuras del personaje (pantalones, botas, contornos) porque se parecen a la
camiseta. El efecto buscado (personaje sólido, efectos en puntos) se logra hoy pintando a mano con
**Proteger** el contorno de cada personaje, lo que con dragones, pelo o manos lleva mucho tiempo.

Medición con una ilustración aplanada de 750x1118 px (personaje y dragón sobre un resplandor
difuso, fondo negro), preset **Fondo automático**, 10 in:

| Ajustes | Fondo negro | Resplandor | Personajes |
|---|---|---|---|
| Fondo automático | Se elimina | Puntos | Pantalón, botas y partes del dragón tramados |
| Fondo automático con la máscara de BiRefNet como Proteger | Se elimina | Puntos | Sólidos |

El segmentador de Quitar fondo ya separa al sujeto del fondo y de los efectos difusos: basta con
usar su máscara como marcas Proteger.

### 12.2 Botón "Proteger sujeto con IA"

En el grupo **Borradores**, un botón **Proteger sujeto con IA** y una casilla **Margen** en mm.

1. Al pulsarlo se segmenta la imagen original (resolución del documento) con BiRefNet general, el
   modelo de mayor calidad de la app (spec 3.2), sin matting ni limpieza de color: solo hace falta
   la máscara. Corre en segundo plano con el mismo motor compartido de Quitar fondo (GPU si
   conviene, respaldo a CPU) y la barra de estado indica que está trabajando; el botón queda
   deshabilitado mientras tanto.
2. La máscara se lleva a la resolución de impresión (interpolación lineal) y se umbraliza al 50%.
3. **Margen** la encoge (negativo) o la expande (positivo) con una erosión o dilatación circular de
   `|margen| mm` a 300 DPI. Rango de -5 a 5 mm, paso 0.1, por defecto 0. Encoger sirve para que el
   resplandor pegado al cuerpo también salga en puntos.
4. **Suma** a las marcas existentes: donde la máscara vale 1 y la marca no es Borrar, la marca pasa
   a Proteger. Las marcas Borrar se respetan (Borrar gana) y las Proteger previas se conservan.
5. Es un paso del historial de borradores: Ctrl+Z lo deshace entero y los pinceles (P, E, Q)
   corrigen el resultado como cualquier trazo. **Limpiar borradores** también lo quita.

La máscara de la IA se guarda en la sesión mientras la imagen no cambie: volver a pulsar el botón
con otro margen no repite la inferencia. Para probar otro margen se deshace y se pulsa de nuevo.
Cambiar la imagen del espacio de trabajo (10.5) descarta la máscara guardada; las marcas ya
pintadas siguen las reglas de 10.5.

No forma parte de los ajustes ni de los presets: como los demás borradores, es propio de cada
imagen.

Avisos en la barra de estado: al terminar, el modelo y dispositivo usados y la fracción de la
imagen protegida; si la máscara queda vacía tras el margen, "La IA no encontró un sujeto"; si el
motor falla, el error, sin cambiar las marcas. Si la imagen cambia mientras la IA trabaja, el
resultado se descarta.

### 12.3 Cambios en datos, caché e interfaz

| Lugar | Cambio |
|---|---|
| `core/halftone/subject.py` | `subject_marks(alfa_ia, forma, margen_px)`: llevar a impresión, umbralizar y aplicar el margen |
| `halftone_session.py` | `sujeto_ia` guardado por imagen y `proteger_sujeto(mascara)` como un paso del historial |
| `HalftoneTool` | Recibe el motor compartido (`RemoverCache`) como Editar; botón, margen, tarea en segundo plano y avisos |

La caché de etapas no cambia: las marcas ya forman parte de la clave de E2 y E3.

### 12.4 Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| S50 | Máscara a impresión | Una máscara de la IA a resolución del documento produce marcas a la resolución de impresión; con margen 0, un píxel queda protegido si y solo si la máscara interpolada es >= 0.5 |
| S51 | Margen | Con un disco de radio r mm, margen -m y +m dan discos de radio r - m y r + m (error <= 1 px) |
| S52 | Suma | Las marcas Borrar previas se conservan y las Proteger previas fuera de la máscara siguen |
| S53 | Historial | `proteger_sujeto` es un solo paso: deshacer deja las marcas idénticas a las anteriores |
| S54 | Sin reinferencia | Un segundo uso sobre la misma imagen no llama al motor; cambiar la imagen lo descarta |
| S55 | Interfaz | Con un motor falso, el botón protege al sujeto, el resultado sale sólido en el sujeto y en puntos fuera, y un fallo del motor deja las marcas iguales y muestra el error |

### 12.5 Excluido

- Proteger automáticamente al abrir la imagen o como ajuste de preset (se eligió el botón).
- Elegir el modelo: siempre BiRefNet general.
- Detectar varios sujetos por separado o elegir cuál proteger.

## 13. Siguiente paso

Con la spec aprobada, convertirla en un plan de implementación (`docs/plans/`) con la skill
`plan`. Las ampliaciones de las secciones 7 (implementada en 0.7.0), 8 (implementada en 0.8.0),
9 (implementada en 0.9.0), 10, 11 y 12 se planifican aparte.
