"""Herramienta Vectorizar: paleta editable, trazado propio y exportación SVG o PNG (spec-vectorizar)."""

from __future__ import annotations

import math
import time
from pathlib import Path

import cv2
import numpy as np
from shiboken6 import isValid
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QImage, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QStyle,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from image_studio.core.edit.settings import CM_POR_PULGADA
from image_studio.core.export import describir_tamano, ruta_definitiva
from image_studio.core.image_io import FORMATOS_ENTRADA, ImageDoc, ImageLoadError, load_image
from image_studio.core.vector.settings import VectorSettings
from image_studio.core.vector.svg import render
from image_studio.pipeline.preferencias import Preferencias
from image_studio.pipeline.vector_session import VectorSession
from image_studio.tools.base import PIXELES_EN_HILO, Tool, con_iconos
from image_studio.ui.calculo_en_vivo import CalculoEnVivo
from image_studio.ui.canvas.revision import RevisionDtf
from image_studio.ui.canvas.view import CanvasView
from image_studio.ui.qt_image import RgbaBuffer, rgba
from image_studio.ui.widgets import Deslizador, GrupoPlegable, muestra_color
from image_studio.workers.tasks import ejecutar

FILTRO_IMAGENES = "Imágenes (" + " ".join(f"*{e}" for e in sorted(FORMATOS_ENTRADA)) + ")"
ANCHO_POR_DEFECTO_CM = 25.0
ANCHO_MAX_CASILLA = 2000.0  # Qt exige un máximo; en la práctica no limita
MAX_PIXELES_VISTA = 4_000_000
ESCALA_VISTA_MAX = 4.0


def _sesion_con_vista(doc: ImageDoc, ajustes: VectorSettings) -> tuple[VectorSession, float, np.ndarray]:
    """La sesión, la escala de la vista y el RGBA del original a esa escala, sin Qt (otro hilo).

    La vista se dibuja más grande que la imagen para que se vea la suavidad del vector.
    """
    sesion = VectorSession(doc, ajustes)
    alto, ancho = sesion.forma
    escala = max(1.0, min(ESCALA_VISTA_MAX, math.sqrt(MAX_PIXELES_VISTA / (alto * ancho))))
    tamano = (round(ancho * escala), round(alto * escala))
    rgb_v = cv2.resize(sesion.rgb, tamano, interpolation=cv2.INTER_NEAREST)
    alpha_v = cv2.resize(sesion.alpha, tamano, interpolation=cv2.INTER_NEAREST)
    return sesion, escala, rgba(rgb_v, alpha_v)


