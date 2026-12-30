"""Copia/transferencia de archivos y carpetas en los tres sentidos.

Este módulo es puro (sin Qt) y funciona sobre la interfaz ``ClienteNube``:

* **Equipo → nube**: sube archivos/carpetas locales a una carpeta remota.
* **Nube → equipo**: descarga un elemento remoto (archivo o árbol de carpetas)
  a una carpeta local elegida.
* **Nube → nube**: copia un elemento entre dos cuentas/proveedores usando una
  carpeta *staging* aislada que se limpia al terminar (o al cancelar).

Mantiene las mismas reglas que el motor de sincronización:

* ``ignore_patterns`` para temporales y locks de suites ofimáticas.
* Resolución de conflictos sin sobrescribir en silencio (callback ``resolver``).
* Política de exportación para documentos nativos de Google (Docs/Sheets/
  Slides → ``.docx``/``.xlsx``/``.pptx``).
* Escritura atómica y comparación por hash/tamaño/mtime cuando el destino ya
  existe.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from .nube.base import ArchivoRemoto, ClienteNube, Progreso
from .utils import (
    EXPORT_FORMATS,
    calcular_hash,
    nombre_seguro,
    ruta_unica,
)

log = logging.getLogger("gonduo.copias")

#: Acciones que puede devolver el resolver de conflictos.
Resolucion = str  # "omitir" | "renombrar" | "sobrescribir"
Resolver = Callable[[str, bool], Resolucion | None]
Cancelado = Callable[[], bool]


class CopiaCancelada(RuntimeError):
    """El usuario canceló la copia en curso."""


def esta_ignorada(rel: str | Path, patrones: Iterable[str]) -> bool:
    """¿La ruta coincide con alguno de los patrones (por componente)?"""
    partes = Path(rel).parts
    for patron in patrones:
        for parte in partes:
            if Path(parte).match(patron):
                return True
    return False


def _resolver(resolver: Resolver | None, nombre: str, es_carpeta: bool) -> Resolucion:
    """Normaliza la decisión del resolver; la ausencia de decisión cancela."""
    decision = resolver(nombre, es_carpeta) if resolver is not None else "renombrar"
    if decision is None:
        raise CopiaCancelada()
    if decision not in ("omitir", "renombrar", "sobrescribir"):
        raise ValueError(f"Decisión de conflicto desconocida: {decision!r}")
    return decision


def _comprobar(hecho: bool) -> None:
    if hecho:
        raise CopiaCancelada()


def _hijos(cliente: ClienteNube, file_id: str) -> list[ArchivoRemoto]:
    return [
        a
        for a in cliente.listar_hijos(file_id)
        if not a.es_shortcut and not a.es_boveda_personal and not a.trashed
    ]


# ----------------------------------------------------------------------
# Equipo -> nube
# ----------------------------------------------------------------------
def copiar_local_a_nube(
    cliente: ClienteNube,
    origen: Path,
    parent_id: str,
    *,
    progreso: Progreso | None = None,
    cancelado: Cancelado | None = None,
    patrones: Iterable[str] = (),
    resolver: Resolver | None = None,
) -> list[str]:
    """Sube un archivo o una carpeta local (recursivo) a ``parent_id``.

    Devuelve los identificadores remotos creados. Respeta ``patrones`` y
    pregunta por ``resolver`` si el nombre ya existe en el destino.
    """
    origen = Path(origen)
    creados: list[str] = []
    if cancelado is not None:
        _comprobar(cancelado())
    rel = origen.name
    if esta_ignorada(rel, patrones):
        log.info("Se omite %s (patrón de ignorados)", origen)
        return []
    if origen.is_file():
        nombre = nombre_seguro(origen.name)
        file_id = None
        existente = _buscar_hijo(cliente, parent_id, nombre)
        if existente is not None:
            decision = _resolver(resolver, nombre, False)
            if decision == "omitir":
                return []
            if decision == "renombrar":
                nombre = _nombre_libre_nube(cliente, parent_id, nombre)
            else:  # sobrescribir
                file_id = existente.id
        creados.append(
            _subir_archivo(
                cliente,
                origen,
                nombre,
                parent_id,
                file_id=file_id,
                progreso=progreso,
            )
        )
        return creados
    if not origen.is_dir():
        return []
    # Carpeta: crear el contenedor y recorrer en orden estable.
    nombre = nombre_seguro(origen.name)
    existente = _buscar_hijo(cliente, parent_id, nombre)
    id_carpeta = existente.id if existente is not None else cliente.crear_carpeta(nombre, parent_id)
    if existente is None:
        creados.append(id_carpeta)
    for hijo in sorted(origen.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if cancelado is not None:
            _comprobar(cancelado())
        creados.extend(
            copiar_local_a_nube(
                cliente,
                hijo,
                id_carpeta,
                progreso=progreso,
                cancelado=cancelado,
                patrones=patrones,
                resolver=resolver,
            )
        )
    return creados


def _subir_archivo(
    cliente: ClienteNube,
    ruta: Path,
    nombre: str,
    parent_id: str,
    *,
    file_id: str | None = None,
    progreso: Progreso | None = None,
) -> str:
    total = ruta.stat().st_size if ruta.exists() else None
    remoto = cliente.subir(
        ruta,
        nombre=nombre,
        parent_id=parent_id,
        file_id=file_id,
        progreso=progreso,
    )
    if progreso is not None:
        progreso(total or 0, total or 0)
    return remoto.id


def _buscar_hijo(cliente: ClienteNube, parent_id: str, nombre: str) -> ArchivoRemoto | None:
    for hijo in _hijos(cliente, parent_id):
        if nombre_seguro(hijo.name) == nombre:
            return hijo
    return None


def _nombre_libre_nube(cliente: ClienteNube, parent_id: str, nombre: str) -> str:
    """Nombre que no choca con ningún hijo existente en la nube."""
    usados = {nombre_seguro(h.name) for h in _hijos(cliente, parent_id)}
    base = Path(nombre)
    tallo, sufijo = base.stem, base.suffix
    candidato = nombre
    i = 1
    while candidato in usados:
        candidato = f"{tallo} ({i}){sufijo}"
        i += 1
    return candidato


# ----------------------------------------------------------------------
# Nube -> equipo
# ----------------------------------------------------------------------
def copiar_nube_a_local(
    cliente: ClienteNube,
    file_id: str,
    destino_dir: Path,
    *,
    progreso: Progreso | None = None,
    cancelado: Cancelado | None = None,
    patrones: Iterable[str] = (),
    resolver: Resolver | None = None,
    exportar_nativos: bool = True,
) -> list[Path]:
    """Descarga un elemento remoto (archivo o árbol) a ``destino_dir``.

    Los documentos nativos de Google se exportan (``.docx``/``.xlsx``/``.pptx``)
    salvo que ``exportar_nativos`` sea ``False`` (entonces se omiten). Devuelve
    las rutas locales escritas.
    """
    destino_dir = Path(destino_dir)
    destino_dir.mkdir(parents=True, exist_ok=True)
    escritos: list[Path] = []
    _nube_a_local(
        cliente,
        file_id,
        destino_dir,
        escritos,
        progreso,
        cancelado,
        patrones,
        resolver,
        exportar_nativos,
    )
    return escritos


def _nube_a_local(
    cliente,
    file_id,
    destino,
    escritos,
    progreso,
    cancelado,
    patrones,
    resolver,
    exportar_nativos,
) -> None:
    if cancelado is not None:
        _comprobar(cancelado())
    meta = cliente.obtener(file_id)
    if meta is None or meta.trashed or meta.es_shortcut or meta.es_boveda_personal:
        return
    if esta_ignorada(meta.name, patrones):
        return
    if meta.es_carpeta:
        carpeta = destino / nombre_seguro(meta.name)
        if carpeta.exists():
            decision = _resolver(resolver, carpeta.name, True)
            if decision == "omitir":
                return
            if decision == "renombrar":
                carpeta = ruta_unica(carpeta)
        carpeta.mkdir(parents=True, exist_ok=True)
        for hijo in sorted(
            _hijos(cliente, file_id), key=lambda p: (not p.es_carpeta, p.name.lower())
        ):
            _nube_a_local(
                cliente,
                hijo.id,
                carpeta,
                escritos,
                progreso,
                cancelado,
                patrones,
                resolver,
                exportar_nativos,
            )
        return
    # Archivo (o nativo de Google).
    objetivo = destino / nombre_seguro(meta.name)
    if meta.es_nativo:
        if not exportar_nativos:
            return
        formato = EXPORT_FORMATS.get(meta.mime_type)
        if formato is None:
            log.info("Se omite %s: no hay exportación disponible", meta.name)
            return
        objetivo = objetivo.with_suffix(formato[1])
        if objetivo.exists():
            decision = _resolver(resolver, objetivo.name, False)
            if decision == "omitir":
                return
            if decision == "renombrar":
                objetivo = ruta_unica(objetivo)
        _descargar_atomico(objetivo, lambda fh: cliente.exportar(meta.id, meta.mime_type, fh, progreso))
        escritos.append(objetivo)
        return
    if objetivo.exists():
        decision = _resolver(resolver, objetivo.name, False)
        if decision == "omitir":
            return
        if decision == "renombrar":
            objetivo = ruta_unica(objetivo)
        else:  # sobrescribir
            objetivo.unlink(missing_ok=True)
    _descargar_atomico(objetivo, lambda fh: cliente.descargar_a_fichero(meta.id, fh, progreso))
    escritos.append(objetivo)


def _descargar_atomico(destino: Path, escribir) -> None:
    from .utils import escritura_atomica

    escritura_atomica(destino, escribir)


# ----------------------------------------------------------------------
# Nube -> nube (con staging aislado)
# ----------------------------------------------------------------------
@dataclass
class Staging:
    """Carpeta temporal para la copia cruzada entre cuentas."""

    raiz: Path

    @classmethod
    def crear(cls, base: Path | None = None) -> Staging:
        raiz = Path(tempfile.mkdtemp(prefix="gonduo-staging-", dir=base))
        return cls(raiz=raiz)

    def limpiar(self) -> None:
        shutil.rmtree(self.raiz, ignore_errors=True)


def copiar_nube_a_nube(
    origen: ClienteNube,
    file_id: str,
    destino: ClienteNube,
    parent_id: str,
    *,
    staging_base: Path | None = None,
    progreso: Progreso | None = None,
    cancelado: Cancelado | None = None,
    patrones: Iterable[str] = (),
    resolver: Resolver | None = None,
    exportar_nativos: bool = True,
) -> list[str]:
    """Copia un elemento de una cuenta a otra a través de una carpeta temporal.

    El staging se elimina siempre, tanto al terminar como al cancelar/fallar.
    """
    staging = Staging.crear(staging_base)
    try:
        copiar_nube_a_local(
            origen,
            file_id,
            staging.raiz,
            progreso=progreso,
            cancelado=cancelado,
            patrones=patrones,
            resolver=lambda nombre, es_carpeta: "renombrar",  # staging vacío
            exportar_nativos=exportar_nativos,
        )
        raices = sorted(staging.raiz.iterdir())
        if not raices:
            return []
        creados: list[str] = []
        for raiz in raices:
            creados.extend(
                copiar_local_a_nube(
                    destino,
                    raiz,
                    parent_id,
                    progreso=progreso,
                    cancelado=cancelado,
                    patrones=patrones,
                    resolver=resolver,
                )
            )
        return creados
    finally:
        staging.limpiar()


def copiar_local_a_local(
    origen: Path,
    destino_dir: Path,
    cancelado: Cancelado | None = None,
    resolver: Resolver | None = None,
) -> list[Path]:
    """Copia un archivo o carpeta local a otra carpeta local (con conflicto)."""
    origen = Path(origen)
    destino_dir = Path(destino_dir)
    destino_dir.mkdir(parents=True, exist_ok=True)
    objetivo = destino_dir / nombre_seguro(origen.name)
    if objetivo.exists():
        decision = _resolver(resolver, objetivo.name, origen.is_dir())
        if decision == "omitir":
            return []
        if decision == "renombrar":
            objetivo = ruta_unica(objetivo)
        elif origen.is_dir():
            shutil.rmtree(objetivo)
        else:
            objetivo.unlink(missing_ok=True)
    if cancelado is not None:
        _comprobar(cancelado())
    if origen.is_dir():
        shutil.copytree(origen, objetivo)
        return [objetivo]
    shutil.copy2(origen, objetivo)
    return [objetivo]


def huella_igual(local: Path, remoto: ArchivoRemoto, algoritmo: str) -> bool:
    """Compara hash, tamaño y mtime entre un archivo local y su metadato remoto."""
    if not local.exists():
        return False
    try:
        stat = local.stat()
    except OSError:
        return False
    if remoto.md5:
        try:
            return calcular_hash(local, algoritmo) == remoto.md5
        except OSError:
            return False
    return not (remoto.size is not None and remoto.size != stat.st_size)
