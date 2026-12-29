# Cambios

## 0.17.0 - 2026-12-29

### Mejorar imagen

- Nuevo modo **Mejorar** en Editar (Ctrl+M): reconstruye con IA una imagen pequeña, borrosa o con
  ruido de compresión, de tipo dibujo o foto.
- Intensidad suave, media o fuerte, y tamaño de salida original, x2, x4 o con ancho o alto propios.
- Muestra el progreso, se puede cancelar y tiene antes y después. Al aplicar queda como un paso del
  historial.
- Desde la línea de comandos es el paso `mejorar` de la receta de `procesar`
  (`docs/spec-agente.md`).

El modelo (17 MB para dibujo, 64 MB para foto) se descarga al primer uso, se verifica con tamaño y
SHA-256 y después se usa sin red.

Modelos: se agregan, con autorización, `dibujo.onnx` (RealESRGAN x4plus anime 6B) y `foto.onnx`
(RealESRGAN x4plus), convertidos a ONNX desde las releases oficiales de `xinntao/Real-ESRGAN` y
publicados en `huggingface.co/jarbey92/image-studio-models`, revisión `c0b6b525`. Licencia
BSD-3-Clause del repositorio de origen; la release no trae licencia propia de los pesos y las
condiciones de los datos de entrenamiento no se han verificado. Procedencia y hashes en
`docs/modelos-mejora.md`.

## 0.16.0 - 2026-12-22

### Un agente puede preparar la imagen

- `image-studio-cli.exe` puede inspeccionar una imagen, quitar el fondo, editarla, prepararla en
  Semitonos o vectorizarla y exportarla sin abrir la ventana. El resultado es idéntico, píxel a píxel,
  al de la ventana con los mismos ajustes.
- Cada trabajo deja vistas previas sobre el color de la prenda y un informe con medidas, DPI,
  transparencia y avisos, para revisarlo antes de guardar.
- Guardar entrega el archivo tal como se revisó. Nunca toca la imagen original ni reemplaza otro
  archivo si no se le pide.
- El informe dice qué parte de la imagen ocupa el diseño, para que mida los centímetros pedidos sin
  contar el margen vacío.
- La carta de calibración de Semitonos también se puede exportar por comando.

La ventana funciona igual que antes. El formato de las recetas está en `docs/spec-agente.md`.

Modelos: ninguno.

## 0.15.10 - 2026-12-22

### Quitar fondo y Semitonos

- Quitar un fondo mientras el modelo todavía se está cargando ya no agota la memoria de la GPU. Antes
  la app podía seguir en CPU, mucho más lenta, hasta cerrarla.
- En Semitonos, la vista a distancia y la sonda siguen funcionando después de exportar.

### Editar sin congelarse

- Con imágenes de 4 MP o más, aplicar un recorte, tono y saturación o tamaño trabaja en segundo
  plano. Si se cambia de modo con un ajuste pendiente, el cambio espera a que se aplique, y si algo
  falla no se pierde el ajuste.
- Con una imagen de 24 MP, deshacer y rehacer tardan menos de la mitad y entrar en Quitar fondo, la
  quinta parte.

### Formatos y límites

- Los PNG que marcan un color como transparente, sin canal alfa, conservan la transparencia.
- Los TIFF grises de punto flotante ya no se abren en negro.
- Se pueden girar imágenes de más de 32.767 px por lado.
- Un archivo dañado muestra un mensaje claro y ya no impide ver las demás miniaturas recientes.
- Al exportar a WebP o JPG una imagen que supera el límite del formato, se avisa y se sugiere PNG.

Modelos: ninguno.

## 0.15.9 - 2026-12-16

### Menos bloqueos y menos memoria

- Con imágenes de 4 MP o más, abrir, preparar Semitonos y Vectorizar, cambiar el ancho de
  impresión, exportar y revisar halo y líneas finas trabajan en segundo plano. Con una imagen de
  48 MP la ventana deja de congelarse durante segundos: cada paso la bloquea como mucho unas
  décimas de segundo.
- Mientras una herramienta trabaja, la barra de estado dice qué hace. Esc cancela una
  exportación (el archivo anterior queda intacto) o un cambio de ancho; el aviso solo menciona Esc
  cuando la tarea se puede cancelar.
