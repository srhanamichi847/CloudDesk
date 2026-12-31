# Gonduo

[![Language](https://img.shields.io/badge/lang-English-2563eb)](README.md) [Español](README.es.md)

> **Language:** you are reading the English documentation · [Leer en español](README.es.md)

**Gonduo** is a Linux desktop app that syncs **Google Drive** and **OneDrive**
into real local folders and lets you browse both clouds in an Explorer-style
window, with one isolated profile per account.

| Main window (Drive + OneDrive) | Copy / move in three directions |
|---|---|
| ![Main window](capturas/02-principal.png) | ![Copy to…](capturas/03-copiar.png) |

## What it does

- **Two clouds, one app**: Google Drive and OneDrive side by side.
- **Mirror sync, not a FUSE mount**: files live in `~/Gonduo/<Provider>/<alias>`;
  *Free up space* keeps the cloud copy and downloads on demand.
- **Isolated accounts**: each account has its own tokens, config, SQLite state,
  cache and mirror folder.
- **Three-way copy/move**: PC → cloud, cloud → PC and cloud ↔ cloud, with
  conflict handling and progress.
- **Open documents with your office suite**: ONLYOFFICE (guaranteed),
  LibreOffice, WPS Office and Calligra are detected automatically.
- **Comfort features**: tray icon, light/dark system theme, ES/EN interface,
  clickable breadcrumbs and drag & drop.
- **Flatpak sandbox**: app data lives in `~/.var/app/io.github.cmaz112.Gonduo/`;
  the mirror folder stays at `~/Gonduo/`.

---

## Install

> **Honest note — how Gonduo is distributed today:** Gonduo is **not yet
> published as a one-click binary on Flathub**. The official flow compiles the
> Flatpak manifest **on your machine** with `flatpak-builder` and installs it
> with `--user --install`. The first build downloads the Freedesktop runtime
> and SDK (~1.5–2 GB) plus the PySide6 wheels and takes a while; later builds
> reuse the cache. This is exactly what `./scripts/instalar-flatpak.sh` does.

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
sudo pacman -S --needed flatpak flatpak-builder git
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
git clone https://github.com/Cmazu112/Gonduo.git ~/gonduo-src
cd ~/gonduo-src
./scripts/instalar-flatpak.sh
```

> **Arch / CachyOS note:** the block uses `pacman -S --needed` so it installs
> only the missing packages. If you prefer a full system upgrade, use
> `sudo pacman -Syu` instead (it updates the whole system).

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
> the repository there would mix source code with synced files. If you already
> cloned the repo at `~/Gonduo`, the app detects it and uses `~/GonduoSync/`
> for new mirror folders instead.

`./scripts/instalar-flatpak.sh` (bilingual ES/EN output) checks the tools and
`flathub`, installs the runtime/SDK if missing, generates
`flatpak/python3-requirements.json` in a temporary venv if missing, and builds
and installs with `flatpak-builder --user --install`. Options: `--requisitos`
(regenerate requirements), `--limpiar` (remove `build-dir`), `--ayuda`;
`FLATPAK_INSTALL_FLAGS="--system"` installs runtime/SDK system-wide.

After installing:

```bash
flatpak run io.github.cmaz112.Gonduo
flatpak run --command=gonduo io.github.cmaz112.Gonduo --help
```

Gonduo appears as **Gonduo** in the applications menu. Optional office suite:

```bash
flatpak install --user flathub org.onlyoffice.desktopeditors
```

---

## Uninstall

From the cloned repository (`~/gonduo-src`):

```bash
./scripts/desinstalar-flatpak.sh
```

With no flags it uninstalls the app and then asks about each cleanup (default:
keep everything). Explicit modes:

```bash
# keep data (accounts, tokens, state, mirror)
./scripts/desinstalar-flatpak.sh --conservar-datos

# delete app data in ~/.var/app/io.github.cmaz112.Gonduo/
./scripts/desinstalar-flatpak.sh --purgar-datos

# app + data + build/cache + local origin, no questions
./scripts/desinstalar-flatpak.sh --purgar-datos --limpiar-build --retirar-origen --si
```

Plain Flatpak equivalents (they do not clean extra folders):

```bash
flatpak uninstall --user io.github.cmaz112.Gonduo
flatpak uninstall --user --delete-data io.github.cmaz112.Gonduo
rm -rf ~/.var/app/io.github.cmaz112.Gonduo
```

Flags: `--purgar-datos`, `--conservar-datos`, `--limpiar-build`,
`--limpiar-runtime`, `--retirar-origen`, `--solo-desinstalar`,
`--si`/`--yes`/`-y` (answers yes to explicitly requested actions only),
`-h`/`--help`/`--ayuda` (bilingual help).

What is removed and what remains:

| Item | Removed by | Notes |
|---|---|---|
| App install (`~/.local/share/flatpak/app/io.github.cmaz112.Gonduo/` or system) | `flatpak uninstall --user io.github.cmaz112.Gonduo` (or `--system`) | Removes the app only; plain `flatpak uninstall` keeps data and `gonduo-origin` |
| App data `~/.var/app/io.github.cmaz112.Gonduo/` | `--delete-data`, script `--purgar-datos`, or `rm -rf` | Irreversible; kept unless requested |
| Mirror folder `~/Gonduo/` | **Never** by Flatpak or the script | Your files; delete manually only if you do not need them |
| Local remote `gonduo-origin` | Script `--retirar-origen`, or `flatpak remote-delete --user gonduo-origin` | Skipped if another app uses that origin |
| Build/cache (`build-dir`, `.flatpak-builder`, `~/.cache/flatpak-builder`) | Script `--limpiar-build`, or `rm -rf` | Kept unless requested |
| Cloned repository `~/gonduo-src` | Not removed by the script | Remove manually: `cd ~ && rm -rf ~/gonduo-src` |
| Freedesktop runtime/SDK | Script `--limpiar-runtime` (`flatpak uninstall --unused --user`) | Shared; only unused runtimes are removed |

The script never invokes `sudo`; system installs may need
`sudo flatpak uninstall --system io.github.cmaz112.Gonduo`. It is idempotent,
skips `gonduo-origin` when another app uses it, and exits `1` if any requested
step fails. Verification:

```bash
flatpak list --app --columns=application,origin | grep -i gonduo || echo "not installed"
test -d ~/.var/app/io.github.cmaz112.Gonduo && echo "data exists" || echo "data absent"
flatpak remotes --columns=name | grep -x gonduo-origin || echo "no gonduo-origin"
```

---

## Connect accounts (BYO OAuth)

Gonduo does not ship a client secret: you create your own OAuth client once per
account.

- **Google Drive**: enable Google Drive API, create an OAuth *Desktop app*
  client and download the JSON; select it in *Connect an account → Google
  Drive*.
- **OneDrive**: register an app in Microsoft Entra, enable *Allow public client
  flows*, add `"redirectUris": ["http://localhost"]` to `publicClient` in the
  Manifest, and paste the Application (client) ID in the OneDrive dialog.

Step-by-step instructions with screenshots markers:
[`docs/guia-instalacion.md`](docs/guia-instalacion.md). Technical OAuth details:
[`docs/autenticacion-y-apis.md`](docs/autenticacion-y-apis.md).

---

## Documentation

| Document | Content |
|---|---|
| [`docs/guia-instalacion.md`](docs/guia-instalacion.md) | Step-by-step install, account connection and uninstall (ES/EN blocks) |
| [`docs/arquitectura.md`](docs/arquitectura.md) | Architecture, sync engine, CLI, tests, factory reset, limitations, troubleshooting |
| [`docs/autenticacion-y-apis.md`](docs/autenticacion-y-apis.md) | OAuth 2.0 + PKCE flow, scopes, BYO design |
| [`docs/matriz-riesgos-publicacion.md`](docs/matriz-riesgos-publicacion.md) | Quotas, `403`/`429`, OAuth verification, publication risks |
| [`docs/checklist-pruebas-reales.md`](docs/checklist-pruebas-reales.md) | Real-account test checklist |
| [`flatpak/README.md`](flatpak/README.md) | Permissions, portals, inotify, Flatpak build/uninstall |

---

## Development from source / Desarrollo (desde el código fuente)

### English

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install -e .            # provides the gonduo and gonduo-gui commands
python Gonduo.py gui         # or: gonduo-gui
```

System dependencies for Qt6 on minimal distributions:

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
