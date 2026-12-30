"""Rutas de la aplicación aisladas por XDG / Flatpak.

Bajo Flatpak, ``XDG_DATA_HOME``, ``XDG_CONFIG_HOME`` y ``XDG_CACHE_HOME``
apuntan a ``~/.var/app/<app-id>/{data,config,cache}``, de modo que bases de
datos, tokens, credenciales y cachés quedan dentro del sandbox y nunca
contaminan rutas sueltas del host. Fuera de Flatpak se usan las rutas XDG
habituales (``~/.local/share/gonduo``, etc.).
"""

from __future__ import annotations

import contextlib
import json
import os
import pwd
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

#: Identificador Flatpak (debe coincidir con el manifiesto y el .desktop).
APP_ID = "io.github.cmaz112.Gonduo"
#: Carpeta de la aplicación dentro de XDG_*_HOME.
APP_DIR = "gonduo"
#: Nombre visible del producto.
APP_NOMBRE = "Gonduo"

#: Nombres de carpeta usados por versiones anteriores (se migran una vez).
_DIRS_LEGADOS = ("cloud-workspace", "gdrive-sync")

_FLATPAK_INFO = Path("/.flatpak-info")


def es_flatpak() -> bool:
    """¿Estamos ejecutándonos dentro de un sandbox Flatpak?"""
    return bool(os.environ.get("FLATPAK_ID")) or _FLATPAK_INFO.exists()


def _xdg(var: str, defecto: str) -> Path:
    valor = os.environ.get(var)
    if valor:
        return Path(valor).expanduser()
    return Path.home() / defecto


def data_dir() -> Path:
    """Directorio de datos de la app (perfiles, bases de datos, tokens)."""
    return _xdg("XDG_DATA_HOME", ".local/share") / APP_DIR


def config_dir() -> Path:
    """Directorio de configuración de la app."""
    return _xdg("XDG_CONFIG_HOME", ".config") / APP_DIR


def cache_dir() -> Path:
    """Directorio de caché de la app (exportaciones temporales, logs)."""
    return _xdg("XDG_CACHE_HOME", ".cache") / APP_DIR


def perfiles_dir() -> Path:
    """Raíz donde vive un subdirectorio aislado por cuenta/proveedor."""
    return data_dir() / "perfiles"


def ajustes_file() -> Path:
    """Archivo JSON con preferencias globales (pines, último perfil...)."""
    return config_dir() / "ajustes.json"


def home_del_usuario() -> Path:
    """Home tal y como se ve **dentro** de este proceso.

    Fuera de Flatpak es el ``$HOME`` normal. Dentro del sandbox siempre es
    ``/home/user`` (donde ``--filesystem=~/Gonduo`` monta el ``~/Gonduo``
    real del host); se usa para construir carpetas espejo y rutas internas.
    Para traducir una ruta que va a un proceso del host (ONLYOFFICE) usa
    :func:`home_del_host` / :func:`ruta_host`.
    """
    if es_flatpak():
        try:
            return Path(pwd.getpwuid(os.getuid()).pw_dir)
        except (KeyError, OSError):  # pragma: no cover - entornos raros
            pass
    return Path.home()


#: Nombre de la carpeta espejo por defecto y su alternativa para desarrollo.
ESPECHO_DIR = "Gonduo"
ESPECHO_DIR_DEV = "GonduoSync"


def es_directorio_del_codigo(ruta: Path) -> bool:
    """¿``ruta`` es el directorio raíz del código fuente de Gonduo?

    Se usa para detectar la colisión entre la carpeta espejo (``~/Gonduo``) y
    el propio repositorio cuando la app se ejecuta desde el código fuente.
    """
    return (ruta / "Gonduo.py").is_file() and (ruta / "pyproject.toml").is_file()


def carpeta_espejo_raiz() -> Path:
    """Raíz de las carpetas espejo (``~/Gonduo``).

    Si ``~/Gonduo`` coincide con el directorio del código fuente (desarrollo
    local), se usa ``~/GonduoSync`` para no mezclar los archivos sincronizados
    con el repositorio. Los perfiles guardan la ruta resuelta, así que esto
    solo afecta a cuentas nuevas o a las que aún usan la ruta por defecto.
    """
    home = home_del_usuario()
    raiz = home / ESPECHO_DIR
    if es_directorio_del_codigo(raiz):
        raiz = home / ESPECHO_DIR_DEV
    return raiz


#: Cache del ``$HOME`` del host resuelto con ``flatpak-spawn`` (``None`` = sin dato).
_HOME_HOST: Path | None = None
_home_host_consultado = False


