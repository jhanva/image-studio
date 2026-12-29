"""Controles del modo Mejorar imagen de Editar (spec-mejorar): ajustes, previsualizar y progreso."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

TIPOS = (("Dibujo", "dibujo"), ("Foto", "foto"))
INTENSIDADES = (("Suave (tope 1920 px)", "suave"), ("Media (tope 1440 px)", "media"), ("Fuerte (tope 960 px)", "fuerte"))
SALIDAS_TAMANO = (("Original", 1), ("x2", 2), ("x4", 4), ("Ancho personalizado", "ancho"), ("Alto personalizado", "alto"))
LADO_MAXIMO = 30_000


def _combo(entradas, inicial) -> QComboBox:
    combo = QComboBox()
    for texto, dato in entradas:
        combo.addItem(texto, dato)
    combo.setCurrentIndex(combo.findData(inicial))
    return combo


class PanelMejorar(QWidget):
    cambiado = Signal()
    """Cambiaron los ajustes: la vista previa que hubiera ya no corresponde."""
    previsualizar = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._ancho = self._alto = 1
        self.combo_tipo = _combo(TIPOS, "dibujo")
        self.combo_intensidad = _combo(INTENSIDADES, "fuerte")
        self.combo_salida = _combo(SALIDAS_TAMANO, 1)
        self.spin_lado = QSpinBox()
        self.spin_lado.setRange(1, LADO_MAXIMO)
        self.spin_lado.setSuffix(" px")
        self.etiqueta_tamano = QLabel()
        forma = QFormLayout()
        forma.addRow("Tipo", self.combo_tipo)
        forma.addRow("Intensidad", self.combo_intensidad)
        forma.addRow("Salida", self.combo_salida)
        forma.addRow("Medida", self.spin_lado)
        forma.addRow("Resultado", self.etiqueta_tamano)

        self.boton_previsualizar = QPushButton("Previsualizar")
        self.boton_previsualizar.setAutoDefault(False)
        self.boton_previsualizar.clicked.connect(lambda *_: self.previsualizar.emit())
        self.barra_progreso = QProgressBar()
        self.barra_progreso.setRange(0, 100)
        self.barra_progreso.hide()
        self.etiqueta_estado = QLabel()
        self.etiqueta_estado.setWordWrap(True)

        columna = QVBoxLayout(self)
        columna.addLayout(forma)
        columna.addWidget(self.boton_previsualizar)
        columna.addWidget(self.barra_progreso)
        columna.addWidget(self.etiqueta_estado)
        columna.addStretch(1)

        self.combo_tipo.currentIndexChanged.connect(lambda *_: self.cambiado.emit())
        self.combo_intensidad.currentIndexChanged.connect(lambda *_: self.cambiado.emit())
        self.combo_salida.currentIndexChanged.connect(lambda *_: self._cambio_salida())
        self.spin_lado.valueChanged.connect(lambda *_: self._cambio_medida())

    def cargar(self, ancho: int, alto: int) -> None:
        """Tamaño de la imagen actual; las elecciones se conservan."""
        self._ancho, self._alto = ancho, alto
        self.etiqueta_estado.clear()
        self._ajustar_medida()

    def opciones(self) -> dict:
        salida = self.combo_salida.currentData()
        opciones = {
            "tipo": self.combo_tipo.currentData(), "intensidad": self.combo_intensidad.currentData(),
            "escala": 1, "ancho": None, "alto": None,
        }
        if isinstance(salida, str):
            self.spin_lado.interpretText()
            opciones[salida] = self.spin_lado.value()
        else:
            opciones["escala"] = salida
        return opciones

    def tamano_salida(self) -> tuple[int, int]:
        salida = self.combo_salida.currentData()
        valor = self.spin_lado.value()
        if salida == "ancho":
            return valor, max(1, round(self._alto * valor / self._ancho))
        if salida == "alto":
            return max(1, round(self._ancho * valor / self._alto)), valor
        return self._ancho * salida, self._alto * salida

    def fijar_procesando(self, procesando: bool) -> None:
        for control in (self.combo_tipo, self.combo_intensidad, self.combo_salida, self.boton_previsualizar):
            control.setEnabled(not procesando)
        self.spin_lado.setEnabled(not procesando and isinstance(self.combo_salida.currentData(), str))
        self.barra_progreso.setVisible(procesando)

    def _ajustar_medida(self) -> None:
        salida = self.combo_salida.currentData()
        if isinstance(salida, str):
            self.spin_lado.blockSignals(True)
            self.spin_lado.setValue(self._ancho if salida == "ancho" else self._alto)
            self.spin_lado.blockSignals(False)
        self.spin_lado.setEnabled(isinstance(salida, str))
        self._mostrar_tamano()

    def _mostrar_tamano(self) -> None:
        ancho, alto = self.tamano_salida()
        self.etiqueta_tamano.setText(f"{ancho} x {alto} px")

    def _cambio_salida(self) -> None:
        self._ajustar_medida()
        self.cambiado.emit()

    def _cambio_medida(self) -> None:
        self._mostrar_tamano()
        self.cambiado.emit()
