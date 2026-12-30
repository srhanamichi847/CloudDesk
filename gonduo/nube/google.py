"""Adaptador de Google Drive sobre la interfaz común ``ClienteNube``.

Todo el tráfico HTTP de Google vive aquí: el motor y la interfaz nunca tocan
``service.files()`` directamente. Expone ``md5Checksum`` como hash de
contenido (``algoritmo_hash = "md5"``) y exporta los documentos nativos de
Google Workspace a formatos Office.
"""

from __future__ import annotations

import io
import logging
from pathlib import Path

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

from ..config import Config
from ..utils import (
    EXPORT_FORMATS,
    FOLDER_MIME,
    adivinar_mime,
)
from .base import (
    ArchivoRemoto,
    CambioRemoto,
    ClienteNube,
    LoteCambios,
    Progreso,
    notificar,
)

log = logging.getLogger("gonduo.drive")

# Campos que pedimos en TODAS las respuestas de metadata. Pedir campos
# explícitos reduce muchísimo el tamaño de las respuestas y acelera el sync.
CAMPOS_ARCHIVO = (
    "id, name, mimeType, md5Checksum, size, modifiedTime, "
    "parents, trashed, shortcutDetails"
)


class ClienteDrive(ClienteNube):
    """Operaciones de Google Drive usadas por el sincronizador."""

    proveedor = "google"
    etiqueta = "Google Drive"
    etiqueta_raiz = "Mi unidad"
    algoritmo_hash = "md5"
    soporta_exportacion = True

    def __init__(self, service, config: Config):
        self.service = service
        self.config = config

    # ------------------------------------------------------------------
    # Lectura
    # ------------------------------------------------------------------
    def obtener(self, file_id: str) -> ArchivoRemoto | None:
        try:
            data = (
                self.service.files()
                .get(fileId=file_id, fields=CAMPOS_ARCHIVO, supportsAllDrives=True)
                .execute()
            )
        except HttpError as exc:
            if exc.resp.status == 404:
                return None
            raise
        return ArchivoRemoto.desde_api(data)

    def listar_hijos(self, parent_id: str) -> list[ArchivoRemoto]:
        """Todos los hijos (paginado) de una carpeta, sin elementos en papelera."""
        consulta = f"'{parent_id}' in parents and trashed = false"
        resultado: list[ArchivoRemoto] = []
        page_token = None
        while True:
            resp = (
                self.service.files()
                .list(
                    q=consulta,
                    spaces="drive",
                    fields=f"nextPageToken, files({CAMPOS_ARCHIVO})",
                    pageToken=page_token,
                    pageSize=1000,
                    includeItemsFromAllDrives=True,
                    supportsAllDrives=True,
                )
                .execute()
            )
            resultado.extend(ArchivoRemoto.desde_api(f) for f in resp.get("files", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return resultado

    def raiz_id(self) -> str:
        """ID de la carpeta raíz («Mi unidad»).

        En Drive API **v3** ``about.get`` no expone ``rootId`` (era un campo de
        la v2): pedirlo devuelve ``400 Invalid field selection rootId`` y la
        cuenta quedaba «Sin conexión». En v3 el alias ``root`` identifica
        siempre la raíz, tanto en ``files.get(fileId="root")`` como en
        ``'root' in parents``.
        """
        try:
            datos = (
                self.service.files()
                .get(fileId="root", fields="id", supportsAllDrives=True)
                .execute()
            )
        except HttpError as exc:
            log.debug("No se pudo resolver la raíz de Drive (%s); uso 'root'", exc)
            return "root"
        return str(datos.get("id") or "root")

    def raiz(self) -> ArchivoRemoto:
        """Metadata de la carpeta raíz de Mi unidad (para breadcrumbs)."""
        datos = (
            self.service.files()
            .get(fileId="root", fields=CAMPOS_ARCHIVO, supportsAllDrives=True)
            .execute()
        )
        return ArchivoRemoto.desde_api(datos)

    def buscar(self, texto: str, limite: int = 50) -> list[ArchivoRemoto]:
        """Búsqueda simple por nombre (excluye la papelera)."""
        escapado = texto.replace("\\", "\\\\").replace("'", "\\'")
        consulta = f"name contains '{escapado}' and trashed = false"
        resp = (
            self.service.files()
            .list(
                q=consulta,
                spaces="drive",
                fields=f"files({CAMPOS_ARCHIVO})",
                pageSize=max(1, min(limite, 1000)),
                orderBy="modifiedTime desc",
                includeItemsFromAllDrives=True,
                supportsAllDrives=True,
            )
            .execute()
        )
        return [ArchivoRemoto.desde_api(f) for f in resp.get("files", [])]

    def enlaces(self, file_id: str) -> dict[str, str]:
        """URLs ``webViewLink`` / ``webContentLink`` de un archivo."""
        datos = (
            self.service.files()
            .get(fileId=file_id, fields="id, webViewLink, webContentLink")
            .execute()
        )
        return {
            "web": datos.get("webViewLink") or f"https://drive.google.com/file/d/{file_id}/view",
            "descarga": datos.get("webContentLink")
            or f"https://drive.google.com/uc?id={file_id}&export=download",
        }

    def cuota(self) -> dict:
        datos = self.service.about().get(fields="storageQuota,user").execute()
        return datos

    def info_usuario(self) -> dict:
        """Nombre, correo, foto y cuota normalizados para la interfaz."""
        datos = self.service.about().get(
            fields="user(displayName,emailAddress,photoLink), storageQuota"
        ).execute()
        usuario = datos.get("user", {}) or {}
        cuota = datos.get("storageQuota", {}) or {}
        return {
            "nombre": usuario.get("displayName") or "Cuenta de Google",
            "email": usuario.get("emailAddress") or "",
            "foto": usuario.get("photoLink"),
            "usado": int(cuota.get("usage") or 0),
            "limite": int(cuota.get("limit") or 0),
            "proveedor": "google",
        }

    # ------------------------------------------------------------------
    # Subida / actualización
    # ------------------------------------------------------------------
    def subir(
        self,
        ruta_local: Path,
        nombre: str,
        parent_id: str,
        file_id: str | None = None,
        mime: str | None = None,
        progreso: Progreso | None = None,
    ) -> ArchivoRemoto:
        """Crea (``file_id=None``) o actualiza un archivo en Drive."""
        mime = mime or adivinar_mime(ruta_local)
        total = ruta_local.stat().st_size if ruta_local.exists() else None
        media = MediaFileUpload(str(ruta_local), mimetype=mime, resumable=True, chunksize=8 << 20)

        if file_id is None:
            cuerpo = {"name": nombre, "parents": [parent_id]}
            peticion = self.service.files().create(
                body=cuerpo, media_body=media, fields=CAMPOS_ARCHIVO, supportsAllDrives=True
            )
        else:
            peticion = self.service.files().update(
                fileId=file_id, media_body=media, fields=CAMPOS_ARCHIVO, supportsAllDrives=True
            )

        respuesta = None
        hechos = 0
        while respuesta is None:
            estado, respuesta = peticion.next_chunk()
            if estado:
                hechos = int(estado.resumable_progress)
                notificar(progreso, hechos, total)
        notificar(progreso, total or hechos, total or hechos)
        return ArchivoRemoto.desde_api(respuesta)

    def renombrar(self, file_id: str, nuevo_nombre: str) -> ArchivoRemoto:
        data = (
            self.service.files()
            .update(fileId=file_id, body={"name": nuevo_nombre}, fields=CAMPOS_ARCHIVO)
            .execute()
        )
        return ArchivoRemoto.desde_api(data)

    def mover_remoto(self, file_id: str, nuevo_parent: str, antiguo_parent: str | None = None):
        kwargs = {"fileId": file_id, "addParents": nuevo_parent, "fields": CAMPOS_ARCHIVO}
        if antiguo_parent:
            kwargs["removeParents"] = antiguo_parent
        data = self.service.files().update(**kwargs).execute()
        return ArchivoRemoto.desde_api(data)

    # ------------------------------------------------------------------
    # Carpetas
    # ------------------------------------------------------------------
    def crear_carpeta(self, nombre: str, parent_id: str) -> str:
        cuerpo = {"name": nombre, "mimeType": FOLDER_MIME, "parents": [parent_id]}
        data = (
            self.service.files()
            .create(body=cuerpo, fields="id, name", supportsAllDrives=True)
            .execute()
        )
        return data["id"]

    # ------------------------------------------------------------------
    # Borrado
    # ------------------------------------------------------------------
    def borrar(self, file_id: str, a_papelera: bool = True) -> None:
        try:
            if a_papelera:
                self.service.files().update(
                    fileId=file_id, body={"trashed": True}, fields="id"
                ).execute()
            else:
                self.service.files().delete(fileId=file_id, supportsAllDrives=True).execute()
        except HttpError as exc:
            if exc.resp.status not in (404, 410):
                raise

    # ------------------------------------------------------------------
    # Descarga / exportación
    # ------------------------------------------------------------------
    def descargar(self, file_id: str, destino: Path, progreso: Progreso | None = None) -> None:
        """Descarga el binario de un archivo a ``destino``."""
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("wb") as fh:
            self.descargar_a_fichero(file_id, fh, progreso)

    def descargar_a_fichero(
        self, file_id: str, fh, progreso: Progreso | None = None
    ) -> None:
        """Descarga escribiendo en un descriptor abierto."""
        peticion = self.service.files().get_media(fileId=file_id)
        downloader = MediaIoBaseDownload(fh, peticion, chunksize=8 << 20)
        hecho = False
        while not hecho:
            estado, hecho = downloader.next_chunk()
            if estado:
                notificar(
                    progreso,
                    int(estado.resumable_progress),
                    int(estado.total_size) if estado.total_size else None,
                )

    def exportar(
        self,
        file_id: str,
        mime_origen: str,
        buffer: io.BufferedWriter,
        progreso: Progreso | None = None,
    ) -> None:
        """Exporta un archivo nativo de Google al formato Office equivalente."""
        formato = EXPORT_FORMATS.get(mime_origen)
        if not formato:
            raise ValueError(f"No hay formato de exportación para {mime_origen}")
        mime_destino, _ = formato
        peticion = self.service.files().export_media(fileId=file_id, mimeType=mime_destino)
        downloader = MediaIoBaseDownload(buffer, peticion, chunksize=8 << 20)
        hecho = False
        while not hecho:
            estado, hecho = downloader.next_chunk()
            if estado:
                notificar(
                    progreso,
                    int(estado.resumable_progress),
                    int(estado.total_size) if estado.total_size else None,
                )

    # ------------------------------------------------------------------
    # Cambios incrementales
    # ------------------------------------------------------------------
    def token_inicial(self) -> str:
        return self.service.changes().getStartPageToken().execute()["startPageToken"]

    def listar_cambios(self, page_token: str) -> LoteCambios:
        """Una página de cambios traducida a ``CambioRemoto``."""
        resp = (
            self.service.changes()
            .list(
                pageToken=page_token,
                spaces="drive",
                fields=(
                    "nextPageToken, newStartPageToken, "
                    f"changes(fileId, removed, file({CAMPOS_ARCHIVO}))"
                ),
                pageSize=1000,
                includeItemsFromAllDrives=True,
                supportsAllDrives=True,
            )
            .execute()
        )
        cambios: list[CambioRemoto] = []
        for cambio in resp.get("changes", []):
            file_id = cambio.get("fileId")
            if not file_id:
                continue
            if cambio.get("removed"):
                cambios.append(CambioRemoto(file_id=file_id, eliminado=True))
                continue
            datos = cambio.get("file")
            archivo = ArchivoRemoto.desde_api(datos) if datos else None
            cambios.append(CambioRemoto(file_id=file_id, eliminado=False, archivo=archivo))
        return LoteCambios(
            cambios=cambios,
            siguiente=resp.get("nextPageToken"),
            token_reinicio=resp.get("newStartPageToken"),
        )
