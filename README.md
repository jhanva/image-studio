<div align="center">

# Image Studio

Suite de escritorio para Windows que prepara imágenes para catálogo, sublimación y DTF: quita
fondos con IA, convierte diseños a semitonos, vectoriza logos y recorta, corrige el color y
cambia el tamaño de impresión, una imagen a la vez.

**Tres herramientas, una sola app. Todo se procesa en tu equipo, sin servicios externos.**

[![Versión](https://img.shields.io/badge/versi%C3%B3n-0.17.0-0ea5e9?style=for-the-badge)](CHANGELOG.md)
[![Herramientas](https://img.shields.io/badge/herramientas-3-84cc16?style=for-the-badge)](#herramientas)
[![Python](https://img.shields.io/badge/python-3.14-8b5cf6?style=for-the-badge)](#desde-el-c%C3%B3digo-fuente)
[![Windows](https://img.shields.io/badge/windows-10%20%7C%2011-f97316?style=for-the-badge)](#requisitos)

[Inicio rápido](#inicio-rápido) • [Herramientas](#herramientas) • [Instalación](#instalación) • [Uso](#uso) • [Modelos](#modelos) • [Contribuir](#contribuir)

</div>

## Inicio rápido

Con el instalador:

1. Ejecutar `ImageStudio-Setup-X.Y.Z.exe`. Instala para el usuario actual, sin permisos de
   administrador.
2. Abrir **Image Studio** desde el menú Inicio.
3. Arrastrar una foto a la ventana: se abre en **Editar**. Elegir el modo **Quitar fondo**
   (Ctrl+R), pulsar **Quitar fondo** y luego **Aplicar** (Enter).

Desde el código fuente:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m image_studio
```

La primera vez que se quita un fondo se descarga el modelo de IA (entre 180 MB y 1 GB, según el
equipo) y se guarda para los siguientes usos. **Mejorar** hace lo mismo con el suyo (17 o 64 MB).

## Índice

- [Cómo funciona](#cómo-funciona)
- [Herramientas](#herramientas)
- [Instalación](#instalación)
  - [Requisitos](#requisitos)
  - [Instalador](#instalador)
  - [Desde el código fuente](#desde-el-código-fuente)
  - [Actualizar y desinstalar](#actualizar-y-desinstalar)
- [Uso](#uso)
  - [Editar](#editar)
  - [Semitonos](#semitonos)
  - [Vectorizar](#vectorizar)
  - [Línea de comandos](#línea-de-comandos)
- [Modelos](#modelos)
- [Rendimiento](#rendimiento)
- [Datos del usuario](#datos-del-usuario)
- [Estructura del repositorio](#estructura-del-repositorio)
- [Contribuir](#contribuir)
- [Solución de problemas](#solución-de-problemas)
- [Estado y hoja de ruta](#estado-y-hoja-de-ruta)
- [Principios](#principios)
- [Licencia](#licencia)

## Cómo funciona

La app es un solo proceso en Python con interfaz PySide6 (Qt). El código se reparte en capas con
fronteras estrictas:

| Capa | Qué hace | Dónde vive |
|---|---|---|
| **Núcleo** | Carga y guarda imágenes, operaciones de máscara, pinceles, historial, semitonos | `src/image_studio/core/` |
| **Motores** | Inferencia de IA con ONNX Runtime (CUDA con respaldo a CPU), matting, gestión de modelos | `src/image_studio/engines/` |
| **Pipeline** | Une núcleo y motores: quitar fondo, sesiones de edición, presets, recetas sin ventana | `src/image_studio/pipeline/` |
| **Herramientas** | Cada panel de la suite implementa la interfaz `Tool` | `src/image_studio/tools/` |
| **Interfaz** | Ventana, lienzo, diálogos y tareas en segundo plano | `src/image_studio/ui/`, `src/image_studio/workers/` |

- `core`, `engines` y `pipeline` no importan Qt; un test lo comprueba. Todo lo que procesa
  imágenes se puede probar sin abrir ventanas.
- Agregar una herramienta nueva no modifica las demás: se implementa `Tool` y se registra en
  `ui/app.py`.
- Al arrancar, la app detecta el equipo y elige modelo y dispositivo: GPU NVIDIA con 8 GB o más
  usa BiRefNet en GPU; el resto, BiRefNet liviano en CPU. Si la GPU falla, sigue en CPU y lo
  avisa en la barra de estado.

## Herramientas

| Herramienta | Para qué | Qué incluye | Estado |
|---|---|---|---|
| **Semitonos** | Diseños para DTF y sublimación sobre camisetas | Knockout del color de la camiseta, degradado con diez patrones de trama (uno estocástico), punto y hueco mínimos en mm, carta de calibración, vista a distancia, ajuste de tono, tinta única, desgaste, limpieza de fondo, borradores, presets, ajuste en vivo sobre la imagen (trama, tono, lupa, comparador, sonda) y PNG con alfa binario a 300 DPI | Publicada (0.5.0); tono y tinta única en 0.7.0; impresión DTF en 0.8.0; interacción en pantalla en 0.9.0; flujo rápido en 0.10.0 |
| **Vectorizar** | Logos y arte plano pixelados o en JPG que hay que imprimir grandes | Limpieza de artefactos, quitar fondo, paleta editable (reemplazar y fusionar), trazado propio con esquinas y curvas Bézier, SVG y PNG a 300 DPI con alfa binario | Publicada (0.8.0) |
| **Editar** | Preparar la imagen: recortar, corregir el color, llevarla a la medida y quitar el fondo | Recortar (proporciones, medida de impresión, girar, enderezar), tono y saturación por gamas (con ajuste sobre la imagen y colorear), tamaño de imagen (unidades, resolución, remuestreo y medidas rápidas), **quitar fondo** (segmentación con IA, matting de bordes, limpieza de color, pinceles Conservar, Borrar y Refinar borde, presets), historial, comparador, exportación PNG, JPG o WebP con opción para DTF | Publicada (0.9.0); quitar fondo publicado en 0.3.0 como herramienta propia y como modo de Editar en 0.11.0 |

## Instalación

### Requisitos

| Recurso | Mínimo | Recomendado |
|---|---|---|
| Sistema | Windows 10 u 11 de 64 bits | Windows 11 |
| Memoria | 8 GB de RAM | 16 GB |
| Disco | 4 GB libres (2.3 GB la app y hasta 1.3 GB los modelos) | SSD |
| GPU | No necesaria | NVIDIA con 8 GB de VRAM |

Las GPU AMD e Intel no se aprovechan: la app usa la CPU en esos equipos.

### Instalador

`ImageStudio-Setup-X.Y.Z.exe` instala en `%LOCALAPPDATA%\Programs\Image Studio`, crea accesos
directos y un desinstalador, y prepara el motor de recorte durante la instalación (hasta un
minuto). El ejecutable no está firmado, así que Windows SmartScreen puede pedir confirmación
(ver [Solución de problemas](#solución-de-problemas)).

Construir el instalador (requiere [Inno Setup 6](https://jrsoftware.org/isinfo.php)):

```powershell
.\scripts\build.ps1
```

Solo el ejecutable, sin instalador, en `dist\ImageStudio\`:

```powershell
.\scripts\build.ps1 -SinInstalador
```

### Desde el código fuente

Todo Python y pip se ejecutan desde el `.venv` de la raíz del repo (Python 3.14):

```powershell
py -3.14 -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

```powershell
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
```

```powershell
.\.venv\Scripts\python.exe -X utf8 -m image_studio
```

`requirements.txt` tiene las dependencias de la app; `requirements-dev.txt` agrega las de
pruebas y exportación de modelos.

### Actualizar y desinstalar

- **Actualizar**: ejecutar el instalador de la versión nueva encima de la anterior. Reemplaza los
  archivos internos y conserva presets y modelos.
- **Desinstalar**: Configuración de Windows > Aplicaciones > Image Studio. Los presets
  (`%APPDATA%\ImageStudio`) y los modelos (`%LOCALAPPDATA%\ImageStudio\models`) quedan en el
  equipo; se pueden borrar a mano.

## Uso

```powershell
.\.venv\Scripts\python.exe -X utf8 -m image_studio D:\fotos\termo.jpg
```

Abrir la app con una ruta carga esa imagen; sin ruta, se ve la pantalla de inicio con Abrir,
Pegar y los archivos recientes con miniatura.

Todo es un solo espacio de trabajo sobre una imagen. La barra superior tiene Abrir (Ctrl+O, con
el menú de recientes), Pegar (Ctrl+V), Exportar (Ctrl+Shift+S), Deshacer y Rehacer, y los modos
en dos bloques: **Recortar**, **Tono**, **Tamaño**, **Fondo** y **Mejorar** editan la imagen; **Semitonos** y
**Vectorizar** son salidas que se recalculan desde la imagen editada con sus propios ajustes.
El historial de la derecha se ve en todos los modos, y un clic en un paso vuelve a él desde
cualquiera. Las marcas de borradores de Semitonos siguen al objeto si después se recorta, se
cambia el tamaño o se deshace. Exportar entrega el resultado del modo activo. Sobre la imagen va
la barra del modo, con íconos; el consejo de cada uno dice su nombre y su atajo.

### Editar

Los pasos previos de siempre: recortar, corregir el color, llevar la imagen a la medida de
impresión y quitar el fondo. Se abre con Abrir (Ctrl+O), arrastrando o pegando (Ctrl+V) una
imagen. Cada modo muestra sus controles en el panel lateral y la vista previa en el lienzo;
**Aplicar** (Enter) lo convierte en un paso del **Historial** y **Cancelar** (Esc) lo descarta.
Cambiar de modo con un ajuste sin aplicar pregunta qué hacer con él.

| Modo | Atajo | Qué hace |
|---|---|---|
| **Recortar** | C | Marco con manijas: dentro se mueve, fuera gira la imagen (-45 a 45 grados); Shift mantiene la proporción y Alt escala desde el centro. Proporciones (Libre, Original, 1:1, 4:5, 3:2, 16:9, personalizada), medida de impresión con resolución (por ejemplo, 10 x 15 cm a 300 DPI), **Enderezar** trazando una línea, y posición y tamaño en píxeles |
| **Tono y saturación** | Ctrl+U | Tono, saturación y luminosidad para toda la imagen o por gama (rojos, amarillos, verdes, cianes, azules, magentas), con la barra de matices para mover o ampliar el rango y cuentagotas para tomar, agregar y quitar matices. **Ajustar sobre la imagen**: se presiona sobre un color y se arrastra en horizontal para cambiar su saturación (con Ctrl, el tono). **Colorear** pasa toda la imagen a un solo tono |
| **Tamaño de imagen** | Ctrl+Alt+I | Ancho y alto en píxeles, porcentaje, centímetros o pulgadas, con la cadena de proporciones; resolución en píxeles por pulgada o por centímetro; **Remuestrear** (sin él solo cambia la resolución, no los píxeles); método (automático, Lanczos, bicúbico, bilineal, vecino más cercano) y medidas rápidas a 300 DPI, más las que guarde el usuario |
| **Quitar fondo** | Ctrl+R | Quita el fondo con IA según el preset y se corrige con pinceles; ver abajo |
| **Mejorar imagen** | Ctrl+M | Reconstruye con IA una imagen pequeña o borrosa (dibujo o foto; intensidad suave, media o fuerte; tamaño original, x2, x4 o medida propia), con progreso, cancelación y antes y después. **Previsualizar** y luego **Aplicar** |

La barra de estado muestra el tamaño en píxeles, el de impresión y los megapíxeles. **Exportar**
(Ctrl+Shift+S) guarda PNG, JPG o WebP con la resolución del documento, con fondo transparente,
blanco o de color, recorte al contenido y **Preparar para DTF**.

#### Quitar fondo

En el modo **Quitar fondo** (Ctrl+R) se elige el preset y se pulsa **Quitar fondo** (Ctrl+R otra
vez dentro del modo); la primera vez carga el modelo. Los pinceles corrigen el resultado sobre la
máscara a resolución completa. Mientras el modo tiene cambios, Ctrl+Z deshace trazo por trazo;
**Aplicar** (Enter) deja el resultado como un paso del historial y **Cancelar** (Esc) lo descarta.
Volver al modo sobre una imagen a la que ya se le quitó el fondo permite seguir retocándola sin
volver a quitarlo. Si el preset tiene limpieza de color, se aplica al pulsar Aplicar.

| Preset | Para qué |
|---|---|
| **producto** | Termos, pocillos y objetos con borde nítido; sin matting para que brillos y vidrio no queden semitransparentes, con limpieza de color |
| **persona** | Personas y mascotas: pelo, pelaje y bordes semitransparentes; con matting y limpieza de color |

| Atajo | Acción | Atajo | Acción |
|---|---|---|---|
| Ctrl+R | Modo Quitar fondo; dentro del modo, quitar fondo | V | Mover |
| Enter / Esc | Aplicar / cancelar | A | Pincel Conservar |
| Ctrl+Z / Ctrl+Y | Deshacer / rehacer | E | Pincel Borrar |
| Ctrl+Shift+S | Exportar | R | Pincel Refinar borde |
| Ctrl+0 / Ctrl+1 | Ajustar / 100% | B | Ver original |
| H | Revisar halo | F | Revisar líneas finas |

Rueda del ratón: zoom. Botón central: desplazar.

**Preparar para DTF.** En **Exportar**, con PNG o WebP y fondo transparente, la
casilla **Preparar para DTF (sin semitransparencias)** evita el halo blanco: el film imprime la
base blanca también bajo los bordes semitransparentes del pelo o del matting. La exportación
deja el alfa en 0 o 255 con el **Umbral** elegido, contrae el borde (**Contraer borde**, 1 px por
defecto) para que el blanco no asome, y quita las motas sueltas menores que **Quitar motas**
(0.25 mm). El lienzo sigue mostrando el borde suave para retocar, y la barra de estado informa
cuántos píxeles semitransparentes se binarizaron. Con pelo fino, contraer 1 px borra los mechones
de un píxel: bajar el umbral (por ejemplo, 30%) y contraer 0 conserva más pelo a cambio de algo
de borde claro.

**Revisiones para DTF.** Antes de imprimir conviene revisar lo que el film no perdona:

- **Baja resolución.** Si la imagen queda con menos de 150 DPI reales al tamaño de impresión
  (los píxeles divididos por las pulgadas), Exportar lo avisa: en Editar dentro del diálogo y en
  Semitonos y Vectorizar con una pregunta antes de guardar. Ampliar la imagen después no agrega
  detalle; la salida es reducir el tamaño de impresión o conseguir una imagen más grande.
- **Tablero dibujado.** Muchas imágenes de internet o de IA traen el tablero gris y blanco de
  "transparencia" pintado en la imagen: se imprimiría. Al abrir o pegar una así, la app pregunta
  si quitarlo; **Quitar tablero** queda en el historial y se deshace con Ctrl+Z. Los píxeles del
  borde que mezclan el arte con el tablero quedan opacos y claros: se ven con la revisión de halo
  y **Contraer borde**, al exportar, los quita.
- **Halo** (H, en la barra sobre la imagen). Muestra la imagen sobre fondo oscuro y resalta en
  ámbar los píxeles semitransparentes, los que dejan el halo blanco. En Fondo revisa la máscara
  que se está editando.
- **Líneas finas** (F, también en Vectorizar). Resalta en rojo los trazos y en cian los huecos más
  finos que el mínimo, 0.8 mm al empezar, a su tamaño de impresión: los trazos finos se rompen al
  despegar el film y los huecos angostos se llenan de polvo. La flecha del botón cambia el mínimo,
  que se recuerda. En Vectorizar revisa el resultado dibujado al ancho elegido.

Las revisiones solo cambian la vista: la imagen y el historial quedan igual.

### Semitonos

Prepara diseños para DTF o sublimación: elimina el color de la camiseta y convierte en puntos de
semitono los colores cercanos a él, para un tacto más suave y menos tinta. Para usar un recorte,
se quita el fondo en el modo Fondo y se pasa a **Semitonos**: trama la imagen editada.

La teoría del DTF, qué preset usar en cada caso, cómo proteger el texto y cómo verificar el PNG
están en la [guía de semitonos para DTF](docs/guia-semitonos-dtf.md), pensada también para
agentes que manejan la app con control del equipo.

Se abre un diseño, se ajusta con las barras del panel o directamente sobre la imagen, y se
exporta. La vista se recalcula en vivo mientras se arrastra: la zona visible de inmediato y la
imagen completa cuando se deja de mover.

**Abrir y exportar.** El preset inicial, **Fondo automático**, quita el fondo sólido alrededor
del arte y trama el resto contra negro o blanco, según el borde de la imagen. Con un arte sobre
fondo de un solo color, suele bastar con abrirlo y exportar. Si el fondo no es de un solo color
(una foto sin recortar), revisa la vista previa: conviene elegir el color a eliminar a mano o
usar otro preset.

Los grupos del panel se pliegan con un clic en su título. **Ajuste fino**, **Tono**,
**Desgaste** y **Borradores** empiezan plegados; un punto junto al título avisa si un grupo
plegado tiene algún ajuste distinto del preset. Plegar un grupo no desactiva sus ajustes.

| Grupo | Controles |
|---|---|
| **Color a eliminar** | Negro, blanco, automático, tomado del arte con el cuentagotas o ninguno (solo transparencias) |
| **Limpieza** | Quitar el fondo sólido, quitarlo también dentro del arte, colores a borrar, tolerancia y encoger borde |
| **Trama** | Frecuencia (LPI) con botones para 20, 25, 30, 35, 40 y 45, ángulo, ajuste a la rejilla (sin moiré) y patrón: redondo, diamante, elipse, cuadrado, línea, líneas onduladas, puntos ondulados, cruz, anillo o estocástico (puntos sueltos sin rejilla, del tamaño del punto mínimo) |
| **Degradado** | Alcance, peso del punto y modo de tinta |
| **Ajuste fino** | Descartar puntos pequeños, semitransparencias, bordes limpios, restaurar color de tinta y punto y hueco mínimos (mm) |
| **Tono** | Brillo y contraste antes de calcular los puntos; cambian dónde hay tinta, no su color |
| **Desgaste** | Textura vintage generada: cantidad, escala y semilla (Otra semilla cambia el patrón) |
| **Impresión** | Ancho en centímetros a 300 DPI, sin máximo (una imagen de más de 76,2 cm se abre a 76,2) |
| **Borradores** | Borrar (E), Proteger sin semitono (P) y Quitar marca (Q); `[` y `]` cambian el tamaño. **Proteger sujeto con IA** marca con Proteger a los personajes y objetos que detecta BiRefNet, con un margen en mm para encoger o expandir la zona; se suma a las marcas, se deshace con Ctrl+Z y se corrige con los pinceles |

**Modo de tinta.** Con **Color original**, cada punto conserva el color del arte. Con **Tinta
única**, el tamaño del punto sigue la luminancia de la imagen respecto a la camiseta y todos los
puntos salen de un mismo color, elegido o tomado del arte: sirve para fotos y para serigrafía o
DTF de un color. Los presets **Una tinta blanca** (camiseta negra) y **Una tinta negra**
(camiseta blanca) lo dejan listo.

**Humo, luces y transparencias.** El DTF imprime base blanca completa bajo cualquier píxel con
algo de opacidad, así que un humo, un resplandor o una sombra difusa semitransparente sale como
una neblina clara o un halo. El preset **Humo y transparencias** (color a eliminar **Ninguno**)
convierte solo lo semitransparente en puntos opacos, con su color, y deja sólido todo lo opaco:
contornos, texto y colores planos. **Alcance** y **Peso** ajustan cuánto humo queda. Necesita un
PNG con transparencia real; si el humo está pintado sobre un fondo negro opaco, la barra de estado
lo avisa y conviene usar **Camiseta negra** o quitar antes el fondo.

**Imágenes aplanadas con resplandor.** Cuando el personaje y su resplandor o humo vienen en una
sola capa opaca, **Proteger sujeto con IA** (grupo Borradores) deja sólidos a los personajes y
objetos y los efectos de alrededor salen en puntos con **Fondo automático** o el preset de la
camiseta. Un margen negativo encoge la zona protegida para que el resplandor pegado al cuerpo
también se trame.

**Punto y hueco mínimos.** El DTF no sujeta el polvo en puntos de menos de unos 0.25 mm y los
huecos muy pequeños se cierran al imprimir. La herramienta quita los puntos sueltos menores que
el punto mínimo y rellena los huecos menores que el hueco mínimo, sin tocar las zonas sólidas ni
lo protegido. Con 0 mm se desactiva.

**Calibrar el tono una vez.** Cada impresora, film y polvo expanden el punto distinto, así que el
semitono puede verse más claro u oscuro que el diseño. Para ajustarlo:

1. Con la camiseta, la tinta y la trama que vas a usar, exporta **Carta de calibración...**.
2. Imprímela y mírala a 1 o 1.5 m. Cada parche tiene arriba el color sólido y abajo su semitono,
   con una fila por valor de peso.
3. Elige la fila cuyo semitono se parece más al sólido en los tonos medios y usa ese **Peso del
   punto**. Guárdalo en un preset.

**Vista a distancia** (D) muestra en pantalla cómo se percibe la prenda a esa distancia; no cambia
lo que se exporta.

**Ajustar sobre la imagen.** Además de las barras, varios controles se manejan con el ratón
sobre el diseño. Esc durante el gesto deja todo como estaba al empezarlo; espacio más arrastre
desplaza la vista con cualquier modo.

| Modo o ayuda | Tecla | Uso |
|---|---|---|
| **Trama** | G | Presionar sobre la imagen muestra un círculo con una manija: girarla cambia el ángulo y alejarla del centro sube el LPI. Shift ajusta a pasos de 7.5 grados y LPI enteros. El rótulo muestra también el valor efectivo con ajuste a la rejilla; doble clic vuelve a la trama del preset |
| **Tono** | A | Arrastrar en horizontal cambia el alcance y en vertical el peso (hacia arriba, más tinta). Con Alt, brillo y contraste; con Shift, ajuste fino |
| **Lupa** | L | Con la imagen reducida, muestra junto al cursor los puntos reales al 100% |
| **Comparar** | K | Una línea que se arrastra: a la izquierda el original, a la derecha el resultado |
| **Sonda** | siempre | Bajo el lienzo: posición, color, cobertura y si el píxel lleva tinta |
| **Tolerancia** | cuentagotas | En **Agregar color a borrar**, presionar sobre un color y arrastrar fija la tolerancia y resalta lo que se borrará; un clic toma el color como siempre |

Con zoom, la vista acompaña al arrastre a unos 35 cuadros por segundo. Con la imagen entera
visible se actualiza cada 0.8 s aproximadamente; la lupa muestra los puntos en vivo a ese zoom.

T alterna la vista sobre la camiseta o sobre transparencia; B muestra el original; Ctrl+Shift+S
exporta un PNG RGBA con alfa binario (solo 0 o 255), como exige el film DTF.

### Vectorizar

Convierte un logo o arte plano (de 2 a 16 colores) en un vector: se imprime nítido a cualquier
tamaño. No es para fotos: una foto se posteriza y la herramienta lo avisa.

Se abre la imagen, se ajusta mirando la vista (se recalcula en segundo plano y se muestra
ampliada para ver la suavidad de las curvas) y se exporta.

| Grupo | Controles |
|---|---|
| **Limpieza** | Quitar artefactos de compresión, quitar el fondo sólido, quitarlo también dentro del arte (el interior de letras como O, A o D) y tolerancia |
| **Colores** | Cantidad; la paleta muestra cada color y su porcentaje. **Reemplazar...** cambia un color, **Fusionar con...** une dos y **Restablecer** vuelve a la paleta detectada |
| **Trazado** | Suavizado, quitar manchas, esquinas (más alto marca más vértices) y precisión de las curvas |
| **Impresión** | Ancho en centímetros para el PNG a 300 DPI, sin máximo |

Pedir más colores de los que tiene el logo no ensucia el resultado: los píxeles de borde
(mezclas entre colores vecinos o con el fondo) se reparten entre los colores reales. Con texto
muy pequeño conviene bajar Suavizado y Quitar manchas.

**Exportar** (Ctrl+Shift+S) en Vectorizar guarda un SVG o un PNG, según el tipo elegido en el
diálogo. El SVG lleva el tamaño físico en pulgadas, para corte, bordado u otros programas; el PNG
se dibuja al ancho elegido a 300 DPI con alfa binario, listo para DTF.

El trazado es propio (OpenCV y numpy), sin dependencias nuevas: se evaluó VTracer y se descartó
porque su versión estable fallaba con Python 3.14 (detalle en `docs/spec-vectorizar.md`).

### Línea de comandos

`image-studio-cli.exe` en la instalación, o `python -m image_studio` desde el código. Trae comandos de
mantenimiento y otros para que un agente procese una imagen, siempre una a la vez.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m image_studio diagnostico
```

| Comando | Qué hace |
|---|---|
| `diagnostico` | Muestra el equipo detectado, la elección automática y prueba el motor |
| `preparar` | Compila el motor de matting (lo usa el instalador) |
| `opciones` | Lista los pasos, ajustes, rangos y presets que admite una receta |
| `inspeccionar IMAGEN` | Describe una imagen: medidas, transparencia, color del borde y avisos |
| `procesar RECETA --trabajo CARPETA` | Aplica una receta y deja el resultado, vistas previas y un informe |
| `guardar CARPETA DESTINO` | Entrega el resultado ya revisado, sin reemplazar archivos salvo con `--reemplazar` |
| `carta DESTINO` | Exporta la carta de calibración de Semitonos |

Una receta es un JSON con la imagen, los pasos de Editar y una salida:

```json
{
  "entrada": "C:/disenos/arte.png",
  "pasos": [{"paso": "quitar_fondo", "preset": "persona"}],
  "salida": {"modo": "semitonos", "preset": "Camiseta negra", "ancho_cm": 30}
}
```

El resultado es idéntico, píxel a píxel, al de la ventana con los mismos ajustes. El formato completo
está en [docs/spec-agente.md](docs/spec-agente.md).

## Modelos

Los modelos no se versionan en el repo. `engines/model_manager.py` los descarga al primer uso,
verifica su SHA-256 y los guarda en `%LOCALAPPDATA%\ImageStudio\models`.

| Modelo | Uso | Tamaño | Licencia |
|---|---|---|---|
| BiRefNet general | Calidad, en GPU NVIDIA de 8 GB o más | 928 MB | MIT |
| BiRefNet liviano (Swin tiny) | Equipos sin GPU suficiente, en CPU | 214 MB | MIT |
| ISNet general-use | Modo rápido para previews y equipos lentos | 170 MB | Apache-2.0 |
| RealESRGAN x4plus anime 6B | Mejorar, tipo dibujo | 17 MB | BSD-3-Clause |
| RealESRGAN x4plus | Mejorar, tipo foto | 64 MB | BSD-3-Clause |
| Matting clásico (pymatting) | Bordes de pelo y semitransparencias | Sin descarga | MIT |

ViTMatte se evaluó y no se adopta: sus pesos públicos se entrenaron con un dataset de uso no
comercial. Semitonos y Vectorizar no usan IA.

## Rendimiento

Medido en el equipo de referencia (RTX 3050 de 8 GB, Core i5-10400, 16 GB de RAM):

| Operación | Tiempo |
|---|---|
| Quitar fondo, BiRefNet en GPU | unos 5 s por foto |
| Quitar fondo, BiRefNet liviano en CPU | unos 13 a 15 s por foto |
| Semitonos, diseño de 3600x4800, cambio de control hasta la imagen completa | 0.9 a 1.3 s |
| Semitonos, zona visible al 100% | 0.19 s |
| Editar, foto de 24 MP: vista previa de tono y saturación | 0.05 a 0.08 s |
| Editar, foto de 24 MP: aplicar tono y saturación, recorte con giro o tamaño | 0.5, 0.7 y menos de 0.5 s |

`scripts/benchmark.py` mide el quitafondos, `scripts/bench_halftone.py` las etapas del semitono y
`scripts/bench_editar.py` los modos de Editar.
En equipos con menos núcleos los tiempos de CPU suben.

## Datos del usuario

| Qué | Dónde |
|---|---|
| Presets de Quitar fondo | `%APPDATA%\ImageStudio\presets.json` |
| Presets de Semitonos | `%APPDATA%\ImageStudio\halftone_presets.json` |
| Medidas guardadas de Editar | `%APPDATA%\ImageStudio\medidas.json` |
| Mínimo de la revisión de líneas finas | `%APPDATA%\ImageStudio\preferencias.json` |
| Modelos descargados | `%LOCALAPPDATA%\ImageStudio\models` |
| App instalada | `%LOCALAPPDATA%\Programs\Image Studio` |

## Estructura del repositorio

```
src/image_studio/
  core/                   Python puro: E/S de imagen, máscara, pinceles, historial, exportación
    halftone/             trama por umbral, knockout, limpieza y etapas del semitono
    vector/               cuantización, trazado por capas, curvas Bézier, SVG y render
    edit/                 recorte con giro, tono y saturación, tamaño de imagen
  engines/                ONNX Runtime, segmentadores, matting, modelos, detección del equipo
  pipeline/               quitar fondo, sesiones de semitonos, vectorizar y editar, presets, recetas sin ventana, caché de removedores
  tools/                  herramientas de la suite (interfaz Tool)
    halftone/             Semitonos
    vectorize/            Vectorizar
    edit/                 Editar, con el modo Quitar fondo
  ui/                     ventana, lienzo, diálogos y tema
  workers/                tareas en segundo plano
  cli.py                  línea de comandos: mantenimiento y agentes
tests/                    pruebas por capa
scripts/                  build.ps1, verificar.ps1, verificar_entorno.py, bench_estabilidad.py y otros bench_*.py
packaging/                PyInstaller (image_studio.spec), Inno Setup (instalador.iss), lanzador
docs/
  spec.md                 diseño del MVP de quitar fondos
  spec-semitonos.md       diseño de la herramienta Semitonos
  spec-editar.md          diseño de la herramienta Editar
  plans/                  planes de implementación por hito
  repo-workflow.md        gitflow, commits, PR y versiones
  rendimiento.md          mediciones de tiempos, bloqueo de la ventana y memoria
AGENTS.md                 reglas de trabajo para agentes
CHANGELOG.md              cambios por versión
```

## Contribuir

Las reglas completas están en [AGENTS.md](AGENTS.md) y el flujo en
[docs/repo-workflow.md](docs/repo-workflow.md). Resumen operativo:

### Agregar una herramienta

1. Escribir su spec en `docs/` y su plan en `docs/plans/`.
2. Poner la lógica sin Qt en `core/` o `pipeline/`, con pruebas.
3. Crear el panel en `tools/<herramienta>/` como subclase de `Tool` (`id`, `nombre`, icono y
   mensajes de estado) e implementar el contrato público documentado en `tools/base.py`.
4. Registrarla en `crear_herramientas` de `ui/app.py`.
5. Documentarla en este README y en `CHANGELOG.md`.

### Verificar antes de abrir PR

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest
```

`.\scripts\verificar.ps1` hace lo mismo de forma reproducible: primero comprueba que `.venv`
coincide con `requirements-dev.txt` (`scripts\verificar_entorno.py`: versiones fijadas, paquetes
de más, un `onnxruntime` de CPU que tapa al de GPU) y luego corre las pruebas. `-SinEntorno`
salta la comprobación; `-Benchmarks` además mide tiempos, bloqueo de la ventana y memoria del
flujo completo (`scripts\bench_estabilidad.py`, 2 y 12 MP por defecto, `-Mp 2,12,24,48` para
más) y guarda el resultado en la carpeta temporal del sistema. No instala ni publica nada.

Las pruebas usan imágenes sintéticas.

### Flujo git

Gitflow con `main` (publicado) y `develop` (integración). Ramas `feature/`, `fix/` o `docs/`
desde `develop`; PR con squash hacia `develop`; publicación con merge commit `develop` a `main` y
etiqueta `vX.Y.Z`. Commits en Conventional Commits, en español, sin atribución de asistentes. La
versión vive solo en `pyproject.toml`.

### Reglas del repositorio público

- Nunca versionar fotos de clientes, personas reales ni imágenes sin licencia libre.
- No mencionar nombres de clientes ni de negocios en código, documentación ni commits.
- Sin emojis en código, comentarios, commits ni textos de la interfaz.

## Solución de problemas

| Síntoma | Causa probable | Solución |
|---|---|---|
| Windows SmartScreen bloquea el instalador | El ejecutable no está firmado | "Más información" > "Ejecutar de todas formas" |
| La primera vez que se quita un fondo tarda mucho | Se está descargando el modelo | Esperar la descarga; la app no muestra el avance. Requiere internet solo esa vez |
| Hay GPU NVIDIA pero la app usa CPU | VRAM insuficiente o driver sin CUDA | `image-studio-cli.exe diagnostico` muestra el equipo detectado y el motivo |
| Quitar fondo es lento | Equipo sin GPU NVIDIA de 8 GB | Usar el modelo rápido (ISNet) |
| Semitonos muestra patrones raros con la imagen reducida | Moiré de pantalla al ajustar a la ventana | Revisar al 100% (Ctrl+1); la exportación es a resolución completa |
| El resultado de Semitonos no tiene tinta | El color a eliminar coincide con todo el arte | Revisar el color a eliminar; la exportación avisa antes de guardar |

## Estado y hoja de ruta

| Versión | Contenido |
|---|---|
| 0.3.0 | Quitar fondo, editor con pinceles, lotes, presets propios y exportación |
| 0.4.0 | Instalador único que se adapta al equipo, CLI `diagnostico` y `preparar` |
| 0.5.0 | Semitonos para DTF y sublimación |
| 0.6.0 | Se retiran los lotes: todas las herramientas trabajan una imagen a la vez |
| 0.7.0 | Semitonos: ajuste de tono y modo de tinta única |
| 0.8.0 | Impresión DTF en Semitonos, exportar para DTF desde Quitar fondo y herramienta Vectorizar |
| 0.9.0 | Herramienta Editar (recortar, tono y saturación, tamaño de imagen) e interacción en pantalla en Semitonos |
| 0.10.0 | Semitonos: preset de fondo automático, botones de frecuencia y grupos plegables |
| 0.11.0 | Quitar fondo pasa a ser un modo de Editar |
| 0.12.0 | Espacio de trabajo único con modos, pantalla de inicio y tema oscuro con íconos |
| 0.12.1 | Ícono propio de la app |
| 0.13.0 | Revisiones para DTF: baja resolución, tablero dibujado, halo y líneas finas |
| 0.14.0 | Semitonos: solo transparencias para humo, luces y sombras difusas |
| 0.15.0 | Semitonos: proteger el sujeto con IA en imágenes aplanadas |
| 0.15.1 | Semitonos: el aviso de sujeto protegido ya no se borra |
| 0.15.2 | El aviso de motor listo ya no tapa los avisos de las herramientas |
| 0.15.3 | La app ya no recompila el motor al abrirse después de instalar |
| 0.15.4 | Avisos antes de perder cambios y cuando exportar falla; colores CMYK correctos |
| 0.15.5 | Recorte estable en 1.6 s, primer recorte sin espera y registro de errores |
| 0.15.6 | Menos memoria con imágenes grandes; el modelo libera la GPU si no se usa |
| 0.15.7 | Sin techo de tamaño de imagen |
| 0.15.8 | Ancho de impresión y pincel en centímetros |
| 0.15.9 | Menos bloqueos y menos memoria con imágenes grandes |
| 0.15.10 | Editar sin congelarse, la GPU ya no se pierde al quitar un fondo y más formatos bien leídos |
| 0.16.0 | Comandos para que un agente prepare imágenes sin abrir la ventana |
| 0.17.0 | Mejorar imagen: superresolución para dibujos y fotos |

Pendiente:

- Probar el instalador en un Windows sin Python ni GPU NVIDIA.
- Instalador más liviano para equipos sin GPU NVIDIA (hoy incluye CUDA en todos los casos).
- Licencias y avisos de terceros antes de distribuir a otras personas.

Detalle por versión en [CHANGELOG.md](CHANGELOG.md).

## Principios

1. **Calidad del resultado primero**: por encima de la estética de la interfaz y del tiempo de
   desarrollo.
2. **Todo local**: ninguna imagen sale del equipo.
3. **Lo que se ve es lo que se exporta**: el lienzo trabaja a resolución completa.
4. **No inventar**: modelos, pesos, licencias y hashes se comprueban antes de usarlos.
5. **Medir antes de afirmar**: tiempos y calidad con scripts, no a ojo.
6. **Una imagen a la vez**: cada herramienta abre, ajusta y exporta una sola imagen; no hay
   procesamiento por lotes.

## Licencia

Uso personal.

Los íconos de la interfaz son de [Tabler Icons](https://tabler.io/icons) 3.58.0, con licencia
MIT; el texto de la licencia va en `src/image_studio/ui/iconos/LICENSE`.
