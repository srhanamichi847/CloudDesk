"""Panel inferior de actividad: cola de transferencias y registro."""

from __future__ import annotations

import contextlib
import logging
from datetime import datetime

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..i18n import t as _t
from ..utils import tamano_legible
from .tema import paleta_actual
from .transferencias import GestorTransferencias

log = logging.getLogger("gonduo.gui.actividad")


class FilaTransferencia(QWidget):
    """Una línea de la cola con su barra de progreso."""

    cancelar = Signal(int)

    def __init__(self, item, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item_id = item.id
        caja = QVBoxLayout(self)
        caja.setContentsMargins(4, 5, 4, 5)
        caja.setSpacing(3)

        fila = QHBoxLayout()
        fila.setSpacing(6)
        flecha = "▲" if item.direccion == "subir" else "▼"
        color = paleta_actual().acento
        self.titulo = QLabel(f"<span style='color:{color}'>{flecha}</span>  {item.nombre}")
        self.titulo.setTextFormat(Qt.TextFormat.RichText)
        self.titulo.setToolTip(item.origen)
        fila.addWidget(self.titulo, 1)

        self.detalle = QLabel("")
        self.detalle.setObjectName("Subtitulo")
        fila.addWidget(self.detalle)

        self.btn = QPushButton("✕")
        self.btn.setObjectName("Icono")
        self.btn.setFixedSize(QSize(22, 22))
        self.btn.setToolTip(_t("ui.cancel"))
        self.btn.clicked.connect(lambda: self.cancelar.emit(self.item_id))
        fila.addWidget(self.btn)
        caja.addLayout(fila)

        self.barra = QProgressBar()
        self.barra.setFixedHeight(6)
        caja.addWidget(self.barra)
        self.actualizar(item)

    def actualizar(self, item) -> None:
        if item.estado == "pendiente":
            self.barra.setRange(0, 0)
            self.detalle.setText(_t("ui.pending_queue"))
        elif item.estado == "activa":
            self.barra.setRange(0, 100)
            self.barra.setValue(item.porcentaje)
            hechos = tamano_legible(item.hechos)
            total = tamano_legible(item.total) if item.total else "?"
            self.detalle.setText(f"{hechos} / {total}")
        elif item.estado == "hecha":
            self.barra.setRange(0, 100)
            self.barra.setValue(100)
            tokens = paleta_actual()
            self.barra.setStyleSheet(f"QProgressBar::chunk{{background:{tokens.exito};}}")
            self.detalle.setText(_t("ui.done"))
            self.btn.hide()
        elif item.estado == "cancelada":
            self.barra.setRange(0, 100)
            self.barra.setValue(0)
            tokens = paleta_actual()
            self.barra.setStyleSheet(f"QProgressBar::chunk{{background:{tokens.texto_suave};}}")
            self.detalle.setText(_t("ui.cancelled"))
            self.btn.hide()
        else:
            self.barra.setRange(0, 100)
            self.barra.setValue(0)
            tokens = paleta_actual()
            self.barra.setStyleSheet(f"QProgressBar::chunk{{background:{tokens.peligro};}}")
            self.detalle.setText(_t("ui.error_word"))
            self.titulo.setToolTip(item.error or _t("ui.transfer_error"))
            self.btn.hide()


class PanelActividad(QWidget):
    """Lista desplazable con las transferencias y un registro de eventos."""

    def __init__(self, gestor: GestorTransferencias, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.gestor = gestor
        self._filas: dict[int, FilaTransferencia] = {}

        contenedor = QVBoxLayout(self)
        contenedor.setContentsMargins(14, 8, 14, 10)
        contenedor.setSpacing(6)

        cabecera = QHBoxLayout()
        titulo = QLabel(_t("ui.activity"))
        titulo.setObjectName("TituloPanel")
        cabecera.addWidget(titulo)
        self.resumen = QLabel(_t("ui.without_transfers"))
        self.resumen.setObjectName("Subtitulo")
        cabecera.addWidget(self.resumen)
        cabecera.addStretch(1)
        self.btn_limpiar = QPushButton(_t("ui.clear"))
        self.btn_limpiar.setToolTip(_t("ui.clear_tip"))
        self.btn_limpiar.clicked.connect(self._limpiar)
        cabecera.addWidget(self.btn_limpiar)
        contenedor.addLayout(cabecera)

        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QScrollArea.Shape.NoFrame)
        self.area.setMaximumHeight(150)
        self.lienzo = QWidget()
        self.lienzo.setObjectName("Tarjeta")
        self.pila = QVBoxLayout(self.lienzo)
        self.pila.setContentsMargins(10, 4, 10, 4)
        self.pila.setSpacing(2)
        self.pila.addStretch(1)
        self.area.setWidget(self.lienzo)
        contenedor.addWidget(self.area)

        gestor.s.cola_cambiada.connect(self.refrescar)

    def cambiar_gestor(self, gestor: GestorTransferencias) -> None:
        """Reasigna el panel al gestor del perfil recién activado."""
        with contextlib.suppress(RuntimeError, TypeError):
            self.gestor.s.cola_cambiada.disconnect(self.refrescar)
        self.gestor = gestor
        for fila in self._filas.values():
            fila.setParent(None)
            fila.deleteLater()
        self._filas.clear()
        gestor.s.cola_cambiada.connect(self.refrescar)
        self.refrescar()

    # -- render ----------------------------------------------------------
    def refrescar(self) -> None:
        items = self.gestor.items()
        vistos = set()
        for item in items:
            vistos.add(item.id)
            fila = self._filas.get(item.id)
            if fila is None:
                fila = FilaTransferencia(item)
                fila.cancelar.connect(self.gestor.cancelar)
                self._filas[item.id] = fila
                self.pila.insertWidget(self.pila.count() - 1, fila)
            fila.actualizar(item)

        for clave in [k for k in self._filas if k not in vistos]:
            fila = self._filas.pop(clave)
            self.pila.removeWidget(fila)
            fila.deleteLater()

        activas = [i for i in items if i.estado in ("pendiente", "activa")]
        hechas = len([i for i in items if i.estado == "hecha"])
        if activas:
            self.resumen.setText(f"{len(activas)} en curso · {hechas} completadas")
        elif items:
            self.resumen.setText(f"{hechas} completadas")
        else:
            self.resumen.setText(_t("ui.without_transfers"))

    def _limpiar(self) -> None:
        self.gestor.limpiar_terminadas()

    def anotar(self, texto: str) -> None:
        """Mensaje efímero en el resumen (sin llenar la ventana de logs)."""
        hora = datetime.now().strftime("%H:%M")
        self.resumen.setText(f"{hora} · {texto}")