- Con una imagen de 48 MP la app usa unos 750 MB menos de RAM en el pico y libera el documento
  anterior al abrir otra imagen.
- Antes de abrir una imagen o agrandar el ancho de impresión se comprueba si cabe en la memoria y,
  si no, se avisa sin intentarlo.
- Semitonos responde más rápido al pintar y al mover controles con imágenes grandes.

### Exportación más segura

- Toda exportación se escribe aparte y reemplaza al destino solo al terminar: un fallo nunca deja
  un archivo a medias ni borra el anterior.
- Al exportar, la barra de estado dice el tamaño real del archivo: píxeles y, si el formato lo
  guarda, centímetros y DPI.
- El perfil de color de la imagen viaja también a los PNG de Semitonos y Vectorizar.
- El aviso antes de perder cambios nombra también las marcas de Semitonos y la paleta editada de
  Vectorizar sin exportar.

Modelos: ninguno.

## 0.15.8 - 2026-12-15

### Centímetros

- Semitonos muestra el ancho de impresión y el tamaño del pincel en centímetros en lugar de
  pulgadas. Las teclas `[` y `]` cambian el pincel de 0,1 en 0,1 cm.
- Vectorizar muestra el ancho de impresión en centímetros (25 cm por defecto).
- Los archivos exportados no cambian: siguen a 300 DPI.

Modelos: ninguno.

## 0.15.7 - 2026-12-15

### Sin techo de tamaño

- Se abren imágenes de cualquier tamaño. Antes se rechazaban las de más de 178 MP, como un diseño
  DTF de 12500x15625 px. Si al equipo no le alcanza la memoria, la app lo avisa.
- Editar > Tamaño ya no limita a 60 MP.
- Semitonos ya no limita el ancho de impresión a 30 pulgadas (76 cm). Una imagen más ancha se
  abre a 30 pulgadas, pero se puede agrandar.
- Vectorizar ya no reduce en silencio el PNG de impresión a 60 MP.

Modelos: ninguno.

## 0.15.6 - 2026-12-15

### Menos memoria

- Con una foto de 48 MP, la app usa unos 600 MB menos de RAM tras quitar el fondo y aplicar.
- Cada recorte y cada exportación dejaban la imagen retenida en memoria hasta cerrar la app; ya
  no.
- El historial guarda la transparencia de los pasos anteriores en la mitad de espacio, sin cambio
  visible en el PNG.
- Tras 10 minutos sin quitar fondos, el modelo se descarga y libera la tarjeta de video. Entrar en
  Quitar fondo lo vuelve a cargar en segundo plano (unos 13 s).
- Aplicar Quitar fondo en una foto grande ya no congela la ventana.

Modelos: ninguno.

## 0.15.5 - 2026-12-15

### Recorte más rápido y estable

- Cada recorte con BiRefNet en GPU tarda unos 1,6 s de forma estable. Antes pasaba a 11-18 s en
  cuanto otras apps usaban unos 600 MB de la tarjeta de video (navegador, fondo animado), porque
  la memoria de la GPU se desbordaba. La máscara es idéntica.
- El modelo se carga en segundo plano al abrir la app: el primer recorte ya no espera unos 15 s.
- La barra de estado da el tiempo real del recorte.
- Exportar desde Editar ya no congela la ventana (un WebP de 48 MP tardaba unos 13 s).
- Cerrar la app mientras carga el modelo cierra la ventana al instante.

### Robustez

- Un error que también ocurre sin GPU se muestra, en vez de pasar la sesión entera a CPU.
- Un modelo descargado se verifica una vez; si está dañado, se descarga de nuevo. La primera vez
  tras actualizar, esa verificación tarda unos segundos en segundo plano.
- Los errores no previstos quedan en `%APPDATA%\ImageStudio\errores.log` y la barra de estado
  lo avisa.

Modelos: ninguno (mismos archivos; cambian solo las opciones de la sesión de CUDA).

## 0.15.4 - 2026-12-15

### Menos riesgo de perder trabajo

- Abrir otra imagen, pegar o cerrar la ventana con cambios sin exportar pide confirmar. Antes los
  cambios se descartaban sin aviso.
