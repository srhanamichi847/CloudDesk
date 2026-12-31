# Empaquetado Flatpak de Gonduo

> **Español:** notas de empaquetado Flatpak (iconos, permisos, portales,
> inotify, compilación y desinstalación).
>
> **English:** Flatpak packaging notes (icons, permissions, portals, inotify,
> build and uninstall). The uninstall section includes full ES/EN blocks.

## Recursos e iconos

* Icono principal: `flatpak/io.github.cmaz112.Gonduo.svg` (logotipo de
  Gonduo) se instala en `hicolor/scalable/apps` y es el que usan `.desktop`,
  la ventana y el sandbox (`appid`).
* Los logotipos de **Google Drive** y **OneDrive** se dibujan dentro de la app
  (`gonduo/gui/recursos.py`: `icono_google`, `icono_onedrive`,
  `icono_proveedor`) en selector, *Cloud Accounts*, cabecera y menú contextual;
  no se empaquetan como assets separados.

## Instalación en un paso (recomendada)

> **Nota honesta:** Gonduo todavía no está publicado como binario de un clic en
> Flathub. El flujo oficial **compila e instala desde el código fuente** con
> `flatpak-builder` (`--user --install`). La primera vez descarga el runtime y
> el SDK de Freedesktop (~1,5–2 GB) y las ruedas de PySide6.

Con `flatpak` y `flatpak-builder` instalados (`sudo apt install flatpak
flatpak-builder git`) y el remoto `flathub` configurado:

```bash
cd ~
git clone https://github.com/Cmazu112/Gonduo.git ~/gonduo-src
cd ~/gonduo-src
./scripts/instalar-flatpak.sh
```

> Clona en `~/gonduo-src`, no en `~/Gonduo`: `~/Gonduo/` es la raíz de las
> carpetas espejo y el sandbox tiene acceso a ella (`--filesystem=~/Gonduo:create`).

El script instala el runtime y el SDK `org.freedesktop.Sdk//25.08` si faltan,
prepara `flatpak-pip-generator` en un venv temporal, genera
`flatpak/python3-requirements.json` (solo si no existe) y compila e instala con
`flatpak-builder --user --install`. Opciones: `--requisitos` (regenerar el
JSON), `--limpiar` (borrar `build-dir`), `--ayuda`.

Después:

```bash
flatpak run io.github.cmaz112.Gonduo
flatpak run --command=gonduo io.github.cmaz112.Gonduo --help
```

## Desinstalación / Uninstall

### Español

> `flatpak uninstall` **solo quita la app**: no borra por sí solo
> `~/.var/app/io.github.cmaz112.Gonduo/`, ni `gonduo-origin`, ni `build-dir`,
> ni el repo clonado. Usa el script complementario
> `scripts/desinstalar-flatpak.sh`.

```bash
./scripts/desinstalar-flatpak.sh
./scripts/desinstalar-flatpak.sh --conservar-datos
./scripts/desinstalar-flatpak.sh --purgar-datos
./scripts/desinstalar-flatpak.sh --purgar-datos --limpiar-build --retirar-origen --si
flatpak uninstall --user io.github.cmaz112.Gonduo
flatpak uninstall --user --delete-data io.github.cmaz112.Gonduo
```

Opciones: `--purgar-datos`, `--conservar-datos`, `--limpiar-build`,
`--limpiar-runtime`, `--retirar-origen`, `--solo-desinstalar`, `--si`
(`--yes`/`-y`), `--ayuda`/`--help`. Sin opciones, pregunta por cada limpieza
(por defecto: no). La carpeta espejo `~/Gonduo/` **nunca** se borra; el repo
clonado se elimina a mano (`cd ~ && rm -rf ~/gonduo-src`). `gonduo-origin` solo
se retira si existe y ninguna otra app lo usa. El script no usa `sudo` y
devuelve código `1` si falla algún paso pedido. Matriz completa en el README
principal (§4.3).

### English

> `flatpak uninstall` **only removes the app**: it does not clean
> `~/.var/app/io.github.cmaz112.Gonduo/`, `gonduo-origin`, `build-dir`, or the
> cloned repo by itself. Use the companion script
> `scripts/desinstalar-flatpak.sh`.

```bash
./scripts/desinstalar-flatpak.sh
./scripts/desinstalar-flatpak.sh --conservar-datos
./scripts/desinstalar-flatpak.sh --purgar-datos
./scripts/desinstalar-flatpak.sh --purgar-datos --limpiar-build --retirar-origen --si
flatpak uninstall --user io.github.cmaz112.Gonduo
flatpak uninstall --user --delete-data io.github.cmaz112.Gonduo
```

