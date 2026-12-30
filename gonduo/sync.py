"""Motor de sincronización en modo **espejo**.

Diseño
======
Todo el trabajo se hace en **un único hilo** (``_hilo_motor``). El monitor
local (``watchdog``) y el sondeo remoto solo *encolan* trabajo; así no hay dos
hilos tocando la misma base de datos ni la API a la vez, y el razonamiento
sobre bucles es trivial.

Prevención de bucles
--------------------
La clave es el MD5 guardado en la base de datos:

* Cuando descargamos un archivo, guardamos su MD5 **antes** del ``os.replace``.
* El evento de ``inotify`` que dispara esa escritura llega después; al
  procesarlo calculamos el MD5 actual y lo comparamos con el guardado: si son
  iguales, el cambio lo provocó el sincronizador y se ignora.

Además las escrituras se hacen de forma atómica en ``.gonduo-tmp-*`` y luego
``os.replace``, lo que reduce el ruido de eventos y evita descargar/leer
archivos a medio escribir.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from watchdog.events import (
    DirCreatedEvent,
    DirDeletedEvent,
    DirMovedEvent,
    FileCreatedEvent,
    FileDeletedEvent,
    FileModifiedEvent,
    FileMovedEvent,
    FileSystemEventHandler,
)
from watchdog.observers import Observer

from .config import Config
from .estado import EstadoDB, Registro
from .nube.base import ArchivoRemoto, CambioRemoto, ClienteNube, LoteCambios
from .nube.google import ClienteDrive  # noqa: F401 - compatibilidad de imports
from .utils import (
    FOLDER_MIME,
    TEMP_PREFIXES,
    calcular_hash,
    escritura_atomica,
    extension_export,
    nombre_seguro,
    ruta_unica,
)

log = logging.getLogger("gonduo.motor")


class EstadoSync:
    """Estado observable para la bandeja del sistema / CLI."""

    IDLE = "idle"
    SYNCING = "syncing"
    PAUSED = "paused"
    ERROR = "error"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.estado = self.IDLE
        self.ultimo_error: str | None = None
        self.ultima_sync: float | None = None
        self.subidos = 0
        self.bajados = 0
        self._oyentes: list[Callable[[str], None]] = []

    def observar(self, cb: Callable[[str], None]) -> None:
        self._oyentes.append(cb)

    def fijar(self, estado: str, error: str | None = None) -> None:
        with self._lock:
            self.estado = estado
            if error:
                self.ultimo_error = error
            if estado != self.ERROR:
                self.ultimo_error = None
            self.ultima_sync = time.time()
        for cb in list(self._oyentes):
            try:
                cb(estado)
            except Exception:  # pragma: no cover - no romper por un oyente
                log.debug("Oyente de estado falló", exc_info=True)


@dataclass
class EventoLocal:
    accion: str                  # crear | modificar | borrar | mover
    rel_path: str
    src_rel: str | None = None   # para mover
    es_carpeta: bool = False


@dataclass
class _Pendiente:
    evento: EventoLocal
    cuando: float = field(default_factory=time.monotonic)


class VigilanteLocal(FileSystemEventHandler):
    """Traduce eventos de ``inotify`` a entradas de la cola del motor."""

    def __init__(self, motor: MotorSync):
        self.motor = motor

    # -- helpers ---------------------------------------------------------
    def _rel(self, ruta: str) -> str | None:
        try:
            rel = Path(ruta).relative_to(self.motor.config.sync_folder)
        except ValueError:
            return None
        texto = rel.as_posix()
        if any(parte.startswith(TEMP_PREFIXES) for parte in rel.parts):
            return None
        if texto in ("", "."):
            return None
        if self.motor.esta_suprimida(texto):
            return None
        return texto

    def _ignorado(self, rel: str) -> bool:
        return self.motor.esta_ignorada(rel)

    def _encolar(self, accion: str, ruta: str, es_carpeta: bool = False, src: str | None = None):
        rel = self._rel(ruta)
        if rel is None or self._ignorado(rel):
            return
        if accion in ("crear", "modificar") and not self.motor.debe_sincronizar(rel):
            return
        evento = EventoLocal(accion=accion, rel_path=rel, es_carpeta=es_carpeta)
        if src is not None:
            evento.src_rel = self._rel(src)
        self.motor.encolar_local(evento)

    # -- eventos ---------------------------------------------------------
    def on_created(self, event):
        if isinstance(event, DirCreatedEvent):
            self._encolar("crear", event.src_path, es_carpeta=True)
        elif isinstance(event, FileCreatedEvent):
            self._encolar("crear", event.src_path)

    def on_modified(self, event):
        if isinstance(event, FileModifiedEvent):
            self._encolar("modificar", event.src_path)

    def on_deleted(self, event):
        if isinstance(event, DirDeletedEvent):
            self._encolar("borrar", event.src_path, es_carpeta=True)
        elif isinstance(event, FileDeletedEvent):
            self._encolar("borrar", event.src_path)

    def on_moved(self, event):
        if isinstance(event, (DirMovedEvent, FileMovedEvent)):
            es_dir = isinstance(event, DirMovedEvent)
            self._encolar("mover", event.dest_path, es_carpeta=es_dir, src=event.src_path)


class MotorSync:
    """Coordina estado local, watcher y API."""

    def __init__(self, config: Config, db: EstadoDB, cliente: ClienteNube):
        self.config = config
        self.db = db
        self.drive = cliente
        self.algoritmo_hash = getattr(cliente, "algoritmo_hash", "md5")
        self.estado = EstadoSync()

        self._cola: queue.Queue[EventoLocal] = queue.Queue()
        self._parar = threading.Event()
        self._pausado = threading.Event()
        self._despertar = threading.Event()
        self._hilo: threading.Thread | None = None
        self._observer: Observer | None = None

        # Índice en memoria de la nube: file_id -> metadata
        self.remoto: dict[str, ArchivoRemoto] = {}
        self.raiz_remota: str | None = None
        # Coalescencia de eventos locales (debounce)
        self._pendientes: OrderedDict[str, _Pendiente] = OrderedDict()
        # Rutas que estamos modificando nosotros mismos: rel_path -> expiración
        self._suprimidas: dict[str, float] = {}
        # Carpetas locales ya creadas en esta sesión (evita crear duplicados)
        self._carpetas_locales: set[str] = set()

    # ==================================================================
    # API pública
    # ==================================================================
    def arrancar(self) -> None:
        self.config.ensure_dirs()
        if self.raiz_remota is None:
            self.raiz_remota = self.drive.raiz_id()
        log.info("Carpeta raíz remota: %s", self.raiz_remota)

        self._observer = self._crear_observador()
        self._observer.schedule(VigilanteLocal(self), str(self.config.sync_folder), recursive=True)
        self._observer.start()

        self._hilo = threading.Thread(target=self._bucle, name="motor-sync", daemon=True)
        self._hilo.start()
        log.info("Sincronización activa sobre %s", self.config.sync_folder)

    def _crear_observador(self):
        """Crea el observer de ``watchdog`` con fallback a polling.

        Dentro de Flatpak (o con muchos directorios) el límite del host
        ``fs.inotify.max_user_watches`` puede agotarse; en ese caso se sigue
        sincronizando con ``PollingObserver`` en lugar de abortar.
        """
        try:
            return Observer()
        except OSError as exc:  # pragma: no cover - depende del kernel
            log.warning("inotify no disponible (%s); usando PollingObserver", exc)
            from watchdog.observers.polling import PollingObserver

            return PollingObserver(timeout=max(2.0, min(self.config.poll_interval, 10.0)))

    def detener(self) -> None:
        self._parar.set()
        self._despertar.set()
        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=5)
        if self._hilo:
            self._hilo.join(timeout=30)
        log.info("Motor detenido.")

    def pausar(self) -> None:
        self._pausado.set()
        self.estado.fijar(EstadoSync.PAUSED)

    def reanudar(self) -> None:
        self._pausado.clear()
        self._despertar.set()
        self.estado.fijar(EstadoSync.IDLE)

    def encolar_local(self, evento: EventoLocal) -> None:
        if self._parar.is_set():
            return
        self._cola.put(evento)
        self._despertar.set()

    def esta_ignorada(self, rel_path: str) -> bool:
        partes = Path(rel_path).parts
        for patron in self.config.ignore_patterns:
            for parte in partes:
                if Path(parte).match(patron):
                    return True
        return False

    def debe_sincronizar(self, rel_path: str) -> bool:
        if self.config.sync_google_docs:
            return True
        sufijo = Path(rel_path).suffix.lower()
        return sufijo not in {".gdoc", ".gsheet", ".gslides"}

    # -- supresión de ecos ------------------------------------------------
    def suprimir(self, rel_path: str, segundos: float = 10.0) -> None:
        """Ignora eventos locales de ``rel_path`` durante ``segundos``."""
        self._suprimidas[rel_path] = time.monotonic() + segundos

    def esta_suprimida(self, rel_path: str) -> bool:
        expira = self._suprimidas.get(rel_path)
        if expira is None:
            return False
        if time.monotonic() > expira:
            self._suprimidas.pop(rel_path, None)
            return False
        return True

    def _limpiar_supresiones(self) -> None:
        ahora = time.monotonic()
        for rel in [r for r, e in self._suprimidas.items() if e <= ahora]:
            self._suprimidas.pop(rel, None)

    # ==================================================================
    # Bucle principal
    # ==================================================================
    def _bucle(self) -> None:
        self.estado.fijar(EstadoSync.SYNCING)
        try:
            self._escanear_remoto_completo()
            self._reconciliar_inicial()
        except Exception as exc:  # noqa: BLE001
            log.exception("Fallo durante la reconciliación inicial")
            self.estado.fijar(EstadoSync.ERROR, str(exc))

        proximo_sondeo = time.monotonic() + self.config.poll_interval

        while not self._parar.is_set():
            if self._pausado.is_set():
                self._parar.wait(1.0)
                continue

            # 1) Drenar eventos locales acumulados
            self._drenar_cola()

            # 2) Vaciar pendientes ya "estabilizados" (debounce)
            self._procesar_pendientes()
            self._limpiar_supresiones()

            # 3) Sondeo remoto
            if time.monotonic() >= proximo_sondeo:
                try:
                    self._procesar_cambios_remotos()
                    self._reintentar_pendientes()
                except Exception as exc:  # noqa: BLE001
                    log.exception("Error en el sondeo remoto")
                    self.estado.fijar(EstadoSync.ERROR, str(exc))
                proximo_sondeo = time.monotonic() + self.config.poll_interval

            if self.estado.estado != EstadoSync.ERROR:
                self.estado.fijar(EstadoSync.SYNCING)

            espera = min(1.0, max(0.05, proximo_sondeo - time.monotonic()))
            self._despertar.wait(espera)
            self._despertar.clear()

        if self._observer:
            self._observer.stop()

    def _drenar_cola(self) -> None:
        limite = time.monotonic() + 5.0
        while not self._cola.empty() and time.monotonic() < limite:
            try:
                evento = self._cola.get_nowait()
            except queue.Empty:
                break
            if evento.accion == "crear" and evento.es_carpeta:
                self._asegurar_carpeta_local(evento.rel_path)
                continue
            if evento.accion == "borrar" and evento.es_carpeta:
                self._borrar_carpeta_local(evento.rel_path)
                self._pendientes.pop(evento.rel_path, None)
                continue
            # Coalescencia: un mismo archivo se reprograma con cada evento
            self._pendientes[evento.rel_path] = _Pendiente(evento)
            self._pendientes.move_to_end(evento.rel_path)

    def _procesar_pendientes(self) -> None:
        ahora = time.monotonic()
        listos = [
            (rel, p)
            for rel, p in self._pendientes.items()
            if ahora - p.cuando >= self.config.debounce
        ]
        for rel, pendiente in listos:
            self._pendientes.pop(rel, None)
            try:
                self._aplicar_local(pendiente.evento)
            except Exception as exc:  # noqa: BLE001
                log.exception("Error procesando cambio local %s", rel)
                self.estado.fijar(EstadoSync.ERROR, str(exc))
                self.db.encolar("subir" if pendiente.evento.accion != "borrar" else "borrar", rel)

    # ==================================================================
    # Escaneo e índice remoto
    # ==================================================================
    def _escanear_remoto_completo(self) -> None:
        assert self.raiz_remota
        log.info("Escaneando la nube...")
        self.remoto.clear()
        pila = [self.raiz_remota]
        while pila:
            padre = pila.pop()
            for hijo in self.drive.listar_hijos(padre):
                if hijo.es_boveda_personal:
                    log.debug("Bóveda personal de OneDrive ignorada: %s", hijo.name)
                    continue
                self.remoto[hijo.id] = hijo
                if hijo.es_carpeta:
                    pila.append(hijo.id)
        log.info("Nube escaneada: %d elementos", len(self.remoto))

    def _padre_de(self, file_id: str) -> str | None:
        archivo = self.remoto.get(file_id)
        if archivo and archivo.parents:
            return archivo.parents[0]
        return None

    def _obtener_remoto(self, file_id: str) -> ArchivoRemoto | None:
        """Devuelve la metadata del archivo, pidiéndola a la API si no está indexada."""
        archivo = self.remoto.get(file_id)
        if archivo is not None:
            return archivo
        archivo = self.drive.obtener(file_id)
        if archivo is not None:
            self.remoto[file_id] = archivo
        return archivo

    def rel_de_remoto(self, file_id: str) -> str | None:
        """Calcula la ruta local relativa de un ``file_id`` remoto.

        Si algún eslabón de la cadena de padres aún no está en el índice (el
        feed de cambios no garantiza orden padre-hijo), se consulta a la API y
        se cachea. Devuelve ``None`` solo si el archivo no cuelga de la raíz.
        """
        partes: list[str] = []
        actual = file_id
        vistos: set[str] = set()
        while actual and actual != self.raiz_remota:
            if actual in vistos:
                log.warning("Ciclo detectado en la jerarquía de %s", file_id)
                return None
            vistos.add(actual)
            archivo = self._obtener_remoto(actual)
            if archivo is None:
                return None
            nombre = archivo.name
            if archivo.es_google_app and self.config.sync_google_docs:
                ext = extension_export(archivo.mime_type)
                if ext:
                    nombre = f"{nombre}{ext}"
            partes.append(nombre_seguro(nombre))
            actual = (archivo.parents or [None])[0]
        if actual != self.raiz_remota:
            return None
        return "/".join(reversed(partes)) or None

    def _id_remoto_para_rel(self, rel_dir: str) -> str:
        """Devuelve el id remoto de una carpeta local, creándola si hace falta."""
        assert self.raiz_remota
        if rel_dir in ("", "."):
            return self.raiz_remota

        reg = self.db.obtener_por_ruta(rel_dir)
        if reg:
            return reg.file_id

        padre = self._id_remoto_para_rel(str(Path(rel_dir).parent))
        nombre = Path(rel_dir).name
        file_id = self.drive.crear_carpeta(nombre, padre)
        log.info("[LOCAL -> NUBE] Carpeta creada: %s", rel_dir)
        self.db.upsert(
            file_id=file_id,
            local_path=rel_dir,
            parent_id=padre,
            nombre=nombre,
            mime=FOLDER_MIME,
            es_carpeta=1,
        )
        self.remoto[file_id] = ArchivoRemoto(
            id=file_id, name=nombre, mime_type=FOLDER_MIME, parents=[padre]
        )
        return file_id

    # ==================================================================
    # Reconciliación inicial
    # ==================================================================
    def _reconciliar_inicial(self) -> None:
        """Compara nube y disco y aplica la unión de ambos lados."""
        log.info("Reconciliando estado inicial...")
        # 1) Bajar lo que está en la nube y no en disco (o desactualizado)
        for file_id in list(self.remoto):
            self._aplicar_remoto_id(file_id, motivo="inicial")

        # 2) Subir lo que está en disco y no en la nube
        for rel in self._listar_disco():
            if self.db.obtener_por_ruta(rel):
                continue
            if self.esta_ignorada(rel):
                continue
            self._aplicar_local(EventoLocal(accion="crear", rel_path=rel))

        self.estado.fijar(EstadoSync.IDLE)
        log.info("Reconciliación inicial finalizada.")

    def _listar_disco(self) -> list[str]:
        base = self.config.sync_folder
        resultado: list[str] = []
        for ruta in base.rglob("*"):
            if any(parte.startswith(TEMP_PREFIXES) for parte in ruta.parts):
                continue
            try:
                rel = ruta.relative_to(base).as_posix()
            except ValueError:
                continue
            if ruta.is_dir() or self.esta_ignorada(rel):
                continue
            resultado.append(rel)
        return resultado

    # ==================================================================
    # Aplicar cambios locales -> nube
    # ==================================================================
    def _aplicar_local(self, evento: EventoLocal) -> None:
        if self._pausado.is_set():
            self._pendientes[evento.rel_path] = _Pendiente(evento)
            return

        if evento.accion == "borrar":
            self._borrar_en_nube(evento.rel_path)
            return
        if evento.accion == "mover":
            self._mover_en_nube(evento)
            return
        self._subir(evento.rel_path)

    # -- subir -----------------------------------------------------------
    def _subir(self, rel: str) -> None:
        abs_path = self.config.sync_folder / rel
        if not abs_path.exists() or abs_path.is_dir():
            return
        if self.esta_ignorada(rel):
            return

        md5 = calcular_hash(abs_path, self.algoritmo_hash)
        reg = self.db.obtener_por_ruta(rel)

        # ¿Es un eco de nuestra propia descarga?
        if reg and reg.md5 == md5:
            if reg.en_nube:
                # El usuario volvió a poner la copia local: ya no es solo-nube.
                self.db.actualizar_flags(reg.file_id, en_nube=False)
            log.debug("Sin cambios reales en %s (eco ignorado)", rel)
            return

        parent_id = self._id_remoto_para_rel(str(Path(rel).parent))

        try:
            if reg is None:
                remoto = self.drive.subir(abs_path, abs_path.name, parent_id)
                self.remoto[remoto.id] = remoto
                stat = abs_path.stat()
                self.db.upsert(
                    file_id=remoto.id,
                    local_path=rel,
                    parent_id=parent_id,
                    nombre=remoto.name,
                    mime=remoto.mime_type,
                    md5=remoto.md5 or md5,
                    mtime=stat.st_mtime,
                    size=stat.st_size,
                    es_carpeta=0,
                    en_nube=0,
                    remoto_mtime=remoto.modified_time,
                )
                self.db.desencolar("subir", rel)
                self.estado.subidos += 1
                log.info("[LOCAL -> NUBE] Subido %s", rel)
                return

            if reg.es_carpeta:
                return

            # ¿Cambió también en la nube desde la última sincronización?
            remoto_actual = self.remoto.get(reg.file_id)
            if remoto_actual and remoto_actual.md5 and reg.md5 and remoto_actual.md5 != reg.md5:
                log.warning("[CONFLICTO] %s cambió en local y en la nube", rel)
                self._registrar_conflicto_local(rel)
                return

            remoto = self.drive.subir(
                abs_path, abs_path.name, parent_id, file_id=reg.file_id
            )
            self.remoto[remoto.id] = remoto
            stat = abs_path.stat()
            self.db.actualizar_md5(remoto.id, remoto.md5 or md5, stat.st_mtime, stat.st_size)
            self.db.upsert(
                file_id=remoto.id,
                local_path=rel,
                parent_id=parent_id,
                nombre=remoto.name,
                mime=remoto.mime_type,
                md5=remoto.md5 or md5,
                mtime=stat.st_mtime,
                size=stat.st_size,
                es_carpeta=0,
                en_nube=0,
                remoto_mtime=remoto.modified_time,
            )
            self.db.desencolar("subir", rel)
            self.estado.subidos += 1
            log.info("[LOCAL -> NUBE] Actualizado %s", rel)
        except Exception as exc:  # noqa: BLE001
            log.exception("No se pudo subir %s", rel)
            self.db.encolar("subir", rel)
            self.estado.fijar(EstadoSync.ERROR, str(exc))

    # -- borrar ----------------------------------------------------------
    def _borrar_en_nube(self, rel: str) -> None:
        reg = self.db.obtener_por_ruta(rel)
        if reg is None:
            return
        if reg.en_nube:
            # Archivado "solo en la nube": el hueco local desapareció a
            # propósito; no se debe borrar la copia remota.
            log.debug("Ignorado borrado local de %s (solo en la nube)", rel)
            self.db.desencolar("borrar", rel)
            return
        try:
            self.drive.borrar(reg.file_id, a_papelera=self.config.trash_on_delete)
            self.db.olvidar(reg.file_id)
            self.remoto.pop(reg.file_id, None)
            self.db.desencolar("borrar", rel)
            log.info("[LOCAL -> NUBE] Borrado remoto de %s", rel)
        except Exception as exc:  # noqa: BLE001
            log.exception("No se pudo borrar %s en la nube", rel)
            self.db.encolar("borrar", rel)
            self.estado.fijar(EstadoSync.ERROR, str(exc))

    def _borrar_carpeta_local(self, rel: str) -> None:
        """Borra recursivamente en la nube lo que había bajo una carpeta local."""
        prefijo = rel.rstrip("/") + "/"
        for reg in reversed(self.db.listar()):
            if reg.local_path and reg.local_path.startswith(prefijo):
                try:
                    self.drive.borrar(reg.file_id, a_papelera=self.config.trash_on_delete)
                    self.db.olvidar(reg.file_id)
                    self.remoto.pop(reg.file_id, None)
                except Exception:  # noqa: BLE001
                    log.exception("No se pudo borrar %s", reg.local_path)
        reg = self.db.obtener_por_ruta(rel)
        if reg:
            try:
                self.drive.borrar(reg.file_id, a_papelera=self.config.trash_on_delete)
            except Exception:  # noqa: BLE001
                log.debug("Carpeta ya inexistente en la nube: %s", rel)
            self.db.olvidar(reg.file_id)

    # -- mover -----------------------------------------------------------
    def _mover_en_nube(self, evento: EventoLocal) -> None:
        origen = evento.src_rel
        destino = evento.rel_path
        if not origen or origen == destino:
            return
        reg = self.db.obtener_por_ruta(origen)
        if reg is None:
            # No lo conocíamos (p. ej. creado mientras el motor estaba parado)
            abs_destino = self.config.sync_folder / destino
            if abs_destino.is_dir():
                self._asegurar_carpeta_local(destino)
                for rel in self._listar_disco():
                    if rel.startswith(destino.rstrip("/") + "/"):
                        self._subir(rel)
            else:
                self._subir(destino)
            return

        abs_destino = self.config.sync_folder / destino
        if not abs_destino.exists():
            # El destino desapareció: si el origen tampoco está, es un borrado.
            if not (self.config.sync_folder / origen).exists():
                self._borrar_en_nube(origen)
            return

        nuevo_parent = self._id_remoto_para_rel(str(Path(destino).parent))
        antiguo_parent = self._padre_de(reg.file_id)
        try:
            if nuevo_parent != antiguo_parent:
                self.drive.mover_remoto(reg.file_id, nuevo_parent, antiguo_parent)
            if Path(destino).name != reg.nombre:
                self.drive.renombrar(reg.file_id, Path(destino).name)
        except Exception as exc:  # noqa: BLE001
            log.exception("No se pudo mover %s en la nube", origen)
            self.estado.fijar(EstadoSync.ERROR, str(exc))
            return

        # Renombrado/movimiento local de una carpeta: reubica a los descendientes
        if reg.es_carpeta:
            prefijo = origen.rstrip("/") + "/"
            nuevo_prefijo = destino.rstrip("/") + "/"
            for hijo in self.db.listar():
                if hijo.local_path and hijo.local_path.startswith(prefijo):
                    hijo_rel = nuevo_prefijo + hijo.local_path[len(prefijo):]
                    self.db.mover(hijo.file_id, hijo_rel)
            self._carpetas_locales.add(destino)

        self.db.upsert(
            file_id=reg.file_id,
            local_path=destino,
            parent_id=nuevo_parent,
            nombre=Path(destino).name,
            mime=reg.mime,
            md5=reg.md5,
            mtime=reg.mtime,
            size=reg.size,
            es_carpeta=int(reg.es_carpeta),
        )
        log.info("[LOCAL -> NUBE] Movido %s -> %s", origen, destino)

    def _asegurar_carpeta_local(self, rel: str) -> None:
        if rel in self._carpetas_locales:
            return
        if self.db.obtener_por_ruta(rel):
            self._carpetas_locales.add(rel)
            return
        abs_path = self.config.sync_folder / rel
        if not abs_path.is_dir():
            return
        try:
            self._id_remoto_para_rel(rel)
            self._carpetas_locales.add(rel)
        except Exception:  # noqa: BLE001
            log.exception("No se pudo crear la carpeta %s", rel)

    # -- conflictos ------------------------------------------------------
    def _registrar_conflicto_local(self, rel: str) -> None:
        """Conserva la versión local como archivo nuevo y baja la versión remota."""
        abs_path = self.config.sync_folder / rel
        if not abs_path.exists():
            return
        copia = ruta_unica(
            abs_path.with_name(
                f"{abs_path.stem} (conflicto {self.config.device_name} "
                f"{datetime.now():%Y%m%d-%H%M%S}){abs_path.suffix}"
            )
        )
        abs_path.replace(copia)
        rel_copia = copia.relative_to(self.config.sync_folder).as_posix()
        self.suprimir(rel_copia, segundos=3.0)
        self.suprimir(rel)
        log.warning("Versión local preservada como %s", copia.name)
        self._subir(rel_copia)
        reg = self.db.obtener_por_ruta(rel)
        if reg:
            self._aplicar_remoto_id(reg.file_id, motivo="conflicto")

    # ==================================================================
    # Aplicar cambios nube -> local
    # ==================================================================
    @staticmethod
    def _normalizar_lote(resultado) -> LoteCambios:
        if isinstance(resultado, LoteCambios):
            return resultado
        # Compatibilidad con clientes/dobles que devuelven la tupla antigua.
        cambios, siguiente, nuevo_inicio = resultado
        return LoteCambios(list(cambios), siguiente, nuevo_inicio)

    @staticmethod
    def _normalizar_cambio(cambio) -> CambioRemoto:
        if isinstance(cambio, CambioRemoto):
            return cambio
        # Compatibilidad con el formato crudo de Google.
        file_id = cambio.get("fileId") or ""
        if cambio.get("removed"):
            return CambioRemoto(file_id=file_id, eliminado=True)
        datos = cambio.get("file")
        archivo = ArchivoRemoto.desde_api(datos) if datos else None
        return CambioRemoto(file_id=file_id, eliminado=False, archivo=archivo)

    def _procesar_cambios_remotos(self) -> None:
        token = self.db.obtener_meta("startPageToken") or self.drive.token_inicial()
        self.db.guardar_meta("startPageToken", token)

        cambios_procesados = 0
        while True:
            lote = self._normalizar_lote(self.drive.listar_cambios(token))
            for cambio_crudo in lote.cambios:
                cambio = self._normalizar_cambio(cambio_crudo)
                try:
                    self._aplicar_cambio(cambio)
                    cambios_procesados += 1
                except Exception:  # noqa: BLE001
                    log.exception("Error aplicando cambio remoto %s", cambio.file_id)

            if lote.token_reinicio:
                self.db.guardar_meta("startPageToken", lote.token_reinicio)
            if not lote.siguiente:
                break
            token = lote.siguiente

        if cambios_procesados:
            log.info("[NUBE -> LOCAL] %d cambios aplicados", cambios_procesados)
            self.estado.fijar(EstadoSync.IDLE)

    def _aplicar_cambio(self, cambio: CambioRemoto | dict) -> None:
        if isinstance(cambio, dict):
            cambio = self._normalizar_cambio(cambio)
        file_id = cambio.file_id
        if not file_id or file_id == self.raiz_remota:
            return

        if cambio.eliminado:
            self._remoto_eliminado(file_id)
            return

        archivo = cambio.archivo or self.drive.obtener(file_id)
        if archivo is None or archivo.trashed:
            self._remoto_eliminado(file_id)
            return

        self.remoto[file_id] = archivo
        self._aplicar_remoto_id(file_id, motivo="cambio")

    def _remoto_eliminado(self, file_id: str, resubir_si_modificado: bool = True) -> None:
        reg = self.db.obtener(file_id)
        self.remoto.pop(file_id, None)
        if reg is None or not reg.local_path:
            return

        abs_path = self.config.sync_folder / reg.local_path
        if reg.es_carpeta:
            self._borrar_carpeta_en_disco(reg.local_path)
            self.db.olvidar(file_id)
            return

        if not abs_path.exists():
            self.db.olvidar(file_id)
            return

        if resubir_si_modificado:
            # Si el archivo local cambió, no perdemos los datos: se conserva y sube.
            try:
                md5_local = calcular_hash(abs_path, self.algoritmo_hash)
            except OSError:
                self.db.olvidar(file_id)
                return

            if reg.md5 and md5_local != reg.md5:
                log.warning(
                    "[CONFLICTO] %s borrado en la nube pero modificado en local",
                    reg.local_path,
                )
                self.db.olvidar(file_id)
                self._subir(reg.local_path)
                return

        self.suprimir(reg.local_path)
        abs_path.unlink(missing_ok=True)
        self.db.olvidar(file_id)
        log.info("[NUBE -> LOCAL] Eliminado %s", reg.local_path)

    def _borrar_carpeta_en_disco(self, rel: str) -> None:
        import shutil

        self.suprimir(rel, segundos=30.0)
        abs_path = self.config.sync_folder / rel
        if abs_path.is_dir():
            shutil.rmtree(abs_path, ignore_errors=True)
            log.info("[NUBE -> LOCAL] Carpeta eliminada %s", rel)
        prefijo = rel.rstrip("/") + "/"
        for reg in self.db.listar():
            if reg.local_path and reg.local_path.startswith(prefijo):
                self.suprimir(reg.local_path, segundos=30.0)
                self.db.olvidar(reg.file_id)

    def _aplicar_remoto_id(self, file_id: str, motivo: str = "cambio") -> None:
        archivo = self.remoto.get(file_id) or self.drive.obtener(file_id)
        if archivo is None or archivo.trashed:
            self._remoto_eliminado(file_id)
            return
        self.remoto[file_id] = archivo

        if archivo.es_shortcut:
            log.debug("Atajo ignorado: %s", archivo.name)
            return

        if archivo.es_boveda_personal:
            log.debug("Bóveda personal de OneDrive ignorada: %s", archivo.name)
            return

        rel = self.rel_de_remoto(file_id)
        if rel is None:
            # El elemento ya no cuelga de la carpeta sincronizada (lo movieron
            # fuera o a "Compartido conmigo"): el espejo debe eliminarlo.
            reg_huerfano = self.db.obtener(file_id)
            if reg_huerfano and reg_huerfano.local_path:
                log.info(
                    "[NUBE -> LOCAL] %s salió de la carpeta sincronizada; se elimina en local",
                    reg_huerfano.local_path,
                )
                self._remoto_eliminado(file_id, resubir_si_modificado=False)
            return

        # ¿Renombrado o movido en la nube? La ruta calculada ya no coincide
        # con la que teníamos registrada.
        reg = self.db.obtener(file_id)
        if reg and reg.local_path and reg.local_path != rel:
            self._reubicar_local(reg, rel)

        abs_path = self.config.sync_folder / rel
        if archivo.es_carpeta:
            abs_path.mkdir(parents=True, exist_ok=True)
            self.db.upsert(
                file_id=file_id,
                local_path=rel,
                parent_id=(archivo.parents or [None])[0],
                nombre=archivo.name,
                mime=archivo.mime_type,
                es_carpeta=1,
                md5=None,
                mtime=None,
                size=None,
            )
            self._carpetas_locales.add(rel)
            return

        # ¿Marcado como "solo en la nube"? Se actualiza la huella sin bajar
        # el contenido; se descargará al abrirlo o al fijarlo en el equipo.
        if reg is not None and reg.en_nube and not abs_path.exists():
            self.db.upsert(
                file_id=file_id,
                local_path=rel,
                parent_id=(archivo.parents or [None])[0],
                nombre=archivo.name,
                mime=archivo.mime_type,
                md5=archivo.md5 or reg.md5,
                size=archivo.size,
                es_carpeta=0,
                remoto_mtime=archivo.modified_time,
            )
            log.debug("Solo en la nube: %s (huella actualizada)", rel)
            return

        # Archivo: ¿hay que descargar?
        # Se comparan hash (Google MD5 / OneDrive SHA-1) y, cuando el
        # proveedor no expone hash, la huella tamano + modifiedTime.
        mismo_hash = bool(reg and reg.md5 and archivo.md5 and reg.md5 == archivo.md5)
        misma_huella = bool(
            reg is not None
            and archivo.md5 is None
            and reg.md5 is None
            and reg.remoto_mtime is not None
            and reg.remoto_mtime == archivo.modified_time
            and reg.size == archivo.size
        )
        if abs_path.exists() and reg is not None and (mismo_hash or misma_huella):
            log.debug("Sin cambios en la nube para %s", rel)
            return

        # Conflicto: el local cambió respecto a lo que sincronizamos
        if abs_path.exists() and reg and reg.md5:
            try:
                md5_disco = calcular_hash(abs_path, self.algoritmo_hash)
            except OSError:
                md5_disco = None
            if md5_disco and md5_disco != reg.md5:
                destino = ruta_unica(
                    abs_path.with_name(
                        f"{abs_path.stem} (conflicto {self.config.device_name} "
                        f"{datetime.now():%Y%m%d-%H%M%S}){abs_path.suffix}"
                    )
                )
                abs_path.replace(destino)
                log.warning("[CONFLICTO] Versión local guardada como %s", destino.name)
                rel_destino = destino.relative_to(self.config.sync_folder).as_posix()
                self.suprimir(rel_destino, segundos=3.0)
                self.encolar_local(EventoLocal(accion="crear", rel_path=rel_destino))

        self._descargar(archivo, abs_path, rel)

    def _descargar(self, archivo: ArchivoRemoto, abs_path: Path, rel: str) -> None:
        self.suprimir(rel)
        try:
            if archivo.es_google_app:
                if not self.config.sync_google_docs:
                    return
                if not extension_export(archivo.mime_type):
                    log.debug("Tipo de Google no exportable: %s (%s)", archivo.name, archivo.mime_type)
                    return

                def escribir(fh):
                    self.drive.exportar(archivo.id, archivo.mime_type, fh)

                escritura_atomica(abs_path, escribir)
            else:
                # ``MediaIoBaseDownload`` escribe sobre un objeto archivo, así
                # que lo adaptamos al descriptor temporal abierto.
                escritura_atomica(
                    abs_path, lambda fh: self._descargar_a_fichero(archivo, fh)
                )

            stat = abs_path.stat()
            md5 = calcular_hash(abs_path, self.algoritmo_hash)
            self.db.upsert(
                file_id=archivo.id,
                local_path=rel,
                parent_id=(archivo.parents or [None])[0],
                nombre=archivo.name,
                mime=archivo.mime_type,
                md5=md5,
                mtime=stat.st_mtime,
                size=stat.st_size,
                es_carpeta=0,
                en_nube=0,
                remoto_mtime=archivo.modified_time,
            )
            self.estado.bajados += 1
            log.info("[NUBE -> LOCAL] Descargado %s", rel)
        except Exception as exc:  # noqa: BLE001
            log.exception("No se pudo descargar %s", rel)
            self.estado.fijar(EstadoSync.ERROR, str(exc))

    def _descargar_a_fichero(self, archivo: ArchivoRemoto, fh) -> None:
        """Descarga escribiendo directamente en el descriptor temporal."""
        self.drive.descargar_a_fichero(archivo.id, fh)

    # -- reubicación por renombrado/movimiento remoto ---------------------
    def _reubicar_local(self, reg: Registro, nuevo_rel: str) -> None:
        """Mueve en disco el elemento (y su contenido) a su nueva ruta remota."""
        antiguo = reg.local_path
        origen = self.config.sync_folder / antiguo
        destino = self.config.sync_folder / nuevo_rel
        if origen == destino:
            return

        self.suprimir(antiguo, segundos=30.0)
        if reg.es_carpeta:
            prefijo = antiguo.rstrip("/") + "/"
            for hijo in self.db.listar():
                if hijo.local_path and hijo.local_path.startswith(prefijo):
                    self.suprimir(hijo.local_path, segundos=30.0)

        if origen.exists():
            destino.parent.mkdir(parents=True, exist_ok=True)
            try:
                origen.replace(destino)
            except OSError:
                log.warning("No se pudo mover %s a %s", antiguo, nuevo_rel)
                return

        # Actualiza registros (y descendientes si es carpeta)
        if reg.es_carpeta:
            prefijo = antiguo.rstrip("/") + "/"
            nuevo_prefijo = nuevo_rel.rstrip("/") + "/"
            for hijo in self.db.listar():
                if hijo.local_path and hijo.local_path.startswith(prefijo):
                    hijo_rel = nuevo_prefijo + hijo.local_path[len(prefijo):]
                    self.db.mover(hijo.file_id, hijo_rel)
        self.db.mover(reg.file_id, nuevo_rel)
        self.db.upsert(
            file_id=reg.file_id,
            local_path=nuevo_rel,
            parent_id=reg.parent_id,
            nombre=Path(nuevo_rel).name,
            mime=reg.mime,
            md5=reg.md5,
            mtime=reg.mtime,
            size=reg.size,
            es_carpeta=int(reg.es_carpeta),
        )
        log.info("[NUBE -> LOCAL] Reubicado %s -> %s", antiguo, nuevo_rel)

    # ==================================================================
    # Reintentos de la cola persistente
    # ==================================================================
    def _reintentar_pendientes(self) -> None:
        for tipo, rel in self.db.pendientes():
            try:
                if tipo == "subir":
                    self._subir(rel)
                else:
                    self._borrar_en_nube(rel)
            except Exception:  # noqa: BLE001
                log.exception("Reintento fallido para %s", rel)

    # ==================================================================
    # Operaciones bajo demanda de la interfaz (solo nube / fijar)
    # ==================================================================
    def rel_de_ruta_local(self, ruta: Path | str) -> str | None:
        """Ruta relativa dentro de la carpeta espejo (``None`` si está fuera)."""
        try:
            rel = Path(ruta).resolve().relative_to(self.config.sync_folder)
        except ValueError:
            return None
        return rel.as_posix() or None

    def estado_de(self, rel_path: str) -> str:
        """Estado de sincronización de una ruta relativa a la carpeta espejo.

        Valores: ``sincronizado``, ``fijado``, ``pendiente``, ``solo_nube`` y
        ``conflicto``. La GUI lo traduce a iconos/etiquetas de la columna *Status*.
        """
        rel = rel_path.replace("\\", "/").strip("/")
        if not rel:
            return "sincronizado"
        reg = self.db.obtener_por_ruta(rel)
        abs_path = self.config.sync_folder / rel
        existe = abs_path.exists()
        if reg is None:
            return "pendiente" if existe else "solo_nube"
        if reg.es_carpeta:
            return "fijado" if reg.fijado else "sincronizado"
        if reg.en_nube or not existe:
            return "solo_nube"
        if reg.fijado:
            return "fijado"
        try:
            stat = abs_path.stat()
        except OSError:
            return "solo_nube"
        cambio_posible = stat.st_size != reg.size or (
            reg.mtime is not None and abs(reg.mtime - stat.st_mtime) > 1e-3
        )
        if cambio_posible and reg.md5:
            try:
                actual = calcular_hash(abs_path, self.algoritmo_hash)
            except OSError:
                return "pendiente"
            if actual != reg.md5:
                remoto = self.remoto.get(reg.file_id)
                if remoto and remoto.md5 and remoto.md5 != reg.md5:
                    return "conflicto"
                return "pendiente"
        remoto = self.remoto.get(reg.file_id)
        if reg.md5 and remoto and remoto.md5 and remoto.md5 != reg.md5:
            return "pendiente"
        return "sincronizado"

    def fijar_local(self, rel_path: str) -> bool:
        """«Always keep on this device»: fija la ruta y la descarga si falta."""
        rel = rel_path.replace("\\", "/").strip("/")
        reg = self.db.obtener_por_ruta(rel)
        if reg is None:
            return False
        self.db.actualizar_flags(reg.file_id, fijado=True)
        if reg.en_nube or not (self.config.sync_folder / rel).exists():
            return self.descargar_archivo(rel)
        return True

    def liberar_espacio(self, rel_path: str) -> bool:
        """«Free up space»: borra la copia local y conserva la remota."""
        rel = rel_path.replace("\\", "/").strip("/")
        reg = self.db.obtener_por_ruta(rel)
        if reg is None or reg.es_carpeta or reg.fijado:
            return False
        abs_path = self.config.sync_folder / rel
        if not abs_path.exists():
            self.db.actualizar_flags(reg.file_id, en_nube=True)
            return True
        if reg.md5:
            try:
                actual = calcular_hash(abs_path, self.algoritmo_hash)
            except OSError:
                return False
            if actual != reg.md5:
                log.warning("No se libera %s: tiene cambios locales sin subir", rel)
                return False
        self.suprimir(rel, segundos=60.0)
        self._pendientes.pop(rel, None)
        try:
            abs_path.unlink()
        except OSError:
            return False
        self.db.actualizar_flags(reg.file_id, en_nube=True)
        log.info("[LOCAL] Espacio liberado: %s (solo en nube)", rel)
        return True

    def descargar_archivo(self, rel_path: str, progreso=None) -> bool:
        """Descarga bajo demanda un archivo marcado como *solo en la nube*."""
        rel = rel_path.replace("\\", "/").strip("/")
        abs_path = self.config.sync_folder / rel
        if abs_path.exists() and abs_path.is_file():
            return True
        reg = self.db.obtener_por_ruta(rel)
        if reg is None:
            return False
        archivo = self.remoto.get(reg.file_id) or self.drive.obtener(reg.file_id)
        if archivo is None or archivo.es_carpeta:
            return False
        self.remoto[reg.file_id] = archivo
        self._descargar(archivo, abs_path, rel)
        return abs_path.exists()

    # ==================================================================
    # Utilidades públicas para el CLI
    # ==================================================================
    def resumen(self) -> dict:
        return {
            "estado": self.estado.estado,
            "archivos": self.db.contar(),
            "remotos_conocidos": len(self.remoto),
            "subidos": self.estado.subidos,
            "bajados": self.estado.bajados,
            "ultima_sync": self.estado.ultima_sync,
            "error": self.estado.ultimo_error,
        }
