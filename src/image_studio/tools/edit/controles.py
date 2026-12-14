"""Paneles contextuales de la herramienta Editar: Recortar, Tono y saturación, Tamaño de imagen."""

from __future__ import annotations

import json

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from image_studio.core.edit.settings import (
    GAMAS,
    TRANSICION,
    Gama,
    HueSaturationSettings,
    ResampleMethod,
    Unidad,
    a_px,
    desde_px,
)
from image_studio.pipeline.presets_store import config_dir
from image_studio.ui.widgets import Deslizador, GrupoPlegable

# --- Recortar ---

PROPORCIONES = {
    "Libre": None,
    "Original": "original",
    "1:1": 1.0,
    "4:5": 4 / 5,
    "3:2": 3 / 2,
    "16:9": 16 / 9,
    "Personalizada": "personalizada",
}


def _espin(minimo: float, maximo: float, decimales: int = 0, sufijo: str = "", paso: float = 1.0) -> QDoubleSpinBox:
    caja = QDoubleSpinBox()
    caja.setRange(minimo, maximo)
    caja.setDecimals(decimales)
    caja.setSingleStep(paso)
    caja.setSuffix(sufijo)
    caja.setKeyboardTracking(False)
    return caja


class PanelRecorte(QWidget):
    """Proporción, medida de impresión, ángulo, posición y tamaño. Emite `cambiado` al editar."""

    cambiado = Signal()
    enderezar = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cargando = False
        columna = QVBoxLayout(self)
        grupo = GrupoPlegable("Proporción")
        forma = QFormLayout(grupo.contenido())
        self.combo_proporcion = QComboBox()
        self.combo_proporcion.addItems(list(PROPORCIONES))
        self.prop_ancho = _espin(0.1, 1000, 2, paso=1)
        self.prop_alto = _espin(0.1, 1000, 2, paso=1)
        self.prop_ancho.setValue(1)
        self.prop_alto.setValue(1)
        self.boton_intercambiar = QPushButton("Intercambiar")
        fila = QHBoxLayout()
        fila.addWidget(self.prop_ancho)
        fila.addWidget(QLabel(":"))
        fila.addWidget(self.prop_alto)
        fila.addWidget(self.boton_intercambiar)
        forma.addRow("Tipo", self.combo_proporcion)
        forma.addRow("Ancho : alto", fila)
        columna.addWidget(grupo)

        grupo = GrupoPlegable("Medida de impresión")
        forma = QFormLayout(grupo.contenido())
        self.casilla_medida = QCheckBox("Recortar a una medida y resolución")
        self.medida_ancho = _espin(0.1, 500, 2, paso=0.5)
        self.medida_alto = _espin(0.1, 500, 2, paso=0.5)
        self.medida_ancho.setValue(10)
        self.medida_alto.setValue(15)
        self.medida_unidad = QComboBox()
        self.medida_unidad.addItem("cm", Unidad.CM.value)
        self.medida_unidad.addItem("in", Unidad.PULGADAS.value)
        self.medida_dpi = _espin(1, 2400, 0, " DPI")
        self.medida_dpi.setValue(300)
        fila = QHBoxLayout()
        fila.addWidget(self.medida_ancho)
        fila.addWidget(QLabel("x"))
        fila.addWidget(self.medida_alto)
        fila.addWidget(self.medida_unidad)
        forma.addRow(self.casilla_medida)
        forma.addRow("Medida", fila)
        forma.addRow("Resolución", self.medida_dpi)
        columna.addWidget(grupo)

        grupo = GrupoPlegable("Marco")
        forma = QFormLayout(grupo.contenido())
        self.control_angulo = Deslizador(-45, 45, 0.1, decimales=1, sufijo=" °")
        self.boton_enderezar = QPushButton("Enderezar")
        self.boton_enderezar.setCheckable(True)
        self.boton_enderezar.setToolTip("Traza una línea sobre algo que debería estar horizontal o vertical")
        self.caja_x = QSpinBox()
        self.caja_y = QSpinBox()
        self.caja_ancho = QSpinBox()
        self.caja_alto = QSpinBox()
        for caja in (self.caja_x, self.caja_y, self.caja_ancho, self.caja_alto):
            caja.setRange(0, 100000)
            caja.setSuffix(" px")
            caja.setKeyboardTracking(False)
        fila = QHBoxLayout()
        fila.addWidget(self.caja_x)
        fila.addWidget(self.caja_y)
        fila_tam = QHBoxLayout()
        fila_tam.addWidget(self.caja_ancho)
        fila_tam.addWidget(self.caja_alto)
        forma.addRow("Ángulo", self.control_angulo)
        forma.addRow(self.boton_enderezar)
        forma.addRow("Posición x, y", fila)
        forma.addRow("Tamaño", fila_tam)
        columna.addWidget(grupo)
        ayuda = QLabel(
            "Arrastra las manijas para ajustar, dentro para mover y fuera para girar. Shift mantiene la "
            "proporción y Alt escala desde el centro. Enter o doble clic aplica."
        )
        ayuda.setWordWrap(True)
        columna.addWidget(ayuda)
        columna.addStretch(1)

        for senal in (
            self.combo_proporcion.currentIndexChanged,
            self.prop_ancho.valueChanged,
            self.prop_alto.valueChanged,
            self.casilla_medida.toggled,
            self.medida_ancho.valueChanged,
            self.medida_alto.valueChanged,
            self.medida_unidad.currentIndexChanged,
            self.medida_dpi.valueChanged,
            self.control_angulo.valueChanged,
            self.caja_x.valueChanged,
            self.caja_y.valueChanged,
            self.caja_ancho.valueChanged,
            self.caja_alto.valueChanged,
        ):
            senal.connect(self._emitir)
        self.boton_intercambiar.clicked.connect(self._intercambiar)
        self.boton_enderezar.toggled.connect(self.enderezar)
        self._actualizar_habilitados()

    def _emitir(self, *_) -> None:
        self._actualizar_habilitados()
        if not self._cargando:
            self.cambiado.emit()

    def _intercambiar(self) -> None:
        if self.casilla_medida.isChecked():
            a, b = self.medida_ancho.value(), self.medida_alto.value()
            self._cargando = True
            self.medida_ancho.setValue(b)
            self._cargando = False
            self.medida_alto.setValue(a)
        else:
            a, b = self.prop_ancho.value(), self.prop_alto.value()
            self._cargando = True
            self.prop_ancho.setValue(b)
            self._cargando = False
            self.prop_alto.setValue(a)

    def _actualizar_habilitados(self) -> None:
        personalizada = self.combo_proporcion.currentText() == "Personalizada"
        medida = self.casilla_medida.isChecked()
        self.prop_ancho.setEnabled(personalizada and not medida)
        self.prop_alto.setEnabled(personalizada and not medida)
        self.combo_proporcion.setEnabled(not medida)
        for control in (self.medida_ancho, self.medida_alto, self.medida_unidad, self.medida_dpi):
            control.setEnabled(medida)

    def proporcion(self, ancho_img: int, alto_img: int) -> float | None:
        """Ancho / alto pedido, o None si es libre. Con medida de impresión manda la medida."""
        if self.casilla_medida.isChecked():
            return self.medida_ancho.value() / self.medida_alto.value()
        valor = PROPORCIONES[self.combo_proporcion.currentText()]
        if valor == "original":
            return ancho_img / alto_img
        if valor == "personalizada":
            return self.prop_ancho.value() / self.prop_alto.value()
        return valor

    def medida(self):
        if not self.casilla_medida.isChecked():
            return None
        unidad = Unidad(self.medida_unidad.currentData())
        return (self.medida_ancho.value(), self.medida_alto.value(), unidad, self.medida_dpi.value())

    def mostrar_marco(self, rect: QRectF, angulo: float, ancho_img: int, alto_img: int) -> None:
        self._cargando = True
        try:
            for caja, maximo in ((self.caja_x, ancho_img), (self.caja_ancho, ancho_img),
                                 (self.caja_y, alto_img), (self.caja_alto, alto_img)):
                caja.setMaximum(max(1, maximo))
            self.caja_x.setValue(round(rect.left()))
            self.caja_y.setValue(round(rect.top()))
            self.caja_ancho.setValue(round(rect.width()))
            self.caja_alto.setValue(round(rect.height()))
            self.control_angulo.setValue(angulo)
        finally:
            self._cargando = False

    def marco_de_campos(self) -> tuple[QRectF, float]:
        rect = QRectF(self.caja_x.value(), self.caja_y.value(), max(1, self.caja_ancho.value()), max(1, self.caja_alto.value()))
        return rect, self.control_angulo.value()

    def reiniciar(self) -> None:
        self._cargando = True
        self.combo_proporcion.setCurrentIndex(0)
        self.casilla_medida.setChecked(False)
        self.boton_enderezar.setChecked(False)
        self.control_angulo.setValue(0)
        self._cargando = False
        self._actualizar_habilitados()


