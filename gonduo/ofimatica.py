"""Detección y apertura con las 4 suites ofimáticas principales de Linux.

Suites soportadas (en este orden de preferencia por defecto):

1. **ONLYOFFICE Desktop Editors** (``org.onlyoffice.desktopeditors``)
2. **LibreOffice** (``org.libreoffice.LibreOffice``)
3. **WPS Office** (``com.wps.Office``)
4. **Calligra Suite** (``org.kde.calligra``)

Se detectan tanto binarios nativos del host (``shutil.which``) como Flatpaks
instalados (``flatpak info <id>``). Dentro de un Flatpak se consulta el host
con ``flatpak-spawn --host`` (requiere ``--talk-name=org.freedesktop.Flatpak``).

Si no se detecta **ninguna** de las cuatro, :func:`abrir_documento` devuelve un
error explícito (no se abre a ciegas con ``xdg-open``). La compatibilidad de
Gonduo está garantizada con ONLYOFFICE; las otras suites se usan si son la
preferida del usuario o si ONLYOFFICE no está instalada.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import onlyoffice, rutas
from .config import Config
from .onlyoffice import ResultadoApertura

log = logging.getLogger("gonduo.ofimatica")


@dataclass(frozen=True)
class Suite:
    """Una suite ofimática conocida."""

    id: str
    nombre: str
    binarios: tuple[str, ...]
    flatpak: str | None
    #: Binario/atajo por tipo de documento (si la suite separa aplicaciones).
    por_extension: tuple[tuple[tuple[str, ...], str], ...] = ()

    def apps(self) -> tuple[str, ...]:
        if self.por_extension:
            return tuple(dict.fromkeys(app for _, app in self.por_extension))
        return self.binarios


SUITES: tuple[Suite, ...] = (
    Suite(
        "onlyoffice",
        "ONLYOFFICE Desktop Editors",
        binarios=("onlyoffice-desktopeditors", "desktopeditors"),
        flatpak="org.onlyoffice.desktopeditors",
    ),
    Suite(
        "libreoffice",
        "LibreOffice",
        binarios=("libreoffice", "soffice"),
        flatpak="org.libreoffice.LibreOffice",
    ),
    Suite(
        "wps",
        "WPS Office",
        binarios=("wps", "et", "wpp"),
        flatpak="com.wps.Office",
        por_extension=(
            ((".xls", ".xlsx", ".xlsm", ".xlsb", ".csv", ".ods"), "et"),
            ((".ppt", ".pptx", ".pps", ".ppsx", ".odp"), "wpp"),
            ((".doc", ".docx", ".docm", ".rtf", ".odt", ".txt"), "wps"),
        ),
    ),
    Suite(
        "calligra",
        "Calligra Suite",
        binarios=("calligrawords", "calligrasheets", "calligrastage"),
        flatpak="org.kde.calligra",
        por_extension=(
            ((".xls", ".xlsx", ".ods", ".csv"), "calligrasheets"),
            ((".ppt", ".pptx", ".odp"), "calligrastage"),
            ((".doc", ".docx", ".odt", ".rtf", ".txt"), "calligrawords"),
        ),
    ),
)

_POR_ID = {suite.id: suite for suite in SUITES}


@dataclass(frozen=True)
class SuiteDetectada:
    """Suite disponible con el método concreto con que se invocará."""

    suite: Suite
    base: tuple[str, ...]  # comando base (binario o ``flatpak run <id>``)
    metodo: str  # "binario" | "flatpak" | "flatpak-spawn"
    app: str | None = None  # binario concreto dentro del flatpak, si aplica

    @property
    def id(self) -> str:
        return self.suite.id

    @property
    def nombre(self) -> str:
        return self.suite.nombre

    def comando(self, ruta_archivo: str) -> list[str]:
        return [*self.base, ruta_archivo]


def suite_conocida(suite_id: str) -> Suite | None:
    return _POR_ID.get(suite_id)


def _ok(comando: list[str], ejecutar=None) -> bool:
    runner = ejecutar or onlyoffice._ejecutar_silencioso
    try:
        resultado = runner(comando)
    except Exception:  # noqa: BLE001 - cualquier fallo = no disponible
        return False
    codigo = getattr(resultado, "returncode", resultado)
    return codigo == 0


def _app_para(suite: Suite, extension: str) -> str | None:
    """Aplicación concreta de la suite según la extensión del documento."""
    ext = extension.lower()
    for extensiones, app in suite.por_extension:
        if ext in extensiones:
            return app
    if suite.por_extension:
        # Sin coincidencia: el primer binario de la suite.
        return suite.apps()[0]
    return None


def detectar_suites(
    *,
    ejecutar=None,
    en_flatpak: bool | None = None,
    extension: str = "",
) -> list[SuiteDetectada]:
    """Devuelve las suites instaladas (en orden de preferencia por defecto)."""
    en_flatpak = rutas.es_flatpak() if en_flatpak is None else en_flatpak
    detectadas: list[SuiteDetectada] = []

    if en_flatpak:
        spawn = shutil.which("flatpak-spawn")
        for suite in SUITES:
            if not suite.flatpak:
                continue
            if spawn and _ok(
                [spawn, "--host", "flatpak", "info", suite.flatpak], ejecutar
            ):
                detectadas.append(
                    SuiteDetectada(
                        suite,
                        (spawn, "--host", "flatpak", "run", suite.flatpak),
                        "flatpak-spawn",
                        _app_para(suite, extension),
                    )
                )
        return detectadas

    for suite in SUITES:
        app = _app_para(suite, extension)
        binarios = (
            (app, *[b for b in suite.binarios if b != app])
            if app
            else suite.binarios
        )
        for binario in binarios:
            if binario and shutil.which(binario) is not None:
                detectadas.append(
                    SuiteDetectada(suite, (binario,), "binario", binario)
                )
                break
        else:
            if suite.flatpak and shutil.which("flatpak") is not None and _ok(
                ["flatpak", "info", suite.flatpak], ejecutar
            ):
                base = (
                    ("flatpak", "run", suite.flatpak)
                    if app is None
                    else (
                        "flatpak",
                        "run",
                        f"--command={app}",
                        suite.flatpak,
                    )
                )
                detectadas.append(
                    SuiteDetectada(suite, base, "flatpak", app)
                )
    return detectadas


def suite_preferida(config: Config | None, *, ejecutar=None) -> SuiteDetectada | None:
    """Suite que se usará por defecto (la configurada o la primera detectada)."""
    detectadas = detectar_suites(ejecutar=ejecutar)
    if not detectadas:
        return None
    elegida = (getattr(config, "suite_ofimatica", None) or "auto").strip().lower()
    if elegida and elegida != "auto":
        for suite in detectadas:
            if suite.id == elegida:
                return suite
    return detectadas[0]


def abrir_documento(
    ruta,
    config: Config,
    *,
    suite_id: str | None = None,
    lanzar=None,
    ejecutar=None,
    validar: bool = True,
) -> ResultadoApertura:
    """Abre un documento con la suite configurada/detectada.

    Si :data:`Config.onlyoffice_cmd` está definido se respeta al pie de la
    letra (comportamiento histórico). Si no se detecta ninguna de las 4 suites
    devuelve un error claro en lugar de abrir algo que no puede editar.
    """
    ruta_path = Path(ruta)

    if getattr(config, "onlyoffice_cmd", None) or suite_id == "onlyoffice":
        # ONLYOFFICE (o un comando propio) tiene su lógica de validación previa.
        return onlyoffice.abrir_con_onlyoffice(
            ruta_path,
            config,
            lanzar=lanzar,
            ejecutar=ejecutar,
            validar=validar,
        )

    diagnostico = None
    if validar:
        diagnostico = onlyoffice.validar_archivo(ruta_path)
        if not diagnostico.ok:
            return ResultadoApertura(
                ok=False,
                comando=None,
                metodo="validacion",
                error=diagnostico.mensaje,
                diagnostico=diagnostico,
                opciones=onlyoffice.opciones_para(diagnostico),
            )

    detectadas = detectar_suites(ejecutar=ejecutar, extension=ruta_path.suffix)
    if not detectadas:
        return ResultadoApertura(
            ok=False,
            comando=None,
            metodo="ninguno",
            error=(
                "No se detectó ninguna de las 4 suites ofimáticas principales "
                "(ONLYOFFICE Desktop Editors, LibreOffice, WPS Office o Calligra "
                "Suite). Instala una de ellas para abrir documentos de oficina; "
                "la compatibilidad de Gonduo está garantizada con ONLYOFFICE."
            ),
            diagnostico=diagnostico,
            opciones=["cancelar"],
        )

    elegida: SuiteDetectada | None = None
    if suite_id:
        for candidata in detectadas:
            if candidata.id == suite_id:
                elegida = candidata
                break
    if elegida is None:
        preferida = (getattr(config, "suite_ofimatica", None) or "auto").strip().lower()
        if preferida and preferida != "auto":
            for candidata in detectadas:
                if candidata.id == preferida:
                    elegida = candidata
                    break
    if elegida is None:
        elegida = detectadas[0]

    comando = elegida.comando(str(ruta_path))
    lanzador = lanzar or onlyoffice._lanzar_desacoplado
    try:
        lanzador(comando)
    except Exception as exc:  # noqa: BLE001
        log.warning("No se pudo lanzar %s (%s): %s", elegida.nombre, elegida.metodo, exc)
        return ResultadoApertura(
            ok=False,
            comando=comando,
            metodo=elegida.metodo,
            error=str(exc),
            diagnostico=diagnostico,
        )
    log.info("%s lanzado con %s: %s", elegida.nombre, elegida.metodo, " ".join(comando))
    return ResultadoApertura(
        ok=True,
        comando=comando,
        metodo=f"{elegida.id}-{elegida.metodo}",
        diagnostico=diagnostico,
    )


__all__ = [
    "SUITES",
    "Suite",
    "SuiteDetectada",
    "abrir_documento",
    "detectar_suites",
    "suite_conocida",
    "suite_preferida",
]
