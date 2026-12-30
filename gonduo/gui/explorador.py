"""Modelo y vista de la tabla principal tipo Explorer.

Columnas exactas de la especificación: ``Name``, ``Status``, ``Date modified``,
``Type`` y ``Size``. El modelo sirve tanto para carpetas remotas (OneDrive /
Google Drive) como para carpetas locales, y calcula la columna *Status*
consultando el ``MotorSync`` del perfil activo (sin mezclar sesiones porque
cada perfil tiene su propio modelo).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QMimeData, QModelIndex, QSize, Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QTableView

from ..i18n import t
from ..nube.base import ArchivoRemoto
from ..sync import MotorSync
from ..utils import (
    GOOGLE_DOCS_MIME,
    GOOGLE_SHEETS_MIME,
    GOOGLE_SLIDES_MIME,
    TEMP_PREFIXES,
    describir_tipo,
    tamano_legible,
)
from .recursos import (
    CARPETA,
    icono_archivo_tipo,
    icono_carpeta,
    icono_estado,
    icono_google,
    texto_estado,
)

log = logging.getLogger("gonduo.gui.explorador")

COL_NAME, COL_STATUS, COL_DATE, COL_TYPE, COL_SIZE = range(5)
#: Claves i18n de los encabezados, en orden de columna.
CLAVES_ENCABEZADO: tuple[str, ...] = (
    "tabla.name",
    "tabla.status",
    "tabla.date",
    "tabla.type",
    "tabla.size",
)


def encabezados() -> tuple[str, ...]:
    """Encabezados de la tabla en el idioma activo."""
    return tuple(t(clave) for clave in CLAVES_ENCABEZADO)

#: MIME propio para arrastrar filas remotas hacia carpetas ancladas.
MIME_REMOTOS = "application/x-gonduo-remotos"

_BASE_ROL = int(Qt.ItemDataRole.UserRole) + 20
ROL_ENTRADA = _BASE_ROL + 1
ROL_ID = _BASE_ROL + 2
ROL_ESTADO = _BASE_ROL + 3
ROL_CARPETA = _BASE_ROL + 4
ROL_RUTA = _BASE_ROL + 5
ROL_ORDEN = _BASE_ROL + 6
ROL_MIME = _BASE_ROL + 7
ROL_REL = _BASE_ROL + 8


def parsear_iso(iso: str | None) -> datetime | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


@dataclass
class Entrada:
    """Fila de la tabla (archivo/carpeta remoto o local)."""

    nombre: str
    es_carpeta: bool = False
    ruta_local: Path | None = None
    id_remoto: str | None = None
    padre_id: str | None = None
    mime: str | None = None
    size: int | None = None
    modificado: datetime | None = None
    estado: str = ""
    rel_espejo: str | None = None
    web_url: str | None = None
    es_google_app: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def tipo(self) -> str:
        if self.es_carpeta:
            return t("tipo.carpeta")
        if self.es_google_app:
            return {
                GOOGLE_DOCS_MIME: t("tipo.google_docs"),
                GOOGLE_SHEETS_MIME: t("tipo.google_sheets"),
                GOOGLE_SLIDES_MIME: t("tipo.google_slides"),
            }.get(self.mime or "", t("tipo.google_archivo"))
        return describir_tipo(self.nombre, False, self.mime)

    @property
    def es_documento_oficina(self) -> bool:
        from ..utils import es_documento_oficina

        return es_documento_oficina(self.nombre)

    @classmethod
    def desde_remoto(
        cls,
        archivo: ArchivoRemoto,
        padre_id: str | None,
        *,
        dir_rel: str = "",
        estado: str = "",
    ) -> Entrada:
        nombre_espejo = archivo.name
        if archivo.es_nativo and archivo.extension_exportacion:
            nombre_espejo = f"{archivo.name}{archivo.extension_exportacion}"
        rel = f"{dir_rel}/{nombre_espejo}" if dir_rel else nombre_espejo
        return cls(
            nombre=archivo.name,
            es_carpeta=archivo.es_carpeta,
            id_remoto=archivo.id,
            padre_id=padre_id,
            mime=archivo.mime_type,
            size=archivo.size,
            modificado=parsear_iso(archivo.modified_time),
            estado=estado or "solo_nube",
            rel_espejo=rel.replace("//", "/"),
            web_url=archivo.web_url,
            es_google_app=archivo.es_google_app,
        )

    @classmethod
    def desde_local(cls, ruta: Path, *, estado: str = "", rel_espejo: str | None = None) -> Entrada:
        ruta = Path(ruta)
        try:
            stat = ruta.stat()
            modificado = datetime.fromtimestamp(stat.st_mtime)
            size = None if ruta.is_dir() else stat.st_size
        except OSError:
            modificado = None
            size = None
        return cls(
            nombre=ruta.name,
            es_carpeta=ruta.is_dir(),
            ruta_local=ruta,
            size=size,
            modificado=modificado,
            estado=estado,
            rel_espejo=rel_espejo,
        )


class ModeloExplorador(QAbstractTableModel):
    """Tabla de una carpeta (remota o local) con estado de sincronización."""

    def __init__(self, motor: MotorSync | None = None, parent=None) -> None:
        super().__init__(parent)
        self._motor = motor
        self._entradas: list[Entrada] = []
        self._modo = "nube"
        self._carpeta_id: str | None = None
        self._carpeta_nombre = ""
        self._ruta_local: Path | None = None
        self._dir_rel = ""

    # -- configuración ---------------------------------------------------
    def establecer_motor(self, motor: MotorSync | None) -> None:
        self._motor = motor

    @property
    def modo(self) -> str:
        return self._modo

    @property
    def carpeta_id(self) -> str | None:
        return self._carpeta_id

    @property
    def carpeta_nombre(self) -> str:
        return self._carpeta_nombre

    @property
    def ruta_local(self) -> Path | None:
        return self._ruta_local

    @property
    def dir_rel(self) -> str:
        return self._dir_rel

    # -- población -------------------------------------------------------
    def establecer_remotos(
        self,
        archivos: list[ArchivoRemoto],
        carpeta_id: str,
        nombre_carpeta: str,
        dir_rel: str = "",
    ) -> None:
        self.beginResetModel()
        self._modo = "nube"
        self._carpeta_id = carpeta_id
        self._carpeta_nombre = nombre_carpeta
        self._ruta_local = None
        self._dir_rel = dir_rel.strip("/")
        entradas: list[Entrada] = []
        for archivo in archivos:
            if archivo.es_shortcut or archivo.es_boveda_personal:
                continue
            entrada = Entrada.desde_remoto(archivo, carpeta_id, dir_rel=self._dir_rel)
            if self._motor is not None and entrada.rel_espejo:
                entrada.estado = self._motor.estado_de(entrada.rel_espejo)
            entradas.append(entrada)
        self._entradas = entradas
        self.endResetModel()

    def establecer_locales(self, ruta: Path) -> None:
        ruta = Path(ruta)
        self.beginResetModel()
        self._modo = "local"
        self._carpeta_id = None
        self._carpeta_nombre = ruta.name or str(ruta)
        self._ruta_local = ruta
        self._dir_rel = ""
        entradas: list[Entrada] = []
        try:
            hijos = sorted(ruta.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError as exc:
            log.debug("No se pudo listar %s: %s", ruta, exc)
            hijos = []
        for hijo in hijos:
            rel = self._motor.rel_de_ruta_local(hijo) if self._motor is not None else None
            if self._motor is not None and rel and self._motor.esta_ignorada(rel):
                continue
            if any(parte.startswith(TEMP_PREFIXES) for parte in hijo.parts):
                continue
            estado = ""
            if self._motor is not None and rel:
                estado = self._motor.estado_de(rel)
            entradas.append(Entrada.desde_local(hijo, estado=estado, rel_espejo=rel))
        self._entradas = entradas
        self.endResetModel()

    def establecer_vacio(self, titulo: str = "") -> None:
        self.beginResetModel()
        self._modo = "vacio"
        self._carpeta_nombre = titulo
        self._carpeta_id = None
        self._ruta_local = None
        self._entradas = []
        self.endResetModel()

    def refrescar_estados(self) -> None:
        """Recalcula solo la columna *Status* (tras fijar/liberar/sincronizar)."""
        if not self._entradas:
            return
        for entrada in self._entradas:
            if self._motor is not None and entrada.rel_espejo:
                entrada.estado = self._motor.estado_de(entrada.rel_espejo)
        arriba = self.index(0, COL_STATUS)
        abajo = self.index(len(self._entradas) - 1, COL_STATUS)
        self.dataChanged.emit(arriba, abajo, [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.DecorationRole])

    # -- API de filas ----------------------------------------------------
    def entradas(self) -> list[Entrada]:
        return list(self._entradas)

    def entrada_en(self, indice: QModelIndex) -> Entrada | None:
        if not indice.isValid():
            return None
        fila = indice.row()
        if 0 <= fila < len(self._entradas):
            return self._entradas[fila]
        return None

    def entrada_de_fila(self, fila: int) -> Entrada | None:
        if 0 <= fila < len(self._entradas):
            return self._entradas[fila]
        return None

    # -- QAbstractTableModel --------------------------------------------
    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._entradas)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(CLAVES_ENCABEZADO)

    def reencabezar(self) -> None:
        """Notifica que los encabezados cambiaron de idioma."""
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(CLAVES_ENCABEZADO) - 1)

    def headerData(self, section: int, orientation, role=Qt.ItemDataRole.DisplayRole):
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.DisplayRole
            and 0 <= section < len(CLAVES_ENCABEZADO)
        ):
            return encabezados()[section]
        return None

    def flags(self, indice: QModelIndex):
        if not indice.isValid():
            return Qt.ItemFlag.NoItemFlags
        return (
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsDragEnabled
        )

    def data(self, indice: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        entrada = self.entrada_en(indice)
        if entrada is None:
            return None
        col = indice.column()
        if role == Qt.ItemDataRole.DisplayRole:
            if col == COL_NAME:
                return entrada.nombre
            if col == COL_STATUS:
                return texto_estado(entrada.estado)
            if col == COL_DATE:
                return entrada.modificado.strftime("%d/%m/%Y %H:%M") if entrada.modificado else ""
            if col == COL_TYPE:
                return entrada.tipo
            if col == COL_SIZE:
                if entrada.es_carpeta or entrada.size is None:
                    return ""
                return tamano_legible(entrada.size)
            return None
        if role == Qt.ItemDataRole.DecorationRole:
            if col == COL_NAME:
                if entrada.es_carpeta:
                    return icono_carpeta(CARPETA)
                if entrada.es_google_app:
                    return icono_google()
                return icono_archivo_tipo(entrada.nombre)
            if col == COL_STATUS:
                return icono_estado(entrada.estado)
            return None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col == COL_SIZE:
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ToolTipRole:
            pistas = [entrada.nombre, entrada.tipo]
            if entrada.estado:
                pistas.append(texto_estado(entrada.estado))
            if entrada.rel_espejo:
                pistas.append(entrada.rel_espejo)
            return "\n".join(pistas)
        if role == ROL_ORDEN:
            if col == COL_NAME:
                return entrada.nombre.lower()
            if col == COL_STATUS:
                return texto_estado(entrada.estado).lower()
            if col == COL_DATE:
                return entrada.modificado.timestamp() if entrada.modificado else 0.0
            if col == COL_TYPE:
                return entrada.tipo.lower()
            if col == COL_SIZE:
                return entrada.size if entrada.size is not None else -1
        if role == ROL_ENTRADA:
            return entrada
        if role == ROL_ID:
            return entrada.id_remoto
        if role == ROL_ESTADO:
            return entrada.estado
        if role == ROL_CARPETA:
            return entrada.es_carpeta
        if role == ROL_RUTA:
            return str(entrada.ruta_local) if entrada.ruta_local else None
        if role == ROL_MIME:
            return entrada.mime
        if role == ROL_REL:
            return entrada.rel_espejo
        return None

    # -- drag & drop -----------------------------------------------------
    def mimeTypes(self) -> list[str]:
        return [MIME_REMOTOS, "text/plain"]

    def mimeData(self, indices) -> QMimeData:  # type: ignore[override]
        datos = QMimeData()
        elementos: list[dict] = []
        vistos: set[int] = set()
        for indice in indices:
            if indice.column() != COL_NAME or indice.row() in vistos:
                continue
            vistos.add(indice.row())
            entrada = self.entrada_en(indice)
            if entrada is None:
                continue
            elementos.append(
                {
                    "id": entrada.id_remoto,
                    "nombre": entrada.nombre,
                    "carpeta": entrada.es_carpeta,
                    "google": entrada.es_google_app,
                    "mime": entrada.mime,
                    "size": entrada.size,
                    "rel": entrada.rel_espejo,
                }
            )
        datos.setData(MIME_REMOTOS, json.dumps(elementos).encode("utf-8"))
        datos.setText("\n".join(e["nombre"] for e in elementos))
        return datos

    def supportedDragActions(self):  # type: ignore[override]
        return Qt.DropAction.CopyAction


def empaquetar_remotos(indices, modelo: ModeloExplorador) -> QMimeData:
    return modelo.mimeData(indices)


def desempaquetar_remotos(mime: QMimeData) -> list[dict]:
    if not mime.hasFormat(MIME_REMOTOS):
        return []
    try:
        return json.loads(bytes(mime.data(MIME_REMOTOS)).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return []


def rutas_locales(mime: QMimeData) -> list[Path]:
    return [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()]


class VistaTabla(QTableView):
    """Tabla de detalles con doble clic, teclado y soltar archivos locales."""

    soltar_locales = Signal(list)   # list[Path]
    soltar_remotos = Signal(list)   # list[dict] (arrastre dentro de la app)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("TablaArchivos")
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setShowGrid(False)
        self.setAlternatingRowColors(False)
        self.setIconSize(QSize(20, 20))
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(30)
        self.horizontalHeader().setHighlightSections(False)
        self.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.setSortingEnabled(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def dragEnterEvent(self, evento):  # noqa: N802
        mime = evento.mimeData()
        if mime.hasUrls() or mime.hasFormat(MIME_REMOTOS):
            evento.acceptProposedAction()
            return
        super().dragEnterEvent(evento)

    def dragMoveEvent(self, evento):  # noqa: N802
        mime = evento.mimeData()
        if mime.hasUrls() or mime.hasFormat(MIME_REMOTOS):
            evento.acceptProposedAction()
            return
        super().dragMoveEvent(evento)

    def dropEvent(self, evento):  # noqa: N802
        mime = evento.mimeData()
        if mime.hasUrls():
            rutas = rutas_locales(mime)
            if rutas:
                evento.setDropAction(Qt.DropAction.CopyAction)
                evento.accept()
                self.soltar_locales.emit(rutas)
                return
        if mime.hasFormat(MIME_REMOTOS):
            elementos = desempaquetar_remotos(mime)
            if elementos:
                evento.setDropAction(Qt.DropAction.CopyAction)
                evento.accept()
                self.soltar_remotos.emit(elementos)
                return
        super().dropEvent(evento)
