"""Diálogo de exportación: formato, fondo, color, recorte, margen, DPI y preparar para DTF.

Con el tamaño y los DPI del documento avisa de baja resolución (spec 12.2).
"""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from image_studio.core.export import FORMATOS_SALIDA, ExportSettings, Fondo
from image_studio.core.revision_dtf import aviso_resolucion


class ExportDialog(QDialog):
    def __init__(self, ajustes: ExportSettings | None = None, parent=None,
                 tamano_px: tuple[int, int] | None = None, dpi_documento: float | None = None):
        super().__init__(parent)
        self._tamano_px = tamano_px
        self._dpi_documento = dpi_documento
        self.setWindowTitle("Exportar")
        ajustes = ajustes or ExportSettings()
        self._color = ajustes.color

        self.combo_formato = QComboBox()
        self.combo_formato.addItems(list(FORMATOS_SALIDA))
        self.combo_formato.setCurrentText(ajustes.formato)
        self.combo_fondo = QComboBox()
        self.combo_fondo.addItems([f.value for f in Fondo])
        self.combo_fondo.setCurrentText(ajustes.fondo.value)
        self.boton_color = QPushButton()
        self.boton_color.clicked.connect(self._elegir_color)
        self.check_recortar = QCheckBox("Recortar al contenido")
        self.check_recortar.setChecked(ajustes.recortar)
        self.spin_margen = QSpinBox()
        self.spin_margen.setRange(0, 2000)
        self.spin_margen.setSuffix(" px")
        self.spin_margen.setValue(ajustes.margen_px)
        self.spin_dpi = QSpinBox()
        self.spin_dpi.setRange(0, 2400)
        self.spin_dpi.setSpecialValueText("Sin cambiar")
        self.spin_dpi.setValue(ajustes.dpi or 0)
        self.check_dtf = QCheckBox("Preparar para DTF (sin semitransparencias)")
        self.check_dtf.setChecked(ajustes.alfa_dtf)
        self.check_dtf.setToolTip(
            "El film DTF imprime la base blanca también bajo los bordes semitransparentes y deja un halo."
        )
        self.spin_umbral = QSpinBox()
        self.spin_umbral.setRange(1, 99)
        self.spin_umbral.setSuffix(" %")
        self.spin_umbral.setValue(round(ajustes.umbral_alfa * 100))
        self.spin_contraer = QSpinBox()
        self.spin_contraer.setRange(0, 5)
        self.spin_contraer.setSuffix(" px")
        self.spin_contraer.setValue(ajustes.contraer_px)
        self.spin_motas = QDoubleSpinBox()
        self.spin_motas.setRange(0.0, 1.0)
        self.spin_motas.setSingleStep(0.05)
        self.spin_motas.setDecimals(2)
        self.spin_motas.setSuffix(" mm")
        self.spin_motas.setValue(ajustes.motas_mm)
        self.aviso = QLabel("JPG no admite transparencia: se exporta con fondo blanco.")
        self.aviso.setWordWrap(True)
        self.aviso_resolucion = QLabel()
        self.aviso_resolucion.setObjectName("aviso")
        self.aviso_resolucion.setWordWrap(True)

        formulario = QFormLayout()
        formulario.addRow("Formato", self.combo_formato)
        formulario.addRow("Fondo", self.combo_fondo)
        formulario.addRow("Color", self.boton_color)
        formulario.addRow("", self.check_recortar)
        formulario.addRow("Margen", self.spin_margen)
        formulario.addRow("DPI", self.spin_dpi)
        formulario.addRow("", self.check_dtf)
        formulario.addRow("Umbral", self.spin_umbral)
        formulario.addRow("Contraer borde", self.spin_contraer)
        formulario.addRow("Quitar motas", self.spin_motas)
        botones = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        diseno = QVBoxLayout(self)
        diseno.addLayout(formulario)
        diseno.addWidget(self.aviso)
        diseno.addWidget(self.aviso_resolucion)
        diseno.addWidget(botones)

        for senal in (self.combo_formato.currentTextChanged, self.combo_fondo.currentTextChanged):
            senal.connect(self._actualizar)
        self.check_recortar.toggled.connect(self._actualizar)
        self.check_dtf.toggled.connect(self._actualizar)
        self.spin_dpi.valueChanged.connect(self._actualizar)
        self._actualizar()

    def ajustes(self) -> ExportSettings:
        return ExportSettings(
            formato=self.combo_formato.currentText(),
            fondo=Fondo(self.combo_fondo.currentText()),
            color=self._color,
            recortar=self.check_recortar.isChecked(),
            margen_px=self.spin_margen.value(),
            dpi=self.spin_dpi.value() or None,
            alfa_dtf=self.check_dtf.isChecked(),
            umbral_alfa=self.spin_umbral.value() / 100,
            contraer_px=self.spin_contraer.value(),
            motas_mm=round(self.spin_motas.value(), 2),
        )

    def set_color(self, color: tuple[int, int, int]) -> None:
        self._color = tuple(color)
        self._actualizar()

    def _elegir_color(self) -> None:
        elegido = QColorDialog.getColor(QColor(*self._color), self, "Color de fondo")
        if elegido.isValid():
            self.set_color((elegido.red(), elegido.green(), elegido.blue()))

    def _actualizar(self, *_) -> None:
        r, g, b = self._color
        self.boton_color.setText(f"#{r:02X}{g:02X}{b:02X}")
        self.boton_color.setStyleSheet(f"background-color: rgb({r}, {g}, {b});")
        self.boton_color.setEnabled(self.combo_fondo.currentText() == Fondo.COLOR.value)
        self.spin_margen.setEnabled(self.check_recortar.isChecked())
        transparente_en_jpg = (
            self.combo_formato.currentText() == "jpg"
            and self.combo_fondo.currentText() == Fondo.TRANSPARENTE.value
        )
        self.aviso.setHidden(not transparente_en_jpg)
        admite_dtf = (
            self.combo_formato.currentText() in ("png", "webp")
            and self.combo_fondo.currentText() == Fondo.TRANSPARENTE.value
        )
        self.check_dtf.setEnabled(admite_dtf)
        for control in (self.spin_umbral, self.spin_contraer, self.spin_motas):
            control.setEnabled(admite_dtf and self.check_dtf.isChecked())
        texto = None
        if self._tamano_px is not None and self._dpi_documento:
            # Fijar los DPI al exportar cambia el tamaño de impresión, no los píxeles.
            texto = aviso_resolucion(float(self.spin_dpi.value() or self._dpi_documento), self._tamano_px)
        self.aviso_resolucion.setText(texto or "")
        self.aviso_resolucion.setHidden(texto is None)