Flags: `--purgar-datos`, `--conservar-datos`, `--limpiar-build`,
`--limpiar-runtime`, `--retirar-origen`, `--solo-desinstalar`, `--si`
(`--yes`/`-y`), `--ayuda`/`--help`. With no flags it asks about each cleanup
(default: no). The `~/Gonduo/` mirror folder is **never** removed; remove the
cloned repo manually (`cd ~ && rm -rf ~/gonduo-src`). `gonduo-origin` is
removed only if it exists and no other app uses it. The script never invokes
`sudo` and exits with code `1` if any requested step fails. Full matrix in the
main README (§4.3).

## Requisitos de compilación (a mano)

```bash
flatpak install flathub org.freedesktop.Sdk//25.08 org.freedesktop.Platform//25.08
pipx install flatpak-pip-generator   # o: pip install --user flatpak-pip-generator
```

Genera el módulo de dependencias Python **dentro de `flatpak/`**. El generador
rechaza PySide6 por defecto (pide una BaseApp) y resolvería `cryptography`/`cffi`
como *sdist* (necesitan Rust): se permite con la variable de entorno y se pide
wheel de plataforma para todo lo que no publica *sdist* útil. Además solo se
necesita `PySide6-Essentials` (QtCore/QtGui/QtWidgets/QtTest), lo que evita
QtWebEngine y QtPdf (~350 MB de más).

```bash
cd flatpak
FLATPAK_PIP_GENERATOR_ALLOW_RESTRICTED_MODULES=1 \
flatpak-pip-generator --runtime=org.freedesktop.Sdk//25.08 \
  --prefer-wheels=PySide6-Essentials,shiboken6,cryptography,cffi,watchdog \
  --output python3-requirements \
  PySide6-Essentials watchdog requests google-api-python-client \
  google-auth google-auth-oauthlib
```

Si usas el paquete de PyPI, lánzalo como módulo
(`python -m flatpak_pip_generator ...`): su script de consola no expone `main()`
y devuelve código de error aunque el JSON se genere bien.

Esto crea `python3-requirements.json`, que el manifiesto incluye como módulo y
**no se sube al repo** (está en `.gitignore`; se regenera en cada máquina).
Los paquetes del sistema que Qt6 necesita (`libxkbcommon`, `libEGL`, `libGL`,
`fontconfig`, `libdbus`) ya vienen en el runtime `org.freedesktop.Platform`
25.08; si aparece un error de plugin `xcb` o `wayland`, añade un módulo
`org.freedesktop.Platform.GL.default` o instala `libxkbcommon-x11-0` desde el
sdk.

Compilación e instalación de usuario:

```bash
cd ..
flatpak-builder --user --install --force-clean build-dir \
  flatpak/io.github.cmaz112.Gonduo.yml
flatpak run io.github.cmaz112.Gonduo
```

Si el sistema no tiene `rofiles-fuse`, `flatpak-builder` falla al montar el
staging: añade `--disable-rofiles-fuse` (el script ya lo detecta y lo hace).
El manifiesto excluye `.git`, `build-dir`, `.flatpak-builder`, `venv`,
`__pycache__` y artefactos para que el copiado del código sea limpio. No se fija
`QT_QPA_PLATFORM`: Qt6 elige Wayland o X11 automáticamente (un valor con
alternativas como `wayland;xcb` es inválido y la app no arrancaría).

## Aislamiento de datos

| Dato | Ruta (fuera de Flatpak) | Ruta (Flatpak) |
|---|---|---|
| Registro de perfiles | `~/.local/share/gonduo/perfiles/perfiles.json` | `~/.var/app/io.github.cmaz112.Gonduo/data/gonduo/perfiles/perfiles.json` |
| Config + token por perfil | `.../perfiles/<id>/config/{config.json,credentials.json,token.json}` | igual dentro de `~/.var/app/<app-id>/data/...` |
| SQLite por perfil | `.../perfiles/<id>/estado.db` | igual |
| Caché/logs/exportaciones | `.../perfiles/<id>/cache/` | igual |
| Ajustes UI (pines, vista) | `~/.config/gonduo/ajustes.json` | `~/.var/app/<app-id>/config/gonduo/ajustes.json` |
| Carpeta espejo | `~/Gonduo/<Proveedor>/<perfil-id>` | mismo host `~/Gonduo/...` vía `--filesystem=~/Gonduo:create` |

Los tokens se escriben con permisos `0600` y nunca se comparten entre
proveedores ni entre cuentas del mismo proveedor.

## Permisos (`finish-args`) y justificación

