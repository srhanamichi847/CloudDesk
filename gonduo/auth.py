"""Autenticación OAuth 2.0 contra Google Drive.

Google **no** permite que una aplicación de escritorio pida usuario y
contraseña (ClientLogin se retiró). El flujo oficial es OAuth 2.0: la app abre
el navegador, tú autorizas con tu cuenta de Google y se guarda un *token* con
el que se renueva el acceso sin volver a pedir nada.

Este módulo ofrece tres puertas de entrada:

``autenticar(config)``
    Bloqueante y sencilla; la usa la CLI. Abre el navegador del sistema.

``credenciales_validas(config)``
    Silenciosa: solo lee el ``token.json`` (refrescándolo si hace falta).
    Nunca abre nada, así que es segura para llamar desde la interfaz gráfica.

``autenticar_interactivo(config, al_obtener_url=...)``
    Flujo controlado paso a paso. El llamante recibe la URL de autorización
    para mostrarla y la función espera el *callback* local hasta ``timeout``
    segundos. Es la que usa la GUI, que la ejecuta en un hilo de trabajo.
"""

from __future__ import annotations

import contextlib
import html
import logging
import threading
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httplib2
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_httplib2 import AuthorizedHttp
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

log = logging.getLogger("gonduo.auth")

# 'prompt=consent' garantiza que Google entregue un refresh_token nuevo.
PARAMETROS_AUTORIZACION = {"access_type": "offline", "prompt": "consent"}

PAGINA_OK = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>Autorización completada</title>
<style>
 html,body{height:100%;margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
   background:#f8fafc;color:#0f172a;display:grid;place-items:center}
 .caja{background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:40px 48px;
   box-shadow:0 10px 40px rgba(15,23,42,.08);text-align:center;max-width:420px}
 .ok{width:56px;height:56px;border-radius:50%;background:#e8f0fe;color:#1a73e8;
   display:grid;place-items:center;font-size:30px;margin:0 auto 18px}
 h1{font-size:20px;margin:0 0 8px}p{margin:0;color:#475569;font-size:14px;line-height:1.5}
</style></head><body><div class="caja"><div class="ok">&#10003;</div>
<h1>Autorización completada</h1>
<p>Ya puedes cerrar esta pestaña y volver a la aplicación.</p>
</div></body></html>"""

PAGINA_ERROR = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>No se pudo autorizar</title>
<style>
 html,body{height:100%;margin:0;font-family:system-ui,"Segoe UI",Roboto,sans-serif;
   background:#fef2f2;color:#0f172a;display:grid;place-items:center}
 .caja{background:#fff;border:1px solid #fecaca;border-radius:16px;padding:40px 48px;
   text-align:center;max-width:420px}h1{font-size:20px;margin:0 0 8px;color:#b91c1c}
 p{margin:0;color:#475569;font-size:14px;line-height:1.5}
</style></head><body><div class="caja"><h1>No se pudo autorizar</h1>
<p>__DETALLE__</p></div></body></html>"""


class AutenticacionError(RuntimeError):
    """Falta configuración, el usuario canceló o el token no sirve."""


class AutorizacionCancelada(AutenticacionError):
    """El usuario cerró el diálogo o se agotó el tiempo de espera."""


# ----------------------------------------------------------------------
# Credenciales en disco
# ----------------------------------------------------------------------
def credenciales_validas(config) -> Credentials | None:
    """Lee ``token.json`` y lo refresca si caducó. Nunca abre el navegador."""
    token_path: Path = config.token_file
    if not token_path.exists():
        return None
    try:
        creds = Credentials.from_authorized_user_file(str(token_path), list(config.scopes))
    except ValueError as exc:
        log.warning("Token inválido (%s); se pedirá autenticación de nuevo.", exc)
        return None

    if creds.valid:
        return creds
    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as exc:  # noqa: BLE001 - cualquier fallo => reautenticar
            log.warning("No se pudo refrescar el token (%s).", exc)
            return None
        _guardar_token(config, creds)
        return creds
    return None


def _guardar_token(config, creds: Credentials) -> None:
    token_path: Path = config.token_file
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    with contextlib.suppress(OSError):  # sistemas sin permisos POSIX
        token_path.chmod(0o600)
    log.info("Token guardado en %s", token_path)


def olvidar_sesion(config) -> None:
    """Borra el token guardado (equivale a 'cerrar sesión')."""
    Path(config.token_file).unlink(missing_ok=True)


def hay_cliente_oauth(config) -> bool:
    return Path(config.credentials_file).exists()


# ----------------------------------------------------------------------
# Flujo con servidor local controlado (el que usa la GUI)
# ----------------------------------------------------------------------
@dataclass
class _Captura:
    """Estado compartido entre el servidor HTTP y el hilo que espera."""

    codigo: str | None = None
    error: str | None = None
    descripcion: str | None = None
    evento: threading.Event = field(default_factory=threading.Event)


def _construir_handler(captura: _Captura) -> type[BaseHTTPRequestHandler]:
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):  # silencia el log de http.server
            pass

        def do_GET(self):  # noqa: N802 - API de BaseHTTPRequestHandler
            params = parse_qs(urlparse(self.path).query)
            if "code" in params:
                captura.codigo = params["code"][0]
                cuerpo, codigo = PAGINA_OK, 200
            elif "error" in params:
                captura.error = params["error"][0]
                captura.descripcion = (params.get("error_description") or [""])[0]
                detalle = html.escape(captura.descripcion or captura.error)
                cuerpo, codigo = PAGINA_ERROR.replace("__DETALLE__", detalle), 400
            else:
                cuerpo, codigo = (
                    PAGINA_ERROR.replace("__DETALLE__", "Respuesta inesperada."),
                    400,
                )
            try:
                datos = cuerpo.encode("utf-8")
                self.send_response(codigo)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)
            except Exception:  # noqa: BLE001 - si el navegador cerró, no importa
                pass
            captura.evento.set()

    return _Handler


