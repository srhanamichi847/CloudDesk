# Autenticación, APIs y gestión de cuentas

Este documento describe cómo **Gonduo** conecta Google Drive y
OneDrive en una única aplicación de escritorio, sin secretos embebidos, sin
pedir usuario/contraseña y con estado aislado por cuenta.

> Principio rector: una app de escritorio **nunca** debe pedir contraseña.
> Tanto Google como Microsoft retiraron el acceso por usuario/contraseña
> (ClientLogin / basic auth). El único mecanismo correcto es **OAuth 2.0 con
> *authorization code* + PKCE** y redirección a `http://localhost`.

---

## 1. Modelo mental (cómo "va a ser")

```
 Usuario                          Gonduo (Flatpak)                    Proveedor
    │                                    │                                       │
    │ 1. elige "Conectar Google/OneDrive" │                                       │
    │───────────────────────────────────►│ 2. genera PKCE + abre navegador        │
    │◄──────── navegador se abre ────────│───────────────────────────────────────►│
    │ 3. inicia sesión y acepta permisos │                                        │
    │◄─────────── redirect http://localhost:PORT/?code=... ───────────────────────│
    │                                    │ 4. cambia code+PKCE por tokens          │
    │                                    │───────────────────────────────────────►│
    │                                    │◄────── access_token + refresh_token ───│
    │                                    │ 5. guarda token por cuenta (0600)       │
    │◄── "Cuenta conectada ✔" ───────────│                                        │
    │                                    │ 6. usa access_token; al caducar,         │
    │                                    │    refresca en silencio                 │
```

Puntos clave:

* **Sin secretos embebidos**: no hay *client secret* (no se puede esconder en
  un binario de escritorio). Se usa **cliente público**.
* **PKCE** (`code_challenge`/`code_verifier`, S256): protege el intercambio del
  código de autorización aunque un atacante lo intercepte.
* **Loopback** (`http://localhost:<puerto>`): la app levanta un mini-servidor
  HTTP local y captura el código; no depende de un servidor tuyo.
* **Estado por cuenta**: cada cuenta vive en su propio directorio (ver §4).

---

## 2. Flujo OAuth 2.0 + PKCE (común a ambos proveedores)

1. La app genera `code_verifier` (aleatorio) y `code_challenge = S256(verifier)`.
2. Abre el navegador en la URL de autorización con `response_type=code`,
   `redirect_uri=http://localhost:<puerto>/`, `code_challenge` y `state`.
3. El usuario inicia sesión y acepta los permisos en el navegador.
4. El proveedor redirige a `http://localhost:<puerto>/?code=...&state=...`.
5. La app **verifica `state`** (anti-CSRF) y cambia `code` + `code_verifier`
   por `access_token` + `refresh_token` en el *token endpoint*.
6. Guarda el token en el perfil de la cuenta con permisos `0600`.
7. El `access_token` se usa en cada petición; al caducar se refresca en
   silencio con el `refresh_token`.

Esto ya está implementado:

| Proveedor | Módulo | Detalle |
|---|---|---|
| Google Drive | `gonduo/auth.py` | `InstalledAppFlow` (aplicación de escritorio), loopback, `access_type=offline` + `prompt=consent` para garantizar `refresh_token` |
| OneDrive | `gonduo/nube/auth_onedrive.py` | Authorization code + PKCE manual (S256), loopback compartido en `nube/oauth_local.py`, refresh con `refresh_token` |

---

## 3. Los dos modos de entrada del asistente

El asistente de conexión (`gui/selector.py`) debe ofrecer dos caminos. Hoy ya
está implementado el **modo BYO**; el **modo rápido** se habilita cuando el
autor registra una app y decide publicar sus identificadores.

### 3.1 Modo rápido (app pública)

* La app trae un `client_id` **público** (o un `credentials.json`) como valor
  por defecto, para que el usuario haga "Siguiente, Siguiente" sin pegar nada.
* Es la experiencia ideal para un usuario final, pero tiene consecuencias:
  * **Google**: con el scope completo `drive` es inviable publicar un único
    `client_id` en código abierto (ver §5 y la matriz de riesgos): la cuota y
    la verificación recaen sobre esa app, y Google desaconseja compartir IDs.
  * **OneDrive**: Microsoft sí permite una app multi-tenant pública; un único
    `client_id` es la práctica habitual.

**Conclusión de diseño**: modo rápido **por defecto para OneDrive** (client_id
público del autor); para **Google**, modo rápido solo si el autor completa la
verificación OAuth y asume el *security assessment* (ver matriz). Mientras
tanto, Google queda en BYO.

### 3.2 Modo avanzado / BYO (Bring Your Own Client ID)

