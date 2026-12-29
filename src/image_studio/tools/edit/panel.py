"""Herramienta Editar: recortar, tono y saturación, tamaño, quitar fondo y mejorar, con historial (spec-editar)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QBrush, QColor, QImage
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QStyle,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from image_studio.core.brush import Modo, Rect
from image_studio.core.edit.hue_saturation import gama_de, hue_saturation
from image_studio.core.edit.resize import scale_matrix
from image_studio.core.edit.settings import (
    TRANSICION,
    CropSettings,
    Gama,
    HueSaturationSettings,
    ResizeSettings,
    Unidad,
    desde_px,
)
from image_studio.core.export import ExportSettings, describir_tamano
from image_studio.core.image_io import ImageDoc, ImageLoadError, load_image, tamano_imagen
from image_studio.core.revision_dtf import detectar_tablero
from image_studio.engines.matting_classic import ClassicMatter
from image_studio.pipeline.edit_session import EditDocSession, Paso
from image_studio.pipeline.preferencias import Preferencias
from image_studio.pipeline.presets_store import PresetStore
from image_studio.pipeline.remover_cache import RemoverCache
from image_studio.pipeline.session import EditSession, Pincel
from image_studio.pipeline.settings import PRESETS, PipelineSettings
from image_studio.tools.base import PIXELES_EN_HILO, Tool, con_iconos
from image_studio.ui.tema import BLANCO, icono
from image_studio.tools.edit.controles import NOMBRES_GAMA, PanelRecorte, PanelTamano, PanelTono
from image_studio.tools.edit.panel_mejorar import PanelMejorar
from image_studio.tools.edit.quitar_fondo import PRESET_INICIAL, PanelQuitarFondo
from image_studio.tools.edit.recortar import RecorteInteraccion
from image_studio.ui.calculo_en_vivo import CalculoEnVivo
from image_studio.ui.canvas.comparador import Comparador
from image_studio.ui.canvas.interaccion import InteraccionLienzo
from image_studio.ui.canvas.revision import RevisionDtf
from image_studio.ui.canvas.superposicion import Rotulo
from image_studio.ui.canvas.view import CanvasView
from image_studio.ui.export_dialog import ExportDialog
from image_studio.ui.preset_dialog import PresetDialog
from image_studio.ui.qt_image import RgbaBuffer, copiar_rgba, qimage_to_arrays, rgba
from image_studio.workers.mejorar import ResultadoMejora, trabajo_mejorar
from image_studio.workers.tasks import ejecutar

ESPERA_COMPLETO_MS = 300
PROXY_PIXELES = 1_500_000  # toda la imagen a la vista: se ve a lo sumo al tamaño del lienzo
MODOS = ("recortar", "tono", "tamano", "quitar_fondo", "mejorar")
NOMBRES_MODO = {
    "recortar": "Recortar", "tono": "Tono y saturación", "tamano": "Tamaño de imagen", "quitar_fondo": "Quitar fondo",
    "mejorar": "Mejorar imagen",
}
ATAJOS_MODO = {"recortar": "C", "tono": "Ctrl+U", "tamano": "Ctrl+Alt+I", "quitar_fondo": "Ctrl+R", "mejorar": "Ctrl+M"}
PIXELES_APLICAR_EN_HILO = PIXELES_EN_HILO
"""Desde este tamaño, de la imagen o del resultado, aplicar un ajuste corre en segundo plano."""
BYTES_VISTA = 8  # los dos buffers RGBA de la vista (antes y después) por píxel

# Pinceles del modo Quitar fondo: nombre, texto, atajo y modo del pincel (None: mover la vista).
PINCELES = (
    ("mover", "Mover", "V", None),
    ("conservar", "Conservar", "A", Modo.CONSERVAR),
    ("borrar", "Borrar", "E", Modo.BORRAR),
    ("refinar", "Refinar borde", "R", Modo.REFINAR),
)
ICONOS_PINCEL = {"mover": "hand-move", "conservar": "brush", "borrar": "eraser", "refinar": "sparkles"}


def _alfa8(alpha: np.ndarray) -> np.ndarray:
    return np.clip(alpha * 255.0 + 0.5, 0, 255).astype(np.uint8)


def matiz_de(rgb) -> float:
    """Matiz HLS (0-360) de un píxel RGB uint8."""
    return float(cv2.cvtColor(np.asarray(rgb, np.float32).reshape(1, 1, 3) / 255.0, cv2.COLOR_RGB2HLS)[0, 0, 0])


def _distancia(a: float, b: float) -> float:
    """b - a en grados, de -180 a 180."""
    return (b - a + 180.0) % 360.0 - 180.0


class TonoInteraccion(InteraccionLienzo):
    """Tono sobre la imagen (spec-editar 3.3).

    Modo "ajustar": presionar elige la gama del píxel y arrastrar en horizontal cambia su saturación;
    con Ctrl, el tono. Modos "tomar", "agregar" y "quitar": cuentagotas del rango de la gama.
    """

    cursor = Qt.CursorShape.CrossCursor

    def __init__(self, herramienta: EditTool):
        super().__init__()
        self.h = herramienta
        self.modo = "ajustar"
        self.rotulo = Rotulo()
        self._inicio: HueSaturationSettings | None = None
        self._gama_inicio = Gama.TODOS
        self._presion = QPointF()
        self._valores = (0.0, 0.0)

    def _pixel(self, punto: QPointF):
        sesion = self.h.sesion
        alto, ancho = sesion.forma
        x, y = int(punto.x()), int(punto.y())
        if not (0 <= x < ancho and 0 <= y < alto):
            return None
        return sesion.rgb[y, x]

    def presionar(self, punto: QPointF, evento) -> bool:
        if evento.button() != Qt.MouseButton.LeftButton or self.h.sesion is None:
            return False
        pixel = self._pixel(punto)
        if pixel is None:
            return False
        panel = self.h.panel_tono
        if self.modo != "ajustar":
            self.h.cuentagotas_tono(self.modo, pixel)
            return False
        self._inicio = panel.ajustes()
        self._gama_inicio = panel.gama
        panel.elegir_gama(gama_de(pixel))
        self._presion = QPointF(punto)
        self._valores = (panel.control_tono.value(), panel.control_saturacion.value())
        self.h._vivo.iniciar_gesto()
        if self.rotulo.scene() is None:
            self.vista.scene().addItem(self.rotulo)
        self.mover(punto, evento)
        return True

    def mover(self, punto: QPointF, evento) -> None:
        if self._inicio is None:
            return
        panel = self.h.panel_tono
        dx = (punto.x() - self._presion.x()) * self.vista.escala / 2.0  # 2 px de pantalla por unidad
        tono, saturacion = self._valores
        nombre = NOMBRES_GAMA[panel.gama]
        if evento.modifiers() & Qt.KeyboardModifier.ControlModifier:
            valor = max(-180.0, min(180.0, round(tono + dx)))
            panel.control_tono.setValue(valor)
            texto = f"{nombre}: tono {valor:+.0f}"
        else:
            valor = max(-100.0, min(100.0, round(saturacion + dx)))
            panel.control_saturacion.setValue(valor)
            texto = f"{nombre}: saturación {valor:+.0f}"
        self.rotulo.set_texto(texto)
        self.rotulo.setPos(punto)
        self.rotulo.show()

    def soltar(self, punto: QPointF, evento) -> None:
        self._terminar()

    def cancelar(self) -> None:
        inicio, gama = self._inicio, self._gama_inicio
        self._terminar()
        if inicio is not None:
            self.h.panel_tono.elegir_gama(gama)
            self.h.panel_tono.fijar_ajustes(inicio)

    def _terminar(self) -> None:
        if self._inicio is not None:
            self.h._vivo.terminar_gesto()
        self._inicio = None
        if self.rotulo.scene() is not None:
            self.rotulo.scene().removeItem(self.rotulo)

    def desactivar(self) -> None:
        self._terminar()
        super().desactivar()


def _cargar_para_editar(ruta: Path):
    """Carga la imagen y prepara lo que Editar necesita para mostrarla, fuera del hilo de la
    interfaz. Un error de lectura se devuelve (no se lanza) para avisarlo en español."""
    try:
        doc = load_image(ruta, extra_por_pixel=BYTES_VISTA)
    except ImageLoadError as exc:
        return exc
    antes = rgba(doc.rgb, doc.alpha)
    return doc, (antes, antes.copy()), detectar_tablero(doc.rgb, doc.alpha)


class EditTool(Tool):
    id = "editar"
    nombre = "Editar"
    icono_estandar = QStyle.StandardPixmap.SP_FileDialogDetailedView
    contexto_atajos = Qt.ShortcutContext.WidgetWithChildrenShortcut
    # El documento cambió: abrir, aplicar o moverse en el historial (espacio de trabajo, spec 10.4).
    documento_cambio = Signal()
    # Se abrió un archivo de disco (no pegado): la ventana lo agrega a recientes.
    archivo_abierto = Signal(object)

    def __init__(self, cache: RemoverCache | None = None, presets: PresetStore | None = None, matter=None,
                 parent=None, preferencias: Preferencias | None = None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._cache = cache if cache is not None else RemoverCache()
        self._presets = presets if presets is not None else PresetStore()
        self._matter = matter if matter is not None else ClassicMatter()
        self.sesion: EditDocSession | None = None
        # Máscara del modo Quitar fondo mientras está activo (spec-editar 8.3); None fuera del modo.
        self.fondo: EditSession | None = None
        self.ocupado = False
        self._inicio_fondo = 0.0
        # Vista previa del modo Mejorar sin aplicar y sus buffers (antes y después).
        self.mejora: ResultadoMejora | None = None
        self._buffers_mejora: tuple[RgbaBuffer, RgbaBuffer] | None = None
        self._comparaba = False
        # Sustituye a tools.mejorar.mejorar; las pruebas la fijan.
        self.funcion_mejora: Callable | None = None
        self._exportacion = ExportSettings()
        self.modo = "recortar"
        self._datos: np.ndarray | None = None
        self._vista: QImage | None = None
        self._antes: RgbaBuffer | None = None
        self._cerrando = False
        self._gen_tono = 0
        self._gen_mostrada = -1
        self.gen_completa = -1
        self.ultimo_tiempo_ms = 0.0
        # Respuesta a "hay un ajuste sin aplicar": "aplicar", "descartar" o "cancelar". Las pruebas la fijan.
        self.responder_pendiente: Callable[[str], str] | None = None
        # Respuesta a "el fondo parece un tablero dibujado": True lo quita (spec 12.3). Las pruebas la fijan.
        self.responder_tablero: Callable[[], bool] | None = None
        # Respuesta a "hay cambios sin exportar": True los descarta. Las pruebas la fijan.
        self.responder_descartar: Callable[[str], bool] | None = None
        # Cambios de otras herramientas que se pierden con el documento (la ventana lo fija).
        self.otros_cambios: Callable[[], list[str]] | None = None
        self.ultimo_aviso_descarte = ""
        # Paso del historial que coincide con lo último exportado (o con lo abierto).
        self._paso_exportado: object | None = None
        self._vivo = CalculoEnVivo(self._lanzar_parcial, self._lanzar_completo, ESPERA_COMPLETO_MS, self)

        self.barra = QToolBar("Editar")
        self.lienzo = CanvasView(self)
        self.lienzo.trazo_inicio.connect(self._trazo_inicio)
        self.lienzo.trazo_mueve.connect(self._trazo_mueve)
        self.lienzo.trazo_fin.connect(self._trazo_fin)
        self.recorte = RecorteInteraccion(self._recorte_cambio, self.aplicar)
        self.recorte.al_terminar_enderezar = lambda: self.panel_recorte.boton_enderezar.setChecked(False)
        self.tono = TonoInteraccion(self)
        self.comparador = Comparador(self.lienzo)
        # Revisiones de halo y de líneas finas (spec 12.4 y 12.5).
        self.revision = RevisionDtf(self.lienzo, preferencias, con_halo=True, parent=self)
        self.revision.fuente_halo = self._datos_revision
        self.revision.fuente_finos = self._datos_finos
        self.revision.cambio.connect(lambda texto: texto and self.informar(texto))

        self.panel_recorte = PanelRecorte()
        self.panel_tono = PanelTono()
        self.panel_tamano = PanelTamano()
        self.panel_fondo = PanelQuitarFondo()
        self.panel_fondo.recargar_presets(self._presets, PRESET_INICIAL)
        self.panel_mejorar = PanelMejorar()
        self.pila = QStackedWidget()
        paneles = (self.panel_recorte, self.panel_tono, self.panel_tamano, self.panel_fondo, self.panel_mejorar)
        for panel in paneles:
            desplazable = QScrollArea()
            desplazable.setWidgetResizable(True)
            desplazable.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            desplazable.setWidget(panel)
            self.pila.addWidget(desplazable)
        self.titulo_modo = QLabel()
        self.titulo_modo.setObjectName("tituloModo")
        self.boton_aplicar = QPushButton("Aplicar")
        self.boton_aplicar.setToolTip("Aplicar (Enter)")
        self.boton_aplicar.setDefault(True)
        self.boton_cancelar = QPushButton("Cancelar")
        self.boton_cancelar.setToolTip("Cancelar (Esc)")
        self.boton_aplicar.clicked.connect(self.aplicar)
        self.boton_cancelar.clicked.connect(self.cancelar)
        botones = QHBoxLayout()
        botones.addWidget(self.boton_cancelar)
        botones.addWidget(self.boton_aplicar)
        self.historial = QListWidget()
        self.historial.itemClicked.connect(lambda item: self.ir_a(self.historial.row(item)))

        arriba = QWidget()
        columna = QVBoxLayout(arriba)
        columna.setContentsMargins(0, 0, 0, 0)
        columna.addWidget(self.titulo_modo)
        columna.addWidget(self.pila, 1)
        columna.addLayout(botones)
        abajo = QWidget()
        columna = QVBoxLayout(abajo)
        columna.setContentsMargins(0, 0, 0, 0)
        columna.addWidget(QLabel("Historial"))
        columna.addWidget(self.historial)
        self._caja_historial = abajo
        lateral = QSplitter(Qt.Orientation.Vertical)
        lateral.addWidget(arriba)
        lateral.addWidget(abajo)
        lateral.setStretchFactor(0, 4)
        lateral.setStretchFactor(1, 1)
        lateral.setFixedWidth(440)

        derecha = QVBoxLayout()
        derecha.setContentsMargins(0, 0, 0, 0)
        derecha.addWidget(self.barra)
        derecha.addWidget(self.lienzo, 1)
        self.etiqueta_estado = QLabel()
        self.etiqueta_estado.setContentsMargins(6, 2, 6, 2)
        derecha.addWidget(self.etiqueta_estado)
        diseno = QHBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        diseno.addWidget(lateral)
        diseno.addLayout(derecha, 1)

        self._crear_barra()
        self.panel_recorte.cambiado.connect(self._campos_recorte)
        self.panel_recorte.enderezar.connect(self._enderezar)
        self.panel_tono.cambiado.connect(self._tono_cambiado)
        self.panel_tono.herramienta_imagen.connect(self._herramienta_tono)
        self.panel_tamano.cambiado.connect(self._actualizar_estado)
        self.panel_mejorar.previsualizar.connect(self.previsualizar_mejora)
        self.panel_mejorar.cambiado.connect(self._ajustes_mejora)
        self.panel_fondo.quitar.connect(self.quitar_fondo)
        self.panel_fondo.guardar_preset.connect(self._guardar_preset_dialogo)
        self.panel_fondo.borrar_preset.connect(lambda: self.borrar_preset(self.panel_fondo.combo_preset.currentText()))
        self.panel_fondo.spin_radio.valueChanged.connect(lambda *_: self._actualizar_estado())
        self.elegir_modo("recortar")
        self.informar("Abre una imagen (Ctrl+O) o arrástrala aquí")

    # --- interfaz ---

    def _crear_barra(self) -> None:
        self.accion_abrir = self._accion("Abrir...", ["Ctrl+O"], lambda *_: self._abrir_dialogo())
        self.accion_pegar = self._accion("Pegar", ["Ctrl+V"], lambda *_: self.pegar())
        self.accion_pegar.setToolTip("Pegar una imagen del portapapeles (Ctrl+V)")
        self.accion_exportar = self._accion("Exportar...", ["Ctrl+Shift+S"], lambda *_: self.exportar_dialogo())
        self.accion_deshacer = self._accion("Deshacer", ["Ctrl+Z"], lambda *_: self.deshacer())
        self.accion_rehacer = self._accion("Rehacer", ["Ctrl+Y", "Ctrl+Shift+Z"], lambda *_: self.rehacer())
        self.accion_aplicar = self._accion("Aplicar", ["Return", "Enter"], lambda *_: self.aplicar())
        self.accion_cancelar = self._accion("Cancelar", ["Esc"], lambda *_: self._escape())
        grupo = QActionGroup(self)
        self.acciones_modo: dict[str, QAction] = {}
        for modo in MODOS:
            atajo = ATAJOS_MODO[modo]
            accion = self._accion(NOMBRES_MODO[modo], [atajo], lambda *_, m=modo: self._accion_modo(m), marcable=True)
            accion.setToolTip(f"{NOMBRES_MODO[modo]} ({atajo})")
            grupo.addAction(accion)
            self.acciones_modo[modo] = accion
        self.accion_comparar = self._accion("Comparar", ["K"], lambda *_: None, marcable=True)
        self.accion_comparar.setToolTip("Comparar (K): original a la izquierda de la línea, ajuste a la derecha")
        self.accion_comparar.toggled.connect(self.comparador.activar)
        pinceles = QActionGroup(self)
        self.acciones_pincel: dict[str, QAction] = {}
        self._modos_pincel: dict[str, Modo | None] = {}
        for nombre, texto, atajo, modo in PINCELES:
            accion = self._accion(texto, [atajo], lambda *_: self._actualizar_estado(), marcable=True)
            accion.setToolTip(f"{texto} ({atajo})")
            accion.setIcon(icono(ICONOS_PINCEL[nombre], marcado=BLANCO))
            pinceles.addAction(accion)
            self.acciones_pincel[nombre] = accion
            self._modos_pincel[nombre] = modo
        self.acciones_pincel["mover"].setChecked(True)
        self.panel_fondo.poner_pinceles(list(self.acciones_pincel.values()))
        self.accion_original = self._accion("Ver original", ["B"], lambda *_: None, marcable=True)
        self.accion_original.setToolTip("Ver original (B): la imagen sin la máscara")
        self.accion_original.setIcon(icono("eye", marcado=BLANCO))
        self.accion_original.toggled.connect(lambda marcado: self.lienzo.capa.set_show_before(marcado))
        self.panel_fondo.fila_pinceles.addSpacing(8)
        boton = QToolButton()
        boton.setDefaultAction(self.accion_original)
        self.panel_fondo.fila_pinceles.addWidget(boton)
        self.accion_ajustar = self._accion("Ajustar", ["Ctrl+0"], lambda *_: self.lienzo.ajustar())
        self.accion_100 = self._accion("100%", ["Ctrl+1"], lambda *_: self.lienzo.zoom_real())

        barra = self.barra
        barra.setMovable(False)
        barra.addAction(self.accion_abrir)
        barra.addAction(self.accion_pegar)
        barra.addAction(self.accion_exportar)
        barra.addSeparator()
        barra.addAction(self.accion_deshacer)
        barra.addAction(self.accion_rehacer)
        barra.addSeparator()
        for accion in self.acciones_modo.values():
            barra.addAction(accion)
        barra.addSeparator()
        for accion in (self.accion_comparar, self.accion_ajustar, self.accion_100):
            barra.addAction(accion)

    # --- espacio de trabajo (spec 10.3) ---

    def acciones_comunes(self) -> list[QAction]:
        return [
            self.accion_abrir, self.accion_pegar, self.accion_exportar, self.accion_deshacer,
            self.accion_rehacer, *self.acciones_modo.values(),
        ]

    def barra_integrada(self) -> list[QAction | None]:
        return con_iconos([
            (self.accion_comparar, "columns-2"), None,
            (self.revision.accion_halo, "blur"), (self.revision.accion_finos, "ruler-measure"), None,
            (self.accion_ajustar, "maximize"), (self.accion_100, "zoom-reset"),
        ])

    def integrar(self) -> None:
        """Los modos, el historial y las acciones comunes pasan a la ventana."""
        super().integrar()
        self._caja_historial.hide()

    def resolver_pendiente(self, seguir: Callable[[], None] | None = None) -> bool:
        """Antes de dejar el modo: si hay un ajuste sin aplicar, pregunta si aplicarlo o descartarlo.

        Devuelve True si ya se puede dejar el modo y False si la persona cancela, hay una tarea en
        curso o el ajuste no se pudo aplicar. Con imágenes grandes aplicar corre en segundo plano:
        también devuelve False y llama a `seguir` cuando el ajuste quedó aplicado.
        """
        if self.ocupado:
            self.informar("Espera a que termine la tarea en curso")
            return False
        if not self.hay_pendiente:
            return True
        respuesta = (self.responder_pendiente or self._preguntar_pendiente)(self.modo)
        if respuesta == "aplicar":
            if not self._aplicar(seguir) and self.hay_pendiente:
                return False
            return not self.ocupado
        if respuesta == "descartar":
            self.cancelar()
            return True
        return False

    # --- documento ---

    def abrir(self, ruta: str | Path) -> bool:
        if self.ocupado:
            self.informar("Espera a que termine la tarea en curso")
            return False
        if not self.confirmar_descarte():
            return False
        ruta = Path(ruta)
        tamano = tamano_imagen(ruta)
        if tamano is None or tamano[0] * tamano[1] < PIXELES_EN_HILO:
            try:
                doc = load_image(ruta, extra_por_pixel=BYTES_VISTA)
            except ImageLoadError as exc:
                self.informar(str(exc))
                return False
            if not self.abrir_documento(doc):
                return False
            self.archivo_abierto.emit(ruta)
            return True
        # Decodificar, preparar la vista y buscar el tablero tardan segundos con 48 MP: otro hilo.
        self._ocupar(f"Abriendo {ruta.name}...")
        ejecutar(
            _cargar_para_editar, ruta,
            al_terminar=lambda resultado: self._cargado(ruta, resultado),
            al_fallar=self._tarea_fallida,
        )
        return True

    def _cargado(self, ruta: Path, resultado) -> None:
        if not isValid(self.lienzo):
            return
        self._liberar()
        if isinstance(resultado, ImageLoadError):
            self.informar(str(resultado))
            return
        doc, vista, tablero = resultado
        if self.abrir_documento(doc, vista, tablero):
            self.archivo_abierto.emit(ruta)

    def abrir_documento(self, doc: ImageDoc, vista=None, tablero=False) -> bool:
        """`vista` (antes y después en RGBA) y `tablero` llegan ya calculados al abrir en segundo
        plano; `tablero` False significa sin revisar."""
        if self.ocupado:
            self.informar("Espera a que termine la tarea en curso")
            return False
        self._vivo.detener()
        self.sesion = EditDocSession(doc)
        self._paso_exportado = self.sesion.actual
        self._documento_cambiado(nuevo=True, vista=vista)
        self.informar(f"{doc.path.name}: {doc.size[0]}x{doc.size[1]}")
        self._revisar_tablero(tablero)
        return True

    def _revisar_tablero(self, tablero=False) -> None:
        """Al abrir o pegar: si el fondo es un tablero dibujado, ofrece quitarlo (spec 12.3)."""
        if tablero is False:
            tablero = detectar_tablero(self.sesion.rgb, self.sesion.alpha)
        if tablero is None or not (self.responder_tablero or self._preguntar_tablero)():
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.sesion.quitar_tablero(tablero)
        finally:
            QApplication.restoreOverrideCursor()
        self._documento_cambiado()
        self.informar("Tablero quitado: el fondo ahora es transparente. Deshacer (Ctrl+Z) lo restaura")

    def _preguntar_tablero(self) -> bool:
        caja = QMessageBox(
            QMessageBox.Icon.Question, "Tablero dibujado",
            "El fondo parece un tablero de transparencia dibujado en la imagen, no transparencia real. "
            "Se imprimiría.",
            parent=self,
        )
        quitar = caja.addButton("Quitar tablero", QMessageBox.ButtonRole.AcceptRole)
        caja.addButton("Dejar así", QMessageBox.ButtonRole.RejectRole)
        caja.setDefaultButton(quitar)
        caja.exec()
        return caja.clickedButton() is quitar

    def pegar(self) -> bool:
        imagen = QApplication.clipboard().image()
        if imagen.isNull():
            self.informar("El portapapeles no tiene una imagen")
            return False
        if self.ocupado:
            self.informar("Espera a que termine la tarea en curso")
            return False
        if not self.confirmar_descarte():
            return False
        rgb, alfa = qimage_to_arrays(imagen)
        return self.abrir_documento(ImageDoc(Path("portapapeles.png"), rgb, alfa, None, None))

    def _documento_cambiado(self, nuevo: bool = False, vista=None) -> None:
        """La imagen actual cambió (abrir, aplicar o moverse en el historial): buffers y paneles."""
        self._descartar_mejora()
        forma_anterior = None if self._datos is None else self._datos.shape[:2]
        self._preparar_buffers(ajustar=nuevo or forma_anterior != self.sesion.forma, vista=vista)
        self._reiniciar_modos()
        self._llenar_historial()
        self._actualizar_estado()
        self._refrescar_revision()
        self.documento_cambio.emit()

    def _preparar_buffers(self, ajustar: bool, vista=None) -> None:
        """`vista` es (antes, después) en RGBA ya preparados en otro hilo; sin ella se calculan."""
        sesion = self.sesion
        alto, ancho = sesion.forma
        if vista is None:
            # Con el mismo tamaño se escribe sobre los buffers que hay: pedir memoria nueva (192 MB
            # con 24 MP) cuesta tanto como llenarla.
            mismo = self._antes is not None and self._datos.shape[:2] == self._antes.datos.shape[:2] == (alto, ancho)
            antes = rgba(sesion.rgb, sesion.alpha, self._antes.datos if mismo else None)
            vista = antes, copiar_rgba(antes, self._datos if mismo else None)
        self._antes = RgbaBuffer(None, None, vista[0])
        self._datos = vista[1]
        self._vista = QImage(self._datos.data, ancho, alto, ancho * 4, QImage.Format.Format_RGBA8888)
        self._gen_tono += 1
        self._gen_mostrada = self._gen_tono
        self.gen_completa = self._gen_tono
        if ajustar:
            self.lienzo.set_images(self._vista, self._antes.imagen)
        else:
            self.lienzo.capa.set_images(self._vista, self._antes.imagen)
        self.lienzo.capa.setRotation(0.0)
        if self.accion_comparar.isChecked():
            self.comparador.activar(True)

    def _reiniciar_modos(self) -> None:
        alto, ancho = self.sesion.forma
        self.panel_recorte.reiniciar()
        self.recorte.proporcion = None
        self.recorte.enderezando = False
        self.recorte.reiniciar(ancho, alto)
        self._recorte_cambio()
        self.panel_tono.reiniciar()
        self.panel_tamano.cargar(ancho, alto, self.sesion.dpi)
        self._descartar_mejora()
        self.panel_mejorar.cargar(ancho, alto)
        # La máscara del modo parte siempre de la imagen actual del documento.
        self.fondo = EditSession(self.sesion.documento_compartido()) if self.modo == "quitar_fondo" else None

    def _llenar_historial(self) -> None:
        self.historial.clear()
        for i, paso in enumerate(self.sesion.pasos):
            item = QListWidgetItem(paso.nombre)
            if i > self.sesion.indice:
                item.setForeground(QBrush(QColor(140, 140, 140)))
            self.historial.addItem(item)
        self.historial.setCurrentRow(self.sesion.indice)

    # --- modos ---

    def _accion_modo(self, modo: str) -> None:
        # Ctrl+R dentro del modo Quitar fondo ejecuta el quitado, como el botón del panel.
        if modo == "quitar_fondo" and self.modo == "quitar_fondo":
            self.acciones_modo[modo].setChecked(True)
            self.quitar_fondo()
            return
        self.pedir_modo(modo)

    def pedir_modo(self, modo: str, seguir: Callable[[], None] | None = None) -> bool:
        """Cambia de modo; si hay un ajuste sin aplicar, pregunta si aplicarlo o descartarlo.

        Devuelve True si ya cambió. Si el ajuste se aplica en segundo plano devuelve False, y al
        terminar cambia de modo y llama a `seguir`.
        """
        if self.ocupado:
            self.acciones_modo[self.modo].setChecked(True)
            self.informar("Espera a que termine la tarea en curso")
            return False
        if modo == self.modo:
            self.acciones_modo[modo].setChecked(True)
            return True

        def al_aplicar() -> None:
            self.elegir_modo(modo)
            if seguir is not None:
                seguir()

        if not self.resolver_pendiente(al_aplicar):
            self.acciones_modo[self.modo].setChecked(True)
            return False
        self.elegir_modo(modo)
        return True

    @property
    def hay_sin_exportar(self) -> bool:
        """Un ajuste sin aplicar o un historial distinto de lo último exportado (o abierto).

        Deshacer hasta lo exportado cuenta como sin cambios.
        """
        if self.sesion is None:
            return False
        return self.hay_pendiente or self.sesion.actual is not self._paso_exportado

    def confirmar_descarte(self) -> bool:
        """Antes de reemplazar o cerrar el documento: si hay cambios sin exportar, pregunta.

        Devuelve True si se puede seguir (no hay cambios o la persona los descarta).
        """
        if self.sesion is None:
            return True
        cambios = ["la imagen editada"] if self.hay_sin_exportar else []
        if self.otros_cambios is not None:
            cambios += self.otros_cambios()
        if not cambios:
            return True
        nombre = self.sesion.doc.path.name
        self.ultimo_aviso_descarte = (
            f"{nombre} tiene cambios sin exportar ({', '.join(cambios)}). Si continúas se pierden."
        )
        return (self.responder_descartar or self._preguntar_descartar)(nombre)

    def _preguntar_descartar(self, nombre: str) -> bool:
        caja = QMessageBox(
            QMessageBox.Icon.Warning, "Cambios sin exportar", self.ultimo_aviso_descarte, parent=self,
        )
        descartar = caja.addButton("Descartar cambios", QMessageBox.ButtonRole.DestructiveRole)
        caja.setDefaultButton(caja.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole))
        caja.exec()
        return caja.clickedButton() is descartar

    def _preguntar_pendiente(self, modo: str) -> str:
        caja = QMessageBox(self)
        caja.setWindowTitle("Ajuste sin aplicar")
        caja.setText(f"Hay un ajuste de {NOMBRES_MODO[modo].lower()} sin aplicar.")
        aplicar = caja.addButton("Aplicar", QMessageBox.ButtonRole.AcceptRole)
        descartar = caja.addButton("Descartar", QMessageBox.ButtonRole.DestructiveRole)
        caja.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        caja.exec()
        if caja.clickedButton() is aplicar:
            return "aplicar"
        if caja.clickedButton() is descartar:
            return "descartar"
        return "cancelar"

    def elegir_modo(self, modo: str) -> None:
        if modo == "quitar_fondo" and modo != self.modo:
            self._precargar_motor()
        if modo != self.modo:
            self._descartar_mejora()
        self.modo = modo
        self.fondo = EditSession(self.sesion.documento_compartido()) if modo == "quitar_fondo" and self.sesion else None
        if modo != "quitar_fondo":
            self.accion_original.setChecked(False)
        self.acciones_modo[modo].setChecked(True)
        self.pila.setCurrentIndex(MODOS.index(modo))
        self.titulo_modo.setText(NOMBRES_MODO[modo])
        if modo != "tono":
            for boton in self.panel_tono.botones_imagen.values():
                boton.setChecked(False)
        self._mostrar_actual()
        self._actualizar_estado()
        self._refrescar_revision()

    def _precargar_motor(self) -> None:
        """El modelo se descarga tras un rato sin uso (RemoverCache.liberar): al entrar en Quitar
        fondo se vuelve a cargar en segundo plano, mientras la persona elige el preset."""
        if self._cache.cargado:
            return
        # Un fallo ya queda en el registro (workers.tasks); el recorte vuelve a intentarlo y ahí
        # sí lo muestra.
        ejecutar(self._cache.precargar, al_terminar=lambda _descripcion: None, al_fallar=lambda _mensaje: None)

    @property
    def hay_pendiente(self) -> bool:
        if self.sesion is None:
            return False
        if self.modo == "recortar":
            alto, ancho = self.sesion.forma
            return (
                self.recorte.rect != QRectF(0, 0, ancho, alto)
                or abs(self.recorte.angulo) > 1e-9
                or self.panel_recorte.medida() is not None
            )
        if self.modo == "tono":
            return not self.panel_tono.ajustes().es_neutro
        if self.modo == "quitar_fondo":
            return self.fondo is not None and (self.fondo.resultado is not None or self.fondo.history.puede_deshacer)
        if self.modo == "mejorar":
            return self.mejora is not None
        return self.panel_tamano.cambia_algo

    def _interaccion(self) -> InteraccionLienzo | None:
        if self.sesion is None:
            return None
        if self.modo == "recortar":
            return self.recorte
        if self.modo == "tono" and self.panel_tono.herramienta_activa():
            return self.tono
        if self.modo == "quitar_fondo" and not self.ocupado and self._modo_pincel() is not None:
            return self.lienzo.pincel
        return None

    # --- aplicar, cancelar e historial ---

    def _confirmar_edicion(self) -> None:
        """Un campo numérico con texto escrito y sin confirmar toma su valor antes de aplicar."""
        foco = QApplication.focusWidget()
        if isinstance(foco, QAbstractSpinBox):
            foco.interpretText()

    def ajustes_recorte(self) -> CropSettings:
        r = self.recorte.rect
        return CropSettings(
            cx=r.center().x(), cy=r.center().y(), ancho=r.width(), alto=r.height(),
            angulo=self.recorte.angulo, medida=self.panel_recorte.medida(),
        )

    def ajustes_tamano(self) -> ResizeSettings:
        ancho, alto = self.panel_tamano.px
        return ResizeSettings(ancho, alto, self.panel_tamano.dpi, self.panel_tamano.remuestrear, self.panel_tamano.metodo)

    def aplicar(self) -> bool:
        """Aplica el ajuste del modo. Con imágenes grandes devuelve True con la tarea en marcha."""
        return self._aplicar()

    def _aplicar(self, seguir: Callable[[], None] | None = None) -> bool:
        """`seguir` se llama solo si se aplica en segundo plano, cuando el paso ya está agregado."""
        if self.sesion is None or self.ocupado:
            return False
        self._confirmar_edicion()
        if not self.hay_pendiente:
            return False
        inicio = time.perf_counter()
        calcular, pixeles = self._calculo_de_aplicar()
        if max(pixeles, self.sesion.forma[0] * self.sesion.forma[1]) >= PIXELES_APLICAR_EN_HILO:
            self._aplicar_en_segundo_plano(calcular, inicio, seguir)
            return True
        try:
            paso = calcular()
        except ValueError as exc:
            self.informar(str(exc))
            return False
        self.sesion.agregar(paso)
        self._aplicado(inicio)
        return True

    def _calculo_de_aplicar(self) -> tuple[Callable[[], Paso], int]:
        """La función que calcula el paso del modo activo, con los ajustes de este momento y sin
        tocar la herramienta, y los píxeles del resultado."""
        sesion = self.sesion
        if self.modo == "recortar":
            recorte = self.ajustes_recorte()
            ancho, alto = recorte.medida_px or (recorte.ancho, recorte.alto)
            return lambda: sesion.paso_recortar(recorte), round(ancho * alto)
        if self.modo == "tono":
            tono = self.panel_tono.ajustes()
            return lambda: sesion.paso_tono(tono), 0
        if self.modo == "quitar_fondo":
            fondo, limpiar = self.fondo, self.panel_fondo.ajustes(self._presets).limpieza_color
            return lambda: sesion.paso_quitar_fondo(*fondo.resultado_final(limpiar)), 0
        if self.modo == "mejorar":
            mejora, (alto, ancho), dpi = self.mejora, sesion.forma, sesion.dpi
            nuevo_alto, nuevo_ancho = mejora.rgb.shape[:2]
            matriz = None
            if (nuevo_ancho, nuevo_alto) != (ancho, alto):
                matriz = scale_matrix((ancho, alto), (nuevo_ancho, nuevo_alto))
            paso = Paso(NOMBRES_MODO["mejorar"], mejora.rgb, mejora.alpha, dpi, matriz)
            return lambda: paso, nuevo_ancho * nuevo_alto
        tamano = self.ajustes_tamano()
        return lambda: sesion.paso_tamano(tamano), tamano.ancho_px * tamano.alto_px

    def _aplicar_en_segundo_plano(self, calcular: Callable[[], Paso], inicio: float, seguir) -> None:
        """Con 24 MP aplicar tarda entre 0,4 y 2 s: el paso y su vista se calculan en un hilo de
        trabajo y se instalan al volver, con el documento ocupado mientras tanto."""

        def trabajo():
            try:
                paso = calcular()
            except ValueError as exc:  # un ajuste que no se puede aplicar: se avisa tal cual
                return exc
            antes = rgba(paso.rgb, paso.alpha)
            return paso, (antes, copiar_rgba(antes))

        self._ocupar(f"Aplicando {NOMBRES_MODO[self.modo].lower()}...")
        ejecutar(
            trabajo,
            al_terminar=lambda resultado: self._paso_calculado(resultado, inicio, seguir),
            al_fallar=self._tarea_fallida,
        )

    def _paso_calculado(self, resultado, inicio: float, seguir) -> None:
        if not isValid(self.lienzo):
            return
        if isinstance(resultado, ValueError):
            self._liberar()
            self.informar(str(resultado))
            return
        paso, vista = resultado
        self.ocupado = False
        self.sesion.agregar(paso)
        self._aplicado(inicio, vista)
        self.estado_cambio.emit()
        if seguir is not None and not self._cerrando:
            seguir()

    def _aplicado(self, inicio: float, vista=None) -> None:
        self._vivo.detener()
        nombre = self.sesion.actual.nombre
        self._documento_cambiado(vista=vista)
        alto, ancho = self.sesion.forma
        texto = f"{nombre}: {ancho}x{alto} px en {(time.perf_counter() - inicio) * 1000:.0f} ms"
        if self.sesion.descartados:
            texto += f". El historial descartó {self.sesion.descartados} pasos viejos por memoria"
        self.informar(texto)

    def cancelar(self) -> None:
        """Descarta el ajuste en curso del modo activo; con Mejorar calculando, lo detiene."""
        if self.cancelar_trabajo():
            return
        if self.sesion is None or self.ocupado:
            return
        self._vivo.detener()
        self._reiniciar_modos()
        self._mostrar_actual()
        self._actualizar_estado()
        self._refrescar_revision()

    def _escape(self) -> None:
        if self.lienzo.cancelar_gesto():
            return
        self.cancelar()

    def deshacer(self) -> None:
        if self.ocupado:
            return
        if self.modo == "quitar_fondo" and self.hay_pendiente and not self.fondo.trazo_abierto:
            self._refrescar_fondo(self.fondo.undo())
            self._actualizar_estado()
            return
        if self.sesion is not None and self.sesion.puede_deshacer:
            self.sesion.deshacer()
            self._documento_cambiado()

    def rehacer(self) -> None:
        if self.ocupado:
            return
        if self.fondo is not None and self.fondo.history.puede_rehacer and not self.fondo.trazo_abierto:
            self._refrescar_fondo(self.fondo.redo())
            self._actualizar_estado()
            return
        if self.sesion is not None and self.sesion.puede_rehacer:
            self.sesion.rehacer()
            self._documento_cambiado()

    def ir_a(self, indice: int) -> None:
        if self.ocupado:
            self.historial.setCurrentRow(self.sesion.indice)
            return
        if self.sesion is not None and indice != self.sesion.indice:
            self.sesion.ir_a(indice)
            self._documento_cambiado()

    # --- recortar ---

    def _recorte_cambio(self) -> None:
        if self.sesion is None:
            return
        alto, ancho = self.sesion.forma
        self.panel_recorte.mostrar_marco(self.recorte.rect, self.recorte.angulo, ancho, alto)
        self._actualizar_estado()

    def _campos_recorte(self) -> None:
        if self.sesion is None:
            return
        alto, ancho = self.sesion.forma
        proporcion = self.panel_recorte.proporcion(ancho, alto)
        rect, angulo = self.panel_recorte.marco_de_campos()
        self.recorte.set_marco(rect, angulo)
        if proporcion is not None or proporcion != self.recorte.proporcion:
            self.recorte.set_proporcion(proporcion)  # avisa con _recorte_cambio
        else:
            self._recorte_cambio()

    def _enderezar(self, activo: bool) -> None:
        self.recorte.enderezando = activo
        if activo:
            self.informar("Traza una línea sobre algo que debería estar horizontal o vertical")

    # --- tono y saturación ---

    def _tono_cambiado(self) -> None:
        if self.sesion is None:
            return
        self._gen_tono += 1
        self._vivo.cambio()
        self._actualizar_estado()

    def _herramienta_tono(self, clave: str) -> None:
        if clave:
            self.tono.modo = clave
        self._actualizar_estado()

    def cuentagotas_tono(self, modo: str, pixel) -> None:
        """Tomar, agregar o quitar el matiz del píxel en el rango de la gama elegida."""
        panel = self.panel_tono
        matiz = matiz_de(pixel)
        if panel.gama is Gama.TODOS:
            gama = gama_de(pixel)
            if gama is Gama.TODOS:
                self.informar("Ese color es casi gris: no tiene un matiz que tomar")
                return
            panel.elegir_gama(gama)
        gama = panel.gama
        centro, ancho = panel.ajustes().rango(gama)
        d = _distancia(centro, matiz)
        if modo == "tomar":
            centro = matiz
        elif modo == "agregar" and abs(d) > ancho:
            exceso = abs(d) - ancho
            centro += np.sign(d) * exceso / 2
            ancho += exceso / 2
        elif modo == "quitar" and abs(d) < ancho + TRANSICION:
            # El borde del lado del clic pasa a dejar el matiz fuera, transición incluida.
            lejos = -ancho if d >= 0 else ancho
            cerca = d - np.sign(d or 1) * (TRANSICION + 1)
            if (cerca - lejos) * (1 if d >= 0 else -1) < 10:
                self.informar("La gama ya es mínima")
                return
            centro += (lejos + cerca) / 2
            ancho = abs(cerca - lejos) / 2
        ajustes = panel.ajustes().con_rango(gama, float(centro) % 360.0, float(min(180.0, max(5.0, ancho))))
        panel.fijar_ajustes(ajustes)

    def rect_visible(self) -> Rect | None:
        return None if self.sesion is None else self.lienzo.rect_visible(self.sesion.forma)

    @property
    def calculando(self) -> bool:
        return self._vivo.ocupado

    @property
    def vista_al_dia(self) -> bool:
        return self.gen_completa == self._gen_tono

    def _lanzar_parcial(self) -> None:
        self._lanzar(self.rect_visible(), completo=False)

    def _lanzar_completo(self) -> None:
        self._lanzar(None, completo=True)

    def _lanzar(self, rect: Rect | None, completo: bool) -> None:
        sesion = self.sesion
        if sesion is None or self.modo != "tono":
            self._vivo.terminado()
            return
        generacion = self._gen_tono
        paso = sesion.actual
        ajustes = self.panel_tono.ajustes()

        def trabajo():
            inicio = time.perf_counter()
            alto, ancho = paso.rgb.shape[:2]
            if rect is not None:
                x0, y0, x1, y1 = rect
                zona, rgb = rect, hue_saturation(paso.rgb[y0:y1, x0:x1], ajustes)
            elif not completo and ancho * alto > PROXY_PIXELES:
                # Toda la imagen a la vista: se calcula reducida y se amplía; al calmarse llega la completa.
                f = (PROXY_PIXELES / (ancho * alto)) ** 0.5
                chico = cv2.resize(paso.rgb, (max(1, round(ancho * f)), max(1, round(alto * f))), interpolation=cv2.INTER_AREA)
                rgb = cv2.resize(hue_saturation(chico, ajustes), (ancho, alto), interpolation=cv2.INTER_LINEAR)
                zona = (0, 0, ancho, alto)
            else:
                zona, rgb = (0, 0, ancho, alto), hue_saturation(paso.rgb, ajustes)
            return generacion, completo, zona, rgb, (time.perf_counter() - inicio) * 1000

        ejecutar(
            trabajo,
            al_terminar=lambda r: self._calculo_listo(sesion, paso, *r),
            al_fallar=self._calculo_fallido,
        )

    def _calculo_listo(self, sesion, paso, generacion: int, completo: bool, zona, rgb, tiempo_ms: float) -> None:
        if not isValid(self.lienzo):
            return
        vigente = sesion is self.sesion and paso is sesion.actual and self.modo == "tono"
        if vigente and generacion >= self._gen_mostrada and self._datos is not None:
            x0, y0, x1, y1 = zona
            self._datos[y0:y1, x0:x1, :3] = rgb
            self.lienzo.actualizar(zona)
            self._gen_mostrada = generacion
            if completo and generacion == self._gen_tono:
                self.gen_completa = generacion
                self.ultimo_tiempo_ms = tiempo_ms
        self._vivo.terminado()

    def _calculo_fallido(self, mensaje: str) -> None:
        if not isValid(self.lienzo):
            return
        self.informar(f"Error al calcular: {mensaje}")
        self._vivo.terminado()

    def _mostrar_actual(self) -> None:
        """La vista vuelve a la imagen actual, sin ajuste. El modo Quitar fondo parte de esa misma
        imagen, así que su máscara recién creada se ve igual."""
        if self.sesion is None or self._datos is None:
            return
        self._gen_tono += 1
        self._gen_mostrada = self.gen_completa = self._gen_tono
        copiar_rgba(self._antes.datos, self._datos)
        alto, ancho = self.sesion.forma
        self.lienzo.actualizar((0, 0, ancho, alto))

    # --- salida ---

    def exportar_en(self, ruta: str | Path, ajustes: ExportSettings | None = None) -> Path | None:
        if self.sesion is None or self.ocupado:
            return None
        ajustes = self.sesion.ajustes_para(ruta, ajustes)
        ruta = self.confirmar_ruta(ruta, ajustes.formato)
        if ruta is None:
            return None
        paso = self.sesion.actual
        destino = self.escribir_archivo(ruta, lambda: self.sesion.exportar(ruta, ajustes))
        if destino is not None:
            self._informar_exportado(destino, paso)
        return destino

    def exportar_en_segundo_plano(self, ruta: str | Path, ajustes: ExportSettings | None = None) -> bool:
        """Como exportar_en, pero escribe en un hilo de trabajo: un WebP sin pérdida de 48 MP
        tarda unos 13 s y la ventana no debe congelarse. Mientras tanto el documento queda ocupado."""
        if self.sesion is None or self.ocupado:
            return False
        ajustes = self.sesion.ajustes_para(ruta, ajustes)
        ruta = self.confirmar_ruta(ruta, ajustes.formato)
        if ruta is None:
            return False
        sesion, paso = self.sesion, self.sesion.actual

        def escribir():
            try:
                return sesion.exportar(ruta, ajustes)
            except OSError as exc:  # se avisa en el hilo principal, con el texto en español
                return exc

        self._ocupar(f"Exportando {Path(ruta).name}...")
        ejecutar(
            escribir,
            al_terminar=lambda resultado: self._exportado(resultado, ruta, paso),
            al_fallar=self._tarea_fallida,
        )
        return True

    def _exportado(self, resultado, ruta, paso) -> None:
        if not isValid(self.lienzo):
            return
        self._liberar()
        if isinstance(resultado, OSError):
            self.avisar_error_de_escritura(ruta, resultado)
        else:
            self._informar_exportado(resultado, paso)

    def _informar_exportado(self, destino: Path, paso) -> None:
        """El paso exportado deja de contar como cambio sin exportar."""
        self._paso_exportado = paso
        ancho, alto, dpi, formato = self.sesion.ultima_exportacion
        texto = f"Exportado: {destino.name} ({describir_tamano(ancho, alto, dpi, formato)})"
        if self.sesion.ultimo_conteo_dtf is not None:
            texto += f". Preparado para DTF: {self.sesion.ultimo_conteo_dtf} píxeles semitransparentes binarizados"
        self.informar(texto)

    def acciones_exportar(self) -> list[QAction]:
        return [self.accion_exportar]

    def exportar_dialogo(self) -> None:
        """Diálogo de exportación completo (spec-editar 8.4): formato, fondo, margen y DTF."""
        if self.sesion is None:
            return
        alto, ancho = self.sesion.forma
        dialogo = ExportDialog(self._exportacion, self, tamano_px=(ancho, alto), dpi_documento=self.sesion.dpi)
        if not dialogo.exec():
            return
        self._exportacion = dialogo.ajustes()
        formato = self._exportacion.formato
        ruta_doc = self.sesion.doc.path
        sugerido = str(ruta_doc.with_name(f"{ruta_doc.stem}-editada.{formato}"))
        ruta, _ = QFileDialog.getSaveFileName(self, "Exportar", sugerido, f"{formato.upper()} (*.{formato})")
        if ruta:
            self.exportar_en_segundo_plano(Path(ruta), self._exportacion)

    # --- estado ---

    def texto_estado(self) -> str:
        if self.sesion is None:
            return ""
        alto, ancho = self.sesion.forma
        dpi = self.sesion.dpi
        cm_ancho = desde_px(ancho, Unidad.CM, dpi, ancho)
        cm_alto = desde_px(alto, Unidad.CM, dpi, alto)
        texto = f"{ancho} x {alto} px · {cm_ancho:.2f} x {cm_alto:.2f} cm a {dpi:.0f} DPI · {ancho * alto / 1e6:.1f} MP"
        if self.modo == "recortar" and self.hay_pendiente:
            r = self.recorte.rect
            texto += f" · recorte {r.width():.0f} x {r.height():.0f} px, {self.recorte.angulo:.1f}°"
        elif self.modo == "tamano" and self.panel_tamano.cambia_algo:
            nuevo_ancho, nuevo_alto = self.panel_tamano.px
            texto += f" · nuevo tamaño {nuevo_ancho} x {nuevo_alto} px"
        elif self.mejora is not None:
            nuevo_alto, nuevo_ancho = self.mejora.rgb.shape[:2]
            texto += f" · vista previa {nuevo_ancho} x {nuevo_alto} px"
        return texto

    def _actualizar_estado(self) -> None:
        hay = self.sesion is not None
        libre = not self.ocupado
        pendiente = self.hay_pendiente
        en_fondo = hay and self.modo == "quitar_fondo"
        self.accion_abrir.setEnabled(libre)
        self.accion_pegar.setEnabled(libre)
        self.accion_exportar.setEnabled(hay and libre)
        trazo = en_fondo and self.fondo is not None and self.fondo.trazo_abierto
        deshacer_fondo = en_fondo and pendiente
        rehacer_fondo = en_fondo and self.fondo is not None and self.fondo.history.puede_rehacer
        self.accion_deshacer.setEnabled(libre and not trazo and (deshacer_fondo or (hay and self.sesion.puede_deshacer)))
        self.accion_rehacer.setEnabled(libre and not trazo and (rehacer_fondo or (hay and self.sesion.puede_rehacer)))
        self.boton_aplicar.setEnabled(pendiente and libre)
        mejorando = self._cancelable
        detenible = mejorando and not self._cancelacion.is_set()
        self.boton_cancelar.setEnabled(detenible or (pendiente and libre))
        self.pila.setEnabled(hay and (libre or mejorando))
        self.panel_mejorar.fijar_procesando(mejorando)
        for accion in self.acciones_modo.values():
            accion.setEnabled(libre)
        for accion in (*self.acciones_pincel.values(), self.accion_original):
            accion.setEnabled(en_fondo and libre)
        if en_fondo:
            self.lienzo.set_brush_radius(float(self.panel_fondo.spin_radio.value()))
        self.lienzo.set_interaccion(self._interaccion())
        self.etiqueta_estado.setText(self.texto_estado())

    def detener(self) -> None:
        self._cerrando = True  # al cerrar, lo que quedaba por hacer tras aplicar ya no se lanza
        self.cancelar_trabajo()
        self._vivo.detener()

    # --- quitar fondo (spec-editar 8.3) ---

    def _modo_pincel(self) -> Modo | None:
        return next((self._modos_pincel[n] for n, a in self.acciones_pincel.items() if a.isChecked()), None)

    def _pintar_fondo(self, rect: Rect | None) -> None:
        """Copia a la vista el color y el alfa de la máscara del modo en ese rectángulo."""
        if rect is None or self.fondo is None or self._datos is None:
            return
        x0, y0, x1, y1 = rect
        self._datos[y0:y1, x0:x1, :3] = self.fondo.rgb[y0:y1, x0:x1]
        self._datos[y0:y1, x0:x1, 3] = _alfa8(self.fondo.alpha[y0:y1, x0:x1])
        self.lienzo.actualizar(rect)

    def _refrescar_fondo(self, rects) -> None:
        for rect in rects:
            self._pintar_fondo(rect)
        self._refrescar_revision()

    # --- mejorar imagen (spec-mejorar) ---

    def previsualizar_mejora(self) -> None:
        """Calcula la vista previa en segundo plano; Aplicar la agrega al historial."""
        if self.sesion is None or self.ocupado or self.modo != "mejorar":
            return
        opciones = self.panel_mejorar.opciones()
        self._descartar_mejora()
        cancelacion = self._cancelacion = threading.Event()
        self._cancelable = True
        self.panel_mejorar.barra_progreso.setValue(0)
        self.panel_mejorar.etiqueta_estado.setText("Procesando. La primera vez puede descargar el modelo.")
        self._ocupar("Mejorando imagen (Esc la cancela)...")
        ejecutar(
            trabajo_mejorar, self.sesion.rgb, self.sesion.alpha, opciones, cancelacion, self.funcion_mejora,
            al_terminar=self._mejora_lista, al_fallar=self._mejora_fallida, al_avanzar=self._avance_mejora,
        )

    def cancelar_trabajo(self) -> bool:
        """Pide detener la mejora en curso; el documento sigue ocupado hasta que el hilo termina."""
        if not self.cancelable or self._cancelacion.is_set():
            return False
        self._cancelacion.set()
        self.panel_mejorar.etiqueta_estado.setText("Cancelando...")
        self._actualizar_estado()
        return True

    def _avance_mejora(self, valor: int) -> None:
        if isValid(self.lienzo) and self.cancelable and not self._cancelacion.is_set():
            self.panel_mejorar.barra_progreso.setValue(int(valor))

    def _soltar_mejora(self, texto: str) -> None:
        self._cancelable = False
        self._cancelacion = None
        self.panel_mejorar.etiqueta_estado.setText(texto)
        self.informar(texto)
        self._liberar()

    def _mejora_lista(self, resultado: ResultadoMejora | None) -> None:
        if not isValid(self.lienzo):
            return
        if resultado is None or self._cancelacion.is_set():
            self._soltar_mejora("Proceso cancelado")
            return
        self.mejora = resultado
        self._buffers_mejora = RgbaBuffer(None, None, resultado.despues), RgbaBuffer(None, None, resultado.antes)
        self.lienzo.set_images(self._buffers_mejora[0].imagen, self._buffers_mejora[1].imagen)
        self._comparaba = self.accion_comparar.isChecked()
        self.accion_comparar.setChecked(True)
        self.comparador.activar(True)
        self._soltar_mejora("Vista previa lista: antes a la izquierda, después a la derecha.")
        self._refrescar_revision()

    def _mejora_fallida(self, mensaje: str) -> None:
        if not isValid(self.lienzo):
            return
        self._soltar_mejora("Proceso cancelado" if self._cancelacion.is_set() else f"Error: {mensaje}")

    def _descartar_mejora(self) -> None:
        """Quita la vista previa y vuelve a mostrar la imagen actual."""
        if self.mejora is None:
            return
        self.mejora = None
        self.lienzo.set_images(self._vista, self._antes.imagen)
        self._buffers_mejora = None
        self.accion_comparar.setChecked(self._comparaba)
        self.comparador.activar(self._comparaba)

    def _ajustes_mejora(self) -> None:
        self.panel_mejorar.etiqueta_estado.clear()
        self._descartar_mejora()
        self._actualizar_estado()
        self._refrescar_revision()

    # --- revisiones para DTF (spec 12.4 y 12.5) ---

    def _datos_revision(self):
        """Alfa y forma que se revisan: en Fondo, la máscara en edición sin aplicar."""
        if self.sesion is None or self.mejora is not None:  # la vista previa puede tener otro tamaño
            return None
        if self.modo == "quitar_fondo" and self.fondo is not None:
            return self.fondo.alpha, self.fondo.alpha.shape
        return self.sesion.alpha, self.sesion.forma

    def _datos_finos(self):
        datos = self._datos_revision()
        return None if datos is None else (*datos, self.sesion.dpi)

    def _refrescar_revision(self) -> None:
        if self.revision.activa:
            self.revision.refrescar()

    def _ocupar(self, mensaje: str) -> None:
        self.ocupado = True
        self.informar(mensaje)
        self._actualizar_estado()
        self.estado_cambio.emit()

    def _liberar(self) -> None:
        self.ocupado = False
        self._actualizar_estado()
        self.estado_cambio.emit()

    def quitar_fondo(self) -> None:
        if self.fondo is None or self.ocupado or self.fondo.trazo_abierto:
            return
        ajustes = self.panel_fondo.ajustes(self._presets)
        self._ocupar(f"Quitando fondo ({self.panel_fondo.combo_preset.currentText()})...")
        self._inicio_fondo = time.perf_counter()
        ejecutar(
            self._cache.run,
            self.fondo.doc,
            ajustes,
            al_terminar=self._fondo_quitado,
            al_fallar=self._tarea_fallida,
        )

    def _fondo_quitado(self, resultado) -> None:
        if not isValid(self.lienzo):
            return
        self._pintar_fondo(self.fondo.apply_result(resultado))
        self._liberar()
        self._refrescar_revision()
        # Tiempo real visto por la persona: incluye la carga del modelo si todavía no estaba listo.
        total = time.perf_counter() - self._inicio_fondo
        aviso = f" Revisar: {resultado.motivo_confianza}." if resultado.baja_confianza else ""
        self.informar(f"Fondo quitado en {total:.1f} s con {resultado.dispositivo}.{aviso}")

    def _tarea_fallida(self, mensaje: str) -> None:
        if not isValid(self.lienzo):
            return
        if self.fondo is not None and self.fondo.refinado_pendiente:
            self.fondo.cancel_refine()
            self.lienzo.limpiar_vista_refinar()
        self._liberar()
        self.informar(f"Error: {mensaje}")

    def _trazo_inicio(self, punto: QPointF) -> None:
        modo = self._modo_pincel()
        if self.fondo is None or self.ocupado or modo is None or self.fondo.trazo_abierto:
            return
        radio = float(self.panel_fondo.spin_radio.value())
        self.fondo.pincel = Pincel(modo, radio, self.panel_fondo.spin_dureza.value() / 100)
        if modo is Modo.REFINAR:
            self.lienzo.iniciar_vista_refinar(radio, punto)
        self._pintar_fondo(self.fondo.begin_stroke(punto.x(), punto.y()))

    def _trazo_mueve(self, punto: QPointF) -> None:
        if self.fondo is None or self.ocupado or not self.fondo.trazo_abierto:
            return
        if self.fondo.pincel.modo is Modo.REFINAR:
            self.lienzo.agregar_punto_refinar(punto)
        self._pintar_fondo(self.fondo.move_stroke(punto.x(), punto.y()))

    def _trazo_fin(self) -> None:
        if self.fondo is None or self.ocupado:
            return
        self.fondo.end_stroke()
        if self.fondo.refinado_pendiente:
            self._ocupar("Refinando borde...")
            ejecutar(
                self.fondo.refine_pending,
                self._matter,
                al_terminar=self._borde_refinado,
                al_fallar=self._tarea_fallida,
            )
            return
        self._actualizar_estado()
        self._refrescar_revision()

    def _borde_refinado(self, rect: Rect | None) -> None:
        if not isValid(self.lienzo):
            return
        self.lienzo.limpiar_vista_refinar()
        self._pintar_fondo(rect)
        self._liberar()
        self.informar("Borde refinado")
        self._refrescar_revision()

    def guardar_preset(self, nombre: str, ajustes: PipelineSettings) -> None:
        nombre = self._presets.guardar(nombre, ajustes)
        self.panel_fondo.recargar_presets(self._presets, nombre)
        self.informar(f"Preset guardado: {nombre}")

    def borrar_preset(self, nombre: str) -> None:
        if nombre in PRESETS:
            return
        self._presets.borrar(nombre)
        self.panel_fondo.recargar_presets(self._presets, PRESET_INICIAL)
        self.informar(f"Preset borrado: {nombre}")

    def _guardar_preset_dialogo(self) -> None:
        dialogo = PresetDialog(self.panel_fondo.ajustes(self._presets), set(PRESETS), self)
        if dialogo.exec():
            self.guardar_preset(*dialogo.valor())

