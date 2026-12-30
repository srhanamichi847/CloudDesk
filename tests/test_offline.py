"""Prueba del motor con un cliente de Drive simulado en memoria (sin red).

Ejecuta:  venv/bin/python tests/test_offline.py
"""

from __future__ import annotations

import hashlib
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gonduo.config import Config
from gonduo.estado import EstadoDB
from gonduo.nube.base import ArchivoRemoto
from gonduo.sync import EventoLocal, MotorSync
from gonduo.utils import FOLDER_MIME


def md5(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()


class DriveFalso:
    """Imita lo suficiente de ClienteDrive para probar el motor."""

    def __init__(self):
        self.ficheros: dict[str, ArchivoRemoto] = {}
        self.contenido: dict[str, bytes] = {}
        self._n = 0
        self.raiz = "RAIZ"
        self.ficheros[self.raiz] = ArchivoRemoto(
            id=self.raiz, name="Drive", mime_type=FOLDER_MIME, parents=[]
        )
        self.llamadas_subida = 0

    def _id(self, prefijo="ID"):
        self._n += 1
        return f"{prefijo}{self._n}"

    # -- API usada por el motor -----------------------------------------
    def raiz_id(self):
        return self.raiz

    def listar_hijos(self, parent_id):
        return [f for f in self.ficheros.values() if (f.parents or [None])[0] == parent_id]

    def obtener(self, file_id):
        return self.ficheros.get(file_id)

    def crear_carpeta(self, nombre, parent_id):
        fid = self._id("DIR")
        self.ficheros[fid] = ArchivoRemoto(
            id=fid, name=nombre, mime_type=FOLDER_MIME, parents=[parent_id]
        )
        return fid

    def subir(self, ruta_local: Path, nombre, parent_id, file_id=None, mime=None):
        self.llamadas_subida += 1
        datos = ruta_local.read_bytes()
        if file_id is None:
            file_id = self._id("FILE")
        self.contenido[file_id] = datos
        archivo = ArchivoRemoto(
            id=file_id,
            name=nombre,
            mime_type="application/octet-stream",
            md5=md5(datos),
            size=len(datos),
            parents=[parent_id],
        )
        self.ficheros[file_id] = archivo
        return archivo

    def renombrar(self, file_id, nuevo_nombre):
        self.ficheros[file_id].name = nuevo_nombre
        return self.ficheros[file_id]

    def mover_remoto(self, file_id, nuevo_parent, antiguo_parent=None):
        self.ficheros[file_id].parents = [nuevo_parent]
        return self.ficheros[file_id]

    def borrar(self, file_id, a_papelera=True):
        self.ficheros.pop(file_id, None)
        self.contenido.pop(file_id, None)

    def descargar_a_fichero(self, file_id, fh):
        fh.write(self.contenido[file_id])

    def exportar(self, file_id, mime_origen, buffer):
        buffer.write(b"exportado")

    def token_inicial(self):
        return "token-0"

    def listar_cambios(self, page_token):
        return [], None, "token-1"


def crear_motor(tmp: Path) -> MotorSync:
    cfg = Config(
        sync_folder=tmp / "drive",
        config_dir=tmp / "cfg",
    )
    cfg.ensure_dirs()
    db = EstadoDB(cfg.db_file)
    motor = MotorSync(cfg, db, DriveFalso())
    motor.raiz_remota = motor.drive.raiz_id()
    motor.remoto = {
        k: v for k, v in motor.drive.ficheros.items() if k != motor.raiz_remota
    }
    return motor


def test_subida_local():
    with tempfile.TemporaryDirectory() as t:
        motor = crear_motor(Path(t))
        archivo = motor.config.sync_folder / "hola.txt"
        archivo.write_text("contenido inicial")

        motor._aplicar_local(EventoLocal(accion="crear", rel_path="hola.txt"))
        assert motor.drive.llamadas_subida == 1, motor.drive.llamadas_subida

        reg = motor.db.obtener_por_ruta("hola.txt")
        assert reg is not None
        assert reg.md5 == md5(b"contenido inicial")

        # Segundo evento con el MISMO contenido = eco -> no debe subir
        motor._aplicar_local(EventoLocal(accion="modificar", rel_path="hola.txt"))
        assert motor.drive.llamadas_subida == 1, "eco no ignorado"

        # Cambio real -> sube
        archivo.write_text("contenido nuevo")
        motor._aplicar_local(EventoLocal(accion="modificar", rel_path="hola.txt"))
        assert motor.drive.llamadas_subida == 2
        assert motor.db.obtener_por_ruta("hola.txt").md5 == md5(b"contenido nuevo")
        print("OK  subida local + anti-eco")


def test_carpeta_anidada():
    with tempfile.TemporaryDirectory() as t:
        motor = crear_motor(Path(t))
        carpeta = motor.config.sync_folder / "docs" / "2026"
        carpeta.mkdir(parents=True)
        (carpeta / "nota.md").write_text("hola")

        motor._aplicar_local(EventoLocal(accion="crear", rel_path="docs/2026/nota.md"))

        reg = motor.db.obtener_por_ruta("docs/2026/nota.md")
        assert reg is not None, "no se registró el archivo anidado"
        # Deben existir dos carpetas remotas
        carpetas = [f for f in motor.drive.ficheros.values() if f.mime_type == FOLDER_MIME]
        assert len(carpetas) == 3, [c.name for c in carpetas]  # raíz + docs + 2026
        print("OK  carpetas anidadas")


def test_descarga_remota():
    with tempfile.TemporaryDirectory() as t:
        motor = crear_motor(Path(t))
        fid = motor.drive._id("FILE")
        datos = b"desde la nube"
        motor.drive.contenido[fid] = datos
        motor.drive.ficheros[fid] = ArchivoRemoto(
            id=fid,
            name="remoto.txt",
            mime_type="text/plain",
            md5=md5(datos),
            size=len(datos),
            parents=[motor.raiz_remota],
        )
        motor.remoto[fid] = motor.drive.ficheros[fid]

        motor._aplicar_remoto_id(fid)

        destino = motor.config.sync_folder / "remoto.txt"
        assert destino.read_bytes() == datos
        reg = motor.db.obtener(fid)
        assert reg.md5 == md5(datos)
        assert not any(p.name.startswith(".gonduo-tmp-") for p in destino.parent.iterdir())
        print("OK  descarga remota + escritura atómica")


def test_borrado_remoto():
    with tempfile.TemporaryDirectory() as t:
        motor = crear_motor(Path(t))
        archivo = motor.config.sync_folder / "borrame.txt"
        archivo.write_text("x")
        motor._aplicar_local(EventoLocal(accion="crear", rel_path="borrame.txt"))
        reg = motor.db.obtener_por_ruta("borrame.txt")

        motor._remoto_eliminado(reg.file_id)
        assert not archivo.exists()
        assert motor.db.obtener_por_ruta("borrame.txt") is None
        print("OK  borrado remoto")


def test_conflicto_borrado_remoto_local_modificado():
    with tempfile.TemporaryDirectory() as t:
        motor = crear_motor(Path(t))
        archivo = motor.config.sync_folder / "vivo.txt"
        archivo.write_text("original")
        motor._aplicar_local(EventoLocal(accion="crear", rel_path="vivo.txt"))
        reg = motor.db.obtener_por_ruta("vivo.txt")

        archivo.write_text("editado localmente")
        motor._remoto_eliminado(reg.file_id)

        assert archivo.exists(), "se perdió el archivo local"
        # Debe haberse vuelto a subir como archivo nuevo
        nuevo = motor.db.obtener_por_ruta("vivo.txt")
        assert nuevo is not None and nuevo.file_id != reg.file_id
        print("OK  conflicto borrado-remoto vs local-modificado")


def test_renombrado_remoto():
    with tempfile.TemporaryDirectory() as t:
        motor = crear_motor(Path(t))
        archivo = motor.config.sync_folder / "viejo.txt"
        archivo.write_text("datos")
        motor._aplicar_local(EventoLocal(accion="crear", rel_path="viejo.txt"))
        reg = motor.db.obtener_por_ruta("viejo.txt")

        # La nube renombra el archivo
        motor.drive.ficheros[reg.file_id].name = "nuevo.txt"
        motor.remoto[reg.file_id] = motor.drive.ficheros[reg.file_id]
        motor._aplicar_remoto_id(reg.file_id)

        assert not archivo.exists()
        assert (motor.config.sync_folder / "nuevo.txt").read_text() == "datos"
        assert motor.db.obtener_por_ruta("nuevo.txt") is not None
        print("OK  renombrado remoto")


def test_ignore_patterns():
    with tempfile.TemporaryDirectory() as t:
        motor = crear_motor(Path(t))
        assert motor.esta_ignorada(".archivo.swp")
        assert motor.esta_ignorada("docs/~$informe.docx")
        assert motor.esta_ignorada("x.tmp")
        assert not motor.esta_ignorada("informe.docx")
        print("OK  patrones de ignorados")


def test_base_cerrada_no_rompe_operaciones():
    with tempfile.TemporaryDirectory() as t:
        db = EstadoDB(Path(t) / "estado.db")
        db.upsert(
            file_id="f1",
            local_path="a.txt",
            nombre="a.txt",
            mime="text/plain",
            es_carpeta=0,
        )
        db.close()

        # Tras cerrar, ninguna operación debe lanzar excepción.
        assert db.obtener("f1") is None
        assert db.obtener_por_ruta("a.txt") is None
        assert db.listar() == []
        assert db.listar_por_padre("raiz") == []
        assert db.contar() == 0
        assert db.pendientes() == []
        db.upsert(
            file_id="f2",
            local_path="b.txt",
            nombre="b.txt",
            mime="text/plain",
            es_carpeta=0,
        )
        db.close()  # idempotente
        print("OK  base cerrada no rompe")


if __name__ == "__main__":
    test_ignore_patterns()
    test_subida_local()
    test_carpeta_anidada()
    test_descarga_remota()
    test_borrado_remoto()
    test_conflicto_borrado_remoto_local_modificado()
    test_renombrado_remoto()
    print("\nTodas las pruebas pasaron.")
