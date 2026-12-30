"""Servidor loopback mínimo para capturar el código OAuth de un navegador.

Lo comparten los flujos de autorización de escritorio (Google y Microsoft):
la app abre el navegador, el usuario autoriza, el proveedor redirige a
``http://127.0.0.1:<puerto>/?code=...`` y este servidor captura el código sin
depender de ``google_auth_oauthlib`` ni de MSAL.
"""

from __future__ import annotations

import html
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PAGINA_OK = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Autorización completada</title>
<style>
 body{font-family:system-ui,"Segoe UI",Roboto,sans-serif;background:#f8fafc;color:#0f172a;
 display:grid;place-items:center;height:100vh;margin:0}
 .caja{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:36px 44px;
 text-align:center;box-shadow:0 10px 40px rgba(15,23,42,.08);max-width:420px}
 h1{margin:0 0 8px;font-size:20px}p{margin:0;color:#475569;font-size:14px}
</style></head><body><div class="caja"><h1>Autorización completada</h1>
<p>Ya puedes cerrar esta pestaña y volver a Gonduo.</p></div></body></html>"""

PAGINA_ERROR = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>No se pudo autorizar</title>
<style>
 body{font-family:system-ui,"Segoe UI",Roboto,sans-serif;background:#fef2f2;color:#0f172a;
 display:grid;place-items:center;height:100vh;margin:0}
 .caja{background:#fff;border:1px solid #fecaca;border-radius:14px;padding:36px 44px;
 text-align:center;max-width:420px}
 h1{margin:0 0 8px;font-size:20px;color:#b91c1c}p{margin:0;color:#475569;font-size:14px}
</style></head><body><div class="caja"><h1>No se pudo autorizar</h1>
<p>__DETALLE__</p></div></body></html>"""


class ErrorAutorizacion(PermissionError):
    """El proveedor devolvió un error en el callback (p. ej. ``invalid_request``)."""

    def __init__(self, error: str, descripcion: str = "") -> None:
        self.error = error
        self.descripcion = descripcion
        super().__init__(f"El proveedor devolvió un error: {descripcion or error}")


@dataclass
class Captura:
    codigo: str | None = None
    error: str | None = None
    descripcion: str | None = None
    estado: str | None = None
    evento: threading.Event = field(default_factory=threading.Event)


def construir_handler(captura: Captura) -> type[BaseHTTPRequestHandler]:
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):  # silencia el log de http.server
            pass

        def do_GET(self):  # noqa: N802 - API de BaseHTTPRequestHandler
            params = parse_qs(urlparse(self.path).query)
            if "code" in params:
                captura.codigo = params["code"][0]
                captura.estado = (params.get("state") or [None])[0]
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


def crear_servidor() -> tuple[ThreadingHTTPServer, Captura]:
    captura = Captura()
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), construir_handler(captura))
    servidor.daemon_threads = True
    servidor.timeout = 0.5
    return servidor, captura


def esperar_codigo(
    servidor: ThreadingHTTPServer,
    captura: Captura,
    *,
    timeout: float,
    cancelado: threading.Event | None = None,
    mensaje_timeout: str = "Se agotó el tiempo de espera de autorización.",
) -> str:
    """Bloquea hasta recibir el código o agotar el tiempo. Devuelve el código."""
    limite = time.monotonic() + timeout
    try:
        while not captura.evento.is_set():
            if cancelado is not None and cancelado.is_set():
                raise TimeoutError("Autorización cancelada por el usuario.")
            if time.monotonic() > limite:
                raise TimeoutError(mensaje_timeout)
            servidor.handle_request()
    finally:
        servidor.server_close()

    if captura.error:
        raise ErrorAutorizacion(captura.error, captura.descripcion or "")
    if not captura.codigo:
        raise TimeoutError("No se recibió ningún código de autorización.")
    return captura.codigo
