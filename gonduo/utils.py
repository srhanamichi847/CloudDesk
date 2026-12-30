"""Utilidades compartidas: logging, hashes, MIME y escritura atómica."""

from __future__ import annotations

import hashlib
import logging
import mimetypes
import os
import tempfile
from pathlib import Path

log = logging.getLogger("gonduo")

#: Prefijo de los temporales que crea la escritura atómica del motor.
TEMP_PREFIX = ".gonduo-tmp-"
#: Prefijos heredados de versiones anteriores que el watcher también ignora.
TEMP_PREFIXES: tuple[str, ...] = (TEMP_PREFIX, ".cws-tmp-", ".gdrive-tmp-")

# MIME de Google Workspace (archivos nativos que no tienen contenido binario).
GOOGLE_DOCS_MIME = "application/vnd.google-apps.document"
GOOGLE_SHEETS_MIME = "application/vnd.google-apps.spreadsheet"
GOOGLE_SLIDES_MIME = "application/vnd.google-apps.presentation"
GOOGLE_DRAWING_MIME = "application/vnd.google-apps.drawing"
FOLDER_MIME = "application/vnd.google-apps.folder"
SHORTCUT_MIME = "application/vnd.google-apps.shortcut"
GOOGLE_APPS_PREFIX = "application/vnd.google-apps."

# --- exportación de archivos nativos de Google -> formato Office -------
EXPORT_FORMATS: dict[str, tuple[str, str]] = {
    # mime de origen: (mime destino, extensión)
    GOOGLE_DOCS_MIME: (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".docx",
    ),
    GOOGLE_SHEETS_MIME: (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xlsx",
    ),
    GOOGLE_SLIDES_MIME: (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".pptx",
    ),
    GOOGLE_DRAWING_MIME: ("image/png", ".png"),
}

#: Extensiones que se abren con ONLYOFFICE (y que generan locks/temporales).
EXTENSIONES_OFICINA: frozenset[str] = frozenset(
    {
        ".docx",
        ".doc",
        ".odt",
        ".rtf",
        ".txt",
        ".xlsx",
        ".xls",
        ".ods",
        ".csv",
        ".pptx",
        ".ppt",
        ".odp",
    }
)

# Colores por familia de documento (usados por los iconos de la GUI).
_COLOR_OFICINA: dict[str, str] = {
    ".doc": "#2b579a",
    ".docx": "#2b579a",
    ".odt": "#2b579a",
    ".rtf": "#2b579a",
    ".xls": "#217346",
    ".xlsx": "#217346",
    ".ods": "#217346",
    ".csv": "#217346",
    ".ppt": "#d24726",
    ".pptx": "#d24726",
    ".odp": "#d24726",
    ".pdf": "#d93025",
    ".png": "#7c3aed",
    ".jpg": "#7c3aed",
    ".jpeg": "#7c3aed",
    ".gif": "#7c3aed",
    ".zip": "#b45309",
    ".tar": "#b45309",
    ".gz": "#b45309",
}


def setup_logging(verbose: bool = False, log_file: Path | None = None) -> None:
    """Configura logging a stdout y, opcionalmente, a un archivo rotativo."""
    level = logging.DEBUG if verbose else logging.INFO
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(threadName)-10s %(message)s")

    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    stream = logging.StreamHandler()
    stream.setFormatter(fmt)
    root.addHandler(stream)

    if log_file is not None:
        from logging.handlers import RotatingFileHandler

        log_file.parent.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)

    # Silencia el ruido de librerías de terceros.
    for noisy in ("googleapiclient", "google.auth", "urllib3", "watchdog", "requests"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def calcular_hash(ruta: Path, algoritmo: str = "md5") -> str:
    """Hash del contenido de un archivo en streaming.

    Google Drive expone MD5 (``algoritmo="md5"``); OneDrive expone SHA-1
    (``algoritmo="sha1"``). El motor usa el algoritmo que declara el proveedor
    para comparar cambios locales y remotos.
    """
    try:
        h = hashlib.new(algoritmo)
    except ValueError:
        h = hashlib.new("md5")
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def calcular_md5(ruta: Path) -> str:
    """MD5 del contenido de un archivo (streaming, no carga en memoria)."""
    return calcular_hash(ruta, "md5")


def adivinar_mime(ruta: Path) -> str:
    mime, _ = mimetypes.guess_type(str(ruta))
    return mime or "application/octet-stream"


def es_google_apps(mime: str | None) -> bool:
    return bool(mime) and mime.startswith(GOOGLE_APPS_PREFIX)


def extension_export(mime: str | None) -> str | None:
    if not mime:
        return None
    formato = EXPORT_FORMATS.get(mime)
    return formato[1] if formato else None


def es_documento_oficina(nombre: str | Path) -> bool:
    """¿La extensión pertenece a la familia de documentos de ONLYOFFICE?"""
    return Path(str(nombre)).suffix.lower() in EXTENSIONES_OFICINA


def color_por_extension(nombre: str) -> str:
    """Color de acento para el icono de archivo según su extensión."""
    return _COLOR_OFICINA.get(Path(nombre).suffix.lower(), "#5f6368")


def describir_tipo(nombre: str, es_carpeta: bool, mime: str | None = None) -> str:
    """Etiqueta de la columna *Type* (traducida al idioma activo)."""
    from .i18n import t

    if es_carpeta:
        return t("tipo.carpeta")
    sufijo = Path(nombre).suffix.lower().lstrip(".")
    if sufijo:
        return t("tipo.archivo_ext", ext=sufijo.upper())
    if mime:
        return mime
    return t("tipo.archivo")


def nombre_seguro(nombre: str) -> str:
    """Elimina separadores de ruta y caracteres problemáticos de un nombre."""
    nombre = nombre.replace("/", "_").replace("\x00", "")
    return nombre.strip() or "sin-nombre"


def ruta_unica(ruta: Path) -> Path:
    """Devuelve una ruta libre añadiendo ``(1)``, ``(2)``... si ya existe."""
    if not ruta.exists():
        return ruta
    tallo, sufijo, padre = ruta.stem, ruta.suffix, ruta.parent
    i = 1
    while True:
        candidato = padre / f"{tallo} ({i}){sufijo}"
        if not candidato.exists():
            return candidato
        i += 1


def escritura_atomica(destino: Path, escribir) -> None:
    """Escribe un archivo de forma atómica.

    ``escribir`` recibe un descriptor de archivo abierto en modo binario. Se
    escribe a un temporal en el mismo directorio y luego se hace ``os.replace``,
    de modo que ``inotify`` solo vea un único evento ``moved``/``created`` y el
    watcher local pueda ignorarlo.
    """
    destino.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=TEMP_PREFIX, dir=str(destino.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            escribir(fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, destino)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def tamano_legible(n: float) -> str:
    for unidad in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024:
            return f"{n:.1f} {unidad}"
        n /= 1024
    return f"{n:.1f} PB"
