"""Espacio de trabajo único: una imagen, una barra de modos y el panel del modo activo (spec 10).

Editar es el dueño del documento y de su historial. Semitonos y Vectorizar son salidas: al
activarse leen la imagen del paso actual y, si cambió, se recalculan con sus mismos ajustes.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool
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
from image_studio.core.memoria import hay_holgura
from image_studio.pipeline.recientes import RecentStore
from image_studio.tools.base import Tool
from image_studio.tools.edit.panel import ATAJOS_MODO, MODOS, NOMBRES_MODO, EditTool
from image_studio.ui.inicio import PantallaInicio
from image_studio.ui.tema import BLANCO, icono

FILTRO_IMAGENES = "Imágenes (" + " ".join(f"*{e}" for e in sorted(FORMATOS_ENTRADA)) + ")"
SALIDAS = ("semitonos", "vectorizar")
NOMBRES_SALIDA = {"semitonos": "Semitonos", "vectorizar": "Vectorizar"}
# Barra de modos (spec 11.3): nombre corto e ícono; el nombre completo va en el consejo.
NOMBRES_CORTOS = {
    "recortar": "Recortar", "tono": "Tono", "tamano": "Tamaño", "quitar_fondo": "Fondo",
    "semitonos": "Semitonos", "vectorizar": "Vectorizar",
}
ICONOS_MODO = {
    "recortar": "crop", "tono": "adjustments-horizontal", "tamano": "dimensions", "quitar_fondo": "wand",
    "semitonos": "grain", "vectorizar": "vector-bezier",
}
LADO_ICONO = 18
ANCHO_HISTORIAL = 200
MEMORIA_LIBRE_DESEADA = 2 * 2**30
"""Al dejar Semitonos o Vectorizar con menos RAM libre que esto, sus cachés se sueltan."""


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
            herramienta.estado_cambio.connect(self._refrescar)

        self.historial = editar.historial
        self.columna_historial = QWidget()
        columna = QVBoxLayout(self.columna_historial)
        columna.setContentsMargins(6, 6, 6, 6)
        titulo_historial = QLabel("Historial")
        titulo_historial.setObjectName("tituloColumna")
        columna.addWidget(titulo_historial)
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
        editar.otros_cambios = self._cambios_de_salidas
        editar.documento_cambio.connect(self._documento_cambio)
        editar.archivo_abierto.connect(self.recientes.agregar)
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

    def _accion(self, texto: str, atajos: list[str], funcion, consejo: str = "", icono_: str = "") -> QAction:
        accion = QAction(texto, self)
        if icono_:
            accion.setIcon(icono(icono_))
        accion.setShortcuts([QKeySequence(a) for a in atajos])
        accion.setToolTip(consejo or texto)
        accion.triggered.connect(funcion)
        self.addAction(accion)
        return accion

    def _boton(self, accion: QAction, con_texto: bool) -> QToolButton:
        boton = QToolButton()
        boton.setDefaultAction(accion)
        boton.setIconSize(QSize(LADO_ICONO, LADO_ICONO))
        estilo = Qt.ToolButtonStyle
        boton.setToolButtonStyle(estilo.ToolButtonTextBesideIcon if con_texto else estilo.ToolButtonIconOnly)
        return boton

    def _segmento(self, modos: tuple[str, ...]) -> QWidget:
        """Bloque de modos que se ven como un interruptor de varias posiciones."""
        segmento = QWidget()
        segmento.setObjectName("segmento")
        fila = QHBoxLayout(segmento)
        fila.setContentsMargins(3, 3, 3, 3)
        fila.setSpacing(2)
        for modo in modos:
            fila.addWidget(self._boton(self.acciones_modo[modo], con_texto=True))
        return segmento

    def _crear_barra(self) -> None:
        self.accion_abrir = self._accion("Abrir", ["Ctrl+O"], lambda *_: self._abrir_dialogo(), "Abrir una imagen (Ctrl+O)", "folder-open")
        self.menu_recientes = QMenu("Recientes", self)
        self.menu_recientes.aboutToShow.connect(self._llenar_menu_recientes)
        self.boton_abrir = self._boton(self.accion_abrir, con_texto=True)
        self.boton_abrir.setMenu(self.menu_recientes)
        self.boton_abrir.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.accion_pegar = self._accion("Pegar", ["Ctrl+V"], lambda *_: self.pegar(), "Pegar una imagen del portapapeles (Ctrl+V)", "clipboard")
        self.accion_exportar = self._accion("Exportar", ["Ctrl+Shift+S"], lambda *_: self.exportar(), "Exportar el resultado del modo actual (Ctrl+Shift+S)", "download")
        self.accion_deshacer = self._accion("Deshacer", ["Ctrl+Z"], lambda *_: self.deshacer(), "Deshacer (Ctrl+Z)", "arrow-back-up")
        self.accion_rehacer = self._accion("Rehacer", ["Ctrl+Y", "Ctrl+Shift+Z"], lambda *_: self.rehacer(), "Rehacer (Ctrl+Y)", "arrow-forward-up")

        self.grupo_modos = QActionGroup(self)
        self.acciones_modo: dict[str, QAction] = {}
        for modo in (*MODOS, *SALIDAS):
            nombre = NOMBRES_MODO.get(modo) or NOMBRES_SALIDA[modo]
            atajo = ATAJOS_MODO.get(modo)
            accion = self._accion(
                NOMBRES_CORTOS[modo], [atajo] if atajo else [], lambda *_, m=modo: self._accion_modo(m),
                f"{nombre} ({atajo})" if atajo else nombre,
            )
            accion.setIcon(icono(ICONOS_MODO[modo], marcado=BLANCO))
            accion.setCheckable(True)
            self.grupo_modos.addAction(accion)
            self.acciones_modo[modo] = accion

        self.barra = QToolBar("Principal")
        self.barra.setObjectName("barraPrincipal")
        self.barra.setMovable(False)
        self.barra.setFloatable(False)
        self.barra.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.barra.addWidget(self.boton_abrir)
        self.barra.addWidget(self._boton(self.accion_pegar, con_texto=False))
        self.barra.addWidget(self._boton(self.accion_exportar, con_texto=True))
        self.barra.addSeparator()
        self.barra.addWidget(self._boton(self.accion_deshacer, con_texto=False))
        self.barra.addWidget(self._boton(self.accion_rehacer, con_texto=False))
        self.barra.addSeparator()
        self.barra.addWidget(self._segmento(MODOS))
        self.barra.addSeparator()
        self.barra.addWidget(self._segmento(SALIDAS))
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

    @property
    def ocupada(self) -> bool:
        """Alguna herramienta trabaja en segundo plano (abrir, preparar, exportar)."""
        return any(h.ocupado for h in self._herramientas)

    def _avisar_ocupada(self) -> bool:
        if self.ocupada:
            self.statusBar().showMessage("Espera a que termine la tarea en curso (Esc la cancela)")
        return self.ocupada

    def abrir(self, ruta: str | Path) -> bool:
        """Abre la imagen; las grandes se cargan en segundo plano y llegan a recientes al abrirse."""
        if self._avisar_ocupada():
            return False
        return self.editar.abrir(Path(ruta))

    def pegar(self) -> bool:
        if self._avisar_ocupada():
            return False
        return self.editar.pegar()

    def _cambios_de_salidas(self) -> list[str]:
        """Lo que Semitonos y Vectorizar perderían si se reemplaza o se cierra el documento."""
        return [texto for salida in self.salidas.values() if (texto := salida.cambios_sin_exportar())]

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
        sesion = self.editar.sesion
        for modo in SALIDAS:
            origen = self._origen.get(modo)
            if origen is not None and origen[0] is not sesion:
                # Otra imagen: lo de la anterior (su historial entero, vía el paso guardado, y lo
                # calculado por la salida) se suelta ya, no al volver a ese modo.
                del self._origen[modo]
                self.salidas[modo].liberar_documento()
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
        if self._avisar_ocupada():
            return False
        if modo in MODOS:
            if not self.editar.pedir_modo(modo):
                return False
        elif self.modo in MODOS:
            if not self.editar.resolver_pendiente():
                return False
        elif self.editar.ocupado:
            return False
        anterior, self.modo = self.modo, modo
        self._deshecho.clear()
        if anterior in SALIDAS and not hay_holgura(MEMORIA_LIBRE_DESEADA):
            self.salidas[anterior].liberar_caches()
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
        # Sin copia: ningún paso del historial se modifica en el lugar y las salidas solo leen.
        doc = sesion.documento_compartido()
        if origen is None or origen[0] is not sesion:
            salida.abrir_documento(doc)
        elif origen[1] is not paso:
            if hasattr(salida, "cambiar_documento"):
                salida.cambiar_documento(doc, sesion.transformacion(origen[1], paso))
            else:
                salida.abrir_documento(doc)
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
        if self.ocupada:
            return
        if self._deshace_trazos():
            self.salidas["semitonos"].deshacer()
            self._deshecho.append("trazo")
        elif self.hay_documento and self.editar.accion_deshacer.isEnabled():
            self.editar.deshacer()
            if self.modo == "semitonos":
                self._deshecho.append("documento")

    def rehacer(self) -> None:
        """Rehace en el orden inverso a lo deshecho; si eso ya no se puede, lo otro."""
        if self.ocupada:
            return
        documento = self.editar.accion_rehacer.isEnabled()
        trazo = self._deshace_trazos(rehacer=True)
        primero = self._deshecho.pop() if self._deshecho else "trazo"
        if trazo and (primero == "trazo" or not documento):
            self.salidas["semitonos"].rehacer()
        elif documento:
            self.editar.rehacer()

    def _refrescar(self) -> None:
        hay = self.hay_documento
        # Editar deshabilita abrir durante sus tareas; las salidas avisan con estado_cambio.
        libre = self.editar.accion_abrir.isEnabled() and not any(s.ocupado for s in self.salidas.values())
        self.historial.setEnabled(libre)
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
        self.accion_deshacer.setEnabled(libre and (self._deshace_trazos() or self.editar.accion_deshacer.isEnabled()))
        self.accion_rehacer.setEnabled(libre and (self._deshace_trazos(rehacer=True) or self.editar.accion_rehacer.isEnabled()))

    # --- ventana ---

    def mostrar_equipo(self, texto: str) -> None:
        self.etiqueta_equipo.setText(texto)

    def closeEvent(self, evento) -> None:
        if not self.editar.confirmar_descarte():
            evento.ignore()
            return
        for herramienta in self._herramientas:
            herramienta.detener()
        # Un hilo de trabajo vivo al cerrar Python puede terminar el proceso con error, así que hay
        # que esperarlo; la carga del modelo puede tardar unos 15 s. Se oculta la ventana antes
        # para que la persona la vea cerrarse al instante en vez de congelada.
        if QThreadPool.globalInstance().activeThreadCount():
            self.hide()
        QThreadPool.globalInstance().waitForDone()
        super().closeEvent(evento)