- Si exportar falla (archivo de solo lectura, abierto en otro programa o disco lleno), la barra de
  estado lo dice. Antes el error se perdía y parecía exportado. Aplica a Editar, Semitonos
  (incluida la carta de calibración) y Vectorizar.
- Una imagen de más de 178 MP muestra un mensaje. Antes la app no hacía nada.
- Un JPG CMYK con perfil de color se convierte a sRGB con ese perfil. Antes los colores se
  convertían sin él y el archivo exportado llevaba el perfil CMYK pegado a píxeles RGB.

Modelos: ninguno.

## 0.15.3 - 2026-12-15

### Arranque más rápido tras instalar

- La primera vez que se abría la app después de instalarla, un núcleo de la CPU quedaba unos
  45 s al 100% preparando el motor de recorte, aunque el instalador ya lo había preparado. La
  caché del motor (numba) quedaba atada al ejecutable de consola. Ahora cada ejecutable tiene su
  propia caché y el instalador prepara la de la app. Medido en una RTX 3050: de 43 s a 3,5 s de
  CPU en el primer arranque.
- Usar `diagnostico` o `preparar` desde la consola ya no hace que la app vuelva a compilar el
  motor.

Modelos: ninguno.

## 0.15.2 - 2026-12-15

### Barra de estado: motor listo

- El aviso "Motor listo", que llega hasta un minuto después de abrir la app, solo reemplaza al
  mensaje "Preparando el motor". Si una herramienta ya mostró un aviso propio (por ejemplo, el de
  **Proteger sujeto con IA**), ese aviso queda. Los errores al preparar el motor se siguen
  mostrando siempre.

Modelos: ninguno.

## 0.15.1 - 2026-12-15

### Semitonos: aviso de sujeto protegido

Spec: [docs/spec-semitonos.md](docs/spec-semitonos.md), sección 12.2.

- El aviso "Sujeto protegido" de **Proteger sujeto con IA** se mantiene en la barra de estado
  hasta el siguiente cambio. Con la imagen entera a la vista, un segundo cálculo de la vista
  previa lo reemplazaba casi de inmediato.

Modelos: ninguno.

## 0.15.0 - 2026-12-15

En imágenes aplanadas, los personajes salen sólidos y el resplandor o el humo de alrededor en
puntos, con un clic.

### Semitonos: proteger el sujeto con IA

Spec: [docs/spec-semitonos.md](docs/spec-semitonos.md), sección 12.

- Botón **Proteger sujeto con IA** en Borradores: detecta personajes y objetos con BiRefNet
  general (el motor de Quitar fondo, en GPU si conviene) y los marca con Proteger.
- **Margen** en mm (-5 a 5) para encoger o expandir la zona protegida.
- Se suma a las marcas existentes (Borrar gana), se deshace con Ctrl+Z en un solo paso y se
  corrige con los pinceles. La detección se guarda por imagen: probar otro margen no la repite.

Modelos: ninguno nuevo; usa BiRefNet general, ya incluido.

## 0.14.0 - 2026-12-15

El humo, los resplandores y las sombras difusas dejan de salir como neblina o halo en DTF.

### Semitonos: solo transparencias

Spec: [docs/spec-semitonos.md](docs/spec-semitonos.md), sección 11.

- **Color a eliminar: Ninguno (solo transparencias)**: la cobertura sale del alfa y no del color.
  Lo opaco sale sólido con su color y lo semitransparente pasa a puntos opacos en proporción a
  su opacidad; **Alcance** y **Peso** ajustan cuánto humo queda.
- Preset **Humo y transparencias**, que deja el modo listo con un clic.
- En este modo **Restaurar color**, **Brillo** y **Contraste** se deshabilitan, y la barra de
  estado avisa si la imagen no tiene semitransparencias (humo pintado sobre un fondo opaco).
- La **Carta de calibración** trama cada parche por alfa en este modo.

Modelos: ninguno.

## 0.13.0 - 2026-12-14

La app avisa de los problemas que más arruinan una impresión DTF antes de que lleguen al film.

### Revisiones para DTF

Spec: [docs/spec.md](docs/spec.md), sección 12.

- **Baja resolución**: con menos de 150 DPI reales al tamaño de impresión, Exportar lo avisa; en
  Semitonos y Vectorizar pregunta antes de guardar.
