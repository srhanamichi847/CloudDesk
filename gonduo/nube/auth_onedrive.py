"""OAuth 2.0 (authorization code + PKCE) para Microsoft Graph / OneDrive.

El flujo es el recomendado para aplicaciones de escritorio públicas:
- No hay *client secret* (no se puede esconder en un cliente de escritorio).
- PKCE protege el intercambio del código.
- El token se guarda aislado en ``config.token_file`` (0600), dentro del
  perfil del usuario y, bajo Flatpak, dentro de ``~/.var/app/<id>``.

Requisitos en Azure (ver README): registrar una app con
"Allow public client flows" activo y añadir ``http://localhost`` como URI de
redirección. El formulario «Agregar URI de redireccionamiento» del portal
rechaza las direcciones ``http://`` de loopback («Debe ser un URI válido»): hay
que añadirlo en el **manifiesto**, dentro de ``publicClient``:
``"redirectUris": ["http://localhost"]`` (en manifiestos antiguos aparece
como ``replyUrlsWithType``); Microsoft ignora el puerto en ``localhost``.
El ``client_id`` se guarda en ``credentials.json`` como
``{"client_id": "..."}``.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import logging
import secrets
import threading
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlencode

import requests

from . import oauth_local

log = logging.getLogger("gonduo.auth_ms")

AUTORIDAD_CONSUMERS = "https://login.microsoftonline.com/consumers/oauth2/v2.0"
AUTORIDAD_COMUN = "https://login.microsoftonline.com/common/oauth2/v2.0"
#: Orden de intento. ``/common`` admite cuentas personales **y** cuentas de
#: trabajo o centro educativo (apps registradas con «Cualquier inquilino de
#: Entra ID + cuentas personales de Microsoft»). ``/consumers`` es la
#: alternativa para registros hechos solo con «Solo cuentas personales».
AUTORIDADES: tuple[str, ...] = (AUTORIDAD_COMUN, AUTORIDAD_CONSUMERS)
AUTORIDAD = AUTORIDADES[0]
AUTHORIZE_URL = f"{AUTORIDAD}/authorize"
TOKEN_URL = f"{AUTORIDAD}/token"
#: Pistas en el ``error_description`` de Microsoft que indican que la audiencia
#: de la app no encaja con ese endpoint y hay que probar la otra autoridad.
_PISTAS_AUDIENCIA = (
    "useraudience",
    "user audience",
    "must be configured with",
    "aadsts50020",
    "aadsts50059",
    "aadsts50194",
)
#: Permisos delegados: leer/escribir archivos, refresco y perfil básico.
SCOPES_MS: tuple[str, ...] = ("Files.ReadWrite", "offline_access", "User.Read")
MARGEN_EXPIRACION = 120.0


class AutenticacionMSError(RuntimeError):
    """Falta el client_id, el usuario canceló o el token no es válido."""


class _AutoridadIncompatible(Exception):
    """La audiencia de la app no coincide con el endpoint probado."""

    def __init__(self, detalle: str) -> None:
        super().__init__(detalle)
        self.detalle = detalle


def _parece_problema_de_audiencia(detalle: str) -> bool:
    texto = (detalle or "").lower()
    return any(pista in texto for pista in _PISTAS_AUDIENCIA)


def _sesion(sesion: requests.Session | None) -> requests.Session:
    return sesion if sesion is not None else requests.Session()


def _leer_credenciales(config) -> dict:
    """Contenido de ``credentials.json`` (o ``{}`` si no existe o está roto)."""
    ruta = Path(config.credentials_file)
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def autoridad_preferida(config) -> str | None:
    """Autoridad que funcionó la última vez (se guarda junto al ``client_id``)."""
    guardada = _leer_credenciales(config).get("authority")
    return guardada if guardada in AUTORIDADES else None


def _recordar_autoridad(config, autoridad: str) -> None:
    """Guarda la autoridad válida para no volver a fallar en el siguiente login."""
    datos = _leer_credenciales(config)
    if datos.get("authority") == autoridad:
        return
    datos["authority"] = autoridad
    ruta = Path(config.credentials_file)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(
        json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    with contextlib.suppress(OSError):
        ruta.chmod(0o600)


def _guardar_token(config, datos: dict) -> None:
    ruta: Path = config.token_file
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with contextlib.suppress(OSError):
        ruta.chmod(0o600)
    log.info("Token de Microsoft guardado en %s", ruta)


def leer_token(config) -> dict | None:
    ruta = Path(config.token_file)
    if not ruta.exists():
        return None
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return datos if isinstance(datos, dict) else None


def olvidar_sesion(config) -> None:
    Path(config.token_file).unlink(missing_ok=True)


def _expirado(token: dict) -> bool:
    expira = float(token.get("expires_at") or 0)
    return expira - MARGEN_EXPIRACION <= time.time()


def cliente_id(config) -> str:
    """Lee el ``client_id`` de ``credentials.json`` o del entorno."""
    import os

    ruta = Path(config.credentials_file)
    datos = _leer_credenciales(config)
    identificador = datos.get("client_id") or datos.get("clientId")
    if isinstance(identificador, str) and identificador.strip():
        return identificador.strip()
    entorno = os.environ.get("GONDUO_MS_CLIENT_ID")
    if entorno:
        return entorno.strip()
    raise AutenticacionMSError(
        f"No hay client_id de Microsoft. Crea una app en Azure y guarda "
        f"{{\"client_id\": \"...\"}} en {ruta}"
    )


def hay_cliente_ms(config) -> bool:
    try:
        cliente_id(config)
    except AutenticacionMSError:
        return False
    return True


def _post_token(
    datos: dict,
    sesion: requests.Session | None = None,
    autoridad: str | None = None,
) -> dict:
    resp = _sesion(sesion).post(
        f"{autoridad or AUTORIDAD}/token",
        data=datos,
        headers={"Accept": "application/json"},
        timeout=30,
    )
    cuerpo: dict
    try:
        cuerpo = resp.json()
    except ValueError:
        cuerpo = {}
    if resp.status_code >= 400 or "access_token" not in cuerpo:
        detalle = cuerpo.get("error_description") or cuerpo.get("error") or str(resp.status_code)
        raise AutenticacionMSError(f"Microsoft rechazó la petición de token: {detalle}")
    return cuerpo


def _normalizar_token(
    cuerpo: dict,
    anterior: dict | None = None,
    autoridad: str | None = None,
) -> dict:
    ahora = time.time()
    expira_en = float(cuerpo.get("expires_in") or 3600)
    token = {
        "access_token": cuerpo["access_token"],
        "refresh_token": cuerpo.get("refresh_token")
        or (anterior or {}).get("refresh_token"),
        "expires_at": ahora + expira_en,
        "scope": cuerpo.get("scope") or (anterior or {}).get("scope") or " ".join(SCOPES_MS),
        "token_type": cuerpo.get("token_type") or "Bearer",
        "authority": autoridad or (anterior or {}).get("authority") or AUTORIDAD,
    }
    if not token["refresh_token"]:
        raise AutenticacionMSError("Microsoft no devolvió refresh_token (¿falta 'offline_access'?).")
    return token


def obtener_access_token(
    config, *, forzar_refresco: bool = False, sesion: requests.Session | None = None
) -> str:
    """Devuelve un access token válido; refresca y guarda si hace falta."""
    token = leer_token(config)
    if token is None:
        raise AutenticacionMSError("No hay sesión de OneDrive; conecta la cuenta primero.")
    if token.get("access_token") and not forzar_refresco and not _expirado(token):
        return str(token["access_token"])
    refresco = token.get("refresh_token")
    if not refresco:
        raise AutenticacionMSError("El token de OneDrive no tiene refresh_token.")
    autoridad = str(token.get("authority") or AUTORIDAD)
    cuerpo = _post_token(
        {
            "client_id": cliente_id(config),
            "grant_type": "refresh_token",
            "refresh_token": refresco,
            "scope": " ".join(SCOPES_MS),
        },
        sesion=sesion,
        autoridad=autoridad,
    )
    nuevo = _normalizar_token(cuerpo, anterior=token, autoridad=autoridad)
    _guardar_token(config, nuevo)
    return str(nuevo["access_token"])


def credenciales_validas(config, *, sesion: requests.Session | None = None) -> bool:
    """Comprobación silenciosa (no abre navegador) para el arranque de la GUI."""
    try:
        obtener_access_token(config, sesion=sesion)
    except Exception as exc:  # noqa: BLE001 - cualquier fallo implica reintentar login
        log.debug("Token de Microsoft no válido: %s", exc)
        return False
    return True


def _pkce() -> tuple[str, str]:
    verificador = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode("ascii")
    desafio = (
        base64.urlsafe_b64encode(hashlib.sha256(verificador.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    return verificador, desafio


def url_autorizacion(
    identificador: str,
    redirect_uri: str,
    code_challenge: str,
    state: str,
    scopes: tuple[str, ...] = SCOPES_MS,
    autoridad: str | None = None,
) -> str:
    parametros = {
        "client_id": identificador,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "response_mode": "query",
        "scope": " ".join(scopes),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"{autoridad or AUTORIDAD}/authorize?{urlencode(parametros)}"


def intercambiar_codigo(
    identificador: str,
    codigo: str,
    redirect_uri: str,
    code_verifier: str,
    sesion: requests.Session | None = None,
    autoridad: str | None = None,
) -> dict:
    cuerpo = _post_token(
        {
            "client_id": identificador,
            "grant_type": "authorization_code",
            "code": codigo,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
            "scope": " ".join(SCOPES_MS),
        },
        sesion=sesion,
        autoridad=autoridad,
    )
    return _normalizar_token(cuerpo, autoridad=autoridad)


def _autenticar_con_autoridad(
    config,
    identificador: str,
    autoridad: str,
    *,
    al_obtener_url: Callable[[str], None] | None,
    timeout: float,
    cancelado: threading.Event | None,
    abrir_navegador: bool,
    sesion: requests.Session | None,
) -> dict:
    """Un intento completo de autorización contra una autoridad concreta."""
    verificador, desafio = _pkce()
    state = secrets.token_urlsafe(16)

    servidor, captura = oauth_local.crear_servidor()
    puerto = servidor.server_address[1]
    redirect_uri = f"http://localhost:{puerto}/"

    try:
        url = url_autorizacion(
            identificador, redirect_uri, desafio, state, autoridad=autoridad
        )
        log.info("URL de autorización de Microsoft lista (puerto %s, %s)", puerto, autoridad)
        if al_obtener_url is not None:
            al_obtener_url(url)
        if abrir_navegador:
            try:
                webbrowser.open(url)
            except Exception:  # noqa: BLE001 - no es crítico
                log.debug("No se pudo abrir el navegador automáticamente.")
        try:
            codigo = oauth_local.esperar_codigo(
                servidor,
                captura,
                timeout=timeout,
                cancelado=cancelado,
                mensaje_timeout="Se agotó el tiempo de espera (5 minutos) sin recibir la autorización de Microsoft.",
            )
        except TimeoutError as exc:
            raise AutenticacionMSError(str(exc)) from exc
        except oauth_local.ErrorAutorizacion as exc:
            detalle = exc.descripcion or exc.error
            if _parece_problema_de_audiencia(detalle):
                raise _AutoridadIncompatible(detalle) from exc
            raise AutenticacionMSError(str(exc)) from exc
        except PermissionError as exc:
            raise AutenticacionMSError(str(exc)) from exc
    finally:
        # ``esperar_codigo`` ya cierra el servidor; por si se salió antes.
        with contextlib.suppress(Exception):
            servidor.server_close()

    if captura.estado and captura.estado != state:
        raise AutenticacionMSError("El parámetro state no coincide; reintenta la autorización.")

    token = intercambiar_codigo(
        identificador,
        codigo,
        redirect_uri,
        verificador,
        sesion=sesion,
        autoridad=autoridad,
    )
    _guardar_token(config, token)
    return token


def autenticar_interactivo(
    config,
    al_obtener_url: Callable[[str], None] | None = None,
    timeout: float = 300.0,
    cancelado: threading.Event | None = None,
    abrir_navegador: bool = True,
    sesion: requests.Session | None = None,
) -> dict:
    """Ejecuta el flujo completo y guarda el token en el perfil.

    Empieza por la autoridad que funcionó la última vez (guardada en
    ``credentials.json``) y, si no hay ninguna, por ``/common`` (cuentas
    personales y de trabajo). Si Microsoft indica que la audiencia de la app no
    vale para ese endpoint, reintenta con la otra (``/consumers``).
    """
    identificador = cliente_id(config)
    orden = list(AUTORIDADES)
    preferida = autoridad_preferida(config)
    if preferida:
        orden.remove(preferida)
        orden.insert(0, preferida)
    detalle_audiencia = ""
    for autoridad in orden:
        try:
            token = _autenticar_con_autoridad(
                config,
                identificador,
                autoridad,
                al_obtener_url=al_obtener_url,
                timeout=timeout,
                cancelado=cancelado,
                abrir_navegador=abrir_navegador,
                sesion=sesion,
            )
        except _AutoridadIncompatible as exc:
            detalle_audiencia = exc.detalle
            log.info(
                "Microsoft rechazó %s para este registro (%s); probando otra autoridad.",
                autoridad,
                exc.detalle,
            )
            continue
        _recordar_autoridad(config, autoridad)
        return token
    raise AutenticacionMSError(
        "El registro de la app en Azure no acepta ninguna de las direcciones de "
        "inicio de sesión probadas (/consumers y /common). Revisa «Tipos de "
        f"cuenta compatibles» en Azure. Detalle: {detalle_audiencia}"
    )
