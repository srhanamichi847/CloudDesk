"""Barra lateral estilo OneDrive/Explorer.

Estructura (de arriba a abajo):

1. **Quick access**: carpetas locales ancladas con chincheta (pin) a la derecha.
2. **Nube**: nodo del proveedor activo (OneDrive o Google Drive) con su icono.
3. **This PC**: árbol local expandible (``QFileSystemModel`` solo carpetas)
   para navegar por año/documentación.
4. **Network**: nodo de red (se muestra aunque el sandbox no exponga montajes).

Las filas ancladas aceptan soltar elementos remotos arrastrados desde la
tabla principal para descargarlos directamente en esa carpeta.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QDir, QModelIndex, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFileSystemModel,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from ..i18n import t as _t
from .explorador import MIME_REMOTOS, desempaquetar_remotos
from .recursos import (
    CARPETA,
    icono_carpeta,
    icono_pc,
    icono_pin,
    icono_proveedor,
    icono_red,
)

log = logging.getLogger("gonduo.gui.barra_lateral")


def _refrescar_estilo(widget: QWidget) -> None:
    estilo = widget.style()
    if estilo is not None:
        estilo.unpolish(widget)
        estilo.polish(widget)


class FilaAnclada(QWidget):
    """Carpeta anclada con chincheta a la derecha; acepta soltar remotos."""

    abrir = Signal(object)
    quitar = Signal(object)
    soltar = Signal(object, list)

    def __init__(self, ruta: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ruta = Path(ruta)
        self.setObjectName("FilaAnclada")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("seleccionado", False)
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        fila = QHBoxLayout(self)
        fila.setContentsMargins(6, 3, 4, 3)
        fila.setSpacing(8)
        icono = QLabel()
        icono.setPixmap(icono_carpeta(CARPETA, 48).pixmap(QSize(18, 18)))
        icono.setFixedSize(QSize(18, 18))
        fila.addWidget(icono)
        self.etiqueta = QLabel(self.ruta.name or str(self.ruta))
        self.etiqueta.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.etiqueta.setToolTip(str(self.ruta))
        fila.addWidget(self.etiqueta, 1)
        self.btn_pin = QToolButton()
        self.btn_pin.setObjectName("PinBtn")
        self.btn_pin.setIcon(icono_pin(True))
        self.btn_pin.setIconSize(QSize(14, 14))
        self.btn_pin.setToolTip(_t("ui.quick_access_unpin"))
        self.btn_pin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pin.clicked.connect(lambda: self.quitar.emit(self.ruta))
        fila.addWidget(self.btn_pin)

    def seleccionar(self, activo: bool) -> None:
        self.setProperty("seleccionado", bool(activo))
        _refrescar_estilo(self)
        self.update()

    def mousePressEvent(self, evento):  # noqa: N802
        if evento.button() == Qt.MouseButton.LeftButton:
            self.abrir.emit(self.ruta)
        super().mousePressEvent(evento)

    # -- drag & drop de elementos remotos -------------------------------
    def dragEnterEvent(self, evento):  # noqa: N802
        if evento.mimeData().hasFormat(MIME_REMOTOS):
            evento.setDropAction(Qt.DropAction.CopyAction)
            evento.accept()
        else:
            evento.ignore()

    def dragMoveEvent(self, evento):  # noqa: N802
        if evento.mimeData().hasFormat(MIME_REMOTOS):
            evento.setDropAction(Qt.DropAction.CopyAction)
            evento.accept()
        else:
            evento.ignore()

    def dropEvent(self, evento):  # noqa: N802
        if not evento.mimeData().hasFormat(MIME_REMOTOS):
            return
        elementos = desempaquetar_remotos(evento.mimeData())
        if not elementos:
            return
        evento.setDropAction(Qt.DropAction.CopyAction)
        evento.accept()
        self.soltar.emit(self.ruta, elementos)


class BarraLateral(QWidget):
    """Panel izquierdo con *Quick access*, cuentas, *This PC* y *Network*."""

    abrir_local = Signal(object)        # Path
    abrir_proveedor = Signal()
    abrir_cuenta = Signal(str)          # id de perfil de la cuenta pulsada
    abrir_red = Signal()
    anadir_pin_solicitado = Signal()
    quitar_pin = Signal(object)         # Path
    soltar_remotos = Signal(object, list)  # Path destino, elementos remotos

    def __init__(
        self,
        pines: list[Path] | None = None,
        proveedor: str = "onedrive",
        etiqueta_proveedor: str = "OneDrive",
        raiz_local: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BarraLateral")
        self.setFixedWidth(230)
        self._raiz_local = Path(raiz_local) if raiz_local else Path.home()
        self._filas_pin: dict[str, FilaAnclada] = {}
        self._seleccion_local: Path | None = None
        #: Pares (id de perfil, botón) que se pintan en «Cuentas en la nube».
        self._pares_cuenta: list[tuple[str, QPushButton]] = []
        self._botones_extra: list[QPushButton] = []
        self._cuenta_activa: str | None = None

        exterior = QVBoxLayout(self)
        exterior.setContentsMargins(0, 0, 0, 0)
        exterior.setSpacing(0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        exterior.addWidget(self.scroll)

        contenido = QWidget()
        self.scroll.setWidget(contenido)
        caja = QVBoxLayout(contenido)
        caja.setContentsMargins(4, 4, 4, 8)
        caja.setSpacing(1)

        # --- Quick access -------------------------------------------------
        cabecera_qa = QHBoxLayout()
        cabecera_qa.setContentsMargins(6, 4, 4, 0)
        self.titulo_qa = QLabel(_t("ui.quick_access"))
        self.titulo_qa.setObjectName("SeccionLateral")
        cabecera_qa.addWidget(self.titulo_qa)
        cabecera_qa.addStretch(1)
        self.btn_anadir_pin = QToolButton()
        self.btn_anadir_pin.setObjectName("PinBtn")
        self.btn_anadir_pin.setText("+")
        self.btn_anadir_pin.setToolTip(_t("ui.quick_access_pin"))
        self.btn_anadir_pin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_anadir_pin.clicked.connect(self.anadir_pin_solicitado.emit)
        cabecera_qa.addWidget(self.btn_anadir_pin)
        caja.addLayout(cabecera_qa)

        self._caja_pines = QVBoxLayout()
        self._caja_pines.setContentsMargins(0, 0, 0, 0)
        self._caja_pines.setSpacing(1)
        caja.addLayout(self._caja_pines)
        self._caja_pines.addStretch(1)

        caja.addWidget(self._separador())

        # --- Cloud Accounts ----------------------------------------------
        self.titulo_nube = self._titulo(_t("ui.cloud_accounts"))
        caja.addWidget(self.titulo_nube)
        self._caja_cuentas = QVBoxLayout()
        self._caja_cuentas.setContentsMargins(0, 0, 0, 0)
        self._caja_cuentas.setSpacing(1)
        caja.addLayout(self._caja_cuentas)
        self.btn_proveedor = QPushButton(etiqueta_proveedor or _t("ui.cloud_generic"))
        self.btn_proveedor.setObjectName("FilaLateral")
        self.btn_proveedor.setIcon(icono_proveedor(proveedor))
        self.btn_proveedor.setIconSize(QSize(18, 18))
        self.btn_proveedor.setToolTip(_t("ui.open_cloud"))
        self.btn_proveedor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_proveedor.clicked.connect(self._pulsar_cuenta)
        self._caja_cuentas.addWidget(self.btn_proveedor)

        caja.addWidget(self._separador())

        # --- This PC ------------------------------------------------------
        self.titulo_pc = self._titulo(_t("ui.this_pc"))
        caja.addWidget(self.titulo_pc)
        self.btn_pc = QPushButton(_t("ui.this_pc"))
        self.btn_pc.setObjectName("FilaLateral")
        self.btn_pc.setIcon(icono_pc())
        self.btn_pc.setIconSize(QSize(18, 18))
        self.btn_pc.setToolTip(_t("ui.browse_local"))
        self.btn_pc.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pc.clicked.connect(lambda: self.abrir_local.emit(self._raiz_local))
        caja.addWidget(self.btn_pc)

        self.modelo_arbol = QFileSystemModel(self)
        self.modelo_arbol.setReadOnly(True)
        # Sin watchers: la barra lateral no debe consumir cupo de inotify.
        self.modelo_arbol.setOption(QFileSystemModel.Option.DontWatchForChanges, True)
        self.modelo_arbol.setFilter(
            QDir.Filter.AllDirs | QDir.Filter.NoDotAndDotDot | QDir.Filter.Drives
        )
        self.modelo_arbol.setRootPath(str(self._raiz_local))

        self.arbol_local = QTreeView()
        self.arbol_local.setObjectName("ArbolLocal")
        self.arbol_local.setModel(self.modelo_arbol)
        self.arbol_local.setRootIndex(self.modelo_arbol.index(str(self._raiz_local)))
        self.arbol_local.setHeaderHidden(True)
        self.arbol_local.setIndentation(14)
        self.arbol_local.setAnimated(False)
        self.arbol_local.setUniformRowHeights(True)
        self.arbol_local.setFrameShape(QFrame.Shape.NoFrame)
        for columna in range(1, self.modelo_arbol.columnCount()):
            self.arbol_local.setColumnHidden(columna, True)
        self.arbol_local.clicked.connect(self._arbol_clicado)
        self.arbol_local.setMinimumHeight(120)
        caja.addWidget(self.arbol_local)

        caja.addWidget(self._separador())

        # --- Network ------------------------------------------------------
        self.btn_red = QPushButton(_t("ui.network"))
        self.btn_red.setObjectName("FilaLateral")
        self.btn_red.setIcon(icono_red())
        self.btn_red.setIconSize(QSize(18, 18))
        self.btn_red.setToolTip(_t("ui.network_tip"))
        self.btn_red.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_red.clicked.connect(self.abrir_red.emit)
        caja.addWidget(self.btn_red)
        caja.addStretch(1)

        self.establecer_pines(pines or [])
        self.establecer_proveedor(proveedor, etiqueta_proveedor)

    # -- helpers ---------------------------------------------------------
    def _titulo(self, texto: str) -> QLabel:
        etiqueta = QLabel(texto)
        etiqueta.setObjectName("SeccionLateral")
        return etiqueta

    def _separador(self) -> QFrame:
        linea = QFrame()
        linea.setObjectName("SeparadorLateral")
        linea.setFrameShape(QFrame.Shape.HLine)
        return linea

    # -- API -------------------------------------------------------------
    def establecer_proveedor(self, proveedor: str, etiqueta: str) -> None:
        self.btn_proveedor.setText(etiqueta or _t("ui.cloud_generic"))
        self.btn_proveedor.setIcon(icono_proveedor(proveedor))

    def establecer_cuentas(
        self, cuentas: list[tuple[str, str, str]], activo: str | None = None
    ) -> None:
        """Lista todas las cuentas registradas en «Cuentas en la nube».

        ``cuentas`` son ``(id_perfil, etiqueta, proveedor)``. La primera usa el
        botón histórico ``btn_proveedor`` (compatibilidad con las pruebas); el
        resto son filas nuevas. Al pulsar cualquiera se emite
        ``abrir_cuenta(id)`` para que la ventana active ese perfil.
        """
        for boton in self._botones_extra:
            self._caja_cuentas.removeWidget(boton)
            boton.setParent(None)
            boton.deleteLater()
        self._botones_extra.clear()
        self._pares_cuenta.clear()
        self._cuenta_activa = activo if cuentas else None
        if not cuentas:
            self._pintar_seleccion_cuentas()
            return
        for indice, (perfil_id, etiqueta, proveedor) in enumerate(cuentas):
            if indice == 0:
                boton = self.btn_proveedor
            else:
                boton = QPushButton()
                boton.setObjectName("FilaLateral")
                boton.setIconSize(QSize(18, 18))
                boton.setCursor(Qt.CursorShape.PointingHandCursor)
                boton.clicked.connect(
                    lambda _=False, pid=perfil_id: self.abrir_cuenta.emit(pid)
                )
                self._caja_cuentas.addWidget(boton)
                self._botones_extra.append(boton)
            boton.setText(etiqueta)
            boton.setIcon(icono_proveedor(proveedor))
            boton.setToolTip(_t("ui.open_cloud"))
            self._pares_cuenta.append((perfil_id, boton))
        self._pintar_seleccion_cuentas()

    def _pulsar_cuenta(self) -> None:
        """Clic en la primera cuenta (botón histórico ``btn_proveedor``)."""
        if self._pares_cuenta:
            self.abrir_cuenta.emit(self._pares_cuenta[0][0])
        else:
            self.abrir_proveedor.emit()

    def _pintar_seleccion_cuentas(self) -> None:
        """Marca solo la cuenta activa (o el botón histórico si no hay lista)."""
        if not self._pares_cuenta:
            self.btn_proveedor.setProperty("seleccionado", True)
            _refrescar_estilo(self.btn_proveedor)
            return
        for perfil_id, boton in self._pares_cuenta:
            activo = self._seleccion_local is None and perfil_id == self._cuenta_activa
            boton.setProperty("seleccionado", activo)
            _refrescar_estilo(boton)

    def retraducir(self) -> None:
        """Reaplica los textos de la barra lateral en el idioma activo."""
        self.titulo_qa.setText(_t("ui.quick_access"))
        self.btn_anadir_pin.setToolTip(_t("ui.quick_access_pin"))
        self.titulo_nube.setText(_t("ui.cloud_accounts"))
        self.btn_proveedor.setToolTip(_t("ui.open_cloud"))
        for _perfil_id, boton in self._pares_cuenta:
            boton.setToolTip(_t("ui.open_cloud"))
        self.titulo_pc.setText(_t("ui.this_pc"))
        self.btn_pc.setText(_t("ui.this_pc"))
        self.btn_pc.setToolTip(_t("ui.browse_local"))
        self.btn_red.setText(_t("ui.network"))
        self.btn_red.setToolTip(_t("ui.network_tip"))
        for fila in self._filas_pin.values():
            fila.btn_pin.setToolTip(_t("ui.quick_access_unpin"))

    def establecer_pines(self, pines: list[Path]) -> None:
        while self._caja_pines.count() > 1:
            elemento = self._caja_pines.takeAt(0)
            widget = elemento.widget()
            if widget is not None:
                widget.deleteLater()
        self._filas_pin.clear()
        vistas: set[str] = set()
        for ruta in pines:
            ruta = Path(ruta)
            clave = str(ruta)
            if clave in vistas:
                continue
            vistas.add(clave)
            fila = FilaAnclada(ruta)
            fila.abrir.connect(self._abrir_pin)
            fila.quitar.connect(self.quitar_pin.emit)
            fila.soltar.connect(self.soltar_remotos.emit)
            self._filas_pin[clave] = fila
            self._caja_pines.insertWidget(self._caja_pines.count() - 1, fila)
        if self._seleccion_local is not None:
            self.marcar_local(self._seleccion_local)

    def _abrir_pin(self, ruta: Path) -> None:
        self.marcar_local(ruta)
        self.abrir_local.emit(ruta)

    def _arbol_clicado(self, indice: QModelIndex) -> None:
        ruta = Path(self.modelo_arbol.filePath(indice))
        if ruta.is_dir():
            self.marcar_local(ruta)
            self.abrir_local.emit(ruta)

    def marcar_local(self, ruta: Path | str | None) -> None:
        if ruta is not None:
            ruta = Path(ruta)
            try:
                self._seleccion_local = ruta.resolve()
            except OSError:
                self._seleccion_local = ruta
        else:
            self._seleccion_local = None
        for clave, fila in self._filas_pin.items():
            activo = self._seleccion_local is not None and Path(clave) == self._seleccion_local
            fila.seleccionar(activo)
        self._pintar_seleccion_cuentas()
        self.btn_pc.setProperty("seleccionado", self._seleccion_local == self._raiz_local)
        _refrescar_estilo(self.btn_pc)

    def marcar_proveedor(self) -> None:
        self._seleccion_local = None
        for fila in self._filas_pin.values():
            fila.seleccionar(False)
        self._pintar_seleccion_cuentas()
