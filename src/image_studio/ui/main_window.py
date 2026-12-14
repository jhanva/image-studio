"""Espacio de trabajo único: una imagen, una barra de modos y el panel del modo activo (spec 10).

Editar es el dueño del documento y de su historial. Semitonos y Vectorizar son salidas: al
activarse leen la imagen del paso actual y, si cambió, se recalculan con sus mismos ajustes.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QStackedWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from image_studio.core.image_io import FORMATOS_ENTRADA
from image_studio.pipeline.recientes import RecentStore
from image_studio.tools.base import Tool
from image_studio.tools.edit.panel import ATAJOS_MODO, MODOS, NOMBRES_MODO, EditTool
from image_studio.ui.inicio import PantallaInicio

FILTRO_IMAGENES = "Imágenes (" + " ".join(f"*{e}" for e in sorted(FORMATOS_ENTRADA)) + ")"
SALIDAS = ("semitonos", "vectorizar")
NOMBRES_SALIDA = {"semitonos": "Semitonos", "vectorizar": "Vectorizar"}
ANCHO_HISTORIAL = 200


class MainWindow(QMainWindow):
    def __init__(self, editar: EditTool, semitonos: Tool, vectorizar: Tool, recientes: RecentStore | None = None):
        super().__init__()
        self.setWindowTitle("Image Studio")
        self.resize(1400, 900)
        self.setAcceptDrops(True)
        self.editar = editar
        self.salidas: dict[str, Tool] = {"semitonos": semitonos, "vectorizar": vectorizar}
        self._herramientas: list[Tool] = [editar, semitonos, vectorizar]
        self.recientes = recientes or RecentStore()
        self.modo = MODOS[0]
        # Paso del documento que cada salida mostró por última vez: (sesión de Editar, paso).
        self._origen: dict[str, tuple] = {}
        # Qué se deshizo en Semitonos ("trazo" o "documento"), para rehacer en el orden inverso.
        self._deshecho: list[str] = []

        self.inicio = PantallaInicio()
        self.inicio.abrir_ruta.connect(self.abrir)
        self.inicio.pedir_abrir.connect(self._abrir_dialogo)
        self.inicio.pedir_pegar.connect(self.pegar)
        self.pila = QStackedWidget()
        self.pila.addWidget(self.inicio)
        for herramienta in self._herramientas:
            herramienta.integrar()
            self.pila.addWidget(herramienta)
            herramienta.mensaje.connect(self.statusBar().showMessage)

        self.historial = editar.historial
        self.columna_historial = QWidget()
        columna = QVBoxLayout(self.columna_historial)
        columna.setContentsMargins(6, 6, 6, 6)
        columna.addWidget(QLabel("Historial"))
        columna.addWidget(self.historial)
        self.columna_historial.setFixedWidth(ANCHO_HISTORIAL)

        central = QWidget()
        diseno = QHBoxLayout(central)
        diseno.setContentsMargins(0, 0, 0, 0)
        diseno.setSpacing(0)
        diseno.addWidget(self.pila, 1)
        diseno.addWidget(self.columna_historial)
        self.setCentralWidget(central)
        self.etiqueta_equipo = QLabel("")
        self.statusBar().addPermanentWidget(self.etiqueta_equipo)

        self._crear_barra()
        editar.documento_cambio.connect(self._documento_cambio)
        acciones = [
            editar.accion_abrir, editar.accion_deshacer, editar.accion_rehacer, editar.accion_exportar,
            semitonos.accion_deshacer, semitonos.accion_rehacer, semitonos.accion_exportar,
            vectorizar.accion_exportar_svg,
        ]
        for accion in acciones:
            accion.changed.connect(self._refrescar)
        self._mostrar_pagina()
        self._refrescar()

    # --- barra principal (spec 10.3) ---

    def _accion(self, texto: str, atajos: list[str], funcion, consejo: str = "") -> QAction:
        accion = QAction(texto, self)
        accion.setShortcuts([QKeySequence(a) for a in atajos])
        accion.setToolTip(consejo or texto)
        accion.triggered.connect(funcion)
        self.addAction(accion)
        return accion

    def _crear_barra(self) -> None:
        self.accion_abrir = self._accion("Abrir...", ["Ctrl+O"], lambda *_: self._abrir_dialogo(), "Abrir una imagen (Ctrl+O)")
        self.menu_recientes = QMenu("Recientes", self)
        self.menu_recientes.aboutToShow.connect(self._llenar_menu_recientes)
        self.boton_abrir = QToolButton()
        self.boton_abrir.setDefaultAction(self.accion_abrir)
        self.boton_abrir.setMenu(self.menu_recientes)
        self.boton_abrir.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.accion_pegar = self._accion("Pegar", ["Ctrl+V"], lambda *_: self.pegar(), "Pegar una imagen del portapapeles (Ctrl+V)")
        self.accion_exportar = self._accion("Exportar...", ["Ctrl+Shift+S"], lambda *_: self.exportar(), "Exportar el resultado del modo actual (Ctrl+Shift+S)")
        self.accion_deshacer = self._accion("Deshacer", ["Ctrl+Z"], lambda *_: self.deshacer(), "Deshacer (Ctrl+Z)")
        self.accion_rehacer = self._accion("Rehacer", ["Ctrl+Y", "Ctrl+Shift+Z"], lambda *_: self.rehacer(), "Rehacer (Ctrl+Y)")

        self.grupo_modos = QActionGroup(self)
        self.acciones_modo: dict[str, QAction] = {}
        for modo in (*MODOS, *SALIDAS):
            nombre = NOMBRES_MODO.get(modo) or NOMBRES_SALIDA[modo]
            atajo = ATAJOS_MODO.get(modo)
            accion = self._accion(
                nombre, [atajo] if atajo else [], lambda *_, m=modo: self._accion_modo(m),
                f"{nombre} ({atajo})" if atajo else nombre,
            )
            accion.setCheckable(True)
            self.grupo_modos.addAction(accion)
            self.acciones_modo[modo] = accion

        self.barra = QToolBar("Principal")
        self.barra.setMovable(False)
        self.barra.addWidget(self.boton_abrir)
        self.barra.addAction(self.accion_pegar)
        self.barra.addAction(self.accion_exportar)
        self.barra.addSeparator()
        self.barra.addAction(self.accion_deshacer)
        self.barra.addAction(self.accion_rehacer)
        self.barra.addSeparator()
        for modo in MODOS:
            self.barra.addAction(self.acciones_modo[modo])
        self.barra.addSeparator()
        for modo in SALIDAS:
            self.barra.addAction(self.acciones_modo[modo])
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.barra)

    def _llenar_menu_recientes(self) -> None:
        self.menu_recientes.clear()
        rutas = self.recientes.lista()
        if not rutas:
            self.menu_recientes.addAction("Sin archivos recientes").setEnabled(False)
        for ruta in rutas:
            accion = self.menu_recientes.addAction(ruta.name)
            accion.setToolTip(str(ruta))
            accion.triggered.connect(lambda *_, r=ruta: self.abrir(r))

    # --- documento ---

    @property
    def hay_documento(self) -> bool:
        return self.editar.sesion is not None

    def abrir(self, ruta: str | Path) -> bool:
        ruta = Path(ruta)
        if not self.editar.abrir(ruta):
            return False
        self.recientes.agregar(ruta)
        return True

    def pegar(self) -> bool:
        return self.editar.pegar()

    def _abrir_dialogo(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(self, "Abrir imagen", "", FILTRO_IMAGENES)
        if ruta:
            self.abrir(Path(ruta))

    def dragEnterEvent(self, evento) -> None:
        if evento.mimeData().hasUrls():
            evento.acceptProposedAction()

    def dropEvent(self, evento) -> None:
        rutas = [Path(url.toLocalFile()) for url in evento.mimeData().urls() if url.isLocalFile()]
        if rutas:
            self.abrir(rutas[0])

    def _documento_cambio(self) -> None:
        """Editar abrió, aplicó o se movió en el historial."""
        if self.modo in SALIDAS:
            self.sincronizar(self.modo)
        self.setWindowTitle(f"{self.editar.sesion.doc.path.name} - Image Studio")
        self._mostrar_pagina()
        self._refrescar()

    # --- modos ---

    def _accion_modo(self, modo: str) -> None:
        # Ctrl+R dentro de Quitar fondo ejecuta el quitado, como el botón del panel.
        if modo == "quitar_fondo" and self.modo == "quitar_fondo":
            self.editar.quitar_fondo()
        else:
            self.elegir_modo(modo)
        self.acciones_modo[self.modo].setChecked(True)

    def elegir_modo(self, modo: str) -> bool:
        """Cambia de modo; al salir de un modo de Editar con un ajuste sin aplicar, pregunta."""
        if not self.hay_documento or modo == self.modo:
            return modo == self.modo
        if modo in MODOS:
            if not self.editar.pedir_modo(modo):
                return False
        elif self.modo in MODOS:
            if not self.editar.resolver_pendiente():
                return False
        elif self.editar.ocupado:
            return False
        self.modo = modo
        self._deshecho.clear()
        if modo in SALIDAS:
            self.sincronizar(modo)
        self._mostrar_pagina()
        self._refrescar()
        return True

    def sincronizar(self, modo: str) -> None:
        """La salida lee la imagen del paso actual si cambió desde la última vez (spec 10.4)."""
        sesion = self.editar.sesion
        if sesion is None:
            return
        paso = sesion.actual
        salida = self.salidas[modo]
        origen = self._origen.get(modo)
        if origen is None or origen[0] is not sesion:
            salida.abrir_documento(sesion.documento())
        elif origen[1] is not paso:
            if hasattr(salida, "cambiar_documento"):
                salida.cambiar_documento(sesion.documento(), sesion.transformacion(origen[1], paso))
            else:
                salida.abrir_documento(sesion.documento())
        self._origen[modo] = (sesion, paso)

    def actual(self) -> QWidget:
        return self.pila.currentWidget()

    def herramienta(self, id_: str) -> Tool:
        return next(h for h in self._herramientas if h.id == id_)

    def _herramienta_del_modo(self) -> Tool:
        return self.salidas.get(self.modo, self.editar)

    def _mostrar_pagina(self) -> None:
        if not self.hay_documento:
            self.inicio.mostrar_recientes(self.recientes.lista())
            self.pila.setCurrentWidget(self.inicio)
            self.columna_historial.hide()
            return
        herramienta = self._herramienta_del_modo()
        if self.pila.currentWidget() is not herramienta:
            self.pila.setCurrentWidget(herramienta)
            self.statusBar().showMessage(herramienta.ultimo_mensaje)
        self.columna_historial.show()
        self.acciones_modo[self.modo].setChecked(True)

    # --- acciones comunes ---

    def exportar(self) -> None:
        if not self.hay_documento:
            return
        herramienta = self._herramienta_del_modo()
        if herramienta is self.editar:
            self.editar._exportar_dialogo()
        else:
            herramienta._exportar_dialogo()

    def _deshace_trazos(self, rehacer: bool = False) -> bool:
        """En Semitonos, Deshacer actúa primero sobre los trazos de pincel del modo (spec 10.4)."""
        if self.modo != "semitonos":
            return False
        semitonos = self.salidas["semitonos"]
        accion = semitonos.accion_rehacer if rehacer else semitonos.accion_deshacer
        return accion.isEnabled()

    def deshacer(self) -> None:
        if self._deshace_trazos():
            self.salidas["semitonos"].deshacer()
            self._deshecho.append("trazo")
        elif self.hay_documento and self.editar.accion_deshacer.isEnabled():
            self.editar.deshacer()
            if self.modo == "semitonos":
                self._deshecho.append("documento")

    def rehacer(self) -> None:
        """Rehace en el orden inverso a lo deshecho; si eso ya no se puede, lo otro."""
        documento = self.editar.accion_rehacer.isEnabled()
        trazo = self._deshace_trazos(rehacer=True)
        primero = self._deshecho.pop() if self._deshecho else "trazo"
        if trazo and (primero == "trazo" or not documento):
            self.salidas["semitonos"].rehacer()
        elif documento:
            self.editar.rehacer()

    def _refrescar(self) -> None:
        hay = self.hay_documento
        libre = self.editar.accion_abrir.isEnabled()  # Editar lo deshabilita durante una tarea
        self.accion_abrir.setEnabled(libre)
        self.boton_abrir.setEnabled(libre)
        self.accion_pegar.setEnabled(libre)
        for accion in self.acciones_modo.values():
            accion.setEnabled(hay and libre)
        if self.modo == "semitonos":
            exportar = self.salidas["semitonos"].accion_exportar.isEnabled()
        elif self.modo == "vectorizar":
            exportar = self.salidas["vectorizar"].accion_exportar_svg.isEnabled()
        else:
            exportar = self.editar.accion_exportar.isEnabled()
        self.accion_exportar.setEnabled(hay and exportar)
        self.accion_deshacer.setEnabled(self._deshace_trazos() or self.editar.accion_deshacer.isEnabled())
        self.accion_rehacer.setEnabled(self._deshace_trazos(rehacer=True) or self.editar.accion_rehacer.isEnabled())

    # --- ventana ---

    def mostrar_equipo(self, texto: str) -> None:
        self.etiqueta_equipo.setText(texto)

    def closeEvent(self, evento) -> None:
        for herramienta in self._herramientas:
            herramienta.detener()
        # Un hilo de trabajo vivo al cerrar Python puede terminar el proceso con error.
        QThreadPool.globalInstance().waitForDone()
        super().closeEvent(evento)