- **Tablero dibujado**: al abrir o pegar una imagen con el tablero de transparencia pintado, la
  app ofrece quitarlo; **Quitar tablero** queda en el historial y se deshace.
- **Halo** (H): en los modos de Editar, la imagen sobre fondo oscuro con los píxeles
  semitransparentes resaltados y su número en la barra de estado.
- **Líneas finas** (F): en Editar y Vectorizar, resalta trazos y huecos más finos que el mínimo
  al tamaño de impresión (0.8 mm al empezar, ajustable y recordado).

Modelos: ninguno.

## 0.12.1 - 2026-12-14

### Ícono de la app

Spec: [docs/spec.md](docs/spec.md), sección 11.1.

- Ícono propio, una esfera de puntos azules en semitono sobre fondo oscuro, en la ventana, la
  barra de tareas, los ejecutables y el instalador.
- Al abrir la app desde el código fuente, la barra de tareas ya no la agrupa con Python.

Modelos: ninguno.

## 0.12.0 - 2026-12-14

Una sola imagen para toda la suite: los modos de edición y las salidas trabajan sobre el mismo
documento, con una interfaz oscura y moderna.

### Espacio de trabajo único

Spec: [docs/spec.md](docs/spec.md), sección 10.

- La barra lateral y **Abrir en** desaparecen. Recortar, Tono, Tamaño, Fondo, Semitonos y
  Vectorizar son modos de la misma imagen, con un solo historial visible en todos.
- **Semitonos** y **Vectorizar** son salidas: al entrar leen la imagen editada y se recalculan
  con sus mismos ajustes. Salir de un modo de edición con un ajuste sin aplicar pregunta qué
  hacer con él.
- Las marcas de borradores de Semitonos siguen al objeto al recortar, enderezar, cambiar el
  tamaño o deshacer.
- **Exportar** (Ctrl+Shift+S) entrega el resultado del modo activo; en Vectorizar, SVG o PNG según
  el tipo elegido.
- **Pantalla de inicio** con Abrir, Pegar y hasta ocho archivos recientes con miniatura; Abrir
  también tiene un menú de recientes.
- Con la vista ajustada, cambiar el tamaño de la ventana (por ejemplo, maximizarla) la reajusta.

### Aspecto

Spec: [docs/spec.md](docs/spec.md), sección 11.

- Tema oscuro en capas con acento azul para lo activo.
- Íconos de Tabler Icons 3.58.0 (licencia MIT) en la barra principal, en la barra de cada modo y
  en los pinceles.
- Modos en dos bloques con nombres cortos; el consejo da el nombre completo y el atajo.
- La barra del modo queda sobre la imagen, solo con íconos.
- Los grupos de controles de todos los paneles son tarjetas plegables.

Modelos: ninguno.

## 0.11.0 - 2026-12-07

Quitar fondo pasa a ser un modo de Editar: recortar, quitar el fondo y cambiar el tamaño se hacen
en la misma herramienta y el mismo historial.

### Editar: modo Quitar fondo

Spec: [docs/spec-editar.md](docs/spec-editar.md), sección 8; plan:
[docs/plans/editar-quitar-fondo.md](docs/plans/editar-quitar-fondo.md).

- Modo **Quitar fondo** (Ctrl+R) con los presets, el botón Quitar fondo (Ctrl+R dentro del modo)
  y los pinceles Mover (V), **Conservar (A, antes K)**, Borrar (E) y Refinar borde (R), con Ver
  original (B).
- Ctrl+Z deshace trazo por trazo mientras el modo tiene cambios; **Aplicar** deja el resultado
  como un paso del historial y **Cancelar** lo descarta. La limpieza de color del borde se aplica
  al pulsar Aplicar. Volver al modo permite retocar la máscara sin volver a quitar el fondo.
- Editar suma **Pegar** (Ctrl+V) y el diálogo de exportación completo: fondo transparente, blanco o
  de color, recorte al contenido y **Preparar para DTF**, con la resolución del documento.
- La barra lateral queda con Editar, Semitonos y Vectorizar, y la app arranca en Editar. **Abrir
  en** ofrece Semitonos y Vectorizar. Los presets guardados de Quitar fondo se conservan.

Modelos: ninguno.

