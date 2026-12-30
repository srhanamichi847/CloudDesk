"""Estado local persistente (SQLite).

Guarda la correspondencia entre ``file_id`` remoto y ruta local relativa, el
MD5 con el que se sincronizó por última vez y la marca de tiempo. Ese MD5 es
la pieza clave para *detectar conflictos* y para *evitar bucles*: cuando el
monitor local ve un evento, compara el MD5 actual del archivo con el guardado;
si coinciden, el cambio lo provocó el propio sincronizador y se ignora.

Las rutas se guardan **relativas** a la carpeta de sincronización, así que
mover la carpeta no rompe la base de datos.
"""

from __future__ import annotations

import fcntl
import functools
import logging
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger("gonduo.db")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS archivos (
    file_id     TEXT PRIMARY KEY,
    local_path  TEXT UNIQUE,
    parent_id   TEXT,
    nombre      TEXT,
    mime        TEXT,
    md5         TEXT,
    mtime       REAL,
    size        INTEGER,
    es_carpeta  INTEGER NOT NULL DEFAULT 0,
    actualizado REAL,
    fijado      INTEGER NOT NULL DEFAULT 0,
    en_nube     INTEGER NOT NULL DEFAULT 0,
    remoto_mtime TEXT
);

CREATE INDEX IF NOT EXISTS idx_archivos_path   ON archivos(local_path);
CREATE INDEX IF NOT EXISTS idx_archivos_parent ON archivos(parent_id);

CREATE TABLE IF NOT EXISTS meta (
    clave TEXT PRIMARY KEY,
    valor TEXT
);

