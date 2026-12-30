"""Barra de migas (breadcrumbs) clicable para la barra superior.

Cada segmento es un botón que navega directo a ese nivel: en la nube los
segmentos salen de ``sesion.migas`` (id + nombre) y en local de los componentes
de la ruta. El botón final (lápiz) pide edición manual de la ruta; el
``QLineEdit`` de la ventana se muestra entonces para escribir una dirección.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QToolButton,
    QWidget,
)

from ..i18n import t as _t


class BarraMigas(QWidget):
    """Migas clicables: ``OneDrive > Documentos > Pictures``."""

    navegar = Signal(int)   # índice del segmento pulsado
    editar = Signal()       # el usuario quiere escribir una ruta a mano

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BarraMigas")
        self._segmentos: list[str] = []
        self._botones: list[QToolButton] = []

        contenedor = QHBoxLayout(self)
        contenedor.setContentsMargins(0, 0, 0, 0)
        contenedor.setSpacing(2)

        self._area = QScrollArea(self)
        self._area.setWidgetResizable(True)
        self._area.setFrameShape(QScrollArea.Shape.NoFrame)
        self._area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._area.setFixedHeight(28)
        self._contenido = QWidget()
        self._fila = QHBoxLayout(self._contenido)
        self._fila.setContentsMargins(4, 0, 4, 0)
        self._fila.setSpacing(0)
        self._fila.addStretch(1)
        self._area.setWidget(self._contenido)
        contenedor.addWidget(self._area, 1)

        self.btn_editar = QToolButton(self)
        self.btn_editar.setObjectName("Icono")
        self.btn_editar.setText("✎")
        self.btn_editar.setToolTip(_t("ui.path_tip"))
        self.btn_editar.clicked.connect(self.editar.emit)
        contenedor.addWidget(self.btn_editar)

    # ------------------------------------------------------------------
    def segmentos(self) -> list[str]:
        return list(self._segmentos)

    def establecer(self, segmentos: list[tuple[object, str]]) -> None:
        """Reemplaza las migas por ``[(clave, etiqueta), …]``."""
        self._limpiar()
        self._segmentos = [etiqueta for _, etiqueta in segmentos]
        for indice, (clave, etiqueta) in enumerate(segmentos):
            if indice:
                separador = QLabel("›")
                separador.setObjectName("SeparadorMigas")
                self._fila.insertWidget(self._fila.count() - 1, separador)
            boton = QToolButton(self._contenido)
            boton.setObjectName("Miga")
            boton.setText(etiqueta)
            boton.setToolTip(etiqueta)
            boton.setAutoRaise(True)
            boton.setProperty("clave", clave)
            boton.setProperty("indice", indice)
            boton.clicked.connect(
                lambda _=False, i=indice: self.navegar.emit(i)
            )
            self._botones.append(boton)
            self._fila.insertWidget(self._fila.count() - 1, boton)

    def _limpiar(self) -> None:
        for boton in self._botones:
            boton.deleteLater()
        self._botones.clear()
        while self._fila.count() > 1:
            item = self._fila.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._segmentos = []

    def botones(self) -> list[QToolButton]:
        """Botones de segmento (útil en pruebas)."""
        return list(self._botones)

    def retraducir(self) -> None:
        """Reaplica el tooltip en el idioma activo."""
        self.btn_editar.setToolTip(_t("ui.path_tip"))


__all__ = ["BarraMigas"]
