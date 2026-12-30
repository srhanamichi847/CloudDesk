"""Pruebas del motor con un proveedor genérico (hash SHA-1, cambios delta).

Cubre: subida con hash del proveedor, anti-eco, cambios incrementales,
conflictos, estados *solo nube* / *fijado*, migración de la base SQLite y
patrones de ignorados de suites ofimáticas/ONLYOFFICE.
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from watchdog.events import FileCreatedEvent

from gonduo.config import Config
from gonduo.estado import EstadoDB
from gonduo.nube.base import ArchivoRemoto, CambioRemoto, LoteCambios
from gonduo.sync import EventoLocal, MotorSync, VigilanteLocal
from gonduo.utils import FOLDER_MIME


def sha1(datos: bytes) -> str:
    return hashlib.sha1(datos).hexdigest()


class ProveedorFalso:
    """Doble de ``ClienteNube`` con hashes SHA-1 y delta simple."""

    proveedor = "onedrive"
    etiqueta = "OneDrive"
    etiqueta_raiz = "OneDrive"
    algoritmo_hash = "sha1"
    soporta_exportacion = False

    def __init__(self) -> None:
        self.archivos: dict[str, ArchivoRemoto] = {}
        self.contenido: dict[str, bytes] = {}
        self.cambios_pendientes: list[CambioRemoto] = []
        self.llamadas_subida = 0
        self.llamadas_borrado = 0
        self._n = 0
        self.raiz = "RAIZ"
        self.archivos[self.raiz] = ArchivoRemoto(
            id=self.raiz, name="OneDrive", mime_type=FOLDER_MIME
        )

    def _id(self, prefijo="ITEM"):
        self._n += 1
        return f"{prefijo}{self._n}"

    # -- lectura ---------------------------------------------------------
    def raiz_id(self) -> str:
        return self.raiz

    def listar_hijos(self, parent_id: str) -> list[ArchivoRemoto]:
        return [
            a
            for a in self.archivos.values()
            if a.id != self.raiz and (a.parents or [None])[0] == parent_id
        ]

    def obtener(self, file_id: str) -> ArchivoRemoto | None:
        return self.archivos.get(file_id)

    def buscar(self, texto: str, limite: int = 50):
        return []

    def enlaces(self, file_id: str) -> dict[str, str]:
        return {"web": f"https://example.com/{file_id}", "descarga": ""}

    def info_usuario(self) -> dict:
        return {"nombre": "Ana", "email": "ana@example.com", "usado": 0, "limite": 0}

    # -- cambios ---------------------------------------------------------
    def token_inicial(self) -> str:
        return "@delta:inicio"

    def listar_cambios(self, token: str) -> LoteCambios:
        return LoteCambios(self.cambios_pendientes, None, "delta-1")

    # -- mutaciones ------------------------------------------------------
    def crear_carpeta(self, nombre: str, parent_id: str) -> str:
        fid = self._id("DIR")
        self.archivos[fid] = ArchivoRemoto(
            id=fid, name=nombre, mime_type=FOLDER_MIME, parents=[parent_id]
        )
        return fid

    def subir(self, ruta_local: Path, nombre, parent_id, file_id=None, mime=None, progreso=None):
        self.llamadas_subida += 1
        datos = Path(ruta_local).read_bytes()
        if file_id is None:
            file_id = self._id("FILE")
        archivo = ArchivoRemoto(
            id=file_id,
            name=nombre,
            mime_type="application/octet-stream",
            md5=sha1(datos),
            size=len(datos),
            parents=[parent_id],
            modified_time="2026-01-01T00:00:00Z",
        )
        self.archivos[file_id] = archivo
        self.contenido[file_id] = datos
        return archivo

    def renombrar(self, file_id: str, nuevo_nombre: str) -> ArchivoRemoto:
        self.archivos[file_id].name = nuevo_nombre
        return self.archivos[file_id]

    def mover_remoto(self, file_id, nuevo_parent, antiguo_parent=None):
        self.archivos[file_id].parents = [nuevo_parent]
        return self.archivos[file_id]

    def borrar(self, file_id: str, a_papelera: bool = True) -> None:
        self.llamadas_borrado += 1
        self.archivos.pop(file_id, None)
        self.contenido.pop(file_id, None)

    def descargar(self, file_id: str, destino: Path, progreso=None) -> None:
        Path(destino).write_bytes(self.contenido[file_id])

    def descargar_a_fichero(self, file_id: str, fh, progreso=None) -> None:
        fh.write(self.contenido[file_id])

    def exportar(self, file_id, mime_origen, buffer, progreso=None) -> None:
        buffer.write(b"exportado")


def crear_motor(tmp: Path) -> MotorSync:
    cfg = Config(
        sync_folder=tmp / "sync",
        config_dir=tmp / "cfg",
        proveedor="onedrive",
    )
    cfg.ensure_dirs()
    db = EstadoDB(cfg.db_file)
    proveedor = ProveedorFalso()
    motor = MotorSync(cfg, db, proveedor)
    motor.raiz_remota = proveedor.raiz_id()
    motor.remoto = {
        k: v for k, v in proveedor.archivos.items() if k != motor.raiz_remota
    }
    return motor


def test_subida_con_sha1_y_anti_eco(tmp: Path) -> None:
    motor = crear_motor(tmp)
    archivo = motor.config.sync_folder / "hola.txt"
    archivo.write_text("contenido inicial")

    motor._aplicar_local(EventoLocal(accion="crear", rel_path="hola.txt"))
    assert motor.drive.llamadas_subida == 1
    reg = motor.db.obtener_por_ruta("hola.txt")
    assert reg.md5 == sha1(b"contenido inicial")
    assert reg.remoto_mtime == "2026-01-01T00:00:00Z"

    # Mismo contenido = eco: no sube.
    motor._aplicar_local(EventoLocal(accion="modificar", rel_path="hola.txt"))
    assert motor.drive.llamadas_subida == 1

    archivo.write_text("contenido nuevo")
    motor._aplicar_local(EventoLocal(accion="modificar", rel_path="hola.txt"))
    assert motor.drive.llamadas_subida == 2
    assert motor.db.obtener_por_ruta("hola.txt").md5 == sha1(b"contenido nuevo")


def test_cambios_delta_descarga_y_borrado(tmp: Path) -> None:
    motor = crear_motor(tmp)
    datos = b"desde onedrive"
    archivo = ArchivoRemoto(
        id="r1",
        name="remoto.txt",
        mime_type="text/plain",
        md5=sha1(datos),
        size=len(datos),
        parents=[motor.raiz_remota],
        modified_time="2026-01-02T00:00:00Z",
    )
    motor.drive.archivos["r1"] = archivo
    motor.drive.contenido["r1"] = datos
    motor.drive.cambios_pendientes = [CambioRemoto(file_id="r1", archivo=archivo)]

    motor._procesar_cambios_remotos()

    destino = motor.config.sync_folder / "remoto.txt"
    assert destino.read_bytes() == datos
    reg = motor.db.obtener("r1")
    assert reg.md5 == sha1(datos)
    assert motor.db.obtener_meta("startPageToken") == "delta-1"
    assert not any(p.name.startswith(".gonduo-tmp-") for p in destino.parent.iterdir())
    assert motor.estado_de("remoto.txt") == "sincronizado"

    # Borrado remoto incremental.
    motor.drive.cambios_pendientes = [CambioRemoto(file_id="r1", eliminado=True)]
    motor._procesar_cambios_remotos()
    assert not destino.exists()
    assert motor.db.obtener("r1") is None


def test_conflicto_conserva_ambas_versiones(tmp: Path) -> None:
    motor = crear_motor(tmp)
    archivo = motor.config.sync_folder / "informe.txt"
    archivo.write_text("version local 1")
    motor._aplicar_local(EventoLocal(accion="crear", rel_path="informe.txt"))
    reg = motor.db.obtener_por_ruta("informe.txt")
    fid = reg.file_id

    # Cambia en local y también en la nube.
    archivo.write_text("version local 2")
    remoto_v2 = b"version nube 2"
    motor.drive.contenido[fid] = remoto_v2
    motor.drive.archivos[fid].md5 = sha1(remoto_v2)
    motor.remoto[fid] = motor.drive.archivos[fid]

    motor._aplicar_local(EventoLocal(accion="modificar", rel_path="informe.txt"))

    assert archivo.read_text() == "version nube 2"
    conflictos = [p for p in motor.config.sync_folder.iterdir() if "(conflicto" in p.name]
    assert conflictos, list(motor.config.sync_folder.iterdir())
    assert conflictos[0].read_text() == "version local 2"
    subidas = [f for f in motor.drive.archivos.values() if "(conflicto" in f.name]
    assert len(subidas) == 1


def test_liberar_espacio_fijar_y_descarga_bajo_demanda(tmp: Path) -> None:
    motor = crear_motor(tmp)
    archivo = motor.config.sync_folder / "nota.txt"
    archivo.write_text("datos")
    motor._aplicar_local(EventoLocal(accion="crear", rel_path="nota.txt"))
    fid = motor.db.obtener_por_ruta("nota.txt").file_id
    assert motor.estado_de("nota.txt") == "sincronizado"

    # Free up space: se borra en local, la nube queda intacta.
    assert motor.liberar_espacio("nota.txt") is True
    assert not archivo.exists()
    assert motor.db.obtener_por_ruta("nota.txt").en_nube is True
    assert motor.estado_de("nota.txt") == "solo_nube"

    # El evento de borrado local no debe borrar la copia remota.
    motor._aplicar_local(EventoLocal(accion="borrar", rel_path="nota.txt"))
    assert motor.drive.llamadas_borrado == 0
    assert fid in motor.drive.archivos

    # Abrir/descargar bajo demanda restaura el archivo.
    assert motor.descargar_archivo("nota.txt") is True
    assert archivo.read_text() == "datos"
    assert motor.db.obtener_por_ruta("nota.txt").en_nube is False
    assert motor.estado_de("nota.txt") == "sincronizado"

    # Always keep on this device: fijado sobrevive a liberar/descargar.
    motor.liberar_espacio("nota.txt")
    assert motor.fijar_local("nota.txt") is True
    assert archivo.exists()
    reg = motor.db.obtener_por_ruta("nota.txt")
    assert reg.fijado is True
    assert motor.estado_de("nota.txt") == "fijado"
    assert motor.liberar_espacio("nota.txt") is False  # no se libera un fijado


def test_estado_pendiente_tras_cambio_local(tmp: Path) -> None:
    motor = crear_motor(tmp)
    archivo = motor.config.sync_folder / "p.txt"
    archivo.write_text("v1")
    motor._aplicar_local(EventoLocal(accion="crear", rel_path="p.txt"))
    archivo.write_text("v2 cambiada")
    assert motor.estado_de("p.txt") == "pendiente"


def test_ignorados_oficina_y_onlyoffice(tmp: Path) -> None:
    motor = crear_motor(tmp)
    for rel in (
        "~$informe.docx",
        "docs/~$hoja.xlsx",
        ".~lock.informe.docx#",
        "docs/.~lock.acta.odt#",
        ".onlyoffice-tmp",
        "carpeta/.onlyoffice.lock",
        "x.onlyoffice",
        ".gonduo-tmp-1234",
        ".cws-tmp-abc",
        ".gdrive-tmp-abc",
        ".cloud-workspace-lock",
        "nota.tmp",
        "~.~acta.docx",
        ".DS_Store",
    ):
        assert motor.esta_ignorada(rel), rel
    assert not motor.esta_ignorada("informe.docx")
    assert not motor.esta_ignorada("2024/acta.odt")


def test_vigilante_ignora_temporales(tmp: Path) -> None:
    motor = crear_motor(tmp)
    vigilante = VigilanteLocal(motor)
    ruta_tmp = motor.config.sync_folder / ".gonduo-tmp-abc123"
    vigilante.on_created(FileCreatedEvent(str(ruta_tmp)))
    assert motor._cola.empty()

    ruta_lock = motor.config.sync_folder / "~$acta.docx"
    vigilante.on_created(FileCreatedEvent(str(ruta_lock)))
    assert motor._cola.empty()

    ruta_ok = motor.config.sync_folder / "acta.docx"
    vigilante.on_created(FileCreatedEvent(str(ruta_ok)))
    assert not motor._cola.empty()


def test_migracion_sqlite_y_flags_preservados(tmp: Path) -> None:
    db_path = tmp / "vieja.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE archivos (
            file_id TEXT PRIMARY KEY, local_path TEXT UNIQUE, parent_id TEXT,
            nombre TEXT, mime TEXT, md5 TEXT, mtime REAL, size INTEGER,
            es_carpeta INTEGER NOT NULL DEFAULT 0, actualizado REAL
        );
        CREATE TABLE meta (clave TEXT PRIMARY KEY, valor TEXT);
        CREATE TABLE pendientes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL,
            rel_path TEXT NOT NULL, creado REAL NOT NULL, UNIQUE(tipo, rel_path)
        );
        INSERT INTO archivos VALUES ('f1','a.txt',NULL,'a.txt','text/plain','m',1.0,1,0,1.0);
        """
    )
    conn.commit()
    conn.close()

    db = EstadoDB(db_path)
    reg = db.obtener("f1")
    assert reg is not None
    assert reg.fijado is False
    assert reg.en_nube is False
    assert reg.remoto_mtime is None

    db.actualizar_flags("f1", fijado=True, en_nube=True)
    # Un upsert parcial no debe perder los flags.
    db.upsert(file_id="f1", local_path="a.txt", nombre="renombrado.txt")
    reg = db.obtener("f1")
    assert reg.fijado is True
    assert reg.en_nube is True
    assert reg.nombre == "renombrado.txt"
    db.close()
