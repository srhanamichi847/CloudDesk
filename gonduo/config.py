"""Configuración de Gonduo, con perfiles aislados por proveedor.

Cada perfil tiene su propio ``config_dir`` (con ``config.json``, token y
credenciales), su base SQLite y su carpeta de sincronización. La
configuración de este módulo es la de *un* perfil; ``perfiles.py`` construye
una instancia por cuenta y ``AjustesGlobales`` guarda las preferencias de la
interfaz (pines, último perfil activo...).
"""

from __future__ import annotations

import json
import os
import socket
from dataclasses import dataclass, field
from pathlib import Path

from . import rutas

APP_NAME = "gonduo"

# TODO(modo-rapido): constantes para la conexión rápida (client_id público de
# OneDrive y/o credenciales de Google verificadas) cuando el proyecto publique
# una app registrada. El flujo actual es BYO (credentials.json / pegar
# client_id). Ver docs/autenticacion-y-apis.md §3 y docs/checklist-pruebas-reales.md.

# Permiso completo sobre Drive. Si en el futuro solo quieres sincronizar los
# archivos creados por esta app, cambia a ``drive.file``.
SCOPES: tuple[str, ...] = ("https://www.googleapis.com/auth/drive",)

# Patrones (estilo glob, comparados contra cada componente de la ruta relativa)
# que nunca se sincronizan. Incluye temporales propios, locks/autoguardados
# de suites ofimáticas (Word/Office, LibreOffice y ONLYOFFICE) y metadatos del
# sistema operativo.
DEFAULT_IGNORE = [
    ".gonduo-tmp-*",
    ".gonduo*",
    # Temporales de versiones anteriores: se ignoran para no sincronizarlos.
    ".cws-tmp-*",
    ".gdrive-tmp-*",
    ".gdrive-sync*",
    ".cloud-workspace*",
    ".onlyoffice*",
    "*.onlyoffice",
    ".~onlyoffice*",
    "~$*",
    "$~*",
    ".~lock.*",
    ".~*",
    "~.~*",
    "*.tmp",
    "*.temp",
    "*.part",
    "*.crdownload",
    "*.download",
    "*.swp",
    "*.swx",
    "*.swo",
    "*~",
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
    ".directory",
]


def default_config_dir() -> Path:
    """Directorio de configuración de la app según XDG/Flatpak."""
    return rutas.config_dir()


def carpeta_por_defecto(proveedor: str) -> Path:
    """Carpeta local de espejo por defecto para un proveedor."""
    nombre = {"google": "GoogleDrive", "onedrive": "OneDrive"}.get(proveedor, proveedor)
    # ``carpeta_espejo_raiz`` devuelve el home real del host también bajo Flatpak
    # (donde ``~/Gonduo`` está expuesto con ``--filesystem=~/Gonduo:create``) y,
    # en desarrollo local, cambia a ``~/GonduoSync`` para no usar el repo.
    return rutas.carpeta_espejo_raiz() / nombre


