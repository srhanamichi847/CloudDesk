# Arquitectura y notas técnicas de Gonduo

Documento técnico para desarrolladores. La portada del proyecto está en
[`README.es.md`](../README.es.md) / [`README.md`](../README.md).

---

## Arquitectura

```
                    ┌──────────────────────────── GUI (PySide6) ───────────────────────────┐
                    │  selector.py (inicio/onboarding)   ventana.py (Explorer + hot swap)  │
                    │  barra_lateral.py  explorador.py  menu_contexto.py  actividad.py     │
                    │  copias.py (PC ↔ cloud, cloud ↔ cloud, staging)                      │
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
          auth.py (OAuth 2.0)             nube/auth_onedrive.py (PKCE + loopback)
```

### Estructura de carpetas (resumen)

```
Gonduo.py                  # entrada CLI/GUI (delega en gonduo.cli)
gonduo/
  rutas.py                 # XDG/Flatpak, APP_ID, APP_DIR, ruta_host(), migración
  perfiles.py              # Perfil, GestorPerfiles, estado_inicio()
  config.py                # Config por perfil + AjustesGlobales + DEFAULT_IGNORE
  estado.py                # SQLite (migración, flags fijado/en_nube, upsert seguro)
  sync.py                  # MotorSync + VigilanteLocal + fallback polling
  copias.py                # copias PC→nube, nube→PC, nube↔nube con staging
  onlyoffice.py            # validación + lanzamiento (Flatpak/host)
  ooxml.py                 # generadores/validador DOCX/XLSX/PPTX/PDF
  servicio.py              # crear_cliente() y abrir_sesion() por perfil
  cli.py / auth.py / tray.py
  nube/                    # base.py, google.py, onedrive.py, auth_onedrive.py, oauth_local.py
  gui/                     # ventana, explorador, barra lateral, diálogos, tema, recursos
flatpak/                   # manifiesto, .desktop, metainfo, icono, README
scripts/                   # instalar-flatpak.sh y desinstalar-flatpak.sh
docs/                      # esta guía + autenticación, riesgos, checklist y guía de usuario
tests/                     # pytest (offscreen, sin red)
systemd/gonduo.service     # demonio opcional
```

---

## Motor de sincronización

1. **Debounce**: una ráfaga de guardados se agrupa en un único evento.
2. **Supresión de eco**: lo que escribe el motor se marca como suprimido unos
   segundos.
3. **Escritura atómica**: descarga a `.gonduo-tmp-XXXX` en la misma carpeta y
   `os.replace`.
4. **Hash del proveedor**: `md5` en Google y `sha1` en OneDrive; si la cuenta no
   expone hash se usa `size + modifiedTime`. El hash almacenado evita ecos y
   detecta conflictos.
5. **Conflictos**: si local y nube cambiaron, la versión local se conserva como
   `informe (conflicto <equipo> <fecha>).docx`, se sube como archivo nuevo y se
   descarga la versión remota. Nunca se pierde información.
6. **Solo nube / fijado**: `liberar_espacio()` borra la copia local, marca
   `en_nube=1` y el motor ignora el borrado local; `descargar_archivo()` /
   `fijar_local()` la restauran.
7. **inotify agotado**: si no se pueden crear *watches*, se usa
   `PollingObserver` automáticamente (ver [`flatpak/README.md`](../flatpak/README.md)).

### Copias en tres sentidos

| Dirección | Función | Notas |
|---|---|---|
| PC → nube | `copiar_local_a_nube()` | Recursiva, conserva estructura, respeta `ignore_patterns` |
| Nube → PC | `copiar_nube_a_local()` | Recursiva; Google Docs se exporta a `.docx`/`.xlsx`/`.pptx` |
| Nube ↔ nube | `copiar_nube_a_nube()` | Descarga a *staging* aislado y sube; el staging se borra siempre |
| Local ↔ local | `copiar_local_a_local()` | Usado por *Pegar* entre carpetas locales |

Los conflictos nunca se sobrescriben en silencio: `resolver(name, is_dir)`
decide `omitir` / `renombrar` / `sobrescribir`.

### Suites ofimáticas y prevalidación

`gonduo/ofimatica.py` detecta ONLYOFFICE Desktop Editors, LibreOffice, WPS
Office y Calligra Suite (nativos y Flatpak). Compatibilidad garantizada:
ONLYOFFICE.

`onlyoffice.py` pre-valida el archivo (extensión, tamaño > 0, firma y contenido
real con `ooxml.validar_contenido`) antes de lanzar la suite. Si no es un
documento real, muestra el motivo y ofrece *Reintentar*, *Convertir copia*
(`x2t` o generadores OOXML) o *Abrir con el visor del sistema*.

`DEFAULT_IGNORE` cubre temporales propios (`.gonduo-tmp-*`), heredados
(`.cws-tmp-*`, `.gdrive-tmp-*`) y locks de ofimática (`~$*`, `.~lock.*`,
`.~*`, `.onlyoffice*`, `*.tmp`, `*.part`, `*.swp`, `*.crdownload`, `*~`,
`.DS_Store`, `Thumbs.db`…).

### Tema

`gonduo/gui/tema.py` detecta el esquema del escritorio (`GONDUO_TEMA`,
`QStyleHints.colorScheme()`, `QPalette` y `gsettings`) y aplica una `QPalette`
completa + QSS con tokens semánticos a toda la app, incluidos diálogos y menús.
Escucha `colorSchemeChanged` para re-aplicar el tema.

---

## Línea de comandos

