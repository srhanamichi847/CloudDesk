"""Selector de proveedor al iniciar y flujo de conexión de cuentas.

Reglas de arranque:

* 0 cuentas sincronizadas → ``DialogoNuevaCuenta`` + OAuth.
* 1 cuenta sincronizada → se abre directamente (no se muestra selector).
* 2+ cuentas sincronizadas → ``SelectorProveedor`` para elegir cuál abrir.

El selector también se usa desde la cabecera para cambiar en caliente.
"""

from __future__ import annotations

import logging
import shutil

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import auth
from ..config import Config
from ..i18n import t as _t
from ..nube import auth_onedrive as auth_ms
from ..nube.google import ClienteDrive
from ..nube.onedrive import ClienteOneDrive
from ..perfiles import AliasEnUso, GestorPerfiles, Perfil
from .dialogos import DialogoCuenta, DialogoCuentaMS
from .recursos import icono_proveedor

log = logging.getLogger("gonduo.gui.selector")


class SelectorProveedor(QDialog):
    """Diálogo de inicio para elegir entre varias cuentas configuradas."""

    def __init__(self, perfiles: list[Perfil], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.perfiles = list(perfiles)
        self._elegido: Perfil | None = None
        self._anadir = False

        self.setWindowTitle(_t("sel.titulo_ventana"))
        self.setModal(True)
        self.setMinimumWidth(460)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(26, 22, 26, 18)
        raiz.setSpacing(12)

        titulo = QLabel(_t("sel.elige_cuenta"))
        titulo.setObjectName("Titulo")
        raiz.addWidget(titulo)
        ayuda = QLabel(_t("sel.ayuda"))
        ayuda.setObjectName("Subtitulo")
        ayuda.setWordWrap(True)
        raiz.addWidget(ayuda)

        self.lista = QListWidget()
        self.lista.setObjectName("ListaLateral")
        self.lista.setIconSize(QSize(28, 28))
        self.lista.setSpacing(4)
        for perfil in self.perfiles:
            item = QListWidgetItem(icono_proveedor(perfil.proveedor), perfil.titulo)
            item.setData(Qt.ItemDataRole.UserRole, perfil.id)
            item.setToolTip(f"{perfil.nombre_proveedor}\n{perfil.id}")
            self.lista.addItem(item)
        if self.perfiles:
            self.lista.setCurrentRow(0)
        self.lista.itemDoubleClicked.connect(lambda _item: self.accept())
        raiz.addWidget(self.lista)

        botonera = QHBoxLayout()
        self.btn_anadir = QPushButton(_t("sel.agregar_cuenta"))
        self.btn_anadir.clicked.connect(self._pedir_anadir)
        botonera.addWidget(self.btn_anadir)
        botonera.addStretch(1)
        self.btn_cancelar = QPushButton(_t("comun.cancelar"))
        self.btn_cancelar.clicked.connect(self.reject)
        botonera.addWidget(self.btn_cancelar)
        self.btn_abrir = QPushButton(_t("sel.abrir"))
        self.btn_abrir.setObjectName("Primario")
        self.btn_abrir.setDefault(True)
        self.btn_abrir.clicked.connect(self.accept)
        botonera.addWidget(self.btn_abrir)
        raiz.addLayout(botonera)

    def seleccionar(self, perfil_id: str) -> bool:
        for fila in range(self.lista.count()):
            item = self.lista.item(fila)
            if item.data(Qt.ItemDataRole.UserRole) == perfil_id:
                self.lista.setCurrentRow(fila)
                return True
        return False

    def perfil_elegido(self) -> Perfil | None:
        if self._elegido is not None:
            return self._elegido
        item = self.lista.currentItem()
        if item is None:
            return None
        perfil_id = item.data(Qt.ItemDataRole.UserRole)
        for perfil in self.perfiles:
            if perfil.id == perfil_id:
                return perfil
        return None

    def pidio_anadir(self) -> bool:
        return self._anadir

    def _pedir_anadir(self) -> None:
        self._anadir = True
        self.accept()

    def accept(self) -> None:  # noqa: D102
        if not self._anadir:
            self._elegido = self.perfil_elegido()
        super().accept()


class DialogoNuevaCuenta(QDialog):
    """Onboarding: elige Google Drive u OneDrive para conectar una cuenta.

    TODO(modo-rapido): cuando el proyecto publique una app registrada
    (``client_id`` por defecto para OneDrive y/o Google verificado), añadir aquí
    una tarjeta «Conexión rápida» que use esas credenciales y deje el modo BYO
    (``credentials.json`` / pegar ``client_id``) como opción avanzada. Fase
    posterior: no bloquea las pruebas con cuentas reales actuales.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._proveedor: str | None = None

        self.setWindowTitle(_t("onb.ventana"))
        self.setModal(True)
        self.setMinimumWidth(420)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(26, 22, 26, 18)
        raiz.setSpacing(12)

        titulo = QLabel(_t("onb.titulo"))
        titulo.setObjectName("Titulo")
        raiz.addWidget(titulo)
        texto = QLabel(_t("onb.ayuda"))
        texto.setObjectName("Subtitulo")
        texto.setWordWrap(True)
        raiz.addWidget(texto)

        for proveedor, clave in (
            ("google", "onb.google"),
            ("onedrive", "onb.onedrive"),
        ):
            boton = QPushButton(_t(clave))
            boton.setObjectName("TarjetaProveedor")
            boton.setIcon(icono_proveedor(proveedor))
            boton.setIconSize(QSize(32, 32))
            boton.setMinimumHeight(58)
            boton.clicked.connect(lambda _=False, p=proveedor: self._elegir(p))
            raiz.addWidget(boton)

        fila = QHBoxLayout()
        fila.addStretch(1)
        self.btn_cancelar = QPushButton(_t("comun.cancelar"))
        self.btn_cancelar.clicked.connect(self.reject)
        fila.addWidget(self.btn_cancelar)
        raiz.addLayout(fila)

    def _elegir(self, proveedor: str) -> None:
        self._proveedor = proveedor
        self.accept()

    def proveedor_elegido(self) -> str | None:
        return self._proveedor


def _config_provisional(gestor: GestorPerfiles, proveedor: str) -> Config:
    """Config temporal mientras el diálogo pide el alias de la cuenta.

    El diálogo reubica estas rutas en cuanto el usuario escribe el nombre; al
    crear el perfil con ese alias, las rutas coinciden exactamente.
    """
    config = Config(proveedor=proveedor)
    base = gestor.base / "_nueva"
    # Zona de trabajo temporal: se limpia al empezar para no arrastrar
    # credenciales/token de un intento anterior (que harían aparecer el paso
    # del alias antes de seleccionar el JSON).
    shutil.rmtree(base, ignore_errors=True)
    shutil.rmtree(gestor.espejo_base / "_nueva", ignore_errors=True)
    config.config_dir = base / "config"
    config.cache_dir = base / "cache"
    config.credentials_file = config.config_dir / "credentials.json"
    config.token_file = config.config_dir / "token.json"
    config.db_file = base / "estado.db"
    config.log_file = config.cache_dir / "sync.log"
    config.sync_folder = gestor.espejo_base / "_nueva"
    config.ensure_dirs()
    return config


def conectar_nueva_cuenta(
    gestor: GestorPerfiles,
    proveedor: str,
    parent: QWidget | None = None,
) -> Perfil | None:
    """Pide credenciales y un alias, ejecuta OAuth y guarda la cuenta.

    El alias es obligatorio y se usa tal cual (saneado) como nombre de la
    carpeta espejo; si ya existe se avisa y no se crea nada.
    """
    config = _config_provisional(gestor, proveedor)

    if proveedor == "google":
        dialogo = DialogoCuenta(config, parent, gestor=gestor, proveedor=proveedor)
        if dialogo.exec() != QDialog.DialogCode.Accepted or not dialogo.credenciales():
            return None
        alias = dialogo.alias()
        creds = dialogo.credenciales()
        try:
            perfil = gestor.crear(proveedor, etiqueta=alias, alias=alias)
        except AliasEnUso as exc:
            _limpiar_instalacion(gestor, proveedor, alias)
            _avisar_alias(parent, str(exc))
            return None
        try:
            servicio = auth.crear_servicio(creds)
            info = ClienteDrive(servicio, config).info_usuario()
        except Exception as exc:  # noqa: BLE001 - el correo es informativo
            log.debug("No se pudo consultar el perfil de Google: %s", exc)
            info = {}
    elif proveedor == "onedrive":
        dialogo_ms = DialogoCuentaMS(
            config, parent, gestor=gestor, proveedor=proveedor
        )
        if dialogo_ms.exec() != QDialog.DialogCode.Accepted or not dialogo_ms.token():
            return None
        alias = dialogo_ms.alias()
        try:
            perfil = gestor.crear(proveedor, etiqueta=alias, alias=alias)
        except AliasEnUso as exc:
            _avisar_alias(parent, str(exc))
            return None
        try:
            def _token(recargar: bool = False) -> str:
                return auth_ms.obtener_access_token(config, forzar_refresco=recargar)

            info = ClienteOneDrive(_token).info_usuario()
        except Exception as exc:  # noqa: BLE001
            log.debug("No se pudo consultar el perfil de OneDrive: %s", exc)
            info = {}
    else:
        raise ValueError(f"Proveedor desconocido: {proveedor}")

    cuenta = info.get("email") or None
    return gestor.actualizar(perfil.id, etiqueta=alias, cuenta=cuenta)


def _avisar_alias(parent: QWidget | None, mensaje: str) -> None:
    if parent is not None:
        QMessageBox.warning(parent, _t("alias.titulo_en_uso"), mensaje)


def _limpiar_instalacion(
    gestor: GestorPerfiles, proveedor: str, alias: str
) -> None:
    """Rollback: borra el directorio que el diálogo instaló para un alias.

    Solo se usa cuando ``crear`` falla (alias en uso); el identificador es
    determinista y, si no hay perfil registrado con ese id, se elimina el
    directorio huérfano para que el usuario pueda reintentar.
    """
    identificador = gestor.id_para_alias(proveedor, alias)
    if gestor.obtener(identificador) is not None:
        return  # hay un perfil real: no borrar sus datos
    shutil.rmtree(gestor.ruta_perfil(identificador), ignore_errors=True)
    log.info("Rollback: se eliminó la instalación provisional %s", identificador)
