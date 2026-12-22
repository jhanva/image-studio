# Guía de semitonos para DTF

Guía práctica para preparar diseños de impresión DTF con la herramienta **Semitonos** de Image
Studio. Está escrita para personas y para agentes que manejan la app con control del equipo
(capturas, clics y teclado). El diseño completo y las fórmulas están en
[spec-semitonos.md](spec-semitonos.md); aquí va lo necesario para decidir y ejecutar.

## 1. Teoría mínima

### 1.1 Qué exige el DTF

- El DTF imprime la tinta de color sobre un film y debajo una **base blanca** que se fija con
  polvo adhesivo y calor.
- La base blanca va al 100 % bajo **todo** píxel que tenga algo de opacidad. El film no sabe
  imprimir "medio transparente": un píxel con alfa del 30 % recibe la misma base que uno sólido.
- Consecuencia: humo, resplandor, sombra difusa o bordes suavizados salen como una neblina clara,
  un halo o un borde plateado tras el planchado.
- Por eso el archivo final debe tener **alfa binario**: cada píxel es tinta sólida (255) o nada
  (0). Ningún valor intermedio.
- Resolución de trabajo: **300 DPI** al tamaño real de impresión.

### 1.2 Knockout: la camiseta hace de color

- En las zonas del arte cuyo color es igual o cercano al de la camiseta, es mejor no poner tinta:
  la tela ya pone ese color.
- Ventajas: tacto más blando, menos tinta y polvo, y sin parche visible en el borde del diseño.
- A eso se le llama **knockout** del color de la camiseta.

### 1.3 Semitono: puntos en lugar de transparencia

- Para la transición entre el color de la camiseta y el arte (o para un efecto semitransparente)
  se usan **puntos opacos** cuyo tamaño crece a medida que el color se aleja del de la camiseta.
- Vistos a distancia, los puntos se mezclan con la tela y reproducen el degradado sin usar
  transparencia.
- Parámetros de la trama:
  - **LPI** (líneas por pulgada): densidad de la rejilla. En DTF se usan 20 a 45; 35 es un buen
    punto de partida. Menos LPI da puntos más grandes y resistentes; más LPI, más detalle.
  - **Ángulo**: 22,5° evita que la rejilla se alinee con las verticales del arte.
  - **Patrón**: redondo es el estándar; hay diamante, elipse, línea, cruz, anillo, estocástico y
    ondulados para efectos.
- Límites físicos: un punto de menos de unos 0,25 mm (3 px a 300 DPI) no sujeta el polvo y se
  pierde en el lavado; un hueco de menos de unos 0,15 mm se cierra con la ganancia de punto.

### 1.4 Qué debe salir sólido y qué en puntos

| Elemento | Cómo debe salir |
|---|---|
| Texto, logotipos, contornos | Sólido. Nunca tramado: los bordes con puntos se ven sucios |
| Personaje o sujeto principal | Sólido, salvo que el diseño pida lo contrario |
| Humo, resplandor, sombra difusa, degradado hacia la camiseta | Puntos |
| Fondo del color de la camiseta | Sin tinta |
| Punteado o grano dibujado por el artista | Conservarlo tal cual; no superponerle otra trama |

## 2. Cómo lo resuelve la app

Semitonos calcula, para cada píxel, una **cobertura** entre 0 y 1 y la convierte en tinta o no
tinta con un umbral que depende de su posición en la rejilla. La vista previa es exactamente lo
que se exporta.

Orden del cálculo (spec 3.1):

1. **Limpieza**: quita el fondo sólido, colores elegidos y lo pintado con **Borrar**.
2. **Distancia al color de la camiseta** (o, en modo Ninguno, el alfa).
3. **Cobertura** según **Alcance** y **Peso**.
4. **Semitransparencia**: **Tramarlos** (el alfa reduce la cobertura) o **Corte al 50 %**.
5. **Descartar puntos**, **Bordes limpios**.
6. **Proteger**: lo pintado con Proteger pasa a cobertura 1 (sólido), solo donde hay algo visible.
7. **Trama** con el LPI, ángulo y patrón.
8. **Punto y hueco mínimos** en mm.
9. **Restaurar color** de la tinta.
10. **Salida**: PNG RGBA con alfa binario y 300 DPI en los metadatos.

