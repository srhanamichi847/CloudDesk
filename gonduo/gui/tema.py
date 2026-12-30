"""Tema coherente tomado del sistema (claro/oscuro) para toda la aplicación.

Diseño
======
* ``detectar_esquema`` pregunta al *style hint* de Qt (en Linux lo alimenta
  ``xdg-desktop-portal`` / el plataformtheme), luego a la ``QPalette`` activa y
  por último a ``gsettings`` (GNOME/GTK). El usuario puede forzarlo con
  ``GONDUO_TEMA=claro|oscuro``.
* ``construir_paleta`` genera una ``QPalette`` completa (incluidos grupos
  ``Disabled``/``Inactive``) para que **cualquier** widget o diálogo que no
  esté tocado por la hoja de estilos herede colores legibles.
* ``construir_qss`` genera la hoja de estilos **sustituyendo tokens** de la
  paleta activa; nunca fija un color de texto universal tipo
  ``* { color: #1b1b1b }`` ni deja un ``QDialog`` sin fondo, que era la causa
  de los diálogos oscuros con texto negro.
* ``aplicar_tema`` instala paleta + hoja de estilos y vuelve a aplicarla si el
  escritorio cambia de tema en caliente.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

#: Valores válidos de ``GONDUO_TEMA``.
ESQUEMAS = ("claro", "oscuro")


@dataclass(frozen=True)
class Paleta:
    """Tokens semánticos de un esquema de color."""

    nombre: str
    fondo: str
    superficie: str
    superficie_alt: str
    campo: str
    borde: str
    borde_campo: str
    texto: str
    texto_suave: str
    texto_deshabilitado: str
    placeholder: str
    acento: str
    acento_hover: str
    acento_pulsado: str
    texto_acento: str
    seleccion: str
    seleccion_texto: str
    hover: str
    presionado: str
    exito: str
    aviso: str
    peligro: str
    tooltip_fondo: str
    tooltip_texto: str
    barra_lateral: str
    barra: str


CLARO = Paleta(
    nombre="claro",
    fondo="#ffffff",
    superficie="#ffffff",
    superficie_alt="#f7f7f7",
    campo="#ffffff",
    borde="#e5e5e5",
    borde_campo="#d1d1d1",
    texto="#1b1b1b",
    texto_suave="#5f6368",
    texto_deshabilitado="#6e6e6e",
    placeholder="#757575",
    acento="#0b64c0",
    acento_hover="#0953a0",
    acento_pulsado="#074480",
    texto_acento="#ffffff",
    seleccion="#cfe4fa",
    seleccion_texto="#0f1b2a",
    hover="#f2f2f2",
    presionado="#e6e6e6",
    exito="#0f7b0f",
    aviso="#8a4b00",
    peligro="#c5221f",
    tooltip_fondo="#1b1b1b",
    tooltip_texto="#ffffff",
    barra_lateral="#f5f5f5",
    barra="#ffffff",
)

OSCURO = Paleta(
    nombre="oscuro",
    fondo="#202020",
    superficie="#2b2b2b",
    superficie_alt="#262626",
    campo="#2a2a2a",
    borde="#3c3c3c",
    borde_campo="#5c5c5c",
    texto="#f3f3f3",
    texto_suave="#c8c8c8",
    texto_deshabilitado="#a0a0a0",
    placeholder="#a6a6a6",
    acento="#4cc2ff",
    acento_hover="#7ad2ff",
    acento_pulsado="#2fb4f0",
    texto_acento="#001a26",
    seleccion="#264f78",
    seleccion_texto="#ffffff",
    hover="#333333",
    presionado="#3f3f3f",
    exito="#6ccb5f",
    aviso="#f0b429",
    peligro="#ff8080",
    tooltip_fondo="#f3f3f3",
    tooltip_texto="#1b1b1b",
    barra_lateral="#252526",
    barra="#2b2b2b",
)

TOKENS: dict[str, Paleta] = {"claro": CLARO, "oscuro": OSCURO}

_ESQUEMA_ACTUAL = "claro"
_SLOTS: list = []

PLANTILLA_QSS = Template(
    """
* {
    font-family: "Segoe UI", "Inter", "Noto Sans", system-ui, sans-serif;
    font-size: 13px;
}