## 0.10.0 - 2026-12-07

Semitonos se vuelve más directo: con un arte sobre fondo sólido basta con abrirlo y exportar.

### Semitonos: flujo rápido

Spec: [docs/spec-semitonos.md](docs/spec-semitonos.md), sección 10; plan:
[docs/plans/semitonos-flujo-rapido.md](docs/plans/semitonos-flujo-rapido.md).

- Preset **Fondo automático**, primero en la lista y preset inicial: quita el fondo sólido
  alrededor del arte y trama el resto contra negro o blanco según el borde. Los cuatro presets
  anteriores no cambian y su salida es idéntica a la de 0.9.0.
- Botones de frecuencia 20, 25, 30, 35, 40 y 45 LPI bajo la barra; se marca el que coincide con
  el valor actual.
- Grupos del panel plegables. El grupo Degradado se divide en Degradado y Ajuste fino; Ajuste
  fino, Tono, Desgaste y Borradores empiezan plegados, y un punto junto al título avisa de un
  ajuste distinto del preset en un grupo plegado.

Modelos: ninguno.

## 0.9.0 - 2026-12-02

Una herramienta nueva para preparar la imagen antes de las demás y ajustes de Semitonos directo
sobre la imagen.

### Editar (herramienta nueva)

Spec: [docs/spec-editar.md](docs/spec-editar.md); plan: [docs/plans/editar.md](docs/plans/editar.md).

- **Recortar (C)**: marco con manijas, girar arrastrando fuera del marco (-45 a 45 grados),
  regla de tercios y exterior oscurecido, Shift para mantener la proporción y Alt para escalar
  desde el centro. Proporciones (Libre, Original, 1:1, 4:5, 3:2, 16:9, personalizada), medida de
  impresión con resolución, Enderezar trazando una línea y campos en píxeles. Giro con Lanczos
  sobre alfa premultiplicado; lo que queda fuera de la imagen es transparente.
- **Tono y saturación (Ctrl+U)**: global o por gama (rojos, amarillos, verdes, cianes, azules,
  magentas) con barra de matices y cuentagotas, ajuste sobre la imagen (arrastre horizontal para
  la saturación, con Ctrl el tono) y Colorear. Vista previa en vivo.
- **Tamaño de imagen (Ctrl+Alt+I)**: píxeles, porcentaje, centímetros o pulgadas con cadena de
  proporciones, resolución por pulgada o por centímetro, remuestreo opcional, cinco métodos,
  medidas rápidas a 300 DPI y medidas guardadas. Aviso al ampliar más de 150% y límite de 60 MP.
- Aplicar y Cancelar, historial de hasta 20 pasos o 1.5 GB, comparador, exportación PNG, JPG o
  WebP con la resolución del documento y **Abrir en** Quitar fondo, Semitonos o Vectorizar sin
  guardar un archivo intermedio.
- Rendimiento a 24 MP: vista previa de tono de 51 a 77 ms, aplicar tono 0.52 s, recorte con giro
  0.70 s. Tono y recorte procesan por franjas en paralelo, con el mismo resultado que en una
  pasada.

### Semitonos: interacción en pantalla

Spec: [docs/spec-semitonos.md](docs/spec-semitonos.md), sección 9; plan:
[docs/plans/semitonos-interaccion.md](docs/plans/semitonos-interaccion.md).

- Cálculo en vivo: cada cambio calcula de inmediato la zona visible y la imagen completa al
  calmarse; también lo usa Vectorizar.
- Trama (G) con manija sobre la imagen para ángulo y LPI; Tono (A) con arrastre para alcance y
  peso (con Alt, brillo y contraste); Lupa (L), comparador (K), sonda bajo el lienzo y
  tolerancia desde el cuentagotas con resaltado en vivo.
- Corregido: durante un arrastre continuo la vista previa podía no actualizarse nunca.

### Limpieza

- Se quitó código muerto, Vectorizar dejó de importar piezas privadas de Semitonos y las sesiones
  comparten la caché por etapas (`pipeline/etapas.py`).
- Corregido: la baldosa de ruido azul de Semitonos se generaba al abrir el panel y retenía el
  intérprete unos 2 s; ahora viene precalculada.

Modelos: ninguno.