def autenticar_interactivo(
    config,
    al_obtener_url: Callable[[str], None] | None = None,
    timeout: float = 300.0,
    cancelado: threading.Event | None = None,
    abrir_navegador: bool = True,
) -> Credentials:
    """Ejecuta el consentimiento OAuth y devuelve credenciales válidas.

    ``al_obtener_url`` recibe la URL que el usuario debe visitar. La función
    bloquea **solo el hilo que la llama** (la GUI la lanza en un hilo aparte).
    """
    creds_path: Path = config.credentials_file
    if not Path(creds_path).exists():
        raise AutenticacionError(
            f"No existe {creds_path}. Descarga el 'OAuth client ID' (tipo "
            "'Desktop app') desde Google Cloud Console y guárdalo ahí."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), list(config.scopes))

    captura = _Captura()
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _construir_handler(captura))
    servidor.daemon_threads = True
    servidor.timeout = 0.5
    puerto = servidor.server_address[1]
    flow.redirect_uri = f"http://127.0.0.1:{puerto}/"

    try:
        url, _ = flow.authorization_url(**PARAMETROS_AUTORIZACION)
        log.info("URL de autorización lista (puerto %s)", puerto)
        if al_obtener_url is not None:
            al_obtener_url(url)
        if abrir_navegador:
            try:
                webbrowser.open(url)
            except Exception:  # noqa: BLE001 - no es crítico
                log.debug("No se pudo abrir el navegador automáticamente.")

        limite = time.monotonic() + timeout
        while not captura.evento.is_set():
            if cancelado is not None and cancelado.is_set():
                raise AutorizacionCancelada("Autorización cancelada por el usuario.")
            if time.monotonic() > limite:
                raise AutorizacionCancelada(
                    "Se agotó el tiempo de espera (5 minutos) sin recibir la "
                    "autorización de Google."
                )
            servidor.handle_request()
    finally:
        servidor.server_close()

    if captura.error:
        detalle = captura.descripcion or captura.error
        raise AutenticacionError(f"Google devolvió un error: {detalle}")
    if not captura.codigo:
        raise AutorizacionCancelada("No se recibió ningún código de autorización.")

    flow.fetch_token(code=captura.codigo)
    creds = flow.credentials
    _guardar_token(config, creds)
    return creds


# ----------------------------------------------------------------------
# Atajos
# ----------------------------------------------------------------------
class _HttpSerializado:
    """Serializa las peticiones HTTP de googleapiclient entre hilos.

    ``httplib2`` guarda una única conexión TLS por host y **no** es seguro con
    varios hilos: la interfaz lista en un hilo, el motor sondea en otro y la
    cola de transferencias sube/descarga en un tercero. Al compartir el mismo
    servicio aparecían ``ssl.SSLError: [SSL: RECORD_LAYER_FAILURE]`` /
    ``internal error`` y la cuenta se mostraba «Sin conexión». Con este
    candado cada petición usa la conexión en exclusiva.
    """

    def __init__(self, interno) -> None:
        self._interno = interno
        self._candado = threading.RLock()

    def request(self, *args, **kwargs):
        with self._candado:
            return self._interno.request(*args, **kwargs)

    def __getattr__(self, nombre):
        return getattr(self._interno, nombre)


def crear_servicio(creds: Credentials):
    """Cliente de Drive con un transporte HTTP seguro entre hilos."""
    http = _HttpSerializado(AuthorizedHttp(creds, http=httplib2.Http()))
    return build("drive", "v3", http=http, cache_discovery=False)


def autenticar(config):
    """Cliente de Drive autenticado para la CLI (puede abrir el navegador)."""
    creds = credenciales_validas(config)
    if creds is None:
        log.info("No hay credenciales válidas; se iniciará el flujo OAuth.")
        creds = autenticar_interactivo(config)
    return crear_servicio(creds)


def info_usuario(servicio) -> dict:
    """Nombre, correo, foto y cuota de la cuenta conectada."""
    datos = servicio.about().get(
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
    }
