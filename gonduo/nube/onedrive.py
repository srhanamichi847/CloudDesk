"""Adaptador de OneDrive sobre la interfaz común ``ClienteNube``.

Habla con Microsoft Graph v1.0:

* Listado: ``GET /me/drive/items/{id}/children`` (paginado con ``@odata.nextLink``).
* Cambios incrementales: *delta queries* (``/me/drive/root/delta``), donde el
  token persistido es el ``@odata.deltaLink`` de la última página.
* Subida: PUT directo (≤ 4 MiB) o *upload session* por rangos con progreso.
* Hash de contenido: ``file.hashes.sha1Hash`` (OneDrive lo expone en
  hexadecimal; se normaliza a minúsculas para comparar con ``hashlib.sha1``).
  Si la cuenta no lo expone, el motor usa la huella ``size + lastModifiedDateTime``.

Toda la E/S pasa por ``sesion.request(...)`` para poder inyectar una sesión
falsa en las pruebas unitarias sin tocar la red.
"""

from __future__ import annotations

import logging
import unicodedata
from pathlib import Path
from urllib.parse import quote

import requests

from ..utils import FOLDER_MIME, adivinar_mime
from .base import (
    ArchivoRemoto,
    CambioRemoto,
    ClienteNube,
    ErrorNube,
    LoteCambios,
    Progreso,
    notificar,
)

log = logging.getLogger("gonduo.nube.onedrive")

GRAPH = "https://graph.microsoft.com/v1.0"
TOKEN_INICIAL = "@delta:inicio"
LIMITE_SIMPLE = 4 << 20          # 4 MiB: a partir de aquí, upload session
BLOQUE_SESION = 10 << 20         # múltiplo de 320 KiB recomendado por Microsoft
SELECCION_ITEM = (
    "id,name,size,lastModifiedDateTime,folder,file,specialFolder/name,parentReference,deleted,root,webUrl"
)
SELECCION_DELTA = SELECCION_ITEM


def _q(valor: str) -> str:
    return quote(valor, safe="")


#: Nombres localizados con los que OneDrive expone la bóveda personal
#: (Personal Vault), ya sin acentos ni mayúsculas. Solo se usan como red de
#: seguridad cuando ``specialFolder`` no llega en la respuesta.
NOMBRES_BOVEDA = {
    "personal vault",
    "almacen personal",
    "cofre pessoal",
    "coffre-fort personnel",
    "personlicher tresor",
    "cassaforte personale",
    "persoonlijke kluis",
}


def _nombre_boveda(nombre: str) -> bool:
    """¿El nombre corresponde a la bóveda personal de OneDrive?"""
    normalizado = (
        unicodedata.normalize("NFKD", nombre)
        .encode("ascii", "ignore")
        .decode()
        .lower()
    )
    return normalizado in NOMBRES_BOVEDA


def archivo_desde_graph(item: dict, padre: str | None = None) -> ArchivoRemoto:
    """Traduce un ``driveItem`` de Graph a ``ArchivoRemoto`` neutro."""
    es_carpeta = "folder" in item and item.get("folder") is not None
    especial = item.get("specialFolder")
    if isinstance(especial, dict):
        especial = especial.get("name")
    if not especial and _nombre_boveda(item.get("name") or ""):
        especial = "personalVault"
    facet_file = item.get("file") or {}
    hashes = facet_file.get("hashes") or {}
    sha1 = hashes.get("sha1Hash")
    hash_contenido = sha1.lower() if isinstance(sha1, str) and sha1 else None
    mime = (
        FOLDER_MIME
        if es_carpeta
        else (facet_file.get("mimeType") or "application/octet-stream")
    )
    padre_ref = item.get("parentReference") or {}
    if padre_ref.get("id"):
        padres = [padre_ref["id"]]
    elif padre:
        padres = [padre]
    else:
        padres = []
    size = item.get("size")
    return ArchivoRemoto(
        id=item["id"],
        name=item.get("name") or "sin-nombre",
        mime_type=mime,
        md5=hash_contenido,
        size=int(size) if size is not None else None,
        modified_time=item.get("lastModifiedDateTime"),
        parents=padres,
        trashed=bool(item.get("deleted")),
        special_folder=especial,
        web_url=item.get("webUrl"),
    )