@dataclass
class Config:
    """Configuración efectiva de un perfil/proveedor."""

    # --- identidad del perfil ------------------------------------------
    proveedor: str = "google"              # "google" | "onedrive"
    perfil_id: str = "default"
    cuenta: str | None = None              # correo/UPN informativo
    etiqueta: str | None = None            # nombre visible en la interfaz

    # --- rutas ---------------------------------------------------------
    sync_folder: Path | None = None
    config_dir: Path = field(default_factory=default_config_dir)
    cache_dir: Path | None = None
    credentials_file: Path | None = None
    token_file: Path | None = None
    db_file: Path | None = None
    log_file: Path | None = None

    # --- autenticación -------------------------------------------------
    scopes: tuple[str, ...] = SCOPES

    # --- comportamiento ------------------------------------------------
    poll_interval: float = 15.0          # segundos entre consultas a la API de cambios
    debounce: float = 1.5                # segundos de espera antes de procesar un cambio local
    ignore_patterns: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORE))
    sync_google_docs: bool = True        # exportar Docs/Sheets/Slides a docx/xlsx/pptx
    trash_on_delete: bool = True         # mover a la papelera en vez de borrar definitivamente
    tray: bool = False                   # mostrar icono en la bandeja del sistema
    verbose: bool = False
    device_name: str = field(default_factory=socket.gethostname)
    # --- integración con suites ofimáticas -----------------------------
    onlyoffice_cmd: list[str] = field(default_factory=list)
    #: Suite preferida: ``auto`` (la primera detectada), ``onlyoffice``,
    #: ``libreoffice``, ``wps`` o ``calligra``.
    suite_ofimatica: str = "auto"
    #: Idioma de la interfaz (``es``/``en``). Se conserva aquí para que
    #: ``config.json`` y ``ajustes.json`` estén siempre de acuerdo.
    idioma: str | None = None

    def __post_init__(self) -> None:
        if not self.sync_folder:
            self.sync_folder = carpeta_por_defecto(self.proveedor)
        self.sync_folder = Path(self.sync_folder).expanduser().resolve()
        self.config_dir = Path(self.config_dir).expanduser().resolve()
        self.cache_dir = (
            Path(self.cache_dir).expanduser()
            if self.cache_dir
            else self.config_dir / "cache"
        )
        self.credentials_file = (
            Path(self.credentials_file).expanduser()
            if self.credentials_file
            else self.config_dir / "credentials.json"
        )
        self.token_file = (
            Path(self.token_file).expanduser()
            if self.token_file
            else self.config_dir / "token.json"
        )
        self.db_file = (
            Path(self.db_file).expanduser() if self.db_file else self.config_dir / "estado.db"
        )
        self.log_file = (
            Path(self.log_file).expanduser()
            if self.log_file
            else self.cache_dir / "sync.log"
        )
        self.scopes = tuple(self.scopes)
        self.onlyoffice_cmd = [str(p) for p in (self.onlyoffice_cmd or [])]

    # ------------------------------------------------------------------
    @property
    def lock_file(self) -> Path:
        return self.config_dir / "sync.lock"

    @property
    def config_file(self) -> Path:
        return self.config_dir / "config.json"

    def ensure_dirs(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.sync_folder.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    @classmethod
    def load(cls, path: Path | str | None = None, base: Config | None = None) -> Config:
        """Carga la configuración desde JSON, ignorando claves desconocidas.

        ``base`` permite partir de una configuración ya armada (por ejemplo la
        de un perfil con sus rutas aisladas) y superponer el JSON.
        """
        cfg = base or cls()
        path = Path(path).expanduser() if path else cfg.config_file
        if not path.exists():
            return cfg

        data = json.loads(path.read_text(encoding="utf-8"))
        valid = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        for key, value in data.items():
            if key in valid and value is not None:
                setattr(cfg, key, value)

        cfg.__post_init__()
        return cfg

    def as_dict(self) -> dict:
        return {
            "proveedor": self.proveedor,
            "perfil_id": self.perfil_id,
            "cuenta": self.cuenta,
            "etiqueta": self.etiqueta,
            "sync_folder": str(self.sync_folder),
            "config_dir": str(self.config_dir),
            "cache_dir": str(self.cache_dir),
            "credentials_file": str(self.credentials_file),
            "token_file": str(self.token_file),
            "db_file": str(self.db_file),
            "log_file": str(self.log_file),
            "scopes": list(self.scopes),
            "poll_interval": self.poll_interval,
            "debounce": self.debounce,
            "ignore_patterns": list(self.ignore_patterns),
            "sync_google_docs": self.sync_google_docs,
            "trash_on_delete": self.trash_on_delete,
            "tray": self.tray,
            "device_name": self.device_name,
            "onlyoffice_cmd": list(self.onlyoffice_cmd),
            "suite_ofimatica": self.suite_ofimatica,
            "idioma": self.idioma,
        }


@dataclass
class AjustesGlobales:
    """Preferencias de la interfaz compartidas por todos los perfiles."""

    ultimo_perfil: str | None = None
    pines: list[str] = field(default_factory=list)
    vista_iconos: str = "detalles"
    #: Idioma de la interfaz (``es``/``en``). ``None`` = detectar del sistema.
    idioma: str | None = None

    @classmethod
    def load(cls, path: Path | str | None = None) -> AjustesGlobales:
        ajustes = cls()
        ruta = Path(path).expanduser() if path else rutas.ajustes_file()
        if not ruta.exists():
            return ajustes
        try:
            data = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ajustes
        if isinstance(data, dict):
            if isinstance(data.get("ultimo_perfil"), str):
                ajustes.ultimo_perfil = data["ultimo_perfil"]
            if isinstance(data.get("pines"), list):
                ajustes.pines = [str(p) for p in data["pines"] if isinstance(p, str)]
            if isinstance(data.get("vista_iconos"), str):
                ajustes.vista_iconos = data["vista_iconos"]
            if isinstance(data.get("idioma"), str):
                ajustes.idioma = data["idioma"]
        return ajustes

    def guardar(self, path: Path | str | None = None) -> None:
        ruta = Path(path).expanduser() if path else rutas.ajustes_file()
        ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = ruta.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(
                {
                    "ultimo_perfil": self.ultimo_perfil,
                    "pines": list(self.pines),
                    "vista_iconos": self.vista_iconos,
                    "idioma": self.idioma,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, ruta)
