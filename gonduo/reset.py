"""Restablecimiento de fábrica de Gonduo.

Deja la aplicación como en la primera ejecución: borra cuentas/perfiles,
tokens, credenciales, bases SQLite (``estado.db``), cachés, ``config.json``,
locks y las carpetas espejo, incluidas las huérfanas que quedaron de pruebas
anteriores (``onedrive-microsoft-account-2``, ``onedrive-ana-example-com``…).

Ese listado exacto es el que devuelve :func:`restablecer` para que el CLI y la
interfaz puedan mostrar al usuario qué se ha eliminado (y para poder repetir
una prueba de ingreso desde cero sin restos que confundan el selector).
"""

from __future__ import annotations

import contextlib
import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import rutas
from .perfiles import PROVEEDORES, GestorPerfiles

log = logging.getLogger("gonduo.reset")


@dataclass
class ResultadoReset:
    """Qué se eliminó y qué no se pudo eliminar."""

    eliminados: list[str] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.eliminados)


def _borrar(ruta: Path, resultado: ResultadoReset) -> None:
    """Elimina un archivo o carpeta registrando el resultado."""
    if not ruta.exists() and not ruta.is_symlink():
        return
    try:
        if ruta.is_dir() and not ruta.is_symlink():
            shutil.rmtree(ruta)
        else:
            ruta.unlink(missing_ok=True)
    except OSError as exc:
        resultado.errores.append(f"{ruta}: {exc}")
        log.warning("No se pudo borrar %s: %s", ruta, exc)
        return
    resultado.eliminados.append(str(ruta))


def carpetas_espejo_huerfanas(gestor: GestorPerfiles) -> list[Path]:
    """Carpetas bajo ``~/Gonduo/<Proveedor>/`` que no usa ningún perfil."""
    usadas: set[Path] = set()
    for perfil in gestor.listar():
        usadas.add(Path(gestor.config_de(perfil).sync_folder))
    huerfanas: list[Path] = []
    for info in PROVEEDORES.values():
        carpeta = gestor.espejo_base / info["carpeta"]
        if not carpeta.is_dir():
            continue
        for hija in sorted(carpeta.iterdir()):
            if hija.is_dir() and hija not in usadas:
                huerfanas.append(hija)
    return huerfanas


def restos_temporales(gestor: GestorPerfiles) -> list[Path]:
    """Restos de trabajo que no son ni perfiles ni espejos de una cuenta.

    Incluye la carpeta provisional ``_nueva`` (usada durante el alta de
    cuentas), las carpetas de *staging* de copias cruzadas
    (``gonduo-staging-*``), la caché heredada que ``Config`` crea dentro de
    ``config_dir`` y los archivos del antiguo modo de cuenta única
    (``credentials.json``, ``token.json``, ``estado.db``, ``sync.log``) que
    quedaron en ``config_dir`` antes de existir los perfiles.
    """
    restos: list[Path] = [
        gestor.espejo_base / "_nueva",
        rutas.config_dir() / "cache",
    ]
    for raiz in (rutas.cache_dir(), rutas.config_dir(), gestor.base):
        if raiz.is_dir():
            restos.extend(sorted(raiz.glob("gonduo-staging-*")))
    config_dir = rutas.config_dir()
    if config_dir.is_dir():
        for hija in sorted(config_dir.iterdir()):
            if hija.name in {"ajustes.json", "cache"}:
                continue
            if hija.is_file() or hija.is_symlink():
                restos.append(hija)
    return restos


