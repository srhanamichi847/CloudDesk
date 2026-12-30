"""Pruebas del tema coherente (paleta + QSS) para toda la aplicación.

Cubren el fallo real observado: diálogos con fondo oscuro y etiquetas en
negro casi ilegibles, y botones blancos sobre fondo oscuro. Comprueban la
coherencia de ``QApplication.palette()``, la hoja de estilos generada (sin
colores fijos de texto) y el contraste WCAG de los pares texto/fondo.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtGui import QPalette  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gonduo.config import Config  # noqa: E402
from gonduo.gui import tema  # noqa: E402
from gonduo.gui.dialogos import DialogoCuentaMS  # noqa: E402
from gonduo.gui.selector import DialogoNuevaCuenta, SelectorProveedor  # noqa: E402


@pytest.fixture(scope="module")
def app():
    instancia = QApplication.instance() or QApplication([])
    yield instancia
    tema.aplicar_tema(instancia, "claro")


# ----------------------------------------------------------------------
# Utilidades de contraste (WCAG 2.1)
# ----------------------------------------------------------------------
def _luminancia(color_hex: str) -> float:
    rojo, verde, azul = (int(color_hex[i : i + 2], 16) / 255 for i in (1, 3, 5))
    canales = []
    for canal in (rojo, verde, azul):
        canales.append(canal / 12.92 if canal <= 0.03928 else ((canal + 0.055) / 1.055) ** 2.4)
    return 0.2126 * canales[0] + 0.7152 * canales[1] + 0.0722 * canales[2]


def contraste(fondo: str, texto: str) -> float:
    l1, l2 = _luminancia(fondo), _luminancia(texto)
    claro, oscuro = max(l1, l2), min(l1, l2)
    return (claro + 0.05) / (oscuro + 0.05)


# ----------------------------------------------------------------------
# Paleta
# ----------------------------------------------------------------------
@pytest.mark.parametrize("esquema", tema.ESQUEMAS)
def test_aplicar_tema_instala_paleta_coherente(app, esquema: str) -> None:
    aplicado = tema.aplicar_tema(app, esquema)
    assert aplicado == esquema
    assert tema.esquema_actual() == esquema
    tokens = tema.tokens_de(esquema)

    paleta = app.palette()
    assert paleta.color(QPalette.ColorRole.Window).name() == tokens.fondo
    assert paleta.color(QPalette.ColorRole.WindowText).name() == tokens.texto
    assert paleta.color(QPalette.ColorRole.Base).name() == tokens.campo
    assert paleta.color(QPalette.ColorRole.Text).name() == tokens.texto
    assert paleta.color(QPalette.ColorRole.Button).name() == tokens.superficie
    assert paleta.color(QPalette.ColorRole.ButtonText).name() == tokens.texto
    assert paleta.color(QPalette.ColorRole.PlaceholderText).name() == tokens.placeholder
    assert paleta.color(QPalette.ColorRole.Highlight).name() == tokens.seleccion
    assert (
        paleta.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text).name()
        == tokens.texto_deshabilitado
    )


@pytest.mark.parametrize("esquema", tema.ESQUEMAS)
def test_contraste_suficiente(app, esquema: str) -> None:
    tokens = tema.tokens_de(esquema)
    # Texto normal y suave sobre los fondos de ventana, superficie y campo.
    for fondo in (tokens.fondo, tokens.superficie, tokens.campo, tokens.barra_lateral):
        assert contraste(fondo, tokens.texto) >= 4.5, (esquema, fondo, "texto")
        assert contraste(fondo, tokens.texto_suave) >= 4.5, (esquema, fondo, "suave")
        assert contraste(fondo, tokens.texto_deshabilitado) >= 4.0, (esquema, fondo, "disabled")
    # Placeholder y botones.
    assert contraste(tokens.campo, tokens.placeholder) >= 4.0
    assert contraste(tokens.superficie, tokens.texto) >= 4.5
    assert contraste(tokens.acento, tokens.texto_acento) >= 4.5, (esquema, "primario")
    assert contraste(tokens.seleccion, tokens.seleccion_texto) >= 4.5
    assert contraste(tokens.tooltip_fondo, tokens.tooltip_texto) >= 4.5


@pytest.mark.parametrize("esquema", tema.ESQUEMAS)
def test_qss_generado_desde_tokens(app, esquema: str) -> None:
    tema.aplicar_tema(app, esquema)
    tokens = tema.tokens_de(esquema)
    qss = app.styleSheet()
    assert qss, "la aplicación debe tener hoja de estilos"
    # Todos los diálogos (QDialog/QMessageBox) siguen el fondo y texto del tema.
    assert "QMainWindow, QDialog, QMessageBox" in qss
    assert f"background-color: {tokens.fondo};" in qss
    assert f"color: {tokens.texto};" in qss
    # El selector universal ya NO fija color de texto (causa del texto negro).
    bloque_universal = qss.split("}", 1)[0]
    assert "color:" not in bloque_universal, bloque_universal
    # Sin restos de colores hardcodeados del tema claro en modo oscuro.
    if esquema == "oscuro":
        assert "#1b1b1b" not in qss.split("QToolTip")[0]
        assert "background: #ffffff" not in qss


def test_detectar_esquema_por_entorno(app, monkeypatch) -> None:
    monkeypatch.setenv("GONDUO_TEMA", "oscuro")
    assert tema.detectar_esquema(app) == "oscuro"
    monkeypatch.setenv("GONDUO_TEMA", "claro")
    assert tema.detectar_esquema(app) == "claro"


def test_detectar_esquema_sin_forzar(app, monkeypatch) -> None:
    monkeypatch.delenv("GONDUO_TEMA", raising=False)
    assert tema.detectar_esquema(app) in tema.ESQUEMAS


reglas_para = None  # noqa: F841 - marcador para legibilidad


# ----------------------------------------------------------------------
# Diálogos heredan el tema
# ----------------------------------------------------------------------
@pytest.mark.parametrize("esquema", tema.ESQUEMAS)
def test_dialogos_heredan_paleta(app, tmp: Path, esquema: str) -> None:
    tema.aplicar_tema(app, esquema)
    tokens = tema.tokens_de(esquema)

    config = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    config.ensure_dirs()

    for dialogo in (
        DialogoNuevaCuenta(),
        DialogoCuentaMS(config),
        SelectorProveedor([]),
    ):
        paleta = dialogo.palette()
        assert paleta.color(QPalette.ColorRole.Window).name() == tokens.fondo, dialogo
        assert paleta.color(QPalette.ColorRole.WindowText).name() == tokens.texto, dialogo
        assert paleta.color(QPalette.ColorRole.Base).name() == tokens.campo, dialogo
        assert paleta.color(QPalette.ColorRole.Text).name() == tokens.texto, dialogo
        dialogo.deleteLater()


def test_tarjeta_proveedor_tiene_estilo_propio(app) -> None:
    tema.aplicar_tema(app, "oscuro")
    dialogo = DialogoNuevaCuenta()
    from PySide6.QtWidgets import QPushButton

    tarjetas = [
        b for b in dialogo.findChildren(QPushButton) if b.objectName() == "TarjetaProveedor"
    ]
    assert tarjetas, "los proveedores deben ser tarjetas con estilo del tema"
    assert "#TarjetaProveedor" in app.styleSheet()
    # El estilo se aplica por QSS, no por setStyleSheet inline con colores.
    assert all(b.styleSheet() == "" for b in tarjetas)
    dialogo.deleteLater()