## 0.8.0 - 2026-11-30

Mejoras de impresión DTF a partir de una auditoría de calidad con cartas sintéticas y de una
investigación de herramientas comerciales, y una herramienta nueva.

### Semitonos: impresión DTF

Spec: [docs/spec-semitonos.md](docs/spec-semitonos.md), sección 8; plan:
[docs/plans/semitonos-impresion-dtf.md](docs/plans/semitonos-impresion-dtf.md).

- Punto y hueco mínimos en milímetros (0.25 y 0.15 mm por defecto): quita los puntos que el DTF
  no retiene y rellena los huecos que se cierran al imprimir, sin tocar zonas sólidas ni lo
  protegido. En la carta de auditoría, las manchas de 2 px o menos pasaron de 82 a 0.
- Carta de calibración imprimible (7 filas de peso por 9 parches, sólido frente a semitono) para
  elegir el peso con una impresión real.
- Vista a distancia (D): mezcla en luz lineal y desenfoque; solo cambia lo que se muestra.
- Patrones Cruz, Anillo y Estocástico (ruido azul con el grano del punto mínimo).
- Textura de desgaste generada, con cantidad, escala y semilla.
- Restaurar color en varios hilos, con resultado idéntico: la salida bajó de 810 a 613 ms.

### Quitar fondo: exportar para DTF

Spec: [docs/spec.md](docs/spec.md), sección 9; plan:
[docs/plans/quitar-fondo-exportar-dtf.md](docs/plans/quitar-fondo-exportar-dtf.md).

- Casilla **Preparar para DTF (sin semitransparencias)** en la exportación PNG o WebP con fondo
  transparente: alfa binario con umbral, contraer borde y quitar motas, para que la base blanca
  no deje halo. La barra de estado informa cuántos píxeles se binarizaron.

### Vectorizar (herramienta nueva)

Spec: [docs/spec-vectorizar.md](docs/spec-vectorizar.md); plan:
[docs/plans/vectorizar.md](docs/plans/vectorizar.md).

- Logos y arte plano de 2 a 16 colores a vector: limpieza de artefactos, quitar fondo (también
  dentro del arte), paleta editable (reemplazar, fusionar, restablecer) y aviso de posterización.
- Trazado propio sin dependencias nuevas: capas apiladas sin rendijas, contorno subpíxel,
  esquinas nítidas y curvas Bézier cúbicas. Los bordes de mezcla no crean colores falsos.
- Exportación SVG con tamaño físico y PNG a 300 DPI con alfa binario.
- Calidad (IoU por color a 4x): círculos 0.989, polígonos 0.991, letras 0.974. Logo de
  2000x2000 con 6 colores en 2.6 s.
- Se evaluó VTracer y se descartó: su versión estable provoca un fallo de segmentación con
  Python 3.14.

Los presets propios de Semitonos guardados con versiones anteriores siguen cargando. Modelos:
ninguno.

## 0.7.0 - 2026-11-30

Semitonos a una sola tinta y con ajuste de tono (spec: [docs/spec-semitonos.md](docs/spec-semitonos.md),
sección 7; plan: [docs/plans/semitonos-tinta-unica.md](docs/plans/semitonos-tinta-unica.md)).

### Agregado

- Grupo Tono con brillo y contraste, aplicados antes de calcular los puntos: cambian dónde hay
  tinta, no su color.
- Modo de tinta única: el tamaño del punto sigue la luminancia de la imagen respecto a la
  camiseta y todos los puntos salen de un mismo color, elegido o tomado del arte con el
  cuentagotas. Restaurar color se deshabilita en ese modo.
- Presets incluidos Una tinta blanca (camiseta negra) y Una tinta negra (camiseta blanca).
- Prueba de no regresión que fija la salida de semitonos con los valores por defecto.
- `scripts/bench_halftone.py` mide también el tono y la tinta única.

Los presets propios guardados con versiones anteriores siguen cargando; los campos nuevos toman
sus valores por defecto. Modelos: ninguno.

## 0.6.0 - 2026-11-26

Toda la suite trabaja una imagen a la vez.

### Retirado

- Panel Lotes de la barra lateral.
- Comando `batch` de la línea de comandos; quedan `preparar` y `diagnostico`.

## 0.5.0 - 2026-11-26