```bash
python Gonduo.py gui
python Gonduo.py login --proveedor google      # o: onedrive
python Gonduo.py perfiles                      # lista cuentas/perfiles
python Gonduo.py sync [--perfil ID] [--tray]
python Gonduo.py once [--perfil ID]            # un ciclo y sale
python Gonduo.py status -a [--perfil ID]
python Gonduo.py info [--proveedor onedrive]
python Gonduo.py config --force
python Gonduo.py reset -y                      # borra estado.db del perfil
python Gonduo.py reset --fabrica -y            # reset de fábrica
```

Dentro del Flatpak la CLI es
`flatpak run --command=gonduo io.github.cmaz112.Gonduo --help`.

Para el demonio en segundo plano se incluye `systemd/gonduo.service`.

---

## Pruebas y lint

```bash
./venv/bin/ruff check gonduo Gonduo.py tests
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests -q
```

Cubren motor (subida/descarga, anti-eco, conflictos, delta, borrado remoto,
fijado/solo nube), migración SQLite, ignorados de oficina/ONLYOFFICE, OneDrive
con `SesionFalsa`, OAuth Microsoft (PKCE, refresco, permisos 0600), perfiles y
selector, rutas e identidad, lanzador ONLYOFFICE y conversión de copia, detector
de las 4 suites, reset de fábrica, alias sin colisiones, tema coherente, copias
cruzadas (incluido staging y cancelación) y GUI `offscreen`.

---

## Reset de fábrica, borrado de cuenta y migración

```bash
python Gonduo.py reset --fabrica            # pide confirmación
python Gonduo.py reset --fabrica -y         # sin preguntar
```

También desde la GUI: **Configuración → Restablecer Gonduo (de fábrica)…**
(con casilla *Conservar las carpetas espejo*).

Borra, avisando antes de la lista exacta:

* `~/.local/share/gonduo/perfiles/` completo (por perfil: `config/`, `cache/`,
  `estado.db`, `token.json`, `credentials.json`), `perfiles.json` y carpetas de
  perfil huérfanas.
* `~/.config/gonduo/` (incluido `ajustes.json`, caché y ficheros legados,
  `sync.log`) y `~/.cache/gonduo/`.
* Carpetas espejo `~/Gonduo/GoogleDrive/*` y `~/Gonduo/OneDrive/*` de cada
  cuenta **y huérfanas** de pruebas anteriores.

Bajo Flatpak esas rutas viven en
`~/.var/app/io.github.cmaz112.Gonduo/{data,config,cache}`; la carpeta espejo
sigue en `~/Gonduo/…` del host.
`gonduo.reset.restablecer(gestor, borrar_espejos=False)` conserva los espejos.

Para borrar **una sola cuenta**: desplegable de cuentas de la cabecera →
**Eliminar cuenta…**, barra lateral, o **Configuración → Cuentas conectadas →
Eliminar cuenta…**. Detiene el motor, borra el perfil y opcionalmente su
carpeta espejo para liberar el alias.

`rutas.migrar_estado_legado()` mueve una vez
`~/.local/{share,config}/cloud-workspace` o `.../gdrive-sync` a `gonduo/`,
renombra `~/CloudWorkspace` → `~/Gonduo` y corrige `sync_folder`.

---

## Limitaciones conocidas

* **No es Streaming/FUSE**: lo descargado vive en la carpeta espejo; *Free up
  space* lo conserva en la nube y lo descarga al abrirlo.
* **OneDrive**: el hash es `sha1Hash`; si la cuenta no lo expone se usa
  `size + lastModifiedDateTime`.
* **ONLYOFFICE por portal `OpenURI`**: puede entregar una copia en el *document
  portal*; el flujo por defecto usa `flatpak-spawn --host` sobre la ruta real.
* **Google Docs** se exportan a Office y no se editan de vuelta en Google desde
  el archivo local.
* **Compartido conmigo** no se sincroniza (el escaneo parte de la raíz).
* Los permisos POSIX no viajan a la nube.

---

## Solución de problemas

| Síntoma | Causa / solución |
|---|---|
| `Ya hay un sincronizador activo` | queda un `sync.lock`; comprueba con `status` |
| `No hay credenciales válidas` | reconecta la cuenta desde la GUI o `login` |
| `inotify watch limit reached` | aplica `fs.inotify.max_user_watches=524288` en el host; el motor además cae a polling |
| Ficheros subidos en bucle | revisa que `ignore_patterns` cubra los temporales de tu editor |
| «No hay suite ofimática instalada» | instala ONLYOFFICE, LibreOffice, WPS Office o Calligra; compatibilidad garantizada con ONLYOFFICE |
| «El alias … no está disponible» | el nombre ya lo usa otra cuenta o su espejo existe; elige otro alias |
| La `X` no cierra la app | es lo esperado: se minimiza a la bandeja; usa *Salir por completo* |
| `could not load the Qt platform plugin "xcb"` | instala `libxkbcommon-x11-0 libegl1 libgl1` |
| No abre ONLYOFFICE en Flatpak | revisa `flatpak install org.onlyoffice.desktopeditors` y el permiso `org.freedesktop.Flatpak` |
| «El formato del archivo no es compatible» | la app ya pre-valida y ofrece *Reintentar* / *Convertir copia* / *Abrir con el visor* |
| Diálogos ilegibles / fondo oscuro | el tema sigue al escritorio (`GONDUO_TEMA=claro` o `oscuro`) |
| `flatpak uninstall` dejó datos o `gonduo-origin` | es lo esperado: usa `./scripts/desinstalar-flatpak.sh` |
