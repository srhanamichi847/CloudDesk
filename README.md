# Gonduo

[![Language](https://img.shields.io/badge/lang-English-2563eb)](README.md) [Español](README.es.md)

> **Language:** you are reading the English documentation · [Leer en español](README.es.md)

**Gonduo** is a multi-cloud **desktop workspace for Linux** that keeps
**Google Drive** and **OneDrive** side by side in an **Explorer-style PySide6
UI**, with isolated per-account profiles, alias-based mirror folders, instant
**ES / EN** localization and **three-way file transfers** (PC → cloud,
cloud → PC and cloud ↔ cloud).

It is not a FUSE/streaming mount: it is a **mirror sync** engine (like the
OneDrive/Google Drive desktop clients) where files live in a real local folder,
`Online-only` items are downloaded on demand, and edits flow both ways without
loops, echoes or silent data loss.

Under the hood a single worker thread handles the mirror engine with `inotify`
(`watchdog`) detection, per-profile SQLite state (provider hash + mtime), atomic
writes, echo suppression, `debounce`, and a `QThreadPool` so the UI never
freezes.

---

## Table of contents

1. [What Gonduo does](#1-what-gonduo-does)
2. [Key features](#2-key-features)
3. [Architecture](#3-architecture)
4. [Install](#4-install)
5. [Connecting accounts (BYO OAuth)](#5-connecting-accounts-byo-oauth)
6. [The graphical interface](#6-the-graphical-interface)
7. [Copy / move in three directions](#7-copy--move-in-three-directions)
8. [Office suites (ONLYOFFICE, LibreOffice, WPS, Calligra)](#8-office-suites-onlyoffice-libreoffice-wps-calligra)
9. [System theme (light / dark)](#9-system-theme-light--dark)
10. [Sync engine](#10-sync-engine)
11. [Flatpak packaging](#11-flatpak-packaging)
12. [Command line](#12-command-line)
13. [Testing and linting](#13-testing-and-linting)
14. [Factory reset, account deletion and migration](#14-factory-reset-account-deletion-and-migration)
15. [Known limitations](#15-known-limitations)
16. [Troubleshooting](#16-troubleshooting)
17. [Documentation index](#17-documentation-index)
18. [Development from source / Desarrollo (desde el código fuente)](#18-development-from-source--desarrollo-desde-el-código-fuente)

---

## Screenshots

| Account picker | Main window (Drive + OneDrive) | Copy to… |
|---|---|---|
| ![Account picker](capturas/01-bienvenida.png) | ![Main window](capturas/02-principal.png) | ![Copy to…](capturas/03-copiar.png) |

| Move confirmation | Transfer queue / activity |
|---|---|
| ![Move confirmation](capturas/04-mover.png) | ![Transfer queue](capturas/05-actividad.png) |

---

## 1. What Gonduo does

| You want to… | Gonduo gives you… |
|---|---|
| Work with **Google Drive and OneDrive** from one app | Both providers behind the same `ClienteNube` interface, switchable at any time |
| Keep **several accounts** without mixing data | One isolated profile per account: own `token.json`, `credentials.json`, `config/`, `estado.db`, cache and mirror folder |
| Have **predictable local folders** | Mirror folder named after the account **alias** (`~/Gonduo/OneDrive/ana-personal`), never an opaque ID and never suffixed with `-2` |
| **Copy files** between the PC and the cloud | `PC → Drive`, `Drive → PC` and `Drive ↔ Drive` (across accounts/providers) with conflict handling and progress |
| **Open documents** with your office suite | Auto-detects ONLYOFFICE Desktop Editors, LibreOffice, WPS Office and Calligra Suite (native + Flatpak) |
| Keep the app **out of your way** | Minimize to tray on close, clickable breadcrumbs, system light/dark theme, ES/EN on the fly |

---

## 2. Key features

| Area | Details |
|---|---|
| **Providers** | Google Drive (`changes().list()` + `pageToken`, MD5, export of Docs/Sheets/Slides) and OneDrive (Microsoft Graph, *delta queries*, SHA-1, *upload sessions*) behind the common `ClienteNube` interface |
| **Isolated profiles** | One profile per account with its own `config/`, `estado.db`, `cache/` and mirror folder; tokens and states are never shared. The **mirror folder uses the account alias** (`~/Gonduo/OneDrive/ana-personal`) with no numeric suffix: if the alias is taken, the app blocks it and asks for another one |
| **Startup rules** | 0 accounts → onboarding wizard; 1 account → straight into the window; 2+ accounts → account picker |
| **Hot account switching** | Header dropdown, **Cloud Accounts** sidebar rows and the tray icon all trigger the same activation path: the visible session changes while every queue, model and database stays isolated |
| **Account deletion** | *Delete account…* stops that account's motor, removes its profile (`token.json`, `credentials.json`, `config/`, `estado.db`) and can also delete its **mirror folder** to free the alias. Deleting the last account returns to the first-run wizard |
| **Factory reset** | Available **only in Settings** (and from the CLI), with explicit confirmation and an option to keep mirror folders |
| **UI** | Explorer/OneDrive replica: *Quick access* with pins, *Cloud Accounts*, *This PC*, *Network*; table with `Name / Status / Date modified / Type / Size`; full context menu; hidden activity dock |
| **Languages** | Spanish and English across the **whole** UI (window, sidebar, table, status column, context menus, dialogs, Settings). System detection, persisted in `ajustes.json`/`config.json`, instant switching (`Idioma / Language` in Settings or the `ES`/`EN` selector in the connection dialog) |
| **Three-way transfers** | *Copy to…* / *Move to…* / *Paste* for **PC → cloud**, **cloud → PC** and **cloud ↔ cloud**; isolated Flatpak staging, conflict resolution without silent overwrite, `ignore_patterns`, per-task progress and cancel |
| **Online-only / pinned** | *Free up space* removes the local copy and keeps the cloud one; *Always keep on this device* pins it and downloads on demand |
| **Office suites** | Auto-detects **ONLYOFFICE Desktop Editors**, **LibreOffice**, **WPS Office** and **Calligra Suite** (native binaries and Flatpaks; from inside Flatpak via `flatpak-spawn --host`). Clear error when none is installed. **Guaranteed compatibility: ONLYOFFICE** |
| **Visual identity** | Gonduo's own app icon (window, taskbar, `.desktop`, Flatpak) and Google Drive/OneDrive logos in the picker, header, sidebar and context menu |
| **Isolation** | Under Flatpak every XDG path lives in `~/.var/app/io.github.cmaz112.Gonduo/`; the mirror folder stays at `~/Gonduo/...` on the host |
| **Testing** | Engine, conflicts, providers (OneDrive with a fake session), profiles, picker, ONLYOFFICE, cross-copy manager and `offscreen` GUI tests |

---

## 3. Architecture

```
                    ┌──────────────────────────── GUI (PySide6) ───────────────────────────┐
                    │  selector.py (startup/onboarding)  ventana.py (Explorer + hot swap)  │
                    │  barra_lateral.py  explorador.py  menu_contexto.py  actividad.py     │
                    │  copias.py (PC ↔ cloud, cloud ↔ cloud, staging)                       │
                    └───────────────┬───────────────────────────────┬──────────────────────┘
                                    │ per profile                   │
                          ┌─────────▼─────────┐            ┌────────▼─────────┐
                          │  SesionUI (queue,  │            │  onlyoffice.py   │
                          │  model, motor, db) │            │  Flatpak launcher│
                          └─────────┬─────────┘            └────────┬─────────┘
                                    │                               │ flatpak-spawn/xdg-open
                    ┌───────────────▼─────────────┐                 ▼
                    │  MotorSync (1 thread)        │          Host ONLYOFFICE
                    │  inotify + debounce + echo   │
                    │  per-profile SQLite          │
                    └───────────────┬─────────────┘
                                    │ ClienteNube (common interface)
                    ┌───────────────┴───────────────┐
                    ▼                               ▼
          nube/google.py (ClienteDrive)   nube/onedrive.py (ClienteOneDrive)
          auth.py (OAuth 2.0)             nube/auth_onedrive.py (PKCE + loopback)
```

### Folder layout

```
Gonduo.py                  # GUI/CLI entry point (delegates to gonduo.cli)
gonduo/
  __init__.py                 # package version
  rutas.py                    # XDG/Flatpak paths, APP_ID, APP_DIR, ruta_host(), legacy migration
  perfiles.py                 # Perfil, GestorPerfiles, estado_inicio()
  config.py                   # per-profile Config + AjustesGlobales + DEFAULT_IGNORE
  estado.py                   # SQLite (migrations, pinned/online flags, safe upsert)
  sync.py                     # generic MotorSync + local watcher + polling fallback
  copias.py                   # cross-copy manager: PC → cloud, cloud → PC, cloud ↔ cloud
  onlyoffice.py               # file validation + ONLYOFFICE launcher (Flatpak/host)
  ooxml.py                    # real DOCX/XLSX/PPTX/PDF generators/validator
  servicio.py                 # crear_cliente() and abrir_sesion() per profile
  cli.py                      # login/gui/sync/once/status/perfiles/config/reset
  auth.py                     # Google OAuth 2.0 (thread-safe HTTP transport)
  tray.py                     # optional tray icon (--tray)
  nube/
    base.py                   # ClienteNube (ABC), ArchivoRemoto, CambioRemoto, LoteCambios
    google.py                 # Google Drive adapter (MD5 hash, export)
    onedrive.py               # Microsoft Graph adapter (delta, upload sessions, SHA-1)
    auth_onedrive.py          # OAuth2 PKCE + refresh + isolated token
    oauth_local.py            # shared loopback server for OAuth
  gui/
    tema.py                   # system theme: QPalette + QSS tokens
    app.py                    # startup + elegir_perfil_inicial()
    selector.py               # SelectorProveedor, DialogoNuevaCuenta, conectar_nueva_cuenta()
    ventana.py                # VentanaPrincipal (header, sessions, actions, copies)
    barra_lateral.py          # Quick access + pins, Cloud Accounts, This PC, Network
    explorador.py             # ModeloExplorador + VistaTabla (5 columns, drag & drop)
    menu_contexto.py          # ContextoMenu + construir_menu_contexto()
    actividad.py              # activity dock (hidden by default)
    transferencias.py         # GestorTransferencias (QThreadPool)
    dialogos.py               # DialogoCuenta (Google), DialogoCuentaMS, dialogs, help panels
    tareas.py                 # QRunnable + signals (signal source kept alive)
    recursos.py               # QPainter icons (Gonduo + providers)
flatpak/
  io.github.cmaz112.Gonduo.yml
  io.github.cmaz112.Gonduo.desktop
  io.github.cmaz112.Gonduo.metainfo.xml
  io.github.cmaz112.Gonduo.svg
  README.md                   # permissions, portals, inotify, build
docs/                         # authentication, risks, install guide, real-account checklist
tests/                        # pytest (offscreen, no network)
systemd/gonduo.service     # optional background daemon
```

---

## 4. Install

> **Honest note — how Gonduo is distributed today:** Gonduo is **not yet
> published as a one-click binary on Flathub**. The official flow compiles the
> Flatpak manifest **on your machine** with `flatpak-builder` and installs it
> with `--user --install`. The first build downloads the Freedesktop runtime
> and SDK (~1.5–2 GB) plus the PySide6 wheels and takes a while; later builds
> reuse the cache. This is exactly what `./scripts/instalar-flatpak.sh` does.

### 4.1 Quick install — run one block for your distribution

Requirements: Linux with Flatpak support, `git`, `flatpak-builder`, the
`flathub` remote and network access. Pick your distribution and run the whole
block:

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

> **Clone path matters:** use `~/gonduo-src` (or any folder other than
> `~/Gonduo`). `~/Gonduo/` is the default **mirror folder root** and the
> Flatpak sandbox gets access to it (`--filesystem=~/Gonduo:create`); putting
> the repository there would mix source code with synced files.

What `./scripts/instalar-flatpak.sh` does (bilingual ES/EN output):

1. checks `flatpak`, `flatpak-builder` and the `flathub` remote;
2. installs `org.freedesktop.Platform//25.08` and `org.freedesktop.Sdk//25.08`
   if they are missing;
3. generates `flatpak/python3-requirements.json` (only if missing) with
   `flatpak-pip-generator` inside a temporary Python venv, so it never touches
   your system Python;
4. builds and installs the app with `flatpak-builder --user --install`.

Options: `./scripts/instalar-flatpak.sh --requisitos` (regenerate the Python
requirements), `--limpiar` (remove `build-dir` afterwards), `--ayuda`;
`FLATPAK_INSTALL_FLAGS="--system"` installs runtime/SDK system-wide.

After installing:

```bash
flatpak run io.github.cmaz112.Gonduo
flatpak run --command=gonduo io.github.cmaz112.Gonduo --help
```

Gonduo appears as **Gonduo** in the applications menu. App data lives inside
the sandbox at `~/.var/app/io.github.cmaz112.Gonduo/`; the mirror folder stays
at `~/Gonduo/` on the host. Optional office suite for editing:

```bash
flatpak install --user flathub org.onlyoffice.desktopeditors
```

### 4.2 Quick uninstall — run one block

From the cloned repository (`~/gonduo-src`):

**Interactive uninstall (asks about each cleanup; safe default: keep everything):**

```bash
./scripts/desinstalar-flatpak.sh
```

**Uninstall the app and keep your data (accounts, tokens, state, mirror):**

```bash
./scripts/desinstalar-flatpak.sh --conservar-datos
```

Equivalent plain Flatpak command (it does not clean extra folders):

```bash
flatpak uninstall --user io.github.cmaz112.Gonduo
```

**Uninstall the app and delete its data:**

```bash
./scripts/desinstalar-flatpak.sh --purgar-datos
```

Equivalent direct Flatpak commands (the second line guarantees the data folder
is gone):

```bash
flatpak uninstall --user --delete-data io.github.cmaz112.Gonduo
rm -rf ~/.var/app/io.github.cmaz112.Gonduo
```

**Uninstall everything requested (app + data + build/cache + local origin):**

```bash
./scripts/desinstalar-flatpak.sh --purgar-datos --limpiar-build --retirar-origen --si
```

Flags of `./scripts/desinstalar-flatpak.sh` (bilingual ES/EN help with
`--ayuda`):

| Flag | Effect |
|---|---|
| `--purgar-datos` | Remove `~/.var/app/io.github.cmaz112.Gonduo/` (asks confirmation; `--si` skips it) |
| `--conservar-datos` | Keep app data without asking |
| `--limpiar-build` | Remove `build-dir`, `.flatpak-builder`, `flatpak/.flatpak-builder` and `~/.cache/flatpak-builder` (asks confirmation) |
| `--limpiar-runtime` | Run `flatpak uninstall --unused --user` (removes only unused runtimes/SDK) |
| `--retirar-origen` | Remove the local `gonduo-origin` remote if it exists and no other app uses it |
| `--solo-desinstalar` | Only uninstall the app; no cleanup offers |
| `--si`, `--yes`, `-y` | Answer yes to confirmations of explicitly requested actions (does not enable cleanups by itself) |
| `-h`, `--help`, `--ayuda` | Show bilingual help |

With **no flags** the script uninstalls the app and then asks interactively
about data, build/cache and `gonduo-origin` (default answer: no). On a
non-interactive terminal every confirmation defaults to no unless `--si` is
used with explicit flags.

### 4.3 What each uninstall step removes — and what it leaves intact

| Item | Removed by | What happens / notes |
|---|---|---|
| App installation: `~/.local/share/flatpak/app/io.github.cmaz112.Gonduo/` (user) or `/var/lib/flatpak/app/io.github.cmaz112.Gonduo/` (system), plus menu/icon exports | `flatpak uninstall --user io.github.cmaz112.Gonduo` (or `--system`) | Removes the app itself. `flatpak uninstall` alone **keeps** `~/.var/app/io.github.cmaz112.Gonduo/` and any `gonduo-origin` remote. |
| App data: `~/.var/app/io.github.cmaz112.Gonduo/` (profiles, `credentials.json`, `token.json`, `config.json`, `perfiles.json`, `estado.db`, cache) | `flatpak uninstall --delete-data`, the script with `--purgar-datos`, or `rm -rf` | Irreversible. Plain `flatpak uninstall` keeps it; the script keeps it unless you request or confirm `--purgar-datos`. |
| Mirror folder `~/Gonduo/` (your synced files) | **Never** removed by Flatpak or by the script | It contains your own files. Delete it manually only if you no longer need it (check the path first): `rm -rf ~/Gonduo` |
| Local remote/origin `gonduo-origin` (only if you registered it) | Script with `--retirar-origen`, or `flatpak remote-delete --user gonduo-origin` | Not removed by `flatpak uninstall`. The script skips it if another app uses that origin. |
| Build/cache: `build-dir`, `.flatpak-builder`, `flatpak/.flatpak-builder`, `~/.cache/flatpak-builder` | Script with `--limpiar-build`, or `rm -rf` manually | Build artifacts from `flatpak-builder`; they stay unless requested. |
| Cloned repository `~/gonduo-src` | **Not** removed by the script | Remove manually after uninstalling: `cd ~ && rm -rf ~/gonduo-src` |
| Freedesktop runtime/SDK `org.freedesktop.Platform//25.08` and `org.freedesktop.Sdk//25.08` | Script with `--limpiar-runtime` (`flatpak uninstall --unused --user`), or manual explicit uninstall | Shared runtimes are not removed by app uninstall; `--unused` only removes what no other Flatpak uses. |

Verification commands:

```bash
flatpak list --app --columns=application,origin | grep -i gonduo || echo "not installed"
test -d ~/.var/app/io.github.cmaz112.Gonduo && echo "data exists" || echo "data absent"
flatpak remotes --columns=name | grep -x gonduo-origin || echo "no gonduo-origin"
ls -ld ~/gonduo-src/build-dir ~/gonduo-src/.flatpak-builder ~/.cache/flatpak-builder 2>/dev/null || true
```

Failure behaviour of `./scripts/desinstalar-flatpak.sh`:

* **Missing app/directories are not errors** (the script is idempotent and
  reports each step).
* It **never invokes `sudo`**. If Gonduo is installed system-wide, `--system`
  removal may require authentication; if it fails, the script prints the exact
  `sudo flatpak uninstall --system io.github.cmaz112.Gonduo` fallback and
  continues with local cleanups.
* If another app uses `gonduo-origin`, the script **does not remove it** and
  says so; remove it manually only when it is really unused.
* The script exits with code `0` when every requested step succeeded and `1`
  if any requested step failed (messages show the manual command to retry).

---

## 5. Connecting accounts (BYO OAuth)

Gonduo never ships a client secret: you create your **own** OAuth client
(BYO = *bring your own* credentials) once per account.

### Google Drive

1. Open <https://console.cloud.google.com/> with an active project (the one
   shown next to the logo at the top; if there is none, *New project*), open
   **APIs & services → Library** (☰ menu, top left) and enable
   **Google Drive API**.
2. In **Google Auth Platform** (formerly *OAuth consent screen*), *Get started*
   wizard: choose *External*, and add your address under
   *Audience → Test users* (*Add users*).
3. **Clients → + Create client → Desktop app** (older consoles: *Credentials →
   + Create credentials → OAuth client ID*) → **Create** → **Download JSON**
   right away (the secret is shown only once). Gonduo copies the file into
   the profile from *Connect an account → Google Drive → Select
   credentials.json…* (the file may be named `client_secret_*.json`).
4. Authorize in the browser. The token is stored at
   `<data>/perfiles/<id>/config/token.json` with `0600` permissions.

### OneDrive (Microsoft Graph)

1. Register an application at <https://entra.microsoft.com/>.
2. Under *Authentication → Settings*, enable **Allow public client flows**
   (required for PKCE without a secret).
3. The «Add redirect URI» form **rejects** `http://localhost`
   («Must be a valid URI»): add it in the **Manifest**, inside `publicClient` —
   replace the brackets of `"redirectUris": []` with
   `"redirectUris": ["http://localhost"]` (Microsoft ignores the port on
   `localhost`). Older manifests call the same list `replyUrlsWithType`
   (`[{"url": "http://localhost", "type": "InstalledClient"}]`).
   Gonduo's dialog shows the exact text and a button to copy it.
4. Paste the **Application (client) ID** into the OneDrive dialog (stored as
   `{"client_id": "..."}` in the profile's `credentials.json`).
5. The app uses OAuth 2.0 *authorization code* + PKCE with a
   `http://localhost:<port>/` callback and the scopes
   `Files.ReadWrite offline_access User.Read`.

> CLI: `python Gonduo.py login --proveedor onedrive` creates the profile and
> runs the same flow.

### Google native files policy

Docs/Sheets/Slides are exported to `.docx`/`.xlsx`/`.pptx` inside the mirror
folder (configurable through `sync_google_docs`). **They are not editable back
in Google from the local file**: local edits are uploaded as a new Office file.
The GUI labels them `Google Docs/Sheets/Slides` and, when you press *Open with
ONLYOFFICE*, exports a working copy into the profile cache. OneDrive has no
exportable native documents.

---

## 6. The graphical interface

* **Header**: back/up buttons, the **active provider** button (menu to switch
  accounts hot, add an account, *Delete account…* per account and Settings),
  refresh, **clickable breadcrumbs** (`OneDrive › Documents › Pictures`: every
  segment navigates to that level), search, sync status and the `⋯` menu
  (Settings, Activity, Sync now, *Minimize to tray on close*). The **factory
  reset lives only in Settings**. The pencil icon on the breadcrumbs (or
  `Ctrl+L`) reveals a path field; `Enter` navigates.
* **Close = minimize to tray**: `X` hides the window and keeps syncing; the
  tray icon offers *Show / restore*, *Pause / resume sync*, *Switch account*
  and *Quit completely*. On desktops without a tray, closing quits as usual.
* **Left sidebar**:
  * **Quick access**: local folders pinned with a **pushpin on the right**
    (`Desktop`, `Downloads`, `Documents`, `Pictures` by default when present;
    `+` button to pin more; unpin with the pin).
  * **Cloud Accounts**: one row per registered account with its brand logo;
    the active one is highlighted and clicking another switches accounts hot
    (same path as the header dropdown and the tray).
  * **This PC**: expandable local tree (`QFileSystemModel`, folders only).
  * **Network**: network node.
* **Main table**: columns `Name`, `Status`, `Date modified`, `Type`, `Size`.
  *Status* shows an icon and label (`Synced`, `On this device`, `Online-only`,
  `Pending`, `Conflict`).
* **Context menu** (right click): `View ▸`, `Sort by ▸`, `Refresh`, `Open`,
  `Open with <detected suite>`, `Open with…` (when several suites exist),
  `View online`, `Always keep on this device`, `Free up space`,
  `Copy to…` / `Move to…` / `Paste`, `New ▸ Folder`, `Rename`, `Trash`,
  `Properties`, `Settings`.
  `Open with ONLYOFFICE` appears for `.docx/.doc/.odt/.rtf/.xlsx/.xls/.ods/
  .pptx/.ppt/.odp/...` and for Google native documents (exported to cache).
* **Activity queue**: hidden on startup; open it with the `Activity` button in
  the status bar (with counter) or the `⋯` menu. Progress, percentage and
  per-transfer cancel.
* **Drag and drop**: drop local files onto the table to upload them into the
  current cloud folder; drag cloud rows onto a pinned folder to download there.
* **Shortcuts**: `F5` and `Ctrl+R` refresh, `Alt+←` goes back, `F2` renames,
  `Delete` moves to trash.

### Provider flow

| State at startup | Behaviour |
|---|---|
| 0 synced accounts | `DialogoNuevaCuenta` → OAuth → window |
| 1 account | goes straight in |
| 2+ accounts | `SelectorProveedor` (cards with brand icon and account) |

Switching provider in the header activates a different `SesionUI`: each keeps
its own `MotorSync`, `EstadoDB`, `GestorTransferencias` and `ModeloExplorador`,
so queues keep running and states never mix.

---

## 7. Copy / move in three directions

`gonduo/copias.py` implements the cross-copy manager (pure Python, no Qt):

| Direction | Function | Notes |
|---|---|---|
| **PC → cloud** | `copiar_local_a_nube()` | Recursive, keeps folder structure, respects `ignore_patterns` |
| **Cloud → PC** | `copiar_nube_a_local()` | Recursive; Google native files are exported (`.docx`/`.xlsx`/`.pptx`) |
| **Cloud ↔ cloud** | `copiar_nube_a_nube()` | Downloads to an isolated **staging** folder and uploads to the destination; staging is always removed (success, failure or cancel) |
| Local ↔ local | `copiar_local_a_local()` | Used by *Paste* between two local folders |

* **Conflicts are never overwritten silently**: a `resolver(name, is_dir)`
  callback decides `omitir` / `renombrar` / `sobrescribir`; `None` or a
  cancellation aborts the whole operation.
* **Progress and cancel**: transfers run on a `QThreadPool` worker with a
  cancelable progress dialog; the activity dock reflects the running queue.
* **UI entry points**: *Copy to…* / *Move to…* list *A local folder…* plus every
  registered account (Google Drive / OneDrive). *Paste* drops the last copied
  selection into the current folder. *Move* confirms first and deletes the
  source only after the copy succeeded.

---

## 8. Office suites (ONLYOFFICE, LibreOffice, WPS, Calligra)

`gonduo/ofimatica.py` detects the **four main Linux office suites** —
native binaries and Flatpaks (`org.onlyoffice.desktopeditors`,
`org.libreoffice.LibreOffice`, `com.wps.Office`, `org.kde.calligra`) — and uses
the preferred one (`Settings ▸ Office suite`, default: first detected).
If **none** is found the app does not open blindly: it shows a clear error
explaining that none of those suites is installed.

> **Guaranteed compatibility: ONLYOFFICE.** Gonduo has been tested and
> documented with ONLYOFFICE Desktop Editors (including the `x2t` converter
> used by *Convert copy*). LibreOffice, WPS Office and Calligra are launched
> with the same command, but pre-validation/conversion relies on ONLYOFFICE; if
> you want the guaranteed behaviour, install ONLYOFFICE.

`gonduo/onlyoffice.py` resolves the path, maps it to the host when running
in Flatpak (`rutas.ruta_host`), **pre-validates the file** and tries in order:

1. `config.onlyoffice_cmd` (template with `{archivo}`, editable in *Settings*).
2. Flatpak: `flatpak-spawn --host flatpak run org.onlyoffice.desktopeditors <host-path>`
   (requires `--talk-name=org.freedesktop.Flatpak`).
3. Flatpak: `flatpak-spawn --host xdg-open <host-path>`.
4. `xdg-open` (`OpenURI` portal).
5. Host: `flatpak run`, `onlyoffice-desktopeditors`/`desktopeditors`, `xdg-open`.

Online-only files are downloaded to the mirror first; a Google native document
is exported to `cache/onlyoffice/<profile>/` (atomic write + result validation).

### Pre-validation (avoids «The file format is not supported»)

`onlyoffice.validar_archivo()` checks existence, size > 0, supported extension
and **real content** (`ooxml.validar_contenido`):

| Extension | Check |
|---|---|
| `.docx/.xlsx/.pptx` (and `.odt/.ods/.odp`) | ZIP magic + mandatory parts (`word/document.xml`, `xl/workbook.xml`, `ppt/presentation.xml`, `content.xml`) |
| `.pdf` | `%PDF-` magic and trailing `%%EOF` |
| `.doc/.xls/.ppt` | OLE2 magic (`\xd0\xcf\x11\xe0`) |
| `.rtf` | `{\rtf` |
| `.txt/.csv/.md` | text without binary bytes and decodable |

Anything that is really an HTML page or an error JSON (typical of a failed
sync) is rejected with that specific reason. When invalid, the app **does not
launch ONLYOFFICE** and shows a dialog with the real reason (path, extension,
size, MIME) plus alternatives:

* **Retry download/export** (re-download from the mirror or re-export the
  Google native document),
* **Convert copy to DOCX/XLSX/PPTX** (`onlyoffice.convertir_copia`: uses the
  `x2t` converter bundled in the ONLYOFFICE Flatpak, and falls back to the
  OOXML generators in `gonduo/ooxml.py`),
* **Open with the system viewer** (`xdg-open`).

`DEFAULT_IGNORE` covers our own temp files (`.gonduo-tmp-*`), legacy ones
(`.cws-tmp-*`, `.gdrive-tmp-*`, so leftovers from older versions are never
synced) and office/ONLYOFFICE locks: `~$*`, `$~*`, `.~lock.*`, `.~*`, `~.~*`,
`.onlyoffice*`, `*.onlyoffice`, `*.tmp`, `*.temp`, `*.part`, `*.swp`,
`*.crdownload`, `*~`, `.DS_Store`, `Thumbs.db`… so `debounce` and echo
suppression never upload locks or trigger false conflicts.

---

## 9. System theme (light / dark)

`gonduo/gui/tema.py` applies a **single theme** to the whole application
(main window, `QDialog`, `QMessageBox`, `QMenu`, `QComboBox`, `QCheckBox`,
`QLineEdit`, tables, provider cards):

* Detects the desktop scheme in this order: `GONDUO_TEMA` (`claro`/`oscuro`),
  `QStyleHints.colorScheme()` (Wayland/portal), the active `QPalette` and
  `gsettings` (`org.gnome.desktop.interface color-scheme`).
* Builds a full `QPalette` (groups `Active`, `Inactive`, `Disabled`, including
  `PlaceholderText`) and generates the stylesheet by substituting semantic
  tokens (`fondo`, `texto`, `borde`, `acento`, `seleccion`…). There is **no**
  universal selector forcing a text colour and no hardcoded colours in inline
  styles; widgets with own styles (`QProgressBar::chunk`, status icons) read
  the active tokens.
* Listens to `colorSchemeChanged` and re-applies the theme when the desktop
  switches.

---

## 10. Sync engine

```
           ┌──────────── inotify (watchdog) ─────────────┐
           │                                             ▼
 ~/Gonduo/... ───────────────────────► event queue
           ▲                                             │
           │                                             ▼
           │                                    engine thread ──► provider API
           │                                             ▲
           └── changes().list() / delta queries ─────────┘
```

1. **Debounce**: a burst of saves collapses into a single event.
2. **Suppression**: whatever the engine itself writes is marked suppressed for
   a few seconds.
3. **Atomic writes**: download to `.gonduo-tmp-XXXX` in the same folder and
   `os.replace`.
4. **Provider hash**: `algoritmo_hash` is `md5` on Google and `sha1` on
   OneDrive; when the account exposes no hash, the `size + modifiedTime`
   fingerprint is compared. The stored hash prevents echoes and detects
   conflicts.
5. **Conflicts**: when both local and cloud changed, the local version is kept
   as `report (conflict <device> <date>).docx`, uploaded as a new file and the
   remote version is downloaded. Information is never lost.
6. **Online-only / pinned**: `liberar_espacio()` deletes the local copy, marks
   `en_nube=1` and the engine ignores the local delete (it does not delete the
   cloud); `descargar_archivo()` / `fijar_local()` restore it.
7. **inotify exhausted**: if watches cannot be created, `PollingObserver` is
   used automatically (see `flatpak/README.md`).

---

## 11. Flatpak packaging

Manifest, desktop entry, AppStream metadata and icons live in [`flatpak/`](flatpak/README.md);
the installer is [`scripts/instalar-flatpak.sh`](scripts/instalar-flatpak.sh) and
the uninstaller/cleanup helper is
[`scripts/desinstalar-flatpak.sh`](scripts/desinstalar-flatpak.sh) (see §4.2 and
§4.3 for the full uninstall matrix):

* App ID `io.github.cmaz112.Gonduo` (repository:
  https://github.com/Cmazu112/Gonduo).
* Distribution status: the manifest is built locally with `flatpak-builder`
  (`--user --install`); there is no prebuilt one-click package on Flathub yet.
* Minimal permissions: network, Wayland/X11, `~/Gonduo:create`, XDG
  folders for *Quick access*, notifications/tray and `flatpak-spawn` for
  ONLYOFFICE.
* Every piece of data (`perfiles.json`, `estado.db`, `token.json`,
  `credentials.json`, `config.json`, cache) stays in
  `~/.var/app/io.github.cmaz112.Gonduo/{data,config,cache}`.
* Manual build (what the script automates):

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

Release assets: `flatpak/io.github.cmaz112.Gonduo.yml`, the `.desktop`
entry, the AppStream `metainfo.xml` and the scalable `svg` icon (installed into
`hicolor/scalable/apps`). Notes about portals, `inotify` and host-onlyoffice
path mapping are in [`flatpak/README.md`](flatpak/README.md).

---

## 12. Command line

```bash
python Gonduo.py gui
python Gonduo.py login --proveedor google      # or: onedrive
python Gonduo.py perfiles                      # list accounts/profiles
python Gonduo.py sync [--perfil ID] [--tray]
python Gonduo.py once [--perfil ID]            # one cycle and exit
python Gonduo.py status -a [--perfil ID]
python Gonduo.py info [--proveedor onedrive]
python Gonduo.py config --force
python Gonduo.py reset -y                     # clears the profile's estado.db
python Gonduo.py reset --fabrica -y           # factory reset (see §14)
```

Without `--perfil`, commands use the last synced profile; with no profiles
they keep the legacy single-account Google Drive mode with `--config`/`--folder`.

For a background daemon, `systemd/gonduo.service` is included (adjust the
project path and run `python Gonduo.py sync [--perfil ID]`).

---

## 13. Testing and linting

```bash
./venv/bin/ruff check gonduo Gonduo.py tests
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests -q
```

Coverage: engine (upload/download, anti-echo, conflicts, delta, remote delete,
pinned/online-only), SQLite migration, office/ONLYOFFICE ignores, OneDrive
adapter with `SesionFalsa` (pagination, delta, upload session, download),
Microsoft OAuth (PKCE, refresh, 0600 permissions), profiles and startup
selector, paths and Gonduo identity + legacy state migration, ONLYOFFICE
launcher (host and simulated Flatpak, **content pre-validation and copy
conversion**), detector for the 4 office suites (binaries and simulated
Flatpak), factory reset and alias/mirror folders without collisions, coherent
theme (palette, QSS and WCAG contrast of text/background pairs in light and
dark), cross-copy manager (PC → cloud, cloud → PC, cloud ↔ cloud, staging
cleanup, conflicts, cancellation) and `offscreen` GUI (columns, sidebar with
pins, clickable breadcrumbs, close-to-tray, provider logo in context menu,
hidden activity dock, hot provider switch, account deletion, Settings-only
reset).

---

## 14. Factory reset, account deletion and migration

### Factory reset

To repeat a first-run test as if Gonduo were just installed:

```bash
python Gonduo.py reset --fabrica            # asks for confirmation
python Gonduo.py reset --fabrica -y         # no questions
```

Or from the GUI: **Settings → Reset Gonduo (factory reset)…** (explicit
confirmation plus a *Keep mirror folders* checkbox).

### Deleting a single account

Header account dropdown → **Delete account…**, the sidebar, or **Settings →
Connected accounts → Delete account…**. It stops that account's motor, deletes
its profile (`perfiles/<id>/` with `token.json`, `config/` and `estado.db`) and
the checkbox lets you also delete its **mirror folder**
(`~/Gonduo/<Provider>/<alias>`) to free the name and connect it again from
scratch. Deleting the last account sends Gonduo back to the first-run
wizard.

### What a factory reset removes

(the command prints the exact list before deleting)

* `~/.local/share/gonduo/perfiles/` in full: each profile with its
  `config/` (`config.json`, `credentials.json`, `token.json`, `sync.lock`),
  `cache/` and `estado.db` (+ `-wal`/`-shm`).
* `~/.local/share/gonduo/perfiles/perfiles.json` (account registry).
* Profile folders left without a registry entry, plus the temporary
  `_nueva` folder and any `gonduo-staging-*` copy staging.
* `~/.config/gonduo/` (including `ajustes.json`, `cache/` and legacy
  single-account files such as `credentials.json`, `token.json`,
  `estado.db`, `sync.log`) and `~/.cache/gonduo/`.
* Mirror folders `~/Gonduo/GoogleDrive/*` and `~/Gonduo/OneDrive/*` of
  every account **and orphan** folders from previous tests.
* `~/.local/share/gonduo` and `~/.config/gonduo` themselves when empty.

Under Flatpak those paths live in
`~/.var/app/io.github.cmaz112.Gonduo/{data,config,cache}` while the
mirror folder stays at `~/Gonduo/…` on the host.

`gonduo.reset.restablecer(gestor, borrar_espejos=False)` keeps mirror files
when only the app state should be cleared.

### Migration from older versions

`rutas.migrar_estado_legado()` (called on GUI and CLI startup) moves
`~/.local/{share,config}/cloud-workspace` or `.../gdrive-sync` to `gonduo/`
once, renames `~/CloudWorkspace` → `~/Gonduo` and fixes `sync_folder` in
`perfiles.json`. Legacy temp prefixes are kept in `ignore_patterns` so old
leftovers are never uploaded.

---

## 15. Known limitations

* **Not Streaming/FUSE**: everything downloaded lives in the mirror folder;
  *Free up space* keeps the file in the cloud and downloads it on demand when
  opened (the mirror folder is not a virtual filesystem).
* **OneDrive**: the content hash is `sha1Hash`; some enterprise accounts do not
  expose it and `size + lastModifiedDateTime` is used as fingerprint.
* **ONLYOFFICE through the `OpenURI` portal**: it may hand over a copy inside
  the document portal; the default flow uses `flatpak-spawn --host` so the real
  path is opened and `inotify` sees the changes.
* **Google Docs** are exported to Office and cannot be edited back in Google
  from the local file.
* **Shared with me** is not synced (the scan starts at the user's root).
* POSIX permissions are not uploaded to the cloud.

---

## 16. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Ya hay un sincronizador activo` | a `sync.lock` remains; check with `status` |
| `No hay credenciales válidas` | reconnect the account from the GUI or `login` |
| `Signal source has been deleted` (older builds) | fixed by keeping the signal source alive until the result reaches the UI thread |
| `inotify watch limit reached` | set `fs.inotify.max_user_watches=524288` on the host; the engine also falls back to polling |
| Files uploaded in a loop | make sure `ignore_patterns` covers your editor's temp files |
| «No hay suite ofimática instalada» | install ONLYOFFICE, LibreOffice, WPS Office or Calligra; guaranteed compatibility is ONLYOFFICE |
| «El alias … no está disponible» | the account name is already used or its mirror folder exists; choose another alias |
| `X` does not close the app | expected: it minimizes to tray. Use *Quit completely* from the tray icon |
| `could not load the Qt platform plugin "xcb"` | `sudo apt install libxkbcommon-x11-0 libegl1 libgl1` |
| ONLYOFFICE does not open under Flatpak | check `flatpak install org.onlyoffice.desktopeditors` and the `org.freedesktop.Flatpak` permission, or set the command in *Settings* |
| «El formato del archivo no es compatible» | the file is not a real document (0 bytes, error HTML/JSON, plain text with an Office extension or an unexported Google Doc). The app pre-validates and offers *Retry* / *Convert copy* / *Open with system viewer* |
| Unreadable dialogs / dark background | the theme follows the desktop (`GONDUO_TEMA=claro` or `oscuro` to force it) |
| `flatpak uninstall` left `~/.var/app/io.github.cmaz112.Gonduo/`, `gonduo-origin` or `build-dir` behind | expected: plain `flatpak uninstall` only removes the app. Run `./scripts/desinstalar-flatpak.sh --purgar-datos --limpiar-build --retirar-origen` (see §4.2–§4.3) |
| Uninstall says the app is running or `--system` failed | quit Gonduo from the tray (*Quit completely*) or run `flatpak kill io.github.cmaz112.Gonduo`; system installs need `sudo flatpak uninstall --system io.github.cmaz112.Gonduo` |

---

## 17. Documentation index

| Document | Content |
|---|---|
| [`README.es.md`](README.es.md) | Spanish version of this README |
| [`docs/guia-instalacion.md`](docs/guia-instalacion.md) | Step-by-step install/usage guide with `[CAPTURA: …]` markers (Spanish; install and uninstall sections include ES/EN blocks) |
| [`docs/autenticacion-y-apis.md`](docs/autenticacion-y-apis.md) | Account manager design and OAuth 2.0 + PKCE flow (Google & OneDrive), BYO vs *quick mode*, scopes (Spanish) |
| [`docs/matriz-riesgos-publicacion.md`](docs/matriz-riesgos-publicacion.md) | Costs, quotas, `403`/`429`, OAuth verification and publication mitigations (Spanish) |
| [`docs/checklist-pruebas-reales.md`](docs/checklist-pruebas-reales.md) | Checklist to test real accounts: login, mirror, conflict, ONLYOFFICE, account switch (Spanish) |
| [`flatpak/README.md`](flatpak/README.md) | Flatpak packaging: icons, permissions, portals, inotify, build and uninstall notes (Spanish/English sections) |
| [`scripts/instalar-flatpak.sh`](scripts/instalar-flatpak.sh) / [`scripts/desinstalar-flatpak.sh`](scripts/desinstalar-flatpak.sh) | Bilingual (ES/EN) Flatpak build/install and uninstall/cleanup scripts |

---

## 18. Development from source / Desarrollo (desde el código fuente)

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

---

License: MIT.
