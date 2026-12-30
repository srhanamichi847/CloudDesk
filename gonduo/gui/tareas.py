"""Ejecución en segundo plano de llamadas bloqueantes a la API.

Los clientes de nube son totalmente síncronos: una descarga de 200 MB
bloquearía la interfaz. Aquí envolvemos cada llamada en un ``QRunnable`` y
devolvemos el resultado por señales Qt, que siempre llegan al hilo de la
interfaz.

Detalle importante: la fuente de las señales (``_Firmas``) se mantiene viva
hasta que el resultado se ha entregado en el hilo principal (se libera con la
señal ``fin`` procesada en cola), evitando ``Signal source has been deleted``
cuando el trabajo termina antes de que el bucle de eventos lo recoja.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

log = logging.getLogger("gonduo.gui.tareas")

#: Trabajos vivos mientras el hilo de interfaz no ha procesado su resultado.
_vivos: set[_Trabajo] = set()


class _Firmas(QObject):
    ok = Signal(object)
    err = Signal(str)
    fin = Signal(object)


class _Receptor(QObject):
    """Vive en el hilo que crea el trabajo y libera la referencia al terminar."""

    @Slot(object)
    def olvidar(self, trabajo) -> None:
        _vivos.discard(trabajo)


#: Se crea perezosamente en el hilo de la interfaz (aquel que encola trabajo).
_receptor: _Receptor | None = None


def _obtener_receptor() -> _Receptor:
    global _receptor
    if _receptor is None:
        _receptor = _Receptor()
    return _receptor


class _Trabajo(QRunnable):
    def __init__(self, fn: Callable[..., Any], firmas: _Firmas, args, kwargs):
        super().__init__()
        self.fn = fn
        self.firmas = firmas
        self.args = args
        self.kwargs = kwargs
        self.setAutoDelete(False)

    def run(self) -> None:  # pragma: no cover - depende del thread pool
        try:
            resultado = self.fn(*self.args, **self.kwargs)
        except Exception as exc:  # noqa: BLE001 - se reporta a la interfaz
            log.debug("Trabajo falló: %s", exc, exc_info=True)
            self.firmas.err.emit(str(exc))
        else:
            self.firmas.ok.emit(resultado)
        finally:
            self.firmas.fin.emit(self)


def en_segundo_plano(
    fn: Callable[..., Any],
    al_terminar: Callable[[Any], None] | None = None,
    al_fallar: Callable[[str], None] | None = None,
    *args,
    hilos: QThreadPool | None = None,
    **kwargs,
) -> None:
    """Programa ``fn(*args, **kwargs)`` y entrega el resultado por callbacks."""
    firmas = _Firmas()
    if al_terminar is not None:
        firmas.ok.connect(al_terminar)
    if al_fallar is not None:
        firmas.err.connect(al_fallar)
    receptor = _obtener_receptor()
    firmas.fin.connect(receptor.olvidar)
    trabajo = _Trabajo(fn, firmas, args, kwargs)
    _vivos.add(trabajo)
    (hilos or QThreadPool.globalInstance()).start(trabajo)


class TareaCancelable:
    """Unidad de trabajo con ``threading.Event`` para abortar transferencias."""

    def __init__(self) -> None:
        self.cancelado = threading.Event()

    def cancelar(self) -> None:
        self.cancelado.set()

    @property
    def es_cancelado(self) -> bool:
        return self.cancelado.is_set()