* **Google**: el usuario selecciona su `credentials.json` (ID de cliente OAuth
  tipo *Desktop app*) desde el disco. Ya está implementado en
  `DialogoCuenta` (copia el archivo al perfil).
* **OneDrive**: el usuario pega su **Application (client) ID** de Azure.
  Ya está implementado en `DialogoCuentaMS` (se guarda como
  `{"client_id": "..."}` en el `credentials.json` del perfil).

  Requisitos en Azure (detalle técnico; la guía de usuario lo explica sin
  jerga en `docs/guia-instalacion.md`):

  1. Activar *Allow public client flows* (obligatorio para PKCE sin secreto).
  2. Registrar el URI de redirección `http://localhost`. Según la documentación
     de Microsoft (*Procedimientos recomendados y limitaciones del identificador
     URI de redirección*, sección *Excepciones de localhost*):
     - `http://localhost` **es válido** para aplicaciones nativas/escritorio
       (RFC 8252) y su componente de puerto se **ignora** al emparejar (por eso
       Gonduo puede usar un puerto loopback efímero);
     - pero el cuadro **«Agregar URI de redireccionamiento»** del portal no
       admite un loopback `http://` y responde *«Debe ser un URI válido»*;
     - hay que declararlo en el **manifiesto** de la aplicación, dentro de
       `publicClient`, sustituyendo los corchetes de `"redirectUris": []`
       por `"redirectUris": ["http://localhost"]`;
     - el manifiesto moderno de Entra usa `publicClient.redirectUris` (y
       `isFallbackPublicClient: true` en lugar de `allowPublicClient`);
       los manifiestos antiguos exponen la misma lista como
       `replyUrlsWithType: [{"url": "http://localhost", "type": "InstalledClient"}]`.
  3. La app comprueba `state`, usa PKCE (S256) y hace el `redirect_uri` con el
     puerto libre elegido en `nube/oauth_local.py`.
  4. **Endpoint (autoridad)**:
     - `signInAudience: AzureADandPersonalMicrosoftAccount` (opción *Cualquier
       inquilino de Entra ID + cuentas personales de Microsoft*) admite
       personales **y** de trabajo → `/common`.
     - `signInAudience: PersonalMicrosoftAccount` (*Solo cuentas personales*)
       **no** acepta `/common`: Microsoft responde `invalid_request` con
       *«The request is not valid for the application's 'userAudience'
       configuration … must not be configured with 'Consumer'»* → hay que usar
       `https://login.microsoftonline.com/consumers/oauth2/v2.0`.
     - Gonduo intenta primero `/common`, detecta ese error en el *callback*
       y reintenta automáticamente con `/consumers`. La autoridad que funciona
       se guarda en `credentials.json` (`"authority"`) y se intenta primero en
       los siguientes inicios de sesión; el refresco usa la del `token.json`.

Esto es importante para publicar en GitHub: **cada usuario usa su propia app
de Google/Azure**, así que su tráfico no consume la cuota de nadie más y no hay
un único punto de verificación compartido.

### 3.3 Cómo decidirlo en código (pendiente)

> **Estado actual (0.3.0):** el flujo implementado es **BYO** en ambos
> proveedores para poder probar cuentas reales de forma aislada. El modo rápido
> queda marcado con `TODO(modo-rapido)` en `gui/selector.py` y `config.py` y se
> resolverá en una fase posterior (ver `docs/checklist-pruebas-reales.md`).

La regla propuesta es sencilla y centralizable en `config.py`:

```python
# Valores que el AUTOR rellena si decide publicar su app (modo rápido).
# Vacíos ⇒ el asistente pide BYO.
DEFAULT_CLIENT_ID_ONEDRIVE: str | None = None
DEFAULT_CREDENTIALS_GOOGLE: Path | None = None
```

* Si hay valor por defecto → se usa (modo rápido) salvo que el usuario pulse
  "Configuración avanzada / usar mi propia app".
* Si no lo hay → se muestra el campo BYO directamente.

---

## 4. Gestor de cuentas y aislamiento

`gonduo/perfiles.py` mantiene un `Perfil` por cuenta. Cada perfil tiene su
propio subdirectorio:

```
<XDG_DATA_HOME>/gonduo/perfiles/<id>/
  config/
    config.json        # ajustes del motor (carpeta, debounce, ignorados...)
    credentials.json   # client_id (OneDrive) o credenciales OAuth (Google)
    token.json         # access + refresh token (permisos 0600)
  cache/
    sync.log
    onlyoffice/<id>/   # exportaciones temporales de Google Docs
  estado.db            # SQLite del motor (una por cuenta: nunca se mezclan)
```