QMainWindow, QDialog, QMessageBox, QWidget#Raiz {
    background-color: $fondo;
    color: $texto;
}

QWidget#BarraSuperior { background: $barra; border-bottom: 1px solid $borde; }
QWidget#BarraLateral { background: $barra_lateral; border-right: 1px solid $borde; }
QWidget#BarraEstado { background: $barra; border-top: 1px solid $borde; }
QWidget#Tarjeta { background: $superficie; border: 1px solid $borde; border-radius: 8px; }
QFrame#SeparadorLateral { background: $borde; border: none; max-height: 1px; }

QLabel { background: transparent; color: $texto; }
QLabel:disabled { color: $texto_deshabilitado; }
QLabel#Titulo { font-size: 16px; font-weight: 700; color: $texto; }
QLabel#Subtitulo { color: $texto_suave; font-size: 12px; }
QLabel#TituloPanel { font-size: 13px; font-weight: 600; color: $texto; }
QLabel#Cuenta { font-size: 12px; color: $texto; }
QLabel#SeccionLateral {
    color: $texto_suave;
    font-size: 12px;
    font-weight: 600;
    padding: 10px 12px 4px 12px;
}
QLabel#RutaTexto { font-size: 13px; color: $texto; }
QLabel#SeparadorMigas { color: $texto_suave; padding: 0 4px; }
QToolButton#Miga {
    background: transparent;
    border: none;
    border-radius: 4px;
    padding: 2px 6px;
    color: $texto;
    font-size: 13px;
}
QToolButton#Miga:hover { background: $hover; }
QToolButton#Miga:pressed { background: $seleccion; }
QLabel#EstadoSync { font-size: 12px; color: $texto_suave; }
QLabel#EstadoVacio { color: $texto_suave; font-size: 13px; }
QLabel#Aviso {
    background: $superficie_alt;
    border: 1px solid $borde;
    border-radius: 6px;
    padding: 10px;
    color: $texto;
    font-size: 12px;
}

QPushButton {
    background: $superficie;
    color: $texto;
    border: 1px solid $borde_campo;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 500;
}
QPushButton:hover { background: $hover; }
QPushButton:pressed { background: $presionado; }
QPushButton:disabled {
    color: $texto_deshabilitado;
    background: $superficie_alt;
    border-color: $borde;
}

QPushButton#Primario {
    background: $acento;
    color: $texto_acento;
    border: none;
    border-radius: 6px;
    padding: 8px 18px;
    font-weight: 600;
}
QPushButton#Primario:hover { background: $acento_hover; }
QPushButton#Primario:pressed { background: $acento_pulsado; }
QPushButton#Primario:disabled {
    background: $superficie_alt;
    color: $texto_deshabilitado;
}

QPushButton#Icono,
QToolButton#Icono {
    background: transparent;
    color: $texto;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 4px;
}
QPushButton#Icono:hover,
QToolButton#Icono:hover { background: $hover; }

QToolButton {
    background: transparent;
    color: $texto;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 4px;
}
QToolButton:hover { background: $hover; }
QToolButton:disabled { color: $texto_deshabilitado; }

QPushButton#FilaLateral,
QWidget#FilaAnclada {
    background: transparent;
    color: $texto;
    border: none;
    text-align: left;
    padding: 6px 10px;
    border-radius: 4px;
    font-weight: 400;
}
QPushButton#FilaLateral:hover,
QWidget#FilaAnclada:hover { background: $hover; }
QPushButton#FilaLateral[seleccionado="true"],
QWidget#FilaAnclada[seleccionado="true"] {
    background: $seleccion;
    color: $seleccion_texto;
    font-weight: 600;
}
QWidget#FilaAnclada QLabel { background: transparent; color: $texto; }
QWidget#FilaAnclada[seleccionado="true"] QLabel { color: $seleccion_texto; }

QPushButton#TarjetaProveedor {
    background: $superficie;
    color: $texto;
    border: 1px solid $borde_campo;
    border-radius: 8px;
    padding: 10px 14px;
    text-align: left;
    font-weight: 500;
    min-height: 58px;
}
QPushButton#TarjetaProveedor:hover {
    background: $hover;
    border-color: $acento;
}
QPushButton#TarjetaProveedor:pressed { background: $presionado; }