def listar_limpieza(gestor: GestorPerfiles) -> list[str]:
    """Rutas que borraría :func:`restablecer` (para mostrar antes de ejecutar)."""
    rutas_a_borrar: list[str] = []
    for perfil in gestor.listar():
        rutas_a_borrar.append(str(gestor.ruta_perfil(perfil)))
        rutas_a_borrar.append(str(gestor.config_de(perfil).sync_folder))
    rutas_a_borrar.append(str(gestor.registro))
    for huerfana in carpetas_espejo_huerfanas(gestor):
        rutas_a_borrar.append(str(huerfana))
    for resto in restos_temporales(gestor):
        rutas_a_borrar.append(str(resto))
    for extra in (
        rutas.ajustes_file(),
        rutas.cache_dir(),
        gestor.base,
        rutas.data_dir(),
        rutas.config_dir(),
    ):
        rutas_a_borrar.append(str(extra))
    # Sin duplicados y en orden estable.
    vistas: set[str] = set()
    unicas: list[str] = []
    for ruta in rutas_a_borrar:
        if ruta not in vistas:
            vistas.add(ruta)
            unicas.append(ruta)
    return unicas


def restablecer(
    gestor: GestorPerfiles | None = None,
    *,
    borrar_espejos: bool = True,
) -> ResultadoReset:
    """Borra todo el estado de Gonduo y deja la app como recién instalada.

    Incluye, por cada cuenta: su carpeta de datos (``config/``,
    ``credentials.json``, ``token.json``, ``config.json``, ``sync.lock``,
    ``cache/`` y ``estado.db`` con sus ``-wal``/``-shm``) y su carpeta espejo.
    Además elimina ``perfiles.json``, ``ajustes.json`` y las carpetas espejo
    huérfanas de pruebas anteriores.
    """
    gestor = gestor or GestorPerfiles()
    resultado = ResultadoReset()

    for perfil in gestor.listar():
        raiz = gestor.ruta_perfil(perfil)
        espejo = Path(gestor.config_de(perfil).sync_folder)
        _borrar(raiz, resultado)
        if borrar_espejos:
            _borrar(espejo, resultado)

    if borrar_espejos:
        for huerfana in carpetas_espejo_huerfanas(gestor):
            _borrar(huerfana, resultado)
        # Carpeta provisional del alta de cuentas (no es un espejo de cuenta).
        _borrar(gestor.espejo_base / "_nueva", resultado)

    _borrar(gestor.registro, resultado)
    # Carpetas de perfiles que quedaron sin entrada en perfiles.json.
    if gestor.base.is_dir():
        for hija in sorted(gestor.base.iterdir()):
            if hija.name != "perfiles.json":
                _borrar(hija, resultado)

    _borrar(rutas.ajustes_file(), resultado)
    _borrar(rutas.cache_dir(), resultado)
    # Cualquier resto de staging, caché heredada o archivos del antiguo modo de
    # cuenta única (credentials.json, token.json, estado.db, sync.log).
    for resto in restos_temporales(gestor):
        _borrar(resto, resultado)
    # Si en config_dir queda algo suelto (p. ej. logs), se barre también.
    if rutas.config_dir().is_dir():
        for hija in sorted(rutas.config_dir().iterdir()):
            _borrar(hija, resultado)

    # La carpeta de perfiles también desaparece si quedó vacía.
    if gestor.base.is_dir() and not any(gestor.base.iterdir()):
        _borrar(gestor.base, resultado)

    # Raíces de datos/config que deben desaparecer si quedan vacías.
    for raiz in (rutas.data_dir(), rutas.config_dir()):
        if raiz.is_dir() and not any(raiz.iterdir()):
            _borrar(raiz, resultado)

    log.info(
        "Gonduo restablecido: %s elemento(s) eliminados, %s errores",
        len(resultado.eliminados),
        len(resultado.errores),
    )
    return resultado


def reiniciar_sesion_si_quedan_locks(gestor: GestorPerfiles | None = None) -> list[str]:
    """Borra ``sync.lock`` de perfiles cuya app ya no está corriendo."""
    gestor = gestor or GestorPerfiles()
    borrados: list[str] = []
    for perfil in gestor.listar():
        lock = gestor.config_de(perfil).lock_file
        if lock.exists():
            with contextlib.suppress(OSError):
                lock.unlink()
                borrados.append(str(lock))
    return borrados


__all__ = [
    "ResultadoReset",
    "carpetas_espejo_huerfanas",
    "listar_limpieza",
    "reiniciar_sesion_si_quedan_locks",
    "restablecer",
    "restos_temporales",
]
