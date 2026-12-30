"""Interfaz común de proveedores de nube (``ClienteNube`` y tipos neutros).

El motor de sincronización y la GUI solo hablan con esta interfaz. Cada
adaptador (Google Drive, OneDrive) traduce su API a ``ArchivoRemoto`` /
``CambioRemoto`` / ``LoteCambios`` y declara qué algoritmo de hash expone
(``algoritmo_hash``: ``md5`` en Google, ``sha1`` en OneDrive).
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

from ..utils import EXPORT_FORMATS, FOLDER_MIME, es_google_apps, nombre_seguro, ruta_unica

log = logging.getLogger("gonduo.nube")

#: Callback de progreso: ``(bytes_transferidos, total_o_None) -> None``.
Progreso = Callable[[int, int | None], None]


def notificar(progreso: Progreso | None, hechos: int, total: int | None) -> None:
    if progreso is None:
        return
    try:
        progreso(hechos, total)
    except Exception:  # noqa: BLE001 - un callback roto no debe abortar la copia
        log.debug("Callback de progreso falló", exc_info=True)


class ErrorNube(RuntimeError):
    """Error devuelto por la API de un proveedor."""

    def __init__(self, mensaje: str, estado: int | None = None) -> None:
        super().__init__(mensaje)
        self.estado = estado


class ArchivoRemoto:
    """Metadata mínima y neutra de un elemento remoto.

    ``md5`` guarda el *hash de contenido* que expone el proveedor (MD5 real en
    Google, SHA-1 en OneDrive). El nombre histórico se conserva porque es la
    columna de la base de datos y lo usan los dobles de prueba.
    """

    __slots__ = (
        "id",
        "name",
        "mime_type",
        "md5",
        "size",
        "modified_time",
        "parents",
        "trashed",
        "shortcut_target",
        "special_folder",
        "web_url",
    )

    def __init__(
        self,
        id: str,
        name: str,
        mime_type: str,
        md5: str | None = None,
        size: int | None = None,
        modified_time: str | None = None,
        parents: list[str] | None = None,
        trashed: bool = False,
        shortcut_target: str | None = None,
        special_folder: str | None = None,
        web_url: str | None = None,
    ) -> None:
        self.id = id
        self.name = name
        self.mime_type = mime_type
        self.md5 = md5
        self.size = size
        self.modified_time = modified_time
        self.parents = parents if parents is not None else []
        self.trashed = trashed
        self.shortcut_target = shortcut_target
        self.special_folder = special_folder
        self.web_url = web_url

    def __repr__(self) -> str:  # pragma: no cover - depuración
        return f"<ArchivoRemoto id={self.id[:10]!r} name={self.name!r}>"

    @property
    def es_carpeta(self) -> bool:
        return self.mime_type == FOLDER_MIME

    @property
    def es_google_app(self) -> bool:
        return es_google_apps(self.mime_type)

    @property
    def es_nativo(self) -> bool:
        """Archivo nativo de la nube que debe exportarse (Docs/Sheets/Slides)."""
        return es_google_apps(self.mime_type) and self.mime_type != FOLDER_MIME

    @property
    def es_shortcut(self) -> bool:
        return self.mime_type == "application/vnd.google-apps.shortcut"

    @property
    def es_boveda_personal(self) -> bool:
        """OneDrive Personal Vault: carpeta cifrada, no sincronizable por API."""
        return self.special_folder == "personalVault"

    @property
    def extension_exportacion(self) -> str | None:
        formato = EXPORT_FORMATS.get(self.mime_type)
        return formato[1] if formato else None

    @classmethod
    def desde_api(cls, data: dict) -> ArchivoRemoto:
        """Construye desde un recurso de Google Drive (formato ``files``)."""
        atajo = (data.get("shortcutDetails") or {}).get("targetId")
        return cls(
            id=data["id"],
            name=data.get("name") or "sin-nombre",
            mime_type=data.get("mimeType") or "application/octet-stream",
            md5=data.get("md5Checksum"),
            size=int(data["size"]) if data.get("size") else None,
            modified_time=data.get("modifiedTime"),
            parents=data.get("parents") or [],
            trashed=bool(data.get("trashed")),
            shortcut_target=atajo,
        )


class CambioRemoto:
    """Un cambio incremental, sin depender del formato de cada proveedor."""

    __slots__ = ("file_id", "eliminado", "archivo")

    def __init__(
        self, file_id: str, eliminado: bool = False, archivo: ArchivoRemoto | None = None
    ) -> None:
        self.file_id = file_id
        self.eliminado = eliminado
        self.archivo = archivo

    def __repr__(self) -> str:  # pragma: no cover - depuración
        return f"<CambioRemoto id={self.file_id!r} eliminado={self.eliminado}>"


class LoteCambios:
    """Resultado de una página de cambios incrementales."""

    __slots__ = ("cambios", "siguiente", "token_reinicio")

    def __init__(
        self,
        cambios: list[CambioRemoto],
        siguiente: str | None = None,
        token_reinicio: str | None = None,
    ) -> None:
        self.cambios = cambios
        self.siguiente = siguiente
        self.token_reinicio = token_reinicio


class ClienteNube(ABC):
    """Contrato que implementa cada proveedor de nube."""

    #: Identificador corto: ``google`` | ``onedrive``.
    proveedor: str = ""
    #: Nombre legible para la interfaz.
    etiqueta: str = ""
    #: Nombre de la carpeta raíz remota ("Mi unidad", "OneDrive").
    etiqueta_raiz: str = "Nube"
    #: Algoritmo de hash de contenido que expone el proveedor.
    algoritmo_hash: str = "md5"
    #: ¿Puede exportar documentos nativos a formatos Office?
    soporta_exportacion: bool = False

    # -- lectura ---------------------------------------------------------
    @abstractmethod
    def raiz_id(self) -> str: ...

    @abstractmethod
    def obtener(self, file_id: str) -> ArchivoRemoto | None: ...

    @abstractmethod
    def listar_hijos(self, parent_id: str) -> list[ArchivoRemoto]: ...

    def buscar(self, texto: str, limite: int = 50) -> list[ArchivoRemoto]:
        return []

    @abstractmethod
    def enlaces(self, file_id: str) -> dict[str, str]: ...

    @abstractmethod
    def info_usuario(self) -> dict: ...

    # -- cambios incrementales ------------------------------------------
    @abstractmethod
    def token_inicial(self) -> str: ...

    @abstractmethod
    def listar_cambios(self, token: str) -> LoteCambios: ...

    # -- mutaciones ------------------------------------------------------
    @abstractmethod
    def subir(
        self,
        ruta_local: Path,
        nombre: str,
        parent_id: str,
        file_id: str | None = None,
        mime: str | None = None,
        progreso: Progreso | None = None,
    ) -> ArchivoRemoto: ...

    @abstractmethod
    def renombrar(self, file_id: str, nuevo_nombre: str) -> ArchivoRemoto: ...

    @abstractmethod
    def mover_remoto(
        self, file_id: str, nuevo_parent: str, antiguo_parent: str | None = None
    ) -> ArchivoRemoto: ...

    @abstractmethod
    def crear_carpeta(self, nombre: str, parent_id: str) -> str: ...

    @abstractmethod
    def borrar(self, file_id: str, a_papelera: bool = True) -> None: ...

    # -- contenido -------------------------------------------------------
    @abstractmethod
    def descargar(self, file_id: str, destino: Path, progreso: Progreso | None = None) -> None: ...

    @abstractmethod
    def descargar_a_fichero(self, file_id: str, fh, progreso: Progreso | None = None) -> None: ...

    def exportar(
        self,
        file_id: str,
        mime_origen: str,
        buffer,
        progreso: Progreso | None = None,
    ) -> None:
        raise ErrorNube(f"{self.etiqueta} no exporta documentos nativos")

    def descargar_arbol(
        self,
        file_id: str,
        destino: Path,
        progreso: Progreso | None = None,
        cancelado=None,
    ) -> int:
        """Copia recursiva de una carpeta/archivo remoto a ``destino``.

        No toca la base de datos: sirve para arrastrar de la nube al equipo.
        """
        destino.mkdir(parents=True, exist_ok=True)
        return self._descargar_arbol(file_id, destino, progreso, cancelado)

    def _descargar_arbol(self, file_id: str, destino: Path, progreso, cancelado) -> int:
        if cancelado is not None and cancelado.is_set():
            return 0
        meta = self.obtener(file_id)
        if meta is None:
            return 0
        if meta.es_carpeta:
            escritos = 0
            for hijo in self.listar_hijos(file_id):
                escritos += self._descargar_arbol(
                    hijo.id, destino / nombre_seguro(hijo.name), progreso, cancelado
                )
            return escritos

        objetivo = ruta_unica(destino / nombre_seguro(meta.name))
        ext = meta.extension_exportacion
        if meta.es_nativo:
            if ext is None:
                log.info("Se omite %s: no hay exportación disponible", meta.name)
                return 0
            objetivo = ruta_unica(objetivo.with_suffix(ext))
            with objetivo.open("wb") as fh:
                self.exportar(meta.id, meta.mime_type, fh, progreso)
            return 1
        self.descargar(meta.id, objetivo, progreso)
        return 1
