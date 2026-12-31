# Guía de instalación y conexión de cuentas (para usuarios finales)

Esta guía explica, paso a paso y en orden, cómo instalar **Gonduo** y
conectar Google Drive y OneDrive.

> **Idioma:** guía en español. El **Paso 1 (instalación)** y la sección
> **Desinstalar / Uninstall** incluyen bloques completos en inglés y español;
> la documentación completa en inglés está en [README.md](../README.md).

Cada pantalla lleva un **marcador de captura** con el formato:

```
[CAPTURA: qué se ve en pantalla | qué recuadro resaltar | texto que debe leerse]
```

Estos marcadores están listos para que captures las imágenes reales y las
maquetes en la documentación final.

---

## Requisitos previos

* Linux con soporte Flatpak y red para la primera compilación.
* `git`, `flatpak` y `flatpak-builder` (el bloque de tu distro los instala).
* ~1,5–2 GB de disco para el runtime/SDK de Freedesktop y las ruedas de PySide6.
* Navegador web disponible (para autorizar las cuentas).
* (Opcional) ONLYOFFICE Desktop Editors si quieres editar documentos.

---

## Paso 1 — Instalar Gonduo / Install Gonduo

### Español

> **Nota honesta:** Gonduo **todavía no está publicado como binario de un clic
> en Flathub**. El flujo actual **compila e instala desde el código fuente**
> con `flatpak-builder` mediante `./scripts/instalar-flatpak.sh`. La primera
> compilación descarga el runtime y el SDK de Freedesktop (~1,5–2 GB) y las
> ruedas de PySide6, y tarda varios minutos; las siguientes reutilizan la
> caché.

Requisitos: `flatpak`, `flatpak-builder`, `git`, el remoto `flathub` y
conexión a internet. Elige tu distribución y ejecuta el bloque completo (los
comandos son idénticos para todas las distribuciones):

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

> **Nota Arch / CachyOS:** se usa `pacman -S --needed` para instalar solo lo
> que falta. Para una actualización completa del sistema usa `sudo pacman -Syu`
> (actualiza todo el sistema).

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

> **Importante:** clona en `~/gonduo-src`, no en `~/Gonduo`: `~/Gonduo/` es la
> raíz de las carpetas espejo y el sandbox Flatpak tiene acceso a ella.

El script hace 4 pasos: comprueba herramientas y `flathub`, instala el SDK y el
runtime si faltan, genera `flatpak/python3-requirements.json` en un venv
temporal si no existe y compila/instala con `flatpak-builder --user --install`.
Opciones: `--requisitos`, `--limpiar`, `--ayuda`; su salida es bilingüe ES/EN.

Después de instalar:

```bash
flatpak run io.github.cmaz112.Gonduo
flatpak run --command=gonduo io.github.cmaz112.Gonduo --help
flatpak install --user flathub org.onlyoffice.desktopeditors
```

