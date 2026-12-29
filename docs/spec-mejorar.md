# Image Studio - Spec: Mejorar

Estado: aprobada el 2026-12-29.

## 1. Problema

Una imagen pequeña, borrosa o con ruido de compresión se ve mal al imprimirla. Ampliarla con
remuestreo no recupera bordes. Mejorar la reconstruye con un modelo de superresolución, una imagen
a la vez.

## 2. Ajustes

| Ajuste | Valores | Inicial |
|---|---|---|
| Tipo | `dibujo` (RealESRGAN x4plus anime 6B) o `foto` (RealESRGAN x4plus) | `dibujo` |
| Intensidad | `suave`, `media` o `fuerte` | `fuerte` |
| Tamaño de salida | original, x2, x4, o un ancho o un alto en píxeles | original |

La intensidad limita el lado largo antes de pasar por el modelo: 1920, 1440 o 960 px, con Lanczos.
Cuanto menor el tope, más se reconstruye y más se puede alejar del original. Con ancho o alto, la
otra medida sale de la proporción. La transparencia se redimensiona aparte, con Lanczos.

## 3. Interfaz

Un modo más de Editar: al aplicarlo queda como un paso del historial, que se puede deshacer y
rehacer. La vista previa usa el deslizador de antes y después, con zoom, y se confirma con Aplicar.
El cálculo muestra el progreso y se puede cancelar.

## 4. Motor

`image_studio.tools.mejorar.mejorar(imagen, *, tipo, intensidad, escala, ancho, alto, progreso,
cancelar)` recibe y devuelve una imagen de Pillow. `progreso` recibe un entero de 0 a 100 y
`cancelar` devuelve `True` para detenerse, lo que lanza `InterruptedError`.

Los modelos se ejecutan con ONNX Runtime y se descargan de Hugging Face al primer uso, con
verificación de hash. Después, todo ocurre en el equipo.

La URL queda fijada a una revisión del repositorio. Los ONNX se guardan en la caché de modelos
(`%LOCALAPPDATA%\ImageStudio\models`); un archivo ya verificado se usa sin red. Sin conexión en el
primer uso, o si el hash no coincide, se informa el error y no queda la descarga a medias. Cancelar
detiene también la descarga.

## 5. Línea de comandos

Es un paso de receta (`procesar`), igual que los demás modos de Editar; no hay un comando aparte.

```json
{"paso": "mejorar", "tipo": "foto", "intensidad": "media", "escala": 2}
```

- `escala`: 1, 2 o 4. `ancho` y `alto`: enteros en píxeles.
- Se indica como máximo uno entre `escala` (distinta de 1), `ancho` y `alto`.
- El avance sale por la salida de errores. La resolución (DPI) no cambia: al ampliar, crece la
  medida en cm.
- Una descarga o verificación fallida da el código 1 con el error en JSON.

## 6. Fuera de alcance

- Varias imágenes o carpetas.
- Otros modelos o ajustes finos del modelo.
- Cancelar desde la línea de comandos: se interrumpe el proceso.