# --- Tono y saturación ---

NOMBRES_GAMA = {
    Gama.TODOS: "Todos",
    Gama.ROJOS: "Rojos",
    Gama.AMARILLOS: "Amarillos",
    Gama.VERDES: "Verdes",
    Gama.CIANES: "Cianes",
    Gama.AZULES: "Azules",
    Gama.MAGENTAS: "Magentas",
}


class BarraMatices(QWidget):
    """Barra de matices con el rango de la gama: arrastrar lo mueve y la rueda cambia su ancho."""

    rango_cambiado = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(30)
        self._rango: tuple[float, float] | None = None
        self._arrastre: tuple[float, float] | None = None

    def set_rango(self, rango: tuple[float, float] | None) -> None:
        self._rango = rango
        self.update()

    def _matiz(self, x: float) -> float:
        return 360.0 * min(max(x / max(1, self.width()), 0.0), 1.0)

    def paintEvent(self, evento) -> None:
        pintor = QPainter(self)
        r = QRectF(self.rect()).adjusted(1, 4, -1, -4)
        degradado = QLinearGradient(r.topLeft(), r.topRight())
        for i in range(7):
            degradado.setColorAt(i / 6, QColor.fromHsvF((i / 6) % 1.0, 1.0, 1.0))
        pintor.fillRect(r, degradado)
        if self._rango is not None:
            centro, ancho = self._rango
            pintor.setPen(QPen(QColor(255, 255, 255), 2))
            for borde in (-ancho - TRANSICION, -ancho, ancho, ancho + TRANSICION):
                x = r.left() + r.width() * ((centro + borde) % 360.0) / 360.0
                pintor.drawLine(QPointF(x, r.top() - 3), QPointF(x, r.bottom() + 3))
        pintor.end()

    def mousePressEvent(self, evento) -> None:
        if self._rango is not None:
            self._arrastre = (self._matiz(evento.position().x()), self._rango[0])

    def mouseMoveEvent(self, evento) -> None:
        if self._arrastre is not None and self._rango is not None:
            inicio, centro = self._arrastre
            nuevo = (centro + self._matiz(evento.position().x()) - inicio) % 360.0
            self._rango = (nuevo, self._rango[1])
            self.update()
            self.rango_cambiado.emit(*self._rango)

    def mouseReleaseEvent(self, evento) -> None:
        self._arrastre = None

    def wheelEvent(self, evento) -> None:
        if self._rango is not None:
            centro, ancho = self._rango
            ancho = min(180.0, max(5.0, ancho + 5.0 * (1 if evento.angleDelta().y() > 0 else -1)))
            self._rango = (centro, ancho)
            self.update()
            self.rango_cambiado.emit(*self._rango)


