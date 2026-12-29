# Manejo por agentes: comandos y skill

Estado: aprobada el 2026-12-22. Versión prevista: 0.16.0.

## 1. Problema

Un agente (Claude Code o Codex) solo puede manejar la app con capturas y clics. Los pinceles y los
recortes salen imprecisos, el mouse queda ocupado y la guía para agentes solo cubre Semitonos. La
línea de comandos trae únicamente `diagnostico` y `preparar`.

Objetivo: que un agente haga con una imagen todo lo que la app sabe hacerle, sin abrir la ventana,
y entregue el mismo archivo que saldría de ella.

## 2. Decisiones

| Tema | Decisión |
|---|---|
| Enfoque | Comandos sin ventana más una skill que enseña a usarlos |
| Autonomía | El agente decide los ajustes, muestra una vista previa y entrega cuando la persona aprueba |
| Datos que faltan | Pregunta solo lo que no puede deducir: ancho de impresión y color de la camiseta |
| Ubicación de la skill | Repo `ai-skills`, plugin `image`, enlazada a Claude Code y a Codex |
| Archivos entregados | Solo el PNG (o SVG). La receta es temporal y no se guarda junto al diseño |
| Una imagen a la vez | Una receta tiene una sola entrada. No hay carpetas, comodines ni listas |

Se descartaron el control por pantalla (impreciso) y conectar el agente a la ventana abierta (más
trabajo). Lo segundo se puede agregar después sobre estas mismas recetas.

Consecuencia de no guardar la receta: mientras dure la carpeta de trabajo se puede pedir otra
variante; después, el agente parte de la imagen original.

## 3. Comandos

Van en `image-studio-cli.exe` (instalado) y en `python -m image_studio` (código). Responden un JSON
por la salida estándar, en ASCII con escapes para no depender de la consola.

| Comando | Qué hace |
|---|---|
| `opciones` | Lista los pasos, ajustes, rangos, valores iniciales y presets, incluidos los propios |
| `inspeccionar IMAGEN [--punto X,Y] [--trabajo CARPETA]` | Describe un archivo sin modificarlo: tamaño, DPI, cm, alfa, color del borde, tablero dibujado, trazos finos y, si se pide, el color de un punto. Con `--trabajo` deja ahí `entrada.png`, una vista reducida: un diseño grande no se puede mirar entero |
| `procesar RECETA --trabajo CARPETA` | Ejecuta la receta y deja en la carpeta el resultado, las vistas y el informe |
| `guardar CARPETA DESTINO [--reemplazar]` | Entrega el resultado ya calculado en la ruta final |
| `carta DESTINO [--ajustes ARCHIVO] [--reemplazar]` | Exporta la carta de calibración de Semitonos. El archivo es un JSON con `preset`, `ajustes` y `camiseta` |

`procesar` calcula el archivo definitivo y `guardar` lo copia sin volver a calcular: lo aprobado y
lo entregado son los mismos bytes.

Códigos de salida: 0 correcto, 1 fallo al ejecutar, 2 receta o argumentos inválidos. Los errores
también son JSON: `{"error": "...", "donde": "pasos[1].angulo"}`.

## 4. Receta

```json
{
  "entrada": "C:/ruta/diseno.png",
  "pasos": [
    {"paso": "quitar_fondo", "preset": "persona", "pinceles": [
      {"modo": "conservar", "radio_px": 30, "dureza": 80, "puntos": [[0.40, 0.22], [0.46, 0.22]]}
    ]},
    {"paso": "recortar", "zona": [0.05, 0.0, 0.95, 1.0], "angulo": 0}
  ],
  "salida": {
    "modo": "semitonos",
    "preset": "Fondo automático",
    "ajustes": {"lpi": 35},
    "ancho_cm": 30,
    "proteger_sujeto": {"margen_mm": 0},
    "pinceles": [{"modo": "proteger", "tamano_cm": 1.0, "puntos": [[0.2, 0.85], [0.8, 0.85]]}]
  },
  "vistas": {"camiseta": [0, 0, 0], "detalles": [[0.2, 0.8, 0.4, 0.9]]}
}
```

