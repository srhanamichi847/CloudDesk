"""Internacionalización de Gonduo (Español e Inglés).

Sistema de cadenas por diccionarios: ``es`` e ``en``. La elección se detecta
del sistema la primera vez (``LANG``/``LC_ALL``/``LANGUAGE``, con ``es`` como
fallback) y se persiste en la configuración global (``AjustesGlobales.idioma``).

La función :func:`t` devuelve la cadena del idioma activo; al cambiar de idioma
con :func:`establecer_idioma` se notifica a los observadores registrados
(``suscribir``) para que la interfaz se retraduzca en caliente sin reiniciar.
"""

from __future__ import annotations

import contextlib
import locale
import os
from collections.abc import Callable

#: Idiomas soportados (código → nombre visible en su propio idioma).
IDIOMAS: tuple[str, ...] = ("es", "en")
NOMBRES: dict[str, str] = {"es": "Español", "en": "English"}

_idioma = "es"
_observadores: list[Callable[[], None]] = []
_persistidor: Callable[[str], None] | None = None


def detectar_idioma() -> str:
    """Idioma del sistema (``es`` o ``en``), con ``es`` como fallback."""
    for variable in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        valor = os.environ.get(variable)
        if valor:
            codigo = valor.split(".")[0].replace("-", "_").split("_")[0].lower()
            if codigo in IDIOMAS:
                return codigo
    with contextlib.suppress(Exception):  # locale ausente en entornos raros
        codigo, _ = locale.getdefaultlocale() or ("", "")
        if codigo:
            base = codigo.replace("-", "_").split("_")[0].lower()
            if base in IDIOMAS:
                return base
    return "es"


def idioma_actual() -> str:
    """Código del idioma activo."""
    return _idioma


def establecer_idioma(codigo: str | None) -> str:
    """Cambia el idioma y notifica a la interfaz (retraducción en caliente)."""
    global _idioma
    codigo = codigo if codigo in IDIOMAS else detectar_idioma()
    if codigo != _idioma:
        _idioma = codigo
        for observador in list(_observadores):
            with contextlib.suppress(Exception):  # un observador roto no bloquea
                observador()
        if _persistidor is not None:
            with contextlib.suppress(Exception):  # persistir no debe romper el cambio
                _persistidor(_idioma)
    return _idioma


def t(clave: str, **kwargs) -> str:
    """Cadena traducida del idioma activo (con ``{claves}`` rellenables)."""
    texto = _MENSAJES.get(_idioma, _MENSAJES["es"]).get(clave)
    if texto is None:
        texto = _MENSAJES["es"].get(clave) or clave
    if kwargs:
        try:
            return texto.format(**kwargs)
        except (KeyError, IndexError, ValueError):  # pragma: no cover
            return texto
    return texto


def texto_en(clave: str, idioma: str) -> str:
    """Cadena de un idioma concreto (ignora el idioma activo)."""
    return _MENSAJES.get(idioma, _MENSAJES["es"]).get(clave, _MENSAJES["es"].get(clave, clave))


def registrar_persistidor(callback: Callable[[str], None]) -> None:
    """Registra el callback que guarda el idioma en la configuración global."""
    global _persistidor
    _persistidor = callback


def suscribir(observador: Callable[[], None]) -> None:
    """Registra un callback que se ejecutará al cambiar de idioma."""
    if observador not in _observadores:
        _observadores.append(observador)


def desuscribir(observador: Callable[[], None]) -> None:
    """Elimina un callback registrado con :func:`suscribir`."""
    if observador in _observadores:
        _observadores.remove(observador)


