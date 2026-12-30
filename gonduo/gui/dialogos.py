"""Diálogos: conexión de cuenta, nombres y progreso de copias grandes.

Los diálogos de conexión están pensados para personas sin conocimientos
técnicos: explican con palabras llanas qué dato se pide y por qué, muestran una
guía paso a paso desplegable («¿Cómo lo consigo?») y dejan **seleccionar y
copiar** todos los textos útiles (rutas, direcciones, identificadores).
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import shutil
import threading
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import auth, rutas
from ..config import Config
from ..i18n import desuscribir, establecer_idioma, idioma_actual, suscribir, t
from ..nube import auth_onedrive as auth_ms
from .recursos import icono_google, icono_onedrive
from .tareas import en_segundo_plano

log = logging.getLogger("gonduo.gui.dialogos")

#: Portales donde se crean las credenciales (solo la primera vez).
PORTAL_AZURE = "https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade"
PORTAL_GOOGLE = "https://console.cloud.google.com/auth/clients"
#: URI de redirección loopback que usa Gonduo (Microsoft ignora el puerto).
REDIRECT_LOCAL = "http://localhost"
CLIENT_ID_EJEMPLO = "00000000-0000-0000-0000-000000000000"
#: Texto exacto que hay que pegar en el MANIFIESTO de Azure, dentro de
#: `publicClient`, sustituyendo los corchetes vacíos de `"redirectUris": []`.
#: El formulario web «Agregar URI de redireccionamiento» rechaza http://localhost
#: con «Debe ser un URI válido»; en el manifiesto se declara en
#: `publicClient.redirectUris` (las apps nativas usan esa lista).
TEXTO_PARA_AZURE = f'["{REDIRECT_LOCAL}"]'

_PATRON_CLIENT_ID = re.compile(r"^[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")

# ----------------------------------------------------------------------
# Ayuda desplegable (texto seleccionable y copiable)
# ----------------------------------------------------------------------
AYUDA_ONEDRIVE = f"""
<p><b>Pasos para conseguir tu ID (solo se hace la primera vez):</b></p>
<ol>
  <li>Pulsa <b>«Abrir el portal de Microsoft»</b> e inicia sesión.</li>
  <li>Entra en <b>«Registros de aplicaciones»</b> y pulsa <b>«Nuevo
      registro»</b>.</li>
  <li>Escribe un nombre (por ejemplo <i>Gonduo</i>). En <b>«Tipos de
      cuenta compatibles»</b> elige <b>«Cualquier inquilino de Entra ID +
      cuentas personales de Microsoft»</b> (la tercera opción) y pulsa
      <b>«Registrar»</b>. Así sirven tanto tu cuenta de Outlook/Hotmail como una
      cuenta de trabajo o de universidad.</li>
  <li>Entra en <b>«Autenticación»</b> → pestaña <b>«Configuración»</b>: marca
      <b>«Permitir flujos de clientes públicos»</b> y pulsa <b>«Guardar»</b>.</li>
  <li>Entra en <b>«Manifiesto»</b> (menú de la izquierda) y añade la dirección
      de vuelta a Gonduo:
      <ol>
        <li>Pulsa <b>Ctrl+F</b>, escribe <code>publicClient</code> y pulsa
            <b>Enter</b>. Dentro verás esta línea:
            <pre style="margin:6px 0; white-space:pre">&quot;redirectUris&quot;: []</pre></li>
        <li>Borra los corchetes <code>[]</code> con <b>Retroceso</b>.</li>
        <li>Pulsa <b>«Copiar texto para pegar en Azure»</b> (arriba): ese botón
            solo copia un texto, no cambia Azure. Pega con <b>Ctrl+V</b> donde
            borraste los corchetes. Quedará así:
            <pre style="margin:6px 0; white-space:pre">&quot;redirectUris&quot;: {TEXTO_PARA_AZURE}</pre></li>
        <li>Pulsa <b>«Guardar»</b> (arriba del todo): eso es lo que aplica el
            cambio en Azure.</li>
      </ol></li>
  <li>Entra en <b>«Información general»</b>, copia el <b>«ID de aplicación
      (cliente)»</b> y pégalo en el campo de arriba.</li>
</ol>
<p><b>Nota:</b> {REDIRECT_LOCAL} es tu propio ordenador, no una página de
internet. Solo sirve para que Microsoft te devuelva a Gonduo; no tienes que
abrirla.</p>
"""

AYUDA_GOOGLE = """
<p><b>Pasos para conseguir el archivo (solo la primera vez):</b></p>
<ol>
  <li>Pulsa <b>«Abrir la consola de Google»</b> e inicia sesión con tu cuenta
      de Google. (Los menús de Google cambian de nombre con el tiempo; entre
      paréntesis te digo cómo se llamaban antes, por si tu consola es
      antigua.)</li>
  <li><b>Proyecto:</b> arriba del todo, al lado del logo de Google Cloud, hay un
      desplegable con el nombre del proyecto activo. <b>Si ya aparece uno (por
      ejemplo <i>Mi primer proyecto</i>), sirve: no crees otro.</b> Solo si dice
      «Seleccionar un proyecto» pulsa ahí, elige <b>«Nuevo proyecto»</b>, ponle
      un nombre (por ejemplo <i>Gonduo</i>) y pulsa <b>«Crear»</b>.</li>
  <li>Abre el botón de menú <b>☰</b> (arriba a la izquierda) → <b>«APIs y
      servicios»</b> → <b>«Biblioteca»</b> (la consola nueva ya no lo llama
      «APIs y servicios habilitadas»). Escribe <b>Google Drive API</b> en el
      buscador, entra en el resultado y pulsa <b>«Habilitar»</b>.</li>
  <li>Ahora, en el menú de la <b>izquierda</b>, abre <b>«Descripción
      general»</b> y pulsa <b>«Comenzar»</b>. Esa sección se llama <b>«Google
      Auth Platform»</b> (antes «Pantalla de consentimiento OAuth») y el
      asistente tiene 4 pasos: rellénalo <b>en este orden</b>:
      <ol>
        <li><b>Información de la app</b>: escribe un nombre (por ejemplo
            <i>Gonduo</i>) y elige tu correo de Gmail en «Correo electrónico
            de asistencia al usuario». Pulsa <b>«Siguiente»</b>.</li>
        <li><b>Público</b>: elige <b>«Externo»</b> y pulsa <b>«Siguiente»</b>.</li>
        <li><b>Información de contacto</b>: escribe tu correo de Gmail y pulsa
            <b>«Siguiente»</b>.</li>
        <li><b>Finalizar</b>: pulsa <b>«Crear»</b>.</li>
      </ol>
      Si tu consola ya tiene la app creada (ves «Información de la marca»,
      «Público»…), sáltate este paso.</li>
  <li><b>Permitir tu propia cuenta (paso que no se puede saltar):</b> en ese
      mismo menú de la izquierda entra en <b>«Público»</b>, busca
      <b>«Usuarios de prueba»</b> y pulsa <b>«Add users»</b> (o «Añadir
      usuarios»), escribe tu correo de Gmail y pulsa <b>«Guardar»</b>. Así el
      estado de publicación se queda en «Prueba», que es justo lo que quieres:
      sin esto Google dirá que la app no está verificada y no te dejará
      entrar.</li>
  <li>Ahora la credencial: en el menú de la <b>izquierda</b> entra en
      <b>«Clientes»</b> y pulsa <b>«+ Crear cliente»</b> (en consolas antiguas:
      «Credenciales» → «+ Crear credenciales» → «ID de cliente de OAuth»). En la
      pantalla que se abre, <b>«Crear ID de cliente de OAuth»</b>, desplega
      <b>«Tipo de aplicación»</b> y elige <b>«App de escritorio»</b> — no
      «Aplicación web». Escribe un nombre cualquiera (por ejemplo
      <i>Gonduo</i>) y pulsa <b>«Crear»</b>.</li>
  <li>Sale un cuadro, <b>«Se ha creado el cliente de OAuth»</b>, con tu ID y tu
      secreto: pulsa <b>«Descargar JSON»</b> <b>en ese mismo momento</b>, porque
      Google solo enseña el secreto una vez (si cierras el cuadro sin
      descargarlo, tendrás que borrar ese cliente y crear otro). Se guarda un
      archivo llamado <code>client_secret_loquesea.json</code> en tu carpeta de
      descargas; no hace falta abrirlo ni entenderlo.</li>
  <li>Vuelve a Gonduo, pulsa <b>«Seleccionar credentials.json…»</b> y elige
      ese archivo descargado. Después escribe un <b>nombre para la cuenta</b>
      (por ejemplo <i>ana-personal</i>) y pulsa <b>«Continuar con
      Google»</b>: se abrirá el navegador para que des el permiso final.</li>