### 2.1 Controles y para qué sirve cada uno

| Grupo | Control | Uso |
|---|---|---|
| Preset | Fondo automático | El inicial. Quita el fondo sólido y trama contra negro o blanco según el borde |
| Preset | Humo y transparencias | Color a eliminar Ninguno y Tramarlos: lo opaco sólido, lo semitransparente en puntos |
| Preset | Camiseta negra / Camiseta blanca | Knockout fijo de ese color |
| Preset | Una tinta blanca / Una tinta negra | Todo el arte con una sola tinta |
| Color a eliminar | Negro, Blanco, Automático, Elegido del arte | Color de la camiseta que se quita |
| Color a eliminar | Ninguno (solo transparencias) | No quita ningún color; solo actúa sobre el alfa |
| Limpieza | Quitar el fondo sólido | Inunda desde el borde el color dominante del marco |
| Limpieza | Quitar también ese color dentro del arte | Quita ese color en toda la imagen (interior de letras) |
| Limpieza | Agregar color a borrar, Tolerancia, Encoger borde | Colores extra a eliminar y erosión del contorno |
| Trama | Frecuencia (botones 20 a 45), Ángulo, Patrón | La rejilla. Ajustar a la rejilla evita el moiré |
| Degradado | Alcance | Qué tan lejos del color de la camiseta llega el degradado. 100 % es proporción directa |
| Degradado | Peso del punto | Más positivo, más tinta; negativo, puntos más finos |
| Degradado | Tinta | Color original o una sola tinta |
| Ajuste fino | Descartar puntos | Quita coberturas casi nulas y llena las casi completas |
| Ajuste fino | Semitransparentes | Tramarlos o Corte al 50 % |
| Ajuste fino | Bordes limpios | Vuelve sólidos los n px junto a lo sólido para que el borde no quede dentado |
| Ajuste fino | Restaurar color, Punto mínimo, Hueco mínimo | Color de los puntos y límites físicos en mm |
| Tono | Brillo, Contraste | Cambian dónde hay tinta, no el color de la tinta |
| Desgaste | Cantidad, Escala, Semilla | Textura de desgaste (vintage) |
| Impresión | Ancho a 300 DPI | Ancho de impresión **en centímetros**. El alto sigue la proporción |
| Borradores | Tamaño del pincel (cm), Proteger sujeto con IA, Margen | Marcas a mano o automáticas |

### 2.2 Herramientas del lienzo y atajos

| Tecla | Acción |
|---|---|
| V | Mover la vista |
| E / P / Q | Pincel Borrar / Proteger / Quitar marca |
| `[` y `]` | Pincel 0,1 cm menor / mayor |
| G | Control de trama sobre la imagen (ángulo y LPI con una manija) |
| A | Ajuste directo de alcance y peso arrastrando |
| L | Lupa al 100 % |
| K | Comparador antes y después |
| T | Ver sobre el color de la camiseta |
| D | Vista a distancia (simula cómo se ve a 1 o 1,5 m) |
| Ctrl+0 / Ctrl+1 | Ajustar a la ventana / zoom 100 % |
| Ctrl+Z / Ctrl+Y | Deshacer / rehacer trazos |
| Ctrl+Shift+S | Exportar PNG |
| Rueda sobre la imagen | Zoom |

La barra **Carta de calibración...** exporta una carta de prueba para elegir el **Peso** según la
impresora: imprimirla, mirarla a 1 o 1,5 m y quedarse con la fila cuyo semitono se parece más a
su referencia sólida.

## 3. Recetas

