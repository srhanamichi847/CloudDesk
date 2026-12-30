"""Arranque de la aplicación Qt.

Flujo de proveedor al iniciar:

* Sin cuentas sincronizadas → onboarding (``DialogoNuevaCuenta`` + OAuth).
* Una cuenta sincronizada → se entra directo.
* Varias cuentas → ``SelectorProveedor`` para elegir cuál abrir.

Después la ventana principal permite cambiar de proveedor en caliente desde la
cabecera (las colas y bases de cada perfil siguen vivas y aisladas).
"""

from __future__ import annotations

import contextlib
import logging
import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from .. import i18n, rutas
from ..config import AjustesGlobales
from ..perfiles import GestorPerfiles, Perfil
from ..utils import setup_logging
from .dialogos import centrar
from .recursos import icono_gonduo
from .selector import (
    DialogoNuevaCuenta,
    SelectorProveedor,
    conectar_nueva_cuenta,
)
from .tema import aplicar_tema
from .ventana import VentanaPrincipal

log = logging.getLogger("gonduo.gui")


def elegir_perfil_inicial(gestor: GestorPerfiles, parent=None) -> Perfil | None:
    """Aplica las reglas de arranque y devuelve el perfil a abrir (o ``None``)."""
    estado, listos = gestor.estado_inicio()
    if estado == "unico":
        return listos[0]
    if estado == "multiple":
        selector = SelectorProveedor(listos, parent)
        centrar(selector)
        if selector.exec() != QDialog.DialogCode.Accepted:
            return None
        if selector.pidio_anadir():
            return _flujo_nueva_cuenta(gestor, parent)
        return selector.perfil_elegido()
    return _flujo_nueva_cuenta(gestor, parent)


def _flujo_nueva_cuenta(gestor: GestorPerfiles, parent=None) -> Perfil | None:
    dialogo = DialogoNuevaCuenta(parent)
    centrar(dialogo)
    if dialogo.exec() != QDialog.DialogCode.Accepted:
        return None
    proveedor = dialogo.proveedor_elegido()
    if not proveedor:
        return None
    return conectar_nueva_cuenta(gestor, proveedor, parent)


def _configurar_app(app: QApplication) -> None:
    app.setApplicationName(rutas.APP_NOMBRE)
    app.setApplicationDisplayName(rutas.APP_NOMBRE)
    app.setOrganizationName("gonduo")
    app.setDesktopFileName(rutas.APP_ID)
    app.setWindowIcon(QIcon(icono_gonduo(128).pixmap(128, 128)))
    # Idioma de la interfaz: el guardado, o el del sistema la primera vez.
    guardado = AjustesGlobales.load().idioma or _idioma_en_perfiles()
    i18n.establecer_idioma(guardado or i18n.detectar_idioma())

    def _persistir_idioma(codigo: str) -> None:
        ajustes = AjustesGlobales.load()
        ajustes.idioma = codigo
        try:
            ajustes.guardar()
        except OSError:  # pragma: no cover - disco lleno/permisos
            log.debug("No se pudo guardar el idioma", exc_info=True)

    i18n.registrar_persistidor(_persistir_idioma)

    # Tema coherente (paleta + QSS) tomado del escritorio, aplicado también a
    # todos los diálogos y menús.
    aplicar_tema(app)


def _idioma_en_perfiles() -> str | None:
    """Idioma guardado en el ``config.json`` de algún perfil (respaldo)."""
    with contextlib.suppress(Exception):
        gestor = GestorPerfiles()
        for perfil in gestor.listar():
            idioma = getattr(gestor.config_de(perfil), "idioma", None)
            if idioma in i18n.IDIOMAS:
                return idioma
    return None


def _bucle_eventos(app: QApplication) -> int:
    # Ctrl+C desde la terminal cierra la ventana ordenadamente.
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    latido = QTimer()
    latido.start(400)
    latido.timeout.connect(lambda: None)  # permite que Python procese señales
    try:
        return int(app.exec())
    except Exception as exc:  # noqa: BLE001 - último recurso
        log.exception("Fallo no controlado en la interfaz")
        QMessageBox.critical(None, rutas.APP_NOMBRE, f"Error inesperado:\n{exc}")
        return 1


def ejecutar(argv: list[str] | None = None) -> int:
    """Crea ``QApplication``, aplica el selector inicial y abre la ventana."""
    argv = list(argv if argv is not None else sys.argv)

    app = QApplication.instance() or QApplication(argv)
    _configurar_app(app)

    # Migra una sola vez datos de versiones anteriores (cloud-workspace/gdrive).
    for movimiento in rutas.migrar_estado_legado():
        log.info("Estado migrado: %s", movimiento)

    while True:
        gestor = GestorPerfiles()
        ajustes = AjustesGlobales.load()
        perfil = elegir_perfil_inicial(gestor)
        if perfil is None:
            return 0

        config = gestor.config_de(perfil)
        setup_logging(config.verbose, config.log_file)
        config.ensure_dirs()

        ventana = VentanaPrincipal(gestor, perfil, ajustes)
        centrar(ventana)
        ventana.show()

        # La conexión se intenta cuando el bucle de eventos ya está activo.
        QTimer.singleShot(0, ventana.iniciar)
        codigo = _bucle_eventos(app)
        if not getattr(ventana, "_pide_onboarding", False):
            return codigo
        # Se eliminó la última cuenta o se restableció de fábrica: se vuelve a
        # arrancar limpio en el asistente de conexión.


__all__ = ["elegir_perfil_inicial", "ejecutar"]