class PanelTono(QWidget):
    """Gama, tono, saturación, luminosidad y colorear. `ajustes()` arma HueSaturationSettings."""

    cambiado = Signal()
    herramienta_imagen = Signal(str)  # "ajustar", "tomar", "agregar", "quitar" o ""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ajustes = HueSaturationSettings()
        self._cargando = False
        columna = QVBoxLayout(self)
        grupo = GrupoPlegable("Tono y saturación")
        forma = QFormLayout(grupo.contenido())
        self.combo_gama = QComboBox()
        for gama in GAMAS:
            self.combo_gama.addItem(NOMBRES_GAMA[gama], gama.value)
        self.control_tono = Deslizador(-180, 180, 1)
        self.control_saturacion = Deslizador(-100, 100, 1)
        self.control_luminosidad = Deslizador(-100, 100, 1)
        self.barra = BarraMatices()
        forma.addRow("Gama", self.combo_gama)
        forma.addRow("Tono", self.control_tono)
        forma.addRow("Saturación", self.control_saturacion)
        forma.addRow("Luminosidad", self.control_luminosidad)
        forma.addRow(self.barra)
        fila = QHBoxLayout()
        self.botones_imagen: dict[str, QPushButton] = {}
        for clave, texto, ayuda in (
            ("ajustar", "Ajustar sobre la imagen", "Presiona sobre un color y arrastra: horizontal cambia su saturación; con Ctrl, el tono"),
            ("tomar", "Tomar", "Elige el matiz de la gama con un clic en la imagen"),
            ("agregar", "+", "Amplía la gama hasta el matiz del clic"),
            ("quitar", "-", "Reduce la gama para dejar fuera el matiz del clic"),
        ):
            boton = QPushButton(texto)
            boton.setCheckable(True)
            boton.setToolTip(ayuda)
            boton.toggled.connect(lambda marcado, c=clave: self._elegir_herramienta(c, marcado))
            self.botones_imagen[clave] = boton
            fila.addWidget(boton)
        forma.addRow(fila)
        columna.addWidget(grupo)

        grupo = GrupoPlegable("Colorear")
        forma = QFormLayout(grupo.contenido())
        self.casilla_colorear = QCheckBox("Toda la imagen de un solo tono")
        self.control_c_tono = Deslizador(0, 360, 1, sufijo=" °")
        self.control_c_saturacion = Deslizador(0, 100, 1)
        self.control_c_luminosidad = Deslizador(-100, 100, 1)
        self.control_c_saturacion.setValue(25)
        forma.addRow(self.casilla_colorear)
        forma.addRow("Tono", self.control_c_tono)
        forma.addRow("Saturación", self.control_c_saturacion)
        forma.addRow("Luminosidad", self.control_c_luminosidad)
        columna.addWidget(grupo)
        columna.addStretch(1)

        self.combo_gama.currentIndexChanged.connect(self._mostrar_gama)
        for control in (self.control_tono, self.control_saturacion, self.control_luminosidad):
            control.valueChanged.connect(self._de_controles)
        for control in (self.control_c_tono, self.control_c_saturacion, self.control_c_luminosidad):
            control.valueChanged.connect(self._de_controles)
        self.casilla_colorear.toggled.connect(self._de_controles)
        self.barra.rango_cambiado.connect(self._de_barra)
        self._mostrar_gama()

    # --- estado ---

    @property
    def gama(self) -> Gama:
        return Gama(self.combo_gama.currentData())

    def ajustes(self) -> HueSaturationSettings:
        return self._ajustes

    def cargar(self, ajustes: HueSaturationSettings) -> None:
        self._ajustes = ajustes
        self._cargando = True
        try:
            self.casilla_colorear.setChecked(ajustes.colorear)
            self.control_c_tono.setValue(ajustes.colorear_tono)
            self.control_c_saturacion.setValue(ajustes.colorear_saturacion)
            self.control_c_luminosidad.setValue(ajustes.colorear_luminosidad)
        finally:
            self._cargando = False
        self._mostrar_gama()

    def elegir_gama(self, gama: Gama) -> None:
        self.combo_gama.setCurrentIndex(self.combo_gama.findData(Gama(gama).value))

    def reiniciar(self) -> None:
        for boton in self.botones_imagen.values():
            boton.setChecked(False)
        self.combo_gama.setCurrentIndex(0)
        self.cargar(HueSaturationSettings())

    # --- sincronización ---

    def _mostrar_gama(self, *_) -> None:
        tono, saturacion, luminosidad = self._ajustes.ajuste(self.gama)
        self._cargando = True
        try:
            self.control_tono.setValue(tono)
            self.control_saturacion.setValue(saturacion)
            self.control_luminosidad.setValue(luminosidad)
        finally:
            self._cargando = False
        colorear = self._ajustes.colorear
        for control in (self.control_tono, self.control_saturacion, self.control_luminosidad, self.combo_gama):
            control.setEnabled(not colorear)
        for control in (self.control_c_tono, self.control_c_saturacion, self.control_c_luminosidad):
            control.setEnabled(colorear)
        self.barra.set_rango(None if self.gama is Gama.TODOS or colorear else self._ajustes.rango(self.gama))

    def _de_controles(self, *_) -> None:
        if self._cargando:
            return
        ajustes = self._ajustes.con_gama(
            self.gama,
            tono=self.control_tono.value(),
            saturacion=self.control_saturacion.value(),
            luminosidad=self.control_luminosidad.value(),
        )
        self._ajustes = HueSaturationSettings(
            gamas=ajustes.gamas,
            rangos=ajustes.rangos,
            colorear=self.casilla_colorear.isChecked(),
            colorear_tono=self.control_c_tono.value(),
            colorear_saturacion=self.control_c_saturacion.value(),
            colorear_luminosidad=self.control_c_luminosidad.value(),
        )
        self._mostrar_gama()
        self.cambiado.emit()

    def _de_barra(self, centro: float, ancho: float) -> None:
        if self.gama is Gama.TODOS:
            return
        self._ajustes = self._ajustes.con_rango(self.gama, centro, ancho)
        self.cambiado.emit()

    def fijar_ajustes(self, ajustes: HueSaturationSettings) -> None:
        """Desde una interacción del lienzo: carga y avisa."""
        self.cargar(ajustes)
        self.cambiado.emit()

    def _elegir_herramienta(self, clave: str, marcado: bool) -> None:
        if marcado:
            for otra, boton in self.botones_imagen.items():
                if otra != clave and boton.isChecked():
                    boton.blockSignals(True)
                    boton.setChecked(False)
                    boton.blockSignals(False)
            self.herramienta_imagen.emit(clave)
        elif not any(b.isChecked() for b in self.botones_imagen.values()):
            self.herramienta_imagen.emit("")

    def herramienta_activa(self) -> str:
        return next((c for c, b in self.botones_imagen.items() if b.isChecked()), "")