Antes de elegir, mirar la imagen y responder dos preguntas: ¿de qué color es la camiseta? y
¿el arte trae transparencias reales (alfa intermedio) o es opaco?

Para saber cuánto alfa intermedio trae un PNG:

```python
from PIL import Image
import numpy as np
Image.MAX_IMAGE_PIXELS = None
a = np.asarray(Image.open("diseno.png").convert("RGBA"))[..., 3]
print("transparente", (a == 0).mean(), "semitransparente", ((a > 0) & (a < 255)).mean())
```

### 3.1 Arte a color con fondo ya transparente, camiseta oscura

1. Preset **Fondo automático** (color a eliminar automático resuelve negro).
2. Ancho en cm.
3. Proteger el texto y los logotipos (3.5).
4. Si el personaje tiene zonas oscuras que se traman de más: **Proteger sujeto con IA**.
5. Exportar.

Resultado esperado: los grises oscuros del fondo y las sombras pasan a puntos; los colores
vivos y el texto quedan sólidos.

### 3.2 Arte sobre fondo sólido (blanco o negro)

Preset **Fondo automático**: quita el fondo por inundación desde el borde y trama contra el color
correspondiente. Si quedan restos del fondo dentro de letras cerradas, marcar **Quitar también
ese color dentro del arte**.

### 3.3 Humo, resplandor o sombras con alfa real

Preset **Humo y transparencias**: lo opaco sale sólido con su color y lo semitransparente pasa a
puntos con cobertura igual a su alfa.

### 3.4 Arte de una sola tinta con punteado propio y mucho alfa intermedio

Caso típico: ilustración blanca para camiseta negra, con un resplandor o grano ya dibujado en
puntos por el artista, pero exportado con antialias (casi todo el arte con alfa entre 0 y 255).

1. **Color a eliminar: Ninguno (solo transparencias)**.
2. **Ajuste fino > Semitransparentes: Corte al 50 %**.
3. Ancho en cm (si el archivo ya está a 300 DPI al tamaño correcto, no cambiarlo).
4. Exportar.

Por qué no Tramarlos: superpone una rejilla regular sobre el punteado del artista y los bordes
del texto salen con puntos. El corte conserva el punteado original, deja el texto nítido y
mantiene casi la misma cantidad de tinta.

### 3.5 Proteger el texto

El texto debe salir sólido aunque sus bordes desgastados o suavizados tengan alfa intermedio.

1. Tecla **P** (Proteger). Pincel de 0,6 a 1,5 cm según el tamaño de la letra.
2. Pasadas horizontales sobre cada línea de texto, cubriendo toda su altura. No hace falta
   precisión: Proteger solo actúa donde hay algo visible, así que pintar sobre lo transparente
   no agrega tinta.
3. No pasar por encima del arte vecino que sí debe tramarse: lo que se pinte quedará sólido.
4. Revisar con la lupa (L) o exportar y comprobar (sección 5). Repetir sobre el borde superior
   de las letras, que suele quedar fuera.

### 3.6 Imágenes grandes

No hay techo de tamaño. Una imagen de más de 76,2 cm de ancho se abre en Semitonos a 76,2 cm
como valor inicial: cambiarlo al ancho real de impresión (por ejemplo, 30 cm para el pecho de una
camiseta adulta). Con imágenes de unos 200 MP la app usa varios GB de RAM; es normal.

## 4. Procedimiento para un agente

Desde la 0.16.0, lo recomendado es usar los comandos de [spec-agente.md](spec-agente.md): dan el mismo
archivo que la ventana, colocan los pinceles con exactitud y no ocupan el mouse. Lo que sigue es la
alternativa con control del equipo, para cuando la persona quiere verlo en la ventana.

### 4.1 Preparación

- Abrir la imagen pasando la ruta al ejecutable, sin diálogos:
  `"%LOCALAPPDATA%\Programs\Image Studio\ImageStudio.exe" "C:\ruta\diseno.png"`.
