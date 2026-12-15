"""Controles del panel de Semitonos: grupos, fábricas de controles e ida y vuelta con los ajustes.

`ControlesSemitonos` es una clase mezclable de `HalftoneTool`: los controles quedan como atributos
de la herramienta. Los métodos que llama (`_cambio`, `_vivo`, `activar_cuentagotas`...) son de la
herramienta.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from image_studio.core.halftone.settings import (
    AlphaMode,
    HalftoneSettings,
    KnockoutMode,
    Pattern,
    TintMode,
)
from image_studio.core.edit.settings import CM_POR_PULGADA
from image_studio.pipeline.halftone_session import ANCHO_MAX_CASILLA, ANCHO_MIN_PULGADAS, MARGEN_SUJETO_MM
from image_studio.ui.widgets import Deslizador, GrupoPlegable


NOMBRES_KNOCKOUT = {
    KnockoutMode.NEGRO: "Negro",
    KnockoutMode.BLANCO: "Blanco",
    KnockoutMode.AUTO: "Automático",
    KnockoutMode.ELEGIDO: "Elegido del arte",
    KnockoutMode.NINGUNO: "Ninguno (solo transparencias)",
}
NOMBRES_PATRON = {
    Pattern.REDONDO: "Punto redondo",
    Pattern.DIAMANTE: "Diamante",
    Pattern.ELIPSE: "Elipse",
    Pattern.CUADRADO: "Cuadrado",
    Pattern.LINEA: "Línea",
    Pattern.LINEAS_ONDULADAS: "Líneas onduladas",
    Pattern.PUNTOS_ONDULADOS: "Puntos ondulados",
    Pattern.CRUZ: "Cruz",
    Pattern.ANILLO: "Anillo",
    Pattern.ESTOCASTICO: "Estocástico (sin rejilla)",
}
FRECUENCIAS_LPI = (20, 25, 30, 35, 40, 45)
# Campos de `HalftoneSettings` de cada grupo, para la marca de ajustes ocultos. Impresión y
# Borradores no tienen campos de ajustes.
CAMPOS_POR_GRUPO = {
    "Color a eliminar": ("knockout", "color_elegido"),
    "Limpieza": ("quitar_fondo", "fondo_interior", "colores_borrar", "tolerancia", "encoger_px"),
    "Trama": ("lpi", "angulo", "ajustar_rejilla", "patron"),
    "Degradado": ("alcance", "peso", "tinta", "color_tinta"),
    "Ajuste fino": (
        "descartar", "semitransparencia", "bordes_limpios_px", "restaurar", "punto_minimo_mm", "hueco_minimo_mm",
    ),
    "Tono": ("brillo", "contraste"),
    "Desgaste": ("desgaste", "escala_desgaste_mm", "semilla"),
}
NOMBRES_ALFA = {AlphaMode.TRAMAR: "Tramarlos", AlphaMode.CORTAR: "Corte al 50%"}
NOMBRES_TINTA = {TintMode.ORIGINAL: "Color original", TintMode.UNICA: "Tinta única"}


class ControlesSemitonos:
    def _combo(self, nombres: dict) -> QComboBox:
        combo = QComboBox()
        for valor, texto in nombres.items():
            combo.addItem(texto, valor.value)
        combo.currentIndexChanged.connect(lambda *_: self._cambio())
        return combo

    def _casilla(self, texto: str) -> QCheckBox:
        casilla = QCheckBox(texto)
        casilla.toggled.connect(lambda *_: self._cambio())
        return casilla

    def _deslizador(self, *args, **kwargs) -> Deslizador:
        control = Deslizador(*args, **kwargs)
        control.valueChanged.connect(lambda *_: self._cambio())
        control.gesto_inicio.connect(self._vivo.iniciar_gesto)
        control.gesto_fin.connect(self._vivo.terminar_gesto)
        return control

    def _crear_controles(self) -> QWidget:
        panel = QWidget()
        columna = QVBoxLayout(panel)

        grupo = GrupoPlegable("Preset")
        fila = QHBoxLayout(grupo.contenido())
        self.combo_preset = QComboBox()
        self.combo_preset.activated.connect(lambda *_: self.aplicar_preset(self.combo_preset.currentText()))
        self.boton_guardar_preset = QPushButton("Guardar...")
        self.boton_guardar_preset.clicked.connect(self._guardar_preset_dialogo)
        self.boton_borrar_preset = QPushButton("Borrar")
        self.boton_borrar_preset.clicked.connect(lambda: self.borrar_preset(self.combo_preset.currentText()))
        fila.addWidget(self.combo_preset, 1)
        fila.addWidget(self.boton_guardar_preset)
        fila.addWidget(self.boton_borrar_preset)
        columna.addWidget(grupo)

        self.grupos: dict[str, GrupoPlegable] = {}

        forma = self._grupo(columna, "Color a eliminar", "Color a eliminar (color de la camiseta)")
        self.combo_knockout = self._combo(NOMBRES_KNOCKOUT)
        self.boton_tomar_knockout = QPushButton("Tomar del arte")
        self.boton_tomar_knockout.clicked.connect(lambda: self.activar_cuentagotas("knockout"))
        self.muestra_knockout = QLabel()
        fila = QHBoxLayout()
        fila.addWidget(self.combo_knockout, 1)
        fila.addWidget(self.muestra_knockout)
        fila.addWidget(self.boton_tomar_knockout)
        forma.addRow(fila)

        forma = self._grupo(columna, "Limpieza")
        self.casilla_fondo = self._casilla("Quitar el fondo sólido alrededor del arte")
        self.casilla_interior = self._casilla("Quitar también ese color dentro del arte")
        self.lista_colores = QListWidget()
        self.lista_colores.setMaximumHeight(70)
        self.boton_agregar_color = QPushButton("Agregar color a borrar")
        self.boton_agregar_color.clicked.connect(lambda: self.activar_cuentagotas("borrar"))
        self.boton_quitar_color = QPushButton("Quitar")
        self.boton_quitar_color.clicked.connect(self._quitar_color)
        fila = QHBoxLayout()
        fila.addWidget(self.boton_agregar_color)
        fila.addWidget(self.boton_quitar_color)
        self.control_tolerancia = self._deslizador(0, 50, 1, sufijo=" %")
        self.control_encoger = self._deslizador(0, 10, 1, sufijo=" px")
        forma.addRow(self.casilla_fondo)
        forma.addRow(self.casilla_interior)
        forma.addRow(self.lista_colores)
        forma.addRow(fila)
        forma.addRow("Tolerancia", self.control_tolerancia)
        forma.addRow("Encoger borde", self.control_encoger)

        forma = self._grupo(columna, "Trama")
        self.control_lpi = self._deslizador(10, 85, 1, sufijo=" LPI")
        self.control_angulo = self._deslizador(0, 180, 0.5, decimales=1, sufijo=" °")
        self.casilla_rejilla = self._casilla("Ajustar a la rejilla (sin moiré)")
        self.etiqueta_trama = QLabel()
        self.combo_patron = self._combo(NOMBRES_PATRON)
        forma.addRow("Frecuencia", self.control_lpi)
        forma.addRow("", self._crear_botones_lpi())
        forma.addRow("Ángulo", self.control_angulo)
        forma.addRow(self.casilla_rejilla)
        forma.addRow("Efectiva", self.etiqueta_trama)
        forma.addRow("Patrón", self.combo_patron)

        forma = self._grupo(columna, "Degradado")
        self.control_alcance = self._deslizador(1, 100, 1, sufijo=" %")
        self.control_peso = self._deslizador(-100, 100, 1)
        self.combo_tinta = self._combo(NOMBRES_TINTA)
        self.muestra_tinta = QLabel()
        self.boton_elegir_tinta = QPushButton("Elegir...")
        self.boton_elegir_tinta.clicked.connect(self._elegir_tinta)
        self.boton_tomar_tinta = QPushButton("Tomar del arte")
        self.boton_tomar_tinta.clicked.connect(lambda: self.activar_cuentagotas("tinta"))
        fila = QHBoxLayout()
        fila.addWidget(self.muestra_tinta)
        fila.addWidget(self.boton_elegir_tinta, 1)
        fila.addWidget(self.boton_tomar_tinta, 1)
        forma.addRow("Alcance", self.control_alcance)
        forma.addRow("Peso del punto", self.control_peso)
        forma.addRow("Tinta", self.combo_tinta)
        forma.addRow("Color de tinta", fila)

        forma = self._grupo(columna, "Ajuste fino", plegado=True)
        self.control_descartar = self._deslizador(0, 20, 0.5, decimales=1, sufijo=" %")
        self.combo_alfa = self._combo(NOMBRES_ALFA)
        self.control_bordes = self._deslizador(0, 10, 1, sufijo=" px")
        self.control_restaurar = self._deslizador(0, 100, 1, sufijo=" %")
        self.control_punto = self._deslizador(0, 1, 0.05, decimales=2, sufijo=" mm")
        self.control_hueco = self._deslizador(0, 1, 0.05, decimales=2, sufijo=" mm")
        self.etiqueta_minimos = QLabel()
        forma.addRow("Descartar puntos", self.control_descartar)
        forma.addRow("Semitransparentes", self.combo_alfa)
        forma.addRow("Bordes limpios", self.control_bordes)
        forma.addRow("Restaurar color", self.control_restaurar)
        forma.addRow("Punto mínimo", self.control_punto)
        forma.addRow("Hueco mínimo", self.control_hueco)
        forma.addRow("Equivale a", self.etiqueta_minimos)

        forma = self._grupo(columna, "Tono", plegado=True)
        self.control_brillo = self._deslizador(-100, 100, 1)
        self.control_contraste = self._deslizador(-100, 100, 1)
        forma.addRow("Brillo", self.control_brillo)
        forma.addRow("Contraste", self.control_contraste)

        forma = self._grupo(columna, "Desgaste", plegado=True)
        self.control_desgaste = self._deslizador(0, 100, 1, sufijo=" %")
        self.control_escala_desgaste = self._deslizador(1, 20, 0.5, decimales=1, sufijo=" mm")
        self.casilla_semilla = QSpinBox()
        self.casilla_semilla.setRange(0, 2**31 - 1)
        self.casilla_semilla.setKeyboardTracking(False)
        self.casilla_semilla.valueChanged.connect(lambda *_: self._cambio())
        self.boton_otra_semilla = QPushButton("Otra semilla")
        self.boton_otra_semilla.clicked.connect(self._otra_semilla)
        fila = QHBoxLayout()
        fila.addWidget(self.casilla_semilla, 1)
        fila.addWidget(self.boton_otra_semilla)
        forma.addRow("Cantidad", self.control_desgaste)
        forma.addRow("Escala", self.control_escala_desgaste)
        forma.addRow("Semilla", fila)

        forma = self._grupo(columna, "Impresión")
        self.casilla_ancho = QDoubleSpinBox()
        # En centímetros; la sesión trabaja en pulgadas (300 DPI).
        self.casilla_ancho.setRange(ANCHO_MIN_PULGADAS * CM_POR_PULGADA, ANCHO_MAX_CASILLA * CM_POR_PULGADA)
        self.casilla_ancho.setDecimals(2)
        self.casilla_ancho.setSuffix(" cm")
        self.casilla_ancho.setKeyboardTracking(False)
        self.casilla_ancho.valueChanged.connect(self.cambiar_ancho)
        self.etiqueta_pixeles = QLabel()
        forma.addRow("Ancho a 300 DPI", self.casilla_ancho)
        forma.addRow("Píxeles", self.etiqueta_pixeles)

        forma = self._grupo(columna, "Borradores", plegado=True)
        self.casilla_pincel = QDoubleSpinBox()
        self.casilla_pincel.setRange(0.1, 7.5)
        self.casilla_pincel.setSingleStep(0.1)
        self.casilla_pincel.setValue(0.8)
        self.casilla_pincel.setSuffix(" cm")
        self.casilla_pincel.valueChanged.connect(lambda *_: self._actualizar_estado())
        forma.addRow("Tamaño del pincel", self.casilla_pincel)
        # Spec 12.2: la máscara de la IA se suma como Proteger.
        self.boton_proteger_ia = QPushButton("Proteger sujeto con IA")
        self.boton_proteger_ia.setToolTip(
            "Detecta personajes y objetos y los marca con Proteger: salen sólidos y los efectos de "
            "alrededor (resplandor, humo) en puntos. Se deshace con Ctrl+Z y se corrige con los pinceles."
        )
        self.boton_proteger_ia.clicked.connect(self.proteger_sujeto)
        self.casilla_margen_ia = QDoubleSpinBox()
        self.casilla_margen_ia.setRange(-MARGEN_SUJETO_MM, MARGEN_SUJETO_MM)
        self.casilla_margen_ia.setSingleStep(0.1)
        self.casilla_margen_ia.setDecimals(1)
        self.casilla_margen_ia.setValue(0.0)
        self.casilla_margen_ia.setSuffix(" mm")
        self.casilla_margen_ia.setToolTip("Negativo encoge la zona protegida; positivo la expande.")
        forma.addRow(self.boton_proteger_ia)
        forma.addRow("Margen", self.casilla_margen_ia)
        ayuda = QLabel("Proteger: zonas que no deben tramarse (texto pequeño, caras).")
        ayuda.setWordWrap(True)
        forma.addRow(ayuda)
        columna.addStretch(1)
        return panel

    def _grupo(self, columna: QVBoxLayout, nombre: str, titulo: str | None = None,
               plegado: bool = False) -> QFormLayout:
        """Agrega un grupo plegable a la columna y devuelve el formulario de su contenido."""
        grupo = GrupoPlegable(titulo or nombre, plegado=plegado)
        self.grupos[nombre] = grupo
        columna.addWidget(grupo)
        return QFormLayout(grupo.contenido())

    def _marcar_grupos(self, ajustes: HalftoneSettings) -> None:
        """Punto en los grupos con algún ajuste distinto del preset activo (spec 10.4)."""
        referencia = self.preset_activo() or HalftoneSettings()
        for nombre, campos in CAMPOS_POR_GRUPO.items():
            distinto = any(getattr(ajustes, campo) != getattr(referencia, campo) for campo in campos)
            self.grupos[nombre].set_marca(distinto)

    def _crear_botones_lpi(self) -> QWidget:
        """Frecuencias habituales a un clic (spec 10.3). Siguen al LPI pedido, sin estado propio."""
        fila = QWidget()
        disposicion = QHBoxLayout(fila)
        disposicion.setContentsMargins(0, 0, 0, 0)
        disposicion.setSpacing(2)
        self.grupo_lpi = QButtonGroup(fila)
        self.botones_lpi: dict[int, QToolButton] = {}
        for valor in FRECUENCIAS_LPI:
            # QToolButton y no QPushButton: el mínimo de ancho de este último no cabe seis veces en el panel.
            boton = QToolButton()
            boton.setText(str(valor))
            boton.setCheckable(True)
            boton.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            boton.setToolTip(f"{valor} LPI")
            boton.clicked.connect(lambda _=False, v=valor: self.control_lpi.setValue(v))
            self.grupo_lpi.addButton(boton)
            self.botones_lpi[valor] = boton
            disposicion.addWidget(boton)
        return fila

    def _marcar_frecuencia(self, lpi: float) -> None:
        self.grupo_lpi.setExclusive(False)
        for valor, boton in self.botones_lpi.items():
            boton.setChecked(lpi == valor)
        self.grupo_lpi.setExclusive(True)

    def ajustes_actuales(self) -> HalftoneSettings:
        colores = tuple(
            self.lista_colores.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.lista_colores.count())
        )
        return HalftoneSettings(
            knockout=self.combo_knockout.currentData(),
            color_elegido=self._color_elegido,
            quitar_fondo=self.casilla_fondo.isChecked(),
            fondo_interior=self.casilla_interior.isChecked(),
            colores_borrar=colores,
            tolerancia=self.control_tolerancia.value(),
            encoger_px=int(self.control_encoger.value()),
            lpi=self.control_lpi.value(),
            angulo=self.control_angulo.value(),
            ajustar_rejilla=self.casilla_rejilla.isChecked(),
            patron=self.combo_patron.currentData(),
            alcance=self.control_alcance.value(),
            peso=self.control_peso.value(),
            descartar=self.control_descartar.value(),
            semitransparencia=self.combo_alfa.currentData(),
            bordes_limpios_px=int(self.control_bordes.value()),
            restaurar=self.control_restaurar.value(),
            brillo=self.control_brillo.value(),
            contraste=self.control_contraste.value(),
            tinta=self.combo_tinta.currentData(),
            color_tinta=self._color_tinta,
            punto_minimo_mm=self.control_punto.value(),
            hueco_minimo_mm=self.control_hueco.value(),
            desgaste=self.control_desgaste.value(),
            escala_desgaste_mm=self.control_escala_desgaste.value(),
            semilla=self.casilla_semilla.value(),
        )

    def fijar_ajustes(self, **cambios) -> None:
        """Cambia varios ajustes a la vez con un solo recálculo (lo usan las interacciones del lienzo)."""
        self.cargar_ajustes(replace(self.ajustes_actuales(), **cambios))

    def cargar_ajustes(self, ajustes: HalftoneSettings) -> None:
        self._cargando_controles = True
        try:
            self.combo_knockout.setCurrentIndex(self.combo_knockout.findData(ajustes.knockout.value))
            self._color_elegido = ajustes.color_elegido
            self.casilla_fondo.setChecked(ajustes.quitar_fondo)
            self.casilla_interior.setChecked(ajustes.fondo_interior)
            self.lista_colores.clear()
            for color in ajustes.colores_borrar:
                self._agregar_item_color(color)
            self.control_tolerancia.setValue(ajustes.tolerancia)
            self.control_encoger.setValue(ajustes.encoger_px)
            self.control_lpi.setValue(ajustes.lpi)
            self.control_angulo.setValue(ajustes.angulo)
            self.casilla_rejilla.setChecked(ajustes.ajustar_rejilla)
            self.combo_patron.setCurrentIndex(self.combo_patron.findData(ajustes.patron.value))
            self.control_alcance.setValue(ajustes.alcance)
            self.control_peso.setValue(ajustes.peso)
            self.control_descartar.setValue(ajustes.descartar)
            self.combo_alfa.setCurrentIndex(self.combo_alfa.findData(ajustes.semitransparencia.value))
            self.control_bordes.setValue(ajustes.bordes_limpios_px)
            self.control_restaurar.setValue(ajustes.restaurar)
            self.control_brillo.setValue(ajustes.brillo)
            self.control_contraste.setValue(ajustes.contraste)
            self.combo_tinta.setCurrentIndex(self.combo_tinta.findData(ajustes.tinta.value))
            self._color_tinta = ajustes.color_tinta
            self.control_punto.setValue(ajustes.punto_minimo_mm)
            self.control_hueco.setValue(ajustes.hueco_minimo_mm)
            self.control_desgaste.setValue(ajustes.desgaste)
            self.control_escala_desgaste.setValue(ajustes.escala_desgaste_mm)
            self.casilla_semilla.setValue(ajustes.semilla)
        finally:
            self._cargando_controles = False
        self._cambio()