class ClienteOneDrive(ClienteNube):
    """Operaciones de OneDrive usadas por el motor y la interfaz."""

    proveedor = "onedrive"
    etiqueta = "OneDrive"
    etiqueta_raiz = "OneDrive"
    algoritmo_hash = "sha1"
    soporta_exportacion = False

    def __init__(
        self,
        obtener_token,
        sesion: requests.Session | None = None,
        *,
        renovar_token=None,
        base: str = GRAPH,
    ) -> None:
        #: callable(recargar: bool = False) -> access_token
        self._obtener_token = obtener_token
        self._renovar_token = renovar_token or (lambda: obtener_token(True))
        self.sesion = sesion if sesion is not None else requests.Session()
        self.base = base.rstrip("/")
        self._raiz: str | None = None

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------
    def _url(self, ruta: str) -> str:
        if ruta.startswith("http://") or ruta.startswith("https://"):
            return ruta
        return f"{self.base}{ruta}"

    def _peticion(self, metodo: str, ruta: str, *, permitir_404: bool = False, **kwargs):
        url = self._url(ruta)
        timeout = kwargs.pop("timeout", 60)
        cabeceras = dict(kwargs.pop("headers", None) or {})
        resp = None
        for intento in (0, 1):
            try:
                token = self._renovar_token() if intento else self._obtener_token()
            except TypeError:
                token = self._obtener_token()
            cabeceras["Authorization"] = f"Bearer {token}"
            resp = self.sesion.request(metodo, url, headers=cabeceras, timeout=timeout, **kwargs)
            if resp.status_code == 401 and intento == 0:
                continue
            break
        assert resp is not None
        if resp.status_code == 404 and permitir_404:
            return None
        if resp.status_code >= 400:
            detalle = ""
            try:
                cuerpo = resp.json()
                error = cuerpo.get("error") if isinstance(cuerpo, dict) else None
                if isinstance(error, dict):
                    detalle = error.get("message") or ""
                elif error:
                    detalle = str(error)
            except Exception:  # noqa: BLE001
                detalle = getattr(resp, "text", "") or ""
            raise ErrorNube(f"Graph {resp.status_code}: {detalle}", estado=resp.status_code)
        return resp

    # ------------------------------------------------------------------
    # Lectura
    # ------------------------------------------------------------------
    def raiz_id(self) -> str:
        if self._raiz is None:
            resp = self._peticion("GET", "/me/drive/root", params={"$select": "id"})
            self._raiz = str(resp.json()["id"])
        return self._raiz

    def obtener(self, file_id: str) -> ArchivoRemoto | None:
        resp = self._peticion(
            "GET",
            f"/me/drive/items/{_q(file_id)}",
            params={"$select": SELECCION_ITEM},
            permitir_404=True,
        )
        if resp is None:
            return None
        return archivo_desde_graph(resp.json())

    def listar_hijos(self, parent_id: str) -> list[ArchivoRemoto]:
        url: str | None = f"/me/drive/items/{_q(parent_id)}/children"
        params: dict | None = {"$select": SELECCION_ITEM, "$top": "200"}
        resultado: list[ArchivoRemoto] = []
        while url:
            resp = self._peticion("GET", url, params=params)
            datos = resp.json()
            for item in datos.get("value", []):
                if item.get("root") is not None:
                    continue
                resultado.append(archivo_desde_graph(item, padre=parent_id))
            url = datos.get("@odata.nextLink")
            params = None
        return resultado

    def buscar(self, texto: str, limite: int = 50) -> list[ArchivoRemoto]:
        resp = self._peticion(
            "GET",
            f"/me/drive/root/search(q='{_q(texto)}')",
            params={"$select": SELECCION_ITEM, "$top": str(max(1, min(limite, 200)))},
        )
        return [
            archivo_desde_graph(item)
            for item in resp.json().get("value", [])
            if item.get("root") is None
        ]

    def enlaces(self, file_id: str) -> dict[str, str]:
        meta = self.obtener(file_id)
        web = (meta.web_url if meta else None) or f"https://onedrive.live.com/?id={file_id}"
        return {
            "web": web,
            "descarga": f"{self.base}/me/drive/items/{_q(file_id)}/content",
        }

    def info_usuario(self) -> dict:
        usuario = self._peticion(
            "GET", "/me", params={"$select": "displayName,userPrincipalName,mail"}
        ).json()
        drive = self._peticion("GET", "/me/drive", params={"$select": "quota,driveType"}).json()
        cuota = drive.get("quota") or {}
        return {
            "nombre": usuario.get("displayName") or "Cuenta de Microsoft",
            "email": usuario.get("mail") or usuario.get("userPrincipalName") or "",
            "foto": None,
            "usado": int(cuota.get("used") or 0),
            "limite": int(cuota.get("total") or 0),
            "proveedor": "onedrive",
        }

    # ------------------------------------------------------------------
    # Mutaciones
    # ------------------------------------------------------------------
    def crear_carpeta(self, nombre: str, parent_id: str) -> str:
        resp = self._peticion(
            "POST",
            f"/me/drive/items/{_q(parent_id)}/children",
            json={
                "name": nombre,
                "folder": {},
                "@microsoft.graph.conflictBehavior": "rename",
            },
        )
        return str(resp.json()["id"])

    def renombrar(self, file_id: str, nuevo_nombre: str) -> ArchivoRemoto:
        resp = self._peticion(
            "PATCH", f"/me/drive/items/{_q(file_id)}", json={"name": nuevo_nombre}
        )
        return archivo_desde_graph(resp.json())

    def mover_remoto(
        self, file_id: str, nuevo_parent: str, antiguo_parent: str | None = None
    ) -> ArchivoRemoto:
        resp = self._peticion(
            "PATCH",
            f"/me/drive/items/{_q(file_id)}",
            json={"parentReference": {"id": nuevo_parent}},
        )
        return archivo_desde_graph(resp.json())

    def borrar(self, file_id: str, a_papelera: bool = True) -> None:
        # ``DELETE`` en OneDrive mueve a la papelera de reciclaje (30 días).
        # El borrado permanente no está disponible en todas las cuentas, así
        # que ``a_papelera=False`` mantiene la misma llamada.
        self._peticion("DELETE", f"/me/drive/items/{_q(file_id)}", permitir_404=True)

    def subir(
        self,
        ruta_local: Path,
        nombre: str,
        parent_id: str,
        file_id: str | None = None,
        mime: str | None = None,
        progreso: Progreso | None = None,
    ) -> ArchivoRemoto:
        ruta_local = Path(ruta_local)
        mime = mime or adivinar_mime(ruta_local)
        total = ruta_local.stat().st_size
        if total <= LIMITE_SIMPLE:
            datos = ruta_local.read_bytes()
            if file_id is None:
                url = f"/me/drive/items/{_q(parent_id)}:/{_q(nombre)}:/content"
            else:
                url = f"/me/drive/items/{_q(file_id)}/content"
            resp = self._peticion(
                "PUT", url, data=datos, headers={"Content-Type": mime}, timeout=120
            )
            notificar(progreso, total, total)
            return archivo_desde_graph(resp.json())
        return self._subir_por_sesion(ruta_local, nombre, parent_id, file_id, progreso)

    def _subir_por_sesion(
        self,
        ruta_local: Path,
        nombre: str,
        parent_id: str,
        file_id: str | None,
        progreso: Progreso | None,
    ) -> ArchivoRemoto:
        if file_id is None:
            url_sesion = f"/me/drive/items/{_q(parent_id)}:/{_q(nombre)}:/createUploadSession"
        else:
            url_sesion = f"/me/drive/items/{_q(file_id)}/createUploadSession"
        resp = self._peticion(
            "POST",
            url_sesion,
            json={
                "item": {
                    "@microsoft.graph.conflictBehavior": "replace",
                    "name": nombre,
                }
            },
        )
        url_carga = resp.json()["uploadUrl"]
        total = ruta_local.stat().st_size
        enviado = 0
        with ruta_local.open("rb") as fh:
            while enviado < total:
                bloque = fh.read(BLOQUE_SESION)
                if not bloque:
                    break
                fin = enviado + len(bloque) - 1
                resp = self.sesion.request(
                    "PUT",
                    url_carga,
                    data=bloque,
                    headers={
                        "Content-Length": str(len(bloque)),
                        "Content-Range": f"bytes {enviado}-{fin}/{total}",
                    },
                    timeout=300,
                )
                if resp.status_code >= 400:
                    raise ErrorNube(
                        f"Graph {resp.status_code}: fallo en la sesión de carga",
                        estado=resp.status_code,
                    )
                enviado = fin + 1
                notificar(progreso, enviado, total)
                if resp.status_code in (200, 201):
                    return archivo_desde_graph(resp.json())
        raise ErrorNube("La sesión de carga terminó sin respuesta final")

    # ------------------------------------------------------------------
    # Contenido
    # ------------------------------------------------------------------
    def descargar(self, file_id: str, destino: Path, progreso: Progreso | None = None) -> None:
        destino = Path(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("wb") as fh:
            self.descargar_a_fichero(file_id, fh, progreso)

    def descargar_a_fichero(
        self, file_id: str, fh, progreso: Progreso | None = None
    ) -> None:
        resp = self._peticion(
            "GET", f"/me/drive/items/{_q(file_id)}/content", stream=True, timeout=300
        )
        total = None
        cabeceras = getattr(resp, "headers", None) or {}
        largo = cabeceras.get("Content-Length") or cabeceras.get("content-length")
        if largo:
            try:
                total = int(largo)
            except (TypeError, ValueError):
                total = None
        hechos = 0
        for bloque in resp.iter_content(chunk_size=1 << 20):
            if not bloque:
                continue
            fh.write(bloque)
            hechos += len(bloque)
            notificar(progreso, hechos, total)
        notificar(progreso, total or hechos, total or hechos)

    # ------------------------------------------------------------------
    # Cambios incrementales (delta queries)
    # ------------------------------------------------------------------
    def token_inicial(self) -> str:
        return TOKEN_INICIAL

    def listar_cambios(self, token: str) -> LoteCambios:
        if token == TOKEN_INICIAL:
            url: str = "/me/drive/root/delta"
            params: dict | None = {"$select": SELECCION_DELTA}
        else:
            url = token
            params = None
        resp = self._peticion("GET", url, params=params)
        datos = resp.json()
        cambios: list[CambioRemoto] = []
        for item in datos.get("value", []):
            file_id = item.get("id")
            if not file_id:
                continue
            if item.get("root") is not None:
                continue
            if "deleted" in item:
                cambios.append(CambioRemoto(file_id=str(file_id), eliminado=True))
                continue
            cambios.append(
                CambioRemoto(
                    file_id=str(file_id),
                    eliminado=False,
                    archivo=archivo_desde_graph(item),
                )
            )
        return LoteCambios(
            cambios=cambios,
            siguiente=datos.get("@odata.nextLink"),
            token_reinicio=datos.get("@odata.deltaLink"),
        )
