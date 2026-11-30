# Image Studio - Spec: Ampliar con IA

Estado: borrador para aprobación
Fecha: 2026-11-26
Autor: Johan (jhanva)

## 1. Problema y contexto

Los clientes suelen mandar imágenes pequeñas o comprimidas: fotos de celular reenviadas por
WhatsApp, logos sacados de redes, ilustraciones de 600 a 1000 px. Para imprimir en DTF o
sublimación hacen falta unos 300 DPI al tamaño final, es decir 3000 a 4500 px de ancho para un
diseño de 10 a 15 pulgadas. Un escalado clásico (Lanczos) deja la imagen borrosa; un modelo de
superresolución reconstruye bordes y textura.

Usos, según lo acordado:

- **Entrada**: fotos de clientes (personas, mascotas) y diseños (logos, ilustraciones, texto) con
  la misma frecuencia.
- **Prioridad**: nitidez. Se acepta que el modelo invente algo de textura, pero no que cambie la
  forma del contenido (rasgos, letras, contornos). La sección 6 define cómo se mide.
- **Tiempo**: se aceptan varios minutos por imagen en el modo de máxima calidad.
- **Una imagen a la vez**, como toda la suite. Sin lotes.
- **Modelo abierto y seguro**: licencia que permita el uso y la redistribución, pesos de la fuente
  oficial verificados por hash, nada que ejecute código al cargarse.

La herramienta es independiente de las demás: se abre una imagen, se amplía y se exporta. Para
ampliar y luego quitar el fondo o pasar a semitonos, se exporta y se abre en la otra herramienta.

## 2. Enfoque elegido y justificación

**Híbrido: modo Rápido con un modelo GAN en ONNX y modo Máxima calidad con SeedVR2 3B.**

Investigación (noviembre de 2026; las fuentes están en la sección 8):

| Familia | Modelos | Licencia | Resultado | Encaje |
|---|---|---|---|---|
| GAN clásico | Real-ESRGAN x4plus, x4plus anime 6B, general x4v3 | BSD-3-Clause | Nítido y rápido; en fotos muy degradadas, caras de aspecto ceroso | ONNX, segundos, ya encaja en el motor |
| Transformer de la comunidad | 4xNomos2 hq DRCT-L, DAT2, ATD (Philip Hofmann) | CC-BY-4.0, con crédito | Mejor detalle fotográfico que Real-ESRGAN según sus autores | ONNX exportable, más lento |
| Difusión grande | SeedVR2 3B y 7B (ByteDance Seed) | Apache-2.0 | El abierto con mejores resultados en las reseñas de 2026 | Necesita PyTorch; en 8 GB solo con cuantización y mosaicos |
| Difusión de un paso | OSEDiff, FiDeSR, TADSR | Apache-2.0 (OSEDiff); otros sin confirmar | Buen equilibrio, base Stable Diffusion | Descartado: menos maduro que SeedVR2 para este uso |
| No comerciales | SUPIR, HYPIR, InvSR (sin confirmar) | Solo uso no comercial | Muy buenos | Descartados: la app sirve a un negocio |
| Restauración de rostros | GFPGAN, CodeFormer | Varias | Cambian la identidad | Descartados para fotos de clientes |

- El modo Rápido cubre el día a día: segundos por imagen, modelo pequeño, mismo motor ONNX que el
  quitafondos.
- El modo Máxima calidad da el mejor resultado abierto disponible para las imágenes difíciles,
  pagando minutos de espera y una descarga opcional grande.
- Ningún modelo abierto alcanza a los generadores comerciales cerrados. SeedVR2 es lo más cercano
  con licencia permisiva.

El modo Máxima calidad tiene una **compuerta de medición** (criterio A7): si en la RTX 3050 no
cumple tiempo y memoria, o no gana la comparación visual al modo Rápido, se retira antes de
integrarse y se documenta el motivo.

## 3. Diseño detallado

### 3.1 Modo Rápido

- **Modelos candidatos**: Real-ESRGAN x4plus (fotos), Real-ESRGAN x4plus anime 6B (arte plano y
  texto), realesr-general-x4v3, y 4xNomos2 hq DRCT-L o DAT2. Todos amplían 4x.
- **Selección**: en el plan se exportan a ONNX y se miden con el golden set (criterios A1 a A3).
  Entran a la app como máximo dos: uno para **Foto** y otro para **Diseño**. Si uno solo gana en
  ambos tipos, se usa uno.
- **Exportación a ONNX**: `scripts/export_models.py`, solo en desarrollo, con PyTorch. Los pesos
  originales se descargan de la fuente oficial y se comprueba su hash antes de exportar.
