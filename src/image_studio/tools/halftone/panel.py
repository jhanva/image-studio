"""Herramienta Semitonos: knockout del color de la camiseta y degradado con semitonos (spec-semitonos)."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from shiboken6 import isValid
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QImage, QKeySequence
from PySide6.QtWidgets import (
    QColorDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidgetItem,
    QMessageBox,
    QScrollArea,
    QStyle,
    QToolBar,
    QVBoxLayout,
)

from image_studio.core.brush import Rect
from image_studio.core.edit.settings import CM_POR_PULGADA
from image_studio.core.export import ExportSettings, describir_tamano, save
from image_studio.core.halftone.calibration import calibration_chart
from image_studio.core.halftone.knockout import knockout_color
from image_studio.core.halftone.preview import distance_view
from image_studio.core.halftone.screen import grano_estocastico, screen_for
from image_studio.core.halftone.settings import (
    DPI_IMPRESION,
    HalftoneSettings,
    KnockoutMode,
    Pattern,
    TintMode,
    mm_a_px,
)
from image_studio.core.image_io import FORMATOS_ENTRADA, ImageDoc, ImageLoadError, load_image
from image_studio.core.memoria import MemoriaInsuficiente
from image_studio.pipeline.halftone_presets import HALFTONE_PRESETS, PRESET_INICIAL, HalftonePresetStore
from image_studio.pipeline.halftone_session import (
    Borrador,
    HalftoneSession,
    ModoBorrador,
    detectar_sujeto,
    forma_impresion,
)
from image_studio.tools.base import PIXELES_EN_HILO, Tool, con_iconos
from image_studio.tools.halftone.controles import ControlesSemitonos
from image_studio.tools.halftone.interacciones import Lupa, ToleranciaInteraccion, TonoInteraccion, TramaInteraccion
from image_studio.ui.calculo_en_vivo import CalculoEnVivo
from image_studio.ui.canvas.comparador import Comparador
from image_studio.ui.canvas.view import CanvasView
from image_studio.ui.qt_image import RgbaBuffer, rgba
from image_studio.ui.widgets import muestra_color
from image_studio.workers.tasks import ejecutar

FILTRO_IMAGENES = "Imágenes (" + " ".join(f"*{e}" for e in sorted(FORMATOS_ENTRADA)) + ")"
ESPERA_COMPLETO_MS = 400

def _sesion_con_vista(doc: ImageDoc, ajustes: HalftoneSettings) -> tuple[HalftoneSession, np.ndarray]:
    """La sesión y el RGBA del original para la vista, calculados fuera del hilo de la interfaz."""
    sesion = HalftoneSession(doc, ajustes)
    return sesion, rgba(sesion.rgb, sesion.alpha)


@dataclass(frozen=True)
class _SinTinta:
    salida: np.ndarray


@dataclass(frozen=True)
class _Escrito:
    ruta: Path
    forma: tuple


class HalftoneTool(ControlesSemitonos, Tool):
    id = "semitonos"
    nombre = "Semitonos"
    icono_estandar = QStyle.StandardPixmap.SP_DialogApplyButton

    def __init__(self, presets: HalftonePresetStore | None = None, motor=None, parent=None):
        """`motor` es el RemoverCache compartido con Editar; sin él se crea al pedir la IA."""
        super().__init__(parent)
        self._motor = motor
        self._detectando = False
        self._sujeto_pendiente = False
        # Aviso de 12.2 y la generación a la que corresponde: se repite en cada cálculo completo
        # de esa generación (con la imagen entera a la vista se calcula dos veces) y no después.
        self._aviso_sujeto: tuple[str, int] | None = None
        self._dispositivo_ia = ""
        self.setAcceptDrops(True)
        self._presets = presets or HalftonePresetStore()
        self.sesion: HalftoneSession | None = None
        self._datos: np.ndarray | None = None
        self._vista: QImage | None = None
        self._antes: RgbaBuffer | None = None
        self._color_elegido = (0, 0, 0)
        self._color_tinta = (0, 0, 0)
        self._camiseta: tuple[int, int, int] | None = None
        self._cuentagotas: str | None = None
        self._datos_distancia: np.ndarray | None = None
        self._vista_distancia: QImage | None = None
        self.vista_distancia_lista = False
        self._calculando_distancia = False
        self.generacion_completa = -1
        self._generacion_mostrada = -1
        self.ultimo_tiempo_ms = 0.0
        self._cargando_controles = False
        # Las marcas cambiaron desde que se abrió la imagen o desde la última exportación.
        self._marcas_sin_exportar = False
        # Cálculo en vivo (spec 9.2): la zona visible de inmediato, la imagen completa al calmarse.
        self._vivo = CalculoEnVivo(self._lanzar_parcial, self._lanzar_completo, ESPERA_COMPLETO_MS, self)

        self.barra = QToolBar("Semitonos")
        self.lienzo = CanvasView(self)
        self.lienzo.trazo_inicio.connect(self._trazo_inicio)
        self.lienzo.trazo_mueve.connect(self._trazo_mueve)
        self.lienzo.trazo_fin.connect(self._trazo_fin)
        self.controles = self._crear_controles()
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setWidget(self.controles)
        desplazable.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        desplazable.setFixedWidth(420)
        derecha = QVBoxLayout()
        derecha.setContentsMargins(0, 0, 0, 0)
        derecha.addWidget(self.barra)
        derecha.addWidget(self.lienzo)
        # Sonda (spec 9.8): etiqueta propia para no tapar los avisos de la barra de estado.
        self.etiqueta_sonda = QLabel()
        self.etiqueta_sonda.setContentsMargins(6, 2, 6, 2)
        derecha.addWidget(self.etiqueta_sonda)
        self._ultima_sonda = 0.0
        diseno = QHBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        diseno.addWidget(desplazable)
        diseno.addLayout(derecha, 1)
        self._crear_barra()
        self.recargar_presets(PRESET_INICIAL)
        self._actualizar_estado()
        self.informar("Abre un diseño (Ctrl+O) o arrástralo aquí")

    # Interfaz

    def _accion(self, texto: str, atajos: list[str], funcion, marcable: bool = False) -> QAction:
        accion = QAction(texto, self)
        accion.setShortcuts([QKeySequence(a) for a in atajos])
        accion.setCheckable(marcable)
        accion.triggered.connect(funcion)
        self.addAction(accion)
        return accion

    def _crear_barra(self) -> None:
        self.accion_abrir = self._accion("Abrir...", ["Ctrl+O"], lambda *_: self._abrir_dialogo())
        self.accion_exportar = self._accion("Exportar PNG...", ["Ctrl+Shift+S"], lambda *_: self._exportar_dialogo())
        self.accion_deshacer = self._accion("Deshacer", ["Ctrl+Z"], lambda *_: self.deshacer())
        self.accion_rehacer = self._accion("Rehacer", ["Ctrl+Y", "Ctrl+Shift+Z"], lambda *_: self.rehacer())
        self.accion_limpiar = self._accion("Limpiar borradores", [], lambda *_: self.limpiar_borradores())
        self.accion_antes = self._accion(
            "Ver original", ["B"], lambda marcado: self.lienzo.capa.set_show_before(marcado), marcable=True
        )
        self.accion_camiseta = self._accion("Sobre camiseta", ["T"], lambda *_: self._actualizar_fondo(), marcable=True)
        self.accion_camiseta.setChecked(True)
        self.accion_color_camiseta = self._accion("Color de camiseta...", [], lambda *_: self._elegir_camiseta())
        self.accion_distancia = self._accion("Vista a distancia", ["D"], lambda *_: None, marcable=True)
        self.accion_distancia.toggled.connect(self._alternar_distancia)
        self.accion_carta = self._accion("Carta de calibración...", [], lambda *_: self._carta_dialogo())
        self.accion_cancelar = self._accion("Cancelar", ["Esc"], lambda *_: self._escape())
        self.accion_ajustar = self._accion("Ajustar", ["Ctrl+0"], lambda *_: self.lienzo.ajustar())
        self.accion_100 = self._accion("100%", ["Ctrl+1"], lambda *_: self.lienzo.zoom_real())
        self._accion("Pincel menor", ["["], lambda *_: self._cambiar_pincel(-0.1))
        self._accion("Pincel mayor", ["]"], lambda *_: self._cambiar_pincel(0.1))

        grupo = QActionGroup(self)
        self._herramientas: list[tuple[QAction, ModoBorrador | None]] = []
        for texto, atajo, modo in (
            ("Mover", "V", None),
            ("Borrar", "E", ModoBorrador.BORRAR),
            ("Proteger", "P", ModoBorrador.PROTEGER),
            ("Quitar marca", "Q", ModoBorrador.QUITAR),
        ):
            accion = self._accion(texto, [atajo], lambda *_: self._elegir_herramienta(), marcable=True)
            grupo.addAction(accion)
            self._herramientas.append((accion, modo))
        self.accion_mover, self.accion_borrar, self.accion_proteger, self.accion_quitar_marca = (
            a for a, _ in self._herramientas
        )
        # Interacciones sobre la imagen (spec 9.3): mismo grupo que los pinceles, un modo a la vez.
        self._trama = TramaInteraccion(self)
        self.accion_trama = self._accion("Trama", ["G"], lambda *_: self._elegir_herramienta(), marcable=True)
        self.accion_trama.setToolTip("Trama (G): girar la manija cambia el ángulo; alejarla, el LPI")
        grupo.addAction(self.accion_trama)
        self._tono = TonoInteraccion(self)
        self.accion_tono = self._accion("Tono", ["A"], lambda *_: self._elegir_herramienta(), marcable=True)
        self.accion_tono.setToolTip("Tono (A): arrastrar en horizontal cambia el alcance y en vertical el peso; con Alt, brillo y contraste")
        grupo.addAction(self.accion_tono)
        self._tolerancia = ToleranciaInteraccion(self)
        # Ayudas que funcionan con cualquier modo.
        self.lupa = Lupa(self)
        self.accion_lupa = self._accion("Lupa", ["L"], lambda *_: None, marcable=True)
        self.accion_lupa.setToolTip("Lupa (L): muestra los puntos reales junto al cursor cuando la imagen está reducida")
        self.accion_lupa.toggled.connect(self.lupa.activar)
        self.lienzo.sobrevuelo.connect(self._sobrevuelo)
        self.comparador = Comparador(self.lienzo)
        self.accion_comparar = self._accion("Comparar", ["K"], lambda *_: None, marcable=True)
        self.accion_comparar.setToolTip("Comparar (K): original a la izquierda de la línea, resultado a la derecha")
        self.accion_comparar.toggled.connect(self.comparador.activar)
        self.accion_mover.setChecked(True)

        barra = self.barra
        barra.setMovable(False)
        for accion in (self.accion_abrir, self.accion_exportar):
            barra.addAction(accion)
        barra.addSeparator()
        for accion, _ in self._herramientas:
            barra.addAction(accion)
        barra.addAction(self.accion_trama)
        barra.addAction(self.accion_tono)
        barra.addAction(self.accion_lupa)
        barra.addAction(self.accion_comparar)
        for accion in (self.accion_deshacer, self.accion_rehacer, self.accion_limpiar):
            barra.addAction(accion)
        barra.addSeparator()
        for accion in (self.accion_camiseta, self.accion_color_camiseta, self.accion_antes,
                       self.accion_distancia, self.accion_ajustar, self.accion_100):
            barra.addAction(accion)
        barra.addSeparator()
        for accion in (self.accion_carta,):
            barra.addAction(accion)

    # Espacio de trabajo (spec 10.3)

    def acciones_comunes(self) -> list[QAction]:
        return [self.accion_abrir, self.accion_exportar, self.accion_deshacer, self.accion_rehacer]

    def barra_integrada(self) -> list[QAction | None]:
        return con_iconos([
            (self.accion_mover, "hand-move"), (self.accion_borrar, "eraser"),
            (self.accion_proteger, "shield"), (self.accion_quitar_marca, "eraser-off"),
            (self.accion_trama, "grid-dots"), (self.accion_tono, "brightness-half"),
            None, (self.accion_lupa, "zoom-in"), (self.accion_comparar, "columns-2"),
            (self.accion_limpiar, "trash"),
            None, (self.accion_camiseta, "shirt"), (self.accion_color_camiseta, "palette"),
            (self.accion_antes, "eye"), (self.accion_distancia, "binoculars"),
            None, (self.accion_ajustar, "maximize"), (self.accion_100, "zoom-reset"),
            None, (self.accion_carta, "chart-grid-dots"),
        ])

    # Ajustes

    def _cambio(self) -> None:
        if self._cargando_controles:
            return
        ajustes = self.ajustes_actuales()
        if ajustes.patron is Pattern.ESTOCASTICO:
            self.etiqueta_trama.setText(f"Sin rejilla, grano de {grano_estocastico(ajustes)} px")
        else:
            pantalla = screen_for(ajustes)
            self.etiqueta_trama.setText(f"{pantalla.lpi:.1f} LPI a {pantalla.angulo:.1f}°")
        self.etiqueta_minimos.setText(
            f"punto {mm_a_px(ajustes.punto_minimo_mm):.1f} px, hueco {mm_a_px(ajustes.hueco_minimo_mm):.1f} px"
        )
        self.muestra_knockout.setPixmap(muestra_color(self._knockout_mostrado(ajustes)))
        self.muestra_tinta.setPixmap(muestra_color(ajustes.color_tinta))
        self._marcar_frecuencia(ajustes.lpi)
        self._marcar_grupos(ajustes)
        self._actualizar_estado()
        self._actualizar_fondo()
        self.programar()

    def _knockout_mostrado(self, ajustes: HalftoneSettings) -> tuple[int, int, int]:
        if self.sesion is None:
            return {KnockoutMode.BLANCO: (255, 255, 255), KnockoutMode.ELEGIDO: ajustes.color_elegido}.get(
                ajustes.knockout, (0, 0, 0)
            )
        return knockout_color(ajustes, self.sesion.rgb, self.sesion.alpha)

    def _agregar_item_color(self, color) -> None:
        item = QListWidgetItem(muestra_color(color), f"RGB {color[0]}, {color[1]}, {color[2]}")
        item.setData(Qt.ItemDataRole.UserRole, tuple(color))
        self.lista_colores.addItem(item)

    def _quitar_color(self) -> None:
        fila = self.lista_colores.currentRow()
        if fila >= 0:
            self.lista_colores.takeItem(fila)
            self._cambio()

    # Presets

    def recargar_presets(self, seleccion: str | None = None) -> None:
        self.combo_preset.clear()
        self.combo_preset.addItems(list(self._presets.todos()))
        if seleccion is not None and self.combo_preset.findText(seleccion) >= 0:
            self.combo_preset.setCurrentText(seleccion)
            self.aplicar_preset(seleccion)
        self.boton_borrar_preset.setEnabled(self.combo_preset.currentText() not in HALFTONE_PRESETS)

    def aplicar_preset(self, nombre: str) -> None:
        ajustes = self._presets.todos().get(nombre)
        if ajustes is not None:
            # El combo debe nombrar el preset antes de cargarlo: la marca de los grupos lo compara.
            self.combo_preset.setCurrentText(nombre)
            self.cargar_ajustes(ajustes)
        self.boton_borrar_preset.setEnabled(nombre not in HALFTONE_PRESETS)

    def guardar_preset(self, nombre: str) -> None:
        try:
            nombre = self._presets.guardar(nombre, self.ajustes_actuales())
        except ValueError as exc:
            self.informar(str(exc))
            return
        self.recargar_presets(nombre)
        self.informar(f"Preset guardado: {nombre}")

    def borrar_preset(self, nombre: str) -> None:
        try:
            self._presets.borrar(nombre)
        except ValueError as exc:
            self.informar(str(exc))
            return
        self.recargar_presets(PRESET_INICIAL)

    def _guardar_preset_dialogo(self) -> None:
        nombre, ok = QInputDialog.getText(self, "Guardar preset", "Nombre del preset:")
        if ok:
            self.guardar_preset(nombre)

    # Abrir

    def abrir(self, ruta: str | Path) -> bool:
        try:
            doc = load_image(ruta)
        except ImageLoadError as exc:
            self.informar(str(exc))
            return False
        return self.abrir_documento(doc)

    def abrir_documento(self, doc: ImageDoc) -> bool:
        """Abre la imagen. Desde PIXELES_EN_HILO el remuestreo corre en otro hilo: la imagen
        anterior se suelta antes, la herramienta queda ocupada y la vista llega al terminar."""
        if self.sesion is not None and self.sesion.trazo_abierto:
            self.sesion.end_stroke()
            self._vivo.terminar_gesto()
        self._vivo.detener()
        self.descartar_trabajo()
        ajustes = self.ajustes_actuales()
        if not self._en_hilo(doc, forma_impresion(doc.size, doc.size[0] / DPI_IMPRESION)[1]):
            try:
                self._instalar_sesion(HalftoneSession(doc, ajustes))
            except MemoriaInsuficiente as exc:
                self.informar(str(exc))
                return False
            return True
        self.liberar_documento()
        self.en_segundo_plano(
            f"Preparando {doc.path.name} para Semitonos...", _sesion_con_vista, doc, ajustes,
            al_terminar=lambda resultado: self._instalar_sesion(*resultado),
        )
        return True

    def _instalar_sesion(self, sesion: HalftoneSession, antes: np.ndarray | None = None) -> None:
        self.sesion = sesion
        self._mostrar_ancho()
        self._datos = None  # una imagen nueva no muestra el resultado de la anterior
        self._marcas_sin_exportar = False
        self._preparar_buffers(antes=antes)
        self.informar(f"{sesion.doc.path.name}: {sesion.doc.size[0]}x{sesion.doc.size[1]}")
        self._cambio()
        self._actualizar_estado()

    @staticmethod
    def _en_hilo(doc: ImageDoc, forma: tuple[int, int]) -> bool:
        return max(doc.size[0] * doc.size[1], forma[0] * forma[1]) >= PIXELES_EN_HILO

    def cambiar_documento(self, doc: ImageDoc, matriz) -> bool:
        """La imagen del espacio de trabajo cambió (spec 10.4): conserva ajustes y lleva las marcas.

        `matriz` va de los píxeles de la imagen nueva a los de la anterior, o es None si no se
        pueden relacionar. Sin sesión, abre el documento. Con imágenes grandes el remuestreo y el
        traslado de las marcas corren en otro hilo; mientras tanto se ve la imagen anterior y no
        se puede pintar.
        """
        if self.sesion is None or self.ocupado:
            return self.abrir_documento(doc)
        if self.sesion.trazo_abierto:
            self.sesion.end_stroke()
            self._vivo.terminar_gesto()
        self._vivo.detener()
        sesion = self.sesion
        pulgadas = doc.size[0] * sesion.ancho_pulgadas / sesion.doc.size[0]
        if not self._en_hilo(doc, forma_impresion(doc.size, pulgadas)[1]):
            try:
                cambio = sesion.preparar_cambio(doc, matriz)
            except MemoriaInsuficiente as exc:
                self.informar(str(exc))
                return self.abrir_documento(doc)
            self._cambio_listo(sesion, cambio, None)
            return True

        def preparar():
            cambio = sesion.preparar_cambio(doc, matriz)
            return cambio, rgba(cambio.impresion.rgb, cambio.impresion.alpha)

        self.en_segundo_plano(
            f"Preparando {doc.path.name} para Semitonos...", preparar,
            al_terminar=lambda resultado: self._cambio_listo(sesion, *resultado),
            al_fallar=lambda texto: (self.informar(texto), self.abrir_documento(doc)),
        )
        return True

    def _cambio_listo(self, sesion: HalftoneSession, cambio, antes: np.ndarray | None) -> None:
        if sesion is not self.sesion:
            return
        forma = sesion.forma
        conservadas = sesion.aplicar_cambio(cambio)
        self._mostrar_ancho()
        self._preparar_buffers(ajustar=sesion.forma != forma, antes=antes)
        if not conservadas:
            self.informar("La imagen cambió de una forma que no se puede seguir: se borraron las marcas de Semitonos")
        self._cambio()
        self._actualizar_estado()

    def _mostrar_ancho(self) -> None:
        self.casilla_ancho.blockSignals(True)
        self.casilla_ancho.setValue(self.sesion.ancho_pulgadas * CM_POR_PULGADA)
        self.casilla_ancho.blockSignals(False)

    def _preparar_buffers(self, ajustar: bool = True, antes: np.ndarray | None = None) -> None:
        """Buffers de la vista. `antes` es el RGBA del original ya preparado en otro hilo."""
        alto, ancho = self.sesion.forma
        previos = self._datos
        # Con la misma forma se deja el resultado anterior a la vista hasta que llegue el nuevo; el
        # arreglo se reutiliza (copiarlo costaba 4 bytes por píxel de impresión).
        if previos is not None and previos.shape[:2] == (alto, ancho):
            self._datos = previos
        else:
            self._datos = np.zeros((alto, ancho, 4), np.uint8)
        self._vista = QImage(self._datos.data, ancho, alto, ancho * 4, QImage.Format.Format_RGBA8888)
        if antes is None or antes.shape[:2] != (alto, ancho):
            antes = None
        self._antes = RgbaBuffer(self.sesion.rgb, self.sesion.alpha, antes)
        if ajustar:
            self.lienzo.set_images(self._vista, self._antes.imagen)
        else:
            self.lienzo.capa.set_images(self._vista, self._antes.imagen)
        if self.accion_comparar.isChecked():
            self.comparador.activar(True)  # vuelve al medio de la imagen nueva
        self.accion_antes.setChecked(False)
        self.lienzo.capa.set_show_before(False)
        self.generacion_completa = -1
        self._generacion_mostrada = -1
        self._datos_distancia = None
        self._vista_distancia = None
        self.vista_distancia_lista = False
        self.etiqueta_pixeles.setText(f"{ancho} x {alto}")

    def cambiar_ancho(self, cm: float) -> None:
        """Remuestrea al ancho de impresión. Con imágenes grandes corre en otro hilo; Esc lo cancela
        y deja el ancho anterior. Si no cabe en memoria, se avisa y la casilla vuelve atrás."""
        if self.sesion is None or self.sesion.trazo_abierto or self.ocupado:
            return
        sesion, pulgadas = self.sesion, cm / CM_POR_PULGADA
        forma = forma_impresion(sesion.doc.size, pulgadas)[1]
        if not self._en_hilo(sesion.doc, forma) and sesion.forma[0] * sesion.forma[1] < PIXELES_EN_HILO:
            try:
                impresion = sesion.preparar_ancho(pulgadas)
            except MemoriaInsuficiente as exc:
                self._ancho_fallido(str(exc))
                return
            self._ancho_listo(sesion, pulgadas, impresion, None)
            return

        def preparar():
            impresion = sesion.preparar_ancho(pulgadas)
            return impresion, None if impresion is None else rgba(impresion.rgb, impresion.alpha)

        self.en_segundo_plano(
            f"Cambiando el ancho a {cm:.2f} cm...", preparar,
            al_terminar=lambda resultado: self._ancho_listo(sesion, pulgadas, *resultado),
            al_fallar=self._ancho_fallido,
        )

    def _ancho_listo(self, sesion: HalftoneSession, pulgadas: float, impresion, antes) -> None:
        if sesion is not self.sesion:
            return
        historial = sesion.history.puede_deshacer or sesion.history.puede_rehacer
        forma = sesion.forma
        sesion.aplicar_ancho(impresion, pulgadas)
        self._mostrar_ancho()
        if sesion.forma != forma:
            self._preparar_buffers(antes=antes)
            mensaje = f"Ancho de impresión: {sesion.forma[1]}x{sesion.forma[0]} px"
            if historial:
                mensaje = "Al cambiar el ancho se reinició el historial de borradores"
            self.informar(mensaje)
            self.programar()
        self._actualizar_estado()

    def _ancho_fallido(self, texto: str) -> None:
        self.informar(texto)
        if self.sesion is not None:
            self._mostrar_ancho()
        self._actualizar_estado()

    def cancelar_trabajo(self) -> bool:
        cancelado = super().cancelar_trabajo()
        if cancelado and self.sesion is not None:
            self._mostrar_ancho()  # un cambio de ancho cancelado deja el anterior
        return cancelado

    def _escape(self) -> None:
        if self.lienzo.cancelar_gesto():
            return
        self.cancelar_trabajo()

    def _abrir_dialogo(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(self, "Abrir diseño", "", FILTRO_IMAGENES)
        if ruta:
            self.abrir(Path(ruta))

    def dragEnterEvent(self, evento) -> None:
        if evento.mimeData().hasUrls():
            evento.acceptProposedAction()

    def dropEvent(self, evento) -> None:
        rutas = [Path(url.toLocalFile()) for url in evento.mimeData().urls() if url.isLocalFile()]
        if rutas:
            self.abrir(rutas[0])

    # Cálculo en segundo plano

    def programar(self) -> None:
        """Pasa los ajustes a la sesión (la vista deja de estar al día) y avisa al cálculo en vivo."""
        if self.sesion is not None:
            self.sesion.set_ajustes(self.ajustes_actuales())
            self._vivo.cambio()

    def rect_visible(self) -> Rect | None:
        """Rectángulo visible de la imagen, o None si se ve casi toda (o no hay imagen)."""
        if self.sesion is None:
            return None
        alto, ancho = self.sesion.forma
        zona = self.lienzo.mapToScene(self.lienzo.viewport().rect()).boundingRect()
        x0, y0 = max(0, int(zona.left()) - 1), max(0, int(zona.top()) - 1)
        x1, y1 = min(ancho, int(zona.right()) + 2), min(alto, int(zona.bottom()) + 2)
        if x0 >= x1 or y0 >= y1 or (x1 - x0) * (y1 - y0) >= ancho * alto * 0.6:
            return None
        return x0, y0, x1, y1

    @property
    def calculando(self) -> bool:
        return self._vivo.ocupado

    def _lanzar_parcial(self) -> None:
        """La zona visible; si se ve casi toda la imagen, la imagen completa.

        No se abandona a medias aunque lleguen cambios: durante un arrastre continuo los cambios
        llegan más rápido que los cálculos, y abandonarlos dejaría la vista quieta. Su resultado se
        muestra si es más nuevo que lo que hay en pantalla (9.2).
        """
        self._lanzar(self.rect_visible(), abandonable=False)

    def _lanzar_completo(self) -> None:
        self._lanzar(None, abandonable=True)

    def _lanzar(self, rect: Rect | None, abandonable: bool) -> None:
        sesion = self.sesion
        if sesion is None:
            self._vivo.terminado()
            return
        generacion = sesion.generacion

        def trabajo():
            inicio = time.perf_counter()
            resultado = sesion.render(rect, generacion if abandonable else None)
            return generacion, rect is None, resultado, (time.perf_counter() - inicio) * 1000

        ejecutar(
            trabajo,
            al_terminar=lambda r: self._calculo_listo(sesion, *r),
            al_fallar=self._calculo_fallido,
        )

    def _mostrar(self, sesion, generacion: int, resultado) -> bool:
        """Copia el resultado a la vista si es de esta sesión y no es más viejo que lo mostrado."""
        if resultado is None or sesion is not self.sesion or generacion < self._generacion_mostrada:
            return False
        (x0, y0, x1, y1), rgba = resultado
        if self._datos is None or self._datos.shape[:2] != sesion.forma:
            return False
        self._datos[y0:y1, x0:x1] = rgba
        self.lienzo.actualizar((x0, y0, x1, y1))
        self._generacion_mostrada = generacion
        return True

    def _calculo_listo(self, sesion, generacion: int, completo: bool, resultado, tiempo_ms: float) -> None:
        if not isValid(self.lienzo):
            return  # el panel se cerró mientras se calculaba
        mostrado = self._mostrar(sesion, generacion, resultado)
        if mostrado and completo and generacion == sesion.generacion:
            self.generacion_completa = generacion
            self.ultimo_tiempo_ms = tiempo_ms
            mensaje = f"Vista previa actualizada en {tiempo_ms:.0f} ms"
            if not HalftoneSession.hay_tinta(resultado[1]):
                mensaje += ". El resultado no tiene tinta"
            if sesion.ajustes.quitar_fondo and sesion.ultimo_fondo is None:
                mensaje += ". No se encontró un fondo sólido en el borde"
            if sesion.ajustes.knockout is KnockoutMode.NINGUNO and not sesion.hay_semitransparencias:
                mensaje += ". La imagen no tiene semitransparencias: todo sale sólido"
            if self._aviso_sujeto is not None:
                aviso, generacion_aviso = self._aviso_sujeto
                if generacion == generacion_aviso:
                    mensaje = f"{aviso}. {mensaje}"
                else:
                    self._aviso_sujeto = None
            self.informar(mensaje)
            self.vista_distancia_lista = False
            if self.accion_distancia.isChecked():
                self._calcular_distancia()
        self._vivo.terminado()

    def _calculo_fallido(self, mensaje: str) -> None:
        if not isValid(self.lienzo):
            return
        self.informar(f"Error al calcular: {mensaje}")
        self._vivo.terminado()

    @property
    def vista_al_dia(self) -> bool:
        return self.sesion is not None and self.generacion_completa == self.sesion.generacion

    # Vista a distancia (spec 8.4): solo cambia lo que se muestra

    def _alternar_distancia(self, activa: bool) -> None:
        if not activa:
            if self._vista is not None and self._antes is not None:
                self.lienzo.capa.set_images(self._vista, self._antes.imagen)
            return
        if self.vista_distancia_lista and self._vista_distancia is not None:
            self.lienzo.capa.set_images(self._vista_distancia, self._antes.imagen)
        elif self.vista_al_dia:
            self._calcular_distancia()

    def _calcular_distancia(self) -> None:
        if self.sesion is None or self._datos is None or self._calculando_distancia:
            return
        sesion, generacion = self.sesion, self.generacion_completa
        datos = self._datos.copy()
        ajustes = sesion.ajustes
        camiseta = self.color_camiseta_vista()
        if ajustes.patron is Pattern.ESTOCASTICO:
            sigma = float(grano_estocastico(ajustes))
        else:
            sigma = 0.5 * screen_for(ajustes).celda
        self._calculando_distancia = True

        def trabajo():
            alto, ancho = datos.shape[:2]
            reducida = distance_view(datos, camiseta, sigma)
            ampliada = cv2.resize(reducida, (ancho, alto), interpolation=cv2.INTER_LINEAR)
            return generacion, np.dstack([ampliada, np.full((alto, ancho), 255, np.uint8)])

        ejecutar(
            trabajo,
            al_terminar=lambda r: self._distancia_lista(sesion, *r),
            al_fallar=self._distancia_fallida,
        )

    def _distancia_lista(self, sesion, generacion: int, rgba: np.ndarray) -> None:
        if not isValid(self.lienzo):
            return
        self._calculando_distancia = False
        if sesion is not self.sesion or generacion != self.generacion_completa:
            if self.accion_distancia.isChecked() and self.vista_al_dia:
                self._calcular_distancia()
            return
        alto, ancho = rgba.shape[:2]
        self._datos_distancia = np.ascontiguousarray(rgba)
        self._vista_distancia = QImage(
            self._datos_distancia.data, ancho, alto, ancho * 4, QImage.Format.Format_RGBA8888
        )
        self.vista_distancia_lista = True
        if self.accion_distancia.isChecked():
            self.lienzo.capa.set_images(self._vista_distancia, self._antes.imagen)
            self.informar("Vista a distancia: así se percibe la prenda a 1 o 1.5 m")

    def _distancia_fallida(self, mensaje: str) -> None:
        self._calculando_distancia = False
        self.informar(f"Error en la vista a distancia: {mensaje}")

    # Carta de calibración (spec 8.3)

    def exportar_carta(self, ruta: Path) -> Path | None:
        ruta = self.confirmar_ruta(ruta, "png")
        if ruta is None:
            return None
        ajustes = self.ajustes_actuales()
        carta = calibration_chart(ajustes, self._knockout_mostrado(ajustes))
        destino = self.escribir_archivo(ruta, lambda: save(carta, ruta, ExportSettings(formato="png", dpi=DPI_IMPRESION)))
        if destino is None:
            return None
        self.informar(f"Carta de calibración guardada en {destino.name}")
        return destino

    def _carta_dialogo(self) -> None:
        ruta, _ = QFileDialog.getSaveFileName(
            self, "Carta de calibración", "carta-calibracion.png", "PNG (*.png)"
        )
        if ruta:
            self.exportar_carta(Path(ruta))

    def _otra_semilla(self) -> None:
        actual = self.casilla_semilla.value()
        nueva = actual
        while nueva == actual:
            nueva = random.randrange(0, 2**31 - 1)
        self.casilla_semilla.setValue(nueva)

    # Vista

    def _actualizar_fondo(self) -> None:
        if not self.accion_camiseta.isChecked():
            self.lienzo.set_fondo(None)
            return
        self.lienzo.set_fondo(QColor(*self.color_camiseta_vista()))

    def _elegir_camiseta(self) -> None:
        inicial = QColor(*self.color_camiseta_vista())
        color = QColorDialog.getColor(inicial, self, "Color de la camiseta")
        if color.isValid():
            self.fijar_color_camiseta((color.red(), color.green(), color.blue()))

    def _elegir_tinta(self) -> None:
        color = QColorDialog.getColor(QColor(*self._color_tinta), self, "Color de tinta")
        if color.isValid():
            self.fijar_color_tinta((color.red(), color.green(), color.blue()))

    def fijar_color_tinta(self, color: tuple[int, int, int]) -> None:
        self._color_tinta = tuple(int(c) for c in color)
        self._cambio()

    def fijar_color_camiseta(self, color: tuple[int, int, int] | None) -> None:
        """None sigue al color a eliminar."""
        self._camiseta = color
        self.accion_camiseta.setChecked(True)
        self._actualizar_fondo()

    # Cuentagotas y borradores

    def activar_cuentagotas(self, destino: str) -> None:
        """destino: 'knockout', 'borrar' o 'tinta'. El siguiente clic en el lienzo toma el color."""
        self._cuentagotas = destino
        self.informar("Haz clic en el diseño para tomar el color")
        self._actualizar_estado()

    def tomar_color(self, x: float, y: float) -> None:
        destino, self._cuentagotas = self._cuentagotas, None
        alto, ancho = self.sesion.forma
        xi, yi = min(max(int(x), 0), ancho - 1), min(max(int(y), 0), alto - 1)
        color = tuple(int(c) for c in self.sesion.rgb[yi, xi])
        if destino == "knockout":
            self._color_elegido = color
            self.combo_knockout.setCurrentIndex(self.combo_knockout.findData(KnockoutMode.ELEGIDO.value))
            self._cambio()
        elif destino == "borrar":
            self._agregar_item_color(color)
            self._cambio()
        elif destino == "tinta":
            self.fijar_color_tinta(color)
        self._actualizar_estado()

    def terminar_cuentagotas(self) -> None:
        self._cuentagotas = None
        self._actualizar_estado()

    def _modo_borrador(self) -> ModoBorrador | None:
        for accion, modo in self._herramientas:
            if accion.isChecked():
                return modo
        return None

    def _elegir_herramienta(self) -> None:
        self._cuentagotas = None
        self._actualizar_estado()

    def _cambiar_pincel(self, delta: float) -> None:
        self.casilla_pincel.setValue(self.casilla_pincel.value() + delta)

    def _radio_px(self) -> float:
        return max(0.5, self.casilla_pincel.value() / CM_POR_PULGADA * DPI_IMPRESION / 2)

    def _trazo_inicio(self, punto: QPointF) -> None:
        if self.sesion is None or self.ocupado:
            return
        if self._cuentagotas is not None:
            self.tomar_color(punto.x(), punto.y())
            return
        modo = self._modo_borrador()
        if modo is None or self.sesion.trazo_abierto:
            return
        self.sesion.borrador = Borrador(modo, self._radio_px())
        self.sesion.begin_stroke(punto.x(), punto.y())
        self._vivo.iniciar_gesto()
        self.programar()

    def _trazo_mueve(self, punto: QPointF) -> None:
        if self.sesion is not None and self.sesion.trazo_abierto:
            self.sesion.move_stroke(punto.x(), punto.y())
            self.programar()

    def _trazo_fin(self) -> None:
        if self.sesion is not None and self.sesion.trazo_abierto:
            self.sesion.end_stroke()
            self._marcas_sin_exportar = True
            self.programar()
            self._vivo.terminar_gesto()
            if self._sujeto_pendiente:
                self._aplicar_sujeto()
            self._actualizar_estado()

    # Proteger sujeto con IA (spec 12.2)

    def proteger_sujeto(self) -> None:
        if self.sesion is None or self.sesion.trazo_abierto or self._detectando or self.ocupado:
            return
        if self.sesion.sujeto_ia is not None:
            self._aplicar_sujeto()  # misma imagen: sin repetir la inferencia
            return
        if self._motor is None:
            from image_studio.pipeline.remover_cache import RemoverCache

            self._motor = RemoverCache()
        sesion, doc = self.sesion, self.sesion.doc
        self._detectando = True
        self._actualizar_estado()
        self.informar("Detectando el sujeto con IA (la primera vez puede tardar)...")
        ejecutar(
            detectar_sujeto,
            self._motor,
            doc,
            al_terminar=lambda resultado: self._sujeto_listo(sesion, doc, resultado),
            al_fallar=self._sujeto_fallido,
        )

    def _sujeto_listo(self, sesion, doc, resultado) -> None:
        if not isValid(self.lienzo):
            return
        self._detectando = False
        if sesion is not self.sesion or sesion.doc is not doc:
            self.informar("La imagen cambió mientras la IA trabajaba: se descartó el resultado")
            self._actualizar_estado()
            return
        sesion.sujeto_ia, self._dispositivo_ia = resultado
        if sesion.trazo_abierto:
            self._sujeto_pendiente = True  # se aplica al soltar el pincel
        else:
            self._aplicar_sujeto()
        self._actualizar_estado()

    def _sujeto_fallido(self, mensaje: str) -> None:
        if not isValid(self.lienzo):
            return
        self._detectando = False
        self.informar(f"Error al detectar el sujeto: {mensaje}")
        self._actualizar_estado()

    def _aplicar_sujeto(self) -> None:
        self._sujeto_pendiente = False
        fraccion = self.sesion.proteger_sujeto(self.casilla_margen_ia.value())
        if fraccion == 0.0:
            self.informar("La IA no encontró un sujeto")
            return
        self._marcas_sin_exportar = True
        aviso = f"Sujeto protegido: {fraccion:.0%} de la imagen"
        if self._dispositivo_ia:
            aviso += f" ({self._dispositivo_ia})"
        self.informar(aviso)
        self.programar()
        self._aviso_sujeto = (aviso, self.sesion.generacion)
        self._actualizar_estado()

    def deshacer(self) -> None:
        if self.sesion is None or self.ocupado or self.sesion.trazo_abierto or not self.sesion.history.puede_deshacer:
            return
        self.sesion.undo()
        self._marcas_sin_exportar = True
        self.programar()
        self._actualizar_estado()

    def rehacer(self) -> None:
        if self.sesion is None or self.ocupado or self.sesion.trazo_abierto or not self.sesion.history.puede_rehacer:
            return
        self.sesion.redo()
        self._marcas_sin_exportar = True
        self.programar()
        self._actualizar_estado()

    def limpiar_borradores(self) -> None:
        if self.sesion is None or self.ocupado or self.sesion.trazo_abierto:
            return
        self.sesion.clear_marks()
        self._marcas_sin_exportar = True
        self.programar()
        self._actualizar_estado()

    # Exportar

    def _preparar_exportacion(self, ruta: str | Path):
        """Ruta definitiva y ajustes congelados al momento del clic; None si no se exporta."""
        if self.sesion is None or self.ocupado:
            return None
        ruta = self.confirmar_ruta(ruta, "png")
        if ruta is None:
            return None
        if self.sesion.trazo_abierto:
            self.sesion.end_stroke()
            self._vivo.terminar_gesto()
        ajustes = self.ajustes_actuales()
        self.sesion.set_ajustes(ajustes)
        return ruta, ajustes

    def exportar_en(self, ruta: str | Path, confirmar_sin_tinta: Callable[[], bool] | None = None) -> Path | None:
        """Calcula la imagen completa y escribe el PNG en el acto (scripts y pruebas)."""
        preparada = self._preparar_exportacion(ruta)
        if preparada is None:
            return None
        ruta, ajustes = preparada
        sesion = self.sesion
        _, salida = sesion.render(ajustes=ajustes)
        if not HalftoneSession.hay_tinta(salida) and not (confirmar_sin_tinta or self._confirmar_sin_tinta)():
            return None
        destino = self.escribir_archivo(ruta, lambda: sesion.guardar(salida, ruta))
        if destino is not None:
            self._exportado(destino, salida.shape)
        return destino

    def exportar_en_segundo_plano(
        self, ruta: str | Path, confirmar_sin_tinta: Callable[[], bool] | None = None
    ) -> bool:
        """Como exportar_en, pero el cálculo y la escritura corren en otro hilo (spec 10.4):
        con 48 MP tardan segundos. Mientras tanto la herramienta queda ocupada; Esc cancela."""
        preparada = self._preparar_exportacion(ruta)
        if preparada is None:
            return False
        ruta, ajustes = preparada
        sesion = self.sesion

        def calcular_y_guardar(cancelado, reportar):
            reportar("calculando")
            _, salida = sesion.render(ajustes=ajustes)
            if not HalftoneSession.hay_tinta(salida):
                return _SinTinta(salida)
            reportar("escribiendo")
            return _Escrito(sesion.guardar(salida, ruta, cancelado), salida.shape)

        def al_exportar(resultado) -> None:
            if isinstance(resultado, _SinTinta):
                if (confirmar_sin_tinta or self._confirmar_sin_tinta)():
                    salida = resultado.salida
                    self.exportar_en_hilo(
                        ruta,
                        lambda cancelado, _reportar: _Escrito(sesion.guardar(salida, ruta, cancelado), salida.shape),
                        al_exportar,
                    )
                return
            self._exportado(resultado.ruta, resultado.forma)

        self.exportar_en_hilo(ruta, calcular_y_guardar, al_exportar)
        return True

    def _exportado(self, destino: Path, forma) -> None:
        self._marcas_sin_exportar = False
        self.informar(f"Exportado: {destino.name} ({describir_tamano(forma[1], forma[0], DPI_IMPRESION)})")

    def _confirmar_sin_tinta(self) -> bool:
        respuesta = QMessageBox.question(
            self, "Exportar", "El resultado no tiene tinta. ¿Exportar de todos modos?"
        )
        return respuesta == QMessageBox.StandardButton.Yes

    def _exportar_dialogo(self) -> None:
        if self.sesion is None:
            return
        if not self.confirmar_resolucion(self.sesion.doc.size, self.sesion.ancho_pulgadas):
            return
        sugerido = str(self.sesion.doc.path.with_name(self.sesion.doc.path.stem + "-semitonos.png"))
        ruta, _ = QFileDialog.getSaveFileName(self, "Exportar PNG", sugerido, "PNG (*.png)")
        if ruta:
            self.exportar_en_segundo_plano(Path(ruta))

    # Estado

    def _actualizar_estado(self) -> None:
        hay = self.sesion is not None and not self.ocupado
        libre = hay and not self.sesion.trazo_abierto
        # Mientras se prepara o se exporta, los ajustes quedan quietos: lo exportado es lo pedido.
        self.controles.setEnabled(not self.ocupado)
        self.accion_exportar.setEnabled(hay)
        self.accion_deshacer.setEnabled(libre and self.sesion.history.puede_deshacer)
        self.accion_rehacer.setEnabled(libre and self.sesion.history.puede_rehacer)
        self.accion_limpiar.setEnabled(libre)
        self.boton_proteger_ia.setEnabled(libre and not self._detectando)
        self.casilla_ancho.setEnabled(libre)
        self.boton_tomar_knockout.setEnabled(hay)
        self.boton_agregar_color.setEnabled(hay)
        unica = self.combo_tinta.currentData() == TintMode.UNICA.value
        # Spec 11.2: en Ninguno la cobertura sale del alfa; el color no se restaura ni se entona.
        por_color = self.combo_knockout.currentData() != KnockoutMode.NINGUNO.value
        self.control_restaurar.setEnabled(not unica and por_color)
        self.control_brillo.setEnabled(por_color)
        self.control_contraste.setEnabled(por_color)
        self.boton_elegir_tinta.setEnabled(unica)
        self.boton_tomar_tinta.setEnabled(hay and unica)
        rejilla = self.combo_patron.currentData() != Pattern.ESTOCASTICO.value
        for control in (self.control_lpi, self.control_angulo, self.casilla_rejilla, *self.botones_lpi.values()):
            control.setEnabled(rejilla)
        self.accion_distancia.setEnabled(hay)
        cuentagotas = self._cuentagotas is not None
        self.lienzo.set_interaccion(self._interaccion_elegida(hay, cuentagotas))
        self.lienzo.set_brush_radius(2.0 if cuentagotas else self._radio_px())

    def _interaccion_elegida(self, hay: bool, cuentagotas: bool):
        if not hay:
            return None
        if self._cuentagotas == "borrar":
            return self._tolerancia
        if cuentagotas or self._modo_borrador() is not None:
            return self.lienzo.pincel
        if self.accion_trama.isChecked():
            return self._trama
        if self.accion_tono.isChecked():
            return self._tono
        return None

    def _sobrevuelo(self, punto: QPointF) -> None:
        self.lupa.cursor(punto)
        ahora = time.monotonic()
        if ahora - self._ultima_sonda >= 0.1:
            self._ultima_sonda = ahora
            self.etiqueta_sonda.setText(self.texto_sonda(int(punto.x()), int(punto.y())))

    def texto_sonda(self, x: int, y: int) -> str:
        """Posición, color original, cobertura y tinta del píxel; vacío fuera de la imagen."""
        if self.sesion is None:
            return ""
        if not self.vista_al_dia:
            return f"x {x}, y {y} · calculando..."  # la sonda lee las etapas en caché
        sonda = self.sesion.sondear(x, y)
        if sonda is None:
            return ""
        r, g, b = sonda.rgb
        texto = f"x {x}, y {y} · RGB {r}, {g}, {b}"
        if not sonda.visible:
            return texto + " · eliminado"
        return texto + f" · cobertura {sonda.cobertura * 100:.0f}% · " + ("con tinta" if sonda.tinta else "sin tinta")

    def color_camiseta_vista(self) -> tuple[int, int, int]:
        """El color de la camiseta de la vista: el elegido o el color a eliminar."""
        return self._camiseta or self._knockout_mostrado(self.ajustes_actuales())

    def preset_activo(self) -> HalftoneSettings | None:
        return self._presets.todos().get(self.combo_preset.currentText())

    def liberar_documento(self) -> None:
        self.descartar_trabajo()
        if self.sesion is not None and self.sesion.trazo_abierto:
            self.sesion.end_stroke()
            self._vivo.terminar_gesto()
        self._vivo.detener()
        self.sesion = None
        self._datos = self._vista = self._antes = None
        self._datos_distancia = self._vista_distancia = None
        self.vista_distancia_lista = False
        self._marcas_sin_exportar = False
        self.generacion_completa = self._generacion_mostrada = -1
        self.lienzo.vaciar()
        self.etiqueta_pixeles.setText("")
        self._actualizar_estado()

    def liberar_caches(self) -> int:
        return 0 if self.sesion is None else self.sesion.liberar_caches()

    def cambios_sin_exportar(self) -> str | None:
        """Las marcas de Borrar y Proteger se pierden con la imagen (spec 10.4)."""
        if self.sesion is None or not self._marcas_sin_exportar or not self.sesion.marcas.any():
            return None
        return "las marcas de Semitonos"

    def detener(self) -> None:
        self._vivo.detener()
        self.lupa.activar(False)
