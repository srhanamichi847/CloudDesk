# Gonduo

[![Language](https://img.shields.io/badge/lang-English-2563eb)](README.md) [Español](README.es.md)

> **Idioma:** estás leyendo la documentación en español · [Read in English](README.md)

Cliente de escritorio **multi-nube** para Linux con soporte de **Google Drive** y
**OneDrive**, perfiles aislados por cuenta, interfaz gráfica tipo **explorador
de archivos (OneDrive/Windows)**, apertura de documentos con suites ofimáticas
(**ONLYOFFICE**, LibreOffice, WPS Office, Calligra) y empaquetado **Flatpak** con
datos aislados por cuenta.

Su motor espejo corre en un único hilo de trabajo con detección local por
`inotify` (`watchdog`), estado en SQLite con hashes/mtime para evitar bucles y
conflictos, escritura atómica, supresión de eco, `debounce` y `QThreadPool`
para no bloquear la UI.

## Documentación

| Documento | Contenido |
|---|---|
| [`docs/autenticacion-y-apis.md`](docs/autenticacion-y-apis.md) | Diseño del gestor de cuentas y flujo OAuth 2.0 + PKCE (Google y OneDrive), modos *rápido* (pendiente) vs *BYO* y scopes |
| [`docs/matriz-riesgos-publicacion.md`](docs/matriz-riesgos-publicacion.md) | Costos, cuotas, `403`/`429`, verificación OAuth y mitigaciones al publicar |
| [`docs/guia-instalacion.md`](docs/guia-instalacion.md) | Guía paso a paso con marcadores `[CAPTURA: …]` listos para maquetar; instalación y desinstalación bilingües ES/EN |
| [`docs/checklist-pruebas-reales.md`](docs/checklist-pruebas-reales.md) | Checklist para probar cuentas reales (login, espejo, conflicto, ONLYOFFICE, cambio de cuenta) |
| [`scripts/instalar-flatpak.sh`](scripts/instalar-flatpak.sh) y [`scripts/desinstalar-flatpak.sh`](scripts/desinstalar-flatpak.sh) | Scripts bilingües ES/EN para compilar/instalar y desinstalar/limpiar Flatpak |

---

## Capturas de pantalla

| Selector de cuentas | Ventana principal (Drive + OneDrive) | Copiar a… |
|---|---|---|
| ![Selector de cuentas](capturas/01-bienvenida.png) | ![Ventana principal](capturas/02-principal.png) | ![Copiar a…](capturas/03-copiar.png) |

| Confirmación de mover | Cola de transferencias / actividad |
|---|---|
| ![Confirmación de mover](capturas/04-mover.png) | ![Cola de transferencias](capturas/05-actividad.png) |

---

## 1. Capacidades

| Área | Detalle |
|---|---|
| **Proveedores** | Google Drive (`changes().list()` + `pageToken`, MD5, export de Docs/Sheets/Slides) y OneDrive (Microsoft Graph, *delta queries*, SHA-1, *upload sessions*) detrás de la interfaz común `ClienteNube` |
| **Perfiles** | Un perfil por cuenta con `config/`, `estado.db`, `cache/` y carpeta espejo independientes; no se mezclan tokens ni estados. La **carpeta espejo lleva el alias** de la cuenta (`~/Gonduo/OneDrive/ana-personal`) sin sufijos numéricos: si el alias ya existe, la app lo bloquea y pide otro |
| **Arranque** | 0 cuentas → onboarding; 1 cuenta → entrada directa; 2+ cuentas → selector inicial |
| **Cambio en caliente** | Selector de proveedor en la cabecera: cambia la sesión visible sin cancelar colas ni mezclar bases |
| **Interfaz** | Réplica Explorer/OneDrive: *Quick access* con pines, *Cloud Accounts* con el proveedor activo, *This PC*, *Network*, tabla `Name / Status / Date modified / Type / Size`, menú contextual completo, *Open with ONLYOFFICE* |
| **Idiomas** | Español e Inglés en **toda** la interfaz (ventana, barra lateral, tabla y estados, menús contextuales, diálogos y *Settings*). Detección del sistema, persistencia en `ajustes.json`/`config.json` y cambio en caliente (`Idioma / Language` en *Settings* o selector `ES`/`EN` en el diálogo de conexión) |
| **Identidad visual** | Icono principal propio de Gonduo (ventana, barra de tareas, `.desktop`, Flatpak) y logotipos de Google Drive/OneDrive en selector, cabecera, barra lateral y menú contextual |
| **Solo nube / fijado** | *Free up space* borra la copia local y conserva la remota; *Always keep on this device* la fija y descarga bajo demanda |
| **Copias en 3 sentidos** | *Copiar a…* / *Mover a…* / *Pegar* mueven archivos y carpetas **PC → nube**, **nube → PC** y **nube ↔ nube** (entre cuentas o proveedores) con hilo aparte, *staging* aislado en Flatpak (siempre limpiado), exportación de Docs/Sheets/Slides, resolución de conflictos sin sobrescribir en silencio y `ignore_patterns` |
| **Gestión de cuentas** | *Eliminar cuenta…* (barra lateral, desplegable de cabecera o *Settings*) detiene el motor, borra perfil, token, `config/` y `estado.db` y, opcionalmente, la carpeta espejo; el **reset de fábrica** vive solo en *Configuración* con confirmación |
| **Suites ofimáticas** | Detecta automáticamente **ONLYOFFICE**, **LibreOffice**, **WPS Office** y **Calligra Suite** (binarios nativos y Flatpaks; dentro de Flatpak vía `flatpak-spawn --host`). Si no hay ninguna, avisa con un error claro. **La compatibilidad está garantizada con ONLYOFFICE** |
| **Aislamiento** | Bajo Flatpak todo XDG vive en `~/.var/app/io.github.cmaz112.Gonduo/`; carpeta espejo en `~/Gonduo/...` |
| **Pruebas** | Motor, conflictos, proveedores (OneDrive con sesión falsa), perfiles, selector, ONLYOFFICE y GUI `offscreen` |

---

## 2. Arquitectura

```
                    ┌──────────────────────────── GUI (PySide6) ───────────────────────────┐
                    │  selector.py (inicio/onboarding)   ventana.py (Explorer + hot swap)  │
                    │  barra_lateral.py  explorador.py  menu_contexto.py  actividad.py     │
                    └───────────────┬───────────────────────────────┬──────────────────────┘
                                    │ por perfil                    │
                          ┌─────────▼─────────┐            ┌────────▼─────────┐
                          │  SesionUI (cola,   │            │  onlyoffice.py   │
                          │  modelo, motor, db)│            │  launcher Flatpak│
                          └─────────┬─────────┘            └────────┬─────────┘
                                    │                               │ flatpak-spawn/xdg-open
                    ┌───────────────▼─────────────┐                 ▼
                    │  MotorSync (1 hilo)          │          ONLYOFFICE host
                    │  inotify + debounce + eco    │
                    │  SQLite por perfil           │
                    └───────────────┬─────────────┘
                                    │ ClienteNube (interfaz común)
                    ┌───────────────┴───────────────┐
                    ▼                               ▼
          nube/google.py (ClienteDrive)   nube/onedrive.py (ClienteOneDrive)
          auth.py (OAuth2)                nube/auth_onedrive.py (PKCE + loopback)
```

### Estructura de carpetas

```
Gonduo.py                  # entrada CLI/GUI (delega en gonduo.cli)
gonduo/
  __init__.py                 # versión del paquete
  rutas.py                    # XDG/Flatpak, APP_ID, APP_DIR, ruta_host(), migración
  perfiles.py                 # Perfil, GestorPerfiles, estado_inicio()
  config.py                   # Config por perfil + AjustesGlobales + DEFAULT_IGNORE
  estado.py                   # SQLite (migración, flags fijado/en_nube, upsert seguro)
  sync.py                     # MotorSync genérico + VigilanteLocal + fallback polling
  onlyoffice.py               # validación + lanzamiento de ONLYOFFICE (Flatpak/host)
  ooxml.py                    # generadores/validador de DOCX/XLSX/PPTX/PDF reales
  servicio.py                 # crear_cliente() y abrir_sesion() por perfil
  cli.py                      # login/gui/sync/once/status/perfiles/config/reset
  auth.py                     # OAuth 2.0 Google
  tray.py                     # icono opcional en bandeja (--tray)
  nube/
    base.py                   # ClienteNube (ABC), ArchivoRemoto, CambioRemoto, LoteCambios
    google.py                 # adaptador Google Drive (hash MD5, exportación)
    onedrive.py               # adaptador Microsoft Graph (delta, upload sessions, SHA-1)
    auth_onedrive.py          # OAuth2 PKCE + refresh + token aislado
    oauth_local.py            # servidor loopback compartido para OAuth
  gui/
    tema.py                   # tema del sistema: QPalette + QSS coherentes
    app.py                    # arranque + elegir_perfil_inicial()
    selector.py               # SelectorProveedor, DialogoNuevaCuenta, conectar_nueva_cuenta()
    ventana.py                # VentanaPrincipal (cabecera, sesiones, acciones)
    barra_lateral.py          # Quick access + pines, Cloud Accounts, This PC, Network
    explorador.py             # ModeloExplorador + VistaTabla (5 columnas, drag & drop)
    menu_contexto.py          # ContextoMenu + construir_menu_contexto()
    actividad.py              # panel de cola (dock oculto por defecto)
    transferencias.py         # GestorTransferencias (QThreadPool)
    dialogos.py               # DialogoCuenta (Google), DialogoCuentaMS, diálogos
    tareas.py                 # QRunnable + señales (vida de la fuente de señal corregida)
    recursos.py               # iconos QPainter (Gonduo + proveedores)
flatpak/
  io.github.cmaz112.Gonduo.yml
  io.github.cmaz112.Gonduo.desktop
  io.github.cmaz112.Gonduo.metainfo.xml
  io.github.cmaz112.Gonduo.svg
  README.md                   # permisos, portales, inotify, build
docs/                         # autenticación, riesgos, guía y checklist
tests/                        # pytest (offscreen, sin red)
systemd/gonduo.service     # arranque del demonio (opcional)
```

---

## 3. Instalación

> **Nota honesta — cómo se distribuye Gonduo hoy:** Gonduo **todavía no está
> publicado como binario de un clic en Flathub**. El flujo oficial compila el
> manifiesto Flatpak **en tu máquina** con `flatpak-builder` y lo instala con
> `--user --install`. La primera compilación descarga el runtime y el SDK de
> Freedesktop (~1,5–2 GB) y las ruedas de PySide6, y tarda un rato; las
> siguientes reutilizan la caché. Es exactamente lo que hace
> `./scripts/instalar-flatpak.sh`.

### 3.1 Instalación rápida — ejecuta el bloque de tu distribución

Requisitos: Linux con soporte Flatpak, `git`, `flatpak-builder`, el remoto
`flathub` y conexión a internet. Elige tu distribución y ejecuta el bloque
completo:

**Debian / Ubuntu / PikaOS (`apt`)**

```bash
sudo apt update && sudo apt install -y flatpak flatpak-builder git
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
git clone https://github.com/Cmazu112/Gonduo.git ~/gonduo-src
cd ~/gonduo-src
./scripts/instalar-flatpak.sh
```

**Arch / CachyOS (`pacman`)**

```bash
sudo pacman -Syu --needed flatpak flatpak-builder git
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
git clone https://github.com/Cmazu112/Gonduo.git ~/gonduo-src
cd ~/gonduo-src
./scripts/instalar-flatpak.sh
```

**Fedora (`dnf`)**

```bash
sudo dnf install -y flatpak flatpak-builder git
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
git clone https://github.com/Cmazu112/Gonduo.git ~/gonduo-src
cd ~/gonduo-src
./scripts/instalar-flatpak.sh
```

**openSUSE (`zypper`)**

```bash
sudo zypper refresh && sudo zypper install -y flatpak flatpak-builder git
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
git clone https://github.com/Cmazu112/Gonduo.git ~/gonduo-src
cd ~/gonduo-src
./scripts/instalar-flatpak.sh
```

> **Importa la carpeta de clonado:** usa `~/gonduo-src` (o cualquier carpeta
> distinta de `~/Gonduo`). `~/Gonduo/` es la raíz por defecto de las
> **carpetas espejo** y el sandbox Flatpak tiene acceso a ella
> (`--filesystem=~/Gonduo:create`); clonar ahí mezclaría el código fuente con
> los archivos sincronizados.

Qué hace `./scripts/instalar-flatpak.sh` (salida bilingüe ES/EN):

1. comprueba `flatpak`, `flatpak-builder` y el remoto `flathub`;
2. instala `org.freedesktop.Platform//25.08` y `org.freedesktop.Sdk//25.08` si
   faltan;
3. genera `flatpak/python3-requirements.json` (solo si no existe) con
   `flatpak-pip-generator` en un venv temporal de Python, sin tocar el Python
   del sistema;
4. compila e instala la app con `flatpak-builder --user --install`.

Opciones: `./scripts/instalar-flatpak.sh --requisitos` (regenerar las
dependencias Python), `--limpiar` (borrar `build-dir` al terminar), `--ayuda`;
`FLATPAK_INSTALL_FLAGS="--system"` instala runtime/SDK para todo el sistema.

Después de instalar:

```bash
flatpak run io.github.cmaz112.Gonduo
flatpak run --command=gonduo io.github.cmaz112.Gonduo --help
```

Aparece como **Gonduo** en el menú de aplicaciones. Los datos de la app viven
en el sandbox, en `~/.var/app/io.github.cmaz112.Gonduo/`; la carpeta espejo
sigue en `~/Gonduo/` del host. Suite ofimática opcional para editar:

```bash
flatpak install --user flathub org.onlyoffice.desktopeditors
```

### 3.2 Desinstalación rápida — ejecuta un bloque

Desde el repositorio clonado (`~/gonduo-src`):

**Desinstalación interactiva (pregunta por cada limpieza; por defecto conserva todo):**

```bash
./scripts/desinstalar-flatpak.sh
```

**Desinstalar conservando los datos (cuentas, tokens, estado y espejo):**

```bash
./scripts/desinstalar-flatpak.sh --conservar-datos
```

Comando Flatpak directo equivalente (no limpia carpetas extra):

```bash
flatpak uninstall --user io.github.cmaz112.Gonduo
```

**Desinstalar la app borrando sus datos:**

```bash
./scripts/desinstalar-flatpak.sh --purgar-datos
```

Comandos Flatpak directos equivalentes (el segundo garantiza que la carpeta de
datos desaparece):

```bash
flatpak uninstall --user --delete-data io.github.cmaz112.Gonduo
rm -rf ~/.var/app/io.github.cmaz112.Gonduo
```

**Desinstalar todo lo solicitado (app + datos + build/caché + origen local):**

```bash
./scripts/desinstalar-flatpak.sh --purgar-datos --limpiar-build --retirar-origen --si
```

Opciones de `./scripts/desinstalar-flatpak.sh` (ayuda bilingüe ES/EN con
`--ayuda`):

| Opción | Efecto |
|---|---|
| `--purgar-datos` | Borra `~/.var/app/io.github.cmaz112.Gonduo/` (pide confirmación; `--si` la omite) |
| `--conservar-datos` | Conserva los datos de la app sin preguntar |
| `--limpiar-build` | Borra `build-dir`, `.flatpak-builder`, `flatpak/.flatpak-builder` y `~/.cache/flatpak-builder` (pide confirmación) |
| `--limpiar-runtime` | Ejecuta `flatpak uninstall --unused --user` (solo retira runtimes/SDK no usados) |
| `--retirar-origen` | Retira el remoto local `gonduo-origin` si existe y ninguna otra app lo usa |
| `--solo-desinstalar` | Solo desinstala la app; no ofrece limpiezas |
| `--si`, `--yes`, `-y` | Responde sí a las confirmaciones de acciones pedidas explícitamente (no activa limpiezas por sí solo) |
| `-h`, `--help`, `--ayuda` | Muestra la ayuda bilingüe |

**Sin opciones**, el script desinstala la app y luego pregunta de forma
interactiva por datos, build/caché y `gonduo-origin` (por defecto: no). En una
terminal no interactiva toda confirmación es no salvo que se use `--si` con
opciones explícitas.

### 3.3 Qué borra cada paso de desinstalación y qué queda intacto

| Elemento | Lo borra | Qué ocurre / notas |
|---|---|---|
| Instalación de la app: `~/.local/share/flatpak/app/io.github.cmaz112.Gonduo/` (usuario) o `/var/lib/flatpak/app/io.github.cmaz112.Gonduo/` (sistema), más accesos del menú/icono | `flatpak uninstall --user io.github.cmaz112.Gonduo` (o `--system`) | Quita la app. `flatpak uninstall` a secas **conserva** `~/.var/app/io.github.cmaz112.Gonduo/` y el remoto `gonduo-origin` si existe. |
| Datos de la app: `~/.var/app/io.github.cmaz112.Gonduo/` (perfiles, `credentials.json`, `token.json`, `config.json`, `perfiles.json`, `estado.db`, caché) | `flatpak uninstall --delete-data`, el script con `--purgar-datos`, o `rm -rf` | Irreversible. `flatpak uninstall` a secas los conserva; el script solo los borra si lo pides o lo confirmas. |
| Carpeta espejo `~/Gonduo/` (tus archivos sincronizados) | **Nunca** la borra Flatpak ni el script | Son tus propios archivos. Bórrala a mano solo si ya no la necesitas (comprueba la ruta antes): `rm -rf ~/Gonduo` |
| Remoto/origen local `gonduo-origin` (solo si lo registraste) | El script con `--retirar-origen`, o `flatpak remote-delete --user gonduo-origin` | No lo borra `flatpak uninstall`. El script se salta su retirada si otra app usa ese origen. |
| Build/caché: `build-dir`, `.flatpak-builder`, `flatpak/.flatpak-builder`, `~/.cache/flatpak-builder` | El script con `--limpiar-build`, o `rm -rf` a mano | Restos de compilación de `flatpak-builder`; se conservan salvo que lo pidas. |
| Repositorio clonado `~/gonduo-src` | **No** lo borra el script | Bórralo a mano tras desinstalar: `cd ~ && rm -rf ~/gonduo-src` |
| Runtime/SDK de Freedesktop `org.freedesktop.Platform//25.08` y `org.freedesktop.Sdk//25.08` | El script con `--limpiar-runtime` (`flatpak uninstall --unused --user`), o desinstalación explícita manual | Son runtimes compartidos y no se quitan al desinstalar la app; `--unused` solo retira lo que ninguna otra app Flatpak usa. |

Comandos de verificación:

```bash
flatpak list --app --columns=application,origin | grep -i gonduo || echo "not installed"
test -d ~/.var/app/io.github.cmaz112.Gonduo && echo "data exists" || echo "data absent"
flatpak remotes --columns=name | grep -x gonduo-origin || echo "no gonduo-origin"
ls -ld ~/gonduo-src/build-dir ~/gonduo-src/.flatpak-builder ~/.cache/flatpak-builder 2>/dev/null || true
```

Comportamiento ante fallos de `./scripts/desinstalar-flatpak.sh`:

* **Qué falte la app o un directorio no es un error** (el script es
  idempotente e informa de cada paso).
* **Nunca invoca `sudo`**. Si Gonduo está instalado para todo el sistema, la
  desinstalación `--system` puede pedir autenticación; si falla, el script
  imprime el comando exacto `sudo flatpak uninstall --system io.github.cmaz112.Gonduo`
  y continúa con las limpiezas locales.
* Si otra app usa `gonduo-origin`, el script **no lo retira** y lo avisa;
  retíralo a mano solo cuando esté realmente sin uso.
* El script termina con código `0` si todos los pasos pedidos tuvieron éxito y
  `1` si algún paso pedido falló (los mensajes muestran el comando manual para
  reintentar).

---

## 4. Conectar cuentas

### Google Drive

1. En <https://console.cloud.google.com/>, con un proyecto activo (el que
   aparece arriba junto al logo; si no hay, *Nuevo proyecto*), abre
   **APIs y servicios → Biblioteca** (menú ☰ arriba a la izquierda) y habilita
   **Google Drive API**.
2. En **Google Auth Platform** (antes *Pantalla de consentimiento OAuth*),
   asistente *Comenzar*: tipo *Externo*, y añade tu correo en
   *Público → Usuarios de prueba* (*Add users*).
3. **Clientes → + Crear cliente → App de escritorio** (en consolas antiguas:
   *Credenciales → + Crear credenciales → ID de cliente de OAuth*) → **Crear** →
   **Descargar JSON** en el acto (el secreto solo se muestra una vez). La GUI lo
   copia al perfil desde *Connect an account → Google Drive → Select
   credentials.json…* (el archivo puede llamarse `client_secret_*.json`).
4. Autoriza en el navegador. El token queda en
   `<datos>/perfiles/<id>/config/token.json` con permisos `0600`.

### OneDrive (Microsoft Graph)

1. En <https://entra.microsoft.com/> registra una aplicación.
2. En *Authentication* → *Configuración*, activa **Allow public client flows**
   (necesario para PKCE sin secreto).
3. El formulario «Agregar URI de redireccionamiento» **rechaza** `http://localhost`
   («Debe ser un URI válido»): añádelo en el **Manifiesto**, dentro de
   `publicClient`: sustituye los corchetes de `"redirectUris": []` por
   `"redirectUris": ["http://localhost"]` (Microsoft ignora el puerto en
   `localhost`). En manifiestos antiguos la misma lista se llama
   `replyUrlsWithType` (`[{"url": "http://localhost", "type": "InstalledClient"}]`).
   El diálogo de Gonduo trae el texto y un botón para copiarlo.
4. Copia el **Application (client) ID** en el diálogo de OneDrive (se guarda
   como `{"client_id": "..."}` en `credentials.json` del perfil).
5. La app usa OAuth 2.0 *authorization code* + PKCE con callback en
   `http://localhost:<puerto>/` y permisos `Files.ReadWrite offline_access User.Read`.

> En el CLI: `python Gonduo.py login --proveedor onedrive` crea el perfil y
> ejecuta el mismo flujo.

### Política de archivos nativos de Google

Docs/Sheets/Slides se exportan a `.docx`/`.xlsx`/`.pptx` en la carpeta espejo
(configurable con `sync_google_docs`). **No son editables de vuelta en Google
desde el archivo local**: los cambios locales se suben como un archivo nuevo de
Office. La GUI avisa con el tipo `Google Docs/Sheets/Slides` y, al pulsar
*Open with ONLYOFFICE*, exporta a la caché del perfil y abre la copia de
trabajo. OneDrive no tiene documentos nativos exportables.

---

## 5. Interfaz gráfica

Al abrirse, la ventana muestra la réplica del explorador de la captura de
referencia:

* **Cabecera**: atrás/arriba, botón del **proveedor activo** (menú para cambiar
  en caliente, añadir cuenta, *Eliminar cuenta…* por cuenta y Configuración),
  recargar, **barra de migas clicable**
  (`OneDrive › Documentos › Pictures`: cada segmento navega a ese nivel),
  búsqueda, estado del motor y menú `⋯` (Configuración, Actividad,
  Sincronizar ahora, *Minimizar a la bandeja al cerrar*). El *reset de fábrica*
  vive solo en **Configuración**.
  Con el lápiz de las migas o `Ctrl+L` se muestra el campo de ruta para
  escribir una dirección a mano; `Enter` navega.
* **Cerrar = minimizar a la bandeja**: la `X` oculta la ventana y deja el motor
  sincronizando; el icono de Gonduo en la bandeja ofrece *Mostrar/restaurar*,
  *Pausar/Reanudar sincronización*, *Cambiar cuenta* y *Salir por completo*.
  Si el escritorio no tiene bandeja, cerrar termina la app como antes.
* **Barra lateral izquierda**:
  * **Quick access**: carpetas locales ancladas con **chincheta a la derecha**
    (`Desktop`, `Downloads`, `Documents`, `Pictures` por defecto si existen;
    botón `+` para anclar más; se quitan con la chincheta).
  * **Cloud Accounts**: una fila por cuenta registrada (`ana`, `Carlos`…)
    con su logotipo de marca; la activa queda resaltada y al pulsar otra se
    cambia de cuenta en caliente (mismo flujo que el desplegable superior y la
    bandeja).
  * **This PC**: árbol local expandible (`QFileSystemModel`, solo carpetas).
  * **Network**: nodo de red.
* **Tabla principal**: columnas exactas `Name`, `Status`, `Date modified`,
  `Type`, `Size`. *Status* muestra icono y etiqueta (`Synced`,
  `On this device`, `Online-only`, `Pending`, `Conflict`).
* **Menú contextual** (clic derecho): `View ▸`, `Sort by ▸`, `Refresh`,
  `Open`, `Open with <suite detectada>`, `Open with…` (si hay varias suites),
  `View online`, `Always keep on this device`,
  `Free up space`, `Copiar a…` / `Mover a…` / `Pegar`, `New ▸ Folder`, `Rename`,
  `Trash`, `Properties`, `Settings`.
  `Open with ONLYOFFICE` aparece para `.docx/.doc/.odt/.rtf/.xlsx/.xls/.ods/
  .pptx/.ppt/.odp/...` y para documentos nativos de Google (exportados a caché).
* **Copiar/mover en los tres sentidos**: *Copiar a…* y *Mover a…* ofrecen
  *Carpeta local…* y las demás cuentas registradas (Google Drive / OneDrive),
  de modo que puedes subir del equipo a la nube, descargar de la nube al equipo
  y copiar **entre cuentas/proveedores** sin cambiar de ventana. La copia entre
  cuentas usa una carpeta *staging* aislada (limpiada siempre), respeta
  `ignore_patterns` y la política de exportación de Google Docs/Sheets/Slides,
  resuelve conflictos sin sobrescribir en silencio y muestra progreso/cancelar
  en la cola de actividad. *Pegar* coloca lo último copiado en la carpeta
  actual.
* **Identidad visual**: el icono de la aplicación es el logotipo de Gonduo
  (ventana, barra de tareas, `.desktop` y recursos Flatpak). Los logotipos de
  Google Drive y OneDrive aparecen en el selector inicial, en el botón
  *Cloud Accounts* de la barra lateral, en la cabecera del proveedor activo y
  en la entrada *View online* del menú contextual.
* **Cola de actividad**: oculta al arrancar; se abre con el botón `Activity` de
  la barra inferior (con contador) o desde el menú `⋯`. Progreso, porcentaje y
  cancelación por transferencia.
* **Arrastrar y soltar**: arrastrar archivos locales sobre la tabla los sube a
  la carpeta nube actual y arrastrar filas remotas sobre una carpeta anclada
  descarga ahí.
* **Atajos**: `F5` y `Ctrl+R` refrescan, `Alt+←` vuelve atrás, `F2` renombra,
  `Delete` envía a la papelera.

### Flujo de proveedor

| Estado al iniciar | Comportamiento |
|---|---|
| 0 cuentas sincronizadas | `DialogoNuevaCuenta` → OAuth → ventana |
| 1 cuenta | entra directamente |
| 2+ cuentas | `SelectorProveedor` (tarjetas con icono/marca y cuenta) |

Cambiar de proveedor en la cabecera activa una `SesionUI` distinta: cada una
conserva su `MotorSync`, su `EstadoDB`, su `GestorTransferencias` y su
`ModeloExplorador`, así que las colas siguen y los estados no se mezclan.

---

## 6. Suites ofimáticas (ONLYOFFICE, LibreOffice, WPS, Calligra) y temporales

`gonduo/ofimatica.py` detecta las **4 suites ofimáticas principales de
Linux** — binarios nativos y Flatpaks (`org.onlyoffice.desktopeditors`,
`org.libreoffice.LibreOffice`, `com.wps.Office`, `org.kde.calligra`) — y usa
la preferida (`Settings ▸ Office suite`, por defecto la primera detectada).
Si no se detecta **ninguna**, la app no abre a ciegas: muestra un error claro
indicando que no hay ninguna de esas suites instalada.

> **Compatibilidad garantizada con ONLYOFFICE.** Gonduo se ha probado y
documentado con ONLYOFFICE Desktop Editors (incluido el conversor `x2t` para
*Convertir copia*). LibreOffice, WPS Office y Calligra se abren con la misma
orden, pero la pre-validación/conversión se apoya en ONLYOFFICE; si usas un
modo estricto o quieres el comportamiento garantizado, instala ONLYOFFICE.

`gonduo/onlyoffice.py` resuelve la ruta, la traduce al host si estamos en
Flatpak (`rutas.ruta_host`), **pre-valida el archivo** y prueba en orden:

1. `config.onlyoffice_cmd` (plantilla con `{archivo}`, editable en *Settings*).
2. Flatpak: `flatpak-spawn --host flatpak run org.onlyoffice.desktopeditors <ruta-host>`
   (requiere `--talk-name=org.freedesktop.Flatpak`).
3. Flatpak: `flatpak-spawn --host xdg-open <ruta-host>`.
4. `xdg-open` (portal `OpenURI`).
5. Host: `flatpak run`, `onlyoffice-desktopeditors`/`desktopeditors`, `xdg-open`.

Antes de abrir un archivo *Online-only* se descarga al espejo; un documento
nativo de Google se exporta a `cache/onlyoffice/<perfil>/` (escritura atómica y
validación del resultado).

### Pre-validación (evita «El formato del archivo no es compatible»)

`onlyoffice.validar_archivo()` comprueba existencia, tamaño > 0, extensión
soportada y **contenido real** (`ooxml.validar_contenido`):

| Extensión | Comprobación |
|---|---|
| `.docx/.xlsx/.pptx` (y `.odt/.ods/.odp`) | firma ZIP + partes obligatorias (`word/document.xml`, `xl/workbook.xml`, `ppt/presentation.xml`, `content.xml`) |
| `.pdf` | firma `%PDF-` y `%%EOF` final |
| `.doc/.xls/.ppt` | firma OLE2 (`\xd0\xcf\x11\xe0`) |
| `.rtf` | `{\rtf` |
| `.txt/.csv/.md` | texto sin bytes binarios y decodificable |

Cualquier archivo que sea una página HTML o un JSON de error (típico de una
sincronización fallida) se rechaza con ese motivo concreto. Si no es válido,
la app **no lanza ONLYOFFICE** y muestra un diálogo con el motivo real (ruta,
extensión, tamaño, MIME) y las alternativas:

- **Reintentar descarga/exportación** (re-descarga del espejo o re-exporta el
  documento nativo de Google),
- **Convertir copia a DOCX/XLSX/PPTX** (`onlyoffice.convertir_copia`: usa el
  conversor `x2t` que trae el Flatpak de ONLYOFFICE y, si no está, los
  generadores OOXML de `gonduo/ooxml.py`),
- **Abrir con el visor del sistema** (`xdg-open`).

`DEFAULT_IGNORE` cubre temporales propios (`.gonduo-tmp-*`), heredados
(`.cws-tmp-*`, `.gdrive-tmp-*`, para no sincronizar restos de versiones
anteriores) y de ofimática/ONLYOFFICE: `~$*`, `$~*`, `.~lock.*`, `.~*`, `~.~*`,
`.onlyoffice*`, `*.onlyoffice`, `*.tmp`, `*.temp`, `*.part`, `*.swp`,
`*.crdownload`, `*~`, `.DS_Store`, `Thumbs.db`… De modo que el `debounce` y la
supresión de eco no suben locks ni disparan conflictos falsos.

---

## 6.1. Tema coherente del sistema (claro/oscuro)

`gonduo/gui/tema.py` aplica un **tema único** a toda la aplicación
(ventana principal, `QDialog`, `QMessageBox`, `QMenu`, `QComboBox`, `QCheckBox`,
`QLineEdit`, tablas, tarjetas de proveedor):

- Detecta el esquema del escritorio en este orden: `GONDUO_TEMA`
  (`claro`/`oscuro`), `QStyleHints.colorScheme()` (Wayland/portal), `QPalette`
  activa y `gsettings` (`org.gnome.desktop.interface color-scheme`).
- Construye una `QPalette` completa (grupos `Activo`, `Inactivo`,
  `Deshabilitado`, incluido `PlaceholderText`) y genera la hoja de estilos
  sustituyendo tokens semánticos (`fondo`, `texto`, `borde`, `acento`,
  `seleccion`…). **No existe** un selector universal que fije un color de texto,
  ni colores hardcodeados en estilos inline; los widgets con estilos propios
  (`QProgressBar::chunk`, iconos de estado) leen los tokens activos.
- Escucha `colorSchemeChanged` y re-aplica el tema si el escritorio cambia.

Así los diálogos *Settings* y *Connect an account* dejan de verse con fondo
oscuro y etiquetas en negro: etiquetas, subtítulos, checkboxes (también
deshabilitados), placeholders y botones usan los colores del tema con
contraste suficiente.

## 7. Motor de sincronización

```
           ┌──────────── inotify (watchdog) ─────────────┐
           │                                             ▼
 ~/Gonduo/... ───────────────────────► cola de eventos
           ▲                                             │
           │                                             ▼
           │                                    hilo del motor ──► API del proveedor
           │                                             ▲
           └── changes().list() / delta queries ─────────┘
```

1. **Debounce**: una ráfaga de guardados se agrupa en un único evento.
2. **Supresión**: lo que escribe el motor se marca como suprimido unos segundos.
3. **Escritura atómica**: descarga a `.gonduo-tmp-XXXX` en la misma carpeta y
   `os.replace`.
4. **Hash del proveedor**: `algoritmo_hash` es `md5` en Google y `sha1` en
   OneDrive; si la cuenta no expone hash, se compara la huella
   `size + modifiedTime`. El hash guardado evita ecos y detecta conflictos.
5. **Conflictos**: si local y nube cambiaron, la versión local se conserva como
   `informe (conflicto <equipo> <fecha>).docx`, se sube como archivo nuevo y se
   descarga la versión remota. Nunca se pierde información.
6. **Solo nube / fijado**: `liberar_espacio()` borra la copia local, marca
   `en_nube=1` y el motor ignora el borrado local (no borra la nube);
   `descargar_archivo()` / `fijar_local()` la restauran.
7. **inotify agotado**: si no se pueden crear *watches*, se usa
   `PollingObserver` automáticamente (ver `flatpak/README.md`).

---

## 8. Flatpak

Manifiesto, `.desktop`, metadatos AppStream e iconos en [`flatpak/`](flatpak/README.md);
el instalador es [`scripts/instalar-flatpak.sh`](scripts/instalar-flatpak.sh) y el
desinstalador/limpiador es [`scripts/desinstalar-flatpak.sh`](scripts/desinstalar-flatpak.sh)
(ver §3.2 y §3.3 para la matriz completa de desinstalación):

* App ID `io.github.cmaz112.Gonduo` (repositorio:
  https://github.com/Cmazu112/Gonduo).
* Estado de distribución: el manifiesto se compila en local con
  `flatpak-builder` (`--user --install`); todavía no hay paquete binario de un
  clic en Flathub.
* Permisos mínimos: red, Wayland/X11, `~/Gonduo:create`, directorios
  XDG para *Quick access*, notificaciones/bandeja y `flatpak-spawn` para
  ONLYOFFICE.
* Todos los datos (`perfiles.json`, `estado.db`, `token.json`,
  `credentials.json`, `config.json`, caché) quedan en
  `~/.var/app/io.github.cmaz112.Gonduo/{data,config,cache}`.
* Build manual (lo que el script automatiza):

```bash
flatpak install -y --user flathub org.freedesktop.Platform//25.08 \
  org.freedesktop.Sdk//25.08
cd flatpak
# El generador rechaza PySide6 salvo con esta variable; --prefer-wheels evita
# compilar cryptography/cffi (necesitan Rust) y baja PySide6-Essentials.
FLATPAK_PIP_GENERATOR_ALLOW_RESTRICTED_MODULES=1 \
flatpak-pip-generator --runtime=org.freedesktop.Sdk//25.08 \
  --prefer-wheels=PySide6-Essentials,shiboken6,cryptography,cffi,watchdog \
  --output python3-requirements PySide6-Essentials watchdog requests \
  google-api-python-client google-auth google-auth-oauthlib
cd ..
flatpak-builder --user --install --force-clean build-dir \
  flatpak/io.github.cmaz112.Gonduo.yml
```

Notas de portales, `inotify` y traducción de rutas para ONLYOFFICE del host en
[`flatpak/README.md`](flatpak/README.md).

---

## 9. Línea de comandos

```bash
python Gonduo.py gui
python Gonduo.py login --proveedor google      # o: onedrive
python Gonduo.py perfiles                      # lista cuentas/perfiles
python Gonduo.py sync [--perfil ID] [--tray]
python Gonduo.py once [--perfil ID]            # un ciclo y sale
python Gonduo.py status -a [--perfil ID]
python Gonduo.py info [--proveedor onedrive]
python Gonduo.py config --force
python Gonduo.py reset -y                     # borra estado.db del perfil
python Gonduo.py reset --fabrica -y           # reset de fábrica (ver §10.2)
```

Sin `--perfil`, los comandos usan el último perfil sincronizado; si no hay
perfiles, mantienen el modo legado de Google Drive con `--config`/`--folder`.

Para el demonio en segundo plano se incluye `systemd/gonduo.service`
(ajusta la ruta del proyecto y ejecuta `python Gonduo.py sync [--perfil ID]`).

---

## 10. Pruebas

```bash
./venv/bin/ruff check gonduo Gonduo.py tests
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests -q
```

Cubren: motor (subida/descarga, anti-eco, conflictos, delta, borrado remoto,
fijado/solo nube), migración SQLite, ignorados de oficina/ONLYOFFICE,
adaptador OneDrive con `SesionFalsa` (paginación, delta, upload session,
descarga), OAuth Microsoft (PKCE, refresco, permisos 0600), perfiles y selector
inicial, rutas e identidad Gonduo + migración de estado legado, lanzador
ONLYOFFICE (host y Flatpak simulados, **pre-validación de contenido y
conversión de copia**), detector de las 4 suites ofimáticas (binarios y
Flatpak simulados), reset de fábrica y alias/carpetas espejo sin colisiones,
tema coherente (paleta, QSS y contraste WCAG de los pares texto/fondo en claro
y oscuro) y GUI `offscreen` (columnas, barra lateral con pines, migas
clicables, cierre a la bandeja, logo del proveedor en menú contextual, dock de
actividad oculto y cambio de proveedor en caliente).

---

## 10.1. Limpieza, renombrado y migración

Esta entrega unifica todo bajo **Gonduo** (`io.github.cmaz112.Gonduo`):

* **Renombrado**: paquete `gonduo/`, entrada `Gonduo.py`, comandos
  `gonduo` / `gonduo-gui`, manifiesto y metadatos Flatpak, `.desktop`,
  servicio `systemd/gonduo.service`, rutas XDG (`~/.local/share/gonduo`,
  `~/.config/gonduo`, `~/.cache/gonduo`) y carpeta espejo
  `~/Gonduo/<Proveedor>/<perfil>`.
* **Retirado**: shim `drive.py`, explorador heredado de dos paneles
  (`gui/modelos.py`, `gui/paneles.py` y sus métodos/entradas de menú) y
  dependencias externas equivalentes.
* **Compatibilidad mínima**: solo la migración de estado de versiones
  anteriores. `rutas.migrar_estado_legado()` (llamada al arrancar GUI y CLI)
  mueve una sola vez `~/.local/{share,config}/cloud-workspace` o `.../gdrive-sync`
  a `gonduo/`, renombra `~/CloudWorkspace` → `~/Gonduo` y corrige
  `sync_folder` en `perfiles.json`. Los prefijos de temporales antiguos se
  mantienen en `ignore_patterns` para no sincronizar restos.
* **Pendiente (no bloquea)**: `TODO(modo-rapido)` en `gui/selector.py` y
  `config.py` para la conexión rápida con un `client_id` público cuando el
  proyecto lo publique; el flujo actual es **BYO** (`credentials.json` /
  pegar `client_id`).

---

## 10.2. Reset de fábrica (empezar de cero)

Para repetir una prueba de ingreso como si Gonduo se ejecutara por primera
vez:

```bash
python Gonduo.py reset --fabrica            # pide confirmación
python Gonduo.py reset --fabrica -y         # sin preguntar
```

También desde la GUI: **Configuración → Restablecer Gonduo (de fábrica)…**
(con confirmación explícita y opción *Conservar las carpetas espejo*).

Para borrar **una sola cuenta** (por ejemplo tras una prueba fallida) sin
perder las demás: desplegable de cuentas de la cabecera → **Eliminar cuenta…**,
barra lateral, o **Configuración → Cuentas conectadas → Eliminar cuenta…**. Se
detiene su motor, se borra su perfil (`perfiles/<id>/`, con `token.json`,
`config/` y `estado.db`) y las casillas permiten borrar también su **carpeta
espejo** (`~/Gonduo/<Proveedor>/<alias>`) para liberar el nombre y volver a
conectar la cuenta desde cero. Si se elimina la última cuenta, Gonduo vuelve
al asistente inicial.

Qué elimina (el comando imprime la lista exacta antes de borrar):

* `~/.local/share/gonduo/perfiles/` completo: cada perfil con su `config/`
  (`config.json`, `credentials.json`, `token.json`, `sync.lock`), su `cache/`
  y su `estado.db` (+ `-wal`/`-shm`).
* `~/.local/share/gonduo/perfiles/perfiles.json` (registro de cuentas).
* Carpetas de perfiles que quedaron sin entrada en el registro.
* `~/.config/gonduo/ajustes.json` y `~/.cache/gonduo/`.
* Las carpetas espejo `~/Gonduo/GoogleDrive/*` y `~/Gonduo/OneDrive/*`
  de cada cuenta **y las huérfanas** de pruebas anteriores
  (`onedrive-microsoft-account-2`, `onedrive-ana-example-com`, …).
* `~/.local/share/gonduo` y `~/.config/gonduo` si quedan vacías.

Bajo Flatpak, esas rutas viven en
`~/.var/app/io.github.cmaz112.Gonduo/{data,config,cache}` y la carpeta
espejo sigue en `~/Gonduo/…` del host.

`gonduo.reset.restablecer(gestor, borrar_espejos=False)` conserva los
archivos espejo si solo se quiere limpiar el estado de la app.

---

## 11. Limitaciones conocidas

* **No es Streaming/FUSE**: todo lo descargado vive en la carpeta espejo; *Free
  up space* conserva el archivo en la nube y lo descarga bajo demanda al abrirlo
  (la carpeta espejo no es un FS virtual).
* **OneDrive**: el hash de contenido es `sha1Hash`; algunas cuentas empresariales
  no lo exponen y se usa `size + lastModifiedDateTime` como huella.
* **ONLYOFFICE vía portal `OpenURI`**: puede entregar una copia en el document
  portal; el flujo por defecto usa `flatpak-spawn --host` para abrir la ruta
  real y que `inotify` vea los cambios.
* **Google Docs** se exportan a Office y no se pueden editar de vuelta en Google
  desde el archivo local.
* **Compartido conmigo** no se sincroniza (el escaneo parte de la raíz del
  usuario).
* Los permisos POSIX no viajan a la nube.

## 12. Solución de problemas

| Síntoma | Causa / solución |
|---|---|
| `Ya hay un sincronizador activo` | queda un `sync.lock`; comprueba con `status` |
| `No hay credenciales válidas` | reconecta la cuenta desde la GUI o `login` |
| `Signal source has been deleted` (versiones antiguas) | corregido manteniendo viva la fuente de señales hasta entregar el resultado en el hilo de UI |
| `inotify watch limit reached` | aplica `fs.inotify.max_user_watches=524288` en el host; el motor además cae a polling |
| Ficheros subidos en bucle | revisa que `ignore_patterns` cubra los temporales de tu editor |
| «No hay suite ofimática instalada» | instala ONLYOFFICE, LibreOffice, WPS Office o Calligra; la compatibilidad garantizada es ONLYOFFICE |
| «El alias … no está disponible» | el nombre de cuenta ya lo usa otra cuenta o su carpeta espejo existe; elige otro alias |
| La `X` no cierra la app | es lo esperado: se minimiza a la bandeja. Usa *Salir por completo* en el icono de la bandeja |
| `could not load the Qt platform plugin "xcb"` | `sudo apt install libxkbcommon-x11-0 libegl1 libgl1` |
| No abre ONLYOFFICE en Flatpak | comprueba `flatpak install org.onlyoffice.desktopeditors` y el permiso `org.freedesktop.Flatpak`, o define el comando en *Settings* |
| «El formato del archivo no es compatible» | el archivo no es un documento real (0 bytes, HTML/JSON de error, texto plano con extensión Office o Google Doc sin exportar). La app ya lo pre-valida y ofrece *Reintentar* / *Convertir copia* / *Abrir con el visor del sistema* |
| Diálogos con texto ilegible / fondo oscuro | el tema se toma del escritorio (`GONDUO_TEMA=claro` o `oscuro` para forzarlo) |
| `flatpak uninstall` dejó `~/.var/app/io.github.cmaz112.Gonduo/`, `gonduo-origin` o `build-dir` | es lo esperado: `flatpak uninstall` solo quita la app. Ejecuta `./scripts/desinstalar-flatpak.sh --purgar-datos --limpiar-build --retirar-origen` (ver §3.2–§3.3) |
| La desinstalación dice que la app está en ejecución o falla `--system` | cierra Gonduo desde la bandeja (*Salir por completo*) o ejecuta `flatpak kill io.github.cmaz112.Gonduo`; el sistema necesita `sudo flatpak uninstall --system io.github.cmaz112.Gonduo` |

---

## 13. Desarrollo desde el código fuente / Development (from source)

### Español

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install -e .            # instala los comandos gonduo y gonduo-gui
python Gonduo.py gui         # o: gonduo-gui
```

Dependencias del sistema para Qt6 en distribuciones mínimas:

```bash
sudo apt install libxkbcommon-x11-0 libegl1 libgl1
```

### English

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install -e .            # provides the gonduo and gonduo-gui commands
python Gonduo.py gui         # or: gonduo-gui
```

Qt6 system dependencies on minimal distributions:

```bash
sudo apt install libxkbcommon-x11-0 libegl1 libgl1
```