- **Distribución**: el ONNX exportado se publica como archivo de una release de este repositorio y
  se registra en `MODELOS` con URL, tamaño y SHA-256, igual que BiRefNet. Publicar la release
  requiere el permiso del usuario en ese momento.
- **Inferencia por mosaicos**: tiles de 256 a 512 px con 32 px de solape y mezcla con rampa lineal
  en el solape, para no ver costuras y no agotar VRAM. GPU con CUDA y respaldo a CPU, como el
  quitafondos.
- **Detalle**: control de 0 a 100 que mezcla la salida del modelo con un Lanczos al mismo tamaño
  (`salida = d * IA + (1 - d) * Lanczos`). Por defecto 100.

### 3.2 Modo Máxima calidad

- **Modelo**: SeedVR2 3B (ByteDance Seed, Apache-2.0), pesos oficiales de
  `huggingface.co/ByteDance-Seed/SeedVR2-3B` (`seedvr2_ema_3b.pth` y `ema_vae.pth`).
- **Seguridad de los pesos**: los archivos oficiales son `.pth`, que pueden ejecutar código si se
  cargan sin cuidado. Se verifica el SHA-256 antes de abrirlos, se cargan con
  `torch.load(weights_only=True)` y se convierten una sola vez a `safetensors` en el equipo. Desde
  ahí solo se cargan los `safetensors`.
- **Proceso aparte**: corre en un proceso hijo con su propio Python, no dentro de la app. Así la
  app conserva su Python 3.14 sin PyTorch, cancelar es terminar el proceso, la VRAM se libera
  entera al terminar y un fallo de memoria no cierra la app.
- **Entorno descargable** en `%LOCALAPPDATA%\ImageStudio\calidad\`:
  - Python embebible oficial de python.org, en una versión que PyTorch soporte.
  - PyTorch con CUDA desde `download.pytorch.org`, con versiones fijas e instalado con
    `pip --require-hashes`.
  - El código de inferencia de SeedVR2 fijado a un commit concreto del repositorio oficial
    (Apache-2.0), con su aviso de licencia. Si sus dependencias no instalan en Windows, el plan
    evalúa una implementación de inferencia con licencia permisiva; si ninguna sirve, se aplica la
    compuerta A7.
  - Los pesos del modelo.
  - En total unos 5 GB. Se descarga solo cuando la persona elige Máxima calidad por primera vez y
    confirma, con progreso, verificación de hash de cada archivo y posibilidad de cancelar.
- **Memoria en 8 GB**: mosaicos de VAE y descarga de bloques a RAM. La precisión (bf16, fp8 o
  int8) se fija en el plan con la medición A7. Las conversiones a fp8 o int8, si hacen falta, se
  hacen en el equipo a partir de los pesos oficiales, no con pesos de terceros.
- **Protocolo**: la app lanza el proceso con un archivo de trabajo JSON (entrada PNG, salida PNG,
  tamaño destino, tile y semilla fija) y lee líneas de progreso JSON por stdout. Antes de lanzarlo,
  la app libera las sesiones ONNX de la GPU.

### 3.3 Tamaño destino y alfa

- **Destino**: ancho en pulgadas a 300 DPI, como en Semitonos, o factor 2x, 3x o 4x. Por defecto,
  el ancho que da 4x.
- **Modo Rápido**: el modelo amplía 4x y luego Lanczos ajusta al tamaño exacto. Si el destino pide
  más de 4x, se hace una segunda pasada solo si la medición A1 la aprueba; si no, la segunda parte
  es Lanczos.
- **Modo Máxima calidad**: SeedVR2 recibe directamente el tamaño destino.
- **Límite**: 60 MP de salida, como en Semitonos.
- **Alfa**: los modelos trabajan en RGB. Si la imagen trae alfa, se amplía aparte con Lanczos y se
  une al resultado.
- La exportación declara 300 DPI.

### 3.4 Datos

```python
class Modo(str, Enum):
    RAPIDO = "rapido"
    MAXIMA = "maxima"

class TipoImagen(str, Enum):
    FOTO = "foto"
    DISENO = "diseno"

@dataclass(frozen=True)
class UpscaleSettings:
    modo: Modo = Modo.RAPIDO
    tipo: TipoImagen = TipoImagen.FOTO
    ancho_pulgadas: float | None = None   # None: factor
    factor: int = 4                       # 2, 3 o 4
    detalle: int = 100                    # 0 a 100, solo en Rápido