- **Pasos**, en cualquier orden y repetibles: `quitar_fondo`, `quitar_tablero`, `recortar`,
  `tono_saturacion`, `tamano` y `mejorar` ([spec-mejorar.md](spec-mejorar.md)). Equivalen a los
  modos de Editar.
- **Salida**, exactamente una: `imagen` (fondo, margen, formato y Preparar para DTF), `semitonos` o
  `vector` (PNG o SVG, con reemplazo y fusión de colores de la paleta).
- **Posiciones** en fracciones de 0 a 1 de la imagen en ese paso, con el origen arriba a la
  izquierda. Así un trazo sigue en su sitio si cambia el ancho. Los tamaños de pincel usan la
  unidad de la app: píxeles en Quitar fondo y centímetros en Semitonos.
- **Validación estricta** antes de calcular nada: una clave desconocida, un valor fuera de rango o
  una lista en `entrada` es un error. Un nombre mal escrito nunca se ignora en silencio.
- **Valores iniciales**: los de la ventana. Las salidas `imagen` y `vector` son PNG si no se pide otro
  formato, y `vector` exige `ancho_cm`.
- **Orden en Semitonos**: ancho, protección con IA y pinceles. Un trazo de Borrar o Quitar corrige así
  lo que protegió la IA.
- Lo que la ventana deshabilita (por ejemplo, Preparar para DTF en JPG) es un error de la receta.

## 5. Carpeta de trabajo

La elige el agente, fuera del repositorio y de la carpeta del diseño. Debe estar vacía, no existir o
ser de un trabajo anterior (lleva la marca `.image-studio`): ahí se borran archivos por su nombre y
nunca debe ser una carpeta de la persona.

| Archivo | Contenido |
|---|---|
| `resultado.png` o `.svg` | El archivo definitivo, a tamaño completo |
| `vista.png` | El resultado sobre el color de la camiseta, con 1600 px como máximo por lado |
| `distancia.png` | Solo Semitonos: la Vista a distancia de la app |
| `detalle-N.png` | Cada zona de `detalles`, a tamaño real |
| `informe.json` | Lo mismo que imprime `procesar` |
| `ia/` | Máscaras de la IA, con clave por contenido de la imagen y ajustes |

La caché `ia/` evita repetir la inferencia cuando solo cambian LPI, ancho o pinceles.

## 6. Informe

- Archivo: tamaño en píxeles y cm, DPI, formato y ruta.
- Alfa: si es binario, cuántos píxeles semitransparentes había, fracción con tinta y `contenido`, la
  zona que ocupa el diseño. El ancho en cm incluye el margen vacío, igual que en la ventana: para que
  el diseño mida lo pedido, se divide ese ancho entre la fracción que ocupa y se procesa otra vez.
  Recortar antes al diseño no sirve: Semitonos y Vectorizar reconocen el fondo por el borde.
- Avisos: resolución real menor de 150 DPI, tablero dibujado, trazos o huecos más finos que el
  mínimo, imagen sin tinta y confianza baja al quitar el fondo.
- Colores: el detectado como fondo, el que se quitó y, en Vectorizar, la paleta con sus índices.
- Modelo y dispositivo usados y tiempo por paso.

Son las mismas revisiones de la app. Un aviso no detiene el proceso: el agente lo cuenta al pedir la
aprobación.

## 7. Componentes

| Archivo | Responsabilidad |
|---|---|
| `pipeline/esquema.py` | Tipos de campo, validación y descripción |
| `pipeline/receta.py` | Leer y validar la receta; describir las `opciones` a partir de los ajustes reales |
| `pipeline/motor_en_disco.py` | Caché de la IA |
| `pipeline/carpeta_trabajo.py` | Carpeta de trabajo y entrega |
| `pipeline/ejecutor.py` | Aplicar los pasos y la salida con las sesiones existentes |
| `pipeline/vistas.py` | Vistas previas y detalles |
| `pipeline/informe.py` | Inspección y revisiones |
| `cli.py`, `__main__.py` | Comandos, JSON y códigos de salida |