[CAPTURA: terminal con `./scripts/instalar-flatpak.sh` ejecutándose | resaltar
la línea "Building and installing io.github.cmaz112.Gonduo" y el mensaje final
"[EN] Installation completed." | debe leerse "Gonduo — Sincroniza Google Drive
y OneDrive"]

### English

> **Honest note:** Gonduo is **not yet published as a one-click binary on
> Flathub**. The current flow **compiles and installs from source** with
> `flatpak-builder` through `./scripts/instalar-flatpak.sh`. The first build
> downloads the Freedesktop runtime/SDK (~1.5–2 GB) and PySide6 wheels and
> takes several minutes; later builds reuse the cache.

Requirements: `flatpak`, `flatpak-builder`, `git`, the `flathub` remote and
network access. Use the four distribution blocks in the Spanish section above
(Debian/Ubuntu/PikaOS, Arch/CachyOS, Fedora, openSUSE); the commands are
language-independent and already include adding Flathub with `--user`,
cloning https://github.com/Cmazu112/Gonduo.git into `~/gonduo-src` and running
`./scripts/instalar-flatpak.sh`.

> **Important:** clone into `~/gonduo-src`, not `~/Gonduo`: `~/Gonduo/` is the
> mirror folder root exposed to the Flatpak sandbox.

The script checks tools and `flathub`, installs the SDK/runtime if missing,
generates `flatpak/python3-requirements.json` in a temporary venv if missing,
and builds/installs with `flatpak-builder --user --install`. Options:
`--requisitos`, `--limpiar`, `--ayuda`; output is bilingual ES/EN.

After installing:

```bash
flatpak run io.github.cmaz112.Gonduo
flatpak run --command=gonduo io.github.cmaz112.Gonduo --help
flatpak install --user flathub org.onlyoffice.desktopeditors
```

> Icono de la aplicación: el lanzador del menú y la barra de tareas muestran el
> **logotipo de Gonduo** (nube blanca sobre un escritorio, degradado azul).
> Los logotipos de **Google Drive** y **OneDrive** aparecen dentro de la app
> para distinguir el proveedor activo.

---

## Paso 2 — Primera apertura: selector inicial

Abre la aplicación desde el menú del sistema (o `flatpak run
io.github.cmaz112.Gonduo`).

**Qué ocurre:**

* Si **no hay ninguna cuenta** conectada → se abre el asistente
  *Connect an account* (Paso 3).
* Si hay **una sola cuenta** → entra directamente al explorador.
* Si hay **varias cuentas** → se muestra el selector *Choose an account*.

[CAPTURA: ventana *Connect an account* al primer arranque | resaltar las dos
tarjetas "Google Drive" y "OneDrive" con sus logotipos de marca | texto visible:
"Connect a cloud account" y "Elige el proveedor que quieres sincronizar"]

[CAPTURA: selector *Choose an account* con dos o más cuentas | resaltar la
lista con el icono de cada proveedor y su correo | texto visible:
"Choose an account" y los botones "Add account…" / "Open"]

---

## Paso 3 — Conectar Google Drive

### 3.1 Crear las credenciales (una sola vez)

1. Entra en <https://console.cloud.google.com/> con tu cuenta de Google.
2. **Proyecto**: arriba del todo, al lado del logo de Google Cloud, hay un
   desplegable con el nombre del proyecto activo. **Si ya aparece uno (por
   ejemplo *Mi primer proyecto*), sirve tal cual: no crees otro.** Solo si dice
   *Seleccionar un proyecto*, ábrelo y pulsa **Nuevo proyecto**, pon un nombre
   (por ejemplo *Gonduo*) y pulsa **Crear**.
3. Abre el botón de menú **☰** (arriba a la izquierda) → **APIs y servicios**
   → **Biblioteca** (la consola nueva ya no lo llama *APIs y servicios
   habilitadas*), busca **Google Drive API**, entra en el resultado y pulsa
   **Habilitar**. Atajo directo:
   <https://console.cloud.google.com/apis/library>.
4. Ahora, en el menú de la **izquierda**, abre **Descripción general** y pulsa
   **Comenzar**. Esa sección se llama **Google Auth Platform** (antes
   *Pantalla de consentimiento OAuth*) y su asistente tiene 4 pasos:
   rellénalo **en este orden**:
   1. **Información de la app**: escribe un nombre (por ejemplo *Gonduo*) y
      elige tu correo de Gmail en *Correo electrónico de asistencia al
      usuario*. Pulsa **Siguiente**.
   2. **Público**: elige **Externo** y pulsa **Siguiente**.
   3. **Información de contacto**: escribe tu correo de Gmail y pulsa
      **Siguiente**.
   4. **Finalizar**: pulsa **Crear**.

   Si tu consola ya tiene la app creada (ves *Información de la marca*,
   *Público*…), sáltate este paso.

5. **Permitir tu propia cuenta (no se puede saltar):** en ese mismo menú de la
   izquierda entra en **Público**, busca **Usuarios de prueba** y pulsa **Add
   users** (o *Añadir usuarios*), escribe tu correo de Gmail y pulsa
   **Guardar**. Así el estado de publicación se queda en *Prueba*, que es lo
   que quieres: sin esto Google dirá que la app no está verificada y no te
   dejará entrar.
6. Ahora la credencial: en el menú de la **izquierda** entra en **Clientes** y
   pulsa **+ Crear cliente** (en consolas antiguas: *Credenciales* → *+ Crear
   credenciales* → *ID de cliente de OAuth*). En la pantalla **Crear ID de
   cliente de OAuth**, despliega **Tipo de aplicación** y elige **App de
   escritorio** — no *Aplicación web* —, escribe un nombre cualquiera (por
   ejemplo *Gonduo*) y pulsa **Crear**. Atajo directo:
   <https://console.cloud.google.com/auth/clients>.
7. Sale el cuadro **Se ha creado el cliente de OAuth** con tu ID y tu secreto:
   pulsa **Descargar JSON** **en ese mismo momento** (Google solo enseña el
   secreto una vez; si cierras el cuadro sin descargarlo tendrás que borrar ese
   cliente y crear otro). Se guarda un archivo llamado
   `client_secret_loquesea.json` en tu carpeta de descargas; no hace falta
   abrirlo.

[CAPTURA: pantalla de Google Auth Platform "Crear ID de cliente de OAuth" |
resaltar el desplegable "Tipo de aplicación" con "App de escritorio"
elegido | debe verse el botón "Crear"]

> **Atajo para uso personal (opcional):** Google ofrece el *modo personal*
> (<https://console.cloud.google.com/auth/overview/personal>), que crea el
> proyecto y el cliente OAuth de escritorio en un solo paso, sin verificación
> ni usuarios de prueba. Solo sirve para la cuenta de Google que lo crea (no se
> puede pasar a *Externo* después), y aun así puede que tengas que habilitar
> *Google Drive API* a mano en la Biblioteca. Gonduo solo necesita el JSON
> final, así que cualquiera de los dos caminos vale.

### 3.2 Autorizar en la app

En Gonduo, en el asistente, pulsa **Google Drive** y luego
**Seleccionar credentials.json…**; elige el archivo descargado.

[CAPTURA: diálogo de Google en la app ("Conectar con Google") | resaltar el
botón "Seleccionar credentials.json…" y el campo "Cuenta" | texto visible:
"Google ya no acepta usuario y contraseña en aplicaciones de escritorio"]

Se abre el navegador con la pantalla de consentimiento de Google.

[CAPTURA: navegador con la pantalla "Elegir una cuenta" de Google | resaltar
la cuenta de correo | texto visible: "Selecciona una cuenta para continuar"]

[CAPTURA: navegador con la pantalla de permisos | resaltar la lista de permisos
("Ver, editar, crear y eliminar todos tus archivos de Google Drive") y el botón
"Continuar" | debe verse "Google Drive quiere acceder a tu cuenta de Google"]

> **Aviso de "app no verificada"**: si usas tu propia `credentials.json`, es
> normal ver el aviso *"Google no ha verificado esta app"*. Pulsa
> **Avanzado → Ir a … (no seguro)**. Solo aparece porque es *tu* app personal.

Al volver a la aplicación verás **"Autorización completada"**.

[CAPTURA: la app mostrando la cuenta conectada en la cabecera | resaltar el
nombre/correo y la barra de cuota | texto visible: "Conectado como …@gmail.com"]

---

## Paso 4 — Conectar OneDrive

Gonduo te pedirá un **ID de aplicación (cliente)**. No es tu correo de
Outlook ni tu contraseña: es un código de 36 caracteres con guiones que
Microsoft entrega una sola vez, al registrar la aplicación. El propio diálogo
lo explica y trae un botón **«¿Cómo lo consigo?»** con estos mismos pasos.

### 4.1 Conseguir el ID (una sola vez)

1. En el diálogo de OneDrive pulsa **«Abrir el portal de Microsoft»** e inicia
   sesión con tu cuenta de Outlook, Hotmail o Microsoft 365.
2. Entra en **Registros de aplicaciones** y pulsa **Nuevo registro**.
3. Escribe un nombre (por ejemplo *Gonduo*). En **Tipos de cuenta
   compatibles** elige **«Cualquier inquilino de Entra ID + cuentas personales
   de Microsoft»** (la tercera opción) y pulsa **Registrar**.

   > Esa opción sirve a la vez para cuentas de Outlook, Hotmail o Microsoft 365
   > personales **y** para cuentas de trabajo o de universidad. Si prefieres
   > limitarla a cuentas personales, puedes elegir en su lugar **«Solo cuentas
   > personales»** (la última); Gonduo se adapta solo a la que elijas.
4. En la lista de la izquierda pulsa **Autenticación**; abre la pestaña
   **Configuración**, marca la casilla **Permitir flujos de clientes públicos**
   y pulsa **Guardar**.
5. **Decirle a Microsoft que, al terminar de iniciar sesión, te devuelva a
   Gonduo:**
   * En la lista de la izquierda pulsa **Manifiesto**. Se abre una página con la
     configuración escrita en texto; no hace falta entenderla.
   * Pulsa **Ctrl+F**, escribe `publicClient` y pulsa **Enter**. Dentro verás
     esta línea:

     ```json
     "redirectUris": []
     ```
   * Borra los corchetes `[]` con **Retroceso**.
   * Pulsa el botón **«Copiar texto para pegar en Azure»** del diálogo de
     Gonduo (arriba de la ayuda) y pega con **Ctrl+V** donde borraste los
     corchetes. Ese botón **solo copia un texto**; no cambia Azure. Quedará
     así:

     ```json
     "redirectUris": ["http://localhost"]
     ```
   * Pulsa **Guardar** (arriba del todo): eso es lo que aplica el cambio en
     Azure.
6. En la lista de la izquierda pulsa **Información general**, copia el **ID de
   aplicación (cliente)** y pégalo en el campo de arriba en Gonduo.

> **¿Qué es `http://localhost`?** Es la dirección de tu propio ordenador (no es
> una página de internet ni un dato personal). Sirve para que, después de
> iniciar sesión, Microsoft te devuelva automáticamente a Gonduo. Ya va
> dentro del texto que se copia: no tienes que escribirla ni abrirla.

> Si necesitas el detalle técnico de por qué esa dirección se añade por el
> **Manifiesto** y no desde el formulario «Agregar URI de redireccionamiento»,
> está en [`docs/autenticacion-y-apis.md`](autenticacion-y-apis.md).

[CAPTURA: Azure/Entra → Manifiesto con `publicClient` → `redirectUris` ya
relleno | resaltar la línea `"redirectUris": ["http://localhost"]` y el
botón «Guardar» | texto visible: `http://localhost`]

[CAPTURA: pantalla «Información general» (Overview) de la app en Azure |
resaltar «Identificador de aplicación (cliente)» | texto visible:
«00000000-0000-0000-0000-000000000000»]

### 4.2 Autorizar en la app

En el asistente, pulsa **OneDrive**. En el diálogo:

* Lee el recuadro **«¿Qué es el «ID de aplicación (cliente)»?»**.
* Si no tienes el ID, pulsa **«¿Cómo lo consigo?»** para desplegar los pasos
  (texto seleccionable y copiable), **«Abrir el portal de Microsoft»** y
  **«Copiar texto para pegar en Azure»** (solo se usa en el paso 5 de la ayuda).
* Pega el ID en el campo **«ID de aplicación (cliente)»**. En cuanto el campo
  tiene contenido, la ayuda **se cierra sola** y aparecen los **siguientes
  pasos**: pon un **nombre para la cuenta** (por ejemplo
  `ana-personal`; será el nombre de su carpeta y se ve la ruta exacta
  debajo) y pulsa **«Continuar con Microsoft»**.
* Si el nombre ya lo usa otra cuenta o esa carpeta ya existe, el diálogo avisa
  («No disponible») y no deja continuar: elige otro nombre. No se crean
  carpetas `-2`, `-3` ni se reutilizan nombres ajenos.

[CAPTURA: diálogo "Conectar con OneDrive" | resaltar el recuadro
"¿Qué es el «ID de aplicación (cliente)»?" y la fila del campo con el ID
pegado | texto visible: "No es tu correo de Outlook ni tu contraseña"]

[CAPTURA: mismo diálogo con "¿Cómo lo consigo?" desplegado | resaltar la
lista numerada de pasos y el botón "Copiar texto para pegar en Azure" | debe
verse "Manifiesto" en el paso 5]

Se abre el navegador con el consentimiento de Microsoft.

[CAPTURA: navegador con "Pick an account" de Microsoft | resaltar la cuenta |
texto visible: "Let this app access your info?"]

[CAPTURA: navegador con los permisos "Access your files" y "Read your profile" |
resaltar el botón "Yes" | debe verse la URL `login.live.com` y "Consentimiento"]

Al volver verás **"Autorización completada"** y la cuenta en la cabecera.

---

## Paso 5 — Ajustar carpeta de sincronización y ONLYOFFICE

Desde el menú `⋯` (arriba a la derecha) → **Settings**:

* **Idioma / Language**: `Español` o `English`; se aplica al instante en
  **toda** la interfaz —ventana, barra lateral, columnas y estados de la
  tabla, menús contextuales, diálogos y este mismo *Settings*— y queda
  guardado. También se puede cambiar con el selector `ES`/`EN` del propio
  diálogo de conexión.
* **Sync folder**: carpeta local espejo (por defecto
  `~/Gonduo/<Proveedor>/<alias>`, con el nombre que diste a la cuenta).
* **Office suite**: `Auto` (la primera que se detecte) u **ONLYOFFICE**,
  **LibreOffice**, **WPS Office** o **Calligra Suite**.
* **ONLYOFFICE command**: opcional; por defecto se detecta el Flatpak/host.
* **Ignore patterns**: temporales que no se sincronizan (no tocar salvo que lo
  sepas).
* **Poll interval / Debounce**: frecuencia de sondeo y agrupación de cambios.

[CAPTURA: diálogo *Settings — Gonduo* | resaltar "Sync folder" y
"ONLYOFFICE command" | deben verse los botones "Save" y "Cancel"]

[CAPTURA: menú `⋯` de la barra superior desplegado | resaltar la entrada
"Settings" | texto visible: el menú con Settings / Activity / Sync now]

[CAPTURA: barra lateral con la sección "Cloud Accounts" activa | resaltar el
logotipo del proveedor junto al nombre de la cuenta | texto visible:
"Cloud Accounts" y el nombre del proveedor activo]

---

## Paso 6 — Verificación final

1. En el explorador, comprueba la **barra lateral** (*Quick access* con pines,
   *Cloud Accounts* con el logotipo del proveedor activo, *This PC*, *Network*).
2. La tabla muestra `Name / Status / Date modified / Type / Size`.
3. Arrastra un archivo local a la carpeta nube, o arrastra un archivo de la
   nube a una carpeta anclada.
4. Clic derecho → **Open with …** sobre un `.docx/.xlsx/.pptx` (usa la suite
   ofimática detectada; si hay varias, *Open with…* deja elegir).

> Gonduo detecta **ONLYOFFICE, LibreOffice, WPS Office y Calligra Suite**.
> Si no hay ninguna instalada, avisa con un error claro en vez de abrir el
> archivo a ciegas. **La compatibilidad garantizada es con ONLYOFFICE.**

[CAPTURA: ventana principal con una cuenta conectada | resaltar la barra
lateral (Quick access + proveedor) y la columna "Status" | texto visible:
nombre de la cuenta en cabecera y "Sincronizando…" o "Al día"]

[CAPTURA: menú contextual sobre un archivo | resaltar "Open with ONLYOFFICE",
"Always keep on this device" y "Free up space" | debe leerse "Properties"]

---

## Paso 7 — Cerrar, bandeja y empezar de cero

* **Cerrar la ventana (`X`) no cierra la app**: la minimiza a la **bandeja del
  sistema** y la sincronización sigue. Desde el icono de Gonduo:
  *Mostrar / restaurar*, *Pausar / reanudar sincronización*, *Cambiar cuenta* y
  *Salir por completo* (esto sí termina el proceso).
* **Navegación**: la barra superior tiene **migas clicables**
  (`OneDrive › Documentos › Pictures`): pulsa un tramo para ir a ese nivel. El
  lápiz (o `Ctrl+L`) activa la escritura manual de ruta.
* **Cambiar de cuenta**: desplegable de la cabecera, fila de la cuenta en
  **Cuentas en la nube** (barra lateral) o icono de la bandeja; los tres
  activan la misma cuenta en caliente.
* **Eliminar una cuenta**: desplegable de cuentas → **Eliminar cuenta…**, o
  **Configuración → Cuentas conectadas → Eliminar cuenta…**. Marca *Eliminar
  también la carpeta espejo* si quieres liberar el nombre para rehacer el alta.
* **Empezar de cero** (borra cuentas, tokens, bases, cachés y carpetas espejo):
  **Configuración → Restablecer Gonduo (de fábrica)…** (casilla *Conservar
  las carpetas espejo* para no borrar tus archivos), o en la terminal
  `flatpak run --command=gonduo io.github.cmaz112.Gonduo reset --fabrica -y`
  (desde el repo con venv: `python Gonduo.py reset --fabrica -y`).

---

## Solución de problemas rápidos

| Problema | Solución |
|---|---|
| "Esta app no está verificada" (Google) | Es normal con tu propia app: Avanzado → Continuar. |
| "Ese ID no parece correcto" (OneDrive) | El campo espera el **ID de aplicación (cliente)** (36 caracteres con guiones, no tu correo). Copia el valor completo y activa **Permitir flujos de clientes públicos**. |
| Azure responde «Debe ser un URI válido» al poner `http://localhost` | Es normal: el formulario «Agregar URI de redireccionamiento» no admite esa dirección. Añádela por el **Manifiesto** (paso 5 del Paso 4.1). |
| «The request is not valid for the application's 'userAudience' configuration» | El registro de Azure tiene otro **tipo de cuenta**. Gonduo ya reintenta solo con el endpoint adecuado (`/common` o `/consumers`) y recuerda el que funciona; si persiste, revisa en **Manifiesto** el valor de `"signInAudience"` y **Guardar** |
| No sé dónde está el ID / qué es `http://localhost` | Pulsa **«¿Cómo lo consigo?»** en el diálogo de OneDrive (o revisa el Paso 4 de esta guía). |
| No abre el documento | Instala ONLYOFFICE, LibreOffice, WPS Office o Calligra Suite (o define el comando en Settings). La compatibilidad garantizada es ONLYOFFICE. |
| «El alias … no está disponible» | Otra cuenta usa ese nombre o la carpeta ya existe: elige otro nombre de cuenta. |
| La `X` no cierra la app | Es lo esperado: se minimiza a la bandeja. Usa *Salir por completo* en el icono de la bandeja. |
| Archivos subidos en bucle | No edites los *ignore patterns*; los temporales de oficina ya están cubiertos. |
| "El formato del archivo no es compatible" | La app ya lo pre-valida y ofrece *Convertir copia* / *Abrir con el visor*. |

---

## Desinstalar / Uninstall

### Español

> **Aviso importante:** `flatpak uninstall` **solo quita la aplicación**. No
> limpia por sí solo `~/.var/app/io.github.cmaz112.Gonduo/`, ni el remoto local
> `gonduo-origin` si lo registraste, ni `build-dir`/`.flatpak-builder`, ni el
> repositorio clonado. El script `./scripts/desinstalar-flatpak.sh` gestiona
> esas limpiezas con confirmaciones seguras y opciones claras.

**Desinstalación interactiva** (pregunta por cada limpieza; por defecto
conserva todo):

```bash
./scripts/desinstalar-flatpak.sh
```

**Desinstalar la app conservando los datos** (cuentas, tokens, estado y
carpetas espejo):

```bash
./scripts/desinstalar-flatpak.sh --conservar-datos
```

Equivalente directo con Flatpak (no borra datos ni restos extra):

```bash
flatpak uninstall --user io.github.cmaz112.Gonduo
```

**Desinstalar la app borrando sus datos** (cuentas, tokens, bases y caché):

```bash
./scripts/desinstalar-flatpak.sh --purgar-datos
```

Equivale a estos dos comandos (el segundo garantiza que la carpeta de datos
desaparece):

```bash
flatpak uninstall --user --delete-data io.github.cmaz112.Gonduo
rm -rf ~/.var/app/io.github.cmaz112.Gonduo
```

**Desinstalar app + datos + build/caché + origen local** (sin preguntas):

```bash
./scripts/desinstalar-flatpak.sh --purgar-datos --limpiar-build --retirar-origen --si
```

Opciones del script (`--ayuda` muestra la ayuda bilingüe ES/EN):

| Opción | Qué hace |
|---|---|
| `--purgar-datos` | Borra `~/.var/app/io.github.cmaz112.Gonduo/` (pide confirmación; con `--si` no pregunta) |
| `--conservar-datos` | Conserva los datos sin preguntar |
| `--limpiar-build` | Borra `build-dir`, `.flatpak-builder`, `flatpak/.flatpak-builder` y `~/.cache/flatpak-builder` (pide confirmación) |
| `--limpiar-runtime` | Ejecuta `flatpak uninstall --unused --user` (solo runtimes/SDK no usados) |
| `--retirar-origen` | Retira el remoto local `gonduo-origin` si existe y ninguna otra app lo usa |
| `--solo-desinstalar` | Solo desinstala la app; no ofrece limpiezas |
| `--si`, `--yes`, `-y` | Responde sí a las confirmaciones de las acciones pedidas explícitamente (no activa limpiezas por sí solo) |
| `-h`, `--help`, `--ayuda` | Muestra la ayuda bilingüe |

Sin opciones, el script desinstala la app y luego pregunta interactivamente por
datos, build/caché y `gonduo-origin` (por defecto: no). En una terminal no
interactiva las confirmaciones son no salvo que uses `--si` con opciones
explícitas.

**Qué borra cada paso y qué queda intacto:**

| Elemento | Lo borra | Qué ocurre / notas |
|---|---|---|
| Instalación de la app: `~/.local/share/flatpak/app/io.github.cmaz112.Gonduo/` (usuario) o `/var/lib/flatpak/app/io.github.cmaz112.Gonduo/` (sistema), y accesos del menú/icono | `flatpak uninstall --user io.github.cmaz112.Gonduo` (o `--system`) | Quita la app. `flatpak uninstall` a secas **no** borra `~/.var/app/...` ni `gonduo-origin`. |
| Datos de la app: `~/.var/app/io.github.cmaz112.Gonduo/` (perfiles, `credentials.json`, `token.json`, `config.json`, `perfiles.json`, `estado.db`, caché) | `flatpak uninstall --delete-data`, el script con `--purgar-datos`, o `rm -rf` | Irreversible. Se conserva si no lo pides/confirmas. |
| Carpeta espejo `~/Gonduo/` (tus archivos sincronizados) | **Nunca** (ni Flatpak ni el script) | Son archivos tuyos. Bórrala a mano solo si ya no la necesitas: `rm -rf ~/Gonduo` |
| Remoto/origen local `gonduo-origin` (si lo registraste) | Script con `--retirar-origen`, o `flatpak remote-delete --user gonduo-origin` | El script se salta su retirada si otra app usa ese origen. |
| Build/caché: `build-dir`, `.flatpak-builder`, `flatpak/.flatpak-builder`, `~/.cache/flatpak-builder` | Script con `--limpiar-build`, o `rm -rf` a mano | Restos de `flatpak-builder`; se conservan salvo que lo pidas. |
| Repositorio clonado `~/gonduo-src` | **No** lo borra el script | Bórralo a mano tras desinstalar: `cd ~ && rm -rf ~/gonduo-src` |
| Runtime/SDK `org.freedesktop.Platform//25.08` y `org.freedesktop.Sdk//25.08` | Script con `--limpiar-runtime` (`flatpak uninstall --unused --user`), o desinstalación explícita manual | Son compartidos; `--unused` solo retira lo que ninguna otra app Flatpak usa. |

**Verificación:**

```bash
flatpak list --app --columns=application,origin | grep -i gonduo || echo "not installed"
test -d ~/.var/app/io.github.cmaz112.Gonduo && echo "data exists" || echo "data absent"
flatpak remotes --columns=name | grep -x gonduo-origin || echo "no gonduo-origin"
ls -ld ~/gonduo-src/build-dir ~/gonduo-src/.flatpak-builder ~/.cache/flatpak-builder 2>/dev/null || true
```

**Comportamiento ante fallos:**

* Si la app o un directorio no existen, no es error: el script es idempotente
  e informa de cada paso.
* Nunca ejecuta `sudo`. Si Gonduo está instalado para todo el sistema, `--system`
  puede pedir autenticación; si falla, imprime el comando
  `sudo flatpak uninstall --system io.github.cmaz112.Gonduo` y continúa.
* Si Gonduo está abierto, ciérralo desde la bandeja (*Salir por completo*) o
  ejecuta `flatpak kill io.github.cmaz112.Gonduo` antes de desinstalar.
* Si otra app usa `gonduo-origin`, el script no lo retira y lo avisa.
* Código de salida `0` si todos los pasos pedidos se completaron y `1` si
  alguno falló; los mensajes muestran el comando manual para reintentar.

### English

> **Important:** `flatpak uninstall` **only removes the application**. It does
> not clean `~/.var/app/io.github.cmaz112.Gonduo/`, the local `gonduo-origin`
> remote if you registered it, `build-dir`/`.flatpak-builder`, or the cloned
> repository. `./scripts/desinstalar-flatpak.sh` manages those cleanups with
> safe confirmations and clear flags (bilingual ES/EN output).

**Interactive uninstall (asks about each cleanup; safe default: keep everything):**

```bash
./scripts/desinstalar-flatpak.sh
```

**Uninstall the app and keep data:**

```bash
./scripts/desinstalar-flatpak.sh --conservar-datos
```

Direct Flatpak equivalent:

```bash
flatpak uninstall --user io.github.cmaz112.Gonduo
```

**Uninstall the app and delete its data:**

```bash
./scripts/desinstalar-flatpak.sh --purgar-datos
```

Direct equivalent:

```bash
flatpak uninstall --user --delete-data io.github.cmaz112.Gonduo
rm -rf ~/.var/app/io.github.cmaz112.Gonduo
```

**Uninstall app + data + build/cache + local origin:**

```bash
./scripts/desinstalar-flatpak.sh --purgar-datos --limpiar-build --retirar-origen --si
```

Flags: `--purgar-datos`, `--conservar-datos`, `--limpiar-build`,
`--limpiar-runtime`, `--retirar-origen`, `--solo-desinstalar`, `--si`/`--yes`/`-y`,
`-h`/`--help`/`--ayuda` (see the Spanish table above; meanings are identical).

What each step removes and what stays intact:

* `flatpak uninstall` removes the app only; `--delete-data` (or the script's
  `--purgar-datos`) removes `~/.var/app/io.github.cmaz112.Gonduo/`. Plain
  `flatpak uninstall` keeps that folder.
* Mirror folder `~/Gonduo/` is **never** removed by Flatpak or the script
  (user files). Delete manually only if you no longer need it:
  `rm -rf ~/Gonduo`
* Local remote/origin `gonduo-origin` is not removed by `flatpak uninstall`;
  the script removes it with `--retirar-origen` only if present and unused by
  other apps.
* `build-dir`, `.flatpak-builder`, `flatpak/.flatpak-builder` and
  `~/.cache/flatpak-builder` are removed only with `--limpiar-build` or
  manually.
* Cloned repo `~/gonduo-src` is **not** removed by the script; remove it
  manually after uninstalling: `cd ~ && rm -rf ~/gonduo-src`
* Freedesktop runtime/SDK `org.freedesktop.Platform//25.08` and
  `org.freedesktop.Sdk//25.08` are shared and not removed by app uninstall;
  `--limpiar-runtime` runs `flatpak uninstall --unused --user`.

Verification:

```bash
flatpak list --app --columns=application,origin | grep -i gonduo || echo "not installed"
test -d ~/.var/app/io.github.cmaz112.Gonduo && echo "data exists" || echo "data absent"
flatpak remotes --columns=name | grep -x gonduo-origin || echo "no gonduo-origin"
ls -ld ~/gonduo-src/build-dir ~/gonduo-src/.flatpak-builder ~/.cache/flatpak-builder 2>/dev/null || true
```

Failure behaviour: missing app/directories are not errors (idempotent);
`sudo` is never invoked (system removal may require
`sudo flatpak uninstall --system io.github.cmaz112.Gonduo`); quit a running
instance from the tray or with `flatpak kill io.github.cmaz112.Gonduo`; the
script skips `gonduo-origin` when another app uses it; exit code is `0` when
all requested steps succeed and `1` if any requested step fails.
