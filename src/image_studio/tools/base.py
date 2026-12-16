"""Interfaz de las herramientas de la suite."""

from __future__ import annotations

import errno
import threading
from collections.abc import Callable
from pathlib import Path

from shiboken6 import isValid
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import QFileDialog, QMessageBox, QStyle, QWidget

from image_studio.core.export import ExportacionCancelada, ruta_definitiva
from image_studio.core.image_io import FILTRO_IMAGENES, ImageLoadError, load_image
from image_studio.core.revision_dtf import aviso_resolucion, dpi_reales
from image_studio.ui.tema import icono
from image_studio.workers.tasks import ejecutar

LADO_ICONO_BARRA = 18
PIXELES_EN_HILO = 4_000_000
"""Desde este tamaño, abrir, remuestrear y exportar corren en otro hilo y la ventana no se congela;
por debajo tardan unas decenas de ms y se hacen en el acto (más simple de seguir y de probar)."""


def con_iconos(entradas: list[tuple[QAction, str] | None]) -> list[QAction | None]:
    """Pone a cada acción su ícono del tema y devuelve la lista para `barra_integrada`."""
    resultado: list[QAction | None] = []
    for entrada in entradas:
        if entrada is None:
            resultado.append(None)
            continue
        accion, nombre = entrada
        accion.setIcon(icono(nombre))
        resultado.append(accion)
    return resultado


def consejo_con_atajo(accion: QAction) -> None:
    """En una barra de solo íconos, el consejo dice el nombre y el atajo si no los decía."""
    texto = accion.text().rstrip(".")
    atajo = accion.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
    if accion.toolTip() in (accion.text(), texto):
        accion.setToolTip(f"{texto} ({atajo})" if atajo else texto)


def _motivo(exc: OSError) -> str:
    """El texto del sistema llega en inglés; los casos habituales se dicen en español."""
    if isinstance(exc, PermissionError):
        return "no hay permiso o el archivo está abierto en otro programa"
    if exc.errno == errno.ENOSPC:
        return "no queda espacio en el disco"
    return str(exc.strerror or exc)