QToolButton#PinBtn {
    background: transparent;
    color: $texto;
    border: none;
    padding: 2px;
    border-radius: 4px;
}
QToolButton#PinBtn:hover { background: $presionado; }

QPushButton#BotonProveedor {
    background: transparent;
    color: $texto;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 8px;
    font-weight: 600;
}
QPushButton#BotonProveedor:hover { background: $hover; }

QLineEdit, QTextEdit, QPlainTextEdit, QTextBrowser {
    background: $campo;
    color: $texto;
    border: 1px solid $borde_campo;
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: $seleccion;
    selection-color: $seleccion_texto;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QTextBrowser:focus {
    border-color: $acento;
}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled, QTextBrowser:disabled {
    color: $texto_deshabilitado;
    background: $superficie_alt;
}
QLineEdit#Ruta {
    background: $campo;
    border: 1px solid $borde_campo;
    border-radius: 4px;
    padding: 2px 6px;
    color: $texto;
}
QLineEdit#Buscar { background: $superficie_alt; border: 1px solid $borde; }
QLineEdit#Buscar:focus { background: $campo; border-color: $acento; }

QComboBox {
    background: $campo;
    color: $texto;
    border: 1px solid $borde_campo;
    border-radius: 6px;
    padding: 6px 28px 6px 10px;
    min-height: 26px;
}
QComboBox:hover { background: $hover; }
QComboBox:focus { border-color: $acento; }
QComboBox:disabled { color: $texto_deshabilitado; background: $superficie_alt; }
/* Sin borde ni fondo propio: evita el doble marco del desplegable. */
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 22px;
    border: none;
    background: transparent;
}
QComboBox::down-arrow {
    width: 10px;
    height: 10px;
}
/* El popup es una lista propia: sin marco duplicado ni flecha fantasma. */
QComboBox QAbstractItemView {
    background: $superficie;
    color: $texto;
    border: 1px solid $borde_campo;
    border-radius: 6px;
    outline: 0;
    padding: 4px;
    selection-background-color: $seleccion;
    selection-color: $seleccion_texto;
}
QComboBox QAbstractItemView::item {
    padding: 8px 12px;
    min-height: 20px;
    border-radius: 4px;
    color: $texto;
    background: transparent;
}
QComboBox QAbstractItemView::item:hover {
    background: $hover;
    color: $texto;
}
QComboBox QAbstractItemView::item:selected {
    background: $seleccion;
    color: $seleccion_texto;
    font-weight: 600;
}
QListView#ListaCombo {
    background: transparent;
    color: $texto;
    border: none;
    outline: 0;
}

QComboBox#SelectorIdioma {
    min-width: 132px;
    padding: 4px 10px;
    font-weight: 600;
}

QWidget#PieDialogo {
    background: $superficie;
    border-top: 1px solid $borde;
}

QWidget#ContenidoDialogo { background: transparent; }

QCheckBox, QRadioButton { color: $texto; spacing: 8px; background: transparent; }
QCheckBox:disabled, QRadioButton:disabled { color: $texto_deshabilitado; }

QTreeView, QTreeWidget, QListWidget, QListView {
    background: $campo;
    color: $texto;
    border: none;
    outline: 0;
}
QTreeView { alternate-background-color: $superficie_alt; }
QTreeView::item, QTreeWidget::item { padding: 4px 2px; color: $texto; }
QTreeView::item:hover, QTreeWidget::item:hover,
QListWidget::item:hover, QListView::item:hover { background: $hover; }
QTreeView::item:selected, QTreeWidget::item:selected,
QListWidget::item:selected, QListView::item:selected {
    background: $seleccion;
    color: $seleccion_texto;
}

QTreeView#ArbolLocal, QListWidget#ListaLateral { background: transparent; border: none; }
QListWidget#ListaLateral::item {
    padding: 8px 10px;
    border-radius: 6px;
    color: $texto;
}
QListWidget#ListaLateral::item:selected {
    background: $seleccion;
    color: $seleccion_texto;
}