def _preguntar_home_al_host() -> Path | None:
    """Pregunta al host por su ``$HOME`` con ``flatpak-spawn --host`` (una vez)."""
    global _HOME_HOST, _home_host_consultado
    if _home_host_consultado:
        return _HOME_HOST
    _home_host_consultado = True
    spawn = shutil.which("flatpak-spawn")
    if not spawn:
        return None
    try:
        salida = subprocess.run(  # noqa: S603 - binario fijo + args constantes
            [spawn, "--host", "printenv", "HOME"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):  # pragma: no cover - entorno raro
        return None
    ruta = (salida.stdout or "").strip()
    if salida.returncode == 0 and ruta.startswith("/"):
        _HOME_HOST = Path(ruta)
    return _HOME_HOST


def home_del_host() -> Path:
    """Home real del usuario **en el host** (para abrir archivos con el host).

    Dentro de Flatpak ``$HOME`` es ``/home/user``; el ``$HOME`` real se pregunta
    una sola vez con ``flatpak-spawn --host printenv HOME``. Si no hay permiso
    (``--talk-name=org.freedesktop.Flatpak``) se devuelve el del sandbox, y
    entonces :func:`ruta_host` no remapea nada.
    """
    if not es_flatpak():
        return Path.home()
    host = _preguntar_home_al_host()
    if host is not None:
        return host
    return home_del_usuario()


def mapear_ruta_host(ruta: Path | str, home_caja: Path, home_real: Path) -> Path:
    """Remapea una ruta bajo el home del sandbox al home real del host."""
    ruta = Path(ruta)
    try:
        rel = ruta.relative_to(Path(home_caja))
    except ValueError:
        return ruta
    return Path(home_real) / rel


def ruta_host(ruta: Path | str) -> Path:
    """Traduce una ruta del sandbox a la ruta equivalente visible en el host.

    Las carpetas expuestas con ``--filesystem`` (p. ej. ``~/Gonduo``) viven
    en el host bajo ``~/Gonduo`` del usuario real, no bajo ``/home/user``;
    sin esta traducción ``flatpak-spawn --host`` recibiría una ruta que no
    existe en el host. Fuera de Flatpak devuelve la ruta tal cual.
    """
    ruta = Path(ruta)
    if not es_flatpak():
        return ruta
    return mapear_ruta_host(ruta, Path.home(), home_del_host())


def _ajustar_espejo_y_registro() -> None:
    """Renombra ``~/CloudWorkspace`` → ``~/Gonduo`` y corrige ``perfiles.json``."""
    home = home_del_usuario()
    antiguo = home / "CloudWorkspace"
    nuevo = carpeta_espejo_raiz()
    if antiguo.is_dir() and not nuevo.exists():
        with contextlib.suppress(OSError):
            antiguo.rename(nuevo)

    registro = perfiles_dir() / "perfiles.json"
    if not registro.exists():
        return
    try:
        datos = json.loads(registro.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    cambiado = False
    for perfil in datos.get("perfiles", []) if isinstance(datos, dict) else []:
        if not isinstance(perfil, dict):
            continue
        carpeta = perfil.get("sync_folder")
        if isinstance(carpeta, str) and str(antiguo) in carpeta:
            perfil["sync_folder"] = carpeta.replace(str(antiguo), str(nuevo))
            cambiado = True
    if cambiado:
        with contextlib.suppress(OSError):
            registro.write_text(
                json.dumps(datos, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )


def migrar_estado_legado() -> list[str]:
    """Migra una sola vez los datos de versiones anteriores a Gonduo.

    Busca ``<XDG>/{data,config,cache}/cloud-workspace`` y ``.../gdrive-sync``;
    si la carpeta nueva (``gonduo``) aún no existe, la renombra y devuelve
    la lista de migraciones realizadas. Es la única compatibilidad que se
    conserva para no perder tokens ni bases de datos ya existentes.
    """
    movidos: list[str] = []
    destinos = (data_dir(), config_dir(), cache_dir())
    bases_xdg = (
        _xdg("XDG_DATA_HOME", ".local/share"),
        _xdg("XDG_CONFIG_HOME", ".config"),
        _xdg("XDG_CACHE_HOME", ".cache"),
    )
    for destino, xdg in zip(destinos, bases_xdg, strict=True):
        if destino.exists():
            continue
        for nombre in _DIRS_LEGADOS:
            legado = xdg / nombre
            if not legado.exists():
                continue
            try:
                destino.parent.mkdir(parents=True, exist_ok=True)
                legado.rename(destino)
            except OSError:
                continue
            movidos.append(f"{legado} -> {destino}")
            break
    _ajustar_espejo_y_registro()
    return movidos


def slugificar(texto: str) -> str:
    """Convierte un nombre/correo en un identificador seguro para carpeta."""
    normal = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    normal = normal.lower().replace("@", "-").replace(".", "-")
    slug = re.sub(r"[^a-z0-9]+", "-", normal).strip("-")
    return slug or "perfil"