```

### 3.5 Componentes

| Componente | Capa | Responsabilidad |
|---|---|---|
| `core/upscale/tiles.py` | núcleo | Partir en mosaicos con solape y recomponer con rampa; tamaño destino; mezcla con Lanczos; alfa |
| `engines/upscale_onnx.py` | motores | Sesión ONNX del modelo GAN, inferencia por mosaico, CUDA con respaldo a CPU |
| `engines/quality_env.py` | motores | Instalar y verificar el entorno de Máxima calidad (Python, PyTorch, código, pesos) |
| `engines/seedvr2_runner.py` | motores | Lanzar el proceso hijo, leer el progreso, cancelar |
| `engines/seedvr2_job.py` | proceso hijo | Script que se copia al entorno descargado y corre con su Python: carga los `safetensors` y amplía. No importa nada de la app ni se importa desde ella |
| `pipeline/upscale_session.py` | pipeline | Imagen abierta, ajustes, prueba de zona, ampliación completa, exportar |
| `tools/upscale/panel.py` | herramientas | `UpscaleTool(Tool)` con id `ampliar` |

`core`, `engines` y `pipeline` no importan Qt.

### 3.6 Flujo en la interfaz

1. Abrir una imagen por diálogo o arrastrando.
2. Elegir modo (Rápido o Máxima calidad), tipo (Foto o Diseño) y tamaño destino. Se muestran el
   tamaño resultante en px y en pulgadas a 300 DPI.
3. **Probar zona**: se marca un recuadro en la imagen y se amplía solo ese trozo. En Rápido tarda
   menos de un segundo; en Máxima calidad, del orden de un minuto. Sirve para decidir modo y
   detalle sin esperar la imagen entera.
4. **Ampliar**: la imagen completa en segundo plano, con barra de progreso, tiempo estimado y
   botón Cancelar.
5. Comparar antes y después con la tecla B, con zoom y desplazamiento, sobre el lienzo actual.
6. Exportar en PNG, WebP o JPG a 300 DPI, reutilizando el diálogo de exportación.

La primera vez que se elige Máxima calidad, un diálogo explica el tamaño de la descarga, el
espacio en disco y el tiempo aproximado, y pide confirmación.

### 3.7 Casos límite

| Caso | Comportamiento |
|---|---|
| Sin GPU NVIDIA | Rápido corre en CPU, más lento. Máxima calidad queda desactivada con una explicación |
| VRAM insuficiente en Rápido | Reintento con tiles más pequeños y después CPU, con aviso, como el quitafondos |
| Sin memoria en Máxima calidad | El proceso termina con un código de error; la app sugiere el modo Rápido o un destino menor |
| Imagen ya grande (destino menor o igual al original) | Se avisa y no se amplía |
| Salida mayor a 60 MP | Se limita el destino y se avisa |
| Descarga interrumpida o hash distinto | El archivo se borra y se informa; nada se usa sin verificar |
| Se cierra la app con Máxima calidad en curso | Se termina el proceso hijo |
| Imagen con alfa | RGB por el modelo y alfa con Lanczos (sección 3.3) |

### 3.8 Pruebas

- `core/upscale`: recomposición de mosaicos con un "modelo" de identidad escalada (sin costuras,
  tamaño exacto), mezcla de detalle, alfa.
- `engines/upscale_onnx`: un ONNX sintético diminuto generado en la prueba (ampliación 4x por
  vecino) para probar la sesión y los mosaicos sin descargar modelos.
- `engines/quality_env`: verificación de hash, archivo corrupto, descarga interrumpida, con un
  servidor local falso.
- `engines/seedvr2_runner`: un script falso que emite progreso, falla o se cuelga, para probar el
  protocolo y la cancelación.
- `tools/upscale`: abrir, probar zona, ampliar y exportar con pytest-qt y un motor falso.
- Calidad: runner del golden set privado (`IMAGE_STUDIO_GOLDEN_DIR`) para A1, A2 y A7.

## 4. Decisiones explícitas

### Incluido

- Herramienta Ampliar con modo Rápido (ONNX) y modo Máxima calidad (SeedVR2 3B, descarga opcional).
- Tipo Foto o Diseño, tamaño destino en pulgadas o factor, control de detalle.
- Probar zona, antes y después, cancelación.
- Exportación a 300 DPI con alfa conservado.
- Verificación por hash de todo lo descargado y carga segura de los pesos.

### Excluido

- Lotes y ampliación por carpetas.
- Restauración de rostros (GFPGAN, CodeFormer): cambian la identidad.
- Modelos con licencia no comercial (SUPIR, HYPIR).
- SeedVR2 7B: no cabe en 8 GB con calidad aceptable.
- Pesos cuantizados de terceros: las cuantizaciones se hacen en el equipo desde los oficiales.
- Vectorización de logos.
- Integración automática con Quitar fondo o Semitonos.

## 5. Riesgos

| Riesgo | Mitigación |
|---|---|
| R1: SeedVR2 3B en 8 GB tarda demasiado o pierde calidad (hay reportes de peor calidad con mosaicos pequeños) | Compuerta A7 antes de integrar; si no pasa, solo queda el modo Rápido |
| R2: el código oficial de SeedVR2 depende de paquetes que no instalan en Windows | Evaluarlo primero en el plan; alternativa con licencia permisiva o compuerta A7 |
| R3: PyTorch para la versión de Python elegida no existe o cambia | Versión de Python y de PyTorch fijas en el entorno descargable, independientes de la app |
| R4: licencia de un modelo de la comunidad mal declarada (OpenModelDB lista "CC-BY-0.4") | Confirmar la licencia en la release del autor antes de incluirlo; si no se confirma, no entra |
| R5: el modelo GAN deforma letras pequeñas | Criterio A1 de consistencia y el tipo Diseño con su propio modelo |
| R6: la descarga de 5 GB falla a mitad | Descarga reanudable por archivo con verificación de hash |

## 6. Criterios de verificación

| Id | Criterio | Cómo se mide |
|---|---|---|
| A1 | No deforma (Rápido) | Golden set: la salida reducida al tamaño de entrada con Lanczos tiene PSNR >= 30 dB respecto a la entrada en cada imagen |
| A2 | Elección del modelo Rápido | Comparación a ciegas por el usuario en el golden set (fotos y diseños por separado); gana el modelo preferido en más imágenes entre los que cumplen A1 |
| A3 | Tiempo Rápido | 1000x1000 a 4000x4000 en la RTX 3050: <= 20 s sin contar la primera carga del modelo |
| A4 | Sin costuras | La salida por mosaicos de una imagen de 512x512 tiene PSNR >= 40 dB respecto a la salida en una sola pasada |
| A5 | Tamaño y alfa | La salida mide exactamente el destino, declara 300 DPI y su alfa coincide con el Lanczos del alfa de entrada |
| A6 | No deforma (Máxima) | Igual que A1 con PSNR >= 28 dB |
| A7 | Compuerta de Máxima calidad | En la RTX 3050: 1000x1000 a 4000x4000 en <= 10 min, sin errores de memoria, y preferido a ciegas sobre el modo Rápido en al menos el 70% del golden set. Si falla, el modo no se integra |
| A8 | Seguridad | Un archivo con hash distinto se rechaza y se borra (test). Los `.pth` solo se abren con `weights_only=True`. Solo se contactan las URL registradas |
| A9 | Cancelación | Cancelar Máxima calidad termina el proceso hijo en <= 2 s y la app sigue usable |
| A10 | Fronteras | `core/upscale` y los módulos nuevos de `engines` y `pipeline` no importan PySide6 |

## 7. Siguiente paso

Con la spec aprobada, convertirla en un plan de implementación (`docs/plans/`) con la skill
`plan`. El plan empieza por las mediciones A1 a A3 (modo Rápido) y A7 (compuerta de Máxima
calidad), porque deciden qué modelos entran. Agregar cada modelo requiere el permiso explícito
del usuario según `AGENTS.md`.

## 8. Fuentes

- Comparativas de ampliación 2026: [neurohive.io](https://neurohive.io/en/guides/image-super-resolution/),
  [videoproc.com](https://www.videoproc.com/resource/open-source-image-upscaler.htm).
- SeedVR2: [ByteDance-Seed/SeedVR2-3B](https://huggingface.co/ByteDance-Seed/SeedVR2-3B),
  [repositorio oficial](https://github.com/ByteDance-Seed/SeedVR),
  [documentación de ComfyUI](https://docs.comfy.org/tutorials/utility/seedvr2),
  [reporte de calidad en 8 GB](https://github.com/ByteDance-Seed/SeedVR/issues/54).
- Real-ESRGAN: [repositorio oficial](https://github.com/xinntao/real-esrgan),
  [releases](https://www.Github.com/xinntao/Real-ESRGAN/releases),
  [OpenModelDB](https://openmodeldb.info/models/4x-realesr-general-x4v3).
- Nomos2: [4xNomos2 hq DRCT-L](https://openmodeldb.info/models/4x-Nomos2-hq-drct-l),
  [4xNomos2 hq DAT2](https://huggingface.co/Phips/4xNomos2_hq_dat2).
- Licencias no comerciales: [SUPIR](https://www.github.com/Fanghua-Yu/SUPIR/blob/master/LICENSE),
  [HYPIR](https://huggingface.co/jkwang28/HYPIR).
- OSEDiff: [repositorio](https://github.com/cswry/OSEDiff).
