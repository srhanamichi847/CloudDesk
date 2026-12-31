# Gonduo

[![Language](https://img.shields.io/badge/lang-English-2563eb)](README.md) [Español](README.es.md)

> **Idioma:** estás leyendo la documentación en español · [Read in English](README.md)

**Gonduo** es una aplicación de escritorio para Linux que sincroniza
**Google Drive** y **OneDrive** en carpetas locales reales y permite navegar
ambas nubes en una ventana estilo explorador, con un perfil aislado por cuenta.

| Ventana principal (Drive + OneDrive) | Copiar / mover en tres sentidos |
|---|---|
| ![Ventana principal](capturas/02-principal.png) | ![Copiar a…](capturas/03-copiar.png) |

## Qué hace

- **Dos nubes, una app**: Google Drive y OneDrive lado a lado.
- **Sincronización espejo, no un montaje FUSE**: los archivos viven en
  `~/Gonduo/<Proveedor>/<alias>`; *Free up space* conserva la copia en la nube
  y la descarga bajo demanda.
- **Cuentas aisladas**: cada cuenta tiene sus propios tokens, configuración,
  estado SQLite, caché y carpeta espejo.
- **Copias/movimientos en tres sentidos**: PC → nube, nube → PC y nube ↔ nube,
  con resolución de conflictos y progreso.
- **Abrir documentos con tu suite ofimática**: se detectan automáticamente
  ONLYOFFICE (compatibilidad garantizada), LibreOffice, WPS Office y Calligra.
- **Comodidades**: icono en bandeja, tema claro/oscuro del sistema, interfaz
  ES/EN, migas clicables y arrastrar y soltar.
- **Sandbox Flatpak**: los datos de la app viven en
  `~/.var/app/io.github.cmaz112.Gonduo/`; la carpeta espejo sigue en `~/Gonduo/`.

---

## Instalación

> **Nota honesta — cómo se distribuye Gonduo hoy:** Gonduo **todavía no está
> publicado como binario de un clic en Flathub**. El flujo oficial compila el
> manifiesto Flatpak **en tu máquina** con `flatpak-builder` y lo instala con
> `--user --install`. La primera compilación descarga el runtime y el SDK de
> Freedesktop (~1,5–2 GB) y las ruedas de PySide6, y tarda un rato; las
> siguientes reutilizan la caché. Es exactamente lo que hace
> `./scripts/instalar-flatpak.sh`.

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
sudo pacman -S --needed flatpak flatpak-builder git
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
git clone https://github.com/Cmazu112/Gonduo.git ~/gonduo-src
cd ~/gonduo-src
./scripts/instalar-flatpak.sh
```

> **Nota Arch / CachyOS:** el bloque usa `pacman -S --needed` para instalar
> solo los paquetes que faltan. Si prefieres una actualización completa del
> sistema, usa `sudo pacman -Syu` en su lugar (actualiza todo el sistema).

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
> los archivos sincronizados. Si ya tienes el repo en `~/Gonduo`, la app lo
> detecta y usa `~/GonduoSync/` para las carpetas espejo nuevas.

`./scripts/instalar-flatpak.sh` (salida bilingüe ES/EN) comprueba herramientas
y `flathub`, instala el runtime/SDK si faltan, genera
`flatpak/python3-requirements.json` en un venv temporal si no existe y compila
e instala con `flatpak-builder --user --install`. Opciones: `--requisitos`
(regenerar dependencias), `--limpiar` (borrar `build-dir`), `--ayuda`;
`FLATPAK_INSTALL_FLAGS="--system"` instala runtime/SDK para todo el sistema.

Después de instalar:

```bash
flatpak run io.github.cmaz112.Gonduo
flatpak run --command=gonduo io.github.cmaz112.Gonduo --help
```

Aparece como **Gonduo** en el menú de aplicaciones. Suite ofimática opcional:

```bash
flatpak install --user flathub org.onlyoffice.desktopeditors
```

---

## Desinstalación

Desde el repositorio clonado (`~/gonduo-src`):

```bash
./scripts/desinstalar-flatpak.sh
```

Sin opciones desinstala la app y luego pregunta por cada limpieza (por defecto:
conservar todo). Modos explícitos:

```bash
# conservar datos (cuentas, tokens, estado, espejo)
./scripts/desinstalar-flatpak.sh --conservar-datos

# borrar los datos de la app en ~/.var/app/io.github.cmaz112.Gonduo/
./scripts/desinstalar-flatpak.sh --purgar-datos

# app + datos + build/caché + origen local, sin preguntas
./scripts/desinstalar-flatpak.sh --purgar-datos --limpiar-build --retirar-origen --si
```

Equivalentes directos con Flatpak (no limpian carpetas extra):

```bash
flatpak uninstall --user io.github.cmaz112.Gonduo
flatpak uninstall --user --delete-data io.github.cmaz112.Gonduo
rm -rf ~/.var/app/io.github.cmaz112.Gonduo
```

Opciones: `--purgar-datos`, `--conservar-datos`, `--limpiar-build`,
`--limpiar-runtime`, `--retirar-origen`, `--solo-desinstalar`,
`--si`/`--yes`/`-y` (responde sí solo a acciones pedidas explícitamente),
`-h`/`--help`/`--ayuda` (ayuda bilingüe).

Qué se borra y qué queda:

| Elemento | Lo borra | Notas |
|---|---|---|
| Instalación de la app (`~/.local/share/flatpak/app/io.github.cmaz112.Gonduo/` o sistema) | `flatpak uninstall --user io.github.cmaz112.Gonduo` (o `--system`) | Solo quita la app; `flatpak uninstall` a secas conserva datos y `gonduo-origin` |
| Datos `~/.var/app/io.github.cmaz112.Gonduo/` | `--delete-data`, script `--purgar-datos`, o `rm -rf` | Irreversible; se conservan salvo que se pidan |
| Carpeta espejo `~/Gonduo/` | **Nunca** (ni Flatpak ni el script) | Son tus archivos; bórrala a mano solo si ya no la necesitas |
| Remoto local `gonduo-origin` | Script `--retirar-origen`, o `flatpak remote-delete --user gonduo-origin` | Se omite si otra app usa ese origen |
| Build/caché (`build-dir`, `.flatpak-builder`, `~/.cache/flatpak-builder`) | Script `--limpiar-build`, o `rm -rf` | Se conservan salvo que se pidan |
| Repositorio clonado `~/gonduo-src` | No lo borra el script | Bórralo a mano: `cd ~ && rm -rf ~/gonduo-src` |
| Runtime/SDK de Freedesktop | Script `--limpiar-runtime` (`flatpak uninstall --unused --user`) | Compartidos; solo se retiran los no usados |

El script nunca invoca `sudo`; una instalación de sistema puede necesitar
`sudo flatpak uninstall --system io.github.cmaz112.Gonduo`. Es idempotente,
omite `gonduo-origin` si otra app lo usa y sale con código `1` si falla algún
paso pedido. Verificación:

```bash
flatpak list --app --columns=application,origin | grep -i gonduo || echo "not installed"
test -d ~/.var/app/io.github.cmaz112.Gonduo && echo "data exists" || echo "data absent"
flatpak remotes --columns=name | grep -x gonduo-origin || echo "no gonduo-origin"
```

---

## Conectar cuentas (OAuth BYO)

Gonduo no incluye un secreto de cliente: creas tu propio cliente OAuth una vez
por cuenta.

- **Google Drive**: habilita Google Drive API, crea un cliente OAuth *App de
  escritorio* y descarga el JSON; selecciónalo en *Connect an account → Google
  Drive*.
- **OneDrive**: registra una app en Microsoft Entra, activa *Allow public
  client flows*, añade `"redirectUris": ["http://localhost"]` dentro de
  `publicClient` en el Manifiesto y pega el ID de aplicación (cliente) en el
  diálogo de OneDrive.

Pasos detallados con marcadores de captura:
[`docs/guia-instalacion.md`](docs/guia-instalacion.md). Detalle técnico de
OAuth: [`docs/autenticacion-y-apis.md`](docs/autenticacion-y-apis.md).

---

## Documentación

| Documento | Contenido |
|---|---|
| [`docs/guia-instalacion.md`](docs/guia-instalacion.md) | Instalación paso a paso, conexión de cuentas y desinstalación (bloques ES/EN) |
| [`docs/arquitectura.md`](docs/arquitectura.md) | Arquitectura, motor de sincronización, CLI, pruebas, reset, limitaciones y problemas |
| [`docs/autenticacion-y-apis.md`](docs/autenticacion-y-apis.md) | Flujo OAuth 2.0 + PKCE, scopes y diseño BYO |
| [`docs/matriz-riesgos-publicacion.md`](docs/matriz-riesgos-publicacion.md) | Cuotas, `403`/`429`, verificación OAuth y riesgos al publicar |
| [`docs/checklist-pruebas-reales.md`](docs/checklist-pruebas-reales.md) | Checklist de pruebas con cuentas reales |
| [`flatpak/README.md`](flatpak/README.md) | Permisos, portales, inotify y build/desinstalación Flatpak |

---

## Desarrollo desde el código fuente / Development (from source)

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

---

Licencia: MIT.
