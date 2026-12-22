"""Panel del modo Quitar fondo de Editar (spec-editar 8.3): preset, quitar fondo y pinceles."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from image_studio.pipeline.presets_store import PresetStore
from image_studio.pipeline.settings import PRESET_FONDO as PRESET_INICIAL
from image_studio.pipeline.settings import PRESETS, PipelineSettings
from image_studio.ui.widgets import GrupoPlegable


class PanelQuitarFondo(QWidget):
    """Controles del modo. Las acciones de los pinceles son de la herramienta y se muestran aquí."""

    quitar = Signal()
    guardar_preset = Signal()
    borrar_preset = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        columna = QVBoxLayout(self)

        grupo = GrupoPlegable("Quitar fondo")
        forma = QFormLayout(grupo.contenido())
        self.combo_preset = QComboBox()
        self.combo_preset.currentTextChanged.connect(lambda *_: self._actualizar_borrar())
        self.boton_guardar_preset = QPushButton("Guardar...")
        self.boton_guardar_preset.clicked.connect(self.guardar_preset)
        self.boton_borrar_preset = QPushButton("Borrar")
        self.boton_borrar_preset.clicked.connect(self.borrar_preset)
        fila = QHBoxLayout()
        fila.addWidget(self.combo_preset, 1)
        fila.addWidget(self.boton_guardar_preset)
        fila.addWidget(self.boton_borrar_preset)
        forma.addRow("Preset", fila)
        self.boton_quitar = QPushButton("Quitar fondo")
        self.boton_quitar.setToolTip("Quitar fondo (Ctrl+R). La primera vez carga el modelo")
        self.boton_quitar.clicked.connect(self.quitar)
        forma.addRow(self.boton_quitar)
        columna.addWidget(grupo)

        grupo = GrupoPlegable("Pinceles")
        forma = QFormLayout(grupo.contenido())
        self.fila_pinceles = QHBoxLayout()
        self.fila_pinceles.setSpacing(2)
        forma.addRow(self.fila_pinceles)
        self.spin_radio = QSpinBox()
        self.spin_radio.setRange(1, 500)
        self.spin_radio.setValue(30)
        self.spin_radio.setSuffix(" px")
        self.spin_dureza = QSpinBox()
        self.spin_dureza.setRange(0, 100)
        self.spin_dureza.setValue(80)
        self.spin_dureza.setSuffix(" %")
        forma.addRow("Radio", self.spin_radio)
        forma.addRow("Dureza", self.spin_dureza)
        ayuda = QLabel(
            "Conservar recupera lo que se quitó de más, Borrar quita lo que sobró y Refinar borde "
            "recalcula el borde en pelo y zonas suaves. Ctrl+Z deshace trazo por trazo hasta aplicar."
        )
        ayuda.setWordWrap(True)
        forma.addRow(ayuda)
        columna.addWidget(grupo)
        columna.addStretch(1)

    def poner_pinceles(self, acciones: list[QAction]) -> None:
        for accion in acciones:
            boton = QToolButton()
            boton.setDefaultAction(accion)
            boton.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            boton.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.fila_pinceles.addWidget(boton)

    def recargar_presets(self, presets: PresetStore, seleccion: str | None = None) -> None:
        actual = seleccion or self.combo_preset.currentText() or PRESET_INICIAL
        self.combo_preset.blockSignals(True)
        self.combo_preset.clear()
        self.combo_preset.addItems(list(presets.todos()))
        indice = self.combo_preset.findText(actual)
        self.combo_preset.setCurrentIndex(indice if indice >= 0 else self.combo_preset.findText(PRESET_INICIAL))
        self.combo_preset.blockSignals(False)
        self._actualizar_borrar()

    def ajustes(self, presets: PresetStore) -> PipelineSettings:
        return presets.todos()[self.combo_preset.currentText()]

    def _actualizar_borrar(self) -> None:
        self.boton_borrar_preset.setEnabled(self.combo_preset.currentText() not in PRESETS)