Ninguno importa PySide6. Los cálculos siguen en `EditDocSession`, `EditSession`, `HalftoneSession`,
`VectorSession` y `RemoverCache`; no se duplican fórmulas. `opciones` sale de las clases de ajustes,
de modo que un ajuste nuevo aparece sin tocar la skill.

## 8. Seguridad de los archivos

- La imagen de entrada nunca se modifica ni se reemplaza, ni con `--reemplazar`.
- `guardar` falla si el destino existe. `--reemplazar` se usa solo si la persona lo pidió.
- La escritura es atómica, como en la app.
- La app no envía imágenes a ningún lado. El agente sí lee las vistas previas, y al hacerlo llegan
  al proveedor de su modelo. La skill lo advierte y no abre imágenes que no hagan falta.

## 9. Skill `image-studio`

`plugins/image/skills/image-studio/` en `ai-skills`, con `SKILL.md`, `references/` (recetas por tipo
de diseño y solución de fallos) y `agents/openai.yaml`. Neutral al runtime y sin tildes, según las
reglas de ese repo.

Flujo que enseña:

1. Localizar `image-studio-cli.exe` y comprobar que la versión tiene estos comandos.
2. `inspeccionar` la imagen y mirarla.
3. Preguntar lo que falte: ancho y color de la camiseta.
4. Elegir la receta según el arte: opaco, humo o transparencias, una tinta, logotipo o foto.
5. `procesar`, mirar las vistas y corregir hasta que texto y sujeto queden bien.
6. Mostrar la vista con las medidas y los avisos, y esperar la aprobación.
7. `guardar`, `inspeccionar` el archivo entregado e informar la ruta.

La teoría de semitonos sigue en `guia-semitonos-dtf.md`; su sección 4 (clics) queda como alternativa.

## 10. Casos límite

- **App abierta**: se puede usar a la vez. Si la GPU no tiene memoria, `RemoverCache` repite en CPU.
- **Primer uso**: el motor de matting se compila una vez para este ejecutable (cerca de un minuto).
- **Mejorar**: su modelo (`dibujo` o `foto`) se descarga de Hugging Face la primera vez, se verifica
  con hash y después se usa sin red (spec-mejorar 4).
- **Modelo sin descargar**: se descarga al usarlo, como en la app, y el informe lo dice.
- **Memoria insuficiente**: error claro antes de calcular, con las mismas comprobaciones de la app.
- **Carpeta de trabajo con otro resultado**: `procesar` lo reemplaza solo cuando el nuevo está listo.

## 11. Fuera de alcance

- Procesar carpetas o varias imágenes.
- Ver en vivo en la ventana lo que hace el agente, o abrir su trabajo con los ajustes editables.
- Crear o borrar presets propios. Sí se pueden usar los que ya existen.
- Lo que solo sirve para mirar o moverse: zoom, lupa, comparador, recientes y portapapeles.
- Modelos, dependencias o funciones de imagen nuevas.

## 12. Verificación

1. **Igualdad**: para los mismos ajustes, el resultado de `procesar` y el de la ventana son idénticos
   píxel a píxel en las tres salidas y en cada paso de Editar.
2. **Cobertura**: una prueba falla si algún ajuste de la app falta en `opciones` o no se acepta en una
   receta.
3. **Validación**: claves desconocidas, rangos, listas en `entrada` y destino existente dan el código
   y el mensaje previstos, sin escribir nada.
4. **Fronteras**: los módulos nuevos no importan PySide6.
5. **Caché**: cambiar LPI, ancho o pinceles no repite la inferencia.
6. **Skill de punta a punta**: con el ejecutable instalado y arte sintético, un agente entrega un
   diseño con fondo sólido, uno con humo y un logotipo vectorizado, con alfa binario y 300 DPI.
7. Suite completa, una vez, antes de integrar.

## 13. Entrega

Un PR en `image-studio` (comandos, pruebas y documentación) con su versión 0.16.0, y otro en
`ai-skills` con la skill. Las specs y el README que hoy excluyen la línea de comandos se actualizan
en el primero.