- **No** lanzar la app con la herramienta "abrir aplicación" si ya está abierta: crea una segunda
  ventana vacía. Para traerla al frente, usar la barra de tareas o la API de ventanas.
- Maximizar la ventana para que las coordenadas sean estables.
- Pasar a **Semitonos** con el botón de la barra superior. La primera vista previa de una imagen
  grande tarda unos segundos.

### 4.2 Ver la pantalla

- Algunas herramientas de captura enmascaran ventanas que no son de la app o la tapan con un
  rectángulo. Si la captura sale vacía pero el proceso responde, capturar la pantalla con las
  APIs del sistema (por ejemplo, `System.Drawing.Graphics.CopyFromScreen` en PowerShell) y leer
  esa imagen.
- La barra de estado inferior dice el resultado de cada acción ("Vista previa actualizada en
  ...", "Exportado ..."). Leerla después de cada paso.

### 4.3 Errores que hay que evitar

- **Rueda del mouse sobre el panel**: si el cursor queda sobre una barra deslizante, la rueda
  cambia su valor en lugar de desplazar el panel. Desplazar el panel arrastrando su barra de
  desplazamiento y, si se usó la rueda, revisar que ningún valor haya cambiado.
- **Rueda sobre la imagen**: cambia el zoom. Sirve para alejar la vista y tener todo el arte a la
  vista antes de pintar.
- **Casillas numéricas**: triple clic para seleccionar, escribir el valor con **coma decimal**
  (`11,81`, no `11.81`) y Enter.
- **Exportar**: el diálogo propone `<nombre>-semitonos.png`. Si ya existe, elegir otro nombre en
  vez de reemplazar un archivo que no es propio. Confirmar con el botón Guardar.
- **Otras ventanas encima del lienzo**: un trazo que cae sobre otra ventana no pinta. Alejar el
  zoom o mover la vista para que la zona a pintar quede libre.

### 4.4 Pintar Proteger con precisión

Para convertir posiciones de la imagen en coordenadas de pantalla, medir en una captura dónde
empieza la imagen en el lienzo (esquina superior izquierda) y su ancho en pantalla:

```
escala = ancho_en_pantalla / ancho_de_impresion_px
x_pantalla = x0 + x_imagen * escala
y_pantalla = y0 + y_imagen * escala
```

El tamaño del pincel en pantalla es `pincel_cm / 2,54 * 300 * escala` píxeles de diámetro.

## 5. Verificación antes de entregar

Comprobar siempre el archivo exportado, no solo la vista:

```python
from PIL import Image
import numpy as np
im = Image.open("diseno-semitonos.png")
a = np.asarray(im)
print(im.size, im.mode, im.info.get("dpi"))           # tamaño, RGBA, (300, 300)
print(sorted(np.unique(a[..., 3]).tolist()))          # debe ser [0, 255]
print("tinta", (a[..., 3] > 0).mean())                # fracción con tinta
print("ancho cm", im.size[0] / 300 * 2.54)
```

Lista:

- [ ] Alfa exactamente `[0, 255]`.
- [ ] 300 DPI en los metadatos y el ancho en cm esperado.
- [ ] Texto y logotipos sólidos: comparar en una ampliación (recorte a resolución real) que sus
      bordes no tengan puntos. Una forma objetiva: contar los píxeles claros del texto en el
      original que quedaron sin tinta; deben ser cero o casi cero.
- [ ] El fondo del color de la camiseta sin tinta.
- [ ] Ver el resultado sobre el color de la camiseta (componer sobre negro o blanco) a tamaño
      reducido y en un recorte al 100 %.
- [ ] El archivo se guardó con un nombre nuevo y no reemplazó otro.

## 6. Referencias

- [spec-semitonos.md](spec-semitonos.md): algoritmo, trama, limpieza, calibración, modos e IA.
- [spec.md](spec.md): carga de imágenes, tamaños y exportación de la suite.
- README, sección Semitonos: uso general.