QTableView#TablaArchivos {
    background: $campo;
    color: $texto;
    border: none;
    outline: 0;
    selection-background-color: $seleccion;
    selection-color: $seleccion_texto;
}
QTableView#TablaArchivos::item {
    padding: 6px 8px;
    border-bottom: 1px solid $borde;
    color: $texto;
}
QTableView#TablaArchivos::item:hover { background: $hover; }
QTableView#TablaArchivos::item:selected {
    background: $seleccion;
    color: $seleccion_texto;
}

QTableView, QTableWidget {
    background: $campo;
    color: $texto;
    border: none;
    gridline-color: $borde;
    selection-background-color: $seleccion;
    selection-color: $seleccion_texto;
}

QHeaderView { background: $barra; }
QHeaderView::section {
    background: $barra;
    color: $texto_suave;
    border: none;
    border-bottom: 1px solid $borde;
    padding: 8px;
    font-weight: 600;
}
QTableCornerButton::section { background: $barra; border: none; }

QSplitter::handle { background: $borde; }

QProgressBar {
    background: $superficie_alt;
    border: none;
    border-radius: 4px;
    height: 8px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk { background: $acento; border-radius: 4px; }

QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical {
    background: $borde_campo;
    min-height: 24px;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover { background: $texto_suave; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal {
    background: $borde_campo;
    min-width: 24px;
    border-radius: 5px;
}
QScrollBar::handle:horizontal:hover { background: $texto_suave; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
}

QMenu {
    background: $superficie;
    color: $texto;
    border: 1px solid $borde;
    padding: 4px;
}
QMenu::item {
    padding: 7px 26px 7px 12px;
    border-radius: 4px;
    color: $texto;
    background: transparent;
}
QMenu::item:selected { background: $hover; color: $texto; }
QMenu::item:disabled { color: $texto_deshabilitado; }
QMenu::separator { height: 1px; background: $borde; margin: 4px 6px; }

QDockWidget { color: $texto; }
QDockWidget::title { background: $superficie_alt; padding: 6px; color: $texto; }

QGroupBox { color: $texto; }
QStatusBar { background: $barra; color: $texto; }

QToolTip {
    background: $tooltip_fondo;
    color: $tooltip_texto;
    border: none;
    padding: 5px 8px;
}
"""
)


def tokens_de(esquema: str) -> Paleta:
    """Devuelve los tokens del esquema indicado (``claro``/``oscuro``)."""
    return TOKENS.get(esquema, CLARO)


def paleta_actual() -> Paleta:
    """Tokens del último esquema aplicado (para widgets con estilos puntuales)."""
    return tokens_de(_ESQUEMA_ACTUAL)


def esquema_actual() -> str:
    return _ESQUEMA_ACTUAL


def construir_qss(tokens: Paleta) -> str:
    """Genera la hoja de estilos a partir de los tokens de la paleta."""
    return PLANTILLA_QSS.substitute(tokens.__dict__)


def construir_paleta(tokens: Paleta) -> QPalette:
    """Construye una ``QPalette`` completa para que todo widget sea legible."""
    paleta = QPalette()
    pares = {
        QPalette.ColorRole.Window: tokens.fondo,
        QPalette.ColorRole.WindowText: tokens.texto,
        QPalette.ColorRole.Base: tokens.campo,
        QPalette.ColorRole.AlternateBase: tokens.superficie_alt,
        QPalette.ColorRole.Text: tokens.texto,
        QPalette.ColorRole.PlaceholderText: tokens.placeholder,
        QPalette.ColorRole.Button: tokens.superficie,
        QPalette.ColorRole.ButtonText: tokens.texto,
        QPalette.ColorRole.ToolTipBase: tokens.tooltip_fondo,
        QPalette.ColorRole.ToolTipText: tokens.tooltip_texto,
        QPalette.ColorRole.Highlight: tokens.seleccion,
        QPalette.ColorRole.HighlightedText: tokens.seleccion_texto,
        QPalette.ColorRole.Link: tokens.acento,
        QPalette.ColorRole.LinkVisited: tokens.acento_pulsado,
        QPalette.ColorRole.BrightText: tokens.peligro,
        QPalette.ColorRole.Light: tokens.borde,
        QPalette.ColorRole.Midlight: tokens.borde,
        QPalette.ColorRole.Mid: tokens.borde_campo,
        QPalette.ColorRole.Dark: tokens.borde,
        QPalette.ColorRole.Shadow: tokens.borde,
    }
    for rol, color in pares.items():
        paleta.setColor(rol, QColor(color))

    for grupo in (QPalette.ColorGroup.Disabled, QPalette.ColorGroup.Inactive):
        paleta.setColor(grupo, QPalette.ColorRole.WindowText, QColor(tokens.texto_deshabilitado))
        paleta.setColor(grupo, QPalette.ColorRole.Text, QColor(tokens.texto_deshabilitado))
        paleta.setColor(grupo, QPalette.ColorRole.ButtonText, QColor(tokens.texto_deshabilitado))
        paleta.setColor(grupo, QPalette.ColorRole.Button, QColor(tokens.superficie_alt))
        paleta.setColor(grupo, QPalette.ColorRole.Base, QColor(tokens.superficie_alt))
        paleta.setColor(grupo, QPalette.ColorRole.Highlight, QColor(tokens.borde))
        paleta.setColor(grupo, QPalette.ColorRole.HighlightedText, QColor(tokens.texto_deshabilitado))
    return paleta


def _esquema_gsettings() -> str | None:
    """Fallback para GNOME/GTK cuando Qt no expone el esquema de color."""
    try:
        resultado = subprocess.run(  # noqa: S603
            ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
    except Exception:  # noqa: BLE001 - gsettings ausente o sin bus
        return None
    salida = (resultado.stdout or "").strip().lower()
    if "prefer-dark" in salida:
        return "oscuro"
    if "prefer-light" in salida or "'default'" in salida:
        return "claro"
    return None


def detectar_esquema(app: QApplication | None = None) -> str:
    """Detecta el esquema del sistema (claro u oscuro)."""
    forzado = os.environ.get("GONDUO_TEMA", "").strip().lower()
    if forzado in ("claro", "light"):
        return "claro"
    if forzado in ("oscuro", "dark"):
        return "oscuro"

    app = app or QApplication.instance()
    if app is not None:
        hints = app.styleHints()
        try:
            esquema = hints.colorScheme()
        except Exception:  # noqa: BLE001 - Qt antiguo sin colorScheme
            esquema = None
        if esquema == Qt.ColorScheme.Dark:
            return "oscuro"
        if esquema == Qt.ColorScheme.Light:
            return "claro"

        paleta = app.palette()
        fondo = paleta.color(QPalette.ColorRole.Window)
        texto = paleta.color(QPalette.ColorRole.WindowText)
        if fondo.lightness() < 128 and texto.lightness() > fondo.lightness():
            return "oscuro"
        if fondo.lightness() >= 128:
            return "claro"

    return _esquema_gsettings() or "claro"


def _vigilar_cambios(app: QApplication) -> None:
    if app.property("gonduo_tema_vigilado"):
        return
    hints = app.styleHints()
    senal = getattr(hints, "colorSchemeChanged", None)
    if senal is None:
        return

    def _reevaluar(*_args) -> None:
        if os.environ.get("GONDUO_TEMA"):
            return
        aplicar_tema(app)

    senal.connect(_reevaluar)
    _SLOTS.append(_reevaluar)
    app.setProperty("gonduo_tema_vigilado", True)


def aplicar_tema(app: QApplication | None = None, esquema: str | None = None) -> str:
    """Instala paleta + QSS coherentes con el tema del sistema."""
    global _ESQUEMA_ACTUAL
    app = app or QApplication.instance()
    if app is None:
        return _ESQUEMA_ACTUAL
    esquema = esquema if esquema in TOKENS else detectar_esquema(app)
    _ESQUEMA_ACTUAL = esquema
    tokens = TOKENS[esquema]
    app.setStyleSheet("")
    app.setPalette(construir_paleta(tokens))
    app.setStyleSheet(construir_qss(tokens))
    _vigilar_cambios(app)
    return esquema


#: Compatibilidad con el nombre antiguo usado por la GUI.
HOJA_ESTILOS = construir_qss(CLARO)


__all__ = [
    "CLARO",
    "ESQUEMAS",
    "HOJA_ESTILOS",
    "OSCURO",
    "TOKENS",
    "Paleta",
    "aplicar_tema",
    "construir_paleta",
    "construir_qss",
    "detectar_esquema",
    "esquema_actual",
    "paleta_actual",
    "tokens_de",
]