class Tool(QWidget):
    """Un modo del espacio de trabajo. La ventana lo muestra y escucha sus mensajes (spec 10.3).

    Contrato público que usa la ventana (y nada más de la herramienta):

    - `id`, `nombre`, señales `mensaje` (texto para la barra de estado) y `estado_cambio`.
    - Documento: `abrir_documento(doc)`, `cambiar_documento(doc, matriz)`, `liberar_documento()`,
      `liberar_caches()` y `cambios_sin_exportar()`.
    - Trabajo en segundo plano: `ocupado`, `cancelable`, `cancelar_trabajo()` y `detener()` al
      cerrar.
    - Acciones: `acciones_comunes()`, `barra_integrada()`, `integrar()`, `exportar_dialogo()`,
      `puede_exportar`, y el deshacer propio del modo: `puede_deshacer_propio(rehacer)`,
      `deshacer()` y `rehacer()`.
    """

    id: str = ""
    nombre: str = ""
    icono_estandar = QStyle.StandardPixmap.SP_FileIcon
    titulo_abrir = "Abrir imagen"
    contexto_atajos: Qt.ShortcutContext | None = None
    """Contexto de los atajos de sus acciones; None deja el de Qt (la ventana)."""
    mensaje = Signal(str)
    # La herramienta pasó a estar ocupada o libre: la ventana habilita o deshabilita lo común.
    estado_cambio = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ultimo_mensaje = ""
        # Hay un trabajo en segundo plano (preparar la imagen, exportar): lo común se deshabilita.
        self.ocupado = False
        self._trabajo = 0
        self._cancelable = False
        self._cancelacion: threading.Event | None = None
        # Respuesta al aviso de baja resolución: True exporta igual. Las pruebas la fijan.
        self.responder_resolucion: Callable[[str], bool] | None = None
        # Respuesta a "ese archivo ya existe" cuando la ruta final no es la elegida en el diálogo.
        self.responder_sobrescribir: Callable[[Path], bool] | None = None

    def icono(self) -> QIcon:
        return self.style().standardIcon(self.icono_estandar)

    def _accion(self, texto: str, atajos: list[str], funcion, marcable: bool = False) -> QAction:
        """Acción con sus atajos, agregada a la herramienta."""
        accion = QAction(texto, self)
        accion.setShortcuts([QKeySequence(a) for a in atajos])
        if self.contexto_atajos is not None:
            accion.setShortcutContext(self.contexto_atajos)
        accion.setCheckable(marcable)
        accion.triggered.connect(funcion)
        self.addAction(accion)
        return accion

    # --- abrir (también al soltar un archivo cuando la herramienta va sola) ---

    def abrir(self, ruta: str | Path) -> bool:
        try:
            doc = load_image(ruta)
        except ImageLoadError as exc:
            self.informar(str(exc))
            return False
        return self.abrir_documento(doc)

    def _abrir_dialogo(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(self, self.titulo_abrir, "", FILTRO_IMAGENES)
        if ruta:
            self.abrir(Path(ruta))

    def dragEnterEvent(self, evento) -> None:
        if evento.mimeData().hasUrls():
            evento.acceptProposedAction()

    def dropEvent(self, evento) -> None:
        rutas = [Path(url.toLocalFile()) for url in evento.mimeData().urls() if url.isLocalFile()]
        if rutas:
            self.abrir(rutas[0])

    def informar(self, texto: str) -> None:
        self.ultimo_mensaje = texto
        self.mensaje.emit(texto)

    def confirmar_resolucion(self, tamano_px: tuple[int, int], ancho_pulgadas: float) -> bool:
        """Antes de exportar: si la imagen queda bajo 150 DPI reales, pregunta (spec 12.2)."""
        texto = aviso_resolucion(dpi_reales(tamano_px[0], ancho_pulgadas), tamano_px)
        if texto is None:
            return True
        if self.responder_resolucion is not None:
            return self.responder_resolucion(texto)
        caja = QMessageBox(QMessageBox.Icon.Warning, "Exportar", texto, parent=self)
        exportar = caja.addButton("Exportar igual", QMessageBox.ButtonRole.AcceptRole)
        caja.setDefaultButton(caja.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole))
        caja.exec()
        return caja.clickedButton() is exportar

    def confirmar_ruta(self, pedida: str | Path, formato: str) -> Path | None:
        """La ruta que se escribirá para ese formato, o None si la persona no quiere reemplazarla.

        El diálogo de guardar ya confirmó la ruta que eligió la persona; si al agregar o corregir
        la extensión resulta otra que ya existe, esa no la confirmó nadie y se pregunta.
        """
        definitiva = ruta_definitiva(pedida, formato)
        if definitiva == Path(pedida) or not definitiva.exists():
            return definitiva
        if (self.responder_sobrescribir or self._preguntar_sobrescribir)(definitiva):
            return definitiva
        self.informar("Exportación cancelada")
        return None

    def _preguntar_sobrescribir(self, ruta: Path) -> bool:
        respuesta = QMessageBox.question(
            self, "Exportar", f"{ruta.name} ya existe en esa carpeta. ¿Reemplazarlo?"
        )
        return respuesta == QMessageBox.StandardButton.Yes

    def escribir_archivo(self, ruta: str | Path, escribir: Callable[[], Path]) -> Path | None:
        """Ejecuta `escribir`; si el sistema rechaza el archivo lo avisa y devuelve None.

        Sin esto, un archivo de solo lectura, abierto en otro programa o un disco lleno lanzan
        OSError en el hilo de la interfaz y, en el ejecutable sin consola, el error se pierde: la
        persona creería que se exportó.
        """
        try:
            return escribir()
        except ExportacionCancelada:
            self.informar("Exportación cancelada")
            return None
        except OSError as exc:
            self.avisar_error_de_escritura(ruta, exc)
            return None

    def avisar_error_de_escritura(self, ruta: str | Path, exc: OSError) -> None:
        self.informar(f"No se pudo guardar {Path(ruta).name}: {_motivo(exc)}")

    def cambios_sin_exportar(self) -> str | None:
        """Lo que se perdería al abrir otra imagen o cerrar, dicho para la persona; None si nada.

        La ventana lo junta de todas las herramientas antes de reemplazar el documento.
        """
        return None

    def liberar_documento(self) -> None:
        """Suelta la imagen y todo lo calculado sobre ella: la ventana abrió otra (spec 10.4)."""

    def liberar_caches(self) -> int:
        """Suelta lo calculado que se puede rehacer, sin cambiar lo que se ve; devuelve los bytes."""
        return 0

    # --- trabajo en segundo plano ---

    def _actualizar_estado(self) -> None:
        """Habilita o deshabilita los controles según el estado; cada herramienta lo redefine."""

    def en_segundo_plano(
        self,
        mensaje: str,
        funcion: Callable,
        *args,
        al_terminar: Callable[[object], None],
        al_fallar: Callable[[str], None] | None = None,
        al_avanzar: Callable[[object], None] | None = None,
        cancelable: bool = False,
    ) -> int:
        """Corre `funcion(*args)` en otro hilo con la herramienta ocupada y devuelve su número.

        Solo cuenta el último trabajo: si mientras tanto se lanza otro, se cancela o se suelta el
        documento, el resultado del anterior se descarta sin tocar nada. Esc cancela solo los
        trabajos `cancelable` (exportar, cambiar el ancho); preparar la imagen de un modo no se
        cancela, porque el modo quedaría sin imagen.
        """
        self._trabajo += 1
        numero = self._trabajo
        self._cancelable = cancelable
        self.ocupado = True
        if mensaje:
            self.informar(mensaje)
        self._actualizar_estado()
        self.estado_cambio.emit()

        def vigente() -> bool:
            return isValid(self) and numero == self._trabajo

        def terminar(resultado) -> None:
            if not vigente():
                return
            self._desocupar()
            al_terminar(resultado)

        def fallar(texto: str) -> None:
            if not vigente():
                return
            self._desocupar()
            if al_fallar is not None:
                al_fallar(texto)
            else:
                self.informar(f"Error: {texto}")

        avanzar = None
        if al_avanzar is not None:
            avanzar = lambda dato: vigente() and al_avanzar(dato)  # noqa: E731
        ejecutar(funcion, *args, al_terminar=terminar, al_fallar=fallar, al_avanzar=avanzar)
        return numero

    def _desocupar(self) -> None:
        self.ocupado = False
        self._cancelable = False
        self._cancelacion = None
        self._actualizar_estado()
        self.estado_cambio.emit()

    def descartar_trabajo(self) -> None:
        """El resultado del trabajo en curso ya no sirve (por ejemplo, se soltó el documento)."""
        if self.ocupado:
            self._trabajo += 1
            self._desocupar()

    @property
    def cancelable(self) -> bool:
        """Hay un trabajo en curso que Esc puede cancelar (exportar, cambiar el ancho)."""
        return self.ocupado and self._cancelable

    def cancelar_trabajo(self) -> bool:
        """Cancela el trabajo en curso (Esc). Una exportación cancelada no toca el destino."""
        if not self.ocupado or not self._cancelable:
            return False
        if self._cancelacion is not None:
            self._cancelacion.set()
        self.descartar_trabajo()
        self.informar("Cancelado")
        return True

    def exportar_en_hilo(
        self,
        ruta: str | Path,
        escribir: Callable[[Callable[[], bool], Callable[[str], None]], Path],
        al_exportar: Callable[[Path], None],
    ) -> int:
        """Exporta en otro hilo: `escribir(cancelado, reportar)` devuelve la ruta escrita.

        Los fallos del sistema se avisan como en escribir_archivo; cancelar (Esc) deja el destino
        como estaba gracias al guardado atómico.
        """
        nombre = Path(ruta).name
        cancelacion = threading.Event()

        def trabajo(reportar):
            try:
                return escribir(cancelacion.is_set, reportar)
            except (OSError, ExportacionCancelada) as exc:  # se avisa en el hilo principal
                return exc

        def listo(resultado) -> None:
            if isinstance(resultado, ExportacionCancelada):
                self.informar("Exportación cancelada")
            elif isinstance(resultado, OSError):
                self.avisar_error_de_escritura(ruta, resultado)
            elif resultado is not None:
                al_exportar(resultado)

        numero = self.en_segundo_plano(
            f"Exportando {nombre}...", trabajo, al_terminar=listo,
            al_avanzar=lambda texto: self.informar(f"Exportando {nombre}: {texto}..."), cancelable=True,
        )
        self._cancelacion = cancelacion
        return numero

    def abrir_documento(self, doc) -> bool:
        """Abre un `ImageDoc` en memoria (spec-editar 3.6). Las herramientas que lo admiten lo redefinen."""
        return False

    def cambiar_documento(self, doc, matriz) -> bool:
        """La imagen del documento cambió de paso; `matriz` lleva píxeles nuevos a los anteriores.
        Sin nada que conservar entre pasos, es abrir la imagen nueva."""
        return self.abrir_documento(doc)

    def exportar_dialogo(self) -> None:
        """Lo que hace Exportar en la barra de la ventana con este modo activo (spec 10.4)."""

    def acciones_exportar(self) -> list[QAction]:
        return []

    @property
    def puede_exportar(self) -> bool:
        return any(accion.isEnabled() for accion in self.acciones_exportar())

    def puede_deshacer_propio(self, rehacer: bool = False) -> bool:
        """Deshacer actúa primero sobre lo propio del modo (los trazos de Semitonos, spec 10.4)."""
        return False

    def deshacer(self) -> None:
        """Deshace lo propio del modo."""

    def rehacer(self) -> None:
        """Rehace lo propio del modo."""

    def acciones_comunes(self) -> list[QAction]:
        """Acciones que en el espacio de trabajo hace la ventana: abrir, pegar, exportar, deshacer."""
        return []

    def barra_integrada(self) -> list[QAction | None]:
        """Lo que queda en la barra propia dentro del espacio de trabajo; None es un separador."""
        return []

    def integrar(self) -> None:
        """Pasa a ser un modo del espacio de trabajo (spec 10.3).

        La ventana abre, pega, exporta, deshace y recibe los archivos soltados, así que las acciones
        comunes pierden sus atajos y la barra propia queda solo con lo de este modo.
        """
        self.setAcceptDrops(False)
        for accion in self.acciones_comunes():
            accion.setShortcuts([])
        barra = getattr(self, "barra", None)
        if barra is None:
            return
        barra.clear()
        # Barra de solo íconos sobre la imagen (spec 11.4).
        barra.setObjectName("barraLienzo")
        barra.setMovable(False)
        barra.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        barra.setIconSize(QSize(LADO_ICONO_BARRA, LADO_ICONO_BARRA))
        for accion in self.barra_integrada():
            if accion is None:
                barra.addSeparator()
            else:
                consejo_con_atajo(accion)
                barra.addAction(accion)

    def detener(self) -> None:
        """Pide cancelar el trabajo en curso antes de cerrar la ventana."""