| Permiso | Uso |
|---|---|
| `--share=network` | APIs de Google Drive / Microsoft Graph y callback OAuth en `127.0.0.1` |
| `--socket=wayland`, `--socket=fallback-x11`, `--share=ipc`, `--device=dri` | Interfaz Qt6 (PySide6) |
| `--filesystem=~/Gonduo:create` | Carpeta espejo por defecto (`~/Gonduo/<Proveedor>/<perfil>`) |
| `--filesystem=xdg-desktop`, `xdg-download`, `xdg-documents`, `xdg-pictures` | *Quick access* (carpetas ancladas), *This PC* y arrastrar/soltar |
| `--talk-name=org.freedesktop.Notifications` | Notificaciones de sincronización |
| `--talk-name=org.kde.StatusNotifierWatcher`, `...StatusNotifierItem-*` | Bandeja del sistema (opcional, `pystray`) |
| `--talk-name=org.freedesktop.Flatpak` | `flatpak-spawn --host` para lanzar ONLYOFFICE del host sobre la ruta real (ver abajo) |

Portales usados (van por el bus de sesión, no necesitan permisos extra):
`org.freedesktop.portal.FileChooser` (diálogos de archivo/carpeta),
`org.freedesktop.portal.OpenURI` (View online y apertura externa),
`org.freedesktop.portal.Notification`.

### Endurecer (máximo aislamiento)

Si se elimina `--talk-name=org.freedesktop.Flatpak`, la app sigue funcionando:
`onlyoffice.py` cae a `xdg-open` (portal `OpenURI`). Ten en cuenta que el
portal puede entregar al editor una copia en el *document portal*; si el
editor guarda con *rename* atómico, el cambio podría no reflejarse en la
carpeta espejo. Por eso el flujo por defecto lanza el ONLYOFFICE Flatpak del
host con la ruta real (`~/.var/app/...` o `~/Gonduo/...`) a través de
`flatpak-spawn --host`, donde `inotify` del sandbox sí ve los guardados.

## inotify / límites de descriptores

* `watchdog` abre **un** *inotify instance* y un *watch* por directorio de la
  carpeta espejo. Los límites son del kernel del host y afectan también al
  sandbox:
  `fs.inotify.max_user_watches` (8192 por defecto en muchos kernels) y
  `fs.inotify.max_user_instances`.
* El árbol *This PC* de la barra lateral usa `QFileSystemModel` con
  `DontWatchForChanges`, para no consumir *watches* extra.
* `MotorSync.arrancar()` captura `OSError` al crear el `Observer` y cae a
  `PollingObserver` (intervalo acotado entre 2 y 10 s), de modo que la
  sincronización sigue funcionando aunque se agoten los *watches*.
* Recomendado en el host:

```bash
sudo tee /etc/sysctl.d/99-gonduo.conf <<'EOF'
fs.inotify.max_user_watches=524288
fs.inotify.max_user_instances=512
EOF
sudo sysctl --system
```

## ONLYOFFICE

`flatpak/io.github.cmaz112.Gonduo.yml` asume que ONLYOFFICE
está instalado como Flatpak del host:

```bash
flatpak install flathub org.onlyoffice.desktopeditors
```

Orden de intentos en `gonduo/onlyoffice.py`:

1. `config.onlyoffice_cmd` (plantilla configurable en *Settings*).
2. En Flatpak: `flatpak-spawn --host flatpak run org.onlyoffice.desktopeditors <ruta-host>`
   si `flatpak info org.onlyoffice.desktopeditors` devuelve 0.
3. En Flatpak: `flatpak-spawn --host xdg-open <ruta-host>` (asociaciones del host).
4. `xdg-open` del sandbox (portal `OpenURI`).
5. En host: `flatpak run`, `onlyoffice-desktopeditors`/`desktopeditors` o `xdg-open`.

Dentro del sandbox la app ve `/home/user/...`, pero en el host esa carpeta no
existe: `rutas.ruta_host()` pregunta una sola vez por el `$HOME` real
(`flatpak-spawn --host printenv HOME`) y traduce `/home/user/Gonduo/x` a
`/home/<usuario>/Gonduo/x` antes de lanzar ONLYOFFICE. Si se quita
`--talk-name=org.freedesktop.Flatpak`, no hay consulta y la ruta queda como en
el sandbox (se usa el portal `OpenURI`, con la limitación del document portal).

Los temporales y *locks* de ONLYOFFICE/LibreOffice/Office (`~$*`, `.~lock.*#`,
`.~*`, `~.~*`, `.onlyoffice*`, `*.tmp`, `*.part`, `*.swp`, `.gonduo-tmp-*`) están
en `DEFAULT_IGNORE` (`gonduo/config.py`) para no disparar subidas en
bucle ni conflictos falsos.
