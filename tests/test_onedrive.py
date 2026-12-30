"""Pruebas del adaptador de OneDrive (Graph API) y de OAuth de Microsoft.

No hay red: se inyecta una sesión falsa que imita ``requests.Session``.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import time
from pathlib import Path

import pytest

from gonduo.config import Config
from gonduo.nube import auth_onedrive as auth_ms
from gonduo.nube import onedrive
from gonduo.nube.base import ClienteNube
from gonduo.nube.onedrive import ClienteOneDrive, archivo_desde_graph
from gonduo.utils import FOLDER_MIME


class RespuestaFalsa:
    def __init__(self, status=200, json_data=None, content=b"", headers=None):
        self.status_code = status
        self._json = json_data
        self.content = content
        self.headers = headers or {}
        self.text = "" if json_data is None else json.dumps(json_data)

    def json(self):
        if self._json is None:
            raise ValueError("sin JSON")
        return self._json

    def iter_content(self, chunk_size=1024):
        for i in range(0, len(self.content), chunk_size):
            yield self.content[i : i + chunk_size]


class SesionFalsa:
    def __init__(self, manejador):
        self.manejador = manejador
        self.llamadas: list[tuple[str, str, dict]] = []

    def request(self, metodo, url, **kwargs):
        self.llamadas.append((metodo, url, kwargs))
        return self.manejador(metodo, url, kwargs)


def _item_archivo(fid="f1", nombre="informe.docx", sha1="AABBCC", size=10, padre="raiz"):
    return {
        "id": fid,
        "name": nombre,
        "size": size,
        "lastModifiedDateTime": "2024-05-01T10:00:00Z",
        "file": {
            "mimeType": "application/octet-stream",
            "hashes": {"sha1Hash": sha1},
        },
        "parentReference": {"id": padre},
        "webUrl": f"https://onedrive.live.com/?id={fid}",
    }


def _item_carpeta(fid="c1", nombre="Documentos", padre="raiz"):
    return {
        "id": fid,
        "name": nombre,
        "size": 0,
        "lastModifiedDateTime": "2024-05-01T10:00:00Z",
        "folder": {"childCount": 2},
        "parentReference": {"id": padre},
    }


def _cliente(sesion):
    return ClienteOneDrive(lambda recargar=False: "token-falso", sesion=sesion)


def test_interfaz_abstracta_no_instanciable() -> None:
    with pytest.raises(TypeError):
        ClienteNube()  # type: ignore[abstract]


def test_archivo_desde_graph_normaliza_sha1() -> None:
    archivo = archivo_desde_graph(_item_archivo(sha1="AABBCC"))
    assert archivo.md5 == "aabbcc"
    assert archivo.mime_type == "application/octet-stream"
    assert archivo.parents == ["raiz"]
    assert archivo.web_url.endswith("f1")

    carpeta = archivo_desde_graph(_item_carpeta())
    assert carpeta.es_carpeta
    assert carpeta.mime_type == FOLDER_MIME


def test_archivo_desde_graph_detecta_boveda_personal() -> None:
    # La bóveda personal (Personal Vault) de OneDrive viene como carpeta
    # cifrada: hay que marcarla para no intentar descargarla (Graph 404).
    item = {
        "id": "boveda-1",
        "name": "Almacén personal",
        "size": 0,
        "lastModifiedDateTime": "2024-05-01T10:00:00Z",
        "folder": {"childCount": 0},
        "specialFolder": {"name": "personalVault"},
        "parentReference": {"id": "raiz"},
    }
    archivo = archivo_desde_graph(item)
    assert archivo.es_boveda_personal
    assert archivo.es_carpeta

    # Red de seguridad: si specialFolder no llega, se detecta por el nombre.
    solo_nombre = archivo_desde_graph(
        {
            "id": "boveda-2",
            "name": "Personal Vault",
            "size": 0,
            "lastModifiedDateTime": "2024-05-01T10:00:00Z",
            "parentReference": {"id": "raiz"},
        }
    )
    assert solo_nombre.es_boveda_personal

    normal = archivo_desde_graph(_item_carpeta())
    assert not normal.es_boveda_personal


def test_raiz_y_listar_hijos_paginado() -> None:
    def manejador(metodo, url, kwargs):
        if url.endswith("/me/drive/root"):
            return RespuestaFalsa(200, {"id": "raiz"})
        if url.endswith("/me/drive/items/raiz/children") and "params" in kwargs:
            return RespuestaFalsa(
                200,
                {
                    "value": [_item_carpeta(), _item_archivo()],
                    "@odata.nextLink": "https://graph.microsoft.com/v1.0/me/drive/items/raiz/children?$skiptoken=2",
                },
            )
        if "$skiptoken=2" in url:
            return RespuestaFalsa(200, {"value": [_item_archivo(fid="f2", nombre="b.txt")]})
        raise AssertionError(f"URL inesperada: {metodo} {url}")

    sesion = SesionFalsa(manejador)
    cliente = _cliente(sesion)
    assert cliente.raiz_id() == "raiz"
    # Segunda llamada usa la caché de raíz.
    assert cliente.raiz_id() == "raiz"

    hijos = cliente.listar_hijos("raiz")
    assert [h.name for h in hijos] == ["Documentos", "informe.docx", "b.txt"]
    assert hijos[0].es_carpeta is True
    assert hijos[1].md5 == "aabbcc"
    assert hijos[1].parents == ["raiz"]
    # Cabecera Authorization presente y tipo de hash declarado.
    assert sesion.llamadas[0][2]["headers"]["Authorization"] == "Bearer token-falso"
    assert cliente.algoritmo_hash == "sha1"


def test_obtener_404_devuelve_none() -> None:
    sesion = SesionFalsa(lambda *_: RespuestaFalsa(404, {"error": {"message": "not found"}}))
    cliente = _cliente(sesion)
    assert cliente.obtener("desaparecido") is None


def test_subida_simple_con_progreso(tmp: Path) -> None:
    capturado = {}

    def manejador(metodo, url, kwargs):
        capturado["url"] = url
        capturado["data"] = kwargs.get("data")
        capturado["headers"] = kwargs.get("headers")
        return RespuestaFalsa(201, _item_archivo(fid="nuevo", sha1="CCDD"))

    sesion = SesionFalsa(manejador)
    cliente = _cliente(sesion)
    ruta = tmp / "informe.docx"
    ruta.write_bytes(b"contenido!")
    eventos = []
    archivo = cliente.subir(
        ruta,
        "informe.docx",
        "raiz",
        mime="application/octet-stream",
        progreso=lambda h, t: eventos.append((h, t)),
    )

    assert archivo.id == "nuevo"
    assert archivo.md5 == "ccdd"
    assert capturado["url"].endswith("/me/drive/items/raiz:/informe.docx:/content")
    assert capturado["data"] == b"contenido!"
    assert eventos == [(10, 10)]
    assert capturado["headers"]["Content-Type"] == "application/octet-stream"


def test_subida_por_sesion_para_archivos_grandes(tmp: Path, monkeypatch) -> None:
    monkeypatch.setattr(onedrive, "LIMITE_SIMPLE", 4)
    monkeypatch.setattr(onedrive, "BLOQUE_SESION", 8)
    ruta = tmp / "grande.bin"
    ruta.write_bytes(bytes(range(20)))
    rangos: list[str] = []

    def manejador(metodo, url, kwargs):
        if metodo == "POST" and url.endswith("/createUploadSession"):
            return RespuestaFalsa(200, {"uploadUrl": "https://upload.example/sesion"})
        if metodo == "PUT" and url == "https://upload.example/sesion":
            rangos.append(kwargs["headers"]["Content-Range"])
            if len(rangos) < 3:
                return RespuestaFalsa(202, {"nextExpectedRanges": ["x"]})
            return RespuestaFalsa(201, _item_archivo(fid="grande", sha1="EEFF", size=20))
        raise AssertionError(f"Inesperado: {metodo} {url}")

    cliente = _cliente(SesionFalsa(manejador))
    eventos = []
    archivo = cliente.subir(
        ruta, "grande.bin", "raiz", progreso=lambda h, t: eventos.append((h, t))
    )
    assert archivo.id == "grande"
    assert rangos == ["bytes 0-7/20", "bytes 8-15/20", "bytes 16-19/20"]
    assert eventos[-1] == (20, 20)


def test_delta_paginado_y_eliminados() -> None:
    def manejador(metodo, url, kwargs):
        if url.endswith("/me/drive/root/delta"):
            return RespuestaFalsa(
                200,
                {
                    "value": [
                        {"id": "raiz", "name": "OneDrive", "root": {}, "folder": {}},
                        _item_archivo(fid="f1"),
                        {"id": "f9", "deleted": {"state": "deleted"}},
                    ],
                    "@odata.nextLink": "https://graph.microsoft.com/v1.0/me/drive/root/delta?$skiptoken=abc",
                },
            )
        if "$skiptoken=abc" in url:
            return RespuestaFalsa(
                200,
                {
                    "value": [_item_archivo(fid="f2", nombre="b.txt")],
                    "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/drive/root/delta?$deltatoken=zzz",
                },
            )
        if "$deltatoken=zzz" in url:
            return RespuestaFalsa(200, {"value": []})
        raise AssertionError(f"URL inesperada: {url}")

    cliente = _cliente(SesionFalsa(manejador))
    assert cliente.token_inicial() == onedrive.TOKEN_INICIAL

    lote1 = cliente.listar_cambios(cliente.token_inicial())
    # El elemento raíz se descarta.
    assert [c.file_id for c in lote1.cambios] == ["f1", "f9"]
    assert lote1.cambios[0].eliminado is False
    assert lote1.cambios[0].archivo.parents == ["raiz"]
    assert lote1.cambios[1].eliminado is True
    assert lote1.siguiente.endswith("$skiptoken=abc")
    assert lote1.token_reinicio is None

    lote2 = cliente.listar_cambios(lote1.siguiente)
    assert [c.file_id for c in lote2.cambios] == ["f2"]
    assert lote2.siguiente is None
    assert lote2.token_reinicio.endswith("$deltatoken=zzz")

    lote3 = cliente.listar_cambios(lote2.token_reinicio)
    assert lote3.cambios == []


def test_descarga_streaming_y_progreso() -> None:
    def manejador(metodo, url, kwargs):
        assert url.endswith("/me/drive/items/f1/content")
        return RespuestaFalsa(
            200, content=b"abcdefghij", headers={"Content-Length": "10"}
        )

    cliente = _cliente(SesionFalsa(manejador))
    buffer = io.BytesIO()
    eventos = []
    cliente.descargar_a_fichero("f1", buffer, progreso=lambda h, t: eventos.append((h, t)))
    assert buffer.getvalue() == b"abcdefghij"
    assert eventos[-1] == (10, 10)


def test_operaciones_de_estructura() -> None:
    def manejador(metodo, url, kwargs):
        if metodo == "POST" and url.endswith("/me/drive/items/raiz/children"):
            assert kwargs["json"]["folder"] == {}
            assert kwargs["json"]["name"] == "Nueva"
            return RespuestaFalsa(201, {"id": "c-nueva"})
        if metodo == "PATCH" and url.endswith("/me/drive/items/f1"):
            return RespuestaFalsa(200, _item_archivo(fid="f1", nombre="otro.docx"))
        if metodo == "DELETE" and url.endswith("/me/drive/items/f1"):
            return RespuestaFalsa(404, {"error": {"message": "gone"}})
        if url.endswith("/me/drive/items/f1") and metodo == "GET":
            return RespuestaFalsa(200, _item_archivo(fid="f1"))
        raise AssertionError(f"Inesperado: {metodo} {url}")

    cliente = _cliente(SesionFalsa(manejador))
    assert cliente.crear_carpeta("Nueva", "raiz") == "c-nueva"
    renombrado = cliente.renombrar("f1", "otro.docx")
    assert renombrado.name == "otro.docx"
    cliente.borrar("f1")  # 404 tolerado
    enlaces = cliente.enlaces("f1")
    assert enlaces["web"].endswith("f1")


def test_info_usuario() -> None:
    def manejador(metodo, url, kwargs):
        if url.endswith("/me"):
            return RespuestaFalsa(
                200, {"displayName": "Ana", "userPrincipalName": "ana@outlook.com"}
            )
        if url.endswith("/me/drive"):
            return RespuestaFalsa(
                200, {"quota": {"used": 100, "total": 1000}, "driveType": "personal"}
            )
        raise AssertionError(url)

    info = _cliente(SesionFalsa(manejador)).info_usuario()
    assert info == {
        "nombre": "Ana",
        "email": "ana@outlook.com",
        "foto": None,
        "usado": 100,
        "limite": 1000,
        "proveedor": "onedrive",
    }


# ----------------------------------------------------------------------
# OAuth de Microsoft
# ----------------------------------------------------------------------
class SesionAuthFalsa:
    def __init__(self, respuesta):
        self.respuesta = respuesta
        self.llamadas: list[dict] = []

    def post(self, url, data=None, headers=None, timeout=None):
        self.llamadas.append({"url": url, "data": data, "headers": headers})
        return self.respuesta


def test_pkce_y_url_autorizacion() -> None:
    verifier, challenge = auth_ms._pkce()
    esperado = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    assert challenge == esperado
    url = auth_ms.url_autorizacion("cid", "http://localhost:1234/", challenge, "st")
    assert "client_id=cid" in url
    assert "code_challenge_method=S256" in url
    assert "response_type=code" in url
    assert "Files.ReadWrite" in url


def test_intercambiar_codigo_y_refresco(tmp: Path) -> None:
    config = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    config.credentials_file.parent.mkdir(parents=True, exist_ok=True)
    config.credentials_file.write_text(json.dumps({"client_id": "cid"}), encoding="utf-8")

    sesion = SesionAuthFalsa(
        RespuestaFalsa(
            200,
            {"access_token": "at1", "refresh_token": "rt1", "expires_in": 3600},
        )
    )
    token = auth_ms.intercambiar_codigo("cid", "code", "http://localhost:1/", "ver", sesion=sesion)
    assert token["access_token"] == "at1"
    assert token["refresh_token"] == "rt1"
    assert token["expires_at"] > time.time()
    assert sesion.llamadas[0]["data"]["grant_type"] == "authorization_code"
    assert sesion.llamadas[0]["data"]["code_verifier"] == "ver"

    # Token caducado: se refresca y se guarda en disco con permisos 0600.
    caducado = dict(token, expires_at=time.time() - 10)
    config.token_file.parent.mkdir(parents=True, exist_ok=True)
    config.token_file.write_text(json.dumps(caducado), encoding="utf-8")
    sesion2 = SesionAuthFalsa(
        RespuestaFalsa(200, {"access_token": "at2", "refresh_token": "rt2", "expires_in": 3600})
    )
    assert auth_ms.obtener_access_token(config, sesion=sesion2) == "at2"
    assert sesion2.llamadas[0]["data"]["grant_type"] == "refresh_token"
    guardado = json.loads(config.token_file.read_text(encoding="utf-8"))
    assert guardado["access_token"] == "at2"
    assert (config.token_file.stat().st_mode & 0o777) == 0o600

    # Token vigente: no se llama a la red.
    sesion3 = SesionAuthFalsa(RespuestaFalsa(500))
    assert auth_ms.obtener_access_token(config, sesion=sesion3) == "at2"
    assert sesion3.llamadas == []
    assert auth_ms.credenciales_validas(config, sesion=sesion3) is True


def test_cliente_id_faltante(tmp: Path) -> None:
    config = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    with pytest.raises(auth_ms.AutenticacionMSError):
        auth_ms.cliente_id(config)


def test_autoridad_comun_por_defecto_y_alternativa() -> None:
    """/common sirve para cuentas personales y corporativas; /consumers es la alternativa."""
    verifier, challenge = auth_ms._pkce()
    url = auth_ms.url_autorizacion("cid", "http://localhost:1234/", challenge, "st")
    assert url.startswith("https://login.microsoftonline.com/common/oauth2/v2.0/authorize?")
    assert "/consumers/" not in url

    url_consumers = auth_ms.url_autorizacion(
        "cid",
        "http://localhost:1234/",
        challenge,
        "st",
        autoridad=auth_ms.AUTORIDAD_CONSUMERS,
    )
    assert "/consumers/oauth2/v2.0/authorize?" in url_consumers

    # El endpoint de token acompaña a la autoridad elegida.
    assert auth_ms._parece_problema_de_audiencia(
        "The request is not valid for the application's 'userAudience' configuration."
    )
    assert not auth_ms._parece_problema_de_audiencia("invalid_client")


def test_autenticar_reintenta_con_otra_autoridad(tmp: Path, monkeypatch) -> None:
    """Si Microsoft rechaza la audiencia, se prueba la siguiente autoridad."""
    config = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    config.credentials_file.parent.mkdir(parents=True, exist_ok=True)
    config.credentials_file.write_text(json.dumps({"client_id": "cid"}), encoding="utf-8")

    intentos: list[str] = []

    def falso(_config, _identificador, autoridad, **_kwargs):
        intentos.append(autoridad)
        if len(intentos) == 1:
            raise auth_ms._AutoridadIncompatible(
                "The request is not valid for the application's 'userAudience' configuration."
            )
        return {"access_token": "at", "refresh_token": "rt", "authority": autoridad}

    monkeypatch.setattr(auth_ms, "_autenticar_con_autoridad", falso)
    token = auth_ms.autenticar_interactivo(config)
    assert intentos == [auth_ms.AUTORIDAD_COMUN, auth_ms.AUTORIDAD_CONSUMERS]
    assert token["authority"] == auth_ms.AUTORIDAD_CONSUMERS
    # La autoridad que funcionó queda recordada para el siguiente login.
    assert auth_ms.autoridad_preferida(config) == auth_ms.AUTORIDAD_CONSUMERS
    assert json.loads(config.credentials_file.read_text(encoding="utf-8"))["client_id"] == "cid"


def test_pagina_error_del_callback_no_rompe(tmp: Path) -> None:
    """La página de error debe renderizarse (el CSS con llaves rompía format)."""
    import threading
    import urllib.request

    from gonduo.nube import oauth_local

    servidor, captura = oauth_local.crear_servidor()
    puerto = servidor.server_address[1]
    hilo = threading.Thread(target=servidor.handle_request, daemon=True)
    hilo.start()
    try:
        url = f"http://127.0.0.1:{puerto}/?error=invalid_request&error_description=Audiencia%20invalida"
        with urllib.request.urlopen(url, timeout=5) as resp:  # noqa: S310 - loopback local
            cuerpo = resp.read().decode("utf-8")
            assert resp.status == 400
    except urllib.error.HTTPError as exc:
        cuerpo = exc.read().decode("utf-8")
        assert exc.code == 400
    finally:
        hilo.join(timeout=5)
        servidor.server_close()

    assert "No se pudo autorizar" in cuerpo
    assert "Audiencia invalida" in cuerpo
    assert "{detalle}" not in cuerpo
    assert captura.error == "invalid_request"
    assert captura.descripcion == "Audiencia invalida"