# --- Tamaño de imagen ---

MEDIDAS_RAPIDAS = {
    "10 x 15 cm": (10.0, 15.0),
    "13 x 18 cm": (13.0, 18.0),
    "A5 (14.8 x 21 cm)": (14.8, 21.0),
    "A4 (21 x 29.7 cm)": (21.0, 29.7),
    "Carta (21.59 x 27.94 cm)": (21.59, 27.94),
    "Pecho de camiseta (28 cm de ancho)": (28.0, None),
}
NOMBRES_METODO = {
    ResampleMethod.AUTOMATICO: "Automático",
    ResampleMethod.LANCZOS: "Lanczos (nitidez)",
    ResampleMethod.BICUBICO: "Bicúbico",
    ResampleMethod.BILINEAL: "Bilineal",
    ResampleMethod.VECINO: "Vecino más cercano (pixel art)",
}
ARCHIVO_MEDIDAS = "medidas.json"


def medidas_guardadas() -> dict[str, list[float]]:
    try:
        return json.loads((config_dir() / ARCHIVO_MEDIDAS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar_medida(nombre: str, ancho_cm: float, alto_cm: float) -> None:
    medidas = medidas_guardadas()
    medidas[nombre] = [ancho_cm, alto_cm]
    carpeta = config_dir()
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / ARCHIVO_MEDIDAS).write_text(json.dumps(medidas, ensure_ascii=False, indent=2), encoding="utf-8")


class PanelTamano(QWidget):
    """Ancho, alto, unidades, cadena, resolución, remuestrear, método y medidas rápidas."""

    cambiado = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._original = (1, 1)  # px de la imagen actual
        self._px = (1, 1)
        self._dpi = 300.0
        self._dpi_original = 300.0
        self._cargando = False
        columna = QVBoxLayout(self)
        grupo = GrupoPlegable("Tamaño")
        forma = QFormLayout(grupo.contenido())
        self.combo_unidad = QComboBox()
        for unidad, texto in ((Unidad.PX, "Píxeles"), (Unidad.PORCENTAJE, "Porcentaje"), (Unidad.CM, "Centímetros"), (Unidad.PULGADAS, "Pulgadas")):
            self.combo_unidad.addItem(texto, unidad.value)
        self.caja_ancho = _espin(0.01, 100000, 2)
        self.caja_alto = _espin(0.01, 100000, 2)
        self.casilla_cadena = QCheckBox("Restringir proporciones")
        self.casilla_cadena.setChecked(True)
        forma.addRow("Unidad", self.combo_unidad)
        forma.addRow("Anchura", self.caja_ancho)
        forma.addRow("Altura", self.caja_alto)
        forma.addRow(self.casilla_cadena)
        columna.addWidget(grupo)

        grupo = GrupoPlegable("Resolución y remuestreo")
        forma = QFormLayout(grupo.contenido())
        self.caja_resolucion = _espin(1, 9600, 2)
        self.combo_resolucion = QComboBox()
        self.combo_resolucion.addItem("Píxeles/pulgada", "ppi")
        self.combo_resolucion.addItem("Píxeles/centímetro", "ppcm")
        fila = QHBoxLayout()
        fila.addWidget(self.caja_resolucion)
        fila.addWidget(self.combo_resolucion)
        self.casilla_remuestrear = QCheckBox("Remuestrear la imagen")
        self.casilla_remuestrear.setChecked(True)
        self.casilla_remuestrear.setToolTip("Sin remuestrear, los píxeles no cambian: solo la resolución y el tamaño de impresión")
        self.combo_metodo = QComboBox()
        for metodo, texto in NOMBRES_METODO.items():
            self.combo_metodo.addItem(texto, metodo.value)
        forma.addRow("Resolución", fila)
        forma.addRow(self.casilla_remuestrear)
        forma.addRow("Método", self.combo_metodo)
        columna.addWidget(grupo)

        grupo = GrupoPlegable("Medidas rápidas (300 DPI)")
        forma = QFormLayout(grupo.contenido())
        self.combo_medidas = QComboBox()
        self.boton_guardar_medida = QPushButton("Guardar la medida actual...")
        forma.addRow(self.combo_medidas)
        forma.addRow(self.boton_guardar_medida)
        columna.addWidget(grupo)

        self.etiqueta_resultado = QLabel()
        self.etiqueta_resultado.setWordWrap(True)
        self.aviso = QLabel("Ampliar más de 150% hace que la imagen se vea suave: los detalles no se inventan.")
        self.aviso.setWordWrap(True)
        self.aviso.setStyleSheet("color: rgb(240, 180, 80);")
        self.aviso.hide()
        columna.addWidget(self.etiqueta_resultado)
        columna.addWidget(self.aviso)
        columna.addStretch(1)

        self.combo_unidad.currentIndexChanged.connect(lambda *_: self._mostrar())
        self.combo_resolucion.currentIndexChanged.connect(lambda *_: self._mostrar())
        self.caja_ancho.valueChanged.connect(lambda *_: self._de_campos("ancho"))
        self.caja_alto.valueChanged.connect(lambda *_: self._de_campos("alto"))
        self.caja_resolucion.valueChanged.connect(lambda *_: self._de_campos("resolucion"))
        self.casilla_remuestrear.toggled.connect(self._remuestrear_cambiado)
        self.combo_metodo.currentIndexChanged.connect(lambda *_: self._emitir())
        self.combo_medidas.activated.connect(lambda *_: self.aplicar_medida(self.combo_medidas.currentText()))
        self.boton_guardar_medida.clicked.connect(self._guardar_medida_dialogo)
        self._recargar_medidas()

    # --- estado ---

    @property
    def unidad(self) -> Unidad:
        return Unidad(self.combo_unidad.currentData())

    @property
    def px(self) -> tuple[int, int]:
        return self._px

    @property
    def dpi(self) -> float:
        return self._dpi

    @property
    def remuestrear(self) -> bool:
        return self.casilla_remuestrear.isChecked()

    @property
    def metodo(self) -> ResampleMethod:
        return ResampleMethod(self.combo_metodo.currentData())

    def set_unidad(self, unidad: Unidad) -> None:
        self.combo_unidad.setCurrentIndex(self.combo_unidad.findData(Unidad(unidad).value))

    def cargar(self, ancho_px: int, alto_px: int, dpi: float) -> None:
        """Valores iniciales: la imagen actual."""
        self._original = (ancho_px, alto_px)
        self._px = (ancho_px, alto_px)
        self._dpi = self._dpi_original = dpi
        self._mostrar()

    def _a_mostrar(self, px: int, eje: int) -> float:
        return desde_px(px, self.unidad, self._dpi, self._original[eje])

    def _mostrar(self) -> None:
        self._cargando = True
        try:
            decimales = 0 if self.unidad is Unidad.PX else 2
            for caja, eje in ((self.caja_ancho, 0), (self.caja_alto, 1)):
                caja.setDecimals(decimales)
                caja.setValue(self._a_mostrar(self._px[eje], eje))
            factor = 1.0 if self.combo_resolucion.currentData() == "ppi" else 1 / 2.54
            self.caja_resolucion.setValue(self._dpi * factor)
            remuestrea = self.remuestrear
            dimensiones = remuestrea or self.unidad in (Unidad.CM, Unidad.PULGADAS)
            self.caja_ancho.setEnabled(dimensiones)
            self.caja_alto.setEnabled(dimensiones)
            self.combo_metodo.setEnabled(remuestrea)
        finally:
            self._cargando = False
        self._mostrar_resultado()

    def _mostrar_resultado(self) -> None:
        ancho, alto = self._px
        mp = ancho * alto / 1e6
        mb = ancho * alto * 4 / 2**20
        cm_ancho = desde_px(ancho, Unidad.CM, self._dpi, ancho)
        cm_alto = desde_px(alto, Unidad.CM, self._dpi, alto)
        self.etiqueta_resultado.setText(
            f"{ancho} x {alto} px · {mp:.1f} MP · {mb:.1f} MB\n"
            f"Impresión: {cm_ancho:.2f} x {cm_alto:.2f} cm a {self._dpi:.0f} DPI"
        )
        self.aviso.setVisible(self.remuestrear and ancho > 1.5 * self._original[0])

    def _de_campos(self, campo: str) -> None:
        if self._cargando:
            return
        ancho0, alto0 = self._original
        if campo == "resolucion":
            factor = 1.0 if self.combo_resolucion.currentData() == "ppi" else 2.54
            self._dpi = max(1.0, self.caja_resolucion.value() * factor)
            if self.remuestrear and self.unidad in (Unidad.CM, Unidad.PULGADAS):
                # Remuestrear con medida física fija: cambia la cantidad de píxeles.
                self._px = (a_px(self.caja_ancho.value(), self.unidad, self._dpi, ancho0),
                            a_px(self.caja_alto.value(), self.unidad, self._dpi, alto0))
        elif not self.remuestrear:
            # Sin remuestrear, los píxeles quedan fijos: cambiar la medida física cambia la resolución.
            caja, eje = (self.caja_ancho, 0) if campo == "ancho" else (self.caja_alto, 1)
            if self.unidad in (Unidad.CM, Unidad.PULGADAS):
                pulgadas = caja.value() / (2.54 if self.unidad is Unidad.CM else 1.0)
                if pulgadas > 0:
                    self._dpi = self._original[eje] / pulgadas
        else:
            ancho = a_px(self.caja_ancho.value(), self.unidad, self._dpi, ancho0)
            alto = a_px(self.caja_alto.value(), self.unidad, self._dpi, alto0)
            if self.casilla_cadena.isChecked():
                if campo == "ancho":
                    alto = max(1, round(ancho * alto0 / ancho0))
                else:
                    ancho = max(1, round(alto * ancho0 / alto0))
            self._px = (ancho, alto)
        self._mostrar()
        self._emitir()

    def fijar_px(self, ancho: int, alto: int | None = None) -> None:
        """Pide un tamaño en píxeles (respetando la cadena si alto es None)."""
        ancho0, alto0 = self._original
        if alto is None:
            alto = max(1, round(ancho * alto0 / ancho0))
        self._px = (int(ancho), int(alto))
        self._mostrar()
        self._emitir()

    def _remuestrear_cambiado(self, *_) -> None:
        if not self.remuestrear:
            self._px = self._original
        self._mostrar()
        self._emitir()

    def aplicar_medida(self, nombre: str) -> None:
        medidas = dict(MEDIDAS_RAPIDAS) | {k: tuple(v) for k, v in medidas_guardadas().items()}
        if nombre not in medidas:
            return
        ancho_cm, alto_cm = medidas[nombre]
        ancho0, alto0 = self._original
        self.casilla_remuestrear.setChecked(True)
        self._dpi = 300.0
        if alto_cm is not None and (ancho0 > alto0) != (ancho_cm > alto_cm):
            ancho_cm, alto_cm = alto_cm, ancho_cm  # misma orientación que la imagen
        ancho = a_px(ancho_cm, Unidad.CM, 300.0, ancho0)
        if alto_cm is None:
            alto = max(1, round(ancho * alto0 / ancho0))
        else:
            alto_caja = a_px(alto_cm, Unidad.CM, 300.0, alto0)
            if self.casilla_cadena.isChecked():
                # Que la imagen quepa en la medida sin deformarse.
                escala = min(ancho / ancho0, alto_caja / alto0)
                ancho, alto = max(1, round(ancho0 * escala)), max(1, round(alto0 * escala))
            else:
                alto = alto_caja
        self._px = (ancho, alto)
        self.set_unidad(Unidad.CM)
        self._mostrar()
        self._emitir()

    def _recargar_medidas(self) -> None:
        self.combo_medidas.clear()
        self.combo_medidas.addItem("Elegir una medida...")
        self.combo_medidas.addItems(list(MEDIDAS_RAPIDAS))
        self.combo_medidas.addItems(list(medidas_guardadas()))

    def _guardar_medida_dialogo(self) -> None:
        nombre, ok = QInputDialog.getText(self, "Guardar medida", "Nombre de la medida:")
        if ok and nombre.strip():
            ancho, alto = self._px
            guardar_medida(nombre.strip(), round(desde_px(ancho, Unidad.CM, self._dpi, ancho), 2),
                           round(desde_px(alto, Unidad.CM, self._dpi, alto), 2))
            self._recargar_medidas()

    def _emitir(self) -> None:
        if not self._cargando:
            self.cambiado.emit()

    @property
    def cambia_algo(self) -> bool:
        return self._px != self._original or abs(self._dpi - self._dpi_original) > 1e-6