Herramienta Semitonos para DTF y sublimación (spec: [docs/spec-semitonos.md](docs/spec-semitonos.md)).

- Knockout del color de la camiseta (negro, blanco, automático o tomado del arte) y degradado
  con semitonos: alcance, peso del punto, descartar puntos pequeños, semitransparencias, bordes
  limpios y restaurar color de tinta.
- Trama por umbral con siete patrones, LPI, ángulo y ajuste a la rejilla sin moiré.
- Limpieza previa: fondo sólido, color dentro del arte, colores elegidos, tolerancia y encoger borde.
- Borradores Borrar, Proteger y Quitar marca con deshacer; ancho de impresión a 300 DPI (máximo 60 MP).
- Vista previa en segundo plano: zona visible primero y luego la imagen completa; vista sobre
  camiseta o transparente.
- Presets incluidos (Camiseta negra y Camiseta blanca) y propios en `halftone_presets.json`.
- Exportación PNG RGBA con alfa binario a 300 DPI.
- `scripts/bench_halftone.py`: medición de las etapas.
- README reorganizado.

Pendiente: probar el instalador en un Windows sin Python ni GPU NVIDIA.

## 0.4.0 - 2026-10-23

Instalador para Windows que se adapta al equipo.

- `ImageStudio-Setup-0.4.0.exe`: instalación por usuario, sin permisos de administrador, con
  accesos directos, desinstalador y preparación del motor durante la instalación.
- Detección del equipo y elección automática: GPU NVIDIA de 8 GB o más usa BiRefNet en GPU; el
  resto, BiRefNet liviano en CPU. La barra de estado muestra el equipo y la elección.
- Si la GPU falla o ONNX Runtime cae a CPU sin avisar, la app sigue en CPU y lo indica.
- Nuevo modelo intermedio BiRefNet liviano (SHA-256
  `5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333`).
- El modelo `auto` pasa a ser el valor por defecto de los presets.
- CLI: `preparar` y `diagnostico`.
- El primer arranque no congela la ventana: el motor de matting se prepara en segundo plano.
- DirectML descartado: no corre BiRefNet.
- Al actualizar, el instalador borra los archivos internos de la versión anterior.

Pendiente: probar el instalador en un Windows sin Python ni GPU NVIDIA.

## 0.3.0 - 2026-10-23

Primera versión publicada. Completa el MVP de [docs/spec.md](docs/spec.md).

### Motor y línea de comandos (Hito 1)

- Carga de JPG, PNG, WebP, BMP, TIFF y HEIC con orientación EXIF, CMYK, 16 bits y alfa existente.
- Segmentación con BiRefNet (calidad) e ISNet (rápido) sobre ONNX Runtime, con CUDA y respaldo a CPU.
- Matting clásico por bloques en hilos, limpieza de color en bordes y ajustes de borde.
- Presets producto y persona, detección de baja confianza.
- Exportación PNG, WebP y JPG con fondo transparente, blanco o de color, recorte, margen y DPI.
- `python -m image_studio batch ENTRADA SALIDA` con informe CSV.

### Editor (Hito 2)

- `python -m image_studio [IMAGEN]` abre el editor: abrir, arrastrar y soltar, pegar.
- Lienzo con tablero de transparencia, zoom, desplazamiento y vista del original.
- Pinceles Conservar, Borrar y Refinar borde; deshacer y rehacer por tiles.

### Suite (Hito 3)

- Barra lateral de herramientas: Quitar fondo y Lotes.
- Lotes en la interfaz con progreso, cancelación y apertura de resultados en el editor.
- Presets propios en `%APPDATA%\ImageStudio\presets.json`.
- Diálogo de exportación completo.

### Modelos

- BiRefNet general: `58f621f00f5d756097615970a88a791584600dcf7c45b18a0a6267535a1ebd3c`
- ISNet general-use: `60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a`
- ViTMatte no se adopta (licencia de los pesos, riesgo R1 de la spec).

### Rendimiento medido (RTX 3050 8 GB, imagen de 4000x3000)

- Preset persona en GPU: 4.5 s. Preset producto en GPU: 2.8 s. Persona en CPU: 28 s.
- Refinar borde en una región de 500x500: menos de 1 s.
