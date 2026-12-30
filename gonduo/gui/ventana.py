"""Ventana principal: explorador estilo OneDrive/Explorer con doble proveedor.

Al abrirse muestra exactamente el layout de la especificación: barra lateral
(*Quick access* con pines, proveedor activo, *This PC*, *Network*), tabla
principal con columnas ``Name / Status / Date modified / Type / Size`` y una
barra de estado limpia. La cola de actividad vive en un dock oculto que se
abre desde el botón *Activity* de la barra inferior (o desde el menú).

Cada cuenta sincronizada tiene su ``SesionUI`` (motor, base SQLite, cola de
transferencias y modelo propios); cambiar de proveedor en caliente solo cambia
la sesión visible, sin mezclar estados ni cancelar transferencias en curso.
"""

from __future__ import annotations

import contextlib
import logging
import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import (
    QFile,
    QModelIndex,
    QSize,
    QSortFilterProxyModel,
    QStandardPaths,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStyle,
    QSystemTrayIcon,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import copias as copias_mod
from .. import i18n, ofimatica, onlyoffice
from .. import reset as reset_mod
from ..config import AjustesGlobales, Config
from ..i18n import desuscribir, suscribir, t
from ..nube.base import ClienteNube
from ..perfiles import GestorPerfiles, Perfil
from ..servicio import SesionMotor, abrir_sesion, crear_cliente
from ..utils import EXPORT_FORMATS, tamano_legible
from .actividad import PanelActividad
from .barra_lateral import BarraLateral
from .dialogos import (
    DialogoProgreso,
    centrar,
    pedir_texto,
    selector_idioma,
)
from .explorador import (
    COL_DATE,
    COL_NAME,
    COL_SIZE,
    COL_STATUS,
    COL_TYPE,
    ROL_ORDEN,
    Entrada,
    ModeloExplorador,
    VistaTabla,
)
from .menu_contexto import ContextoMenu, construir_menu_contexto
from .migas import BarraMigas
from .recursos import color_estado, icono_gonduo, icono_proveedor
from .selector import DialogoNuevaCuenta, conectar_nueva_cuenta
from .tareas import en_segundo_plano
from .transferencias import GestorTransferencias

log = logging.getLogger("gonduo.gui.ventana")


def pines_por_defecto() -> list[Path]:
    """Carpetas locales sugeridas en *Quick access* (solo si existen)."""
    resultados: list[Path] = []
    for ubicacion in (
        QStandardPaths.StandardLocation.DesktopLocation,
        QStandardPaths.StandardLocation.DownloadLocation,
        QStandardPaths.StandardLocation.DocumentsLocation,
        QStandardPaths.StandardLocation.PicturesLocation,
    ):
        texto = QStandardPaths.writableLocation(ubicacion)
        if texto:
            ruta = Path(texto)
            if ruta.is_dir() and ruta not in resultados:
                resultados.append(ruta)
    if not resultados:
        for nombre in ("Desktop", "Downloads", "Documents", "Pictures"):
            ruta = Path.home() / nombre
            if ruta.is_dir():
                resultados.append(ruta)
    return resultados


@dataclass
class SesionUI:
    """Estado de interfaz de un perfil (su motor y su cola viven aquí)."""

    motor_sesion: SesionMotor
    raiz_id: str
    info: dict = field(default_factory=dict)
    gestor: GestorTransferencias | None = None
    modelo: ModeloExplorador | None = None
    proxy: QSortFilterProxyModel | None = None
    modo: str = "nube"
    carpeta_id: str | None = None
    carpeta_nombre: str = ""
    ruta_local: Path | None = None
    migas: list[tuple[str, str]] = field(default_factory=list)
    historial: list[tuple] = field(default_factory=list)
    cargado: bool = False

    @property
    def perfil(self) -> Perfil:
        return self.motor_sesion.perfil

    @property
    def config(self) -> Config:
        return self.motor_sesion.config

    @property
    def cliente(self) -> ClienteNube:
        return self.motor_sesion.cliente

    @property
    def motor(self):
        return self.motor_sesion.motor

    @property
    def db(self):
        return self.motor_sesion.db


class DialogoAjustes(QDialog):
    """Opciones avanzadas, gestión de cuentas y restablecimiento de fábrica."""

    def __init__(
        self,
        config: Config,
        parent: QWidget | None = None,
        *,
        gestor: GestorPerfiles | None = None,
        al_eliminar_cuenta=None,
        al_restablecer=None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self._gestor = gestor
        self._al_eliminar_cuenta = al_eliminar_cuenta
        self._al_restablecer = al_restablecer
        self.setWindowTitle(t("ui.settings"))
        self.setMinimumWidth(560)
        self.setModal(True)

        caja = QVBoxLayout(self)
        caja.setContentsMargins(24, 20, 24, 16)
        caja.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(8)
        self.form = form

        self.cmb_idioma = selector_idioma(
            lambda codigo: i18n.establecer_idioma(codigo)
        )
        form.addRow(t("ui.settings_language"), self.cmb_idioma)

        fila_carpeta = QHBoxLayout()
        self.txt_carpeta = QLineEdit(str(config.sync_folder))
        fila_carpeta.addWidget(self.txt_carpeta, 1)
        btn_elegir = QPushButton(t("ui.settings_choose"))
        btn_elegir.clicked.connect(self._elegir_carpeta)
        self.lbl_boton_elegir = btn_elegir
        fila_carpeta.addWidget(btn_elegir)
        self.lbl_carpeta = QLabel(t("ui.settings_sync_folder"))
        form.addRow(self.lbl_carpeta, fila_carpeta)

        self.txt_onlyoffice = QLineEdit(" ".join(config.onlyoffice_cmd))
        self.txt_onlyoffice.setPlaceholderText(t("ui.settings_onlyoffice_ph"))
        form.addRow(t("ui.settings_onlyoffice_cmd"), self.txt_onlyoffice)

        self.txt_ignorados = QLineEdit(", ".join(config.ignore_patterns))
        form.addRow(t("ui.settings_ignore"), self.txt_ignorados)

        self.txt_poll = QLineEdit(str(config.poll_interval))
        self.txt_poll.setMaximumWidth(100)
        form.addRow(t("ui.settings_poll"), self.txt_poll)

        self.txt_debounce = QLineEdit(str(config.debounce))
        self.txt_debounce.setMaximumWidth(100)
        form.addRow(t("ui.settings_debounce"), self.txt_debounce)

        self.chk_papelera = QCheckBox(t("ui.settings_trash"))
        self.chk_papelera.setChecked(config.trash_on_delete)
        form.addRow("", self.chk_papelera)

        self.chk_google = QCheckBox(t("ui.settings_google_docs"))
        self.chk_google.setChecked(config.sync_google_docs)
        form.addRow("", self.chk_google)
        caja.addLayout(form)

        self.lbl_info = QLabel()
        info = self.lbl_info

        def _info() -> None:
            info.setText(
                t("ui.settings_status", ruta=config.db_file)
                + "\n"
                + t(
                    "ui.settings_profile",
                    perfil=config.perfil_id,
                    proveedor=config.proveedor,
                )
            )

        _info()
        self._info_ajustes = _info
        info.setObjectName("Subtitulo")
        info.setWordWrap(True)
        caja.addWidget(info)

        # --- Cuentas conectadas (eliminar cuenta) ---------------------
        self.lbl_cuentas = QLabel(t("ui.accounts_section"))
        self.lbl_cuentas.setObjectName("Titulo")
        caja.addWidget(self.lbl_cuentas)
        fila_cuentas = QHBoxLayout()
        self.cmb_cuentas = QComboBox()
        self.cmb_cuentas.setMinimumWidth(240)
        fila_cuentas.addWidget(self.cmb_cuentas, 1)
        self.btn_eliminar_cuenta = QPushButton(t("ui.delete_account"))
        self.btn_eliminar_cuenta.clicked.connect(self._eliminar_cuenta)
        fila_cuentas.addWidget(self.btn_eliminar_cuenta)
        caja.addLayout(fila_cuentas)
        self.chk_borrar_espejo = QCheckBox(t("ui.delete_account_mirror"))
        self.chk_borrar_espejo.setChecked(True)
        caja.addWidget(self.chk_borrar_espejo)

        # --- Restablecer de fábrica (solo aquí, con confirmación) -----
        self.lbl_reset = QLabel(t("ui.reset_factory"))
        self.lbl_reset.setObjectName("Titulo")
        caja.addWidget(self.lbl_reset)
        self.chk_conservar_espejos = QCheckBox(t("ui.reset_keep_mirrors"))
        caja.addWidget(self.chk_conservar_espejos)
        self.btn_reset = QPushButton(t("ui.reset_button"))
        self.btn_reset.clicked.connect(self._restablecer)
        caja.addWidget(self.btn_reset)

        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        botones.accepted.connect(self._guardar)
        botones.rejected.connect(self.reject)
        caja.addWidget(botones)

        self._recargar_cuentas()

        self._obs = self._retraducir
        suscribir(self._obs)
        self.destroyed.connect(lambda *_args: desuscribir(self._obs))

    def _retraducir(self) -> None:
        """Reaplica los textos del diálogo al cambiar de idioma."""
        self.setWindowTitle(t("ui.settings"))
        claves = {
            self.cmb_idioma: "ui.settings_language",
            self.txt_carpeta: "ui.settings_sync_folder",
            self.txt_onlyoffice: "ui.settings_onlyoffice_cmd",
            self.txt_ignorados: "ui.settings_ignore",
            self.txt_poll: "ui.settings_poll",
            self.txt_debounce: "ui.settings_debounce",
        }
        for widget, clave in claves.items():
            etiqueta = self.form.labelForField(widget)
            if etiqueta is not None:
                etiqueta.setText(t(clave))
        self.lbl_carpeta.setText(t("ui.settings_sync_folder"))
        self.txt_onlyoffice.setPlaceholderText(t("ui.settings_onlyoffice_ph"))
        self.chk_papelera.setText(t("ui.settings_trash"))
        self.chk_google.setText(t("ui.settings_google_docs"))
        if getattr(self, "lbl_boton_elegir", None) is not None:
            self.lbl_boton_elegir.setText(t("ui.settings_choose"))
        self.lbl_cuentas.setText(t("ui.accounts_section"))
        self.btn_eliminar_cuenta.setText(t("ui.delete_account"))
        self.chk_borrar_espejo.setText(t("ui.delete_account_mirror"))
        self.lbl_reset.setText(t("ui.reset_factory"))
        self.chk_conservar_espejos.setText(t("ui.reset_keep_mirrors"))
        self.btn_reset.setText(t("ui.reset_button"))
        if hasattr(self, "_info_ajustes"):
            self._info_ajustes()

    # -- cuentas y restablecimiento -------------------------------------
    def _recargar_cuentas(self) -> None:
        """Rellena el desplegable con las cuentas registradas."""
        self.cmb_cuentas.clear()
        if self._gestor is None:
            self.cmb_cuentas.addItem(t("ui.accounts_none"), None)
        else:
            for perfil in self._gestor.listar():
                self.cmb_cuentas.addItem(perfil.titulo, perfil.id)
            if self.cmb_cuentas.count() == 0:
                self.cmb_cuentas.addItem(t("ui.accounts_none"), None)
        hay_cuentas = bool(self.cmb_cuentas.currentData())
        self.btn_eliminar_cuenta.setEnabled(
            hay_cuentas and self._al_eliminar_cuenta is not None
        )
        self.cmb_cuentas.setEnabled(hay_cuentas)
        self.chk_borrar_espejo.setEnabled(hay_cuentas)
        self.btn_reset.setEnabled(self._al_restablecer is not None)

    def _eliminar_cuenta(self) -> None:
        perfil_id = self.cmb_cuentas.currentData()
        if not perfil_id or self._al_eliminar_cuenta is None:
            return
        if self._al_eliminar_cuenta(perfil_id, self.chk_borrar_espejo.isChecked()):
            self._recargar_cuentas()

    def _restablecer(self) -> None:
        if self._al_restablecer is None:
            return
        conservar = self.chk_conservar_espejos.isChecked()
        if self._al_restablecer(borrar_espejos=not conservar):
            self.accept()

    def _elegir_carpeta(self) -> None:
        elegida = QFileDialog.getExistingDirectory(
            self, t("ui.folder_dialog_title"), self.txt_carpeta.text()
        )
        if elegida:
            self.txt_carpeta.setText(elegida)

    def _guardar(self) -> None:
        cfg = self.config
        try:
            cfg.sync_folder = Path(self.txt_carpeta.text().strip()).expanduser().resolve()
            cfg.poll_interval = max(2.0, float(self.txt_poll.text().strip() or "15"))
            cfg.debounce = max(0.2, float(self.txt_debounce.text().strip() or "1.5"))
        except ValueError:
            QMessageBox.warning(self, t("ui.settings"), t("ui.invalid_number"))
            return
        cfg.ignore_patterns = [
            p.strip() for p in self.txt_ignorados.text().split(",") if p.strip()
        ]
        texto_oo = self.txt_onlyoffice.text().strip()
        cfg.onlyoffice_cmd = shlex.split(texto_oo) if texto_oo else []
        cfg.trash_on_delete = self.chk_papelera.isChecked()
        cfg.sync_google_docs = self.chk_google.isChecked()
        cfg.idioma = i18n.idioma_actual()
        cfg.ensure_dirs()
        cfg.config_file.parent.mkdir(parents=True, exist_ok=True)
        import json

        cfg.config_file.write_text(
            json.dumps(cfg.as_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        self.accept()


class VentanaPrincipal(QMainWindow):
    def __init__(
        self,
        gestor: GestorPerfiles | None = None,
        perfil: Perfil | None = None,
        ajustes: AjustesGlobales | None = None,
        ruta_ajustes: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.gestor_perfiles = gestor or GestorPerfiles()
        self.perfil: Perfil | None = perfil
        self._ruta_ajustes = ruta_ajustes
        self.ajustes = ajustes or AjustesGlobales.load(ruta_ajustes)

        # Sesiones activas por perfil (sus motores y colas siguen vivos).
        self.sesiones: dict[str, SesionUI] = {}
        self._conectando: set[str] = set()
        self.sesion: SesionUI | None = None

        # Aliases de la sesión activa (cómodos para la UI y las pruebas).
        self.config: Config | None = None
        self.cliente: ClienteNube | None = None
        self.motor = None
        self.db = None
        self.gestor: GestorTransferencias | None = None

        self.panel_actividad: PanelActividad | None = None
        self.dock_actividad: QDockWidget | None = None
        self._vista_modo = self.ajustes.vista_iconos or "detalles"
        # Cerrar la ventana la minimiza a la bandeja del sistema (si existe).
        self.bandeja: QSystemTrayIcon | None = None
        self._saliendo = False
        #: Puesta a verdadero cuando la ventana pide volver al asistente
        #: inicial (última cuenta eliminada o reset de fábrica).
        self._pide_onboarding = False
        self._avisar_reset = True
        #: Portapapeles interno de copia/mover entre carpetas y cuentas.
        self._portapapeles: dict | None = None

        self.setWindowTitle("Gonduo")
        self.setWindowIcon(icono_gonduo(128))
        self.resize(1280, 780)
        self.setMinimumSize(980, 600)
        self._construir()
        self._crear_atajos()
        self._crear_bandeja()

        self._temporizador = QTimer(self)
        self._temporizador.setInterval(4000)
        self._temporizador.timeout.connect(self._refrescar_estados_activo)
        self._temporizador.start()

        # Retraducción en caliente al cambiar el idioma en cualquier diálogo.
        self._obs_idioma = self.retraducir_ui
        suscribir(self._obs_idioma)
        self.destroyed.connect(lambda *_args: desuscribir(self._obs_idioma))

    # ==================================================================
    # Retraducción de la interfaz (cambio de idioma en caliente)
    # ==================================================================
    def retraducir_ui(self) -> None:
        """Reaplica todos los textos visibles en el idioma activo."""
        self.barra_lateral.retraducir()
        self.barra_migas.retraducir()
        self.btn_atras.setToolTip(t("ui.back"))
        self.btn_sube.setToolTip(t("ui.up"))
        self.btn_proveedor.setToolTip(t("ui.switch_provider"))
        self.btn_recargar.setToolTip(t("ui.refresh"))
        self.txt_buscar.setPlaceholderText(t("ui.search"))
        self.lbl_estado_sync.setToolTip(t("ui.sync_status"))
        self.btn_menu.setToolTip(t("ui.settings"))
        self.dock_actividad.setWindowTitle(t("ui.activity"))
        self.lbl_sin_actividad.setText(t("ui.no_transfers"))
        self.btn_actividad.setToolTip(t("ui.activity_tip"))
        self._actualizar_boton_actividad()
        self.btn_proveedor.setMenu(self._construir_menu_proveedor())
        self.btn_menu.setMenu(self._construir_menu_opciones())
        self._actualizar_cuentas_lateral()
        for sesion in self.sesiones.values():
            if sesion.modelo is not None:
                sesion.modelo.reencabezar()
        self._reponer_estado()
        if self.sesion is not None:
            self._actualizar_cabecera_navegacion()
            self._actualizar_vacio()
            self._actualizar_estado_sync()
            self.btn_proveedor.setText(self.sesion.perfil.nombre_proveedor)

    # ==================================================================
    # Construcción
    # ==================================================================
    def _construir(self) -> None:
        raiz = QWidget()
        raiz.setObjectName("Raiz")
        self.setCentralWidget(raiz)
        caja = QVBoxLayout(raiz)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(0)

        caja.addWidget(self._crear_barra_superior())

        cuerpo = QHBoxLayout()
        cuerpo.setContentsMargins(0, 0, 0, 0)
        cuerpo.setSpacing(0)

        pines = [Path(p) for p in self.ajustes.pines if Path(p).is_dir()]
        if not pines:
            pines = pines_por_defecto()
            if pines and not self.ajustes.pines:
                self.ajustes.pines = [str(p) for p in pines]
        proveedor = self.perfil.proveedor if self.perfil else "onedrive"
        etiqueta = self.perfil.nombre_proveedor if self.perfil else "OneDrive"
        self.barra_lateral = BarraLateral(
            pines=pines,
            proveedor=proveedor,
            etiqueta_proveedor=etiqueta,
            raiz_local=Path.home(),
        )
        self.barra_lateral.abrir_local.connect(self._navegar_local)
        self.barra_lateral.abrir_proveedor.connect(self._abrir_proveedor)
        self.barra_lateral.abrir_cuenta.connect(self._abrir_cuenta)
        self.barra_lateral.abrir_red.connect(self._mostrar_red)
        self.barra_lateral.anadir_pin_solicitado.connect(self._anclar_carpeta)
        self.barra_lateral.quitar_pin.connect(self._quitar_pin)
        self.barra_lateral.soltar_remotos.connect(self._descargar_en_carpeta)
        cuerpo.addWidget(self.barra_lateral)

        cuerpo.addWidget(self._crear_pagina_tabla(), 1)
        caja.addLayout(cuerpo, 1)

        self._crear_dock_actividad()
        self._crear_barra_estado()

        if self.perfil is not None:
            self.barra_lateral.establecer_proveedor(
                self.perfil.proveedor, self.perfil.nombre_proveedor
            )
        self._actualizar_cuentas_lateral()

    def _crear_barra_superior(self) -> QWidget:
        barra = QWidget()
        barra.setObjectName("BarraSuperior")
        fila = QHBoxLayout(barra)
        fila.setContentsMargins(8, 6, 10, 6)
        fila.setSpacing(6)

        self.btn_atras = QToolButton()
        self.btn_atras.setObjectName("Icono")
        self.btn_atras.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowBack)
        )
        self.btn_atras.setToolTip(t("ui.back"))
        self.btn_atras.clicked.connect(self._atras)
        fila.addWidget(self.btn_atras)

        self.btn_sube = QToolButton()
        self.btn_sube.setObjectName("Icono")
        self.btn_sube.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowUp))
        self.btn_sube.setToolTip(t("ui.up"))
        self.btn_sube.clicked.connect(self._subir_un_nivel)
        fila.addWidget(self.btn_sube)

        self.btn_proveedor = QPushButton(
            self.perfil.nombre_proveedor if self.perfil else t("ui.cloud_accounts")
        )
        self.btn_proveedor.setObjectName("BotonProveedor")
        self.btn_proveedor.setIcon(
            icono_proveedor(self.perfil.proveedor if self.perfil else "onedrive")
        )
        self.btn_proveedor.setIconSize(QSize(18, 18))
        self.btn_proveedor.setToolTip(t("ui.switch_provider"))
        self.btn_proveedor.setMenu(self._construir_menu_proveedor())
        fila.addWidget(self.btn_proveedor)

        self.btn_recargar = QToolButton()
        self.btn_recargar.setObjectName("Icono")
        self.btn_recargar.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload)
        )
        self.btn_recargar.setToolTip(t("ui.refresh"))
        self.btn_recargar.clicked.connect(self._refrescar_vista)
        fila.addWidget(self.btn_recargar)

        self.barra_migas = BarraMigas()
        self.barra_migas.navegar.connect(self._navegar_miga)
        self.barra_migas.editar.connect(self._editar_ruta)
        fila.addWidget(self.barra_migas, 1)

        # Ruta escrita a mano (oculta; se muestra con el lápiz o Ctrl+L).
        self.lbl_ruta = QLineEdit()
        self.lbl_ruta.setObjectName("Ruta")
        self.lbl_ruta.setReadOnly(True)
        self.lbl_ruta.setPlaceholderText("Gonduo")
        self.lbl_ruta.returnPressed.connect(self._ir_a_ruta_escrita)
        self.lbl_ruta.setVisible(False)
        fila.addWidget(self.lbl_ruta, 1)

        self.txt_buscar = QLineEdit()
        self.txt_buscar.setObjectName("Buscar")
        self.txt_buscar.setPlaceholderText(t("ui.search"))
        self.txt_buscar.setClearButtonEnabled(True)
        self.txt_buscar.setMaximumWidth(240)
        self.txt_buscar.textChanged.connect(self._filtrar)
        fila.addWidget(self.txt_buscar)

        self.lbl_estado_sync = QLabel("●")
        self.lbl_estado_sync.setObjectName("EstadoSync")
        self.lbl_estado_sync.setToolTip(t("ui.sync_status"))
        fila.addWidget(self.lbl_estado_sync)

        self.btn_menu = QToolButton()
        self.btn_menu.setObjectName("Icono")
        self.btn_menu.setText("⋯")
        self.btn_menu.setToolTip(t("ui.settings"))
        self.btn_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_menu.setMenu(self._construir_menu_opciones())
        fila.addWidget(self.btn_menu)
        return barra

    def _crear_pagina_tabla(self) -> QWidget:
        pagina = QWidget()
        caja = QVBoxLayout(pagina)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(0)

        self.lbl_vacio = QLabel("")
        self.lbl_vacio.setObjectName("EstadoVacio")
        self.lbl_vacio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_vacio.setVisible(False)
        caja.addWidget(self.lbl_vacio, 1)

        self.tabla = VistaTabla()
        self.tabla.setColumnWidth(COL_NAME, 380)
        self.tabla.setColumnWidth(COL_STATUS, 150)
        self.tabla.setColumnWidth(COL_DATE, 150)
        self.tabla.setColumnWidth(COL_TYPE, 130)
        self.tabla.horizontalHeader().setStretchLastSection(False)
        self.tabla.horizontalHeader().setSectionResizeMode(
            COL_NAME, QHeaderView.ResizeMode.Stretch
        )
        self.tabla.setIconSize(QSize(20, 20))
        self.tabla.doubleClicked.connect(self._abrir_por_indice)
        self.tabla.customContextMenuRequested.connect(self._menu_contexto)
        self.tabla.soltar_locales.connect(self._soltar_locales)
        caja.addWidget(self.tabla, 1)
        return pagina

    def _crear_dock_actividad(self) -> None:
        dock = QDockWidget(t("ui.activity"), self)
        dock.setObjectName("Actividad")
        dock.setAllowedAreas(
            Qt.DockWidgetArea.BottomDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )
        dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        contenedor = QWidget()
        caja = QVBoxLayout(contenedor)
        caja.setContentsMargins(8, 4, 8, 6)
        self.lbl_sin_actividad = QLabel(t("ui.no_transfers"))
        self.lbl_sin_actividad.setObjectName("Subtitulo")
        caja.addWidget(self.lbl_sin_actividad)
        dock.setWidget(contenedor)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
        dock.hide()
        self.dock_actividad = dock

    def _crear_barra_estado(self) -> None:
        barra = self.statusBar()
        barra.setObjectName("BarraEstado")
        self.lbl_estado_barra = QLabel(t("ui.ready"))
        self.lbl_estado_barra.setObjectName("EstadoSync")
        self._estado_actual: tuple[str | None, dict] = ("ui.ready", {})
        barra.addWidget(self.lbl_estado_barra, 1)
        self.btn_actividad = QPushButton(t("ui.activity"))
        self.btn_actividad.setObjectName("Icono")
        self.btn_actividad.setToolTip(t("ui.activity_tip"))
        self.btn_actividad.clicked.connect(self._alternar_actividad)
        barra.addPermanentWidget(self.btn_actividad)

    def _poner_estado(self, clave: str | None, **kw) -> None:
        """Fija el mensaje de la barra de estado y lo recuerda para retraducir."""
        self._estado_actual = (clave, kw)
        if clave is None:
            return
        self.lbl_estado_barra.setText(t(clave, **kw))

    def _reponer_estado(self) -> None:
        """Reaplica el último mensaje lógico en el idioma activo."""
        clave, kw = getattr(self, "_estado_actual", (None, {}))
        if clave:
            self.lbl_estado_barra.setText(t(clave, **kw))

    def _crear_atajos(self) -> None:
        acciones = (
            ("F5", self._refrescar_vista),
            ("Ctrl+R", self._refrescar_vista),
            ("Alt+Left", self._atras),
            ("F2", self._renombrar_seleccion),
            ("Delete", self._enviar_papelera),
            ("Ctrl+L", self._editar_ruta),
        )
        for secuencia, callback in acciones:
            accion = QAction(self)
            accion.setShortcut(QKeySequence(secuencia))
            accion.triggered.connect(callback)
            self.addAction(accion)
            setattr(self, f"_accion_{secuencia.replace('+', '_')}", accion)

    # ==================================================================
    # Menús de cabecera
    # ==================================================================
    def _construir_menu_proveedor(self) -> QMenu:
        menu = QMenu(self)
        actual = self.sesion.perfil.id if self.sesion else (
            self.perfil.id if self.perfil else None
        )
        for perfil in self.gestor_perfiles.listar():
            accion = QAction(
                icono_proveedor(perfil.proveedor),
                perfil.titulo,
                menu,
            )
            accion.setCheckable(True)
            accion.setChecked(perfil.id == actual)
            accion.setData(perfil.id)
            accion.triggered.connect(
                lambda _=False, pid=perfil.id: self._cambiar_perfil(pid)
            )
            menu.addAction(accion)
        menu.addSeparator()
        anadir = QAction(t("ui.add_account"), menu)
        anadir.triggered.connect(self._anadir_cuenta)
        menu.addAction(anadir)
        cuentas = self.gestor_perfiles.listar()
        if cuentas:
            borrar = menu.addMenu(t("ui.delete_account"))
            for perfil in cuentas:
                accion_borrar = QAction(
                    icono_proveedor(perfil.proveedor), perfil.titulo, borrar
                )
                accion_borrar.triggered.connect(
                    lambda _=False, pid=perfil.id: self.eliminar_cuenta(pid)
                )
                borrar.addAction(accion_borrar)
        ajustes = QAction(t("ui.settings"), menu)
        ajustes.triggered.connect(self._abrir_ajustes)
        menu.addAction(ajustes)
        return menu

    def _construir_menu_opciones(self) -> QMenu:
        menu = QMenu(self)
        act = QAction(t("ui.settings"), menu)
        act.triggered.connect(self._abrir_ajustes)
        menu.addAction(act)
        act = QAction(t("ui.activity"), menu)
        act.triggered.connect(self._alternar_actividad)
        menu.addAction(act)
        act = QAction(t("ui.sync_now"), menu)
        act.triggered.connect(self._refrescar_vista)
        menu.addAction(act)
        menu.addSeparator()
        act = QAction(t("ui.minimize_to_tray"), menu)
        act.setCheckable(True)
        act.setChecked(self.bandeja is not None)
        act.triggered.connect(self._alternar_bandeja)
        menu.addAction(act)
        return menu

    def _alternar_bandeja(self, activo: bool) -> None:
        """Activa o desactiva cerrar-minimizando a la bandeja."""
        if activo:
            self._crear_bandeja(forzar=True)
        elif self.bandeja is not None:
            self.bandeja.hide()
            self.bandeja = None

    # ==================================================================
    # Detección de suites ofimáticas (cacheada para el menú)
    # ==================================================================
    def _suites_disponibles(self) -> list:
        ahora = time.monotonic()
        cache = getattr(self, "_suites_cache", None)
        if cache is not None and ahora - cache[0] < 30.0:
            return cache[1]
        suites = ofimatica.detectar_suites(
            extension=""
        )
        self._suites_cache = (ahora, suites)
        return suites

    # ==================================================================
    # Reset de fábrica (solo desde Configuración)
    # ==================================================================
    def _restablecer_gonduo(
        self, *, borrar_espejos: bool = True, confirmar: bool = True
    ) -> bool:
        """Borra cuentas, tokens, bases y (opcional) carpetas espejo."""
        self._avisar_reset = confirmar
        if confirmar:
            rutas_lista = reset_mod.listar_limpieza(self.gestor_perfiles)
            vista = "\n".join(f"• {r}" for r in rutas_lista[:14])
            if len(rutas_lista) > 14:
                vista += t("ui.reset_more", n=len(rutas_lista) - 14)
            clave = (
                "ui.reset_confirm" if borrar_espejos else "ui.reset_confirm_keep"
            )
            respuesta = QMessageBox.question(
                self,
                t("ui.reset_title"),
                t(clave, lista=vista),
            )
            if respuesta != QMessageBox.StandardButton.Yes:
                return False
        self._detener_sesiones()
        resultado = reset_mod.restablecer(
            self.gestor_perfiles, borrar_espejos=borrar_espejos
        )
        log.info("Reset solicitado desde la interfaz: %s", resultado.eliminados)
        if self.isVisible() and self._avisar_reset:
            QMessageBox.information(
                self,
                t("ui.reset_title"),
                t("ui.reset_done", n=resultado.total),
            )
        self._volver_a_onboarding()
        return True

    def _volver_a_onboarding(self) -> None:
        """Cierra la ventana pidiendo que la app arranque en el asistente."""
        self._pide_onboarding = True
        self._salir_completo()

    # ==================================================================
    # Eliminar cuenta (perfil + datos + carpeta espejo opcional)
    # ==================================================================
    def _confirmar_eliminar_cuenta(self, perfil: Perfil) -> tuple[bool, bool]:
        """Pide confirmación; devuelve ``(aceptado, borrar_carpeta_espejo)``."""
        espejo = Path(self.gestor_perfiles.config_de(perfil).sync_folder)
        caja = QMessageBox(self)
        caja.setWindowTitle(t("ui.delete_account_title"))
        caja.setIcon(QMessageBox.Icon.Warning)
        caja.setText(t("ui.delete_account_confirm", titulo=perfil.titulo))
        caja.setInformativeText(
            t("ui.delete_account_detail", ruta=str(espejo))
        )
        casilla = QCheckBox(t("ui.delete_account_mirror"))
        casilla.setChecked(True)
        caja.setCheckBox(casilla)
        caja.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        caja.setDefaultButton(QMessageBox.StandardButton.No)
        aceptado = caja.exec() == QMessageBox.StandardButton.Yes
        return aceptado, casilla.isChecked()

    def eliminar_cuenta(
        self, perfil_id: str, *, borrar_espejo: bool | None = None
    ) -> bool:
        """Elimina una cuenta: detiene su motor, borra datos y libera el alias.

        Si ``borrar_espejo`` es ``None`` se pregunta al usuario (junto con la
        confirmación). Si era la cuenta activa, pasa a otra o, si no quedan,
        vuelve al asistente inicial.
        """
        perfil = self.gestor_perfiles.obtener(perfil_id)
        if perfil is None:
            return False
        if borrar_espejo is None:
            aceptado, borrar_espejo = self._confirmar_eliminar_cuenta(perfil)
            if not aceptado:
                return False
        era_activa = self.sesion is not None and self.sesion.perfil.id == perfil_id
        sesion = self.sesiones.pop(perfil_id, None)
        if sesion is not None:
            with contextlib.suppress(Exception):
                sesion.motor_sesion.detener()
        self._conectando.discard(perfil_id)
        borrados = self.gestor_perfiles.eliminar_cuenta(
            perfil_id, borrar_espejo=bool(borrar_espejo)
        )
        log.info("Cuenta %s eliminada: %s", perfil_id, borrados)
        self._poner_estado("ui.delete_account_done", titulo=perfil.titulo)
        self.btn_proveedor.setMenu(self._construir_menu_proveedor())

        restantes = self.gestor_perfiles.listar()
        if not restantes:
            # Última cuenta: arrancar de cero en el asistente de conexión.
            self._actualizar_cuentas_lateral()
            self._volver_a_onboarding()
            return True
        if era_activa:
            self.sesion = None
            self.perfil = None
            self._cambiar_perfil(restantes[0].id)
        else:
            self._actualizar_cuentas_lateral()
        return True

    # ==================================================================
    # Arranque y sesiones
    # ==================================================================
    def iniciar(self) -> None:
        if self.perfil is not None and self.perfil.id not in self.sesiones:
            self._conectar_perfil(self.perfil)

    def _conectar_perfil(self, perfil: Perfil) -> None:
        if perfil.id in self.sesiones:
            self._activar_sesion(self.sesiones[perfil.id])
            return
        if perfil.id in self._conectando:
            return
        self._conectando.add(perfil.id)
        config = self.gestor_perfiles.config_de(perfil)
        self._poner_estado("ui.connecting_to", nombre=perfil.nombre_proveedor)
        en_segundo_plano(
            self._preparar_cliente,
            lambda resultado: self._cliente_listo(perfil, resultado),
            lambda mensaje: self._cliente_fallo(perfil, mensaje),
            perfil,
            config,
        )

    def _preparar_cliente(self, perfil: Perfil, config: Config):
        cliente = crear_cliente(perfil, config)
        if cliente is None:
            raise RuntimeError(t("ui.no_credentials"))
        info = cliente.info_usuario()
        raiz = cliente.raiz_id()
        return cliente, info, raiz, config

    def _cliente_listo(self, perfil: Perfil, resultado) -> None:
        self._conectando.discard(perfil.id)
        cliente, info, raiz, config = resultado
        sesion = self._crear_sesion_ui(perfil, config, cliente, raiz, info)
        en_segundo_plano(
            sesion.motor.arrancar,
            lambda _: self.statusBar().showMessage(
                t("ui.sync_folder_msg", ruta=sesion.config.sync_folder)
            ),
            lambda m: self.statusBar().showMessage(
                t("ui.sync_unavailable", motivo=m)
            ),
        )

    def _cliente_fallo(self, perfil: Perfil, mensaje: str) -> None:
        self._conectando.discard(perfil.id)
        self._poner_estado("ui.not_connected", mensaje=mensaje)
        log.warning("No se pudo conectar %s: %s", perfil.id, mensaje)
        # El perfil ya está registrado: refrescar menú y barra lateral.
        self.btn_proveedor.setMenu(self._construir_menu_proveedor())
        self._actualizar_cuentas_lateral()

    def _crear_sesion_ui(
        self,
        perfil: Perfil,
        config: Config,
        cliente: ClienteNube,
        raiz_id: str,
        info: dict | None = None,
        *,
        arrancar: bool = False,
    ) -> SesionUI:
        ms = abrir_sesion(perfil, config, cliente)
        ms.motor.raiz_remota = raiz_id
        gestor = GestorTransferencias(cliente, self)
        gestor.s.cola_cambiada.connect(self._actualizar_boton_actividad)
        modelo = ModeloExplorador(ms.motor, self)
        proxy = QSortFilterProxyModel(self)
        proxy.setSourceModel(modelo)
        proxy.setSortRole(ROL_ORDEN)
        proxy.setDynamicSortFilter(True)
        proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        proxy.setFilterKeyColumn(COL_NAME)
        sesion = SesionUI(
            motor_sesion=ms,
            raiz_id=raiz_id,
            info=info or {},
            gestor=gestor,
            modelo=modelo,
            proxy=proxy,
        )
        modelo.modelReset.connect(lambda s=sesion: self._modelo_reseteado(s))
        # El observador del motor solo actualiza la UI si esa sesión es la activa.
        ms.motor.estado.observar(
            lambda estado, s=sesion: self._motor_de_sesion_cambiado(s, estado)
        )
        self.sesiones[perfil.id] = sesion
        if arrancar:
            en_segundo_plano(ms.motor.arrancar, lambda _: None, lambda m: None)
        self._activar_sesion(sesion)
        return sesion

    def _activar_sesion(self, sesion: SesionUI) -> None:
        self.sesion = sesion
        self.perfil = sesion.perfil
        self.config = sesion.config
        self.cliente = sesion.cliente
        self.motor = sesion.motor
        self.db = sesion.db
        self.gestor = sesion.gestor

        self.tabla.setModel(sesion.proxy)
        self.tabla.setSortingEnabled(True)
        self._aplicar_vista(self._vista_modo)
        self._filtrar(self.txt_buscar.text())

        self.btn_proveedor.setText(
            f"{sesion.perfil.nombre_proveedor}"
        )
        self.btn_proveedor.setIcon(icono_proveedor(sesion.perfil.proveedor))
        self.btn_proveedor.setToolTip(
            f"{sesion.perfil.titulo} — {t('ui.switch_provider')}"
        )
        self.btn_proveedor.setMenu(self._construir_menu_proveedor())
        self.barra_lateral.establecer_proveedor(
            sesion.perfil.proveedor, sesion.perfil.nombre_proveedor
        )
        self._actualizar_cuentas_lateral()
        self.barra_lateral.marcar_proveedor()

        self.ajustes.ultimo_perfil = sesion.perfil.id
        self._guardar_ajustes()

        # La tabla siempre queda visible al cambiar de cuenta (pudo quedar
        # oculta si la vista anterior estaba vacía).
        self.lbl_vacio.setVisible(False)
        self.tabla.setVisible(True)

        # Panel de actividad reasignado al gestor de esta sesión.
        if self.panel_actividad is None:
            self.panel_actividad = PanelActividad(sesion.gestor, self)
            self.lbl_sin_actividad.hide()
            self.dock_actividad.setWidget(self.panel_actividad)
            self.dock_actividad.hide()
        else:
            self.panel_actividad.cambiar_gestor(sesion.gestor)
        self._actualizar_boton_actividad()

        nombre_raiz = getattr(sesion.cliente, "etiqueta_raiz", "Cloud")
        if not sesion.cargado:
            sesion.cargado = True
            self._navegar_nube(
                sesion.raiz_id, nombre_raiz, migas=[(sesion.raiz_id, nombre_raiz)], push=False
            )
        elif (
            sesion.modo == "nube"
            and sesion.modelo.rowCount() == 0
            and sesion.carpeta_id is None
        ):
            # La sesión quedó «cargada» pero sin filas (listado fallido o
            # interrumpido): se reintenta la carga de la raíz.
            self._navegar_nube(
                sesion.raiz_id, nombre_raiz, migas=[(sesion.raiz_id, nombre_raiz)], push=False
            )
        else:
            self._actualizar_cabecera_navegacion()
        self._actualizar_vacio()
        self._actualizar_estado_sync()

    def _actualizar_cuentas_lateral(self) -> None:
        """Pinta en la barra lateral todas las cuentas registradas."""
        perfiles = self.gestor_perfiles.listar()
        cuentas: list[tuple[str, str, str]] = []
        for perfil in perfiles:
            if len(perfiles) == 1:
                etiqueta = perfil.nombre_proveedor
            else:
                etiqueta = perfil.etiqueta or perfil.nombre_proveedor
            cuentas.append((perfil.id, etiqueta, perfil.proveedor))
        activo = self.sesion.perfil.id if self.sesion is not None else (
            self.perfil.id if self.perfil is not None else None
        )
        self.barra_lateral.establecer_cuentas(cuentas, activo)

    def _abrir_cuenta(self, perfil_id: str) -> None:
        """Clic en una cuenta de la barra lateral (mismo flujo que el menú)."""
        if self.sesion is not None and self.sesion.perfil.id == perfil_id:
            self._abrir_proveedor()
            return
        self._cambiar_perfil(perfil_id)

    def activar_perfil(self, perfil_id: str) -> bool:
        """Activa una cuenta ya conectada o la conecta si aún no hay sesión."""
        perfil = self.gestor_perfiles.obtener(perfil_id)
        if perfil is None:
            return False
        if self.sesion is not None and self.sesion.perfil.id == perfil_id:
            # Misma cuenta: refrescar la vista sin desmontar nada.
            self._actualizar_cabecera_navegacion()
            self._actualizar_cuentas_lateral()
            self.btn_proveedor.setMenu(self._construir_menu_proveedor())
            return True
        self.perfil = perfil
        if perfil_id in self.sesiones:
            self._activar_sesion(self.sesiones[perfil_id])
            self.statusBar().showMessage(t("ui.switched_to", titulo=perfil.titulo))
            return True
        self._conectar_perfil(perfil)
        return True

    def _cambiar_perfil(self, perfil_id: str) -> None:
        """Alias histórico de :meth:`activar_perfil` (menú, bandeja, lateral)."""
        self.activar_perfil(perfil_id)

    def activar_con_cliente(
        self,
        perfil: Perfil,
        cliente: ClienteNube,
        raiz_id: str = "root",
        info: dict | None = None,
        *,
        arrancar: bool = False,
    ) -> SesionUI:
        """Atajo (usado por pruebas) para instalar una sesión ya construida."""
        config = self.gestor_perfiles.config_de(perfil)
        return self._crear_sesion_ui(
            perfil, config, cliente, raiz_id, info, arrancar=arrancar
        )

    def _anadir_cuenta(self) -> None:
        dialogo = DialogoNuevaCuenta(self)
        centrar(dialogo)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return
        proveedor = dialogo.proveedor_elegido()
        if not proveedor:
            return
        perfil = conectar_nueva_cuenta(self.gestor_perfiles, proveedor, self)
        if perfil is None:
            return
        self._actualizar_cuentas_lateral()
        self._conectar_perfil(perfil)

    # ==================================================================
    # Navegación
    # ==================================================================
    def _actualizar_cabecera_navegacion(self) -> None:
        sesion = self.sesion
        if sesion is None:
            return
        if sesion.modo == "local" and sesion.ruta_local is not None:
            ruta = sesion.ruta_local
            self.lbl_ruta.setText(str(ruta))
            self.lbl_ruta.setToolTip(str(ruta))
            segmentos = [(i, parte) for i, parte in enumerate(ruta.parts)]
        elif sesion.modo == "red":
            self.lbl_ruta.setText(t("ui.network"))
            segmentos = [(0, t("ui.network"))]
        else:
            texto = " / ".join(nombre for _, nombre in sesion.migas) or t(
                "ui.cloud_generic"
            )
            self.lbl_ruta.setText(texto)
            self.lbl_ruta.setToolTip(texto)
            segmentos = list(enumerate(nombre for _, nombre in sesion.migas))
        self.barra_migas.establecer(segmentos)

    # -- migas y edición manual de ruta ---------------------------------
    def _navegar_miga(self, indice: int) -> None:
        """Clic en un segmento de la barra de migas."""
        sesion = self.sesion
        if sesion is None:
            return
        if sesion.modo == "local" and sesion.ruta_local is not None:
            partes = sesion.ruta_local.parts
            if 0 <= indice < len(partes):
                self._navegar_local(Path(*partes[: indice + 1]))
            return
        if sesion.modo == "nube" and 0 <= indice < len(sesion.migas):
            migas = sesion.migas[: indice + 1]
            file_id, nombre = migas[-1]
            self._navegar_nube(file_id, nombre, migas=migas, push=True)

    def _editar_ruta(self) -> None:
        """Muestra el campo editable con la ruta actual (Ctrl+L o lápiz)."""
        self.barra_migas.setVisible(False)
        self.lbl_ruta.setReadOnly(False)
        self.lbl_ruta.setVisible(True)
        self.lbl_ruta.setFocus()
        self.lbl_ruta.selectAll()

    def _volver_a_migas(self) -> None:
        self.lbl_ruta.setVisible(False)
        self.lbl_ruta.setReadOnly(True)
        self.barra_migas.setVisible(True)

    def _ir_a_ruta_escrita(self) -> None:
        """Enter en el campo de ruta: navega a carpeta local o a una miga."""
        texto = self.lbl_ruta.text().strip()
        self._volver_a_migas()
        if not texto:
            return
        ruta = Path(texto).expanduser()
        if ruta.is_dir():
            self._navegar_local(ruta)
            return
        sesion = self.sesion
        if sesion is not None and sesion.modo == "nube":
            actuales = [nombre for _, nombre in sesion.migas]
            pedidos = [p.strip() for p in texto.split("/") if p.strip()]
            if pedidos and actuales[: len(pedidos)] == pedidos:
                self._navegar_miga(len(pedidos) - 1)
                return
        self.statusBar().showMessage(f"Path not found: {texto}")

    def _snapshot(self) -> tuple | None:
        sesion = self.sesion
        if sesion is None:
            return None
        if sesion.modo == "local" and sesion.ruta_local is not None:
            return ("local", sesion.ruta_local)
        if sesion.modo == "nube" and sesion.carpeta_id:
            return ("nube", sesion.carpeta_id, sesion.carpeta_nombre, list(sesion.migas))
        return None

    def _registrar_historial(self) -> None:
        sesion = self.sesion
        if sesion is None:
            return
        actual = self._snapshot()
        if actual is not None and (not sesion.historial or sesion.historial[-1] != actual):
            sesion.historial.append(actual)
            if len(sesion.historial) > 50:
                sesion.historial.pop(0)

    def _navegar_nube(
        self,
        file_id: str,
        nombre: str,
        *,
        migas: list[tuple[str, str]] | None = None,
        push: bool = True,
    ) -> None:
        sesion = self.sesion
        if sesion is None or sesion.cliente is None:
            return
        if push:
            self._registrar_historial()
        if migas is None:
            migas = list(sesion.migas)
            if migas and migas[-1][0] == file_id:
                pass
            elif migas:
                migas = [*migas, (file_id, nombre)]
            else:
                migas = [(file_id, nombre)]
        dir_rel = "/".join(n for _, n in migas[1:])
        self.barra_lateral.marcar_proveedor()
        self._poner_estado("ui.loading", nombre=nombre)

        def exito(hijos) -> None:
            sesion.modo = "nube"
            sesion.carpeta_id = file_id
            sesion.carpeta_nombre = nombre
            sesion.ruta_local = None
            sesion.migas = list(migas)
            sesion.modelo.establecer_remotos(hijos, file_id, nombre, dir_rel=dir_rel)
            if self.sesion is sesion:
                self._actualizar_cabecera_navegacion()
                self._actualizar_vacio()
                self._poner_estado(
                    "ui.items", n=len(hijos), perfil=sesion.perfil.titulo
                )

        def fallo(mensaje: str) -> None:
            log.warning("No se pudo listar %s: %s", file_id, mensaje)
            if self.sesion is sesion:
                self._poner_estado("ui.error_generic", mensaje=mensaje)

        en_segundo_plano(sesion.cliente.listar_hijos, exito, fallo, file_id)

    def _navegar_local(self, ruta: Path | str, *, push: bool = True) -> None:
        sesion = self.sesion
        ruta = Path(ruta).expanduser()
        if not ruta.is_dir():
            return
        with contextlib.suppress(OSError):
            ruta = ruta.resolve()
        if push:
            self._registrar_historial()
        if sesion is None:
            self._mostrar_local_sin_sesion(ruta)
            return
        sesion.modo = "local"
        sesion.ruta_local = ruta
        sesion.carpeta_id = None
        sesion.migas = []
        sesion.modelo.establecer_locales(ruta)
        self.barra_lateral.marcar_local(ruta)
        self._actualizar_cabecera_navegacion()
        self._actualizar_vacio()
        self._estado_actual = (None, {})
        self.lbl_estado_barra.setText(f"{ruta}")

    def _mostrar_local_sin_sesion(self, ruta: Path) -> None:
        """Permite navegar *This PC* antes de conectar ninguna cuenta."""
        if self.tabla.model() is None:
            modelo = ModeloExplorador(None, self)
            proxy = QSortFilterProxyModel(self)
            proxy.setSourceModel(modelo)
            proxy.setSortRole(ROL_ORDEN)
            self._modelo_sin_sesion = modelo
            self._proxy_sin_sesion = proxy
            self.tabla.setModel(proxy)
        modelo = self._modelo_sin_sesion
        modelo.establecer_locales(ruta)
        self.lbl_ruta.setText(str(ruta))
        self.barra_migas.establecer(
            [(i, parte) for i, parte in enumerate(ruta.parts)]
        )
        self.barra_lateral.marcar_local(ruta)
        self._actualizar_vacio()

    def _abrir_proveedor(self) -> None:
        sesion = self.sesion
        if sesion is None:
            if self.perfil is not None:
                self._conectar_perfil(self.perfil)
            return
        nombre_raiz = getattr(sesion.cliente, "etiqueta_raiz", "Cloud")
        self._navegar_nube(
            sesion.raiz_id, nombre_raiz, migas=[(sesion.raiz_id, nombre_raiz)], push=True
        )

    def _mostrar_red(self) -> None:
        sesion = self.sesion
        self.barra_lateral.marcar_local(None)
        self.lbl_ruta.setText(t("ui.network"))
        self.barra_migas.establecer([(0, t("ui.network"))])
        if sesion is not None:
            sesion.modo = "red"
            sesion.modelo.establecer_vacio(t("ui.network"))
        self._poner_estado("ui.network_unavailable")
        self._actualizar_vacio()

    def _atras(self) -> None:
        sesion = self.sesion
        if sesion is None or not sesion.historial:
            return
        destino = sesion.historial.pop()
        if destino[0] == "local":
            self._navegar_local(destino[1], push=False)
        elif destino[0] == "nube":
            _, file_id, nombre, migas = destino
            self._navegar_nube(file_id, nombre, migas=migas, push=False)

    def _subir_un_nivel(self) -> None:
        sesion = self.sesion
        if sesion is None:
            return
        if sesion.modo == "local" and sesion.ruta_local is not None:
            padre = sesion.ruta_local.parent
            if padre != sesion.ruta_local:
                self._navegar_local(padre)
            return
        if sesion.modo == "nube" and len(sesion.migas) > 1:
            migas = sesion.migas[:-1]
            file_id, nombre = migas[-1]
            self._navegar_nube(file_id, nombre, migas=migas, push=True)

    def _refrescar_vista(self) -> None:
        sesion = self.sesion
        if sesion is None:
            return
        if sesion.modo == "local" and sesion.ruta_local is not None:
            self._navegar_local(sesion.ruta_local, push=False)
        elif sesion.modo == "nube" and sesion.carpeta_id:
            self._navegar_nube(
                sesion.carpeta_id, sesion.carpeta_nombre, migas=list(sesion.migas), push=False
            )

    def _filtrar(self, texto: str) -> None:
        for sesion in self.sesiones.values():
            if sesion.proxy is not None:
                sesion.proxy.setFilterFixedString(texto or "")
        if getattr(self, "_proxy_sin_sesion", None) is not None:
            self._proxy_sin_sesion.setFilterFixedString(texto or "")

    def _actualizar_vacio(self) -> None:
        sesion = self.sesion
        vacio = True
        mensaje = ""
        if sesion is not None and sesion.modelo is not None:
            vacio = sesion.modelo.rowCount() == 0
        if vacio:
            if sesion is not None and sesion.modo == "red":
                mensaje = t("ui.network_unavailable")
            else:
                mensaje = t("ui.empty_folder")
        self.lbl_vacio.setText(mensaje)
        self.lbl_vacio.setVisible(bool(vacio))
        self.tabla.setVisible(not vacio or self.tabla.model() is None)

    def _modelo_reseteado(self, sesion: SesionUI) -> None:
        if self.sesion is sesion:
            self._actualizar_vacio()
            self._actualizar_cabecera_navegacion()

    # ==================================================================
    # Selección y entradas
    # ==================================================================
    def _entrada_de_indice(self, indice: QModelIndex) -> Entrada | None:
        sesion = self.sesion
        if sesion is None or sesion.modelo is None or not indice.isValid():
            return None
        if sesion.proxy is not None:
            fuente = sesion.proxy.mapToSource(indice)
            if fuente.isValid():
                return sesion.modelo.entrada_en(fuente)
        return sesion.modelo.entrada_en(indice)

    def _seleccion(self) -> list[Entrada]:
        sesion = self.sesion
        if sesion is None or sesion.proxy is None:
            return []
        seleccion = self.tabla.selectionModel()
        if seleccion is None:
            return []
        entradas: list[Entrada] = []
        for indice in seleccion.selectedRows(COL_NAME):
            entrada = self._entrada_de_indice(indice)
            if entrada is not None:
                entradas.append(entrada)
        return entradas

    def _refrescar_estados_activo(self) -> None:
        sesion = self.sesion
        if sesion is not None and sesion.modelo is not None:
            sesion.modelo.refrescar_estados()

    def _estado_motor_cambiado(self, estado: str) -> None:
        if not self.isVisible():
            return
        self._actualizar_estado_sync(estado)

    def _motor_de_sesion_cambiado(self, sesion: SesionUI, estado: str) -> None:
        """Solo la sesión activa puede tocar el indicador de estado."""
        if sesion is not self.sesion or not self.isVisible():
            return
        self._actualizar_estado_sync(estado)

    def _actualizar_estado_sync(self, estado: str | None = None) -> None:
        sesion = self.sesion
        if sesion is None:
            self.lbl_estado_sync.setText("●")
            return
        estado = estado or sesion.motor.estado.estado
        color, texto = color_estado(estado)
        self.lbl_estado_sync.setText(f"● {texto}")
        self.lbl_estado_sync.setStyleSheet(f"color:{color};")

    # ==================================================================
    # Abrir / editar
    # ==================================================================
    def _abrir_por_indice(self, indice: QModelIndex) -> None:
        entrada = self._entrada_de_indice(indice)
        if entrada is not None:
            self._abrir_entrada(entrada)

    def _abrir_entrada(self, entrada: Entrada) -> None:
        sesion = self.sesion
        if sesion is None:
            return
        if entrada.es_carpeta:
            if sesion.modo == "local" and entrada.ruta_local is not None:
                self._navegar_local(entrada.ruta_local)
            elif entrada.id_remoto:
                migas = [*sesion.migas, (entrada.id_remoto, entrada.nombre)]
                self._navegar_nube(
                    entrada.id_remoto, entrada.nombre, migas=migas, push=True
                )
            return
        if entrada.es_google_app:
            self._abrir_con_onlyoffice(entrada)
            return
        if entrada.es_documento_oficina:
            self._abrir_con_onlyoffice(entrada)
            return
        if self._necesita_descarga(entrada):
            self._con_descarga(entrada, self._abrir_ruta_directa)
            return
        ruta = self._ruta_de_entrada(entrada)
        if ruta is not None:
            self._abrir_ruta_directa(ruta)

    def _ruta_de_entrada(self, entrada: Entrada) -> Path | None:
        if entrada.ruta_local is not None and entrada.ruta_local.exists():
            return entrada.ruta_local
        sesion = self.sesion
        if sesion is not None and entrada.rel_espejo:
            ruta = sesion.config.sync_folder / entrada.rel_espejo
            if ruta.exists():
                return ruta
        return None

    def _necesita_descarga(self, entrada: Entrada) -> bool:
        return (
            self.sesion is not None
            and self.sesion.modo == "nube"
            and entrada.estado == "solo_nube"
            and entrada.rel_espejo is not None
        )

    def _con_descarga(self, entrada: Entrada, continuar) -> None:
        sesion = self.sesion
        if sesion is None or entrada.rel_espejo is None:
            return
        self._poner_estado("ui.downloading", nombre=entrada.nombre)

        def trabajo():
            return sesion.motor.descargar_archivo(entrada.rel_espejo)

        def exito(ok) -> None:
            if not ok:
                self.statusBar().showMessage(
                    t("ui.could_not_download", nombre=entrada.nombre)
                )
                return
            ruta = self._ruta_de_entrada(entrada)
            if ruta is not None:
                self._poner_estado("ui.downloaded", nombre=entrada.nombre)
                continuar(ruta)
            if sesion.modelo is not None:
                sesion.modelo.refrescar_estados()

        en_segundo_plano(trabajo, exito, lambda m: self._error_apertura(m))

    def _abrir_ruta_directa(self, ruta: Path) -> None:
        ok = QDesktopServices.openUrl(QUrl.fromLocalFile(str(ruta)))
        if not ok:
            self.statusBar().showMessage(t("ui.could_not_open", nombre=ruta.name))
        else:
            self.statusBar().showMessage(t("ui.opened", nombre=ruta.name))

    def _abrir_con_onlyoffice(
        self, entrada: Entrada, suite_id: str | None = None
    ) -> None:
        sesion = self.sesion
        if sesion is None:
            return
        # Documento nativo de Google: exportar a caché temporal y abrir.
        if entrada.es_google_app and entrada.id_remoto:
            self._exportar_nativo_y_abrir(entrada)
            return
        if self._necesita_descarga(entrada):
            self._con_descarga(
                entrada,
                lambda ruta: self._lanzar_onlyoffice_ruta(
                    Path(ruta), entrada, suite_id
                ),
            )
            return
        ruta = self._ruta_de_entrada(entrada)
        if ruta is None:
            self.statusBar().showMessage(
                t("ui.not_available", nombre=entrada.nombre)
            )
            self._mostrar_problema_onlyoffice(
                sesion.config.sync_folder / (entrada.rel_espejo or entrada.nombre),
                onlyoffice.Diagnostico(
                    ruta=sesion.config.sync_folder / (entrada.rel_espejo or entrada.nombre),
                    ok=False,
                    motivo=t("ui.problem_no_download"),
                ),
                entrada,
            )
            return
        self._lanzar_onlyoffice_ruta(ruta, entrada, suite_id)

    def _exportar_nativo_y_abrir(self, entrada: Entrada) -> None:
        sesion = self.sesion
        if sesion is None or entrada.id_remoto is None:
            return
        formato = EXPORT_FORMATS.get(entrada.mime or "")
        if formato is None:
            self._mostrar_problema_onlyoffice(
                sesion.config.cache_dir / f"{entrada.nombre}",
                onlyoffice.Diagnostico(
                    ruta=sesion.config.cache_dir / f"{entrada.nombre}",
                    ok=False,
                    motivo=t("ui.problem_no_export"),
                    mime=entrada.mime or "",
                ),
                entrada,
            )
            return
        extension = formato[1]
        destino_dir = sesion.config.cache_dir / "onlyoffice" / sesion.perfil.id
        destino = destino_dir / f"{entrada.nombre}{extension}"
        self._poner_estado("ui.exporting", nombre=entrada.nombre)

        def trabajo():
            from ..utils import escritura_atomica

            destino_dir.mkdir(parents=True, exist_ok=True)
            escritura_atomica(
                destino,
                lambda fh: sesion.cliente.exportar(
                    entrada.id_remoto or "", entrada.mime or "", fh
                ),
            )
            return destino

        def exito(ruta) -> None:
            ruta = Path(ruta)
            self._poner_estado("ui.exported", nombre=ruta.name)
            self._lanzar_onlyoffice_ruta(ruta, entrada)

        en_segundo_plano(trabajo, exito, lambda m: self._error_apertura(m))

    def _lanzar_onlyoffice_ruta(
        self,
        ruta: Path,
        entrada: Entrada | None = None,
        suite_id: str | None = None,
    ) -> None:
        """Valida el archivo y lo abre con la suite ofimática detectada."""
        if self.config is None:
            return
        diagnostico = onlyoffice.validar_archivo(ruta)
        if not diagnostico.ok:
            self._mostrar_problema_onlyoffice(ruta, diagnostico, entrada)
            return
        resultado = ofimatica.abrir_documento(
            ruta, self.config, suite_id=suite_id, validar=False
        )
        if resultado.ok:
            self.statusBar().showMessage(
                t("ui.opening_with", nombre=ruta.name, metodo=resultado.metodo)
            )
            return
        self.statusBar().showMessage(
            t("ui.could_not_open_err", nombre=ruta.name, error=resultado.error)
        )
        if resultado.metodo == "ninguno":
            self._mostrar_error_sin_suites(ruta, resultado.error or "")
            return
        self._mostrar_problema_onlyoffice(
            ruta, diagnostico, entrada, error=resultado.error
        )

    def _mostrar_error_sin_suites(self, ruta: Path, detalle: str) -> None:
        """Ninguna de las 4 suites ofimáticas está instalada."""
        mensaje = detalle or t("ui.no_suite_detail")
        log.warning("No hay suite ofimática instalada para %s: %s", ruta, mensaje)
        if not self.isVisible():
            return
        QMessageBox.warning(
            self,
            t("ui.no_suite_title"),
            t("ui.no_suite_body", nombre=ruta.name, detalle=mensaje),
        )

    def _puede_reintentar(self, entrada: Entrada | None) -> bool:
        sesion = self.sesion
        if sesion is None or entrada is None:
            return False
        if entrada.es_google_app and entrada.id_remoto:
            return True
        return bool(sesion.modo == "nube" and entrada.rel_espejo)

    def _crear_dialogo_problema_onlyoffice(
        self,
        ruta: Path,
        diagnostico: onlyoffice.Diagnostico,
        entrada: Entrada | None = None,
        error: str | None = None,
    ) -> QMessageBox:
        """Construye el diálogo con motivo real y alternativas de apertura."""
        dialogo = QMessageBox(self)
        dialogo.setIcon(QMessageBox.Icon.Warning)
        dialogo.setWindowTitle(t("ui.problem_onlyoffice_title"))
        dialogo.setText(t("ui.problem_onlyoffice_text", nombre=ruta.name))
        detalles = [diagnostico.mensaje]
        if error:
            detalles.append(t("ui.problem_onlyoffice_detail", error=error))
        detalles.append(
            t(
                "ui.problem_onlyoffice_hint",
                destino=diagnostico.destino_conversion or ".docx",
            )
        )
        dialogo.setInformativeText("\n\n".join(detalles))

        opciones = onlyoffice.opciones_para(
            diagnostico, puede_reintentar=self._puede_reintentar(entrada)
        )
        botones: dict[object, str] = {}
        if "reintentar" in opciones:
            boton = dialogo.addButton(
                t("ui.btn_retry"), QMessageBox.ButtonRole.ActionRole
            )
            botones[boton] = "reintentar"
        if "convertir" in opciones:
            destino = diagnostico.destino_conversion or ".docx"
            boton = dialogo.addButton(
                t("ui.btn_convert", formato=destino.lstrip(".").upper()),
                QMessageBox.ButtonRole.ActionRole,
            )
            botones[boton] = "convertir"
        if "sistema" in opciones:
            boton = dialogo.addButton(
                t("ui.btn_system"), QMessageBox.ButtonRole.ActionRole
            )
            botones[boton] = "sistema"
        cerrar = dialogo.addButton(t("comun.cancelar"), QMessageBox.ButtonRole.RejectRole)
        botones[cerrar] = "cancelar"
        dialogo.setProperty("opciones", list(opciones))
        dialogo.setProperty("botones_accion", list(botones.values()))
        return dialogo

    def _mostrar_problema_onlyoffice(
        self,
        ruta: Path,
        diagnostico: onlyoffice.Diagnostico,
        entrada: Entrada | None = None,
        error: str | None = None,
    ) -> None:
        """Muestra el problema: con ventana visible abre diálogo con opciones;
        sin ventana (pruebas/headless) solo registra el motivo."""
        self.statusBar().showMessage(f"{ruta.name}: {diagnostico.motivo}")
        log.warning(
            "ONLYOFFICE no abre %s: %s%s",
            ruta,
            diagnostico.motivo,
            f" ({error})" if error else "",
        )
        if not self.isVisible():
            return
        dialogo = self._crear_dialogo_problema_onlyoffice(ruta, diagnostico, entrada, error)
        dialogo.exec()
        clicked = dialogo.clickedButton()
        if clicked is None:
            return
        texto = clicked.text()
        if texto.startswith(t("ui.btn_retry").split(" ")[0]):
            self._reintentar_origen(entrada)
        elif texto.startswith(t("ui.btn_convert").split(" ")[0]):
            self._convertir_y_abrir(ruta, diagnostico, entrada)
        elif texto.startswith(t("ui.btn_system").split(" ")[0]):
            self._abrir_ruta_directa(ruta)

    def _reintentar_origen(self, entrada: Entrada | None) -> None:
        """Re-exporta (Google) o re-descarga (nube) el archivo y reintenta."""
        sesion = self.sesion
        if entrada is None or sesion is None:
            return
        if entrada.es_google_app and entrada.id_remoto:
            self._exportar_nativo_y_abrir(entrada)
            return
        if sesion.modo != "nube" or not entrada.rel_espejo:
            return
        rel = entrada.rel_espejo
        ruta = sesion.config.sync_folder / rel
        self._poner_estado("ui.downloading", nombre=entrada.nombre)
        if ruta.exists():
            ruta.unlink(missing_ok=True)
        if sesion.modelo is not None:
            sesion.modelo.refrescar_estados()

        def trabajo():
            return sesion.motor.descargar_archivo(rel)

        def exito(ok) -> None:
            if not ok:
                self.statusBar().showMessage(
                    t("ui.could_not_download", nombre=entrada.nombre)
                )
                return
            self._poner_estado("ui.downloaded", nombre=entrada.nombre)
            if sesion.modelo is not None:
                sesion.modelo.refrescar_estados()
            self._lanzar_onlyoffice_ruta(ruta, entrada)

        en_segundo_plano(trabajo, exito, lambda m: self._error_apertura(m))

    def _convertir_y_abrir(
        self,
        ruta: Path,
        diagnostico: onlyoffice.Diagnostico,
        entrada: Entrada | None = None,
    ) -> None:
        """Convierte una copia a DOCX/XLSX/PPTX y la abre con ONLYOFFICE."""
        formato = diagnostico.destino_conversion
        self._poner_estado("ui.converting", nombre=ruta.name)

        def trabajo():
            return onlyoffice.convertir_copia(ruta, formato=formato)

        def exito(resultado) -> None:
            if not resultado.ok or resultado.ruta is None:
                self._error_apertura(resultado.error or t("ui.convert_failed"))
                return
            self._poner_estado(
                "ui.converted",
                metodo=resultado.metodo,
                nombre=Path(resultado.ruta).name,
            )
            self._lanzar_onlyoffice_ruta(Path(resultado.ruta), entrada)

        en_segundo_plano(trabajo, exito, lambda m: self._error_apertura(m))

    def _error_apertura(self, mensaje: str) -> None:
        self.statusBar().showMessage(t("ui.error_generic", mensaje=mensaje))
        if self.isVisible():
            QMessageBox.warning(self, "Gonduo", mensaje)

    # ==================================================================
    # Acciones de nube / archivos
    # ==================================================================
    def _ver_online(self, entrada: Entrada) -> None:
        sesion = self.sesion
        if sesion is None or not entrada.id_remoto:
            return
        if entrada.web_url:
            QDesktopServices.openUrl(QUrl(entrada.web_url))
            return

        def trabajo():
            return sesion.cliente.enlaces(entrada.id_remoto or "")["web"]

        def exito(url: str) -> None:
            QDesktopServices.openUrl(QUrl(url))

        en_segundo_plano(trabajo, exito, lambda m: self._error_apertura(m))

    def _alternar_fijado(self, entrada: Entrada) -> None:
        sesion = self.sesion
        if sesion is None or entrada.rel_espejo is None or sesion.modo != "nube":
            return
        if entrada.estado == "fijado":
            reg = sesion.db.obtener_por_ruta(entrada.rel_espejo)
            if reg is not None:
                sesion.db.actualizar_flags(reg.file_id, fijado=False)
            if sesion.modelo is not None:
                sesion.modelo.refrescar_estados()
            return
        self._fijar(entrada)

    def _fijar(self, entrada: Entrada) -> None:
        sesion = self.sesion
        if sesion is None or entrada.rel_espejo is None:
            return
        self._poner_estado("ui.keep_device", nombre=entrada.nombre)

        def trabajo():
            return sesion.motor.fijar_local(entrada.rel_espejo or "")

        def exito(ok) -> None:
            self._poner_estado(
                "ui.keep_device_ok" if ok else "ui.keep_device_fail",
                nombre=entrada.nombre,
            )
            if sesion.modelo is not None:
                sesion.modelo.refrescar_estados()

        en_segundo_plano(trabajo, exito, lambda m: self._error_apertura(m))

    def _liberar(self, entrada: Entrada) -> None:
        sesion = self.sesion
        if sesion is None or entrada.rel_espejo is None:
            return
        if self.isVisible():
            respuesta = QMessageBox.question(
                self,
                t("ui.free_space_title"),
                t("ui.free_space_confirm", nombre=entrada.nombre),
            )
            if respuesta != QMessageBox.StandardButton.Yes:
                return
        self._poner_estado("ui.freeing", nombre=entrada.nombre)

        def trabajo():
            return sesion.motor.liberar_espacio(entrada.rel_espejo or "")

        def exito(ok) -> None:
            self._poner_estado(
                "ui.freed_ok" if ok else "ui.freed_fail",
                nombre=entrada.nombre,
            )
            if sesion.modelo is not None:
                sesion.modelo.refrescar_estados()

        en_segundo_plano(trabajo, exito, lambda m: self._error_apertura(m))

    def _nueva_carpeta(self) -> None:
        sesion = self.sesion
        if sesion is None:
            return
        nombre = pedir_texto(
            self, t("ui.new_folder"), t("ui.folder_name"), t("ui.new_folder")
        )
        if not nombre:
            return
        if sesion.modo == "local" and sesion.ruta_local is not None:
            try:
                (sesion.ruta_local / nombre).mkdir(exist_ok=False)
            except OSError as exc:
                QMessageBox.warning(self, t("ui.new_folder"), str(exc))
                return
            self._refrescar_vista()
            return
        if sesion.modo != "nube" or not sesion.carpeta_id:
            return

        def trabajo():
            return sesion.cliente.crear_carpeta(nombre, sesion.carpeta_id or "")

        def exito(_fid) -> None:
            self.statusBar().showMessage(t("ui.folder_created", nombre=nombre))
            self._refrescar_vista()

        en_segundo_plano(trabajo, exito, lambda m: self._error_apertura(m))

    def _renombrar_seleccion(self) -> None:
        seleccion = self._seleccion()
        if seleccion:
            self._renombrar(seleccion[0])
        elif self.isVisible():
            self._nueva_carpeta()

    def _renombrar(self, entrada: Entrada) -> None:
        sesion = self.sesion
        if sesion is None:
            return
        nuevo = pedir_texto(self, t("ui.rename"), t("ui.new_name"), entrada.nombre)
        if not nuevo or nuevo == entrada.nombre:
            return
        if sesion.modo == "local" and entrada.ruta_local is not None:
            destino = entrada.ruta_local.with_name(nuevo)
            if destino.exists():
                QMessageBox.warning(
                    self, t("ui.rename"), t("ui.exists", nombre=nuevo)
                )
                return
            try:
                entrada.ruta_local.rename(destino)
            except OSError as exc:
                QMessageBox.warning(self, t("ui.rename"), str(exc))
                return
            self._refrescar_vista()
            return
        if sesion.modo != "nube" or not entrada.id_remoto:
            return

        def trabajo():
            return sesion.cliente.renombrar(entrada.id_remoto or "", nuevo)

        def exito(_archivo) -> None:
            self.statusBar().showMessage(t("ui.renamed_to", nombre=nuevo))
            self._refrescar_vista()

        en_segundo_plano(trabajo, exito, lambda m: self._error_apertura(m))

    def _enviar_papelera(self) -> None:
        seleccion = self._seleccion()
        if not seleccion:
            return
        sesion = self.sesion
        if sesion is None:
            return
        if self.isVisible():
            nombres = ", ".join(e.nombre for e in seleccion[:3])
            extra = f" (+{len(seleccion) - 3})" if len(seleccion) > 3 else ""
            respuesta = QMessageBox.question(
                self,
                t("ui.trash"),
                t("ui.trash_confirm", n=len(seleccion), lista=f"{nombres}{extra}"),
            )
            if respuesta != QMessageBox.StandardButton.Yes:
                return
        if sesion.modo == "local":
            for entrada in seleccion:
                if entrada.ruta_local is not None:
                    QFile.moveToTrash(str(entrada.ruta_local))
            self._refrescar_vista()
            return
        if sesion.modo != "nube":
            return

        def trabajo():
            for entrada in seleccion:
                if entrada.id_remoto:
                    sesion.cliente.borrar(
                        entrada.id_remoto, a_papelera=sesion.config.trash_on_delete
                    )
            return len(seleccion)

        def exito(total) -> None:
            self.statusBar().showMessage(t("ui.moved_trash", n=total))
            self._refrescar_vista()

        en_segundo_plano(trabajo, exito, lambda m: self._error_apertura(m))

    def _propiedades(self, entrada: Entrada) -> None:
        sesion = self.sesion
        lineas = [
            t("ui.props_name", valor=entrada.nombre),
            t("ui.props_type", valor=entrada.tipo),
            t(
                "ui.props_size",
                valor=tamano_legible(entrada.size) if entrada.size else "—",
            ),
            t(
                "ui.props_modified",
                valor=(
                    entrada.modificado.strftime("%d/%m/%Y %H:%M")
                    if entrada.modificado
                    else "—"
                ),
            ),
            t("ui.props_status", valor=entrada.estado or "local"),
        ]
        if entrada.id_remoto:
            lineas.append(t("ui.props_cloud_id", valor=entrada.id_remoto))
        if sesion is not None and entrada.rel_espejo:
            lineas.append(
                t(
                    "ui.props_mirror",
                    valor=sesion.config.sync_folder / entrada.rel_espejo,
                )
            )
        if entrada.ruta_local is not None:
            lineas.append(t("ui.props_local", valor=entrada.ruta_local))
        QMessageBox.information(
            self, f"{t('ui.properties')} — {entrada.nombre}", "\n".join(lineas)
        )

    # ==================================================================
    # Menú contextual
    # ==================================================================
    def _construir_contexto(self, entrada: Entrada | None) -> ContextoMenu:
        sesion = self.sesion
        en_nube = sesion is not None and sesion.modo == "nube"
        seleccion = self._seleccion()
        if entrada is None and seleccion:
            entrada = seleccion[0]
        hay = entrada is not None
        es_local = entrada is not None and entrada.ruta_local is not None
        es_solo_nube = bool(entrada is not None and entrada.estado == "solo_nube")
        es_fijado = bool(entrada is not None and entrada.estado == "fijado")
        puede_liberar = bool(
            en_nube
            and entrada is not None
            and not entrada.es_carpeta
            and not es_solo_nube
            and not es_fijado
        )
        suites = self._suites_disponibles()
        ctx = ContextoMenu(
            hay_seleccion=hay,
            es_carpeta=bool(entrada.es_carpeta) if entrada else False,
            es_documento_oficina=bool(
                onlyoffice.es_soportado(entrada.nombre)
            )
            if entrada
            else False,
            es_google_app=bool(entrada.es_google_app) if entrada else False,
            en_nube=en_nube,
            es_local=es_local,
            es_solo_nube=es_solo_nube,
            es_fijado=es_fijado,
            puede_liberar=puede_liberar,
            vista=self._vista_modo,
            nombre=entrada.nombre if entrada else "",
            icono_proveedor=icono_proveedor(sesion.perfil.proveedor)
            if sesion is not None
            else None,
            suites=[(suite.id, suite.nombre) for suite in suites],
            etiqueta_apertura=(
                t("menu.open_with", suite=suites[0].nombre)
                if suites
                else t("menu.open_with", suite="ONLYOFFICE")
            ),
            puede_copiar=hay,
            hay_portapapeles=self._portapapeles is not None,
            cuentas_destino=[
                (p.id, p.titulo)
                for p in self.gestor_perfiles.listar()
                if self.sesion is None or p.id != self.sesion.perfil.id
            ],
        )
        acciones = ctx.acciones
        acciones["vista_detalles"] = lambda: self._aplicar_vista("detalles")
        acciones["vista_iconos_grandes"] = lambda: self._aplicar_vista("grandes")
        acciones["vista_iconos_medianos"] = lambda: self._aplicar_vista("medianos")
        acciones["vista_iconos_pequenos"] = lambda: self._aplicar_vista("pequenos")
        acciones["orden_nombre"] = lambda: self._ordenar(COL_NAME)
        acciones["orden_fecha"] = lambda: self._ordenar(COL_DATE)
        acciones["orden_tipo"] = lambda: self._ordenar(COL_TYPE)
        acciones["orden_tamano"] = lambda: self._ordenar(COL_SIZE)
        acciones["orden_asc"] = lambda: self._reordenar(Qt.SortOrder.AscendingOrder)
        acciones["orden_desc"] = lambda: self._reordenar(Qt.SortOrder.DescendingOrder)
        acciones["refrescar"] = self._refrescar_vista
        acciones["ajustes"] = self._abrir_ajustes
        acciones["nueva_carpeta"] = self._nueva_carpeta
        if entrada is not None:
            acciones["abrir"] = lambda: self._abrir_entrada(entrada)
            acciones["onlyoffice"] = lambda: self._abrir_con_onlyoffice(entrada)
            for suite_id, _nombre in ctx.suites:
                acciones[f"suite:{suite_id}"] = (
                    lambda _=False, sid=suite_id: self._abrir_con_onlyoffice(entrada, sid)
                )
            acciones["ver_online"] = lambda: self._ver_online(entrada)
            acciones["fijar"] = lambda: self._fijar(entrada)
            acciones["alternar_fijado"] = lambda: self._alternar_fijado(entrada)
            acciones["liberar"] = lambda: self._liberar(entrada)
            acciones["renombrar"] = lambda: self._renombrar(entrada)
            acciones["papelera"] = self._enviar_papelera
            acciones["propiedades"] = lambda: self._propiedades(entrada)
        # Copiar / Mover / Pegar (se añaden siempre que haya selección).
        acciones["copiar_a_local"] = lambda: self._copiar_a_local(False)
        acciones["mover_a_local"] = lambda: self._copiar_a_local(True)
        acciones["pegar"] = self._pegar
        for perfil_id, _titulo in ctx.cuentas_destino:
            # Ojo: QAction.triggered emite ``checked`` (bool) como primer
            # argumento; sin el ``_=False`` inicial ese bool caería en
            # ``pid`` y se intentaría copiar al perfil «False».
            acciones[f"copiar_a:{perfil_id}"] = (
                lambda _=False, pid=perfil_id: self._copiar_a_cuenta(pid, mover=False)
            )
            acciones[f"mover_a:{perfil_id}"] = (
                lambda _=False, pid=perfil_id: self._copiar_a_cuenta(pid, mover=True)
            )
        return ctx

    def _menu_contexto(self, posicion) -> None:
        indice = self.tabla.indexAt(posicion)
        entrada = self._entrada_de_indice(indice)
        if entrada is not None:
            seleccion = self.tabla.selectionModel().selectedRows(COL_NAME)
            filas = {i.row() for i in seleccion}
            if indice.row() not in filas:
                self.tabla.selectRow(indice.row())
        ctx = self._construir_contexto(entrada)
        menu = construir_menu_contexto(self, ctx)
        menu.exec(self.tabla.viewport().mapToGlobal(posicion))

    # ==================================================================
    # Copiar / Mover / Pegar (PC ↔ nube y nube ↔ nube)
    # ==================================================================
    def _capturar_seleccion(self, modo: str) -> dict | None:
        """Congela la selección actual en el portapapeles interno."""
        sesion = self.sesion
        if sesion is None:
            return None
        seleccion = self._seleccion()
        if not seleccion:
            return None
        if sesion.modo == "local":
            rutas = [e.ruta_local for e in seleccion if e.ruta_local is not None]
            if not rutas:
                return None
            return {"modo": modo, "origen": "local", "rutas": rutas}
        items = [
            (e.id_remoto, e.nombre, e.es_carpeta, e.mime, e.size)
            for e in seleccion
            if e.id_remoto
        ]
        if not items:
            return None
        return {
            "modo": modo,
            "origen": "nube",
            "perfil_id": sesion.perfil.id,
            "items": items,
        }

    def _copiar_a_local(self, mover: bool) -> None:
        # Se captura SIEMPRE la selección actual: el portapapeles interno solo
        # se usa para «Pegar». Reutilizarlo aquí copiaba una selección vieja.
        portapapeles = self._capturar_seleccion("mover" if mover else "copiar")
        if not portapapeles:
            self.statusBar().showMessage(t("ui.copy_nothing"))
            return
        self._portapapeles = portapapeles
        if mover and not self._confirmar_mover(
            len(self._fuentes(portapapeles)), t("menu.move_local").rstrip("…").strip()
        ):
            return
        elegida = QFileDialog.getExistingDirectory(
            self, t("ui.folder_dialog_title"), str(Path.home())
        )
        if not elegida:
            return
        self._ejecutar_copia(portapapeles, destino_local=Path(elegida))

    def _copiar_a_cuenta(self, perfil_id: str, *, mover: bool) -> None:
        portapapeles = self._capturar_seleccion("mover" if mover else "copiar")
        if not portapapeles:
            self.statusBar().showMessage(t("ui.copy_nothing"))
            return
        self._portapapeles = portapapeles
        perfil = self.gestor_perfiles.obtener(perfil_id)
        nombre_destino = perfil.titulo if perfil is not None else perfil_id
        if mover and not self._confirmar_mover(
            len(self._fuentes(portapapeles)), nombre_destino
        ):
            return
        self._ejecutar_copia(portapapeles, destino_nube=(perfil_id, None))

    def _pegar(self) -> None:
        portapapeles = self._portapapeles
        if not portapapeles:
            self.statusBar().showMessage(t("ui.paste_nothing"))
            return
        sesion = self.sesion
        if sesion is None:
            return
        if sesion.modo == "local" and sesion.ruta_local is not None:
            self._ejecutar_copia(portapapeles, destino_local=sesion.ruta_local)
        elif sesion.modo == "nube" and sesion.carpeta_id:
            self._ejecutar_copia(
                portapapeles, destino_nube=(sesion.perfil.id, sesion.carpeta_id)
            )

    @staticmethod
    def _fuentes(portapapeles: dict) -> list:
        if portapapeles["origen"] == "local":
            return portapapeles["rutas"]
        return portapapeles["items"]

    def _confirmar_mover(self, n: int, destino: str = "") -> bool:
        if not self.isVisible():
            return True
        destino = destino or t("menu.move_to").rstrip("…").strip()
        respuesta = QMessageBox.question(
            self,
            t("menu.move_to").rstrip("…").strip(),
            t("ui.move_confirm", n=n, destino=destino)
            + "\n\n"
            + t("ui.move_confirm_detail"),
        )
        return respuesta == QMessageBox.StandardButton.Yes

    def _cliente_de_perfil(self, perfil_id: str):
        """Cliente del perfil (de la sesión si ya existe, si no lo crea)."""
        sesion = self.sesiones.get(perfil_id)
        if sesion is not None:
            return sesion.perfil, sesion.cliente
        perfil = self.gestor_perfiles.obtener(perfil_id)
        if perfil is None:
            raise RuntimeError(
                t("ui.profile_missing", perfil=str(perfil_id))
            )
        config = self.gestor_perfiles.config_de(perfil)
        cliente = crear_cliente(perfil, config)
        if cliente is None:
            raise RuntimeError(t("ui.no_credentials"))
        return perfil, cliente

    def _raiz_destino(self, cliente) -> str:
        return cliente.raiz_id()

    def _nombre_destino(
        self,
        destino_local: Path | None,
        destino_nube: tuple[str, str | None] | None,
    ) -> str:
        """Texto legible del destino (ruta local o título de la cuenta)."""
        if destino_local is not None:
            return str(destino_local)
        if destino_nube is not None:
            perfil = self.gestor_perfiles.obtener(destino_nube[0])
            if perfil is not None:
                return perfil.titulo
            return destino_nube[0]
        return ""

    def _ejecutar_copia(
        self,
        portapapeles: dict,
        *,
        destino_local: Path | None = None,
        destino_nube: tuple[str, str | None] | None = None,
    ) -> None:
        """Lanza la copia en un hilo, con diálogo de progreso cancelable."""
        origen = portapapeles["origen"]
        modo = portapapeles["modo"]
        sesion = self.sesion
        cache_dir = sesion.config.cache_dir if sesion is not None else None
        patrones = tuple(sesion.config.ignore_patterns) if sesion is not None else ()
        a_papelera = bool(sesion.config.trash_on_delete) if sesion is not None else True
        destino_texto = self._nombre_destino(destino_local, destino_nube)
        descripcion = t(
            "ui.move_started" if modo == "mover" else "ui.copy_started",
            destino=destino_texto,
        )
        dialogo = DialogoProgreso(
            self,
            t("menu.move_to" if modo == "mover" else "menu.copy_to")
            .rstrip("…")
            .strip(),
            descripcion,
        )
        centrar(dialogo)
        dialogo.show()
        dialogo.raise_()
        dialogo.activateWindow()
        log.info(
            "%s: %s elemento(s) desde %s hacia %s",
            "Mover" if modo == "mover" else "Copiar",
            len(self._fuentes(portapapeles)),
            "equipo" if origen == "local" else portapapeles["perfil_id"],
            destino_texto,
        )

        def cancelado() -> bool:
            return dialogo.cancelado.is_set()

        def trabajo():
            creados = 0
            try:
                if destino_local is not None:
                    destino = Path(destino_local)
                    if origen == "local":
                        for ruta in portapapeles["rutas"]:
                            copias_mod.copiar_local_a_local(
                                Path(ruta), destino, cancelado=cancelado
                            )
                            creados += 1
                    else:
                        _perfil, cliente = self._cliente_de_perfil(portapapeles["perfil_id"])
                        for fid, _nombre, _carpeta, _mime, _size in portapapeles["items"]:
                            copias_mod.copiar_nube_a_local(
                                cliente, fid, destino, cancelado=cancelado, patrones=patrones
                            )
                            creados += 1
                elif destino_nube is not None:
                    perfil_id, parent_id = destino_nube
                    _perfil, cliente = self._cliente_de_perfil(perfil_id)
                    if parent_id is None:
                        parent_id = self._raiz_destino(cliente)
                    if origen == "local":
                        for ruta in portapapeles["rutas"]:
                            copias_mod.copiar_local_a_nube(
                                cliente,
                                Path(ruta),
                                parent_id,
                                cancelado=cancelado,
                                patrones=patrones,
                            )
                            creados += 1
                    else:
                        _origen_perfil, origen_cliente = self._cliente_de_perfil(
                            portapapeles["perfil_id"]
                        )
                        for fid, _nombre, _carpeta, _mime, _size in portapapeles["items"]:
                            copias_mod.copiar_nube_a_nube(
                                origen_cliente,
                                fid,
                                cliente,
                                parent_id,
                                staging_base=cache_dir,
                                cancelado=cancelado,
                                patrones=patrones,
                            )
                            creados += 1
                # Mover = copiar + borrar del origen (solo si no se canceló).
                if modo == "mover":
                    self._borrar_fuentes(portapapeles, a_papelera=a_papelera)
            except copias_mod.CopiaCancelada as exc:
                raise RuntimeError("cancelada por el usuario") from exc
            return creados

        def exito(_creados) -> None:
            dialogo.accept()
            if modo == "mover":
                self._portapapeles = None
            log.info(
                "%s completado: %s elemento(s) en %s",
                "Movimiento" if modo == "mover" else "Copia",
                _creados if isinstance(_creados, int) else len(self._fuentes(portapapeles)),
                destino_texto,
            )
            self.statusBar().showMessage(
                t(
                    "ui.move_done" if modo == "mover" else "ui.copy_done",
                    destino=destino_texto,
                )
            )
            # Refrescar la vista activa y, si el destino es otra cuenta abierta,
            # su listado para que el cambio se vea de inmediato.
            self._refrescar_vista()
            if destino_nube is not None:
                aparte = self.sesiones.get(destino_nube[0])
                if aparte is not None and aparte is not self.sesion:
                    aparte.cargado = False

        def fallo(mensaje: str) -> None:
            dialogo.accept()
            if "cancelada" in str(mensaje).lower():
                self.statusBar().showMessage(t("ui.copy_canceled"))
                log.info("Copia cancelada por el usuario")
            else:
                log.warning("No se pudo copiar a %s: %s", destino_texto, mensaje)
                self.statusBar().showMessage(t("ui.copy_failed", motivo=mensaje))
                if self.isVisible():
                    QMessageBox.warning(
                        self,
                        t("menu.copy_to").rstrip("…").strip(),
                        t("ui.copy_failed", motivo=mensaje),
                    )

        en_segundo_plano(trabajo, exito, fallo)

    def _borrar_fuentes(self, portapapeles: dict, *, a_papelera: bool = True) -> None:
        """Elimina el origen tras un movimiento (nube o local)."""
        if portapapeles["origen"] == "nube":
            _perfil, cliente = self._cliente_de_perfil(portapapeles["perfil_id"])
            for fid, *_resto in portapapeles["items"]:
                with contextlib.suppress(Exception):
                    cliente.borrar(fid, a_papelera=a_papelera)
        else:
            for ruta in portapapeles["rutas"]:
                ruta = Path(ruta)
                with contextlib.suppress(OSError):
                    if ruta.is_dir() and not ruta.is_symlink():
                        import shutil

                        shutil.rmtree(ruta)
                    else:
                        ruta.unlink(missing_ok=True)

    def _aplicar_vista(self, modo: str) -> None:
        self._vista_modo = modo
        self.ajustes.vista_iconos = modo
        if modo == "detalles":
            tamanio, alto = 20, 30
            for columna in (COL_STATUS, COL_DATE, COL_TYPE, COL_SIZE):
                self.tabla.setColumnHidden(columna, False)
        else:
            tamanio, alto = {"grandes": 56, "medianos": 36, "pequenos": 24}.get(
                modo, 24
            ), {"grandes": 72, "medianos": 52, "pequenos": 40}.get(modo, 40)
            for columna in (COL_STATUS, COL_DATE, COL_TYPE, COL_SIZE):
                self.tabla.setColumnHidden(columna, True)
        self.tabla.setIconSize(QSize(tamanio, tamanio))
        self.tabla.verticalHeader().setDefaultSectionSize(alto)

    def _ordenar(self, columna: int) -> None:
        self.tabla.sortByColumn(columna, Qt.SortOrder.AscendingOrder)

    def _reordenar(self, orden: Qt.SortOrder) -> None:
        cabecera = self.tabla.horizontalHeader()
        columna = cabecera.sortIndicatorSection()
        if columna < 0:
            columna = COL_NAME
        self.tabla.sortByColumn(columna, orden)

    def _abrir_ajustes(self) -> None:
        if self.config is None:
            return
        dialogo = DialogoAjustes(
            self.config,
            self,
            gestor=self.gestor_perfiles,
            al_eliminar_cuenta=lambda pid, borrar: self.eliminar_cuenta(
                pid, borrar_espejo=borrar
            ),
            al_restablecer=lambda **kw: self._restablecer_gonduo(**kw),
        )
        centrar(dialogo)
        dialogo.exec()

    # ==================================================================
    # Actividad (dock oculto por defecto)
    # ==================================================================
    def _alternar_actividad(self) -> None:
        if self.dock_actividad is None:
            return
        self.dock_actividad.setVisible(not self.dock_actividad.isVisible())

    def _actualizar_boton_actividad(self) -> None:
        activas = 0
        if self.gestor is not None:
            activas = len(self.gestor.activas())
        self.btn_actividad.setText(
            f"{t('ui.activity')} ({activas})" if activas else t("ui.activity")
        )

    # ==================================================================
    # Pines / Quick access
    # ==================================================================
    def _guardar_ajustes(self) -> None:
        try:
            self.ajustes.guardar(self._ruta_ajustes)
        except OSError:  # pragma: no cover - disco lleno/permisos
            log.debug("No se pudieron guardar los ajustes", exc_info=True)

    def _anclar_carpeta(self) -> None:
        ruta = QFileDialog.getExistingDirectory(
            self, "Pin a folder to Quick access", str(Path.home())
        )
        if not ruta:
            return
        texto = str(Path(ruta))
        if texto not in self.ajustes.pines:
            self.ajustes.pines.append(texto)
            self._guardar_ajustes()
            self.barra_lateral.establecer_pines([Path(p) for p in self.ajustes.pines])

    def _quitar_pin(self, ruta: Path) -> None:
        texto = str(Path(ruta))
        self.ajustes.pines = [p for p in self.ajustes.pines if p != texto]
        self._guardar_ajustes()
        self.barra_lateral.establecer_pines([Path(p) for p in self.ajustes.pines])

    # ==================================================================
    # Subida / descarga (drag & drop y cola)
    # ==================================================================
    def _soltar_locales(self, rutas_locales: list[Path]) -> None:
        sesion = self.sesion
        if sesion is None or sesion.modo != "nube" or not sesion.carpeta_id:
            self.statusBar().showMessage(t("ui.no_cloud_folder"))
            return
        self._subir_a_carpeta(rutas_locales, sesion.carpeta_id, sesion)

    def _subir_a_carpeta(
        self, rutas_locales: list[Path], parent_id: str, sesion: SesionUI
    ) -> None:
        """Sube archivos/carpetas a la nube (recursivo) con progreso y cancelar."""
        rutas = [Path(r) for r in rutas_locales]
        if not rutas:
            return
        dialogo = DialogoProgreso(
            self, t("ui.uploading_title"), t("ui.uploading", n=len(rutas))
        )
        centrar(dialogo)
        dialogo.show()
        dialogo.raise_()
        dialogo.activateWindow()

        def trabajo():
            patrones = tuple(sesion.config.ignore_patterns)
            creados = 0
            for ruta in rutas:
                creados += len(
                    copias_mod.copiar_local_a_nube(
                        sesion.cliente,
                        ruta,
                        parent_id,
                        cancelado=dialogo.cancelado.is_set,
                        patrones=patrones,
                    )
                )
            return creados

        def exito(creados) -> None:
            dialogo.accept()
            self.statusBar().showMessage(t("ui.uploaded", n=creados))
            self._actualizar_boton_actividad()
            self._refrescar_vista()

        def fallo(mensaje: str) -> None:
            dialogo.accept()
            if "cancelada" in str(mensaje).lower():
                self.statusBar().showMessage(t("ui.copy_canceled"))
            else:
                self._error_apertura(mensaje)

        en_segundo_plano(trabajo, exito, fallo)

    def _descargar_en_carpeta(self, destino: Path, elementos: list[dict]) -> None:
        sesion = self.sesion
        if sesion is None or sesion.gestor is None:
            return
        destino = Path(destino)
        for elemento in elementos:
            nombre = elemento.get("nombre") or "archivo"
            if elemento.get("carpeta"):
                objetivo = destino / nombre
                dialogo = DialogoProgreso(
                    self,
                    t("ui.download_folder"),
                    t("ui.copying_folder", nombre=nombre),
                )
                dialogo.show()

                def trabajo(el=elemento, obj=objetivo, dlg=dialogo):
                    return sesion.cliente.descargar_arbol(
                        el["id"], obj, cancelado=dlg.cancelado
                    )

                def exito(escritos, dlg=dialogo, obj=objetivo) -> None:
                    dlg.actualizar(
                        t("ui.copied_files", n=escritos, ruta=obj)
                    )
                    QTimer.singleShot(600, dlg.accept)

                en_segundo_plano(trabajo, exito, lambda m: self._error_apertura(m))
                continue
            extension = ""
            if elemento.get("google"):
                formato = EXPORT_FORMATS.get(elemento.get("mime", ""))
                if formato:
                    extension = formato[1]
            nombre_final = f"{nombre}{extension}" if extension else nombre
            sesion.gestor.bajar(
                elemento["id"],
                nombre_final,
                destino / nombre_final,
                total=elemento.get("size"),
                es_google=bool(elemento.get("google")),
                mime=elemento.get("mime"),
            )
        self._actualizar_boton_actividad()
        self.statusBar().showMessage(t("ui.download_to", ruta=destino))

    # ==================================================================
    # Cierre y bandeja del sistema
    # ==================================================================
    def _crear_bandeja(self, *, forzar: bool = False) -> None:
        """Crea el icono de bandeja (o ``None`` si el escritorio no la ofrece)."""
        if self.bandeja is not None:
            return
        if not forzar and not QSystemTrayIcon.isSystemTrayAvailable():
            self.bandeja = None
            return
        bandeja = QSystemTrayIcon(icono_gonduo(64), self)
        bandeja.setToolTip("Gonduo")
        bandeja.setContextMenu(self._construir_menu_bandeja())
        bandeja.activated.connect(self._bandeja_activada)
        bandeja.show()
        self.bandeja = bandeja

    def _construir_menu_bandeja(self) -> QMenu:
        menu = QMenu(self)
        mostrar = QAction(t("ui.tray_show"), menu)
        mostrar.triggered.connect(self._mostrar_desde_bandeja)
        menu.addAction(mostrar)
        menu.addSeparator()
        pausar = QAction(t("ui.tray_pause"), menu)
        pausar.triggered.connect(self._alternar_pausa_sync)
        menu.addAction(pausar)
        cuentas = menu.addMenu(t("ui.tray_switch"))
        for perfil in self.gestor_perfiles.listar():
            accion = QAction(icono_proveedor(perfil.proveedor), perfil.titulo, cuentas)
            accion.triggered.connect(
                lambda _=False, pid=perfil.id: self._cambiar_perfil(pid)
            )
            cuentas.addAction(accion)
        menu.addSeparator()
        salir = QAction(t("ui.tray_quit"), menu)
        salir.triggered.connect(self._salir_completo)
        menu.addAction(salir)
        return menu

    def _bandeja_activada(self, razon) -> None:
        if razon in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._mostrar_desde_bandeja()

    def _mostrar_desde_bandeja(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _alternar_pausa_sync(self) -> None:
        sesion = self.sesion
        if sesion is None:
            return
        try:
            if sesion.motor.estado.estado == "paused":
                sesion.motor.reanudar()
            else:
                sesion.motor.pausar()
        except Exception:  # noqa: BLE001
            log.debug("No se pudo alternar la pausa del motor", exc_info=True)

    def _detener_sesiones(self) -> None:
        for sesion in self.sesiones.values():
            try:
                sesion.motor_sesion.detener()
            except Exception:  # noqa: BLE001
                log.debug("Error deteniendo sesión %s", sesion.perfil.id, exc_info=True)
        self.sesiones.clear()

    def _salir_completo(self) -> None:
        """Cierra de verdad: detiene los motores y termina el proceso."""
        self._saliendo = True
        if self.bandeja is not None:
            self.bandeja.hide()
        self._detener_sesiones()
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, evento):  # noqa: N802
        if self.bandeja is not None and not self._saliendo:
            # Cerrar = marchar a la bandeja; el motor sigue sincronizando.
            evento.ignore()
            self.hide()
            if self.bandeja.supportsMessages():
                self.bandeja.showMessage(
                    t("ui.tray_running_title"),
                    t("ui.tray_running_body"),
                    QSystemTrayIcon.MessageIcon.Information,
                    2500,
                )
            self._poner_estado("ui.tray_running_bar")
            return
        self._detener_sesiones()
        super().closeEvent(evento)