Y la carpeta espejo por defecto: `~/Gonduo/<Proveedor>/<id>/`.

Bajo Flatpak todo queda confinado en
`~/.var/app/io.github.cmaz112.Gonduo/{data,config,cache}`, así
que Google y OneDrive **no comparten tokens ni estado** (objetivo: "no mezclar
sesiones").

Funciones clave ya implementadas:

* `GestorPerfiles.estado_inicio()` → decide selector (0 cuentas = onboarding,
  1 cuenta = directo, 2+ = selector).
* `servicio.crear_cliente(perfil, config)` → construye `ClienteDrive` o
  `ClienteOneDrive` según el proveedor, validando el token sin abrir navegador.
* `auth.olvidar_sesion(config)` / `auth_ms.olvidar_sesion(config)` → cierra
  sesión (borra el token). Para **revocar** el token en el proveedor se añade:
  * Google: `service.token().revoke()` (o `revoke` del endpoint).
  * Microsoft: `POST https://login.microsoftonline.com/common/oauth2/v2.0/logout`
    y, para OneDrive, revocar el refresh token en el endpoint de revocación.

---

## 5. Scopes (permisos) — decisión central para publicar

| Proveedor | Scope | Acceso | Verificación pública |
|---|---|---|---|
| Google | `.../auth/drive.file` | Solo archivos **creados por la app** | Ninguna (no sensible) |
| Google | `.../auth/drive` | **Todo** Mi unidad (espejo completo) | **Restringido** → verificación + *security assessment* |
| Google | `.../auth/drive.readonly` | Lectura de todo Mi unidad | Restringido |
| Microsoft | `Files.ReadWrite` (delegado) | Archivos de OneDrive del usuario | Ninguna (publicación estándar) |
| Microsoft | `Files.ReadWrite.All` | Archivos de todo el tenant | Requiere **consentimiento de administrador** (no para OneDrive personal) |
| Microsoft | `offline_access` | `refresh_token` | Ninguna |
| Microsoft | `User.Read` | Nombre/correo (para etiquetar la cuenta) | Ninguna |

**Para un espejo completo** de un Drive ya existente se necesita el scope
`drive` (restringido en Google). Es el punto que más impacta a la hora de
hacer la app pública: ver la matriz de riesgos (§2 del documento de riesgos).

Actualmente `config.SCOPES` usa `drive` (espejo completo) y
`auth_onedrive.SCOPES_MS` usa `Files.ReadWrite` + `offline_access` +
`User.Read`.

---

## 6. Estado de conexión por cuenta (sin bloquear la UI)

Cada `SesionUI`/`SesionMotor` puede exponer un estado simple, calculado a
partir del token y la cuota:

| Estado | Cómo se detecta | Qué muestra la UI |
|---|---|---|
| Conectada | `access_token` válido | ✔ proveedor + cuenta |
| Token por expirar | `refresh_token` presente pero `expires_at` próximo | aviso discreto, refresco automático |
| Sesión caducada | refresh falló / token revocado | "Conecta de nuevo" (reabre el diálogo) |
| Cuota agotada / límite pausado | `403` `storageQuotaExceeded` / `429` con `Retry-After` | pausa el motor, estado "En pausa (límite)" |

El motor ya usa `EstadoSync` (`idle/syncing/paused/error`) y observa los
cambios por señal Qt, de modo que estos estados se pintan en la cabecera sin
congelar la interfaz.

---

## 7. Refresco silencioso, revocación y re-autenticación

* **Refresco silencioso**:
  * Google: `credenciales_validas()` → `creds.refresh(Request())` y reguarda.
  * OneDrive: `obtener_access_token()` refresca con `refresh_token` y guarda el
    nuevo par (mantiene el `refresh_token` anterior si el endpoint no lo
    renueva).
* **Re-autenticación limpia**: si el refresco falla, se borra el token y se
  vuelve al diálogo de conexión **solo de esa cuenta** (los demás perfiles
  quedan intactos).
* **Revocación** (cierre de sesión real): además de borrar el token local, se
  llama al endpoint de revocación del proveedor.

---

## 8. Resumen: ¿vamos por buen camino?

Sí. El camino correcto y el que ya sigue el código es **OAuth 2.0 de escritorio
con PKCE + loopback + token por cuenta aislada**. Es la única forma aceptada
hoy para una app de escritorio que toca Drive y OneDrive sin un servidor
propio. Lo único que falta de cara a "publicarlo en GitHub":

1. Decidir **modo rápido vs BYO** por proveedor (diseñado en §3).
2. Conocer y mitigar **límites/verificación** al hacerlo público (matriz de
   riesgos).
3. Redactar la **guía de instalación** con los pasos de creación de apps
   (documento de instalación).