</ol>
<p><b>¿Qué es ese archivo?</b> Identifica a Gonduo ante Google; no contiene
tu contraseña ni tus archivos. Se guarda solo en tu equipo, en la carpeta
privada de Gonduo.</p>
"""

AYUDA_ONEDRIVE_EN = f"""
<p><b>Steps to get your ID (only done the first time):</b></p>
<ol>
  <li>Click <b>«Open the Microsoft portal»</b> and sign in.</li>
  <li>Go to <b>«App registrations»</b> and click <b>«New
      registration»</b>.</li>
  <li>Type a name (e.g. <i>Gonduo</i>). Under <b>«Supported account
      types»</b> choose <b>«Any Microsoft Entra ID tenant + personal Microsoft
      accounts»</b> (the third option) and click <b>«Register»</b>. That way both
      your Outlook/Hotmail account and a work or school account will work.</li>
  <li>Go to <b>«Authentication»</b> → <b>«Platform configurations»</b>: enable
      <b>«Allow public client flows»</b> and click <b>«Save»</b>.</li>
  <li>Go to <b>«Manifest»</b> (left menu) and add the redirect back to Gonduo:
      <ol>
        <li>Press <b>Ctrl+F</b>, type <code>publicClient</code> and press
            <b>Enter</b>. Inside you will see this line:
            <pre style="margin:6px 0; white-space:pre">&quot;redirectUris&quot;: []</pre></li>
        <li>Delete the <code>[]</code> brackets with <b>Backspace</b>.</li>
        <li>Click <b>«Copy text to paste in Azure»</b> (above): that button only
            copies a text, it does not change Azure. Paste with <b>Ctrl+V</b> where
            you deleted the brackets. It will look like this:
            <pre style="margin:6px 0; white-space:pre">&quot;redirectUris&quot;: {TEXTO_PARA_AZURE}</pre></li>
        <li>Click <b>«Save»</b> (at the very top): that is what applies the change
            in Azure.</li>
      </ol></li>
  <li>Go to <b>«Overview»</b>, copy the <b>«Application (client) ID»</b> and paste
      it in the field above.</li>
</ol>
<p><b>Note:</b> {REDIRECT_LOCAL} is your own computer, not a web page. It only
serves so that, after signing in, Microsoft sends you back to Gonduo. You do
not have to open it.</p>
"""

AYUDA_GOOGLE_EN = """
<p><b>Steps to get the file (only done the first time):</b></p>
<ol>
  <li>Click <b>«Open the Google console»</b> and sign in with your Google
      account. (Google renames its menus over time; older names are given in
      brackets in case your console is an older one.)</li>
  <li><b>Project:</b> at the very top, next to the Google Cloud logo, there is a
      dropdown with the active project. <b>If one is already selected (e.g.
      <i>My First Project</i>), use it: do not create another one.</b> Only if
      it says «Select a project», click it and pick <b>«New project»</b>, type
      a name (e.g. <i>Gonduo</i>) and click <b>«Create»</b>.</li>
  <li>Open the <b>☰</b> menu button (top left) → <b>«APIs &amp; services»</b>
      → <b>«Library»</b> (the new console no longer calls it «Enabled APIs &amp;
      services»). Type <b>Google Drive API</b> in the search box, open the
      result and click <b>«Enable»</b>.</li>
  <li>Now, in the <b>left</b> menu open <b>«Overview»</b> and click <b>«Get
      started»</b>. That section is <b>«Google Auth Platform»</b> (formerly
      «OAuth consent screen») and the wizard has 4 steps: fill it <b>in this
      order</b>:
      <ol>
        <li><b>App information</b>: type a name (e.g. <i>Gonduo</i>) and
            choose your Gmail address in «User support email». Click
            <b>«Next»</b>.</li>
        <li><b>Audience</b>: choose <b>«External»</b> and click
            <b>«Next»</b>.</li>
        <li><b>Contact information</b>: type your Gmail address and click
            <b>«Next»</b>.</li>
        <li><b>Finish</b>: click <b>«Create»</b>.</li>
      </ol>
      If your console already has the app created (you can see «Branding»,
      «Audience»…), skip this step.</li>
  <li><b>Allow your own account (this step cannot be skipped):</b> in that same
      left menu open <b>«Audience»</b>, find <b>«Test users»</b> and click
      <b>«Add users»</b>, type your Gmail address and click <b>«Save»</b>. That
      keeps the publishing status on «Testing», which is exactly what you want:
      without this Google will say the app is not verified and will not let you
      in.</li>
  <li>Now the credential: in the <b>left</b> menu open <b>«Clients»</b> and
      click <b>«+ Create client»</b> (older consoles: «Credentials» → «+ Create
      credentials» → «OAuth client ID»). On the page that opens, <b>«Create
      OAuth client ID»</b>, open <b>«Application type»</b> and choose
      <b>«Desktop app»</b> — not «Web application». Type any name (e.g.
      <i>Gonduo</i>) and click <b>«Create»</b>.</li>
  <li>A box appears, <b>«OAuth client created»</b>, with your ID and secret:
      click <b>«Download JSON»</b> <b>right then</b>, because Google only shows
      the secret once (if you close the box without downloading it, you will
      have to delete that client and create another one). It saves a file called
      <code>client_secret_something.json</code> in your Downloads folder; you do
      not need to open or understand it.</li>
  <li>Back in Gonduo, click <b>«Select credentials.json…»</b> and choose that
      downloaded file. Then type a <b>name for the account</b> (e.g.
      <i>ana-personal</i>) and click <b>«Continue with Google»</b>: the
      browser will open for your final permission.</li>
</ol>
<p><b>What is that file?</b> It identifies Gonduo to Google; it does not
contain your password or your files. It is stored only on your computer, in
Gonduo's private folder.</p>
"""


# ----------------------------------------------------------------------
# Layout centrado y selector de idioma (compartidos por los diálogos)
# ----------------------------------------------------------------------
def _fijar_vertical(widget: QWidget) -> None:
    """Impide que el widget absorba el alto sobrante del diálogo."""
    politica = widget.sizePolicy()
    politica.setVerticalPolicy(QSizePolicy.Policy.Fixed)
    widget.setSizePolicy(politica)


#: Borde (1px) + relleno (6px arriba/abajo, 10px a los lados) del QSS.
_EXTRA_VERTICAL_PANEL = 16
_EXTRA_HORIZONTAL_PANEL = 22


class PanelAyuda(QTextBrowser):
    """Recuadro de instrucciones cuya altura sigue al contenido real.

    El texto se ajusta a lo ancho disponible y el alto crece hasta mostrarlo
    completo (sin barra de desplazamiento interna; si hace falta desplazarse
    lo hace el área desplazable general del diálogo). Solo si el contenido
    supera ``maximo`` (relativo a la pantalla) se limita y aparece la barra
    interna.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._maximo: int | None = None
        self._ultimo_ancho = -1
        self.setOpenExternalLinks(True)
        self.setFrameShape(QTextBrowser.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )

    # -- API ------------------------------------------------------------
    def establecer_html(self, html: str) -> None:
        """Cambia el contenido (p. ej. al cambiar de idioma) y reajusta."""
        self.setHtml(html)
        self.reajustar()

    def reajustar(self, maximo: int | None = None) -> int:
        """Fija el alto al del texto y devuelve la altura aplicada."""
        if maximo is not None:
            self._maximo = maximo
        ancho = self.viewport().width()
        if ancho <= 0:
            ancho = self.width() - _EXTRA_HORIZONTAL_PANEL
        if ancho <= 0:
            padre = self.parentWidget()
            ancho = (padre.width() - 56) if padre is not None else 600
        ancho = max(240, ancho)
        documento = self.document()
        documento.setTextWidth(ancho)
        alto = int(documento.size().height()) + _EXTRA_VERTICAL_PANEL
        limite = self._maximo
        if limite is not None and alto > limite:
            alto = limite
            self.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAsNeeded
            )
        else:
            self.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
        alto = max(40, alto)
        self.setFixedHeight(alto)
        return alto

    def ancho_maximo_util(self) -> int:  # pragma: no cover - diagnóstico
        return self.viewport().width()

    # -- Qt -------------------------------------------------------------
    def resizeEvent(self, evento):  # noqa: N802 - API de Qt
        super().resizeEvent(evento)
        # Reajustar solo cuando cambia el ancho: cambiar el alto no lo altera.
        ancho = self.width()
        if ancho != self._ultimo_ancho:
            self._ultimo_ancho = ancho
            self.reajustar()

    def showEvent(self, evento):  # noqa: N802 - API de Qt
        super().showEvent(evento)
        self.reajustar()


