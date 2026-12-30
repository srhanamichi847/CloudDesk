# Checklist de pruebas con cuentas reales

Objetivo: validar de punta a punta el flujo **BYO** (credenciales propias) con
cuentas reales de Google Drive y OneDrive antes de publicar Gonduo.

Precondiciones:

* Instalar el Flatpak (o ejecutar desde el venv): `flatpak run
  io.github.cmaz112.Gonduo` / `./venv/bin/python Gonduo.py gui`.
* Tener a mano: `credentials.json` de Google (OAuth *Desktop app*) y el
  *Application (client) ID* de Azure (*Permitir flujos de clientes públicos*
  activado y `publicClient.redirectUris` = `["http://localhost"]` añadido por
  la página **Manifiesto**, porque el formulario del portal rechaza
  `http://localhost`).
* Cuentas de prueba con pocos archivos (no arrancar contra un Drive enorme en la
  primera prueba).

---

## 1. Login y aislamiento de cuentas

- [ ] **Google Drive (BYO)**: asistente → *Google Drive* → selector de
  `credentials.json` → el navegador abre la pantalla de consentimiento →
  autorizar → vuelve a la app y se crea el perfil.
- [ ] **OneDrive (BYO)**: asistente → *OneDrive* → pegar el **ID de aplicación
  (cliente)** → *Continuar con Microsoft* → consentir → se crea el perfil.
  Comprobar también que el diálogo explica qué es el ID, que «¿Cómo lo consigo?»
  despliega los pasos copiables (con el texto a pegar en el **Manifiesto** y la
  explicación de `http://localhost`) y que «Copiar texto para pegar en Azure»
  copia el bloque al portapapeles y avisa de dónde pegarlo.
- [ ] Cada perfil tiene su propio directorio: revisar que
  `~/.var/app/io.github.cmaz112.Gonduo/data/gonduo/perfiles/<id>/`
  (o `~/.local/share/gonduo/perfiles/<id>/` fuera de Flatpak) contiene
  `config/token.json` con permisos `0600`, `config/credentials.json`,
  `config/config.json` y `estado.db`.
- [ ] No hay mezcla de tokens: el `token.json` de Google sólo tiene credenciales
  de Google y el de OneDrive sólo de Microsoft.
- [ ] **Refresco silencioso**: cerrar y reabrir la app; debe entrar directamente
  sin pedir login.
- [ ] **Re-autenticación limpia**: borrar o revocar el token de una cuenta en el
  proveedor; al abrir, sólo esa cuenta pide reconectar y la otra sigue operativa.

## 2. Primera sincronización espejo

- [ ] Ver la carpeta espejo creada en `~/Gonduo/<Proveedor>/<perfil>` y su
  contenido coincide con la raíz de la nube.
- [ ] La tabla muestra las 5 columnas (`Name`, `Status`, `Date modified`,
  `Type`, `Size`) y los estados cambian a `Synced`.
- [ ] **Subida local**: crear un archivo en la carpeta espejo → aparece en la
  nube; el log (`cache/sync.log`) muestra `[LOCAL -> NUBE] Subido …`.
- [ ] **Bajada remota**: crear/editar un archivo en la nube → se descarga en la
  carpeta espejo.
- [ ] **Anti-bucle**: dejar la app abierta 5 minutos sin tocar nada; el log no
  debe mostrar subidas/descargas repetidas ni crecer la cuota.
- [ ] **Debounce**: guardar varias veces seguidas un documento; debe generar una
  sola subida.
- [ ] **Escritura atómica**: no quedan temporales `.gonduo-tmp-*` en la
  carpeta espejo.
- [ ] **Google Docs**: un documento nativo se exporta a `.docx`; con otro
  editor se abre correctamente (no es texto plano).

## 3. Conflicto controlado

- [ ] Editar el **mismo** archivo de texto en local y en la web (o desde otro
  dispositivo) sin esperar a que sincronice.
- [ ] Dejar que el motor procese: debe conservar la versión local como
  `nombre (conflicto <equipo> <fecha>).ext`, subirla como archivo nuevo y
  descargar la versión remota. Ninguna versión se pierde.
- [ ] Probar también: borrar en la nube un archivo que se modificó en local →
  debe re-subirse (no perderse).

## 4. Apertura y guardado con ONLYOFFICE

- [ ] Doble clic / clic derecho → *Open with ONLYOFFICE* en `.docx`, `.xlsx`,
  `.pptx`, `.odt`, `.ods`, `.odp`, `.pdf` y `.txt`.
- [ ] Un documento nativo de **Google Docs** se exporta primero a `.docx` y abre
  en ONLYOFFICE sin «El formato del archivo no es compatible».
- [ ] Editar y guardar en ONLYOFFICE → el cambio llega a la nube y no aparecen
  locks/temporales subidos (`~$*`, `.~lock.*`, `.gonduo-tmp-*`).
- [ ] Archivo *Online-only*: fijar/abrir lo descarga antes de abrir; *Free up
  space* lo libera y sigue en la nube.
- [ ] Un archivo corrupto o vacío muestra el diálogo con motivo real y las
  opciones *Reintentar* / *Convertir copia* / *Abrir con el visor*, y no abre
  ONLYOFFICE a ciegas.

## 5. Cambio entre cuentas y selector

- [ ] Con dos cuentas sincronizadas, al abrir aparece *Choose an account* con el
  logotipo de cada proveedor.
- [ ] Cambiar de proveedor en la cabecera no cancela transferencias en curso ni
  mezcla estados; el icono de la cuenta activa cambia entre Google Drive y
  OneDrive.
- [ ] El botón *Cloud Accounts* de la barra lateral y el menú contextual (*View
  online*) muestran el logotipo del proveedor activo.
- [ ] Revisar que la ventana, la barra de tareas y el `.desktop` usan el
  logotipo **Gonduo** (no el de un proveedor).

## 6. Flujo Flatpak y permisos

- [ ] Con el Flatpak instalado: leer/escribir en `~/Gonduo` y en las carpetas
  XDG de *Quick access*.
- [ ] Abrir ONLYOFFICE desde el Flatpak de Gonduo (vía `flatpak-spawn --host`)
  sobre una ruta real y ver el guardado reflejado en el espejo.
- [ ] Con muchos directorios, comprobar que si se agota `inotify` el motor cae a
  `PollingObserver` sin errores (`fs.inotify.max_user_watches`).
- [ ] Revisar `Cache/sync.log` y la bandeja/notificaciones sin errores.

## 7. Pendiente para una fase posterior (no bloquea esta entrega)

- [ ] **Modo rápido / conexión exprés** (`TODO(modo-rapido)`): cuando el
  proyecto registre una app pública (client_id por defecto para OneDrive y, si
  aplica, Google verificado), ofrecer «Conexión rápida» en el asistente sin
  pegar credenciales, dejando BYO como opción avanzada.
  - Referencias: `gonduo/gui/selector.py` (`TODO(modo-rapido)`),
    `docs/autenticacion-y-apis.md` §3.

---

## Registro de resultados

| Fecha | Proveedor | Caso | Resultado | Notas |
|---|---|---|---|---|
| | Google Drive | Login BYO | | |
| | OneDrive | Login BYO | | |
| | Google Drive | Primera sync | | |
| | OneDrive | Primera sync | | |
| | Ambos | Conflicto controlado | | |
| | Ambos | ONLYOFFICE abrir/guardar | | |
| | Ambos | Cambio de cuenta | | |