CREATE TABLE IF NOT EXISTS pendientes (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo      TEXT NOT NULL,          -- 'subir' | 'borrar'
    rel_path  TEXT NOT NULL,
    creado    REAL NOT NULL,
    UNIQUE(tipo, rel_path)
);
"""


#: Columnas añadidas después de la v1 (migración perezosa con ALTER TABLE).
COLUMNAS_NUEVAS: dict[str, str] = {
    "fijado": "INTEGER NOT NULL DEFAULT 0",
    "en_nube": "INTEGER NOT NULL DEFAULT 0",
    "remoto_mtime": "TEXT",
}


class Registro:
    """Fila de la tabla ``archivos``."""

    __slots__ = (
        "file_id",
        "local_path",
        "parent_id",
        "nombre",
        "mime",
        "md5",
        "mtime",
        "size",
        "es_carpeta",
        "actualizado",
        "fijado",
        "en_nube",
        "remoto_mtime",
    )

    def __init__(self, row: sqlite3.Row):
        self.file_id = row["file_id"]
        self.local_path = row["local_path"]
        self.parent_id = row["parent_id"]
        self.nombre = row["nombre"]
        self.mime = row["mime"]
        self.md5 = row["md5"]
        self.mtime = row["mtime"]
        self.size = row["size"]
        self.es_carpeta = bool(row["es_carpeta"])
        self.actualizado = row["actualizado"]
        self.fijado = bool(row["fijado"])
        self.en_nube = bool(row["en_nube"])
        self.remoto_mtime = row["remoto_mtime"]

    def __repr__(self) -> str:  # pragma: no cover - depuración
        return f"<Registro {self.local_path!r} id={self.file_id[:8]} md5={(self.md5 or '')[:8]}>"


def _si_cerrada(default):
    """Decorador: si la base ya se cerró, devuelve ``default`` sin tocar SQLite.

    ``default`` puede ser un valor literal (``None``, ``0``) o un callable
    (``list``) para devolver un objeto nuevo en cada llamada.
    """

    def decorador(func):
        @functools.wraps(func)
        def envoltura(self, *args, **kwargs):
            if self._cerrada:
                return default() if callable(default) else default
            return func(self, *args, **kwargs)

        return envoltura

    return decorador


class EstadoDB:
    """Acceso thread-safe al estado local."""

    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self._lock = threading.RLock()
        self._cerrada = False
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=30)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            self.conn.executescript(ESQUEMA)
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self._migrar_columnas()
            self.conn.commit()

    def _migrar_columnas(self) -> None:
        """Añade columnas nuevas a bases creadas con versiones anteriores."""
        existentes = {row["name"] for row in self.conn.execute("PRAGMA table_info(archivos)")}
        for columna, tipo in COLUMNAS_NUEVAS.items():
            if columna not in existentes:
                self.conn.execute(f"ALTER TABLE archivos ADD COLUMN {columna} {tipo}")

    # -- contexto para transacciones -------------------------------------
    @contextmanager
    def transaccion(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self.conn
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise

    def close(self) -> None:
        with self._lock:
            if self._cerrada:
                return
            self._cerrada = True
            self.conn.close()

    # -- meta ------------------------------------------------------------
    @_si_cerrada(None)
    def obtener_meta(self, clave: str, default: str | None = None) -> str | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT valor FROM meta WHERE clave = ?", (clave,)
            ).fetchone()
        return row["valor"] if row else default

    @_si_cerrada(None)
    def guardar_meta(self, clave: str, valor: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO meta (clave, valor) VALUES (?, ?)", (clave, valor)
            )
            self.conn.commit()

    # -- archivos --------------------------------------------------------
    @_si_cerrada(None)
    def obtener(self, file_id: str) -> Registro | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM archivos WHERE file_id = ?", (file_id,)
            ).fetchone()
        return Registro(row) if row else None

    @_si_cerrada(None)
    def obtener_por_ruta(self, rel_path: str) -> Registro | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM archivos WHERE local_path = ?", (rel_path,)
            ).fetchone()
        return Registro(row) if row else None

    @_si_cerrada(list)
    def listar(self) -> list[Registro]:
        with self._lock:
            rows = self.conn.execute("SELECT * FROM archivos").fetchall()
        return [Registro(r) for r in rows]

    @_si_cerrada(list)
    def listar_por_padre(self, parent_id: str) -> list[Registro]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM archivos WHERE parent_id = ?", (parent_id,)
            ).fetchall()
        return [Registro(r) for r in rows]

    @_si_cerrada(0)
    def contar(self) -> int:
        with self._lock:
            return int(self.conn.execute("SELECT COUNT(*) FROM archivos").fetchone()[0])

    @_si_cerrada(None)
    def upsert(self, **campos) -> None:
        """Inserta o actualiza un registro por ``file_id`` sin perder flags.

        A diferencia de ``INSERT OR REPLACE``, ``ON CONFLICT DO UPDATE`` solo
        toca las columnas indicadas: así ``fijado`` y ``en_nube`` sobreviven a
        una actualización de metadata o a una descarga.
        """
        campos.setdefault("actualizado", time.time())
        columnas = ", ".join(campos)
        placeholders = ", ".join("?" for _ in campos)
        valores = tuple(campos.values())
        actualizables = [c for c in campos if c != "file_id"]
        with self._lock:
            if campos.get("local_path"):
                self.conn.execute(
                    "DELETE FROM archivos WHERE local_path = ? AND file_id != ?",
                    (campos["local_path"], campos.get("file_id")),
                )
            if actualizables:
                sets = ", ".join(f"{c} = excluded.{c}" for c in actualizables)
                sql = (
                    f"INSERT INTO archivos ({columnas}) VALUES ({placeholders}) "
                    f"ON CONFLICT(file_id) DO UPDATE SET {sets}"
                )
            else:
                sql = f"INSERT OR IGNORE INTO archivos ({columnas}) VALUES ({placeholders})"
            self.conn.execute(sql, valores)
            self.conn.commit()

    @_si_cerrada(None)
    def actualizar_flags(
        self,
        file_id: str,
        *,
        fijado: bool | None = None,
        en_nube: bool | None = None,
    ) -> None:
        """Actualiza los flags de disponibilidad local de un archivo."""
        cambios: list[str] = []
        valores: list[object] = []
        if fijado is not None:
            cambios.append("fijado = ?")
            valores.append(int(bool(fijado)))
        if en_nube is not None:
            cambios.append("en_nube = ?")
            valores.append(int(bool(en_nube)))
        if not cambios:
            return
        cambios.append("actualizado = ?")
        valores.append(time.time())
        valores.append(file_id)
        with self._lock:
            self.conn.execute(
                f"UPDATE archivos SET {', '.join(cambios)} WHERE file_id = ?",
                tuple(valores),
            )
            self.conn.commit()

    @_si_cerrada(None)
    def actualizar_md5(self, file_id: str, md5: str, mtime: float, size: int) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE archivos SET md5 = ?, mtime = ?, size = ?, actualizado = ? "
                "WHERE file_id = ?",
                (md5, mtime, size, time.time(), file_id),
            )
            self.conn.commit()

    @_si_cerrada(None)
    def mover(self, file_id: str, nuevo_rel_path: str) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE archivos SET local_path = ?, actualizado = ? WHERE file_id = ?",
                (nuevo_rel_path, time.time(), file_id),
            )
            self.conn.commit()

    @_si_cerrada(None)
    def olvidar(self, file_id: str) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM archivos WHERE file_id = ?", (file_id,))
            self.conn.commit()

    # -- cola de pendientes ---------------------------------------------
    @_si_cerrada(None)
    def encolar(self, tipo: str, rel_path: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO pendientes (tipo, rel_path, creado) VALUES (?, ?, ?)",
                (tipo, rel_path, time.time()),
            )
            self.conn.commit()

    @_si_cerrada(None)
    def desencolar(self, tipo: str, rel_path: str) -> None:
        with self._lock:
            self.conn.execute(
                "DELETE FROM pendientes WHERE tipo = ? AND rel_path = ?", (tipo, rel_path)
            )
            self.conn.commit()

    @_si_cerrada(list)
    def pendientes(self) -> list[tuple[str, str]]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT tipo, rel_path FROM pendientes ORDER BY id"
            ).fetchall()
        return [(r["tipo"], r["rel_path"]) for r in rows]


class BloqueoInstancia:
    """Evita ejecutar dos sincronizadores a la vez sobre la misma carpeta."""

    def __init__(self, lock_path: Path):
        self.lock_path = lock_path
        self._fh = None

    def adquirir(self) -> bool:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.lock_path.open("w")
        try:
            fcntl.flock(self._fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._fh.close()
            self._fh = None
            return False
        self._fh.write(str(Path.home()))
        self._fh.flush()
        return True

    def liberar(self) -> None:
        if self._fh:
            try:
                fcntl.flock(self._fh, fcntl.LOCK_UN)
            finally:
                self._fh.close()
                self._fh = None

    def __enter__(self) -> bool:
        return self.adquirir()

    def __exit__(self, *exc) -> None:
        self.liberar()
