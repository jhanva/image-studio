# Plan de implementación - Manejo por agentes

Spec: [../spec-agente.md](../spec-agente.md). Flujo: [../repo-workflow.md](../repo-workflow.md).
Rama: `feature/comandos-para-agentes` desde `develop`. Un commit por fase; PR a `develop` (squash).

## Objetivo

Que un agente procese una imagen con todas las funciones de la app desde `image-studio-cli.exe`, con
el mismo resultado que la ventana, y una skill que le enseñe a hacerlo. Sin dependencias nuevas.

## Reutilización

| Pieza existente | Uso |
|---|---|
| `EditDocSession`, `EditSession` | Pasos de Editar y Quitar fondo con pinceles |
| `HalftoneSession`, `detectar_sujeto` | Semitonos, marcas y protección con IA |
| `VectorSession` | Vectorizar y paleta |
| `RemoverCache` | Modelos, GPU y paso a CPU |
| `core.revision_dtf` | Tablero, resolución y trazos finos |
| `core.export.guardar_atomico`, `ruta_definitiva` | Escritura segura |
| `core.halftone.preview.distance_view` | Vista a distancia |

## Mapa de archivos

- Crear en `src/image_studio/pipeline/`: `esquema.py` (campos y validación), `receta.py`,
  `motor_en_disco.py` (caché de la IA), `informe.py`, `vistas.py`, `ejecutor.py`, `carpeta_trabajo.py`.
- Modificar: `cli.py`, `__main__.py`; `core/halftone/settings.py` y `core/vector/settings.py`
  (rangos públicos); `core/halftone/screen.py` (`sigma_distancia`, antes en el panel);
  `pipeline/settings.py` (preset inicial de Quitar fondo, antes en el panel).
- Pruebas: `tests/pipeline/test_receta.py`, `test_ejecutor.py`, `test_informe.py`,
  `tests/test_cli.py`, `tests/test_main.py` y `tests/tools/test_igualdad_receta.py`.
- Documentación: README, CHANGELOG, `spec.md`, specs que excluían la línea de comandos y guía DTF.

## Fases

1. **Receta y opciones.** `leer_receta(ruta) -> Receta` valida todo antes de calcular y señala el
   campo que falla (`pasos[1].angulo`); `opciones() -> dict` describe el mismo esquema.
   Prueba: claves desconocidas, tipos, rangos y combinaciones sin efecto; cobertura de cada ajuste.
2. **Ejecución.** `ejecutar(receta, carpeta, motor, matter) -> dict` aplica los pasos con las sesiones
   existentes. Prueba: resultado idéntico al de llamar a las sesiones y caché de IA sin repetir.
3. **Vistas e informe.** Se calculan leyendo el archivo ya escrito, así describen lo que se entrega.
4. **Comandos.** JSON ASCII por la salida estándar, lo demás por la de errores; códigos 0, 1 y 2.
   Prueba: entrada intacta, destino existente, carpeta ajena y resultado alterado.
5. **Igualdad con la ventana.** Se maneja cada panel con los mismos ajustes y se comparan los píxeles.
6. **Documentación** y **skill** en `ai-skills/plugins/image/skills/image-studio/`.
7. **Punta a punta** con tres diseños sintéticos: fondo sólido, humo y logotipo.

## Verificación

`.\.venv\Scripts\python.exe -X utf8 -m pytest` completa una vez, antes de integrar. Durante el
desarrollo, solo las pruebas de los módulos tocados.
