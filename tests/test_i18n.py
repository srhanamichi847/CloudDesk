"""Pruebas de internacionalización (es/en) y del layout centrado del diálogo."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QScrollArea, QSizePolicy

from gonduo import i18n
from gonduo.config import Config


@pytest.fixture(autouse=True)
def _idioma_es():
    """Cada prueba arranca en español; al terminar se vuelve a inglés."""
    i18n.establecer_idioma("es")
    yield
    i18n.establecer_idioma("en")


def test_detectar_idioma_del_sistema(monkeypatch) -> None:
    monkeypatch.setenv("LANGUAGE", "en_US.UTF-8")
    monkeypatch.setenv("LC_ALL", "")
    monkeypatch.setenv("LANG", "")
    assert i18n.detectar_idioma() == "en"

    monkeypatch.setenv("LANGUAGE", "es_ES.UTF-8")
    assert i18n.detectar_idioma() == "es"

    monkeypatch.setenv("LANGUAGE", "fr_FR.UTF-8")
    assert i18n.detectar_idioma() == "es"  # fallback


def test_t_y_cambio_en_caliente() -> None:
    assert i18n.idioma_actual() == "es"
    assert i18n.t("onedrive.ventana") == "Conectar con OneDrive"
    i18n.establecer_idioma("en")
    assert i18n.t("onedrive.ventana") == "Connect to OneDrive"
    assert i18n.t("comun.cancelar") == "Cancel"
    assert i18n.t("onedrive.id_invalido", ejemplo="X") == (
        "That ID doesn't look right: it must be 36 characters with dashes, "
        "e.g. X. Check you copied it completely (no spaces)."
    )
    i18n.establecer_idioma("es")
    assert i18n.t("comun.cancelar") == "Cancelar"


def test_dialogo_onedrive_es_y_en(app, tmp: Path) -> None:
    from gonduo.gui.dialogos import DialogoCuentaMS

    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    dialogo = DialogoCuentaMS(cfg)

    # --- Español (por defecto en este entorno) ---
    assert dialogo.windowTitle() == "Conectar con OneDrive"
    assert dialogo.btn_conectar.text() == "Continuar con Microsoft"
    assert dialogo.btn_ayuda.text() == "¿Cómo lo consigo?"
    assert dialogo.btn_portal.text() == "Abrir el portal de Microsoft"
    assert dialogo.btn_cancelar.text() == "Cancelar"
    assert dialogo.lbl_estado.text() == "Sin conectar"
    assert "Outlook" in dialogo.aviso.text()

    # --- Cambio en caliente a inglés ---
    dialogo.cmb_idioma.setCurrentIndex(1)  # EN
    assert dialogo.windowTitle() == "Connect to OneDrive"
    assert dialogo.btn_conectar.text() == "Continue with Microsoft"
    assert dialogo.btn_ayuda.text() == "How do I get it?"
    assert dialogo.btn_portal.text() == "Open the Microsoft portal"
    assert dialogo.btn_cancelar.text() == "Cancel"
    assert dialogo.lbl_estado.text() == "Not connected"
    assert "Outlook" in dialogo.aviso.text()  # "Outlook" es igual en ambos

    # --- Vuelta al español ---
    dialogo.cmb_idioma.setCurrentIndex(0)  # ES
    assert dialogo.windowTitle() == "Conectar con OneDrive"
    assert dialogo.lbl_estado.text() == "Sin conectar"

    dialogo.deleteLater()


def test_dialogo_layout_centrado_y_anclado(app, tmp: Path) -> None:
    from gonduo.gui.dialogos import DialogoCuentaMS

    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    dialogo = DialogoCuentaMS(cfg)

    # Ancho máximo (no se estira al maximizar) y scroll para pasos expandidos.
    assert dialogo.maximumWidth() == 760
    scroll = dialogo.findChild(QScrollArea)
    assert scroll is not None

    # La tarjeta explicativa y el campo de ID no absorben el alto sobrante.
    assert dialogo.aviso.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Fixed
    assert dialogo.txt_client_id.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Fixed

    # La barra de acciones está fuera del scroll (anclada abajo).
    assert scroll.widget() is not dialogo.btn_conectar.parentWidget()
    dialogo.deleteLater()


def test_selector_idioma_retraduce_ayuda(app, tmp: Path) -> None:
    from gonduo.gui.dialogos import AYUDA_ONEDRIVE, AYUDA_ONEDRIVE_EN, DialogoCuentaMS

    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    dialogo = DialogoCuentaMS(cfg)

    dialogo.btn_ayuda.click()
    assert "Registros de aplicaciones" in dialogo.panel_ayuda.toPlainText()
    assert "Manifiesto" in dialogo.panel_ayuda.toPlainText()

    dialogo.cmb_idioma.setCurrentIndex(1)  # EN
    assert "App registrations" in dialogo.panel_ayuda.toPlainText()
    assert "Manifest" in dialogo.panel_ayuda.toPlainText()

    # Las constantes a nivel de módulo siguen siendo la versión en español.
    assert "Registros de aplicaciones" in AYUDA_ONEDRIVE
    assert "App registrations" in AYUDA_ONEDRIVE_EN

    dialogo.deleteLater()


def test_ajustes_globales_persiste_idioma(tmp: Path) -> None:
    from gonduo.config import AjustesGlobales

    ruta = tmp / "ajustes.json"
    ajustes = AjustesGlobales(idioma="en")
    ajustes.guardar(ruta)
    cargados = AjustesGlobales.load(ruta)
    assert cargados.idioma == "en"

    ajustes2 = AjustesGlobales()
    ajustes2.guardar(ruta)
    assert AjustesGlobales.load(ruta).idioma is None


def test_selector_idioma_desplegable_completo(app) -> None:
    """El desplegable muestra ambos idiomas sin recortes, en claro y oscuro."""
    from gonduo.gui import tema
    from gonduo.gui.dialogos import selector_idioma

    for esquema in ("claro", "oscuro"):
        tema.aplicar_tema(app, esquema)
        cambio: list[str] = []
        combo = selector_idioma(cambio.append)
        assert combo.count() == 2
        assert combo.itemText(0) == "ES — Español"
        assert combo.itemText(1) == "EN — English"
        assert combo.itemData(0) == "es"
        assert combo.itemData(1) == "en"
        assert combo.currentText() == "ES — Español"

        # El popup no puede recortar ninguna fila.
        combo.resize(combo.sizeHint())
        combo.show()
        combo.showPopup()
        app.processEvents()
        vista = combo.view()
        modelo = vista.model()
        rects = [
            vista.visualRect(modelo.index(fila, 0))
            for fila in range(modelo.rowCount())
        ]
        assert rects and all(r.bottom() < vista.viewport().height() for r in rects)
        # Ancho suficiente para las etiquetas completas.
        assert combo.width() >= combo.fontMetrics().horizontalAdvance(
            "EN — English"
        )
        combo.hidePopup()

        # Cambiar una opción dispara el callback y actualiza el texto visible.
        combo.setCurrentIndex(1)
        app.processEvents()
        assert cambio == ["en"]
        assert combo.currentText() == "EN — English"
        combo.close()
        combo.deleteLater()

    tema.aplicar_tema(app, "oscuro")


def test_settings_incluye_selector_idioma(app, tmp: Path) -> None:
    from gonduo.config import Config
    from gonduo.gui.ventana import DialogoAjustes

    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    dialogo = DialogoAjustes(cfg)
    combo = dialogo.cmb_idioma
    assert combo.count() == 2
    assert [combo.itemData(i) for i in range(combo.count())] == ["es", "en"]
    combo.setCurrentIndex(1)
    assert i18n.idioma_actual() == "en"
    combo.setCurrentIndex(0)
    assert i18n.idioma_actual() == "es"
    dialogo.deleteLater()


# ----------------------------------------------------------------------
# Interfaz principal traducida (ventana, barra lateral, tabla, Settings)
# ----------------------------------------------------------------------
TEXTOS_INGLES = (
    "Quick access",
    "Cloud Accounts",
    "This PC",
    "Network",
    "Search",
    "Activity",
    "Ready",
    "No transfers yet",
    "Settings",
    "Sync folder",
    "Ignore patterns",
    "Poll interval",
    "Debounce",
    "Move remote deletions to trash",
    "Export Google Docs/Sheets/Slides to Office formats",
    "Choose…",
    "Name",
    "Status",
    "Date modified",
    "Type",
    "Size",
    "File folder",
    "Synced",
    "Online-only",
)


def _ventana_minima(tmp: Path, perfil):
    from gonduo.config import AjustesGlobales
    from gonduo.gui.ventana import VentanaPrincipal
    from gonduo.perfiles import GestorPerfiles

    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    ajustes = AjustesGlobales(vista_iconos="detalles")
    return VentanaPrincipal(
        gestor, perfil, ajustes, ruta_ajustes=tmp / "ajustes.json"
    )


def _textos_de_ventana(ventana) -> list[str]:
    from PySide6.QtWidgets import QCheckBox, QLabel, QLineEdit, QPushButton, QToolButton

    textos = []
    for widget in ventana.findChildren(QLabel):
        if widget.text().strip():
            textos.append(widget.text())
    for widget in ventana.findChildren(QPushButton):
        if widget.text().strip():
            textos.append(widget.text())
    for widget in ventana.findChildren(QToolButton):
        if widget.text().strip():
            textos.append(widget.text())
    for widget in ventana.findChildren(QCheckBox):
        if widget.text().strip():
            textos.append(widget.text())
    for campo in ventana.findChildren(QLineEdit):
        if campo.placeholderText():
            textos.append(campo.placeholderText())
    return textos


def test_ventana_y_ajustes_en_espanol_sin_textos_en_ingles(app, tmp: Path) -> None:
    from gonduo.gui.ventana import DialogoAjustes

    i18n.establecer_idioma("es")
    gestor = __import__("gonduo.perfiles", fromlist=["GestorPerfiles"]).GestorPerfiles(
        tmp / "perfiles", espejo_base=tmp / "Gonduo"
    )
    perfil = gestor.crear("onedrive", etiqueta="Ana", cuenta="ana@example.com")
    ventana = _ventana_minima(tmp, perfil)
    ventana.show()
    app.processEvents()

    textos = _textos_de_ventana(ventana)
    for ingles in TEXTOS_INGLES:
        assert ingles not in textos, f"queda «{ingles}» en la ventana en español"
    assert ventana.txt_buscar.placeholderText() == "Buscar"
    assert ventana.lbl_estado_barra.text() == "Listo"
    assert [lbl.text() for lbl in ventana.barra_lateral.findChildren(type(ventana.lbl_sin_actividad)) if lbl.objectName() == "SeccionLateral"] == [
        "Acceso rápido",
        "Cuentas en la nube",
        "Este equipo",
    ]

    # Encabezados de la tabla y estado de la columna Status traducidos.
    from gonduo.gui.explorador import ModeloExplorador, encabezados

    assert encabezados() == (
        "Nombre",
        "Estado",
        "Fecha de modificación",
        "Tipo",
        "Tamaño",
    )
    modelo = ModeloExplorador(None)
    assert modelo.headerData(0, __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.Orientation.Horizontal) == "Nombre"

    # Settings en español.
    dlg = DialogoAjustes(gestor.config_de(perfil))
    dlg.show()
    app.processEvents()
    textos_dlg = _textos_de_ventana(dlg)
    for ingles in TEXTOS_INGLES:
        assert ingles not in textos_dlg, f"queda «{ingles}» en Settings en español"
    assert dlg.windowTitle() == "Configuración"

    # Cambio en caliente a inglés: todo debe cambiar de forma consistente.
    dlg.cmb_idioma.setCurrentIndex(1)  # EN
    app.processEvents()
    assert i18n.idioma_actual() == "en"
    assert dlg.windowTitle() == "Settings"
    textos_en = _textos_de_ventana(ventana)
    for ingles in ("Quick access", "Cloud Accounts", "This PC", "Network", "Search", "Activity", "Ready"):
        assert ingles in textos_en, f"falta «{ingles}» en inglés"
    assert ventana.txt_buscar.placeholderText() == "Search"
    assert ventana.lbl_estado_barra.text() == "Ready"
    textos_dlg_en = _textos_de_ventana(dlg)
    assert any(x.startswith("Sync folder") for x in textos_dlg_en), textos_dlg_en
    assert any(x.startswith("Ignore patterns") for x in textos_dlg_en), textos_dlg_en
    assert encabezados() == ("Name", "Status", "Date modified", "Type", "Size")

    # Y al volver a español no queda ninguna cadena clave en inglés.
    dlg.cmb_idioma.setCurrentIndex(0)  # ES
    app.processEvents()
    textos_es = _textos_de_ventana(ventana)
    for ingles in TEXTOS_INGLES:
        assert ingles not in textos_es, f"queda «{ingles}» al volver a español"

    dlg.close()
    ventana.close()
    app.processEvents()


# ----------------------------------------------------------------------
# Panel de ayuda: alto adaptativo al contenido (sin scroll interno)
# ----------------------------------------------------------------------
def test_panel_ayuda_ajusta_altura_al_contenido(app, tmp: Path, monkeypatch) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QScrollArea

    from gonduo.gui import dialogos
    from gonduo.gui.dialogos import DialogoCuenta, PanelAyuda

    # La pantalla offscreen mide 800x800 y su tope (85 %) recortaría el panel;
    # aquí simulamos una pantalla alta para comprobar el ajuste completo.
    monkeypatch.setattr(dialogos, "alto_maximo_ayuda", lambda _widget=None: 2000)

    i18n.establecer_idioma("es")
    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    dialogo = DialogoCuenta(cfg)
    dialogo.resize(900, 700)
    dialogo.show()
    app.processEvents()

    panel = dialogo.panel_ayuda
    assert isinstance(panel, PanelAyuda)
    # Al abrir la ayuda el panel se ajusta al texto completo.
    dialogo.btn_ayuda_google.click()
    for _ in range(3):
        app.processEvents()
    documento = panel.document().size().height()
    viewport = panel.viewport().height()
    assert viewport >= documento, (viewport, documento)
    # Sin barra de desplazamiento interna: el contenido cabe entero.
    assert (
        panel.verticalScrollBarPolicy()
        == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    )
    assert panel.isHidden() is False

    # El alto no puede ser un valor fijo pequeño: es prácticamente el del texto.
    assert panel.height() >= documento

    # Al cambiar de ancho se recalcula (no queda recortado).
    dialogo.resize(620, 520)
    for _ in range(3):
        app.processEvents()
    documento2 = panel.document().size().height()
    viewport2 = panel.viewport().height()
    assert panel.document().textWidth() <= panel.viewport().width() + 4
    assert viewport2 >= documento2 or (
        panel.verticalScrollBarPolicy()
        == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )

    # Al colapsar desaparece por completo (sin caja vacía).
    dialogo.btn_ayuda_google.click()
    app.processEvents()
    assert panel.isHidden() is True
    # Un widget oculto no ocupa lugar en el layout.
    assert panel.sizeHint().height() >= 0

    # Al cambiar el idioma, si está abierto, se reajusta al nuevo texto.
    dialogo.btn_ayuda_google.click()
    for _ in range(3):
        app.processEvents()
    i18n.establecer_idioma("en")
    for _ in range(3):
        app.processEvents()
    documento_en = panel.document().size().height()
    assert panel.viewport().height() >= documento_en
    assert (
        panel.verticalScrollBarPolicy()
        == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    )
    assert panel.toPlainText().lstrip().startswith("Steps to get the file")

    # Tope de seguridad: si el texto no cabe en la pantalla, se limita el alto
    # y se activa la barra interna (el diálogo ya tiene su área desplazable).
    monkeypatch.setattr(dialogos, "alto_maximo_ayuda", lambda _widget=None: 200)
    dialogo._ajustar_ayuda()
    for _ in range(3):
        app.processEvents()
    assert panel.height() <= 200
    assert (
        panel.verticalScrollBarPolicy()
        == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )

    # El área desplazable general existe (por si la pantalla es muy baja).
    assert dialogo.findChild(QScrollArea) is not None
    dialogo.close()


def test_claves_de_menu_copiar_y_mover_traducidas() -> None:
    """Ninguna entrada del submenú Copiar/Mover debe mostrar su clave cruda."""
    from gonduo.gui.menu_contexto import ContextoMenu, construir_menu_contexto

    def _textos(menu) -> list[str]:
        salida: list[str] = []
        for accion in menu.actions():
            if accion.isSeparator():
                continue
            salida.append(accion.text())
            sub = accion.menu()
            if sub is not None:
                salida.extend(_textos(sub))
        return salida

    for idioma, esperado in (("es", "A una carpeta local…"), ("en", "To a local folder…")):
        i18n.establecer_idioma(idioma)
        ctx = ContextoMenu(
            hay_seleccion=True,
            en_nube=True,
            puede_copiar=True,
            hay_portapapeles=True,
            cuentas_destino=[("onedrive-carlos", "OneDrive — Carlos")],
        )
        textos = _textos(construir_menu_contexto(None, ctx))
        assert esperado in textos, textos
        # Las claves crudas «menu.xxx» no pueden filtrarse a la interfaz.
        assert not [x for x in textos if x.startswith("menu.")], textos
        assert "OneDrive — Carlos" in textos

    # Y los textos de resultado usan el destino real, no la acción del menú.
    i18n.establecer_idioma("es")
    assert "Copiar a" not in i18n.t("ui.copy_done", destino="/tmp/x")
    assert i18n.t("ui.copy_done", destino="/tmp/x").endswith("/tmp/x")
    assert i18n.t("ui.move_done", destino="OneDrive — Carlos").endswith(
        "OneDrive — Carlos"
    )
    assert "Copiar a…" not in i18n.t("menu.copy_local")