_MENSAJES: dict[str, dict[str, str]] = {
    "es": {
        # --- Común ---------------------------------------------------
        "comun.cancelar": "Cancelar",
        "comun.abrir_navegador_nuevo": "Abrir navegador de nuevo",
        "comun.url_placeholder": "La dirección de autorización aparecerá aquí (se puede copiar)",
        "comun.no_abrio_navegador": "No se pudo abrir el navegador automáticamente. Copia la dirección de arriba y ábrela a mano.",
        "comun.abriendo_navegador": "Abriendo el navegador… espera a completar la autorización.",
        "comun.autorizacion_completada": "Autorización completada. Conectando…",
        "comun.no_autorizado": "No se pudo autorizar: {mensaje}",
        "comun.no_guardar_archivo": "No se pudo guardar el archivo",
        "comun.no_pudo_autorizar": "No se pudo autorizar",
        "comun.copiado_portapapeles": "Copiado al portapapeles ({que}).",
        # --- Alias / carpeta espejo ----------------------------------
        "alias.label": "Nombre de la cuenta (carpeta):",
        "alias.placeholder": "p. ej. ana-personal o ana-trabajo",
        "alias.espejo_label": "Carpeta espejo:",
        "alias.espejo_vacio": "(escribe un nombre para ver la carpeta)",
        "alias.no_disponible": "⚠ No disponible: {motivo}. Escribe otro nombre.",
        "alias.falta": "Ponle un nombre a la cuenta (por ejemplo {ejemplo}): será el nombre de su carpeta.",
        "alias.ocupado": "Ese nombre no está disponible: {motivo}. Escribe otro.",
        # --- Google --------------------------------------------------
        "google.ventana": "Conectar con Google",
        "google.titulo": "Inicia sesión en Google Drive",
        "google.descripcion": (
            "Gonduo te pedirá permiso para ver y guardar tus archivos. "
            "Google no permite escribir la contraseña aquí: se abrirá tu navegador "
            "para que inicies sesión con seguridad. Gonduo nunca ve tu contraseña.\n"
            "Antes, elige el archivo que identifica a la aplicación ante Google."
        ),
        "google.aviso_cliente": (
            "Falta el archivo de Google (se llama <code>credentials.json</code>). "
            "Pulsa <b>«Seleccionar credentials.json…»</b> y elige el archivo que "
            "descargaste. Si aún no lo tienes, abre <b>«¿Cómo lo consigo?»</b>."
        ),
        "google.ruta_tooltip": "Carpeta privada del perfil donde se guarda el archivo de Google",
        "google.copiar_ruta": "Copiar ruta",
        "google.copiar_ruta_tooltip": "Copia la ruta de la carpeta donde se guarda",
        "google.boton_cliente": "Seleccionar credentials.json…",
        "google.boton_ayuda": "¿Cómo lo consigo?",
        "google.boton_portal": "Abrir la consola de Google",
        "google.cuenta_label": "Tu cuenta (opcional):",
        "google.cuenta_placeholder": "tucuenta@gmail.com (opcional, solo informativo)",
        "google.siguientes_pasos": (
            "<b>Siguientes pasos:</b> pon un nombre a la cuenta (será su carpeta "
            "espejo) y pulsa «Continuar con Google» para autorizar en el navegador."
        ),
        "google.boton_conectar": "Continuar con Google",
        "google.estado_sin_conectar": "Sin conectar",
        "google.elegir_archivo": "Selecciona el archivo de Google (.json)",
        "google.filtro_json": "Archivo JSON (*.json);;Todos los archivos (*)",
        "google.archivo_guardado": (
            "Archivo guardado. Ahora escribe un nombre para la cuenta (por ejemplo "
            "ana-personal) y pulsa «Continuar con Google»: se abrirá el "
            "navegador para dar el permiso final."
        ),
        "google.falta_archivo": (
            "Falta el archivo de Google: pulsa «Seleccionar credentials.json…» y "
            "elige el JSON que descargaste."
        ),
        "google.oauth_hint": (
            "Si el navegador no vuelve a Gonduo tras dar permiso, comprueba "
            "que has aprobado en la ventana de Google y que la app tiene acceso "
            "a la red (en Flatpak: permiso de red y puerto loopback 127.0.0.1)."
        ),
        "google.intento_previo_limpiado": (
            "Se detectó un intento anterior sin terminar y se ha limpiado. "
            "Vuelve a pulsar «Continuar con Google»."
        ),
        # --- OneDrive ------------------------------------------------
        "onedrive.ventana": "Conectar con OneDrive",
        "onedrive.titulo": "Inicia sesión en OneDrive",
        "onedrive.descripcion": (
            "Gonduo te pedirá permiso para ver y guardar tus archivos. "
            "No escribas aquí tu contraseña de Outlook: se abrirá tu navegador para "
            "iniciar sesión con seguridad. Gonduo nunca ve tu contraseña."
        ),
        "onedrive.aviso_id": (
            "<b>¿Qué es el «ID de aplicación (cliente)»?</b> No es tu correo de "
            "Outlook ni tu contraseña. Es un código (36 caracteres con guiones) que "
            "Microsoft te da una sola vez al registrar la aplicación. "
            "Si no lo tienes, pulsa <b>«¿Cómo lo consigo?»</b>: son 6 pasos y solo "
            "se hace la primera vez."
        ),
        "onedrive.id_label": "ID de aplicación (cliente):",
        "onedrive.id_tooltip": "Ejemplo de formato: 00000000-0000-0000-0000-000000000000 (36 caracteres con guiones)",
        "onedrive.boton_ayuda": "¿Cómo lo consigo?",
        "onedrive.boton_portal": "Abrir el portal de Microsoft",
        "onedrive.boton_copiar": "Copiar texto para pegar en Azure",
        "onedrive.boton_copiar_tooltip": (
            "Copia un texto al portapapeles para que lo pegues con Ctrl+V en la "
            "página «Manifiesto» de Azure (paso 5 de ¿Cómo lo consigo?). "
            "No cambia nada en Azure."
        ),
        "onedrive.siguientes_pasos": (
            "<b>Siguientes pasos:</b> pon un nombre a la cuenta (será su carpeta "
            "espejo) y pulsa «Continuar con Microsoft» para autorizar en el "
            "navegador."
        ),
        "onedrive.boton_conectar": "Continuar con Microsoft",
        "onedrive.estado_sin_conectar": "Sin conectar",
        "onedrive.falta_id": "Falta el ID de aplicación. Pega el código que te dio Microsoft o pulsa «¿Cómo lo consigo?» para obtenerlo.",
        "onedrive.id_invalido": "Ese ID no parece correcto: debe tener 36 caracteres con guiones, por ejemplo {ejemplo}. Revisa que lo hayas copiado completo (sin espacios).",
        "onedrive.copiado": "Texto copiado. Ahora pégalo con Ctrl+V en Azure, en el «Manifiesto» (paso 5 de la ayuda), donde borraste los corchetes [] de la línea redirectUris, y pulsa «Guardar».",
        # --- Idioma --------------------------------------------------
        "idioma.label": "Idioma:",
        "idioma.es": "Español",
        "idioma.en": "English",

        # --- Interfaz principal (barra lateral, ventana, tabla) ----------
        "ui.quick_access": "Acceso rápido",
        "ui.quick_access_unpin": "Quitar de Acceso rápido",
        "ui.quick_access_pin": "Anclar una carpeta local a Acceso rápido",
        "ui.cloud_accounts": "Cuentas en la nube",
        "ui.open_cloud": "Abrir la carpeta de la nube sincronizada",
        "ui.this_pc": "Este equipo",
        "ui.browse_local": "Explorar carpetas locales",
        "ui.network": "Red",
        "ui.network_tip": "Ubicaciones de red",
        "ui.cloud_generic": "Nube",
        "ui.sync_status": "Estado de sincronización",
        "ui.back": "Atrás (Alt+←)",
        "ui.up": "Subir un nivel",
        "ui.switch_provider": "Cambiar proveedor de nube",
        "ui.refresh": "Actualizar (F5 / Ctrl+R)",
        "ui.search": "Buscar",
        "ui.ready": "Listo",
        "ui.activity": "Actividad",
        "ui.activity_tip": "Mostrar/ocultar la cola de transferencias",
        "ui.no_transfers": "Aún no hay transferencias",
        "ui.empty_folder": "Esta carpeta está vacía.",
        "ui.network_unavailable": "Las ubicaciones de red no están disponibles dentro de esta sandbox.",
        "ui.add_account": "Agregar cuenta…",
        "ui.settings": "Configuración",
        "ui.sync_now": "Sincronizar ahora",
        "ui.minimize_to_tray": "Minimizar a la bandeja al cerrar",
        "ui.reset_factory": "Restablecer Gonduo (de fábrica)…",
        "ui.reset_button": "Restablecer Gonduo (de fábrica)…",
        "ui.reset_keep_mirrors": "Conservar las carpetas espejo (no borrar mis archivos)",
        "ui.reset_confirm_keep": "Se borrarán todas las cuentas, tokens y bases de datos de Gonduo (las carpetas espejo se conservan):\n\n{lista}\n\n¿Continuar?",
        "ui.reset_title": "Restablecer Gonduo",
        "ui.reset_confirm": "Se borrarán todas las cuentas, tokens, bases de datos y carpetas espejo de Gonduo:\n\n{lista}\n\n¿Continuar?",
        "ui.reset_more": "… y {n} más",
        "ui.reset_done": "Se eliminaron {n} elemento(s).\n\nVuelve a abrir Gonduo para empezar de cero.",
        "ui.accounts_section": "Cuentas conectadas",
        "ui.accounts_none": "(ninguna cuenta conectada)",
        "ui.delete_account": "Eliminar cuenta…",
        "ui.delete_account_title": "Eliminar cuenta",
        "ui.delete_account_confirm": "¿Eliminar la cuenta «{titulo}»?",
        "ui.delete_account_detail": "Se borrarán su sesión, credenciales, token, configuración y base de datos. Esta acción no se puede deshacer.",
        "ui.delete_account_mirror": "Eliminar también la carpeta espejo (libera el nombre para volver a conectarla)",
        "ui.delete_account_done": "Se eliminó la cuenta «{titulo}».",
        "ui.connecting_to": "Conectando con {nombre}…",
        "ui.no_credentials": "No hay credenciales válidas; vuelve a conectar la cuenta.",
        "ui.sync_folder_msg": "Sincronizando {ruta}",
        "ui.sync_unavailable": "Sincronización no disponible: {motivo}",
        "ui.not_connected": "Sin conexión: {mensaje}",
        "ui.switched_to": "Cambiado a {titulo}",
        "ui.loading": "Cargando {nombre}…",
        "ui.items": "{n} elemento(s) · {perfil}",
        "ui.error_generic": "Error: {mensaje}",
        "ui.downloading": "Descargando {nombre}…",
        "ui.could_not_download": "No se pudo descargar {nombre}",
        "ui.downloaded": "Descargado {nombre}",
        "ui.could_not_open": "No se pudo abrir {nombre}",
        "ui.opened": "Abierto {nombre}",
        "ui.opening_with": "Abriendo {nombre} con {metodo}",
        "ui.could_not_open_err": "No se pudo abrir {nombre}: {error}",
        "ui.not_available": "{nombre} todavía no está disponible",
        "ui.sync_failed": "Fallo la transferencia de {nombre}: {motivo}",
        "ui.uploading": "Subiendo {n} elemento(s)…",
        "ui.uploading_title": "Subiendo a la nube",
        "ui.uploaded": "{n} elemento(s) subidos",
        "ui.download_to": "Descargando a {ruta}…",
        "ui.folder_created": "Carpeta «{nombre}» creada",
        "ui.renamed_to": "Renombrado a «{nombre}»",
        "ui.moved_trash": "{n} elemento(s) movidos a la papelera",
        "ui.keep_device": "Conservando {nombre} en este dispositivo…",
        "ui.keep_device_ok": "{nombre} está disponible en este dispositivo",
        "ui.keep_device_fail": "No se pudo fijar {nombre}",
        "ui.freeing": "Liberando espacio de {nombre}…",
        "ui.freed_ok": "Espacio liberado para {nombre}",
        "ui.freed_fail": "No se pudo liberar espacio para {nombre}",
        "ui.exporting": "Exportando {nombre}…",
        "ui.exported": "Exportado {nombre}",
        "ui.converting": "Convirtiendo {nombre}…",
        "ui.converted": "Convertido ({metodo}): {nombre}",
        "ui.new_folder": "Nueva carpeta",
        "ui.folder_name": "Nombre de la carpeta:",
        "ui.rename": "Renombrar",
        "ui.new_name": "Nuevo nombre:",
        "ui.properties": "Propiedades",
        "ui.props_name": "Nombre: {valor}",
        "ui.props_type": "Tipo: {valor}",
        "ui.props_size": "Tamaño: {valor}",
        "ui.props_modified": "Modificado: {valor}",
        "ui.props_status": "Estado: {valor}",
        "ui.props_cloud_id": "ID en la nube: {valor}",
        "ui.props_mirror": "Ruta espejo: {valor}",
        "ui.props_local": "Ruta local: {valor}",
        "ui.trash": "Papelera",
        "ui.trash_confirm": "¿Mover a la papelera {n} elemento(s)?\n{lista}",
        "ui.free_space_title": "Liberar espacio",
        "ui.free_space_confirm": "¿Eliminar la copia local de «{nombre}»?\nEl archivo seguirá en la nube y se descargará al abrirlo.",
        "ui.exists": "«{nombre}» ya existe.",
        "ui.no_cloud_folder": "Abre una carpeta de la nube antes de soltar archivos locales.",
        "ui.no_suite_title": "No hay suite ofimática instalada",
        "ui.no_suite_body": "No se puede abrir «{nombre}».\n\n{detalle}\n\nInstala ONLYOFFICE Desktop Editors, LibreOffice, WPS Office o Calligra Suite. La compatibilidad de Gonduo está garantizada con ONLYOFFICE.",
        "ui.no_suite_detail": "No se detectó ninguna de las 4 suites ofimáticas principales (ONLYOFFICE Desktop Editors, LibreOffice, WPS Office o Calligra Suite).",
        "ui.problem_onlyoffice_title": "No se puede abrir con ONLYOFFICE",
        "ui.problem_onlyoffice_text": "No se pudo abrir «{nombre}» con ONLYOFFICE.",
        "ui.problem_onlyoffice_detail": "Detalle del lanzador: {error}",
        "ui.problem_onlyoffice_hint": "Sugerencia: usa «Convertir copia» para crear un archivo {destino} válido o abre con el visor del sistema.",
        "ui.btn_retry": "Reintentar descarga/exportación",
        "ui.btn_convert": "Convertir copia a {formato}",
        "ui.btn_system": "Abrir con el visor del sistema",
        "ui.problem_no_download": "El archivo aún no está descargado en este dispositivo.",
        "ui.problem_no_export": "Este documento nativo de Google no tiene formato de exportación soportado por ONLYOFFICE.",
        "ui.download_folder": "Descargando carpeta",
        "ui.copying_folder": "Copiando «{nombre}»…",
        "ui.copied_files": "{n} archivo(s) copiados a {ruta}",
        "ui.copying_to": "Copiando a {destino}…",
        "ui.copy_done": "Copiado a {destino}",
        "ui.copy_failed": "No se pudo copiar: {motivo}",
        "ui.copy_canceled": "Copia cancelada",
        "ui.copy_nothing": "No hay nada seleccionado para copiar",
        "ui.profile_missing": "No existe la cuenta «{perfil}» (¿se eliminó?)",
        "ui.paste_nothing": "No hay nada que pegar",
        "ui.move_confirm": "¿Mover {n} elemento(s) a «{destino}»?",
        "ui.move_confirm_detail": "Se copiarán y luego se eliminarán del origen. Esta acción no se puede deshacer.",
        "ui.move_done": "Movido a {destino}",
        "ui.move_failed": "No se pudo mover: {motivo}",
        "ui.pending_queue": "en cola",
        "ui.done": "completado",
        "ui.cancelled": "cancelado",
        "ui.error_word": "error",
        "ui.transfer_error": "Error de transferencia",
        "ui.clear": "Limpiar",
        "ui.clear_tip": "Quitar las transferencias terminadas",
        "ui.without_transfers": "Sin transferencias",
        "ui.cancel": "Cancelar",
        "ui.path_tip": "Escribir una ruta (Ctrl+L)",
        "ui.auto_detect": "Auto (la primera detectada)",
        "ui.office_suite": "Suite ofimática:",
        "ui.settings_language": "Idioma / Language:",
        "ui.settings_sync_folder": "Carpeta de sincronización:",
        "ui.settings_choose": "Elegir…",
        "ui.settings_onlyoffice_cmd": "Comando de ONLYOFFICE:",
        "ui.settings_onlyoffice_ph": "Auto (Flatpak/host) — p. ej.: flatpak run org.onlyoffice.desktopeditors {archivo}",
        "ui.settings_ignore": "Patrones ignorados:",
        "ui.settings_poll": "Intervalo de sondeo (s):",
        "ui.settings_debounce": "Agrupación de cambios (s):",
        "ui.settings_trash": "Mover eliminaciones remotas a la papelera",
        "ui.settings_google_docs": "Exportar Google Docs/Sheets/Slides a formatos de Office",
        "ui.settings_status": "Estado: {ruta}",
        "ui.settings_profile": "Perfil: {perfil} ({proveedor})",
        "ui.invalid_number": "Valor numérico inválido.",
        "ui.folder_dialog_title": "Selecciona una carpeta",
        "ui.convert_failed": "No se pudo convertir la copia",
        "ui.tray_show": "Mostrar / restaurar",
        "ui.tray_pause": "Pausar / reanudar sincronización",
        "ui.tray_switch": "Cambiar cuenta",
        "ui.tray_quit": "Salir por completo",
        "ui.tray_running_title": "Gonduo sigue en segundo plano",
        "ui.tray_running_body": "La sincronización continúa. Haz clic en el icono para volver.",
        "ui.tray_running_bar": "Gonduo sigue ejecutándose en la bandeja",
        # --- Menú contextual ---------------------------------------------
        "menu.view": "Ver",
        "menu.icons_xl": "Iconos extra grandes",
        "menu.icons_l": "Iconos grandes",
        "menu.icons_m": "Iconos medianos",
        "menu.icons_s": "Iconos pequeños",
        "menu.details": "Detalles",
        "menu.sort_by": "Ordenar por",
        "menu.name": "Nombre",
        "menu.date": "Fecha de modificación",
        "menu.type": "Tipo",
        "menu.size": "Tamaño",
        "menu.asc": "Ascendente",
        "menu.desc": "Descendente",
        "menu.refresh": "Actualizar",
        "menu.open": "Abrir",
        "menu.open_with": "Abrir con {suite}",
        "menu.open_with_ellipsis": "Abrir con…",
        "menu.view_online": "Ver en línea",
        "menu.keep_device": "Conservar en este dispositivo",
        "menu.free_space": "Liberar espacio",
        "menu.new": "Nuevo",
        "menu.folder": "Carpeta",
        "menu.rename": "Renombrar",
        "menu.trash": "Papelera",
        "menu.properties": "Propiedades",
        "menu.settings": "Configuración",
        "menu.copy_to": "Copiar a…",
        "menu.move_to": "Mover a…",
        "menu.paste": "Pegar",
        "menu.copy_local": "A una carpeta local…",
        "menu.move_local": "A una carpeta local…",
        "menu.copy_to_account": "{cuenta}",
        "ui.copy_started": "Copiando a {destino}…",
        "ui.move_started": "Moviendo a {destino}…",
        # --- Tabla -------------------------------------------------------
        "tabla.name": "Nombre",
        "tabla.status": "Estado",
        "tabla.date": "Fecha de modificación",
        "tabla.type": "Tipo",
        "tabla.size": "Tamaño",
        "tipo.carpeta": "Carpeta de archivos",
        "tipo.archivo": "Archivo",
        "tipo.archivo_ext": "Archivo {ext}",
        "tipo.google_docs": "Google Docs",
        "tipo.google_sheets": "Google Sheets",
        "tipo.google_slides": "Google Slides",
        "tipo.google_archivo": "Archivo de Google",
        "estado.sincronizado": "Sincronizado",
        "estado.fijado": "En este dispositivo",
        "estado.solo_nube": "Solo en línea",
        "estado.pendiente": "Pendiente",
        "estado.conflicto": "Conflicto",
        "estado.local": "Local",
        "estado.motor_idle": "Al día",
        "estado.motor_syncing": "Sincronizando…",
        "estado.motor_paused": "En pausa",
        "estado.motor_error": "Error",
        # --- Selector y onboarding --------------------------------------
        "sel.titulo_ventana": "Abrir Gonduo",
        "sel.elige_cuenta": "Elige una cuenta",
        "sel.ayuda": "Tienes varias cuentas sincronizadas. Elige cuál abrir; podrás cambiar de proveedor en caliente desde la cabecera sin perder las colas.",
        "sel.agregar_cuenta": "Agregar cuenta…",
        "sel.abrir": "Abrir",
        "onb.ventana": "Conectar una cuenta",
        "onb.titulo": "Conecta una cuenta en la nube",
        "onb.ayuda": "Elige el proveedor que quieres sincronizar. Cada cuenta queda aislada con su propia base de datos, token y carpeta espejo.",
        "onb.google": "Google Drive\nOAuth 2.0 con credentials.json (Google Cloud)",
        "onb.onedrive": "OneDrive\nMicrosoft Graph con client_id de Azure (PKCE)",
        "alias.titulo_en_uso": "Nombre de cuenta en uso",
    },
    "en": {
        # --- Common --------------------------------------------------
        "comun.cancelar": "Cancel",
        "comun.abrir_navegador_nuevo": "Open browser again",
        "comun.url_placeholder": "The authorization URL will appear here (copyable)",
        "comun.no_abrio_navegador": "Could not open the browser automatically. Copy the URL above and open it manually.",
        "comun.abriendo_navegador": "Opening the browser… wait to complete the authorization.",
        "comun.autorizacion_completada": "Authorization complete. Connecting…",
        "comun.no_autorizado": "Could not authorize: {mensaje}",
        "comun.no_guardar_archivo": "Could not save the file",
        "comun.no_pudo_autorizar": "Could not authorize",
        "comun.copiado_portapapeles": "Copied to clipboard ({que}).",
        # --- Account alias / mirror folder ---------------------------
        "alias.label": "Account name (folder):",
        "alias.placeholder": "e.g. ana-personal or ana-work",
        "alias.espejo_label": "Mirror folder:",
        "alias.espejo_vacio": "(type a name to see the folder)",
        "alias.no_disponible": "⚠ Unavailable: {motivo}. Type another name.",
        "alias.falta": "Name the account (e.g. {ejemplo}): it will be its folder name.",
        "alias.ocupado": "That name is not available: {motivo}. Type another.",
        # --- Google --------------------------------------------------
        "google.ventana": "Connect to Google",
        "google.titulo": "Sign in to Google Drive",
        "google.descripcion": (
            "Gonduo will ask permission to view and save your files. "
            "Google does not allow entering your password here: your browser will "
            "open so you can sign in securely. Gonduo never sees your password.\n"
            "First, choose the file that identifies the app to Google."
        ),
        "google.aviso_cliente": (
            "The Google file (named <code>credentials.json</code>) is missing. "
            "Click <b>«Select credentials.json…»</b> and choose the file you "
            "downloaded. If you don't have it yet, open <b>«How do I get it?»</b>."
        ),
        "google.ruta_tooltip": "Private profile folder where the Google file is stored",
        "google.copiar_ruta": "Copy path",
        "google.copiar_ruta_tooltip": "Copy the path of the folder where it is stored",
        "google.boton_cliente": "Select credentials.json…",
        "google.boton_ayuda": "How do I get it?",
        "google.boton_portal": "Open the Google console",
        "google.cuenta_label": "Your account (optional):",
        "google.cuenta_placeholder": "youraccount@gmail.com (optional, informational only)",
        "google.siguientes_pasos": (
            "<b>Next steps:</b> name the account (it will be its mirror folder) "
            "and click «Continue with Google» to authorize in the browser."
        ),
        "google.boton_conectar": "Continue with Google",
        "google.estado_sin_conectar": "Not connected",
        "google.elegir_archivo": "Select the Google file (.json)",
        "google.filtro_json": "JSON file (*.json);;All files (*)",
        "google.archivo_guardado": (
            "File saved. Now type a name for the account (e.g. ana-personal) "
            "and click «Continue with Google»: the browser will open for the final "
            "permission."
        ),
        "google.falta_archivo": (
            "The Google file is missing: click «Select credentials.json…» and "
            "choose the JSON you downloaded."
        ),
        "google.oauth_hint": (
            "If the browser does not return to Gonduo after you allow access, "
            "check that you approved in the Google window and that the app has "
            "network access (on Flatpak: network permission and the 127.0.0.1 "
            "loopback port)."
        ),
        "google.intento_previo_limpiado": (
            "A previous unfinished attempt was detected and cleaned up. "
            "Click «Continue with Google» again."
        ),
        # --- OneDrive ------------------------------------------------
        "onedrive.ventana": "Connect to OneDrive",
        "onedrive.titulo": "Sign in to OneDrive",
        "onedrive.descripcion": (
            "Gonduo will ask permission to view and save your files. "
            "Do not type your Outlook password here: your browser will open for "
            "secure sign-in. Gonduo never sees your password."
        ),
        "onedrive.aviso_id": (
            "<b>What is the «Application (client) ID»?</b> It is not your Outlook "
            "email or your password. It is a code (36 characters with dashes) that "
            "Microsoft gives you once when you register the app. "
            "If you don't have it, click <b>«How do I get it?»</b>: 6 steps, done "
            "only the first time."
        ),
        "onedrive.id_label": "Application (client) ID:",
        "onedrive.id_tooltip": "Format example: 00000000-0000-0000-0000-000000000000 (36 characters with dashes)",
        "onedrive.boton_ayuda": "How do I get it?",
        "onedrive.boton_portal": "Open the Microsoft portal",
        "onedrive.boton_copiar": "Copy text to paste in Azure",
        "onedrive.boton_copiar_tooltip": (
            "Copies a text to the clipboard so you paste it with Ctrl+V in the "
            "«Manifest» page of Azure (step 5 of How do I get it?). "
            "It does not change anything in Azure."
        ),
        "onedrive.siguientes_pasos": (
            "<b>Next steps:</b> name the account (it will be its mirror folder) "
            "and click «Continue with Microsoft» to authorize in the browser."
        ),
        "onedrive.boton_conectar": "Continue with Microsoft",
        "onedrive.estado_sin_conectar": "Not connected",
        "onedrive.falta_id": "The application ID is missing. Paste the code Microsoft gave you or click «How do I get it?» to obtain it.",
        "onedrive.id_invalido": "That ID doesn't look right: it must be 36 characters with dashes, e.g. {ejemplo}. Check you copied it completely (no spaces).",
        "onedrive.copiado": "Text copied. Now paste it with Ctrl+V in Azure, in the «Manifest» page (step 5 of the help), where you deleted the [] brackets from the redirectUris line, and click «Save».",
        # --- Language ------------------------------------------------
        "idioma.label": "Language:",
        "idioma.es": "Español",
        "idioma.en": "English",

        # --- Main UI (sidebar, window, table) ----------------------------
        "ui.quick_access": "Quick access",
        "ui.quick_access_unpin": "Unpin from Quick access",
        "ui.quick_access_pin": "Pin a local folder to Quick access",
        "ui.cloud_accounts": "Cloud Accounts",
        "ui.open_cloud": "Open the synchronized cloud folder",
        "ui.this_pc": "This PC",
        "ui.browse_local": "Browse local folders",
        "ui.network": "Network",
        "ui.network_tip": "Network locations",
        "ui.cloud_generic": "Cloud",
        "ui.sync_status": "Sync status",
        "ui.back": "Back (Alt+←)",
        "ui.up": "Up one level",
        "ui.switch_provider": "Switch cloud provider",
        "ui.refresh": "Refresh (F5 / Ctrl+R)",
        "ui.search": "Search",
        "ui.ready": "Ready",
        "ui.activity": "Activity",
        "ui.activity_tip": "Show/hide the transfer queue",
        "ui.no_transfers": "No transfers yet",
        "ui.empty_folder": "This folder is empty.",
        "ui.network_unavailable": "Network locations are not available inside this sandbox.",
        "ui.add_account": "Add account…",
        "ui.settings": "Settings",
        "ui.sync_now": "Sync now",
        "ui.minimize_to_tray": "Minimize to tray on close",
        "ui.reset_factory": "Reset Gonduo (factory reset)…",
        "ui.reset_button": "Reset Gonduo (factory reset)…",
        "ui.reset_keep_mirrors": "Keep mirror folders (do not delete my files)",
        "ui.reset_confirm_keep": "All Gonduo accounts, tokens and databases will be deleted (mirror folders are kept):\n\n{lista}\n\nContinue?",
        "ui.reset_title": "Reset Gonduo",
        "ui.reset_confirm": "All Gonduo accounts, tokens, databases and mirror folders will be deleted:\n\n{lista}\n\nContinue?",
        "ui.reset_more": "… and {n} more",
        "ui.reset_done": "{n} item(s) removed.\n\nReopen Gonduo to start from scratch.",
        "ui.accounts_section": "Connected accounts",
        "ui.accounts_none": "(no accounts connected)",
        "ui.delete_account": "Delete account…",
        "ui.delete_account_title": "Delete account",
        "ui.delete_account_confirm": "Delete the account «{titulo}»?",
        "ui.delete_account_detail": "Its session, credentials, token, configuration and database will be removed. This cannot be undone.",
        "ui.delete_account_mirror": "Also delete the mirror folder (frees the name so you can connect it again)",
        "ui.delete_account_done": "Account «{titulo}» was deleted.",
        "ui.connecting_to": "Connecting to {nombre}…",
        "ui.no_credentials": "No valid credentials; connect the account again.",
        "ui.sync_folder_msg": "Synchronizing {ruta}",
        "ui.sync_unavailable": "Sync unavailable: {motivo}",
        "ui.not_connected": "Not connected: {mensaje}",
        "ui.switched_to": "Switched to {titulo}",
        "ui.loading": "Loading {nombre}…",
        "ui.items": "{n} item(s) · {perfil}",
        "ui.error_generic": "Error: {mensaje}",
        "ui.downloading": "Downloading {nombre}…",
        "ui.could_not_download": "Could not download {nombre}",
        "ui.downloaded": "Downloaded {nombre}",
        "ui.could_not_open": "Could not open {nombre}",
        "ui.opened": "Opened {nombre}",
        "ui.opening_with": "Opening {nombre} with {metodo}",
        "ui.could_not_open_err": "Could not open {nombre}: {error}",
        "ui.not_available": "{nombre} is not available yet",
        "ui.sync_failed": "Failed to transfer {nombre}: {motivo}",
        "ui.uploading": "Uploading {n} item(s)…",
        "ui.uploading_title": "Uploading to the cloud",
        "ui.uploaded": "{n} item(s) uploaded",
        "ui.download_to": "Downloading to {ruta}…",
        "ui.folder_created": "Folder «{nombre}» created",
        "ui.renamed_to": "Renamed to «{nombre}»",
        "ui.moved_trash": "{n} item(s) moved to trash",
        "ui.keep_device": "Keeping {nombre} on this device…",
        "ui.keep_device_ok": "{nombre} is available on this device",
        "ui.keep_device_fail": "Could not pin {nombre}",
        "ui.freeing": "Freeing up space for {nombre}…",
        "ui.freed_ok": "Freed local space for {nombre}",
        "ui.freed_fail": "Could not free space for {nombre}",
        "ui.exporting": "Exporting {nombre}…",
        "ui.exported": "Exported {nombre}",
        "ui.converting": "Converting {nombre}…",
        "ui.converted": "Converted ({metodo}): {nombre}",
        "ui.new_folder": "New folder",
        "ui.folder_name": "Folder name:",
        "ui.rename": "Rename",
        "ui.new_name": "New name:",
        "ui.properties": "Properties",
        "ui.props_name": "Name: {valor}",
        "ui.props_type": "Type: {valor}",
        "ui.props_size": "Size: {valor}",
        "ui.props_modified": "Modified: {valor}",
        "ui.props_status": "Status: {valor}",
        "ui.props_cloud_id": "Cloud ID: {valor}",
        "ui.props_mirror": "Mirror path: {valor}",
        "ui.props_local": "Local path: {valor}",
        "ui.trash": "Trash",
        "ui.trash_confirm": "Move {n} item(s) to trash?\n{lista}",
        "ui.free_space_title": "Free up space",
        "ui.free_space_confirm": "Delete the local copy of «{nombre}»?\nThe file stays in the cloud and will be downloaded when opened.",
        "ui.exists": "«{nombre}» already exists.",
        "ui.no_cloud_folder": "Open a cloud folder before dropping local files",
        "ui.no_suite_title": "No office suite installed",
        "ui.no_suite_body": "Cannot open «{nombre}».\n\n{detalle}\n\nInstall ONLYOFFICE Desktop Editors, LibreOffice, WPS Office or Calligra Suite. Gonduo compatibility is guaranteed with ONLYOFFICE.",
        "ui.no_suite_detail": "None of the 4 main Linux office suites was detected (ONLYOFFICE Desktop Editors, LibreOffice, WPS Office or Calligra Suite).",
        "ui.problem_onlyoffice_title": "Cannot open with ONLYOFFICE",
        "ui.problem_onlyoffice_text": "Could not open «{nombre}» with ONLYOFFICE.",
        "ui.problem_onlyoffice_detail": "Launcher detail: {error}",
        "ui.problem_onlyoffice_hint": "Hint: use «Convert copy» to create a valid {destino} file or open with the system viewer.",
        "ui.btn_retry": "Retry download/export",
        "ui.btn_convert": "Convert copy to {formato}",
        "ui.btn_system": "Open with the system viewer",
        "ui.problem_no_download": "The file is not downloaded on this device yet.",
        "ui.problem_no_export": "This Google native document has no export format supported by ONLYOFFICE.",
        "ui.download_folder": "Downloading folder",
        "ui.copying_folder": "Copying «{nombre}»…",
        "ui.copied_files": "{n} file(s) copied to {ruta}",
        "ui.copying_to": "Copying to {destino}…",
        "ui.copy_done": "Copied to {destino}",
        "ui.copy_failed": "Could not copy: {motivo}",
        "ui.copy_canceled": "Copy cancelled",
        "ui.copy_nothing": "Nothing selected to copy",
        "ui.profile_missing": "The account «{perfil}» does not exist (was it removed?)",
        "ui.paste_nothing": "Nothing to paste",
        "ui.move_confirm": "Move {n} item(s) to «{destino}»?",
        "ui.move_confirm_detail": "They will be copied and then deleted from the source. This cannot be undone.",
        "ui.move_done": "Moved to {destino}",
        "ui.move_failed": "Could not move: {motivo}",
        "ui.pending_queue": "queued",
        "ui.done": "completed",
        "ui.cancelled": "cancelled",
        "ui.error_word": "error",
        "ui.transfer_error": "Transfer error",
        "ui.clear": "Clear",
        "ui.clear_tip": "Remove finished transfers",
        "ui.without_transfers": "No transfers",
        "ui.cancel": "Cancel",
        "ui.path_tip": "Write a path (Ctrl+L)",
        "ui.auto_detect": "Auto (first detected)",
        "ui.office_suite": "Office suite:",
        "ui.settings_language": "Idioma / Language:",
        "ui.settings_sync_folder": "Sync folder:",
        "ui.settings_choose": "Choose…",
        "ui.settings_onlyoffice_cmd": "ONLYOFFICE command:",
        "ui.settings_onlyoffice_ph": "Auto (Flatpak/host) — e.g.: flatpak run org.onlyoffice.desktopeditors {archivo}",
        "ui.settings_ignore": "Ignore patterns:",
        "ui.settings_poll": "Poll interval (s):",
        "ui.settings_debounce": "Debounce (s):",
        "ui.settings_trash": "Move remote deletions to trash",
        "ui.settings_google_docs": "Export Google Docs/Sheets/Slides to Office formats",
        "ui.settings_status": "Status: {ruta}",
        "ui.settings_profile": "Profile: {perfil} ({proveedor})",
        "ui.invalid_number": "Invalid numeric value.",
        "ui.folder_dialog_title": "Select a folder",
        "ui.convert_failed": "Could not convert the copy",
        "ui.tray_show": "Show / restore",
        "ui.tray_pause": "Pause / resume sync",
        "ui.tray_switch": "Switch account",
        "ui.tray_quit": "Quit completely",
        "ui.tray_running_title": "Gonduo is still running in the background",
        "ui.tray_running_body": "Synchronization continues. Click the icon to come back.",
        "ui.tray_running_bar": "Gonduo is still running in the tray",
        # --- Context menu ------------------------------------------------
        "menu.view": "View",
        "menu.icons_xl": "Extra large icons",
        "menu.icons_l": "Large icons",
        "menu.icons_m": "Medium icons",
        "menu.icons_s": "Small icons",
        "menu.details": "Details",
        "menu.sort_by": "Sort by",
        "menu.name": "Name",
        "menu.date": "Date modified",
        "menu.type": "Type",
        "menu.size": "Size",
        "menu.asc": "Ascending",
        "menu.desc": "Descending",
        "menu.refresh": "Refresh",
        "menu.open": "Open",
        "menu.open_with": "Open with {suite}",
        "menu.open_with_ellipsis": "Open with…",
        "menu.view_online": "View online",
        "menu.keep_device": "Always keep on this device",
        "menu.free_space": "Free up space",
        "menu.new": "New",
        "menu.folder": "Folder",
        "menu.rename": "Rename",
        "menu.trash": "Trash",
        "menu.properties": "Properties",
        "menu.settings": "Settings",
        "menu.copy_to": "Copy to…",
        "menu.move_to": "Move to…",
        "menu.paste": "Paste",
        "menu.copy_local": "To a local folder…",
        "menu.move_local": "To a local folder…",
        "menu.copy_to_account": "{cuenta}",
        "ui.copy_started": "Copying to {destino}…",
        "ui.move_started": "Moving to {destino}…",
        # --- Table -------------------------------------------------------
        "tabla.name": "Name",
        "tabla.status": "Status",
        "tabla.date": "Date modified",
        "tabla.type": "Type",
        "tabla.size": "Size",
        "tipo.carpeta": "File folder",
        "tipo.archivo": "File",
        "tipo.archivo_ext": "{ext} File",
        "tipo.google_docs": "Google Docs",
        "tipo.google_sheets": "Google Sheets",
        "tipo.google_slides": "Google Slides",
        "tipo.google_archivo": "Google file",
        "estado.sincronizado": "Synced",
        "estado.fijado": "On this device",
        "estado.solo_nube": "Online-only",
        "estado.pendiente": "Pending",
        "estado.conflicto": "Conflict",
        "estado.local": "Local",
        "estado.motor_idle": "Up to date",
        "estado.motor_syncing": "Syncing…",
        "estado.motor_paused": "Paused",
        "estado.motor_error": "Error",
        # --- Selector and onboarding ------------------------------------
        "sel.titulo_ventana": "Open Gonduo",
        "sel.elige_cuenta": "Choose an account",
        "sel.ayuda": "You have several synced accounts. Choose one to open; you can switch provider on the fly from the header without losing queues.",
        "sel.agregar_cuenta": "Add account…",
        "sel.abrir": "Open",
        "onb.ventana": "Connect an account",
        "onb.titulo": "Connect a cloud account",
        "onb.ayuda": "Choose the provider to sync. Each account stays isolated with its own database, token and mirror folder.",
        "onb.google": "Google Drive\nOAuth 2.0 with credentials.json (Google Cloud)",
        "onb.onedrive": "OneDrive\nMicrosoft Graph with Azure client_id (PKCE)",
        "alias.titulo_en_uso": "Account name in use",
    },
}
