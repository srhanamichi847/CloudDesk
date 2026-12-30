"""Apertura de documentos con ONLYOFFICE Desktop Editors.

Diseño para Flatpak
===================
Una app Flatpak no puede ejecutar binarios del host directamente. El flujo
recomendado es:

1. ``config.onlyoffice_cmd`` si el usuario define una plantilla propia
   (``["flatpak", "run", "org.onlyoffice.desktopeditors", "{archivo}"]``).
2. Dentro de Flatpak: ``flatpak-spawn --host flatpak run
   org.onlyoffice.desktopeditors <ruta-del-host>`` (requiere el permiso
   ``--talk-name=org.freedesktop.Flatpak``). La ruta se traduce con
   ``rutas.ruta_host`` porque el sandbox usa ``/home/user``.
3. Si ONLYOFFICE Flatpak no está instalado: ``flatpak-spawn --host xdg-open``
   para respetar las asociaciones del host.
4. Como último recurso (o fuera de Flatpak): ``flatpak run``, el binario
   nativo ``onlyoffice-desktopeditors``/``desktopeditors`` o ``xdg-open``
   (que dentro del sandbox pasa por el portal ``OpenURI``).

Validación previa (evita «El formato del archivo no es compatible»)
====================================================================
ONLYOFFICE rechaza archivos vacíos, corruptos, páginas HTML/JSON de error
disfrazadas de documento, o archivos con extensión ausente/desconocida. Antes
de lanzarlo se llama a :func:`validar_archivo`, que comprueba existencia,
tamaño, extensión y el contenido real (firma ZIP/OOXML, ``%PDF-``, OLE2, texto).
Si el archivo no es válido se devuelve un diagnóstico con el motivo y la
interfaz ofrece alternativas: reintentar descarga/exportación, convertir una
copia a DOCX/XLSX/PPTX (con el conversor ``x2t`` de ONLYOFFICE o con los
generadores de :mod:`gonduo.ooxml`) o abrir con el visor del sistema.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import ooxml, rutas
from .config import Config
from .utils import EXTENSIONES_OFICINA, es_documento_oficina

log = logging.getLogger("gonduo.onlyoffice")

ONLYOFFICE_FLATPAK_ID = "org.onlyoffice.desktopeditors"
BINARIOS_ONLYOFFICE = ("onlyoffice-desktopeditors", "desktopeditors")
#: Ruta del conversor ``x2t`` dentro del Flatpak de ONLYOFFICE.
X2T_FLATPAK_CMD = "/app/bin/opt/onlyoffice/desktopeditors/converter/x2t"

#: Extensiones que ONLYOFFICE Desktop Editors abre (incluye PDF y EPUB).
EXTENSIONES_SOPORTADAS: frozenset[str] = frozenset(
    set(EXTENSIONES_OFICINA)
    | {".pdf", ".epub", ".xps", ".djvu", ".svg", ".fb2", ".tsv"}
)

#: Formato destino de conversión según la extensión de origen.
DESTINO_CONVERSION: dict[str, str] = {
    ".txt": ".docx",
    ".md": ".docx",
    ".csv": ".xlsx",
    ".tsv": ".xlsx",
    ".html": ".docx",
    ".htm": ".docx",
    ".rtf": ".docx",
}


def es_soportado(nombre: str | Path) -> bool:
    """¿ONLYOFFICE abre este archivo (documento de oficina, PDF, EPUB…)?"""
    return Path(str(nombre)).suffix.lower() in EXTENSIONES_SOPORTADAS


# ----------------------------------------------------------------------
# Diagnóstico y validación previa
# ----------------------------------------------------------------------
@dataclass
class Diagnostico:
    """Resultado de validar un archivo antes de abrirlo con ONLYOFFICE."""

    ruta: Path
    ok: bool
    motivo: str = ""
    extension: str = ""
    tamano: int = 0
    mime: str = ""
    tipo: str = "desconocido"
    corregible: bool = False
    destino_conversion: str | None = None

    @property
    def mensaje(self) -> str:
        """Mensaje legible con ruta, extensión, tamaño y motivo."""
        if self.ok:
            return "Archivo válido."
        return (
            f"No se puede abrir «{self.ruta.name}» con ONLYOFFICE.\n"
            f"Motivo: {self.motivo}\n"
            f"Ruta: {self.ruta}\n"
            f"Extensión: {self.extension or '(ninguna)'} · "
            f"Tamaño: {self.tamano} bytes · MIME: {self.mime or 'desconocido'}"
        )

    def como_dict(self) -> dict:
        return {
            "ruta": str(self.ruta),
            "ok": self.ok,
            "motivo": self.motivo,
            "extension": self.extension,
            "tamano": self.tamano,
            "mime": self.mime,
            "tipo": self.tipo,
            "corregible": self.corregible,
            "destino_conversion": self.destino_conversion,
        }


def _mime_por_extension(extension: str) -> str:
    import mimetypes

    return mimetypes.guess_type(f"archivo{extension}")[0] or ""


def validar_archivo(ruta: Path | str) -> Diagnostico:
    """Comprueba que ``ruta`` es un documento que ONLYOFFICE puede abrir."""
    ruta = Path(ruta)
    extension = ruta.suffix.lower()
    mime = _mime_por_extension(extension)

    if not ruta.exists():
        return Diagnostico(
            ruta=ruta,
            ok=False,
            motivo="No existe el archivo (¿descarga o exportación pendiente?).",
            extension=extension,
            mime=mime,
        )
    if ruta.is_dir():
        return Diagnostico(
            ruta=ruta,
            ok=False,
            motivo="La ruta es una carpeta, no un documento.",
            extension=extension,
            mime=mime,
        )
    try:
        tamano = ruta.stat().st_size
    except OSError as exc:
        return Diagnostico(
            ruta=ruta,
            ok=False,
            motivo=f"No se pudo leer el archivo: {exc}",
            extension=extension,
            mime=mime,
        )

    if tamano == 0:
        return Diagnostico(
            ruta=ruta,
            ok=False,
            motivo="El archivo está vacío (0 bytes): la descarga o exportación quedó incompleta.",
            extension=extension,
            tamano=tamano,
            mime=mime,
            corregible=False,
        )

    if not extension:
        return Diagnostico(
            ruta=ruta,
            ok=False,
            motivo=(
                "El archivo no tiene extensión; ONLYOFFICE no puede identificar el formato. "
                "Los documentos nativos de Google deben exportarse a .docx/.xlsx/.pptx."
            ),
            extension="",
            tamano=tamano,
            mime="",
            tipo="desconocido",
            corregible=True,
            destino_conversion=".docx",
        )

    if extension not in EXTENSIONES_SOPORTADAS:
        return Diagnostico(
            ruta=ruta,
            ok=False,
            motivo=f"ONLYOFFICE no admite archivos «{extension}».",
            extension=extension,
            tamano=tamano,
            mime=mime,
            tipo="desconocido",
            corregible=extension in DESTINO_CONVERSION,
            destino_conversion=DESTINO_CONVERSION.get(extension),
        )

    try:
        valido, motivo = ooxml.validar_contenido(ruta, extension)
    except OSError as exc:
        return Diagnostico(
            ruta=ruta,
            ok=False,
            motivo=f"No se pudo leer el contenido: {exc}",
            extension=extension,
            tamano=tamano,
            mime=mime,
        )

    if valido:
        return Diagnostico(
            ruta=ruta,
            ok=True,
            extension=extension,
            tamano=tamano,
            mime=mime,
            tipo=extension.lstrip("."),
        )

    corregible = extension in DESTINO_CONVERSION or extension in (".doc", ".xls", ".ppt")
    destino = DESTINO_CONVERSION.get(extension)
    if destino is None and corregible:
        destino = {
            ".doc": ".docx",
            ".xls": ".xlsx",
            ".ppt": ".pptx",
        }.get(extension)
    return Diagnostico(
        ruta=ruta,
        ok=False,
        motivo=motivo,
        extension=extension,
        tamano=tamano,
        mime=mime,
        tipo=extension.lstrip("."),
        corregible=corregible,
        destino_conversion=destino,
    )


# ----------------------------------------------------------------------
# Lanzamiento
# ----------------------------------------------------------------------
@dataclass
class ResultadoApertura:
    ok: bool
    comando: list[str] | None = None
    metodo: str = "ninguno"
    error: str | None = None
    diagnostico: Diagnostico | None = None
    #: Opciones sugeridas para la interfaz cuando ``ok`` es ``False``.
    opciones: list[str] = field(default_factory=list)


def _lanzar_desacoplado(comando: list[str]) -> None:
    subprocess.Popen(  # noqa: S603 - comando construido por nosotros
        comando,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )


def _ejecutar_silencioso(comando: list[str], timeout: float = 3.0):
    return subprocess.run(  # noqa: S603
        comando,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
        check=False,
    )


def _comando_disponible(nombre: str) -> bool:
    return shutil.which(nombre) is not None


def _ok(comando: list[str], ejecutar=None) -> bool:
    runner = ejecutar or _ejecutar_silencioso
    try:
        resultado = runner(comando)
    except Exception:  # noqa: BLE001 - cualquier fallo = no disponible
        return False
    codigo = getattr(resultado, "returncode", resultado)
    return codigo == 0


def detectar_comando(
    ruta: Path | str,
    config: Config,
    *,
    ejecutar=None,
) -> tuple[list[str], str] | None:
    """Devuelve ``(argv, método)`` para abrir ``ruta`` con ONLYOFFICE."""
    ruta = Path(ruta)
    en_flatpak = rutas.es_flatpak()
    ruta_para_host = rutas.ruta_host(ruta) if en_flatpak else ruta

    if config.onlyoffice_cmd:
        plantilla = list(config.onlyoffice_cmd)
        tiene_marcador = any("{archivo}" in parte for parte in plantilla)
        comando = [
            parte.replace("{archivo}", str(ruta_para_host)) for parte in plantilla
        ]
        if not tiene_marcador:
            comando.append(str(ruta_para_host))
        return comando, "config"

    if en_flatpak:
        spawn = shutil.which("flatpak-spawn")
        if spawn:
            if _ok([spawn, "--host", "flatpak", "info", ONLYOFFICE_FLATPAK_ID], ejecutar):
                return (
                    [spawn, "--host", "flatpak", "run", ONLYOFFICE_FLATPAK_ID, str(ruta_para_host)],
                    "flatpak-spawn",
                )
            return ([spawn, "--host", "xdg-open", str(ruta_para_host)], "host-xdg-open")
        return (["xdg-open", str(ruta)], "portal")

    if _comando_disponible("flatpak") and _ok(
        ["flatpak", "info", ONLYOFFICE_FLATPAK_ID], ejecutar
    ):
        return (["flatpak", "run", ONLYOFFICE_FLATPAK_ID, str(ruta)], "flatpak")

    for binario in BINARIOS_ONLYOFFICE:
        if _comando_disponible(binario):
            return ([binario, str(ruta)], "binario")

    if _comando_disponible("xdg-open"):
        return (["xdg-open", str(ruta)], "xdg-open")
    return None


def opciones_para(diagnostico: Diagnostico, *, puede_reintentar: bool = False) -> list[str]:
    """Acciones que la interfaz debe ofrecer según el diagnóstico."""
    opciones: list[str] = []
    if puede_reintentar:
        opciones.append("reintentar")
    if diagnostico.corregible and diagnostico.destino_conversion:
        opciones.append("convertir")
    if diagnostico.ruta.exists():
        opciones.append("sistema")
    opciones.append("cancelar")
    return opciones


def abrir_con_onlyoffice(
    ruta: Path | str,
    config: Config,
    *,
    lanzar=None,
    ejecutar=None,
    validar: bool = True,
    puede_reintentar: bool = False,
) -> ResultadoApertura:
    """Valida y lanza ONLYOFFICE sobre ``ruta``."""
    ruta = Path(ruta)
    diagnostico: Diagnostico | None = None
    if validar:
        diagnostico = validar_archivo(ruta)
        if not diagnostico.ok:
            log.warning(
                "ONLYOFFICE rechazado antes de lanzar: %s (%s)",
                ruta,
                diagnostico.motivo,
            )
            return ResultadoApertura(
                ok=False,
                comando=None,
                metodo="validacion",
                error=diagnostico.mensaje,
                diagnostico=diagnostico,
                opciones=opciones_para(
                    diagnostico, puede_reintentar=puede_reintentar
                ),
            )

    detectado = detectar_comando(ruta, config, ejecutar=ejecutar)
    if detectado is None:
        return ResultadoApertura(
            ok=False, comando=None, metodo="ninguno", error="No se encontró ONLYOFFICE ni xdg-open"
        )
    comando, metodo = detectado
    lanzador = lanzar or _lanzar_desacoplado
    try:
        lanzador(comando)
    except Exception as exc:  # noqa: BLE001
        log.warning("No se pudo lanzar ONLYOFFICE (%s): %s", metodo, exc)
        return ResultadoApertura(
            ok=False, comando=comando, metodo=metodo, error=str(exc), diagnostico=diagnostico
        )
    log.info("ONLYOFFICE lanzado con %s: %s", metodo, " ".join(comando))
    return ResultadoApertura(
        ok=True, comando=comando, metodo=metodo, diagnostico=diagnostico
    )


# ----------------------------------------------------------------------
# Conversión de copia
# ----------------------------------------------------------------------
@dataclass
class ResultadoConversion:
    ok: bool
    ruta: Path | None = None
    metodo: str = "ninguno"
    error: str | None = None


def comando_x2t(
    origen: Path | str,
    destino: Path | str,
    *,
    en_flatpak: bool | None = None,
    ejecutar=None,
) -> list[str] | None:
    """Comando para convertir con el ``x2t`` de ONLYOFFICE, si está disponible."""
    en_flatpak = rutas.es_flatpak() if en_flatpak is None else en_flatpak
    origen = Path(origen)
    destino = Path(destino)
    origen_h = rutas.ruta_host(origen) if en_flatpak else origen
    destino_h = rutas.ruta_host(destino) if en_flatpak else destino

    if en_flatpak:
        spawn = shutil.which("flatpak-spawn")
        if spawn and _ok([spawn, "--host", "flatpak", "info", ONLYOFFICE_FLATPAK_ID], ejecutar):
            return [
                spawn,
                "--host",
                "flatpak",
                "run",
                f"--command={X2T_FLATPAK_CMD}",
                ONLYOFFICE_FLATPAK_ID,
                str(origen_h),
                str(destino_h),
            ]
        return None
    if _comando_disponible("flatpak") and _ok(
        ["flatpak", "info", ONLYOFFICE_FLATPAK_ID], ejecutar
    ):
        return [
            "flatpak",
            "run",
            f"--command={X2T_FLATPAK_CMD}",
            ONLYOFFICE_FLATPAK_ID,
            str(origen_h),
            str(destino_h),
        ]
    return None


def _contenido_texto(ruta: Path) -> str | None:
    try:
        datos = ruta.read_bytes()
    except OSError:
        return None
    if b"\x00" in datos[:4096]:
        return None
    for codificacion in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return datos.decode(codificacion)
        except UnicodeDecodeError:
            continue
    return None


def _convertir_sin_x2t(origen: Path, destino: Path, extension_origen: str) -> bool:
    """Conversión de respaldo con los generadores de :mod:`gonduo.ooxml`."""
    texto = _contenido_texto(origen)
    if texto is None:
        return False
    try:
        if extension_origen in (".csv", ".tsv"):
            separador = "\t" if extension_origen == ".tsv" else ","
            filas = [linea.split(separador) for linea in texto.splitlines()]
            destino.write_bytes(ooxml.xlsx_minimo(filas))
        elif extension_origen in (".txt", ".md", ""):
            destino.write_bytes(ooxml.docx_minimo(texto))
        else:
            return False
    except OSError:
        return False
    return destino.exists() and destino.stat().st_size > 0


def convertir_copia(
    ruta: Path | str,
    *,
    destino: Path | str | None = None,
    formato: str | None = None,
    ejecutar=None,
    en_flatpak: bool | None = None,
) -> ResultadoConversion:
    """Crea una copia válida en un formato Office que ONLYOFFICE pueda abrir.

    Intenta primero el conversor ``x2t`` de ONLYOFFICE y, si no está
    disponible, usa los generadores de :mod:`gonduo.ooxml` para texto
    plano/CSV.
    """
    ruta = Path(ruta)
    if not ruta.exists():
        return ResultadoConversion(False, None, "ninguno", f"No existe {ruta}")
    extension_origen = ruta.suffix.lower()
    destino_ext = formato or DESTINO_CONVERSION.get(extension_origen)
    if destino_ext is None:
        destino_ext = {
            ".doc": ".docx",
            ".xls": ".xlsx",
            ".ppt": ".pptx",
        }.get(extension_origen)
    if destino_ext is None:
        return ResultadoConversion(
            False,
            None,
            "ninguno",
            f"No hay conversión disponible para «{extension_origen or '(sin extensión)'}».",
        )

    if destino is None:
        nombre = f"{ruta.stem} (convertido){destino_ext}"
        destino = ruta.with_name(nombre)
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)

    comando = comando_x2t(ruta, destino, en_flatpak=en_flatpak, ejecutar=ejecutar)
    if comando is not None:
        runner = ejecutar or _ejecutar_silencioso
        try:
            resultado = runner(comando)
            codigo = getattr(resultado, "returncode", resultado)
        except Exception:  # noqa: BLE001 - se intenta el respaldo
            codigo = 1
        if codigo == 0 and destino.exists() and destino.stat().st_size > 0:
            log.info("Conversión x2t completada: %s", destino)
            return ResultadoConversion(True, destino, "x2t")

    if _convertir_sin_x2t(ruta, destino, extension_origen):
        log.info("Conversión de respaldo completada: %s", destino)
        return ResultadoConversion(True, destino, "ooxml")

    return ResultadoConversion(
        False,
        None,
        "ninguno",
        f"No se pudo convertir «{ruta.name}» a {destino_ext}.",
    )


__all__ = [
    "BINARIOS_ONLYOFFICE",
    "DESTINO_CONVERSION",
    "EXTENSIONES_OFICINA",
    "EXTENSIONES_SOPORTADAS",
    "ONLYOFFICE_FLATPAK_ID",
    "X2T_FLATPAK_CMD",
    "Diagnostico",
    "ResultadoApertura",
    "ResultadoConversion",
    "abrir_con_onlyoffice",
    "comando_x2t",
    "convertir_copia",
    "detectar_comando",
    "es_documento_oficina",
    "es_soportado",
    "opciones_para",
    "validar_archivo",
]
