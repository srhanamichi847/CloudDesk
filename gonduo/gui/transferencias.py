"""Cola de transferencias con progreso, cancelación y paralelismo limitado.

Cada elemento de la cola es una subida o una bajada. Se ejecutan en un
``QThreadPool`` propio (2 hilos) y notifican su avance por señales, que la
interfaz pinta en el panel de actividad.
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

from ..nube.base import ClienteNube
from ..utils import adivinar_mime, nombre_seguro

log = logging.getLogger("gonduo.gui.transferencias")

Direccion = Literal["subir", "bajar"]


@dataclass
class Transferencia:
    id: int
    direccion: Direccion
    nombre: str
    origen: str
    destino_id: str                 # parent_id remoto (subir) o file_id (bajar)
    ruta_local: Path | None = None  # destino en disco (bajar)
    total: int | None = None
    hechos: int = 0
    estado: str = "pendiente"       # pendiente | activa | hecha | error | cancelada
    error: str | None = None
    cancelado: threading.Event = field(default_factory=threading.Event)
    creada: float = field(default_factory=time.time)
    archivo_id: str | None = None   # file_id tras la subida
    es_google: bool = False         # documento nativo de Drive (se exporta)
    mime: str | None = None

    @property
    def porcentaje(self) -> int:
        if self.estado == "hecha":
            return 100
        if not self.total:
            return 0
        return max(0, min(100, int(self.hechos * 100 / self.total)))


class _Senales(QObject):
    iniciada = Signal(int)
    progreso = Signal(int, int, object)      # id, hechos, total
    terminada = Signal(int)
    fallada = Signal(int, str)
    cola_cambiada = Signal()


class GestorTransferencias(QObject):
    """Programa y sigue las transferencias activas."""

    def __init__(self, cliente: ClienteNube, padre: QObject | None = None) -> None:
        super().__init__(padre)
        self.cliente = cliente
        self.s = _Senales()
        self.s.iniciada.connect(self._marcar_activa, Qt.ConnectionType.QueuedConnection)
        self.s.progreso.connect(self._actualizar, Qt.ConnectionType.QueuedConnection)
        self.s.terminada.connect(self._marcar_hecha, Qt.ConnectionType.QueuedConnection)
        self.s.fallada.connect(self._marcar_fallida, Qt.ConnectionType.QueuedConnection)

        self.hilos = QThreadPool(self)
        self.hilos.setMaxThreadCount(2)
        self._ids = itertools.count(1)
        self._items: dict[int, Transferencia] = {}
        self._vivos: set[_Trabajo] = set()

    # -- API ------------------------------------------------------------
    def items(self) -> list[Transferencia]:
        return sorted(self._items.values(), key=lambda t: t.id)

    def activas(self) -> list[Transferencia]:
        return [t for t in self.items() if t.estado in ("pendiente", "activa")]

    def subir(self, ruta: Path, parent_id: str, nombre: str | None = None) -> Transferencia:
        ruta = Path(ruta)
        total = ruta.stat().st_size if ruta.exists() else None
        item = Transferencia(
            id=next(self._ids),
            direccion="subir",
            nombre=nombre or ruta.name,
            origen=str(ruta),
            destino_id=parent_id,
            ruta_local=ruta,
            total=total,
        )
        self._encolar(item)
        return item

    def bajar(
        self,
        file_id: str,
        nombre: str,
        destino: Path,
        total: int | None = None,
        es_google: bool = False,
        mime: str | None = None,
    ) -> Transferencia:
        item = Transferencia(
            id=next(self._ids),
            direccion="bajar",
            nombre=nombre,
            origen=file_id,
            destino_id=file_id,
            ruta_local=Path(destino),
            total=total,
            es_google=es_google,
            mime=mime,
        )
        self._encolar(item)
        return item

    def cancelar(self, item_id: int) -> None:
        item = self._items.get(item_id)
        if item and item.estado in ("pendiente", "activa"):
            item.cancelado.set()
            item.estado = "cancelada"
            self.s.cola_cambiada.emit()

    def limpiar_terminadas(self) -> None:
        for clave in [k for k, v in self._items.items() if v.estado in ("hecha", "error", "cancelada")]:
            self._items.pop(clave, None)
        self.s.cola_cambiada.emit()

    # -- interno --------------------------------------------------------
    def _encolar(self, item: Transferencia) -> None:
        self._items[item.id] = item
        self.s.cola_cambiada.emit()
        trabajo = _Trabajo(self, item)
        self._vivos.add(trabajo)
        self.hilos.start(trabajo)

    def _marcar_activa(self, item_id: int) -> None:
        item = self._items.get(item_id)
        if item and item.estado == "pendiente":
            item.estado = "activa"
            self.s.cola_cambiada.emit()

    def _actualizar(self, item_id: int, hechos: int, total) -> None:
        item = self._items.get(item_id)
        if item:
            item.hechos = hechos
            if total:
                item.total = int(total)
            self.s.cola_cambiada.emit()

    def _marcar_hecha(self, item_id: int) -> None:
        item = self._items.get(item_id)
        if item and item.estado != "cancelada":
            item.estado = "hecha"
            item.hechos = item.total or item.hechos
        self.s.cola_cambiada.emit()

    def _marcar_fallida(self, item_id: int, error: str) -> None:
        item = self._items.get(item_id)
        if item:
            item.estado = "error"
            item.error = error
        self.s.cola_cambiada.emit()


class _Trabajo(QRunnable):
    def __init__(self, gestor: GestorTransferencias, item: Transferencia) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.gestor = gestor
        self.item = item

    def run(self) -> None:  # pragma: no cover - depende del thread pool
        item = self.item
        gestor = self.gestor
        try:
            gestor.s.iniciada.emit(item.id)
            if item.cancelado.is_set():
                return

            def progreso(hechos: int, total) -> None:
                if item.cancelado.is_set():
                    raise _Cancelado()
                gestor.s.progreso.emit(item.id, hechos, total)

            if item.direccion == "subir":
                ruta = Path(item.origen)
                enviado = gestor.cliente.subir(
                    ruta,
                    nombre=item.nombre,
                    parent_id=item.destino_id,
                    mime=adivinar_mime(ruta),
                    progreso=progreso,
                )
                item.archivo_id = enviado.id
                item.hechos = item.total or enviado.size or 0
            else:
                destino = Path(item.ruta_local or item.nombre)
                destino = destino.with_name(nombre_seguro(destino.name))
                destino.parent.mkdir(parents=True, exist_ok=True)
                if item.es_google:
                    with destino.open("wb") as fh:
                        gestor.cliente.exportar(
                            item.origen, item.mime or "", fh, progreso
                        )
                else:
                    gestor.cliente.descargar(item.origen, destino, progreso)
                item.hechos = item.total or item.hechos
            gestor.s.terminada.emit(item.id)
        except _Cancelado:
            log.info("Transferencia cancelada: %s", item.nombre)
        except Exception as exc:  # noqa: BLE001 - se informa en la cola
            log.warning("Fallo transfiriendo %s: %s", item.nombre, exc)
            gestor.s.fallada.emit(item.id, str(exc))
        finally:
            gestor._vivos.discard(self)


class _Cancelado(Exception):
    """Corte interno para abortar una transferencia a mitad."""
