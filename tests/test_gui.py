"""Pruebas de la interfaz gráfica (Qt en modo *offscreen*).

No tocan la red: se usan clientes falsos con respuestas deterministas para
validar el árbol remoto heredado, la tabla Explorer, la barra lateral con
pines, el menú contextual, el selector de proveedor y el cambio en caliente.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt, QThreadPool  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from gonduo.config import AjustesGlobales  # noqa: E402
from gonduo.gui.explorador import (  # noqa: E402
    COL_NAME,
    COL_STATUS,
    ModeloExplorador,
    desempaquetar_remotos,
    empaquetar_remotos,
    encabezados,
)
from gonduo.gui.menu_contexto import ContextoMenu, construir_menu_contexto  # noqa: E402
from gonduo.gui.selector import DialogoNuevaCuenta, SelectorProveedor  # noqa: E402
from gonduo.gui.transferencias import GestorTransferencias  # noqa: E402
from gonduo.gui.ventana import VentanaPrincipal  # noqa: E402
from gonduo.nube.base import LoteCambios  # noqa: E402
from gonduo.perfiles import GestorPerfiles  # noqa: E402
from gonduo.utils import FOLDER_MIME  # noqa: E402


class ClienteFalso:
    """Doble genérico de ``ClienteNube`` con respuestas deterministas."""

    proveedor = "onedrive"
    etiqueta = "OneDrive"
    etiqueta_raiz = "OneDrive"
    algoritmo_hash = "sha1"
    soporta_exportacion = False

    def __init__(self) -> None:
        self.subidos: list[tuple[str, str]] = []
        self.descargados: list[str] = []
        self.borrados: list[str] = []
        self.renombrados: list[tuple[str, str]] = []
        self.carpetas_creadas: list[tuple[str, str]] = []
        self.raiz = "root"

    def raiz_id(self) -> str:
        return self.raiz

    def info_usuario(self) -> dict:
        return {
            "nombre": "Ana",
            "email": "ana@example.com",
            "foto": None,
            "usado": 1024,
            "limite": 2048,
            "proveedor": self.proveedor,
        }

    def listar_hijos(self, parent_id: str):
        from gonduo.nube.base import ArchivoRemoto

        if parent_id == "root":
            return [
                ArchivoRemoto(id="c1", name="Documentos", mime_type=FOLDER_MIME),
                ArchivoRemoto(
                    id="a1",
                    name="informe.docx",
                    mime_type=(
                        "application/vnd.openxmlformats-officedocument."
                        "wordprocessingml.document"
                    ),
                    size=2048,
                    modified_time="2024-05-01T10:00:00Z",
                ),
            ]
        return [
            ArchivoRemoto(
                id="a2", name="dentro.txt", mime_type="text/plain", size=12
            )
        ]

    def obtener(self, file_id: str):
        from gonduo.nube.base import ArchivoRemoto

        if file_id == "a1":
            return ArchivoRemoto(
                id="a1",
                name="informe.docx",
                mime_type="application/octet-stream",
                size=2048,
            )
        return None

    def buscar(self, texto: str, limite: int = 50):
        return []

    def enlaces(self, file_id: str) -> dict[str, str]:
        return {"web": f"https://example.com/{file_id}", "descarga": ""}

    def token_inicial(self) -> str:
        return "inicial"

    def listar_cambios(self, token: str) -> LoteCambios:
        return LoteCambios([], None, None)

    def subir(self, ruta_local, nombre, parent_id, file_id=None, mime=None, progreso=None):
        from gonduo.nube.base import ArchivoRemoto

        if progreso:
            progreso(50, 100)
            progreso(100, 100)
        self.subidos.append((str(ruta_local), parent_id))
        return ArchivoRemoto(id="subido", name=nombre, mime_type=mime or "text/plain")

    def descargar(self, file_id, destino, progreso=None):
        if progreso:
            progreso(100, 100)
        self.descargados.append(str(destino))
        Path(destino).write_bytes(b"datos")

    def descargar_a_fichero(self, file_id, fh, progreso=None):
        fh.write(b"datos")

    def exportar(self, file_id, mime_origen, buffer, progreso=None):
        buffer.write(b"exportado")

    def crear_carpeta(self, nombre: str, parent_id: str) -> str:
        self.carpetas_creadas.append((nombre, parent_id))
        return "nueva-carpeta"

    def renombrar(self, file_id: str, nuevo_nombre: str):
        from gonduo.nube.base import ArchivoRemoto

        self.renombrados.append((file_id, nuevo_nombre))
        return ArchivoRemoto(id=file_id, name=nuevo_nombre, mime_type="text/plain")

    def mover_remoto(self, file_id, nuevo_parent, antiguo_parent=None):
        return self.obtener(file_id)

    def borrar(self, file_id: str, a_papelera: bool = True) -> None:
        self.borrados.append(file_id)


@pytest.fixture(scope="module", autouse=True)
def _idioma_en():
    """Las pruebas de GUI comprueban los textos en inglés."""
    from gonduo import i18n

    i18n.establecer_idioma("en")
    yield
    i18n.establecer_idioma("es")


@pytest.fixture(scope="module")
def app():
    instancia = QApplication.instance() or QApplication([])
    yield instancia


def _bombear(app, vueltas: int = 30) -> None:
    for _ in range(vueltas):
        app.processEvents()
        QThreadPool.globalInstance().waitForDone(10)
        time.sleep(0.005)
    app.processEvents()


def _esperar(app, condicion, timeout: float = 4.0) -> bool:
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        app.processEvents()
        QThreadPool.globalInstance().waitForDone(20)
        if condicion():
            return True
        time.sleep(0.01)
    app.processEvents()
    return bool(condicion())


def _textos_menu(menu) -> list[str]:
    textos: list[str] = []
    for accion in menu.actions():
        if accion.isSeparator():
            continue
        textos.append(accion.text())
        submenu = accion.menu()
        if submenu is not None:
            textos.extend(_textos_menu(submenu))
    return textos


def test_transferencias_subida_y_bajada(app, tmp: Path) -> None:
    cliente = ClienteFalso()
    gestor = GestorTransferencias(cliente)
    _bombear(app, 1)
    assert gestor.cliente is cliente

    origen = tmp / "origen.txt"
    origen.write_text("contenido")

    item = gestor.subir(origen, "root")
    destino = tmp / "bajado.txt"
    item2 = gestor.bajar("a1", "bajado.txt", destino, total=5)
    assert _esperar(app, lambda: item.estado == "hecha" and item2.estado == "hecha")
    assert item in gestor.items()
    assert item2 in gestor.items()


# ----------------------------------------------------------------------
# Tabla Explorer (columnas / estado / drag)
# ----------------------------------------------------------------------
def test_columnas_explorador(app) -> None:
    modelo = ModeloExplorador(None)
    assert modelo.columnCount() == 5
    cabeceras = [
        modelo.headerData(i, Qt.Orientation.Horizontal) for i in range(5)
    ]
    assert cabeceras == ["Name", "Status", "Date modified", "Type", "Size"]
    assert tuple(cabeceras) == encabezados()


def test_explorador_remoto_estado_y_drag(app) -> None:
    from gonduo.nube.base import ArchivoRemoto

    modelo = ModeloExplorador(None)
    archivos = [
        ArchivoRemoto(id="c1", name="2024", mime_type=FOLDER_MIME),
        ArchivoRemoto(
            id="a1",
            name="acta.docx",
            mime_type="application/octet-stream",
            size=4096,
            modified_time="2024-05-01T10:00:00Z",
        ),
    ]
    modelo.establecer_remotos(archivos, "root", "OneDrive")
    assert modelo.rowCount() == 2
    assert modelo.data(modelo.index(0, COL_NAME)) == "2024"
    assert modelo.data(modelo.index(0, 3)) == "File folder"
    assert modelo.data(modelo.index(1, 3)) == "DOCX File"
    assert modelo.data(modelo.index(1, 4)) == "4.0 KB"
    assert modelo.data(modelo.index(1, COL_STATUS)) == "Online-only"

    mime = empaquetar_remotos([modelo.index(1, 0)], modelo)
    paquete = desempaquetar_remotos(mime)
    assert paquete[0]["id"] == "a1"
    assert paquete[0]["nombre"] == "acta.docx"


def test_explorador_local(app, tmp: Path) -> None:
    (tmp / "docs").mkdir()
    (tmp / "nota.md").write_text("hola")
    modelo = ModeloExplorador(None)
    modelo.establecer_locales(tmp)
    nombres = [modelo.data(modelo.index(i, COL_NAME)) for i in range(modelo.rowCount())]
    assert nombres == ["docs", "nota.md"]
    assert modelo.data(modelo.index(0, 3)) == "File folder"


# ----------------------------------------------------------------------
# Menú contextual
# ----------------------------------------------------------------------
def test_menu_contexto_nube_completo(app) -> None:
    ctx = ContextoMenu(
        hay_seleccion=True,
        es_documento_oficina=True,
        en_nube=True,
        puede_liberar=True,
        nombre="acta.docx",
    )
    menu = construir_menu_contexto(None, ctx)
    textos = _textos_menu(menu)
    for esperado in (
        "View",
        "Sort by",
        "Refresh",
        "Open",
        "Open with ONLYOFFICE",
        "View online",
        "Always keep on this device",
        "Free up space",
        "New",
        "Folder",
        "Rename",
        "Trash",
        "Properties",
        "Settings",
    ):
        assert esperado in textos, esperado

    acciones = {a.text(): a for a in menu.actions() if not a.isSeparator()}
    assert acciones["Always keep on this device"].isCheckable()
    assert acciones["Free up space"].isEnabled()


def test_menu_contexto_sin_seleccion(app) -> None:
    menu = construir_menu_contexto(None, ContextoMenu(en_nube=True))
    textos = _textos_menu(menu)
    assert "Refresh" in textos and "Settings" in textos and "New" in textos
    assert "Open with ONLYOFFICE" not in textos
    acciones = {a.text(): a for a in menu.actions() if not a.isSeparator()}
    assert acciones["Properties"].isEnabled() is False
    assert acciones["Open"].isEnabled() is False


def test_menu_contexto_muestra_logo_proveedor(app) -> None:
    from gonduo.gui.recursos import icono_proveedor

    ctx = ContextoMenu(
        hay_seleccion=True,
        en_nube=True,
        icono_proveedor=icono_proveedor("onedrive"),
    )
    menu = construir_menu_contexto(None, ctx)
    acciones = {a.text(): a for a in menu.actions() if not a.isSeparator()}
    assert acciones["View online"].icon().isNull() is False


def test_icono_gonduo_y_logos_proveedor(app) -> None:
    from gonduo.gui.recursos import (
        icono_gonduo,
        icono_google,
        icono_onedrive,
        icono_proveedor,
    )

    assert icono_gonduo(64).isNull() is False
    assert icono_google(64).isNull() is False
    assert icono_onedrive(64).isNull() is False
    assert icono_proveedor("google").isNull() is False
    assert icono_proveedor("onedrive").isNull() is False


# ----------------------------------------------------------------------
# Selector de proveedor
# ----------------------------------------------------------------------
def test_selector_proveedor(app, tmp: Path) -> None:
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    p1 = gestor.crear("google", etiqueta="Ana", cuenta="ana@gmail.com")
    p2 = gestor.crear("onedrive", etiqueta="Ana MS", cuenta="ana@outlook.com")

    selector = SelectorProveedor([p1, p2])
    assert selector.lista.count() == 2
    assert selector.seleccionar(p2.id) is True
    selector.accept()
    assert selector.perfil_elegido().id == p2.id
    assert selector.pidio_anadir() is False

    selector2 = SelectorProveedor([p1, p2])
    selector2._pedir_anadir()
    assert selector2.pidio_anadir() is True

    nuevo = DialogoNuevaCuenta()
    assert nuevo.proveedor_elegido() is None
    nuevo._elegir("onedrive")
    assert nuevo.proveedor_elegido() == "onedrive"


# ----------------------------------------------------------------------
# Diálogos de conexión: lenguaje claro, ayuda y texto copiable
# ----------------------------------------------------------------------
def test_onedrive_dialogo_es_claro_y_copiable(app, tmp: Path) -> None:
    from gonduo import i18n
    from gonduo.config import Config
    from gonduo.gui.dialogos import (
        AYUDA_ONEDRIVE,
        REDIRECT_LOCAL,
        TEXTO_PARA_AZURE,
        DialogoCuentaMS,
        normalizar_client_id,
        parece_client_id,
    )

    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    i18n.establecer_idioma("es")
    dialogo = DialogoCuentaMS(cfg)

    # Título en español y sin jerga en la explicación principal.
    assert dialogo.windowTitle() == "Conectar con OneDrive"
    texto_visible = dialogo.aviso.text() + " " + dialogo.lbl_estado.text()
    assert "Outlook" in dialogo.aviso.text()
    assert "contraseña" in dialogo.aviso.text()
    assert "¿Cómo lo consigo?" in dialogo.aviso.text()
    # La dirección de redirección no se muestra en la explicación principal;
    # solo dentro de la ayuda paso a paso.
    assert REDIRECT_LOCAL not in texto_visible
    assert REDIRECT_LOCAL in AYUDA_ONEDRIVE

    # Todos los textos importantes son seleccionables/copiables.
    bandera = Qt.TextInteractionFlag.TextSelectableByMouse
    for etiqueta in (dialogo.aviso, dialogo.lbl_estado):
        assert etiqueta.textInteractionFlags() & bandera, etiqueta.text()
    for hijo in dialogo.findChildren(QLabel):
        if hijo.text().startswith("Gonduo te pedirá permiso"):
            assert hijo.textInteractionFlags() & bandera

    # Ayuda desplegable: pasos en lenguaje llano (sin jerga de loopback/portal).
    assert dialogo.panel_ayuda.isHidden() is True
    assert dialogo.btn_copiar_manifiesto.isHidden() is True
    dialogo.btn_ayuda.click()
    assert dialogo.btn_copiar_manifiesto.isHidden() is False
    assert dialogo.panel_ayuda.isHidden() is False
    assert dialogo.panel_ayuda.isReadOnly() is True
    texto_ayuda = dialogo.panel_ayuda.toPlainText()
    assert "Registros de aplicaciones" in texto_ayuda
    assert "Manifiesto" in texto_ayuda
    # El manifiesto real de Entra usa publicClient.redirectUris.
    assert "publicClient" in texto_ayuda
    assert "redirectUris" in texto_ayuda
    assert REDIRECT_LOCAL in texto_ayuda
    assert "Permitir flujos de clientes públicos" in texto_ayuda
    # Explica qué hace el botón de copiar y que no modifica nada en Azure.
    assert "Copiar texto para pegar en Azure" in texto_ayuda
    assert "solo copia un texto" in texto_ayuda
    assert "Ctrl+V" in texto_ayuda
    # Sin jerga técnica en la ayuda visible al usuario.
    assert "Debe ser un URI válido" not in texto_ayuda
    assert "loopback" not in texto_ayuda.lower()
    assert "replyUrlsWithType" not in texto_ayuda
    dialogo.btn_ayuda.click()
    assert dialogo.panel_ayuda.isHidden() is True
    assert dialogo.btn_copiar_manifiesto.isHidden() is True

    # El panel de ayuda es texto seleccionable (QTextBrowser).
    assert (
        dialogo.panel_ayuda.textInteractionFlags()
        & Qt.TextInteractionFlag.TextSelectableByMouse
    )

    # El botón dice claramente qué hace y qué hay que hacer después.
    assert dialogo.btn_copiar_manifiesto.text() == "Copiar texto para pegar en Azure"
    assert "Ctrl+V" in dialogo.btn_copiar_manifiesto.toolTip()
    # Si la ayuda está cerrada, al pulsar «Copiar» se abre para ver el paso 5.
    assert dialogo.panel_ayuda.isHidden() is True
    dialogo.btn_copiar_manifiesto.click()
    assert dialogo.panel_ayuda.isHidden() is False
    assert dialogo.btn_copiar_manifiesto.isHidden() is False
    portapapeles = QApplication.clipboard()
    assert portapapeles.text() == TEXTO_PARA_AZURE
    assert portapapeles.text() == f'["{REDIRECT_LOCAL}"]'
    assert "Texto copiado" in dialogo.lbl_estado.text()
    assert "Manifiesto" in dialogo.lbl_estado.text()
    assert "Ctrl+V" in dialogo.lbl_estado.text()
    assert "paso 5" in dialogo.lbl_estado.text()
    assert "paso 5" in dialogo.lbl_estado.text()

    # Validación con mensajes claros.
    assert normalizar_client_id("  <abc>  ") == "abc"
    assert parece_client_id("00000000-0000-0000-0000-000000000000") is True
    assert parece_client_id("mi-correo@outlook.com") is False
    assert parece_client_id("") is False

    dialogo.txt_client_id.setText("")
    assert dialogo._guardar_client_id() is False
    assert "Falta el ID" in dialogo.lbl_estado.text()

    dialogo.txt_client_id.setText("mi-correo@outlook.com")
    assert dialogo._guardar_client_id() is False
    assert "no parece correcto" in dialogo.lbl_estado.text()
    assert not cfg.credentials_file.exists()

    dialogo.txt_client_id.setText("  12345678-1234-1234-1234-123456789012 ")
    assert dialogo._guardar_client_id() is True
    guardado = cfg.credentials_file.read_text(encoding="utf-8")
    assert "12345678-1234-1234-1234-123456789012" in guardado
    dialogo.deleteLater()
    i18n.establecer_idioma("en")


def test_google_dialogo_texto_copiable_y_ayuda(app, tmp: Path) -> None:
    from gonduo.config import Config
    from gonduo.gui.dialogos import AYUDA_GOOGLE, DialogoCuenta

    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    dialogo = DialogoCuenta(cfg)

    # La ruta del archivo de Google se puede seleccionar y copiar.
    bandera = Qt.TextInteractionFlag.TextSelectableByMouse
    assert dialogo.aviso_cliente.textInteractionFlags() & bandera
    assert dialogo.txt_ruta_cliente.isReadOnly() is True
    dialogo.btn_copiar_ruta.click()
    assert QApplication.clipboard().text() == str(cfg.credentials_file)

    # Ayuda paso a paso con QTextBrowser seleccionable.
    assert "Google Drive API" in AYUDA_GOOGLE
    assert dialogo.panel_ayuda.isHidden() is True
    dialogo.btn_ayuda_google.click()
    assert dialogo.panel_ayuda.isHidden() is False
    texto = dialogo.panel_ayuda.toPlainText()
    assert "Pantalla de consentimiento" in texto
    # Flujo actual de Google Auth Platform (consola nueva).
    assert "Google Auth Platform" in texto
    assert "Usuarios de prueba" in texto
    assert "Clientes" in texto
    assert "+ Crear cliente" in texto
    assert "App de escritorio" in texto
    assert "Descargar JSON" in texto
    # El secreto solo se enseña una vez: hay que descargarlo en el acto.
    assert "solo enseña el secreto una vez" in texto
    dialogo.deleteLater()


def test_asistente_google_conserva_paso_y_json_al_escribir_alias(
    app, tmp: Path, monkeypatch
) -> None:
    """Escribir el alias letra a letra no debe retroceder ni pedir el JSON."""
    import json

    from PySide6.QtTest import QTest

    from gonduo import i18n
    from gonduo.config import Config
    from gonduo.gui import dialogos
    from gonduo.gui.dialogos import DialogoCuenta

    i18n.establecer_idioma("es")
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    dialogo = DialogoCuenta(cfg, gestor=gestor, proveedor="google")
    dialogo.show()
    _bombear(app, 2)

    # Al abrir: solo se pide el archivo (sin alias ni botón activo).
    assert dialogo.grupo_siguientes.isHidden() is True
    assert dialogo.aviso_cliente.isHidden() is False
    assert dialogo.btn_conectar.isEnabled() is False

    # El usuario elige el JSON descargado con el selector de archivos.
    origen = tmp / "client_secret_loquesea.json"
    origen.write_text(
        json.dumps({"installed": {"client_id": "x", "client_secret": "y"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        dialogos.QFileDialog,
        "getOpenFileName",
        lambda *_a, **_k: (str(origen), ""),
    )
    dialogo.boton_cliente.click()
    _bombear(app, 2)
    assert dialogo.grupo_siguientes.isHidden() is False
    assert dialogo.aviso_cliente.isHidden() is True
    assert dialogo.txt_ruta_cliente.isHidden() is True
    assert Path(cfg.credentials_file).exists()
    # Sin alias aún no se puede continuar.
    assert dialogo.btn_conectar.isEnabled() is False

    # Tecleo secuencial: cada letra actualiza la vista previa sin retroceder.
    for prefijo in ("c", "cm", "cma"):
        QTest.keyClicks(dialogo.txt_alias, prefijo[-1])
        _bombear(app, 2)
        assert dialogo.txt_alias.text() == prefijo
        assert dialogo.grupo_siguientes.isHidden() is False, prefijo
        assert dialogo.aviso_cliente.isHidden() is True, prefijo
        assert dialogo.txt_ruta_cliente.isHidden() is True, prefijo
        assert dialogo.btn_conectar.isEnabled() is True, prefijo
        assert prefijo in dialogo.lbl_espejo.text(), dialogo.lbl_espejo.text()
        # El JSON elegido sigue en su sitio y la config no se movió a medias.
        assert Path(cfg.credentials_file).exists()
        assert dialogo.config.credentials_file == cfg.credentials_file

    # Borrar el nombre vuelve a desactivar el botón, pero sin perder el paso.
    dialogo.txt_alias.clear()
    _bombear(app, 2)
    assert dialogo.grupo_siguientes.isHidden() is False
    assert dialogo.btn_conectar.isEnabled() is False
    assert "escribe un nombre" in dialogo.lbl_espejo.text()

    # Un alias ya usado se avisa en vivo y desactiva «Continuar», sin resetear.
    gestor.crear("google", etiqueta="ocupado", alias="ocupado")
    QTest.keyClicks(dialogo.txt_alias, "ocupado")
    _bombear(app, 2)
    assert dialogo.grupo_siguientes.isHidden() is False
    assert "No disponible" in dialogo.lbl_espejo.text()
    assert dialogo.btn_conectar.isEnabled() is False

    # Al continuar se reubica el perfil y el JSON viaja a su carpeta definitiva.
    dialogo.txt_alias.clear()
    QTest.keyClicks(dialogo.txt_alias, "cma")
    _bombear(app, 2)
    assert dialogo._preparar_perfil("cma") is True
    destino = gestor.ruta_perfil("google-cma") / "config" / "credentials.json"
    assert Path(dialogo.config.credentials_file) == destino
    assert destino.exists()
    assert json.loads(destino.read_text(encoding="utf-8"))["installed"][
        "client_id"
    ] == "x"
    assert Path(dialogo.config.sync_folder) == gestor.carpeta_espejo(
        "google", "cma"
    )

    dialogo.deleteLater()
    i18n.establecer_idioma("en")


def test_asistente_google_oauth_fallido_no_deja_huerfano(
    app, tmp: Path, monkeypatch
) -> None:
    """Un OAuth cancelado/fallido no crea el perfil ni bloquea el alias."""
    import json

    from PySide6.QtWidgets import QDialog

    from gonduo import auth, i18n
    from gonduo.config import Config
    from gonduo.gui import dialogos
    from gonduo.gui.dialogos import DialogoCuenta

    i18n.establecer_idioma("es")
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    dialogo = DialogoCuenta(cfg, gestor=gestor, proveedor="google")
    dialogo.show()
    _bombear(app, 2)

    origen = tmp / "client_secret_x.json"
    origen.write_text(
        json.dumps({"installed": {"client_id": "x", "client_secret": "y"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        dialogos.QFileDialog,
        "getOpenFileName",
        lambda *_a, **_k: (str(origen), ""),
    )
    dialogo.boton_cliente.click()
    _bombear(app, 2)
    dialogo.txt_alias.setText("ana")
    _bombear(app, 2)

    def _falla(*_a, **_k):
        raise auth.AutorizacionCancelada("Autorización cancelada por el usuario.")

    monkeypatch.setattr(auth, "autenticar_interactivo", _falla)

    dialogo._conectar()
    # El botón vuelve a habilitarse tras el fallo y no se acepta el diálogo.
    assert _esperar(app, lambda: dialogo.btn_conectar.isEnabled())
    assert dialogo._creds is None
    assert dialogo.result() != QDialog.DialogCode.Accepted
    # No queda ni directorio ni registro para el alias: se puede reintentar.
    assert not gestor.ruta_perfil("google-ana").exists()
    assert gestor.alias_en_uso("google", "ana") is None

    dialogo.deleteLater()
    i18n.establecer_idioma("en")


def test_asistente_google_alta_exitosa_instala_token_y_aparece(
    app, tmp: Path, monkeypatch
) -> None:
    """OAuth correcto instala credenciales + token y el perfil aparece."""
    import json

    from PySide6.QtWidgets import QDialog

    from gonduo import auth, i18n
    from gonduo.config import Config
    from gonduo.gui import dialogos
    from gonduo.gui.dialogos import DialogoCuenta

    i18n.establecer_idioma("es")
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    dialogo = DialogoCuenta(cfg, gestor=gestor, proveedor="google")
    dialogo.show()
    _bombear(app, 2)

    origen = tmp / "client_secret_x.json"
    origen.write_text(
        json.dumps({"installed": {"client_id": "x", "client_secret": "y"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        dialogos.QFileDialog,
        "getOpenFileName",
        lambda *_a, **_k: (str(origen), ""),
    )
    dialogo.boton_cliente.click()
    _bombear(app, 2)
    dialogo.txt_alias.setText("ana")
    _bombear(app, 2)

    def _token_ok(config, **_k):
        # Simula _guardar_token: escribe el token en la ruta provisional.
        Path(config.token_file).parent.mkdir(parents=True, exist_ok=True)
        Path(config.token_file).write_text(
            json.dumps({"token": "x", "refresh_token": "r"}), encoding="utf-8"
        )

        class _Creds:  # credenciales falsas
            pass

        return _Creds()

    monkeypatch.setattr(auth, "autenticar_interactivo", _token_ok)

    dialogo._conectar()
    assert _esperar(app, lambda: dialogo.result() == QDialog.DialogCode.Accepted)
    assert dialogo._creds is not None

    # Instalado en el perfil definitivo con credenciales + token.
    destino = gestor.ruta_perfil("google-ana") / "config"
    assert (destino / "credentials.json").exists()
    assert (destino / "token.json").exists()
    assert dialogo.config.token_file == destino / "token.json"

    # Registro del perfil (como hace conectar_nueva_cuenta) → aparece.
    perfil = gestor.crear("google", etiqueta="ana", alias="ana")
    assert perfil.id == "google-ana"
    assert gestor.token_presente(perfil) is True
    assert [p.id for p in gestor.perfiles_sincronizados()] == ["google-ana"]

    dialogo.deleteLater()
    i18n.establecer_idioma("en")


def test_asistente_google_limpia_huerfano_para_reintentar(
    app, tmp: Path
) -> None:
    """Un intento anterior sin token se limpia y deja el alias libre."""
    from gonduo import i18n
    from gonduo.config import Config
    from gonduo.gui.dialogos import DialogoCuenta

    i18n.establecer_idioma("es")
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil = gestor.crear("google", etiqueta="ana", alias="ana")
    assert gestor.token_presente(perfil) is False

    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    dialogo = DialogoCuenta(cfg, gestor=gestor, proveedor="google")

    # Perfil registrado sin token → se limpia y el alias queda libre.
    assert dialogo._limpiar_intento_previo("ana") is True
    assert gestor.obtener("google-ana") is None
    assert gestor.alias_en_uso("google", "ana") is None

    # Una cuenta con token válido NO se limpia.
    p2 = gestor.crear("google", etiqueta="ana", alias="ana")
    config_dir = gestor.ruta_perfil(p2.id) / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "token.json").write_text("{}", encoding="utf-8")
    assert dialogo._limpiar_intento_previo("ana") is False
    assert gestor.obtener("google-ana") is not None

    dialogo.deleteLater()
    i18n.establecer_idioma("en")


# ----------------------------------------------------------------------
# Ventana principal (réplica Explorer) y cambio en caliente
# ----------------------------------------------------------------------
def _crear_ventana(app, tmp: Path, perfil, pins: list[Path] | None = None):
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    ajustes = AjustesGlobales(
        pines=[str(p) for p in (pins or [])],
        vista_iconos="detalles",
    )
    ventana = VentanaPrincipal(
        gestor, perfil, ajustes, ruta_ajustes=tmp / "ajustes.json"
    )
    return ventana


def test_ventana_layout_inicial_y_navegacion(app, tmp: Path) -> None:
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil = gestor.crear("onedrive", etiqueta="Ana", cuenta="ana@example.com")
    docs = tmp / "Documentos"
    docs.mkdir()
    (docs / "nota.txt").write_text("contenido")

    ventana = _crear_ventana(app, tmp, perfil, pins=[docs])
    ventana.show()
    _bombear(app, 5)

    # Barra lateral: secciones, pines y nodos.
    etiquetas = [
        w.text()
        for w in ventana.barra_lateral.findChildren(QLabel)
        if w.objectName() == "SeccionLateral"
    ]
    assert "Quick access" in etiquetas
    assert "Cloud Accounts" in etiquetas
    assert "This PC" in etiquetas
    assert len(ventana.barra_lateral._filas_pin) == 1
    fila_pin = next(iter(ventana.barra_lateral._filas_pin.values()))
    assert fila_pin.btn_pin.isVisible() or fila_pin.btn_pin.isEnabled()
    assert ventana.barra_lateral.btn_red.text() == "Network"
    assert ventana.barra_lateral.btn_proveedor.text() == "OneDrive"

    # La actividad está oculta al arrancar.
    assert ventana.dock_actividad.isVisible() is False

    # Conectar un cliente falso y esperar la carga de la raíz remota.
    cliente = ClienteFalso()
    ventana.activar_con_cliente(
        perfil, cliente, raiz_id="root", info=cliente.info_usuario()
    )
    sesion = ventana.sesion
    assert _esperar(app, lambda: sesion.modelo.rowCount() == 2)
    assert ventana.tabla.model() is sesion.proxy
    assert ventana.lbl_ruta.text().startswith("OneDrive")
    modelo = sesion.modelo
    assert modelo.headerData(0, Qt.Orientation.Horizontal) == "Name"
    assert modelo.headerData(1, Qt.Orientation.Horizontal) == "Status"

    # Navegar a una carpeta remota (doble clic programático).
    entrada_carpeta = modelo.entrada_de_fila(0)
    assert entrada_carpeta.nombre == "Documentos"
    ventana._abrir_entrada(entrada_carpeta)
    assert _esperar(app, lambda: sesion.modelo.rowCount() == 1)
    assert "Documentos" in ventana.lbl_ruta.text()
    assert sesion.modelo.entrada_de_fila(0).nombre == "dentro.txt"

    # Alt+← vuelve a la raíz.
    ventana._atras()
    assert _esperar(app, lambda: sesion.modelo.rowCount() == 2)
    assert ventana.lbl_ruta.text() == "OneDrive"

    # Navegar a una carpeta local anclada.
    ventana._navegar_local(docs)
    assert sesion.modelo.modo == "local"
    assert sesion.modelo.rowCount() == 1
    assert sesion.modelo.entrada_de_fila(0).nombre == "nota.txt"

    # Nodo Network.
    ventana._mostrar_red()
    assert ventana.lbl_ruta.text() == "Network"

    # Actividad: el botón de la barra inferior muestra/oculta el dock.
    ventana._alternar_actividad()
    assert ventana.dock_actividad.isVisible() is True
    ventana._alternar_actividad()
    assert ventana.dock_actividad.isVisible() is False

    ventana.close()
    _bombear(app, 5)


def test_menu_contexto_ventana_incluye_onlyoffice(app, tmp: Path) -> None:
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil = gestor.crear("onedrive", etiqueta="Ana")
    ventana = _crear_ventana(app, tmp, perfil)
    cliente = ClienteFalso()
    ventana.activar_con_cliente(perfil, cliente, raiz_id="root")
    sesion = ventana.sesion
    assert _esperar(app, lambda: sesion.modelo.rowCount() == 2)

    entrada_doc = sesion.modelo.entrada_de_fila(1)
    assert entrada_doc.nombre == "informe.docx"
    ctx = ventana._construir_contexto(entrada_doc)
    textos = _textos_menu(construir_menu_contexto(ventana, ctx))
    assert any(texto.startswith("Open with ") for texto in textos), textos
    for esperado in (
        "View online",
        "Always keep on this device",
        "Free up space",
        "Rename",
        "Trash",
        "Properties",
    ):
        assert esperado in textos, esperado

    ventana.close()
    _bombear(app, 5)


def test_arranque_directo_con_un_perfil(app, tmp: Path) -> None:
    from gonduo.gui.app import elegir_perfil_inicial

    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil = gestor.crear("onedrive", etiqueta="Ana")
    config = gestor.config_de(perfil)
    config.ensure_dirs()
    config.token_file.write_text("{}", encoding="utf-8")

    assert elegir_perfil_inicial(gestor).id == perfil.id


def test_cambio_de_proveedor_en_caliente(app, tmp: Path) -> None:
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil_google = gestor.crear("google", etiqueta="Ana Google", cuenta="a@gmail.com")
    perfil_ms = gestor.crear("onedrive", etiqueta="Ana MS", cuenta="a@outlook.com")
    ventana = _crear_ventana(app, tmp, perfil_google)

    cliente_google = ClienteFalso()
    cliente_google.proveedor = "google"
    cliente_google.etiqueta = "Google Drive"
    cliente_google.etiqueta_raiz = "Mi unidad"
    ventana.activar_con_cliente(perfil_google, cliente_google, raiz_id="root")
    primera = ventana.sesion
    assert _esperar(app, lambda: primera.modelo.rowCount() == 2)
    assert ventana.btn_proveedor.text() == "Google Drive"

    # Activar la segunda cuenta y luego alternar en caliente.
    cliente_ms = ClienteFalso()
    ventana.activar_con_cliente(perfil_ms, cliente_ms, raiz_id="root")
    segunda = ventana.sesion
    assert _esperar(app, lambda: segunda.modelo.rowCount() == 2)
    assert ventana.sesion.perfil.id == perfil_ms.id

    ventana._cambiar_perfil(perfil_google.id)
    assert ventana.sesion.perfil.id == perfil_google.id
    assert ventana.btn_proveedor.text() == "Google Drive"
    # Ambas sesiones (y sus colas/modelos) siguen vivas y separadas.
    assert set(ventana.sesiones) == {perfil_google.id, perfil_ms.id}
    assert ventana.sesiones[perfil_google.id].gestor is not ventana.sesiones[perfil_ms.id].gestor
    assert ventana.sesiones[perfil_google.id].db is not ventana.sesiones[perfil_ms.id].db
    assert ventana.tabla.model() is primera.proxy

    ventana._cambiar_perfil(perfil_ms.id)
    assert ventana.sesion.perfil.id == perfil_ms.id
    assert ventana.tabla.model() is segunda.proxy
    assert ventana.btn_proveedor.text() == "OneDrive"

    # El menú de proveedor lista ambas cuentas.
    menu = ventana._construir_menu_proveedor()
    ids = [a.data() for a in menu.actions() if a.data()]
    assert set(ids) == {perfil_google.id, perfil_ms.id}

    ventana.close()
    _bombear(app, 5)


# ----------------------------------------------------------------------
# Migas clicables, cierre a bandeja y asistente con alias
# ----------------------------------------------------------------------
def test_migas_clicables_navegan(app, tmp: Path) -> None:
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil = gestor.crear("onedrive", etiqueta="Ana", cuenta="ana@example.com")
    ventana = _crear_ventana(app, tmp, perfil)
    ventana.show()
    _bombear(app, 3)
    cliente = ClienteFalso()
    ventana.activar_con_cliente(perfil, cliente, raiz_id="root")
    sesion = ventana.sesion
    assert _esperar(app, lambda: sesion.modelo.rowCount() == 2)
    assert ventana.barra_migas.segmentos() == ["OneDrive"]

    # Entrar en Documentos → dos segmentos clicables.
    entrada_carpeta = sesion.modelo.entrada_de_fila(0)
    ventana._abrir_entrada(entrada_carpeta)
    assert _esperar(app, lambda: sesion.modelo.rowCount() == 1)
    assert ventana.barra_migas.segmentos() == ["OneDrive", "Documentos"]

    # Pulsar el primer segmento vuelve a la raíz.
    botones = ventana.barra_migas.botones()
    assert len(botones) == 2
    botones[0].click()
    assert _esperar(app, lambda: sesion.modelo.rowCount() == 2)
    assert ventana.barra_migas.segmentos() == ["OneDrive"]

    # Edición manual de ruta (Ctrl+L) y vuelta a las migas.
    ventana._editar_ruta()
    assert ventana.lbl_ruta.isVisible() is True
    assert ventana.barra_migas.isVisible() is False
    ventana.lbl_ruta.setText("OneDrive")
    ventana._ir_a_ruta_escrita()
    assert ventana.barra_migas.isVisible() is True
    assert ventana.lbl_ruta.isVisible() is False

    ventana.close()
    _bombear(app, 5)


def test_cerrar_minimiza_a_la_bandeja(app, tmp: Path) -> None:
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil = gestor.crear("onedrive", etiqueta="Ana")
    ventana = _crear_ventana(app, tmp, perfil)
    ventana.show()
    _bombear(app, 3)
    ventana._crear_bandeja(forzar=True)
    assert ventana.bandeja is not None
    textos = _textos_menu(ventana.bandeja.contextMenu())
    for esperado in (
        "Show / restore",
        "Pause / resume sync",
        "Switch account",
        "Quit completely",
    ):
        assert esperado in textos, esperado

    # Cerrar oculta la ventana pero no termina el proceso.
    ventana.close()
    _bombear(app, 3)
    assert ventana.isVisible() is False
    assert ventana._saliendo is False

    # «Mostrar / restaurar» la vuelve a mostrar.
    ventana._mostrar_desde_bandeja()
    _bombear(app, 3)
    assert ventana.isVisible() is True

    # Salir por completo sí la cierra y marca la salida.
    ventana._salir_completo()
    _bombear(app, 3)
    assert ventana._saliendo is True
    assert ventana.sesiones == {}


def test_asistente_oculta_guia_al_escribir_id_y_pide_alias(app, tmp: Path) -> None:
    from gonduo import i18n
    from gonduo.config import Config
    from gonduo.gui.dialogos import DialogoCuentaMS

    i18n.establecer_idioma("es")
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.ensure_dirs()
    dialogo = DialogoCuentaMS(cfg, gestor=gestor, proveedor="onedrive")
    dialogo.show()
    _bombear(app, 2)

    # Al abrir la guía se ve; los «siguientes pasos» aún no.
    assert dialogo.grupo_siguientes.isHidden() is True
    dialogo.btn_ayuda.click()
    assert dialogo.panel_ayuda.isHidden() is False

    # Al escribir el ID se colapsa la guía y aparecen los siguientes pasos.
    dialogo.txt_client_id.setText("12345678-1234-1234-1234-123456789012")
    _bombear(app, 2)
    assert dialogo.panel_ayuda.isHidden() is True
    assert dialogo.grupo_siguientes.isHidden() is False

    # El alias define la carpeta espejo (sin sufijos numéricos).
    dialogo.txt_alias.setText("ana-personal")
    _bombear(app, 2)
    assert "ana-personal" in dialogo.lbl_espejo.text()
    assert Path(dialogo.config.sync_folder).name == "ana-personal"
    assert dialogo.config.credentials_file == (
        gestor.ruta_perfil("onedrive-ana-personal") / "config" / "credentials.json"
    )

    # Si el alias ya está en uso se avisa y no se puede continuar con él.
    gestor.crear("onedrive", etiqueta="ana-personal", alias="ana-personal")
    dialogo.txt_alias.setText("ana-trabajo")
    dialogo.txt_alias.setText("ana-personal")
    _bombear(app, 2)
    assert "No disponible" in dialogo.lbl_espejo.text()
    dialogo.deleteLater()
    i18n.establecer_idioma("en")


# ----------------------------------------------------------------------
# Cambio en caliente entre cuentas (ida y vuelta) y gestión de cuentas
# ----------------------------------------------------------------------
def _dos_cuentas(gestor, tmp: Path):
    perfil_google = gestor.crear(
        "google", etiqueta="ana", cuenta="c@gmail.com", alias="ana"
    )
    perfil_ms = gestor.crear(
        "onedrive", etiqueta="Carlos", cuenta="c@outlook.com", alias="Carlos"
    )
    return perfil_google, perfil_ms


def _clientes_falsos(ventana, app, perfil_google, perfil_ms):
    cliente_google = ClienteFalso()
    cliente_google.proveedor = "google"
    cliente_google.etiqueta = "Google Drive"
    cliente_google.etiqueta_raiz = "Mi unidad"
    ventana.activar_con_cliente(perfil_google, cliente_google, raiz_id="root")
    sg = ventana.sesiones[perfil_google.id]
    assert _esperar(app, lambda: sg.modelo.rowCount() == 2)

    cliente_ms = ClienteFalso()
    ventana.activar_con_cliente(perfil_ms, cliente_ms, raiz_id="root")
    sm = ventana.sesiones[perfil_ms.id]
    assert _esperar(app, lambda: sm.modelo.rowCount() == 2)
    return sg, sm


def test_cambio_google_onedrive_google_por_menu_y_lateral(app, tmp: Path) -> None:
    """Google → OneDrive → Google (y vuelta) no bloquea ni deja la vista vieja."""
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil_google, perfil_ms = _dos_cuentas(gestor, tmp)
    ventana = _crear_ventana(app, tmp, perfil_google)
    ventana.show()
    _bombear(app, 3)
    sg, sm = _clientes_falsos(ventana, app, perfil_google, perfil_ms)

    # Arranca en Google Drive con su lista cargada.
    ventana.activar_perfil(perfil_google.id)
    _bombear(app, 3)
    assert ventana.sesion.perfil.id == perfil_google.id
    assert ventana.tabla.model() is sg.proxy
    assert ventana.barra_migas.segmentos() == ["Mi unidad"]

    # La barra lateral lista las dos cuentas y marca la activa.
    pares = dict(ventana.barra_lateral._pares_cuenta)
    assert set(pares) == {perfil_google.id, perfil_ms.id}
    assert pares[perfil_google.id].isChecked() is True or (
        pares[perfil_google.id].property("seleccionado") is True
    )

    # 1) Ir a OneDrive desde el desplegable superior (acción del menú).
    menu = ventana._construir_menu_proveedor()
    accion_ms = next(a for a in menu.actions() if a.data() == perfil_ms.id)
    accion_ms.trigger()
    _bombear(app, 3)
    assert ventana.sesion.perfil.id == perfil_ms.id
    assert ventana.tabla.model() is sm.proxy
    assert ventana.tabla.isVisible() is True
    assert ventana.sesion.modelo.rowCount() == 2
    assert ventana.btn_proveedor.text() == "OneDrive"
    assert ventana.barra_migas.segmentos() == ["OneDrive"]
    assert ventana.barra_lateral._pares_cuenta[1][1].property("seleccionado") is True

    # 2) Volver a Google Drive desde la barra lateral (clic real en la fila).
    pares = dict(ventana.barra_lateral._pares_cuenta)
    pares[perfil_google.id].click()
    _bombear(app, 3)
    assert ventana.sesion.perfil.id == perfil_google.id
    assert ventana.tabla.model() is sg.proxy
    assert ventana.tabla.isVisible() is True
    assert ventana.sesion.modelo.rowCount() == 2
    assert ventana.btn_proveedor.text() == "Google Drive"
    assert ventana.barra_migas.segmentos() == ["Mi unidad"]
    assert ventana.tabla.model().rowCount() == 2
    assert (
        dict(ventana.barra_lateral._pares_cuenta)[perfil_google.id].property(
            "seleccionado"
        )
        is True
    )

    # 3) Y otra vez a OneDrive (desde la barra lateral) y a Google (menú).
    dict(ventana.barra_lateral._pares_cuenta)[perfil_ms.id].click()
    _bombear(app, 3)
    assert ventana.sesion.perfil.id == perfil_ms.id
    assert ventana.barra_migas.segmentos() == ["OneDrive"]
    menu = ventana._construir_menu_proveedor()
    next(a for a in menu.actions() if a.data() == perfil_google.id).trigger()
    _bombear(app, 3)
    assert ventana.sesion.perfil.id == perfil_google.id
    assert ventana.sesion.modelo.rowCount() == 2

    # Las dos sesiones siguen vivas y separadas (sin mezclar modelos ni colas).
    assert set(ventana.sesiones) == {perfil_google.id, perfil_ms.id}
    assert ventana.sesiones[perfil_google.id].modelo is not ventana.sesiones[
        perfil_ms.id
    ].modelo

    # El menú marca la cuenta activa (no la anterior).
    menu = ventana._construir_menu_proveedor()
    marcadas = [a.data() for a in menu.actions() if a.isCheckable() and a.isChecked()]
    assert marcadas == [perfil_google.id]

    ventana.close()
    _bombear(app, 5)


def test_eliminar_cuenta_libera_alias_y_carpeta_espejo(app, tmp: Path) -> None:
    """Eliminar una cuenta borra perfil, datos y carpeta espejo; libera el alias."""
    from gonduo import i18n

    i18n.establecer_idioma("es")
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil_google, perfil_ms = _dos_cuentas(gestor, tmp)
    espejo_google = gestor.carpeta_espejo("google", "ana")
    espejo_google.mkdir(parents=True, exist_ok=True)
    (espejo_google / "nota.txt").write_text("datos del espejo")
    (gestor.ruta_perfil(perfil_google.id) / "config").mkdir(parents=True, exist_ok=True)
    (gestor.ruta_perfil(perfil_google.id) / "config" / "token.json").write_text("{}")

    ventana = _crear_ventana(app, tmp, perfil_google)
    ventana.show()
    _bombear(app, 3)
    sg, sm = _clientes_falsos(ventana, app, perfil_google, perfil_ms)
    ventana.activar_perfil(perfil_google.id)
    _bombear(app, 2)
    assert gestor.alias_en_uso("google", "ana") is not None

    # Eliminar la cuenta activa borrando también su carpeta espejo.
    assert ventana.eliminar_cuenta(perfil_google.id, borrar_espejo=True) is True
    _bombear(app, 3)
    assert gestor.obtener(perfil_google.id) is None
    assert not gestor.ruta_perfil(perfil_google.id).exists()
    assert not espejo_google.exists()
    assert gestor.alias_en_uso("google", "ana") is None
    assert perfil_google.id not in ventana.sesiones

    # La cuenta restante (OneDrive) pasa a ser la activa y sigue visible.
    assert ventana.sesion.perfil.id == perfil_ms.id
    assert ventana.btn_proveedor.text() == "OneDrive"
    assert ventana.sesion.modelo.rowCount() == 2
    assert ventana.tabla.model() is sm.proxy
    pares = dict(ventana.barra_lateral._pares_cuenta)
    assert set(pares) == {perfil_ms.id}

    # Eliminar sin borrar el espejo conserva la carpeta (y el alias bloqueado).
    espejo_ms = gestor.carpeta_espejo("onedrive", "Carlos")
    espejo_ms.mkdir(parents=True, exist_ok=True)
    assert ventana.eliminar_cuenta(perfil_ms.id, borrar_espejo=False) is True
    _bombear(app, 3)
    assert gestor.obtener(perfil_ms.id) is None
    assert espejo_ms.exists()
    assert gestor.alias_en_uso("onedrive", "Carlos") is not None

    # Al quedarse sin cuentas la app pide volver al asistente inicial.
    assert ventana._pide_onboarding is True
    assert gestor.listar() == []

    ventana.close()
    _bombear(app, 5)
    i18n.establecer_idioma("en")


def test_reset_solo_en_configuracion_y_cuentas_en_ajustes(app, tmp: Path) -> None:
    """El reset vive en Configuración (no en menús rápidos) con confirmación."""
    from gonduo import i18n
    from gonduo.gui.ventana import DialogoAjustes

    i18n.establecer_idioma("es")
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil_google, perfil_ms = _dos_cuentas(gestor, tmp)
    ventana = _crear_ventana(app, tmp, perfil_google)
    ventana.show()
    _bombear(app, 3)

    # El menú rápido (⋯) ya no ofrece el reset de fábrica.
    opciones = [a.text() for a in ventana._construir_menu_opciones().actions()]
    assert all("Restablecer" not in texto for texto in opciones), opciones

    # Configuración lista las cuentas y permite eliminarlas y restablecer.
    eliminadas: list[tuple[str, bool]] = []
    resets: list[dict] = []
    dlg = DialogoAjustes(
        gestor.config_de(perfil_google),
        gestor=gestor,
        al_eliminar_cuenta=lambda pid, borrar: eliminadas.append((pid, borrar))
        or True,
        al_restablecer=lambda **kw: resets.append(kw) or True,
    )
    dlg.show()
    _bombear(app, 2)
    cuentas = [dlg.cmb_cuentas.itemData(i) for i in range(dlg.cmb_cuentas.count())]
    assert set(cuentas) == {perfil_google.id, perfil_ms.id}
    assert dlg.btn_eliminar_cuenta.isEnabled() is True
    assert dlg.btn_reset.isEnabled() is True
    assert dlg.btn_reset.text() == "Restablecer Gonduo (de fábrica)…"

    # Eliminar la cuenta seleccionada respeta la casilla de borrar el espejo.
    dlg.chk_borrar_espejo.setChecked(True)
    dlg.btn_eliminar_cuenta.click()
    _bombear(app, 2)
    assert eliminadas and eliminadas[-1][1] is True

    # Reset: por defecto borra espejos; si se marca «conservar», no.
    dlg.chk_conservar_espejos.setChecked(False)
    dlg.btn_reset.click()
    _bombear(app, 2)
    assert resets[-1] == {"borrar_espejos": True}
    dlg.chk_conservar_espejos.setChecked(True)
    dlg.btn_reset.click()
    _bombear(app, 2)
    assert resets[-1] == {"borrar_espejos": False}

    dlg.close()
    ventana.close()
    _bombear(app, 5)
    i18n.establecer_idioma("en")


def test_reset_completo_deja_la_app_limpia(app, tmp: Path) -> None:
    """El reset de fábrica borra cuentas, datos, espejos y ajustes."""
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil_google, perfil_ms = _dos_cuentas(gestor, tmp)
    for proveedor, alias in (("google", "ana"), ("onedrive", "Carlos")):
        espejo = gestor.carpeta_espejo(proveedor, alias)
        espejo.mkdir(parents=True, exist_ok=True)
        (espejo / "archivo.txt").write_text("x")
    for perfil in (perfil_google, perfil_ms):
        datos = gestor.ruta_perfil(perfil.id) / "config"
        datos.mkdir(parents=True, exist_ok=True)
        (datos / "token.json").write_text("{}")
        (datos / "credentials.json").write_text("{}")

    ventana = _crear_ventana(app, tmp, perfil_google)
    ventana.show()
    _bombear(app, 3)
    assert ventana._restablecer_gonduo(
        borrar_espejos=True, confirmar=False
    ) is True
    _bombear(app, 3)

    assert gestor.listar() == []
    assert not gestor.registro.exists()
    assert not gestor.carpeta_espejo("google", "ana").exists()
    assert not gestor.carpeta_espejo("onedrive", "Carlos").exists()
    assert not gestor.ruta_perfil(perfil_google.id).exists()
    assert ventana._pide_onboarding is True
    assert ventana.sesiones == {}

    ventana.close()
    _bombear(app, 5)


# ----------------------------------------------------------------------
# Copia/transferencia en los tres sentidos (PC ↔ nube y nube ↔ nube)
# ----------------------------------------------------------------------
def _recoger_textos(menu) -> list[str]:
    textos: list[str] = []
    for accion in menu.actions():
        if accion.isSeparator():
            continue
        textos.append(accion.text())
        submenu = accion.menu()
        if submenu is not None:
            textos.extend(_recoger_textos(submenu))
    return textos


def test_menu_contexto_y_captura_de_seleccion(app, tmp: Path, monkeypatch) -> None:
    from gonduo import i18n
    from gonduo.gui.explorador import Entrada
    from gonduo.gui.menu_contexto import construir_menu_contexto

    i18n.establecer_idioma("en")
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil_google, perfil_ms = _dos_cuentas(gestor, tmp)
    ventana = _crear_ventana(app, tmp, perfil_google)
    ventana.show()
    _bombear(app, 3)

    cliente_google = ClienteFalso()
    cliente_google.proveedor = "google"
    cliente_google.etiqueta = "Google Drive"
    cliente_google.etiqueta_raiz = "Mi unidad"
    ventana.activar_con_cliente(perfil_google, cliente_google, raiz_id="root")
    ventana.sesion.modo = "nube"

    # Selección simulada en la nube.
    entrada = Entrada(
        nombre="x.txt", id_remoto="fid", mime="text/plain", size=12, estado="sincronizado"
    )
    monkeypatch.setattr(ventana, "_seleccion", lambda: [entrada])
    portapapeles = ventana._capturar_seleccion("copiar")
    assert portapapeles["origen"] == "nube"
    assert portapapeles["perfil_id"] == perfil_google.id
    assert portapapeles["items"][0][0] == "fid"

    # En modo local se capturan rutas del disco.
    ventana.sesion.modo = "local"
    ruta = tmp / "x.txt"
    ruta.write_text("x")
    ent_local = Entrada(nombre="x.txt", ruta_local=ruta)
    monkeypatch.setattr(ventana, "_seleccion", lambda: [ent_local])
    local = ventana._capturar_seleccion("copiar")
    assert local["origen"] == "local" and local["rutas"] == [ruta]

    # El menú contextual lista Copiar/Mover/Pegar y las otras cuentas.
    ctx = ventana._construir_contexto(entrada)
    assert ctx.puede_copiar is True
    assert ctx.cuentas_destino == [(perfil_ms.id, perfil_ms.titulo)]
    menu = construir_menu_contexto(ventana, ctx)
    textos = _recoger_textos(menu)
    assert "Copy to…" in textos
    assert "Move to…" in textos
    assert "Paste" in textos
    assert "To a local folder…" in textos
    assert perfil_ms.titulo in textos

    ventana.close()
    _bombear(app, 5)


def test_ejecutar_copia_nube_a_nube_usa_staging(app, tmp: Path, monkeypatch) -> None:
    """La copia entre cuentas construye el cliente origen/destino y usa staging."""
    import gonduo.copias as copias_mod

    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil_google, perfil_ms = _dos_cuentas(gestor, tmp)
    ventana = _crear_ventana(app, tmp, perfil_google)
    ventana.show()
    _bombear(app, 3)
    sg, sm = _clientes_falsos(ventana, app, perfil_google, perfil_ms)
    ventana.activar_perfil(perfil_google.id)
    _bombear(app, 3)

    llamadas: list[tuple] = []
    monkeypatch.setattr(
        copias_mod,
        "copiar_nube_a_nube",
        lambda *a, **k: llamadas.append((a, k)) or ["fid-destino"],
    )

    portapapeles = {
        "modo": "copiar",
        "origen": "nube",
        "perfil_id": perfil_google.id,
        "items": [("fid-origen", "x.txt", False, None, 12)],
    }
    ventana._portapapeles = portapapeles
    ventana._ejecutar_copia(portapapeles, destino_nube=(perfil_ms.id, None))
    assert _esperar(app, lambda: len(llamadas) == 1)

    args, kwargs = llamadas[0]
    origen_cliente, file_id, destino_cliente, parent_id = args
    assert origen_cliente is sg.cliente
    assert destino_cliente is sm.cliente
    assert file_id == "fid-origen"
    assert parent_id == "root"  # raíz del destino (ClienteFalso.raiz_id())
    assert kwargs.get("staging_base") is not None

    ventana.close()
    _bombear(app, 5)


def test_mover_borra_el_origen_despues_de_copiar(app, tmp: Path, monkeypatch) -> None:
    """Al mover, tras copiar se elimina la fuente (local o en nube)."""
    import gonduo.copias as copias_mod

    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil_google, perfil_ms = _dos_cuentas(gestor, tmp)
    ventana = _crear_ventana(app, tmp, perfil_google)
    ventana.show()
    _bombear(app, 3)
    sg, sm = _clientes_falsos(ventana, app, perfil_google, perfil_ms)

    monkeypatch.setattr(copias_mod, "copiar_nube_a_nube", lambda *a, **k: ["x"])
    sg.cliente.borrados = []  # registrar el borrado del origen

    portapapeles = {
        "modo": "mover",
        "origen": "nube",
        "perfil_id": perfil_google.id,
        "items": [("fid-origen", "x.txt", False, None, 12)],
    }
    ventana._portapapeles = portapapeles
    ventana._ejecutar_copia(portapapeles, destino_nube=(perfil_ms.id, None))
    assert _esperar(app, lambda: "fid-origen" in sg.cliente.borrados)
    # Tras mover, el portapapeles se limpia (la fuente ya no existe).
    assert _esperar(app, lambda: ventana._portapapeles is None)

    ventana.close()
    _bombear(app, 5)


def test_copiar_a_cuenta_usa_la_seleccion_actual_no_el_portapapeles_viejo(
    app, tmp: Path, monkeypatch
) -> None:
    """Tras copiar algo, otra selección debe copiarse (no la anterior)."""
    import gonduo.copias as copias_mod

    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil_google, perfil_ms = _dos_cuentas(gestor, tmp)
    ventana = _crear_ventana(app, tmp, perfil_google)
    ventana.show()
    _bombear(app, 3)
    _clientes_falsos(ventana, app, perfil_google, perfil_ms)
    ventana.activar_perfil(perfil_google.id)
    _bombear(app, 3)
    ventana.sesion.modo = "nube"

    llamadas: list[str] = []
    monkeypatch.setattr(
        copias_mod,
        "copiar_nube_a_nube",
        lambda _o, fid, _d, _p, **k: llamadas.append(fid) or [fid],
    )

    from gonduo.gui.explorador import Entrada

    viejos = [Entrada(nombre="viejo.txt", id_remoto="fid-viejo", estado="sincronizado")]
    monkeypatch.setattr(ventana, "_seleccion", lambda: viejos)
    ventana._copiar_a_cuenta(perfil_ms.id, mover=False)
    assert _esperar(app, lambda: llamadas == ["fid-viejo"])

    # Nueva selección: «Copiar a OneDrive» debe copiar el elemento nuevo.
    nuevos = [Entrada(nombre="nuevo.txt", id_remoto="fid-nuevo", estado="sincronizado")]
    monkeypatch.setattr(ventana, "_seleccion", lambda: nuevos)
    ventana._copiar_a_cuenta(perfil_ms.id, mover=False)
    assert _esperar(app, lambda: llamadas == ["fid-viejo", "fid-nuevo"])

    ventana.close()
    _bombear(app, 5)


def test_accion_copiar_a_cuenta_por_menu_llega_al_destino_correcto(
    app, tmp: Path, monkeypatch
) -> None:
    """El QAction «Copiar a… → Cuenta» debe copiar a ESA cuenta.

    ``QAction.triggered`` emite ``checked`` (bool) como primer argumento: si el
    lambda no lo absorbe, ``perfil_id`` recibe ``False`` y se intenta copiar a
    un perfil inexistente («No hay credenciales válidas»).
    """
    import gonduo.copias as copias_mod
    from gonduo.gui.explorador import Entrada
    from gonduo.gui.menu_contexto import construir_menu_contexto

    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    perfil_google, perfil_ms = _dos_cuentas(gestor, tmp)
    ventana = _crear_ventana(app, tmp, perfil_google)
    ventana.show()
    _bombear(app, 3)
    sg, sm = _clientes_falsos(ventana, app, perfil_google, perfil_ms)
    ventana.activar_perfil(perfil_google.id)
    _bombear(app, 3)
    ventana.sesion.modo = "nube"

    llamadas: list[tuple] = []
    avisos: list[tuple] = []
    monkeypatch.setattr(
        copias_mod,
        "copiar_nube_a_nube",
        lambda *a, **k: llamadas.append(a) or ["fid-destino"],
    )
    monkeypatch.setattr(ventana, "_confirmar_mover", lambda *a, **k: True)
    # Si la copia fallara, el aviso no debe bloquear la prueba con un modal.
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(
        QMessageBox,
        "warning",
        staticmethod(lambda *a, **k: avisos.append(a) or QMessageBox.StandardButton.Ok),
    )

    entrada = Entrada(
        nombre="doc.txt", id_remoto="fid-origen", mime="text/plain", size=12,
        estado="sincronizado",
    )
    monkeypatch.setattr(ventana, "_seleccion", lambda: [entrada])

    # Construir el menú REAL y disparar la acción (emite triggered(False)).
    ctx = ventana._construir_contexto(entrada)
    menu = construir_menu_contexto(ventana, ctx)
    copiar = next(a for a in menu.actions() if a.menu() and a.text().startswith("Copy to"))
    sub = copiar.menu()
    accion = next(a for a in sub.actions() if a.text() == perfil_ms.titulo)
    accion.trigger()
    assert _esperar(app, lambda: len(llamadas) == 1)
    _origen_cliente, file_id, destino_cliente, _parent = llamadas[0]
    assert avisos == [], avisos
    assert file_id == "fid-origen"
    assert destino_cliente is sm.cliente

    # Y «Mover a…» también llega a la cuenta correcta.
    llamadas.clear()
    mover = next(a for a in menu.actions() if a.menu() and a.text().startswith("Move to"))
    sub_mover = mover.menu()
    accion_mover = next(a for a in sub_mover.actions() if a.text() == perfil_ms.titulo)
    accion_mover.trigger()
    assert _esperar(app, lambda: len(llamadas) == 1)
    assert avisos == [], avisos
    assert llamadas[0][2] is sm.cliente

    ventana.close()
    _bombear(app, 5)
