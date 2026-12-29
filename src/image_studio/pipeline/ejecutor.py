"""Ejecuta una receta con las mismas sesiones que usa la ventana (spec-agente 5 a 7)."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image

from image_studio import __version__
from image_studio.core.brush import Modo
from image_studio.core.edit.crop import rect_for_aspect, straighten_angle
from image_studio.core.edit.resize import scale_matrix
from image_studio.core.edit.settings import CM_POR_PULGADA, CropSettings, ResizeSettings, Unidad, a_px
from image_studio.core.halftone.knockout import knockout_color
from image_studio.core.halftone.preview import distance_view
from image_studio.core.halftone.screen import sigma_distancia
from image_studio.core.halftone.settings import DPI_IMPRESION, KnockoutMode
from image_studio.core.image_io import ImageDoc, load_image
from image_studio.core.revision_dtf import aviso_resolucion, detectar_tablero, dpi_reales
from image_studio.pipeline.carpeta_trabajo import CarpetaTrabajo
from image_studio.pipeline.edit_session import EditDocSession, Paso as PasoDeEdicion
from image_studio.pipeline.esquema import RecetaInvalida
from image_studio.pipeline.halftone_session import Borrador, HalftoneSession, ModoBorrador, detectar_sujeto
from image_studio.pipeline.informe import avisos_de_finos, describir_alfa, medidas, sha256
from image_studio.pipeline.motor_en_disco import MotorEnDisco
from image_studio.pipeline.receta import Paso, Receta
from image_studio.pipeline.remover_cache import RemoverCache
from image_studio.pipeline.session import EditSession, Pincel
from image_studio.pipeline.vector_session import VectorSession
from image_studio.pipeline.vistas import escribir_vista, rect_de, rect_detalle, reducir, sobre_fondo


class ErrorDeProceso(Exception):
    """La receta es válida, pero no se puede cumplir con esta imagen. `donde` señala el paso."""

    def __init__(self, mensaje: str, donde: str = ""):
        super().__init__(mensaje)
        self.donde = donde


@dataclass
class _Salida:
    """Lo que hace falta para describir un resultado ya escrito."""

    ruta: Path
    formato: str
    datos: dict
    camiseta: tuple[int, int, int] | None = None
    dibujo: np.ndarray | None = None  # el SVG dibujado al tamaño de impresión
    sigma: float | None = None  # solo semitonos: vista a distancia
    revisar_finos: bool = True  # en una trama, todos los puntos serían "trazos finos"


class Ejecutor:
    def __init__(self, receta: Receta, carpeta: str | Path, motor=None, matter=None,
                 avisar: Callable[[str], None] = lambda texto: None):
        self.receta = receta
        self.carpeta = CarpetaTrabajo(carpeta)
        self._motor_real = motor
        self._motor: MotorEnDisco | None = None
        self._matter = matter
        self._avisar = avisar
        self.avisos: list[str] = []

    @property
    def motor(self) -> MotorEnDisco:
        if self._motor is None:
            self._motor = MotorEnDisco(self._motor_real or RemoverCache(), self.carpeta.ia)
        return self._motor

    @property
    def matter(self):
        if self._matter is None:
            from image_studio.engines.matting_classic import ClassicMatter

            self._matter = ClassicMatter()
        return self._matter

    def ejecutar(self) -> dict:
        """Deja el resultado, las vistas y el informe en la carpeta de trabajo y devuelve el informe.

        El resultado anterior se retira cuando el nuevo ya está escrito con otro nombre.
        """
        receta = self.receta
        self.carpeta.preparar(receta.entrada)
        sesion = EditDocSession(load_image(receta.entrada))
        pasos = []
        for i, paso in enumerate(receta.pasos):
            self._avisar(f"Paso {i + 1} de {len(receta.pasos)}: {paso.tipo}")
            inicio = perf_counter()
            datos = self._con_lugar(f"pasos[{i}]", getattr(self, f"_paso_{paso.tipo}"), sesion, paso.datos)
            alto, ancho = sesion.forma
            pasos.append({
                "paso": paso.tipo, **datos, "ancho_px": ancho, "alto_px": alto,
                "segundos": round(perf_counter() - inicio, 2),
            })
        self._avisar(f"Salida: {receta.salida.tipo}")
        inicio = perf_counter()
        salida = self._con_lugar("salida", getattr(self, f"_salida_{receta.salida.tipo}"), sesion, receta.salida)
        return self._terminar(salida, pasos, round(perf_counter() - inicio, 2))

    @staticmethod
    def _con_lugar(donde: str, funcion, *args):
        """Una operación que rechaza esta imagen dice en qué parte de la receta fue."""
        try:
            return funcion(*args)
        except (ErrorDeProceso, RecetaInvalida) as exc:
            exc.donde = exc.donde or donde
            raise
        except ValueError as exc:
            raise ErrorDeProceso(str(exc), donde) from exc

    # --- pasos de Editar ---

    def _paso_quitar_fondo(self, sesion: EditDocSession, datos: dict) -> dict:
        fondo = EditSession(sesion.documento_compartido())
        ajustes, informe = datos["ajustes"], {"preset": datos["preset"]}
        if datos["ia"]:
            resultado = self.motor.run(fondo.doc, ajustes)
            fondo.apply_result(resultado)
            informe["motor"] = resultado.dispositivo
            if resultado.baja_confianza:
                self.avisos.append(f"Quitar fondo: revisar el recorte, {resultado.motivo_confianza}")
        alto, ancho = sesion.forma
        for trazo in datos["pinceles"]:
            fondo.pincel = Pincel(Modo(trazo["modo"]), trazo["radio_px"], trazo["dureza"] / 100)
            _pintar(fondo, trazo["puntos"], ancho, alto)
            if fondo.refinado_pendiente:
                fondo.refine_pending(self.matter)
        sesion.quitar_fondo(*fondo.resultado_final(ajustes.limpieza_color))
        return informe

    def _paso_quitar_tablero(self, sesion: EditDocSession, datos: dict) -> dict:
        tablero = detectar_tablero(sesion.rgb, sesion.alpha)
        if tablero is None:
            raise ErrorDeProceso("El fondo no es un tablero de transparencia dibujado")
        sesion.quitar_tablero(tablero)
        return {}

    def _paso_mejorar(self, sesion: EditDocSession, datos: dict) -> dict:
        from image_studio.tools.mejorar import mejorar  # carga ONNX Runtime solo si se usa

        alto, ancho = sesion.forma
        rgb, alpha = sesion.rgb, sesion.alpha
        if alpha is not None:
            rgb = np.dstack([rgb, (alpha * 255 + 0.5).astype(np.uint8)])
        ultimo = -1

        def progreso(porcentaje: int) -> None:
            nonlocal ultimo
            if porcentaje // 10 > ultimo:
                ultimo = porcentaje // 10
                self._avisar(f"Mejorar: {porcentaje} %")

        salida = mejorar(Image.fromarray(rgb), progreso=progreso, **datos)
        nuevo = np.array(salida.convert("RGB" if alpha is None else "RGBA"))
        if alpha is not None:
            alpha = nuevo[..., 3].astype(np.float32) / 255.0
        sesion.agregar(PasoDeEdicion(
            "Mejorar", np.ascontiguousarray(nuevo[..., :3]), alpha, sesion.dpi,
            scale_matrix((ancho, alto), salida.size),
        ))
        return {"tipo": datos["tipo"], "intensidad": datos["intensidad"]}

    def _paso_recortar(self, sesion: EditDocSession, datos: dict) -> dict:
        alto, ancho = sesion.forma
        x0, y0, x1, y1 = rect_de(datos["zona"], ancho, alto)
        medida = datos["medida"]
        if medida is not None:
            # Como en la ventana: el marco toma la proporción de la medida y la imagen no se deforma.
            dx0, dy0, dx1, dy1 = rect_for_aspect(x1 - x0, y1 - y0, medida["ancho"] / medida["alto"])
            x0, y0, x1, y1 = x0 + dx0, y0 + dy0, x0 + dx1, y0 + dy1
            medida = (medida["ancho"], medida["alto"], Unidad(medida["unidad"]), medida["dpi"])
        angulo = datos["angulo"]
        if datos["enderezar"] is not None:
            angulo = straighten_angle(*((x * ancho, y * alto) for x, y in datos["enderezar"]))
        sesion.recortar(CropSettings((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0, angulo, medida))
        return {"zona_px": [round(v, 1) for v in (x0, y0, x1, y1)], "angulo": round(angulo, 2)}

    def _paso_tono_saturacion(self, sesion: EditDocSession, datos: dict) -> dict:
        sesion.tono_saturacion(datos["ajustes"])
        return {}

    def _paso_tamano(self, sesion: EditDocSession, datos: dict) -> dict:
        alto, ancho = sesion.forma
        dpi, unidad = datos["dpi"] or sesion.dpi, Unidad(datos["unidad"])
        nuevo_ancho, nuevo_alto = datos["ancho"], datos["alto"]
        if datos["remuestrear"]:
            px_ancho = None if nuevo_ancho is None else a_px(nuevo_ancho, unidad, dpi, ancho)
            px_alto = None if nuevo_alto is None else a_px(nuevo_alto, unidad, dpi, alto)
            if px_alto is None:
                px_alto = max(1, round(px_ancho * alto / ancho))
            elif px_ancho is None:
                px_ancho = max(1, round(px_alto * ancho / alto))
            if px_ancho > 1.5 * ancho:
                self.avisos.append("Tamaño: ampliar más de 150 % hace que la imagen se vea suave")
        else:
            px_ancho, px_alto = ancho, alto
            if datos["dpi"] is None:
                medida, px = (nuevo_ancho, ancho) if nuevo_ancho is not None else (nuevo_alto, alto)
                dpi = px / (medida / (CM_POR_PULGADA if unidad is Unidad.CM else 1.0))
        sesion.tamano(ResizeSettings(px_ancho, px_alto, dpi, datos["remuestrear"], datos["metodo"]))
        return {"dpi": round(dpi, 2)}

    # --- salidas ---

    def _temporal(self, formato: str) -> Path:
        return self.carpeta.ruta / f"nuevo.{formato}"

    def _salida_imagen(self, sesion: EditDocSession, salida: Paso) -> _Salida:
        ajustes = sesion.ajustes_para("resultado", salida.datos["ajustes"])
        alto, ancho = sesion.forma
        self._avisar_resolucion(float(ajustes.dpi), (ancho, alto))
        ruta = sesion.exportar(self._temporal(ajustes.formato), ajustes)
        datos: dict = {"modo": "imagen"}
        if sesion.ultimo_conteo_dtf is not None:
            datos["semitransparentes_binarizados"] = sesion.ultimo_conteo_dtf
        return _Salida(ruta, ajustes.formato, datos)

    def _salida_semitonos(self, sesion: EditDocSession, salida: Paso) -> _Salida:
        pedido, ajustes, doc = salida.datos, salida.datos["ajustes"], sesion.documento_compartido()
        semitonos = HalftoneSession(doc, ajustes)
        if pedido["ancho_cm"] is not None:
            semitonos.set_ancho(pedido["ancho_cm"] / CM_POR_PULGADA)
        datos: dict = {"modo": "semitonos", "preset": pedido["preset"], "ajustes": ajustes.to_dict()}
        # El ancho y la IA van antes que los trazos: cambiar el ancho remuestrea las marcas, y así
        # un trazo de Borrar o Quitar corrige lo que protegió la IA.
        if pedido["proteger_sujeto"] is not None:
            semitonos.sujeto_ia, datos["motor"] = detectar_sujeto(self.motor, doc)
            fraccion = semitonos.proteger_sujeto(pedido["proteger_sujeto"]["margen_mm"])
            datos["sujeto_protegido"] = round(fraccion, 4)
            if fraccion == 0:
                self.avisos.append("La IA no encontró un sujeto que proteger")
        alto, ancho = semitonos.forma
        for trazo in pedido["pinceles"]:
            radio = max(0.5, trazo["tamano_cm"] / CM_POR_PULGADA * DPI_IMPRESION / 2)
            semitonos.borrador = Borrador(ModoBorrador(trazo["modo"]), radio)
            _pintar(semitonos, trazo["puntos"], ancho, alto)
        _, tinta = semitonos.render()
        if not HalftoneSession.hay_tinta(tinta):
            self.avisos.append("El resultado no tiene tinta: revisa el color que se elimina")
        self._avisar_resolucion(dpi_reales(doc.size[0], semitonos.ancho_pulgadas), doc.size)
        ruta = semitonos.guardar(tinta, self._temporal("png"))
        eliminado = knockout_color(ajustes, semitonos.rgb, semitonos.alpha)
        # En Ninguno no se quita ningún color: ese valor solo sirve de fondo para la vista.
        datos["color_eliminado"] = None if ajustes.knockout is KnockoutMode.NINGUNO else list(eliminado)
        datos["fondo_quitado"] = None if semitonos.ultimo_fondo is None else list(semitonos.ultimo_fondo)
        return _Salida(ruta, "png", datos, eliminado, sigma=sigma_distancia(ajustes), revisar_finos=False)

    def _salida_vector(self, sesion: EditDocSession, salida: Paso) -> _Salida:
        pedido, doc = salida.datos, sesion.documento_compartido()
        vector = VectorSession(doc, pedido["ajustes"])
        base = vector.calcular().paleta
        for nombre in ("reemplazos", "fusiones"):
            for origen, destino in pedido[nombre].items():
                indices = (origen,) if nombre == "reemplazos" else (origen, destino)
                if any(not 0 <= i < len(base) for i in indices):
                    raise ErrorDeProceso(f"La paleta tiene índices de 0 a {len(base) - 1}", f"salida.{nombre}.{origen}")
        for indice, color in pedido["reemplazos"].items():
            vector.reemplazar(indice, color)
        for origen, destino in pedido["fusiones"].items():
            vector.fusionar(origen, destino)
        resultado, pulgadas = vector.calcular(), pedido["ancho_cm"] / CM_POR_PULGADA
        self._avisar_resolucion(dpi_reales(doc.size[0], pulgadas), doc.size)
        if resultado.aviso_posterizacion:
            self.avisos.append("La imagen tiene degradados o detalle de foto: vectorizada pierde matices")
        exportar = vector.export_png if pedido["formato"] == "png" else vector.export_svg
        ruta = exportar(self._temporal(pedido["formato"]), pulgadas)
        datos = {
            "modo": "vector", "ajustes": pedido["ajustes"].to_dict(),
            "paleta": {str(i): [int(c) for c in color] for i, color in enumerate(base)},
            "colores_finales": [[int(c) for c in color] for color in resultado.paleta],
            "capas": len(resultado.capas),
            "fondo_quitado": None if vector.ultimo_fondo is None else [int(c) for c in vector.ultimo_fondo],
        }
        dibujo = vector.render_impresion(pulgadas, resultado) if pedido["formato"] == "svg" else None
        return _Salida(ruta, pedido["formato"], datos, dibujo=dibujo)

    def _avisar_resolucion(self, dpi: float, tamano_px: tuple[int, int]) -> None:
        texto = aviso_resolucion(dpi, tamano_px) if math.isfinite(dpi) else None
        if texto is not None:
            self.avisos.append(texto)

    # --- vistas e informe ---

    def _terminar(self, salida: _Salida, pasos: list[dict], segundos: float) -> dict:
        """Describe el resultado leyendo el archivo escrito: lo que se revisa es lo que se entrega."""
        if salida.dibujo is None:
            doc = load_image(salida.ruta)
        else:
            dibujo = salida.dibujo
            alfa = dibujo[..., 3].astype(np.float32) / 255.0
            doc = ImageDoc(salida.ruta, np.ascontiguousarray(dibujo[..., :3]), alfa, (DPI_IMPRESION,) * 2, None)
        dpi = doc.dpi[0] if doc.dpi else None
        ancho, alto = doc.size
        if salida.revisar_finos:
            self.avisos += avisos_de_finos(doc.alpha, dpi)

        self.carpeta.retirar_anterior()
        final = salida.ruta.replace(self.carpeta.ruta / f"resultado.{salida.formato}")
        camiseta = self.receta.camiseta or salida.camiseta
        compuesta = sobre_fondo(doc.rgb, doc.alpha, camiseta)
        vistas = {"vista": self._escribir_vista("vista.png", reducir(compuesta), doc.icc_profile)}
        if salida.sigma is not None:
            rgba = np.dstack([doc.rgb, (doc.alpha * 255 + 0.5).astype(np.uint8)])
            lejos = reducir(distance_view(rgba, camiseta, salida.sigma))
            vistas["distancia"] = self._escribir_vista("distancia.png", lejos, doc.icc_profile)
        detalles = []
        for i, zona in enumerate(self.receta.detalles, 1):
            x0, y0, x1, y1 = rect_detalle(zona, ancho, alto)
            recorte = np.ascontiguousarray(compuesta[y0:y1, x0:x1])
            detalles.append({
                "archivo": self._escribir_vista(f"detalle-{i}.png", recorte, doc.icc_profile),
                "zona_px": [x0, y0, x1, y1],
            })
        informe = {
            "version": __version__,
            "entrada": str(self.receta.entrada.resolve()),
            "pasos": pasos,
            "salida": {**salida.datos, "segundos": segundos},
            "resultado": {
                "archivo": str(final), "formato": salida.formato, **medidas(ancho, alto, dpi),
                "alfa": describir_alfa(doc.alpha), "bytes": final.stat().st_size, "sha256": sha256(final),
            },
            "vistas": {
                **vistas, "detalles": detalles, "camiseta": None if camiseta is None else list(camiseta),
            },
            "avisos": self.avisos,
        }
        self.carpeta.escribir_informe(informe)
        return informe

    def _escribir_vista(self, nombre: str, rgb: np.ndarray, perfil: bytes | None) -> str:
        return str(escribir_vista(rgb, self.carpeta.ruta / nombre, perfil))


def _pintar(sesion, puntos: tuple[tuple[float, float], ...], ancho: int, alto: int) -> None:
    """Un trazo de pincel por los puntos, como lo hace el mouse en la ventana."""
    (x, y), *resto = puntos
    sesion.begin_stroke(x * ancho, y * alto)
    for x, y in resto:
        sesion.move_stroke(x * ancho, y * alto)
    sesion.end_stroke()