class VectorizeTool(Tool):
    id = "vectorizar"
    nombre = "Vectorizar"
    icono_estandar = QStyle.StandardPixmap.SP_FileDialogDetailedView

    def __init__(self, parent=None, preferencias: Preferencias | None = None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.sesion: VectorSession | None = None
        self._datos: np.ndarray | None = None
        self._vista: QImage | None = None
        self._antes: RgbaBuffer | None = None
        self._paleta: np.ndarray = np.zeros((0, 3), np.uint8)
        self._fondo_vista: tuple[int, int, int] | None = None
        self.generacion_vista = -1
        self.escala_vista = 1.0
        self._cargando = False
        # Reemplazos o fusiones de la paleta hechos desde que se abrió la imagen o se exportó.
        self._paleta_sin_exportar = False
        # Sin cálculo parcial: cada cambio calcula todo y, si llegan varios, solo el último (spec 9.2).
        self._vivo = CalculoEnVivo(self._lanzar, None, parent=self)

        self.barra = QToolBar("Vectorizar")
        self.lienzo = CanvasView(self)
        # Revisión de líneas finas sobre el resultado vectorizado (spec 12.5); sin halo: el alfa es binario.
        self.revision = RevisionDtf(self.lienzo, preferencias, con_halo=False, parent=self)
        self.revision.fuente_finos = self._datos_finos
        self.revision.cambio.connect(lambda texto: texto and self.informar(texto))
        self.controles = self._crear_controles()
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setWidget(self.controles)
        desplazable.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        desplazable.setFixedWidth(380)
        derecha = QVBoxLayout()
        derecha.setContentsMargins(0, 0, 0, 0)
        derecha.addWidget(self.barra)
        derecha.addWidget(self.lienzo)
        diseno = QHBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        diseno.addWidget(desplazable)
        diseno.addLayout(derecha, 1)
        self._crear_barra()
        self._actualizar_estado()
        self.informar("Abre un logo o arte plano (Ctrl+O) o arrástralo aquí")

    # Interfaz

    def _accion(self, texto: str, atajos: list[str], funcion, marcable: bool = False) -> QAction:
        accion = QAction(texto, self)
        accion.setShortcuts([QKeySequence(a) for a in atajos])
        accion.setCheckable(marcable)
        accion.triggered.connect(funcion)
        self.addAction(accion)
        return accion

    def _deslizador(self, *args, **kwargs) -> Deslizador:
        control = Deslizador(*args, **kwargs)
        control.valueChanged.connect(lambda *_: self._cambio())
        return control

    def _casilla(self, texto: str, marcada: bool) -> QCheckBox:
        casilla = QCheckBox(texto)
        casilla.setChecked(marcada)
        casilla.toggled.connect(lambda *_: self._cambio())
        return casilla

    def _crear_controles(self) -> QWidget:
        base = VectorSettings()
        panel = QWidget()
        columna = QVBoxLayout(panel)

        grupo = GrupoPlegable("Limpieza")
        forma = QFormLayout(grupo.contenido())
        self.casilla_limpiar = self._casilla("Quitar artefactos de compresión", base.limpiar)
        self.casilla_fondo = self._casilla("Quitar el fondo sólido alrededor del arte", base.quitar_fondo)
        self.casilla_interior = self._casilla("Quitar también ese color dentro del arte", base.fondo_interior)
        self.control_tolerancia = self._deslizador(0, 50, 1, sufijo=" %")
        forma.addRow(self.casilla_limpiar)
        forma.addRow(self.casilla_fondo)
        forma.addRow(self.casilla_interior)
        forma.addRow("Tolerancia", self.control_tolerancia)
        columna.addWidget(grupo)

        grupo = GrupoPlegable("Colores")
        forma = QFormLayout(grupo.contenido())
        self.control_colores = self._deslizador(2, 16, 1)
        self.lista_paleta = QListWidget()
        self.lista_paleta.setMaximumHeight(150)
        self.boton_reemplazar = QPushButton("Reemplazar...")
        self.boton_reemplazar.clicked.connect(self._reemplazar_dialogo)
        self.boton_fusionar = QPushButton("Fusionar con...")
        self.boton_fusionar.clicked.connect(self._fusionar_dialogo)
        self.boton_restablecer = QPushButton("Restablecer")
        self.boton_restablecer.clicked.connect(self.restablecer_paleta)
        fila = QHBoxLayout()
        for boton in (self.boton_reemplazar, self.boton_fusionar, self.boton_restablecer):
            fila.addWidget(boton)
        self.aviso = QLabel("La imagen parece una foto o tiene degradados: el vector se verá posterizado.")
        self.aviso.setWordWrap(True)
        self.aviso.setStyleSheet("color: rgb(240, 180, 80);")
        self.aviso.hide()
        forma.addRow("Cantidad", self.control_colores)
        forma.addRow(self.lista_paleta)
        forma.addRow(fila)
        forma.addRow(self.aviso)
        columna.addWidget(grupo)

        grupo = GrupoPlegable("Trazado")
        forma = QFormLayout(grupo.contenido())
        self.control_suavizado = self._deslizador(0.3, 3, 0.1, decimales=1, sufijo=" px")
        self.control_manchas = self._deslizador(0, 400, 1, sufijo=" px²")
        self.control_esquinas = self._deslizador(0, 180, 1, sufijo=" °")
        self.control_precision = self._deslizador(0.1, 3, 0.1, decimales=1, sufijo=" px")
        forma.addRow("Suavizado", self.control_suavizado)
        forma.addRow("Quitar manchas", self.control_manchas)
        forma.addRow("Esquinas", self.control_esquinas)
        forma.addRow("Precisión", self.control_precision)
        ayuda = QLabel("Esquinas más alto marca más vértices; texto pequeño: bajar suavizado y manchas.")
        ayuda.setWordWrap(True)
        forma.addRow(ayuda)
        columna.addWidget(grupo)

        grupo = GrupoPlegable("Impresión")
        forma = QFormLayout(grupo.contenido())
        self.casilla_ancho = QDoubleSpinBox()
        self.casilla_ancho.setRange(CM_POR_PULGADA, ANCHO_MAX_CASILLA * CM_POR_PULGADA)
        self.casilla_ancho.setDecimals(2)
        self.casilla_ancho.setSuffix(" cm")
        self.casilla_ancho.setValue(ANCHO_POR_DEFECTO_CM)
        self.casilla_ancho.valueChanged.connect(lambda *_: self._actualizar_pixeles())
        self.casilla_ancho.valueChanged.connect(lambda *_: self._refrescar_revision())
        self.etiqueta_pixeles = QLabel()
        forma.addRow("Ancho a 300 DPI", self.casilla_ancho)
        forma.addRow("Píxeles del PNG", self.etiqueta_pixeles)
        columna.addWidget(grupo)
        columna.addStretch(1)
        self.cargar_ajustes(base)
        return panel

    def _crear_barra(self) -> None:
        self.accion_abrir = self._accion("Abrir...", ["Ctrl+O"], lambda *_: self._abrir_dialogo())
        self.accion_exportar_svg = self._accion("Exportar SVG...", ["Ctrl+Shift+S"], lambda *_: self._exportar_svg_dialogo())
        self.accion_exportar_png = self._accion("Exportar PNG...", ["Ctrl+Shift+P"], lambda *_: self._exportar_png_dialogo())
        self.accion_antes = self._accion(
            "Ver original", ["B"], lambda marcado: self.lienzo.capa.set_show_before(marcado), marcable=True
        )
        self.accion_fondo = self._accion("Color de fondo...", [], lambda *_: self._elegir_fondo())
        self.accion_ajustar = self._accion("Ajustar", ["Ctrl+0"], lambda *_: self.lienzo.ajustar())
        self.accion_100 = self._accion("100%", ["Ctrl+1"], lambda *_: self.lienzo.zoom_real())
        self.accion_cancelar = self._accion("Cancelar", ["Esc"], lambda *_: self.cancelar_trabajo())
        self.barra.setMovable(False)
        for accion in (self.accion_abrir, self.accion_exportar_svg, self.accion_exportar_png):
            self.barra.addAction(accion)
        self.barra.addSeparator()
        for accion in (self.accion_antes, self.accion_fondo, self.accion_ajustar, self.accion_100):
            self.barra.addAction(accion)

    # Ajustes

    def ajustes_actuales(self) -> VectorSettings:
        return VectorSettings(
            limpiar=self.casilla_limpiar.isChecked(),
            quitar_fondo=self.casilla_fondo.isChecked(),
            fondo_interior=self.casilla_interior.isChecked(),
            tolerancia=self.control_tolerancia.value(),
            colores=int(self.control_colores.value()),
            suavizado=self.control_suavizado.value(),
            quitar_manchas=self.control_manchas.value(),
            esquinas=self.control_esquinas.value(),
            precision=self.control_precision.value(),
        )

    def cargar_ajustes(self, ajustes: VectorSettings) -> None:
        self._cargando = True
        try:
            self.casilla_limpiar.setChecked(ajustes.limpiar)
            self.casilla_fondo.setChecked(ajustes.quitar_fondo)
            self.casilla_interior.setChecked(ajustes.fondo_interior)
            self.control_tolerancia.setValue(ajustes.tolerancia)
            self.control_colores.setValue(ajustes.colores)
            self.control_suavizado.setValue(ajustes.suavizado)
            self.control_manchas.setValue(ajustes.quitar_manchas)
            self.control_esquinas.setValue(ajustes.esquinas)
            self.control_precision.setValue(ajustes.precision)
        finally:
            self._cargando = False

    def _cambio(self) -> None:
        if self._cargando or self.sesion is None:
            return
        self.sesion.set_ajustes(self.ajustes_actuales())
        self._vivo.cambio()

    # Paleta

    def color_mostrado(self, indice: int) -> tuple[int, int, int]:
        return tuple(int(c) for c in self._paleta[indice])

    def reemplazar_color(self, indice: int, color: tuple[int, int, int]) -> None:
        if self.sesion is None:
            return
        self.sesion.reemplazar(self.sesion.base_de(indice), color)
        self._paleta_sin_exportar = True
        self._vivo.cambio()

    def fusionar_colores(self, origen: int, destino: int) -> None:
        if self.sesion is None or origen == destino:
            return
        self.sesion.fusionar(self.sesion.base_de(origen), self.sesion.base_de(destino))
        self._paleta_sin_exportar = True
        self._vivo.cambio()

    def restablecer_paleta(self) -> None:
        if self.sesion is None:
            return
        self.sesion.restablecer_paleta()
        self._paleta_sin_exportar = False
        self._vivo.cambio()

    def _reemplazar_dialogo(self) -> None:
        fila = self.lista_paleta.currentRow()
        if fila < 0:
            self.informar("Elige un color de la paleta")
            return
        color = QColorDialog.getColor(QColor(*self.color_mostrado(fila)), self, "Reemplazar color")
        if color.isValid():
            self.reemplazar_color(fila, (color.red(), color.green(), color.blue()))

    def _fusionar_dialogo(self) -> None:
        fila = self.lista_paleta.currentRow()
        if fila < 0 or self.lista_paleta.count() < 2:
            self.informar("Elige un color de la paleta")
            return
        otros = [i for i in range(self.lista_paleta.count()) if i != fila]
        textos = [self.lista_paleta.item(i).text() for i in otros]
        texto, ok = QInputDialog.getItem(self, "Fusionar color", "Fusionar con:", textos, 0, False)
        if ok:
            self.fusionar_colores(fila, otros[textos.index(texto)])

    def _mostrar_paleta(self, paleta: np.ndarray, indices: np.ndarray) -> None:
        self._paleta = paleta
        total = max(1, int((indices >= 0).sum()))
        fila = self.lista_paleta.currentRow()
        self.lista_paleta.clear()
        for i, color in enumerate(paleta):
            r, g, b = (int(c) for c in color)
            porcentaje = 100.0 * int((indices == i).sum()) / total
            item = QListWidgetItem(muestra_color((r, g, b)), f"#{r:02X}{g:02X}{b:02X}  ({porcentaje:.1f}%)")
            self.lista_paleta.addItem(item)
        if 0 <= fila < self.lista_paleta.count():
            self.lista_paleta.setCurrentRow(fila)

    # Abrir

    def abrir(self, ruta: str | Path) -> bool:
        try:
            doc = load_image(ruta)
        except ImageLoadError as exc:
            self.informar(str(exc))
            return False
        return self.abrir_documento(doc)

    def abrir_documento(self, doc: ImageDoc) -> bool:
        """Abre la imagen; desde PIXELES_EN_HILO la reducción a la resolución de trazado corre en
        otro hilo y la imagen anterior se suelta antes."""
        self._vivo.detener()
        self.descartar_trabajo()
        ajustes = self.ajustes_actuales()
        if doc.size[0] * doc.size[1] < PIXELES_EN_HILO:
            self._instalar_sesion(*_sesion_con_vista(doc, ajustes))
            return True
        self.liberar_documento()
        self.en_segundo_plano(
            f"Preparando {doc.path.name} para Vectorizar...", _sesion_con_vista, doc, ajustes,
            al_terminar=lambda resultado: self._instalar_sesion(*resultado),
        )
        return True

    def _instalar_sesion(self, sesion: VectorSession, escala: float, antes: np.ndarray) -> None:
        doc = sesion.doc
        self.sesion = sesion
        self._paleta_sin_exportar = False
        self.escala_vista = escala
        alto_v, ancho_v = antes.shape[:2]
        self._datos = np.zeros((alto_v, ancho_v, 4), np.uint8)
        self._vista = QImage(self._datos.data, ancho_v, alto_v, ancho_v * 4, QImage.Format.Format_RGBA8888)
        self._antes = RgbaBuffer(None, None, antes)
        self.lienzo.set_images(self._vista, self._antes.imagen)
        self.accion_antes.setChecked(False)
        self.lienzo.capa.set_show_before(False)
        self.generacion_vista = -1
        self.lista_paleta.clear()
        self.informar(f"{doc.path.name}: {doc.size[0]}x{doc.size[1]}")
        self._actualizar_pixeles()
        self._actualizar_estado()
        self._vivo.cambio()

    def _abrir_dialogo(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(self, "Abrir logo", "", FILTRO_IMAGENES)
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

    @property
    def calculando(self) -> bool:
        return self._vivo.ocupado

    def _lanzar(self) -> None:
        sesion = self.sesion
        if sesion is None or self._datos is None:
            self._vivo.terminado()
            return
        generacion = sesion.generacion
        alto_v, ancho_v = self._datos.shape[:2]
        escala = self.escala_vista

        def trabajo():
            inicio = time.perf_counter()
            resultado = sesion.calcular(generacion)
            if resultado is None:
                return generacion, None, None, 0.0
            vista = render(resultado.capas, ancho_v, alto_v, escala)
            return generacion, resultado, vista, (time.perf_counter() - inicio) * 1000

        ejecutar(trabajo, al_terminar=lambda r: self._calculo_listo(sesion, *r), al_fallar=self._calculo_fallido)

    def _calculo_listo(self, sesion, generacion: int, resultado, vista, tiempo_ms: float) -> None:
        if not isValid(self.lienzo):
            return  # el panel se cerró mientras se calculaba
        vigente = sesion is self.sesion and resultado is not None and generacion == sesion.generacion
        if vigente and self._datos is not None and vista.shape == self._datos.shape:
            self._datos[...] = vista
            self.lienzo.actualizar((0, 0, vista.shape[1], vista.shape[0]))
            self._mostrar_paleta(resultado.paleta, resultado.indices)
            self.aviso.setVisible(resultado.aviso_posterizacion)
            curvas = sum(len(c) for capa in resultado.capas for c in capa.contornos)
            self.generacion_vista = generacion
            self.informar(
                f"Vista actualizada en {tiempo_ms:.0f} ms: {len(resultado.capas)} capas, {curvas} curvas"
            )
            self._actualizar_estado()
            self._refrescar_revision()
        self._vivo.terminado()

    def _calculo_fallido(self, mensaje: str) -> None:
        if not isValid(self.lienzo):
            return
        self.informar(f"Error al vectorizar: {mensaje}")
        self._vivo.terminado()

    @property
    def vista_al_dia(self) -> bool:
        return self.sesion is not None and self.generacion_vista == self.sesion.generacion

    # Vista

    def _datos_finos(self):
        """El resultado dibujado al ancho de impresión elegido, a 300 DPI (spec 12.5).

        El alfa se entrega como función: dibujar a tamaño de impresión es lo caro, y la revisión
        la llama en otro hilo cuando la imagen es grande.
        """
        if self.sesion is None or self.generacion_vista < 0:
            return None
        sesion, ancho_pulgadas = self.sesion, self.ancho_pulgadas
        ancho_px, alto_px = sesion.tamano_impresion(ancho_pulgadas)

        def alfa():
            resultado = sesion.calcular()
            if resultado is None:
                return None
            imagen = sesion.render_impresion(ancho_pulgadas, resultado)
            return imagen[..., 3].astype(np.float32) / 255.0

        return alfa, (alto_px, ancho_px), ancho_px / ancho_pulgadas

    def _refrescar_revision(self) -> None:
        if self.revision.activa:
            self.revision.refrescar()

    def _elegir_fondo(self) -> None:
        inicial = QColor(*(self._fondo_vista or (255, 255, 255)))
        color = QColorDialog.getColor(inicial, self, "Color de fondo de la vista")
        if color.isValid():
            self._fondo_vista = (color.red(), color.green(), color.blue())
            self.lienzo.set_fondo(color)

    # Exportar

    def exportar_svg_en(self, ruta: Path) -> Path | None:
        if self.sesion is None:
            return None
        ruta = self.confirmar_ruta(ruta, "svg")
        if ruta is None:
            return None
        destino = self.escribir_archivo(ruta, lambda: self.sesion.export_svg(ruta, self.ancho_pulgadas))
        if destino is None:
            return None
        self._paleta_sin_exportar = False
        self.informar(f"SVG guardado: {destino} ({self._tamano_exportado('svg')})")
        return destino

    def exportar_png_en(self, ruta: Path) -> Path | None:
        if self.sesion is None:
            return None
        ruta = self.confirmar_ruta(ruta, "png")
        if ruta is None:
            return None
        destino = self.escribir_archivo(ruta, lambda: self.sesion.export_png(ruta, self.ancho_pulgadas))
        if destino is None:
            return None
        self._paleta_sin_exportar = False
        self.informar(f"PNG guardado: {destino} ({self._tamano_exportado('png')})")
        return destino

    def exportar_en_segundo_plano(self, ruta: str | Path) -> bool:
        """SVG o PNG según la extensión, calculado y escrito en otro hilo; Esc cancela."""
        if self.sesion is None or self.ocupado:
            return False
        formato = "png" if Path(ruta).suffix.lower() == ".png" else "svg"
        ruta = self.confirmar_ruta(ruta, formato)
        if ruta is None:
            return False
        sesion, ancho_pulgadas = self.sesion, self.ancho_pulgadas

        def escribir(cancelado, reportar):
            reportar("dibujando")
            if formato == "png":
                return sesion.export_png(ruta, ancho_pulgadas, cancelado)
            return sesion.export_svg(ruta, ancho_pulgadas, cancelado)

        tamano = self._tamano_exportado(formato)

        def exportado(destino: Path) -> None:
            self._paleta_sin_exportar = False
            self.informar(f"{formato.upper()} guardado: {destino} ({tamano})")

        self.exportar_en_hilo(ruta, escribir, exportado)
        return True

    def _exportar_svg_dialogo(self) -> None:
        if self.sesion is None or not self._resolucion_ok():
            return
        sugerido = str(self.sesion.doc.path.with_suffix(".svg"))
        ruta, _ = QFileDialog.getSaveFileName(self, "Exportar SVG", sugerido, "SVG (*.svg)")
        if ruta:
            self.exportar_en_segundo_plano(ruta_definitiva(ruta, "svg"))

    def _exportar_png_dialogo(self) -> None:
        if self.sesion is None or not self._resolucion_ok():
            return
        sugerido = str(self.sesion.doc.path.with_name(self.sesion.doc.path.stem + "-vector.png"))
        ruta, _ = QFileDialog.getSaveFileName(self, "Exportar PNG", sugerido, "PNG (*.png)")
        if ruta:
            self.exportar_en_segundo_plano(ruta_definitiva(ruta, "png"))

    def _tamano_exportado(self, formato: str) -> str:
        """Tamaño real: el PNG en píxeles a 300 DPI; el SVG en centímetros (escala sin pérdida)."""
        ancho_px, alto_px = self.sesion.tamano_impresion(self.ancho_pulgadas)
        if formato == "png":
            return describir_tamano(ancho_px, alto_px, 300)
        alto, ancho = self.sesion.forma
        cm = self.ancho_pulgadas * 2.54
        return f"{cm:.2f} x {cm * alto / ancho:.2f} cm"

    def _resolucion_ok(self) -> bool:
        """Aviso de baja resolución con la imagen editada al ancho de impresión (spec 12.2)."""
        return self.confirmar_resolucion(self.sesion.doc.size, self.ancho_pulgadas)

    def exportar_en(self, ruta: Path) -> Path | None:
        """SVG o PNG según la extensión (espacio de trabajo, spec 10.4)."""
        if Path(ruta).suffix.lower() == ".png":
            return self.exportar_png_en(Path(ruta))
        return self.exportar_svg_en(Path(ruta))

    def _exportar_dialogo(self) -> None:
        if self.sesion is None or not self._resolucion_ok():
            return
        sugerido = str(self.sesion.doc.path.with_suffix(".svg"))
        ruta, filtro = QFileDialog.getSaveFileName(
            self, "Exportar", sugerido, "SVG (*.svg);;PNG a 300 DPI (*.png)"
        )
        if not ruta:
            return
        self.exportar_en_segundo_plano(ruta_definitiva(ruta, "png" if filtro.startswith("PNG") else "svg"))

    # Espacio de trabajo (spec 10.3)

    def acciones_comunes(self) -> list[QAction]:
        return [self.accion_abrir, self.accion_exportar_svg, self.accion_exportar_png]

    def barra_integrada(self) -> list[QAction | None]:
        return con_iconos([
            (self.accion_antes, "eye"), (self.accion_fondo, "background"), None,
            (self.revision.accion_finos, "ruler-measure"), None,
            (self.accion_ajustar, "maximize"), (self.accion_100, "zoom-reset"),
        ])

    # Estado

    @property
    def ancho_pulgadas(self) -> float:
        """La casilla está en centímetros; la sesión y la exportación trabajan en pulgadas."""
        return self.casilla_ancho.value() / CM_POR_PULGADA

    def _actualizar_pixeles(self) -> None:
        if self.sesion is None:
            self.etiqueta_pixeles.setText("")
            return
        ancho, alto = self.sesion.tamano_impresion(self.ancho_pulgadas)
        self.etiqueta_pixeles.setText(f"{ancho} x {alto}")

    def _actualizar_estado(self) -> None:
        hay = self.sesion is not None and not self.ocupado
        lista = hay and self.generacion_vista >= 0
        # Mientras se prepara o se exporta, los ajustes quedan quietos: lo exportado es lo pedido.
        self.controles.setEnabled(not self.ocupado)
        for accion in (self.accion_exportar_svg, self.accion_exportar_png):
            accion.setEnabled(lista)
        for boton in (self.boton_reemplazar, self.boton_fusionar, self.boton_restablecer):
            boton.setEnabled(lista)

    def liberar_documento(self) -> None:
        self.descartar_trabajo()
        self._vivo.detener()
        self.sesion = None
        self._datos = self._vista = self._antes = None
        self._paleta = np.zeros((0, 3), np.uint8)
        self._paleta_sin_exportar = False
        self.generacion_vista = -1
        self.lienzo.vaciar()
        self.revision.capa.set_imagen(None)
        self.lista_paleta.clear()
        self.aviso.hide()
        self._actualizar_pixeles()
        self._actualizar_estado()

    def liberar_caches(self) -> int:
        return 0 if self.sesion is None else self.sesion.liberar_caches()

    def cambios_sin_exportar(self) -> str | None:
        """Los reemplazos y fusiones de la paleta se pierden con la imagen (spec 10.4)."""
        if self.sesion is None or not self._paleta_sin_exportar or not self.sesion.paleta_editada:
            return None
        return "la paleta editada de Vectorizar"

    def detener(self) -> None:
        self._vivo.detener()