def alto_maximo_ayuda(widget: QWidget) -> int:
    """Alto máximo del panel de ayuda (relativo a la pantalla disponible).

    Se deja crecer casi hasta el alto de la pantalla: si el texto es más
    largo, el área desplazable general del diálogo es la que se desplaza.
    """
    pantalla = widget.screen()
    if pantalla is None:
        return 680
    disponible = pantalla.availableGeometry().height()
    return max(320, int(disponible * 0.85))


def configurar_panel_ayuda(panel: QTextBrowser) -> None:
    """Compatibilidad: aplica el comportamiento adaptativo a un panel dado."""
    if isinstance(panel, PanelAyuda):
        return
    panel.setOpenExternalLinks(True)
    panel.setFrameShape(QTextBrowser.Shape.NoFrame)
    panel.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    panel.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    panel.setMinimumHeight(0)
    panel.setMaximumHeight(16777215)
    panel.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
    )


def ajustar_altura_ayuda(
    panel: QTextBrowser, *, maximo: int | None = None
) -> int:
    """Ajusta el alto de un panel de ayuda al del contenido real."""
    if isinstance(panel, PanelAyuda):
        return panel.reajustar(maximo)
    documento = panel.document()
    ancho = panel.viewport().width()
    if ancho <= 0:
        ancho = panel.width() - _EXTRA_HORIZONTAL_PANEL
    if ancho <= 0:
        padre = panel.parentWidget()
        ancho = (padre.width() - 56) if padre is not None else 600
    ancho = max(240, ancho)
    documento.setTextWidth(ancho)
    alto = int(documento.size().height()) + _EXTRA_VERTICAL_PANEL
    if maximo is not None and alto > maximo:
        alto = maximo
        panel.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    else:
        panel.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    panel.setFixedHeight(max(40, alto))
    return int(alto)


def _scroll_centrado():
    """Devuelve ``(QScrollArea, QVBoxLayout)`` con contenido centrado de ancho
    máximo, para que en pantalla completa el formulario no se estire ni se
    pegue a la esquina superior izquierda."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    contenedor = QWidget()
    contenedor.setObjectName("ContenidoDialogo")
    caja = QVBoxLayout(contenedor)
    caja.setContentsMargins(28, 24, 28, 8)
    caja.setSpacing(12)
    scroll.setWidget(contenedor)
    return scroll, caja


def configurar_combo_legible(combo: QComboBox, *, alto_fila: int = 32) -> None:
    """Configura un ``QComboBox`` para que su desplegable no quede recortado.

    Usa una ``QListView`` propia con tamaño uniforme y un delegado que fija la
    altura de cada fila; además reserva alto suficiente en la vista para que
    todas las opciones se vean sin recortes ni filas aplastadas.
    """
    from PySide6.QtWidgets import QListView, QStyledItemDelegate

    class _DelegadoAlto(QStyledItemDelegate):
        def sizeHint(self, option, index):  # noqa: N802 - API de Qt
            base = super().sizeHint(option, index)
            return QSize(base.width() + 36, max(base.height(), alto_fila))

    vista = QListView(combo)
    vista.setObjectName("ListaCombo")
    vista.setUniformItemSizes(True)
    vista.setMouseTracking(True)
    vista.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    combo.setView(vista)
    combo.setItemDelegate(_DelegadoAlto(combo))
    combo.setMaxVisibleItems(max(combo.count(), 1))
    combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    ancho = max(
        (
            combo.fontMetrics().horizontalAdvance(combo.itemText(i))
            for i in range(combo.count())
        ),
        default=96,
    )
    # ``setMinimumContentsLength`` se mide en caracteres aproximados.
    combo.setMinimumContentsLength(max(10, ancho // 8 + 4))
    # El contenedor del popup añade su marco y la vista su relleno: se reserva
    # el alto real de todas las filas para que nunca se corte la última opción.
    alto_real = max(alto_fila, vista.sizeHintForRow(0) if combo.count() else alto_fila)
    vista.setMinimumHeight(combo.count() * alto_real + 16)


def _etiqueta_idioma(codigo: str) -> str:
    """Texto visible de un idioma: ``ES — Español`` / ``EN — English``."""
    nombre = {"es": "Español", "en": "English"}.get(codigo, codigo)
    return f"{codigo.upper()} — {nombre}"


def selector_idioma(callback) -> QComboBox:
    """Combo ES/EN con etiquetas legibles para cambiar el idioma en caliente."""
    combo = QComboBox()
    combo.setObjectName("SelectorIdioma")
    for codigo in ("es", "en"):
        combo.addItem(_etiqueta_idioma(codigo), codigo)
    combo.setCurrentIndex(0 if idioma_actual() == "es" else 1)
    combo.setToolTip("Idioma / Language")
    configurar_combo_legible(combo)
    combo.currentIndexChanged.connect(lambda _i: callback(combo.currentData()))
    return combo


def sincronizar_selector_idioma(combo: QComboBox) -> None:
    """Actualiza la opción activa del combo sin volver a disparar el cambio."""
    indice = 0 if idioma_actual() == "es" else 1
    if combo.currentIndex() == indice:
        return
    combo.blockSignals(True)
    combo.setCurrentIndex(indice)
    combo.blockSignals(False)


#: Nombre anterior del helper (se conserva por compatibilidad).
_selector_idioma = selector_idioma


def _seleccionable(*widgets: QWidget) -> None:
    """Permite seleccionar y copiar el texto de etiquetas (Ctrl+C)."""
    for widget in widgets:
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)


def normalizar_client_id(valor: str) -> str:
    """Limpia espacios/comillas que se cuelan al pegar un ID."""
    return valor.strip().strip("<>").strip()


def parece_client_id(valor: str) -> bool:
    """¿Tiene forma de GUID de Microsoft (36 caracteres con guiones)?"""
    return bool(_PATRON_CLIENT_ID.match(normalizar_client_id(valor)))


# ----------------------------------------------------------------------
# Alias de la cuenta y carpeta espejo compartidos por ambos diálogos
# ----------------------------------------------------------------------
_ETIQUETAS_GENERICAS = ("Microsoft account", "Google account", "Nueva cuenta")


def _alias_inicial(config: Config) -> str:
    """Sugerencia inicial para el nombre de la cuenta."""
    etiqueta = getattr(config, "etiqueta", None) or ""
    if etiqueta and etiqueta not in _ETIQUETAS_GENERICAS:
        return etiqueta
    return ""


def _carpeta_espejo(gestor, proveedor: str, alias: str) -> Path:
    """Carpeta espejo que tendrá la cuenta con ese alias."""
    if gestor is not None:
        return gestor.carpeta_espejo(proveedor, alias)
    carpeta = {"google": "GoogleDrive", "onedrive": "OneDrive"}.get(
        proveedor, proveedor
    )
    return rutas.home_del_usuario() / "Gonduo" / carpeta / rutas.slugificar(alias)


def _reubicar_config(config: Config, gestor, proveedor: str, alias: str) -> None:
    """Apunta credenciales/token/carpeta del perfil al alias escrito."""
    if not alias:
        return
    perfil_id = gestor.id_para_alias(proveedor, alias)
    base = gestor.ruta_perfil(perfil_id)
    config.proveedor = proveedor
    config.perfil_id = perfil_id
    config.etiqueta = alias
    config.config_dir = base / "config"
    config.cache_dir = base / "cache"
    config.credentials_file = config.config_dir / "credentials.json"
    config.token_file = config.config_dir / "token.json"
    config.db_file = base / "estado.db"
    config.log_file = config.cache_dir / "sync.log"
    config.sync_folder = gestor.carpeta_espejo(proveedor, alias)
    config.__post_init__()


# ----------------------------------------------------------------------
# Conexión con Google
# ----------------------------------------------------------------------
class DialogoCuenta(QDialog):
    """Pide autorización OAuth mostrando la URL y el estado del proceso."""

    credenciales_listas = Signal(object)
    #: Emitida desde el hilo de trabajo cuando ya existe la URL de autorización.
    url_lista = Signal(str)

    def __init__(
        self,
        config: Config,
        parent: QWidget | None = None,
        *,
        gestor=None,
        proveedor: str = "google",
    ) -> None:
        super().__init__(parent)
        self.config = config
        self._creds = None
        self._cancelado = threading.Event()
        self._gestor = gestor
        self._proveedor = proveedor
        self._es_estado_inicial = True

        self.setWindowTitle(t("google.ventana"))
        self.setMinimumWidth(560)
        self.setMaximumWidth(760)
        self.setModal(True)
        self.resize(660, 560)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        scroll, caja = _scroll_centrado()
        raiz.addWidget(scroll, 1)

        cabecera = QHBoxLayout()
        icono = QLabel()
        icono.setPixmap(icono_google(96).pixmap(QSize(44, 44)))
        cabecera.addWidget(icono, 0, Qt.AlignmentFlag.AlignTop)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        self.lbl_titulo = QLabel(t("google.titulo"))
        self.lbl_titulo.setObjectName("Titulo")
        textos.addWidget(self.lbl_titulo)
        self.lbl_descripcion = QLabel(t("google.descripcion"))
        self.lbl_descripcion.setObjectName("Subtitulo")
        self.lbl_descripcion.setWordWrap(True)
        textos.addWidget(self.lbl_descripcion)
        cabecera.addLayout(textos, 1)
        self.cmb_idioma = _selector_idioma(self._cambiar_idioma)
        cabecera.addWidget(self.cmb_idioma, 0, Qt.AlignmentFlag.AlignTop)
        caja.addLayout(cabecera)

        self.aviso_cliente = QLabel(t("google.aviso_cliente"))
        self.aviso_cliente.setObjectName("Aviso")
        self.aviso_cliente.setWordWrap(True)
        self.aviso_cliente.setStyleSheet("")
        _fijar_vertical(self.aviso_cliente)
        caja.addWidget(self.aviso_cliente)

        fila_ruta = QHBoxLayout()
        self.txt_ruta_cliente = QLineEdit(str(self.config.credentials_file))
        self.txt_ruta_cliente.setReadOnly(True)
        self.txt_ruta_cliente.setToolTip(t("google.ruta_tooltip"))
        fila_ruta.addWidget(self.txt_ruta_cliente, 1)
        self.btn_copiar_ruta = QPushButton(t("google.copiar_ruta"))
        self.btn_copiar_ruta.setToolTip(t("google.copiar_ruta_tooltip"))
        self.btn_copiar_ruta.clicked.connect(
            lambda: self._copiar(str(self.config.credentials_file), "ruta")
        )
        fila_ruta.addWidget(self.btn_copiar_ruta)
        caja.addLayout(fila_ruta)

        fila_cliente = QHBoxLayout()
        self.boton_cliente = QPushButton(t("google.boton_cliente"))
        self.boton_cliente.clicked.connect(self._elegir_credenciales)
        fila_cliente.addWidget(self.boton_cliente)
        self.btn_ayuda_google = QPushButton(t("google.boton_ayuda"))
        self.btn_ayuda_google.setCheckable(True)
        self.btn_ayuda_google.toggled.connect(self._alternar_ayuda)
        fila_cliente.addWidget(self.btn_ayuda_google)
        self.btn_portal_google = QPushButton(t("google.boton_portal"))
        self.btn_portal_google.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(PORTAL_GOOGLE))
        )
        fila_cliente.addWidget(self.btn_portal_google)
        fila_cliente.addStretch(1)
        caja.addLayout(fila_cliente)

        self.panel_ayuda = PanelAyuda()
        self.panel_ayuda.establecer_html(AYUDA_GOOGLE)
        self.panel_ayuda.setVisible(False)
        caja.addWidget(self.panel_ayuda)

        self.grupo_siguientes = QWidget(self)
        caja_sig = QVBoxLayout(self.grupo_siguientes)
        caja_sig.setContentsMargins(0, 0, 0, 0)
        caja_sig.setSpacing(4)
        self.lbl_siguientes = QLabel(t("google.siguientes_pasos"))
        self.lbl_siguientes.setWordWrap(True)
        caja_sig.addWidget(self.lbl_siguientes)
        form_alias = QFormLayout()
        form_alias.setSpacing(6)
        self.txt_alias = QLineEdit(_alias_inicial(config))
        self.txt_alias.setPlaceholderText(t("alias.placeholder"))
        self.txt_alias.setClearButtonEnabled(True)
        self.txt_alias.textChanged.connect(self._actualizar_destino)
        self.lbl_alias_label = QLabel(t("alias.label"))
        form_alias.addRow(self.lbl_alias_label, self.txt_alias)
        self.lbl_espejo = QLabel(t("alias.espejo_vacio"))
        self.lbl_espejo.setObjectName("Subtitulo")
        self.lbl_espejo.setWordWrap(True)
        self.lbl_espejo_label = QLabel(t("alias.espejo_label"))
        form_alias.addRow(self.lbl_espejo_label, self.lbl_espejo)
        caja_sig.addLayout(form_alias)
        self.grupo_siguientes.setVisible(False)
        caja.addWidget(self.grupo_siguientes)

        caja.addStretch(1)

        # --- Pie anclado abajo (estado + acciones) ---
        pie = QWidget()
        pie.setObjectName("PieDialogo")
        raiz.addWidget(pie)
        caja_pie = QVBoxLayout(pie)
        caja_pie.setContentsMargins(28, 10, 28, 16)
        caja_pie.setSpacing(8)

        self.lbl_estado = QLabel(t("google.estado_sin_conectar"))
        self.lbl_estado.setObjectName("Subtitulo")
        self.lbl_estado.setWordWrap(True)
        caja_pie.addWidget(self.lbl_estado)

        self.lbl_url = QLineEdit()
        self.lbl_url.setReadOnly(True)
        self.lbl_url.setPlaceholderText(t("comun.url_placeholder"))
        self.lbl_url.hide()
        caja_pie.addWidget(self.lbl_url)

        botonera = QHBoxLayout()
        self.btn_abrir = QPushButton(t("comun.abrir_navegador_nuevo"))
        self.btn_abrir.clicked.connect(self._abrir_url)
        self.btn_abrir.hide()
        botonera.addWidget(self.btn_abrir)
        botonera.addStretch(1)

        self.btn_cancelar = QPushButton(t("comun.cancelar"))
        self.btn_cancelar.clicked.connect(self._cancelar)
        botonera.addWidget(self.btn_cancelar)

        self.btn_conectar = QPushButton(t("google.boton_conectar"))
        self.btn_conectar.setObjectName("Primario")
        self.btn_conectar.setDefault(True)
        self.btn_conectar.clicked.connect(self._conectar)
        botonera.addWidget(self.btn_conectar)
        caja_pie.addLayout(botonera)

        _seleccionable(self.lbl_descripcion, self.aviso_cliente, self.lbl_estado)
        self.url_lista.connect(self._al_obtener_url)
        self._actualizar_cliente_oauth()
        self._actualizar_destino()

        self._obs = self._retraducir
        suscribir(self._obs)
        self.destroyed.connect(lambda *_args: desuscribir(self._obs))

    def _cambiar_idioma(self, codigo: str) -> None:
        establecer_idioma(codigo)

    def _retraducir(self) -> None:
        sincronizar_selector_idioma(self.cmb_idioma)
        self.setWindowTitle(t("google.ventana"))
        self.lbl_titulo.setText(t("google.titulo"))
        self.lbl_descripcion.setText(t("google.descripcion"))
        self.aviso_cliente.setText(t("google.aviso_cliente"))
        self.txt_ruta_cliente.setToolTip(t("google.ruta_tooltip"))
        self.btn_copiar_ruta.setText(t("google.copiar_ruta"))
        self.btn_copiar_ruta.setToolTip(t("google.copiar_ruta_tooltip"))
        self.boton_cliente.setText(t("google.boton_cliente"))
        self.btn_ayuda_google.setText(t("google.boton_ayuda"))
        self.btn_portal_google.setText(t("google.boton_portal"))
        self.lbl_siguientes.setText(t("google.siguientes_pasos"))
        self.txt_alias.setPlaceholderText(t("alias.placeholder"))
        self.lbl_alias_label.setText(t("alias.label"))
        self.lbl_espejo_label.setText(t("alias.espejo_label"))
        self.btn_abrir.setText(t("comun.abrir_navegador_nuevo"))
        self.btn_cancelar.setText(t("comun.cancelar"))
        self.btn_conectar.setText(t("google.boton_conectar"))
        self.lbl_url.setPlaceholderText(t("comun.url_placeholder"))
        self.panel_ayuda.establecer_html(
            AYUDA_GOOGLE if idioma_actual() == "es" else AYUDA_GOOGLE_EN
        )
        if self._es_estado_inicial:
            self.lbl_estado.setText(t("google.estado_sin_conectar"))
        self._actualizar_destino()

    # -- helpers --------------------------------------------------------
    def _alternar_ayuda(self, activo: bool) -> None:
        self.panel_ayuda.setVisible(activo)
        boton = getattr(self, "btn_copiar_manifiesto", None)
        if boton is not None:
            boton.setVisible(activo)
        if activo:
            self._ajustar_ayuda()
            # La geometría del contenedor se resuelve en el siguiente ciclo.
            QTimer.singleShot(0, self._ajustar_ayuda)

    def _ajustar_ayuda(self) -> None:
        """Adecua el alto del panel de ayuda al texto (sin scroll interno)."""
        if self.panel_ayuda.isHidden():
            return
        self.panel_ayuda.reajustar(alto_maximo_ayuda(self))

    def resizeEvent(self, evento):  # noqa: N802 - API de Qt
        super().resizeEvent(evento)
        self._ajustar_ayuda()

    def _copiar(self, texto: str, que: str, mensaje: str | None = None) -> None:
        portapapeles = QGuiApplication.clipboard()
        if portapapeles is not None:
            portapapeles.setText(texto)
        self._es_estado_inicial = False
        self.lbl_estado.setText(mensaje or t("comun.copiado_portapapeles", que=que))

    def alias(self) -> str:
        """Nombre legible de la cuenta (da nombre a la carpeta espejo)."""
        return self.txt_alias.text().strip()

    def _actualizar_destino(self) -> None:
        """Vista previa de la carpeta espejo y estado del botón Continuar.

        No reubica la configuración ni reevalúa el archivo elegido: escribir
        el alias tecla a tecla no debe ocultar los «siguientes pasos» ni
        volver a pedir el JSON. La reubicación se hace una sola vez, al
        pulsar «Continuar con Google».
        """
        alias = self.alias()
        if not alias:
            self.lbl_espejo.setText(t("alias.espejo_vacio"))
            self._actualizar_boton(ocupado=False)
            return
        carpeta = _carpeta_espejo(self._gestor, self._proveedor, alias)
        motivo = (
            self._gestor.alias_en_uso(self._proveedor, alias)
            if self._gestor is not None
            else None
        )
        if motivo:
            self.lbl_espejo.setText(t("alias.no_disponible", motivo=motivo))
        else:
            self.lbl_espejo.setText(str(carpeta))
        self._actualizar_boton(ocupado=bool(motivo))

    def _actualizar_boton(self, *, ocupado: bool) -> None:
        """Habilita «Continuar con Google» solo con JSON y alias válidos."""
        listo = (
            bool(self.alias())
            and not ocupado
            and auth.hay_cliente_oauth(self.config)
        )
        self.btn_conectar.setEnabled(listo)

    def _actualizar_cliente_oauth(self) -> None:
        """Muestra el paso del alias o el de elegir el archivo, según haya JSON."""
        if auth.hay_cliente_oauth(self.config):
            self.aviso_cliente.hide()
            self.txt_ruta_cliente.hide()
            self.btn_copiar_ruta.hide()
            # Con credenciales el siguiente paso es el nombre de la cuenta.
            self.grupo_siguientes.setVisible(True)
            if self.btn_ayuda_google.isChecked():
                self.btn_ayuda_google.setChecked(False)
            self._actualizar_destino()
        else:
            self.aviso_cliente.show()
            self.txt_ruta_cliente.show()
            self.btn_copiar_ruta.show()
            self.btn_conectar.setEnabled(False)
            self.grupo_siguientes.setVisible(False)

    def _limpiar_intento_previo(self, alias: str) -> bool:
        """Borra un perfil huérfano (sin token) que bloquea el alias.

        Devuelve ``True`` si había un intento anterior incompleto y se limpió;
        ``False`` si no había nada que limpiar o la cuenta ya es válida.
        """
        if self._gestor is None:
            return False
        perfil = self._gestor.perfil_por_alias(self._proveedor, alias)
        if perfil is None:
            return False
        if self._gestor.token_presente(perfil):
            return False  # cuenta válida: no tocar
        self._gestor.eliminar(perfil.id, borrar_datos=True)
        log.info("Se limpió el intento anterior de %s (%s)", alias, perfil.id)
        return True

    def _preparar_perfil(self, alias: str) -> bool:
        """Instala credenciales y token en el perfil definitivo del alias.

        Se llama **después** de que OAuth haya terminado con éxito (el token
        ya está en el directorio provisional). Copia ambos archivos a
        ``<perfiles>/<proveedor>-<alias>/config/`` y deja ``self.config``
        apuntando a esa ruta. Si algo falla devuelve ``False`` y borra el
        directorio recién creado (rollback).
        """
        origen_creds = Path(self.config.credentials_file)
        origen_token = Path(self.config.token_file)
        _reubicar_config(self.config, self._gestor, self._proveedor, alias)
        destino_creds = Path(self.config.credentials_file)
        destino_token = Path(self.config.token_file)
        if origen_creds.resolve() == destino_creds.resolve():
            return True
        if not origen_creds.exists():
            if destino_creds.exists():
                return True
            self._es_estado_inicial = False
            self.lbl_estado.setText(t("google.falta_archivo"))
            return False
        try:
            destino_creds.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origen_creds, destino_creds)
            destino_creds.chmod(0o600)
            if origen_token.exists():
                shutil.copyfile(origen_token, destino_token)
                destino_token.chmod(0o600)
        except OSError as exc:
            # Rollback: no dejar un perfil a medias.
            shutil.rmtree(destino_creds.parent.parent, ignore_errors=True)
            QMessageBox.warning(
                self,
                t("comun.no_guardar_archivo"),
                f"{exc}\n\nArchivo: {origen_creds}",
            )
            return False
        return True

    def _elegir_credenciales(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(
            self,
            t("google.elegir_archivo"),
            str(Path.home()),
            t("google.filtro_json"),
        )
        if not ruta:
            return
        origen = Path(ruta)
        destino = Path(self.config.credentials_file)
        if origen.resolve() == destino.resolve():
            self._actualizar_cliente_oauth()
            return
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origen, destino)
            destino.chmod(0o600)
        except OSError as exc:
            QMessageBox.warning(
                self, t("comun.no_guardar_archivo"), f"{exc}\n\nArchivo: {origen}"
            )
            return
        self._es_estado_inicial = False
        self.lbl_estado.setText(t("google.archivo_guardado"))
        self._actualizar_cliente_oauth()
        self.txt_alias.setFocus()

    def _abrir_url(self) -> None:
        url = self.lbl_url.text().strip()
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _al_obtener_url(self, url: str) -> None:
        """Recibe la URL ya en el hilo de la interfaz y abre el navegador."""
        self.lbl_url.setText(url)
        self.btn_abrir.setEnabled(True)
        if not QDesktopServices.openUrl(QUrl(url)):
            self._es_estado_inicial = False
            self.lbl_estado.setText(t("comun.no_abrio_navegador"))

    def _conectar(self) -> None:
        alias = self.alias()
        if not alias:
            self._es_estado_inicial = False
            self.lbl_estado.setText(t("alias.falta", ejemplo="ana-personal"))
            self.txt_alias.setFocus()
            return
        if self._gestor is not None:
            motivo = self._gestor.alias_en_uso(self._proveedor, alias)
            if motivo:
                # Si lo que bloquea es un intento anterior sin token, se limpia.
                if self._limpiar_intento_previo(alias):
                    self._es_estado_inicial = False
                    self.lbl_estado.setText(t("google.intento_previo_limpiado"))
                    self._actualizar_destino()
                else:
                    self._es_estado_inicial = False
                    self.lbl_estado.setText(t("alias.ocupado", motivo=motivo))
                    self.txt_alias.setFocus()
                    return
        if not auth.hay_cliente_oauth(self.config):
            # Sin JSON no hay nada que autorizar: se vuelve al paso del archivo.
            self._actualizar_cliente_oauth()
            return
        self._cancelado.clear()
        self.btn_conectar.setEnabled(False)
        self._es_estado_inicial = False
        self.lbl_estado.setText(t("comun.abriendo_navegador"))
        self.lbl_url.clear()
        self.lbl_url.show()
        self.btn_abrir.show()
        self.btn_abrir.setEnabled(False)

        def al_obtener_url(url: str) -> None:
            # Esta llamada llega desde el hilo de trabajo: se reemite por señal.
            self.url_lista.emit(url)

        def trabajo():
            return auth.autenticar_interactivo(
                self.config,
                al_obtener_url=al_obtener_url,
                cancelado=self._cancelado,
                abrir_navegador=False,
            )

        def exito(creds) -> None:
            # OAuth terminó: ahora sí se instala en el perfil definitivo.
            if self._gestor is not None:
                self._limpiar_intento_previo(alias)
                motivo = self._gestor.alias_en_uso(self._proveedor, alias)
                if motivo:
                    self._es_estado_inicial = False
                    self.lbl_estado.setText(t("alias.ocupado", motivo=motivo))
                    self.btn_conectar.setEnabled(True)
                    return
                if not self._preparar_perfil(alias):
                    self.btn_conectar.setEnabled(True)
                    return
            self._creds = creds
            self.lbl_estado.setText(t("comun.autorizacion_completada"))
            self.accept()

        def fallo(mensaje: str) -> None:
            log.warning("OAuth de Google no completado: %s", mensaje)
            self.lbl_estado.setText(t("comun.no_autorizado", mensaje=mensaje))
            self.btn_conectar.setEnabled(True)
            self.btn_abrir.setEnabled(bool(self.lbl_url.text()))
            if "cancelada" in mensaje.lower() or "cancel" in mensaje.lower():
                return
            QMessageBox.warning(
                self,
                t("comun.no_pudo_autorizar"),
                f"{mensaje}\n\n{t('google.oauth_hint')}",
            )

        en_segundo_plano(trabajo, exito, fallo)

    def _cancelar(self) -> None:
        self._cancelado.set()
        self.reject()

    def reject(self) -> None:  # noqa: N802 - API de Qt
        """Al cerrar con la X o cancelar, aborta el OAuth en curso."""
        self._cancelado.set()
        super().reject()

    # -- resultado ------------------------------------------------------
    def credenciales(self):
        return self._creds


# ----------------------------------------------------------------------
# Conexión con Microsoft / OneDrive
# ----------------------------------------------------------------------
class DialogoCuentaMS(QDialog):
    """Pide el «ID de aplicación (cliente)» de Microsoft y autoriza OneDrive.

    No es el correo ni la contraseña de Outlook: es un identificador que
    Microsoft entrega una sola vez al registrar la aplicación. El diálogo lo
    explica y ofrece una guía paso a paso.
    """

    url_lista = Signal(str)

    def __init__(
        self,
        config: Config,
        parent: QWidget | None = None,
        *,
        gestor=None,
        proveedor: str = "onedrive",
    ) -> None:
        super().__init__(parent)
        self.config = config
        self._token: dict | None = None
        self._cancelado = threading.Event()
        self._gestor = gestor
        self._proveedor = proveedor
        self._es_estado_inicial = True

        self.setWindowTitle(t("onedrive.ventana"))
        self.setMinimumWidth(560)
        self.setMaximumWidth(760)
        self.setModal(True)
        self.resize(660, 560)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        scroll, caja = _scroll_centrado()
        raiz.addWidget(scroll, 1)

        cabecera = QHBoxLayout()
        icono = QLabel()
        icono.setPixmap(icono_onedrive(96).pixmap(QSize(44, 44)))
        cabecera.addWidget(icono, 0, Qt.AlignmentFlag.AlignTop)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        self.lbl_titulo = QLabel(t("onedrive.titulo"))
        self.lbl_titulo.setObjectName("Titulo")
        textos.addWidget(self.lbl_titulo)
        self.lbl_descripcion = QLabel(t("onedrive.descripcion"))
        self.lbl_descripcion.setObjectName("Subtitulo")
        self.lbl_descripcion.setWordWrap(True)
        textos.addWidget(self.lbl_descripcion)
        cabecera.addLayout(textos, 1)
        self.cmb_idioma = _selector_idioma(self._cambiar_idioma)
        cabecera.addWidget(self.cmb_idioma, 0, Qt.AlignmentFlag.AlignTop)
        caja.addLayout(cabecera)

        self.aviso = QLabel(t("onedrive.aviso_id"))
        self.aviso.setObjectName("Aviso")
        self.aviso.setWordWrap(True)
        _fijar_vertical(self.aviso)
        caja.addWidget(self.aviso)

        form = QFormLayout()
        form.setSpacing(8)
        self.txt_client_id = QLineEdit()
        self.txt_client_id.setPlaceholderText(CLIENT_ID_EJEMPLO)
        self.txt_client_id.setClearButtonEnabled(True)
        self.txt_client_id.setToolTip(t("onedrive.id_tooltip"))
        _fijar_vertical(self.txt_client_id)
        ruta_creds = Path(config.credentials_file)
        if ruta_creds.exists():
            try:
                datos = json.loads(ruta_creds.read_text(encoding="utf-8"))
                self.txt_client_id.setText(str(datos.get("client_id") or ""))
            except (OSError, ValueError):
                pass
        self.lbl_id_label = QLabel(t("onedrive.id_label"))
        form.addRow(self.lbl_id_label, self.txt_client_id)
        caja.addLayout(form)

        # --- Siguientes pasos (aparecen al escribir el ID) -----------------
        self.grupo_siguientes = QWidget(self)
        caja_sig = QVBoxLayout(self.grupo_siguientes)
        caja_sig.setContentsMargins(0, 0, 0, 0)
        caja_sig.setSpacing(4)
        self.lbl_siguientes = QLabel(t("onedrive.siguientes_pasos"))
        self.lbl_siguientes.setWordWrap(True)
        caja_sig.addWidget(self.lbl_siguientes)
        form_alias = QFormLayout()
        form_alias.setSpacing(6)
        self.txt_alias = QLineEdit(_alias_inicial(config))
        self.txt_alias.setPlaceholderText(t("alias.placeholder"))
        self.txt_alias.setClearButtonEnabled(True)
        self.txt_alias.textChanged.connect(self._actualizar_destino)
        self.lbl_alias_label = QLabel(t("alias.label"))
        form_alias.addRow(self.lbl_alias_label, self.txt_alias)
        self.lbl_espejo = QLabel(t("alias.espejo_vacio"))
        self.lbl_espejo.setObjectName("Subtitulo")
        self.lbl_espejo.setWordWrap(True)
        self.lbl_espejo_label = QLabel(t("alias.espejo_label"))
        form_alias.addRow(self.lbl_espejo_label, self.lbl_espejo)
        caja_sig.addLayout(form_alias)
        self.grupo_siguientes.setVisible(False)
        caja.addWidget(self.grupo_siguientes)

        fila_ayuda = QHBoxLayout()
        self.btn_ayuda = QPushButton(t("onedrive.boton_ayuda"))
        self.btn_ayuda.setCheckable(True)
        self.btn_ayuda.toggled.connect(self._alternar_ayuda)
        fila_ayuda.addWidget(self.btn_ayuda)
        self.btn_portal = QPushButton(t("onedrive.boton_portal"))
        self.btn_portal.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(PORTAL_AZURE))
        )
        fila_ayuda.addWidget(self.btn_portal)
        self.btn_copiar_manifiesto = QPushButton(t("onedrive.boton_copiar"))
        self.btn_copiar_manifiesto.setToolTip(t("onedrive.boton_copiar_tooltip"))
        self.btn_copiar_manifiesto.clicked.connect(self._copiar_manifiesto)
        self.btn_copiar_manifiesto.setVisible(False)
        fila_ayuda.addWidget(self.btn_copiar_manifiesto)
        fila_ayuda.addStretch(1)
        caja.addLayout(fila_ayuda)

        self.panel_ayuda = PanelAyuda()
        self.panel_ayuda.establecer_html(AYUDA_ONEDRIVE)
        self.panel_ayuda.setVisible(False)
        caja.addWidget(self.panel_ayuda)

        caja.addStretch(1)

        # --- Pie anclado abajo (estado + acciones) ---
        pie = QWidget()
        pie.setObjectName("PieDialogo")
        raiz.addWidget(pie)
        caja_pie = QVBoxLayout(pie)
        caja_pie.setContentsMargins(28, 10, 28, 16)
        caja_pie.setSpacing(8)

        self.lbl_estado = QLabel(t("onedrive.estado_sin_conectar"))
        self.lbl_estado.setObjectName("Subtitulo")
        self.lbl_estado.setWordWrap(True)
        caja_pie.addWidget(self.lbl_estado)

        self.lbl_url = QLineEdit()
        self.lbl_url.setReadOnly(True)
        self.lbl_url.setPlaceholderText(t("comun.url_placeholder"))
        self.lbl_url.hide()
        caja_pie.addWidget(self.lbl_url)

        botonera = QHBoxLayout()
        self.btn_abrir = QPushButton(t("comun.abrir_navegador_nuevo"))
        self.btn_abrir.clicked.connect(self._abrir_url)
        self.btn_abrir.hide()
        botonera.addWidget(self.btn_abrir)
        botonera.addStretch(1)

        self.btn_cancelar = QPushButton(t("comun.cancelar"))
        self.btn_cancelar.clicked.connect(self._cancelar)
        botonera.addWidget(self.btn_cancelar)

        self.btn_conectar = QPushButton(t("onedrive.boton_conectar"))
        self.btn_conectar.setObjectName("Primario")
        self.btn_conectar.setDefault(True)
        self.btn_conectar.clicked.connect(self._conectar)
        botonera.addWidget(self.btn_conectar)
        caja_pie.addLayout(botonera)

        _seleccionable(self.lbl_descripcion, self.aviso, self.lbl_estado)
        self.url_lista.connect(self._al_obtener_url)
        self.txt_client_id.textChanged.connect(self._al_cambiar_id)
        self._actualizar_destino()
        self._al_cambiar_id(self.txt_client_id.text())

        self._obs = self._retraducir
        suscribir(self._obs)
        self.destroyed.connect(lambda *_args: desuscribir(self._obs))

    def _cambiar_idioma(self, codigo: str) -> None:
        establecer_idioma(codigo)

    def _retraducir(self) -> None:
        sincronizar_selector_idioma(self.cmb_idioma)
        self.setWindowTitle(t("onedrive.ventana"))
        self.lbl_titulo.setText(t("onedrive.titulo"))
        self.lbl_descripcion.setText(t("onedrive.descripcion"))
        self.aviso.setText(t("onedrive.aviso_id"))
        self.txt_client_id.setToolTip(t("onedrive.id_tooltip"))
        self.lbl_id_label.setText(t("onedrive.id_label"))
        self.lbl_siguientes.setText(t("onedrive.siguientes_pasos"))
        self.txt_alias.setPlaceholderText(t("alias.placeholder"))
        self.lbl_alias_label.setText(t("alias.label"))
        self.lbl_espejo_label.setText(t("alias.espejo_label"))
        self.btn_ayuda.setText(t("onedrive.boton_ayuda"))
        self.btn_portal.setText(t("onedrive.boton_portal"))
        self.btn_copiar_manifiesto.setText(t("onedrive.boton_copiar"))
        self.btn_copiar_manifiesto.setToolTip(t("onedrive.boton_copiar_tooltip"))
        self.btn_abrir.setText(t("comun.abrir_navegador_nuevo"))
        self.btn_cancelar.setText(t("comun.cancelar"))
        self.btn_conectar.setText(t("onedrive.boton_conectar"))
        self.lbl_url.setPlaceholderText(t("comun.url_placeholder"))
        self.panel_ayuda.establecer_html(
            AYUDA_ONEDRIVE if idioma_actual() == "es" else AYUDA_ONEDRIVE_EN
        )
        if self._es_estado_inicial:
            self.lbl_estado.setText(t("onedrive.estado_sin_conectar"))
        self._actualizar_destino()

    # -- helpers --------------------------------------------------------
    def _alternar_ayuda(self, activo: bool) -> None:
        self.panel_ayuda.setVisible(activo)
        boton = getattr(self, "btn_copiar_manifiesto", None)
        if boton is not None:
            boton.setVisible(activo)
        if activo:
            self._ajustar_ayuda()
            # La geometría del contenedor se resuelve en el siguiente ciclo.
            QTimer.singleShot(0, self._ajustar_ayuda)

    def _ajustar_ayuda(self) -> None:
        """Adecua el alto del panel de ayuda al texto (sin scroll interno)."""
        if self.panel_ayuda.isHidden():
            return
        self.panel_ayuda.reajustar(alto_maximo_ayuda(self))

    def resizeEvent(self, evento):  # noqa: N802 - API de Qt
        super().resizeEvent(evento)
        self._ajustar_ayuda()

    def alias(self) -> str:
        """Nombre legible de la cuenta (da nombre a la carpeta espejo)."""
        return self.txt_alias.text().strip()

    def _al_cambiar_id(self, texto: str) -> None:
        """Al escribir el ID se cierra la guía y se revelan los siguientes pasos."""
        lleno = bool(texto.strip())
        if lleno and self.btn_ayuda.isChecked():
            self.btn_ayuda.setChecked(False)
        self.grupo_siguientes.setVisible(lleno)
        if lleno and not self.alias():
            self.txt_alias.setFocus()

    def _actualizar_destino(self) -> None:
        """Vista previa de la carpeta espejo y reubicación de credenciales."""
        alias = self.alias()
        if not alias:
            self.lbl_espejo.setText(t("alias.espejo_vacio"))
            return
        carpeta = _carpeta_espejo(self._gestor, self._proveedor, alias)
        motivo = (
            self._gestor.alias_en_uso(self._proveedor, alias)
            if self._gestor is not None
            else None
        )
        if motivo:
            self.lbl_espejo.setText(t("alias.no_disponible", motivo=motivo))
        else:
            self.lbl_espejo.setText(str(carpeta))
        if self._gestor is not None:
            _reubicar_config(self.config, self._gestor, self._proveedor, alias)

    def _copiar(self, texto: str, que: str, mensaje: str | None = None) -> None:
        portapapeles = QGuiApplication.clipboard()
        if portapapeles is not None:
            portapapeles.setText(texto)
        self._es_estado_inicial = False
        self.lbl_estado.setText(mensaje or t("comun.copiado_portapapeles", que=que))

    def _copiar_manifiesto(self) -> None:
        """Copia el texto del paso 5 y, si hace falta, muestra la ayuda."""
        if self.panel_ayuda.isHidden():
            self.btn_ayuda.setChecked(True)
        self._copiar(
            TEXTO_PARA_AZURE,
            "texto para pegar en Azure",
            t("onedrive.copiado"),
        )

    def _guardar_client_id(self) -> bool:
        valor = normalizar_client_id(self.txt_client_id.text())
        if not valor:
            self._es_estado_inicial = False
            self.lbl_estado.setText(t("onedrive.falta_id"))
            return False
        if not parece_client_id(valor):
            self._es_estado_inicial = False
            self.lbl_estado.setText(t("onedrive.id_invalido", ejemplo=CLIENT_ID_EJEMPLO))
            return False
        ruta = Path(self.config.credentials_file)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        datos: dict = {}
        if ruta.exists():
            try:
                previos = json.loads(ruta.read_text(encoding="utf-8"))
                if isinstance(previos, dict):
                    datos = previos
            except (OSError, ValueError):
                datos = {}
        datos["client_id"] = valor
        ruta.write_text(json.dumps(datos, indent=2) + "\n", encoding="utf-8")
        with contextlib.suppress(OSError):
            ruta.chmod(0o600)
        return True

    def _abrir_url(self) -> None:
        url = self.lbl_url.text().strip()
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _al_obtener_url(self, url: str) -> None:
        self.lbl_url.setText(url)
        self.lbl_url.show()
        self.btn_abrir.show()
        self.btn_abrir.setEnabled(True)
        if not QDesktopServices.openUrl(QUrl(url)):
            self._es_estado_inicial = False
            self.lbl_estado.setText(t("comun.no_abrio_navegador"))

    def _conectar(self) -> None:
        if not self._guardar_client_id():
            return
        alias = self.alias()
        if not alias:
            self._es_estado_inicial = False
            self.lbl_estado.setText(t("alias.falta", ejemplo="ana-personal"))
            self.txt_alias.setFocus()
            return
        if self._gestor is not None:
            motivo = self._gestor.alias_en_uso(self._proveedor, alias)
            if motivo:
                self._es_estado_inicial = False
                self.lbl_estado.setText(t("alias.ocupado", motivo=motivo))
                self.txt_alias.setFocus()
                return
            _reubicar_config(self.config, self._gestor, self._proveedor, alias)
        self._cancelado.clear()
        self.btn_conectar.setEnabled(False)
        self._es_estado_inicial = False
        self.lbl_estado.setText(t("comun.abriendo_navegador"))
        self.lbl_url.clear()
        self.lbl_url.show()
        self.btn_abrir.show()
        self.btn_abrir.setEnabled(False)

        def al_obtener_url(url: str) -> None:
            self.url_lista.emit(url)

        def trabajo():
            return auth_ms.autenticar_interactivo(
                self.config,
                al_obtener_url=al_obtener_url,
                cancelado=self._cancelado,
                abrir_navegador=False,
            )

        def exito(token) -> None:
            self._token = token
            self.lbl_estado.setText(t("comun.autorizacion_completada"))
            self.accept()

        def fallo(mensaje: str) -> None:
            self.lbl_estado.setText(t("comun.no_autorizado", mensaje=mensaje))
            self.btn_conectar.setEnabled(True)
            self.btn_abrir.setEnabled(bool(self.lbl_url.text()))
            if "cancel" not in mensaje.lower():
                QMessageBox.warning(self, t("comun.no_pudo_autorizar"), mensaje)

        en_segundo_plano(trabajo, exito, fallo)

    def _cancelar(self) -> None:
        self._cancelado.set()
        self.reject()

    def token(self) -> dict | None:
        return self._token


# ----------------------------------------------------------------------
# Entrada de texto simple (nueva carpeta / renombrar)
# ----------------------------------------------------------------------
def pedir_texto(
    parent: QWidget,
    titulo: str,
    etiqueta: str,
    valor: str = "",
) -> str | None:
    dialogo = QDialog(parent)
    dialogo.setWindowTitle(titulo)
    dialogo.setMinimumWidth(400)
    caja = QVBoxLayout(dialogo)
    caja.setContentsMargins(22, 20, 22, 16)
    caja.addWidget(QLabel(etiqueta))
    campo = QLineEdit(valor)
    campo.selectAll()
    caja.addWidget(campo)
    botones = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    botones.accepted.connect(dialogo.accept)
    botones.rejected.connect(dialogo.reject)
    caja.addWidget(botones)
    campo.setFocus()
    if dialogo.exec() != QDialog.DialogCode.Accepted:
        return None
    texto = campo.text().strip()
    return texto or None


# ----------------------------------------------------------------------
# Progreso de copias recursivas
# ----------------------------------------------------------------------
class DialogoProgreso(QDialog):
    """Barra indeterminada mientras se copia una carpeta completa."""

    def __init__(self, parent: QWidget | None, titulo: str, descripcion: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(460)
        self.setModal(True)
        self._cancelado = threading.Event()

        caja = QVBoxLayout(self)
        caja.setContentsMargins(24, 22, 24, 18)
        caja.setSpacing(12)
        self.etiqueta = QLabel(descripcion)
        self.etiqueta.setWordWrap(True)
        caja.addWidget(self.etiqueta)
        self.barra = QProgressBar()
        self.barra.setRange(0, 0)
        caja.addWidget(self.barra)
        fila = QHBoxLayout()
        fila.addStretch(1)
        self.btn = QPushButton(t("comun.cancelar"))
        self.btn.clicked.connect(self._cancelar)
        fila.addWidget(self.btn)
        caja.addLayout(fila)

    def _cancelar(self) -> None:
        self._cancelado.set()
        self.btn.setEnabled(False)
        self.etiqueta.setText("Cancelando…")

    @property
    def cancelado(self) -> threading.Event:
        return self._cancelado

    def actualizar(self, texto: str) -> None:
        self.etiqueta.setText(texto)


def centrar(widget: QWidget) -> None:
    pantalla = QGuiApplication.primaryScreen()
    if pantalla is None:
        return
    area = pantalla.availableGeometry()
    marco = widget.frameGeometry()
    marco.moveCenter(area.center())
    widget.move(marco.topLeft())


__all__ = [
    "AYUDA_GOOGLE",
    "AYUDA_ONEDRIVE",
    "CLIENT_ID_EJEMPLO",
    "PORTAL_AZURE",
    "PORTAL_GOOGLE",
    "REDIRECT_LOCAL",
    "DialogoCuenta",
    "DialogoCuentaMS",
    "DialogoProgreso",
    "centrar",
    "normalizar_client_id",
    "parece_client_id",
    "pedir_texto",
]
