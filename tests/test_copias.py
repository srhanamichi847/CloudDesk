"""Pruebas del gestor de copias cruzadas (PC ↔ nube y nube ↔ nube).

Cubren los tres sentidos, la resolución de conflictos sin sobrescribir en
silencio, el respeto de ``ignore_patterns``, la cancelación y la limpieza del
*staging* en la copia entre cuentas.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from gonduo import copias
from gonduo.nube.base import ArchivoRemoto
from gonduo.utils import FOLDER_MIME, GOOGLE_DOCS_MIME


def sha1(datos: bytes) -> str:
    return hashlib.sha1(datos).hexdigest()


class NubeFalsa:
    """Cliente de nube en memoria con soporte para copiar (subir/bajar)."""

    proveedor = "onedrive"
    etiqueta = "Nube"
    etiqueta_raiz = "Nube"
    algoritmo_hash = "sha1"
    soporta_exportacion = True

    def __init__(self) -> None:
        self.archivos: dict[str, ArchivoRemoto] = {}
        self.contenido: dict[str, bytes] = {}
        self._n = 0
        self.raiz = "RAIZ"
        self.archivos[self.raiz] = ArchivoRemoto(
            id=self.raiz, name="Nube", mime_type=FOLDER_MIME
        )

    def _id(self, prefijo="F") -> str:
        self._n += 1
        return f"{prefijo}{self._n}"

    def raiz_id(self) -> str:
        return self.raiz

    def obtener(self, file_id: str) -> ArchivoRemoto | None:
        return self.archivos.get(file_id)

    def listar_hijos(self, parent_id: str) -> list[ArchivoRemoto]:
        return [a for a in self.archivos.values() if (a.parents or [None])[0] == parent_id]

    def buscar(self, texto: str, limite: int = 50):
        return []

    def enlaces(self, file_id: str) -> dict[str, str]:
        return {"web": "", "descarga": ""}

    def info_usuario(self) -> dict:
        return {"nombre": "Ana", "email": "a@example.com", "usado": 0, "limite": 0}

    def token_inicial(self) -> str:
        return "t0"

    def listar_cambios(self, token: str):
        from gonduo.nube.base import LoteCambios

        return LoteCambios([], None, "t1")

    def crear_carpeta(self, nombre: str, parent_id: str) -> str:
        fid = self._id("DIR")
        self.archivos[fid] = ArchivoRemoto(
            id=fid, name=nombre, mime_type=FOLDER_MIME, parents=[parent_id]
        )
        return fid

    def subir(self, ruta_local, nombre, parent_id, file_id=None, mime=None, progreso=None):
        datos = Path(ruta_local).read_bytes()
        if file_id is None:
            file_id = self._id("FILE")
        archivo = ArchivoRemoto(
            id=file_id,
            name=nombre,
            mime_type=mime or "application/octet-stream",
            md5=sha1(datos),
            size=len(datos),
            parents=[parent_id],
            modified_time="2026-01-01T00:00:00Z",
        )
        self.archivos[file_id] = archivo
        self.contenido[file_id] = datos
        if progreso:
            progreso(len(datos), len(datos))
        return archivo

    def renombrar(self, file_id: str, nuevo_nombre: str) -> ArchivoRemoto:
        self.archivos[file_id].name = nuevo_nombre
        return self.archivos[file_id]

    def mover_remoto(self, file_id, nuevo_parent, antiguo_parent=None):
        self.archivos[file_id].parents = [nuevo_parent]
        return self.archivos[file_id]

    def crear(self, nombre, parent_id, mime="application/octet-stream", datos=b""):
        fid = self._id("F")
        self.archivos[fid] = ArchivoRemoto(
            id=fid, name=nombre, mime_type=mime, md5=sha1(datos), size=len(datos),
            parents=[parent_id], modified_time="2026-01-01T00:00:00Z",
        )
        self.contenido[fid] = datos
        return fid

    def borrar(self, file_id: str, a_papelera: bool = True) -> None:
        self.archivos.pop(file_id, None)
        self.contenido.pop(file_id, None)

    def descargar(self, file_id: str, destino: Path, progreso=None) -> None:
        Path(destino).write_bytes(self.contenido[file_id])

    def descargar_a_fichero(self, file_id: str, fh, progreso=None) -> None:
        fh.write(self.contenido[file_id])

    def exportar(self, file_id, mime_origen, buffer, progreso=None) -> None:
        buffer.write(b"exportado")

    def descargar_arbol(self, file_id: str, destino: Path, progreso=None, cancelado=None):
        return super().descargar_arbol(file_id, destino, progreso, cancelado)


def _cancela_despues(veces: int):
    estado = {"n": 0}

    def cancelado() -> bool:
        estado["n"] += 1
        return estado["n"] > veces

    return cancelado


# ----------------------------------------------------------------------
# PC -> nube
# ----------------------------------------------------------------------
def test_pc_a_nube_archivo_y_carpeta(tmp: Path) -> None:
    nube = NubeFalsa()
    archivo = tmp / "hola.txt"
    archivo.write_text("contenido")
    carpeta = tmp / "docs"
    carpeta.mkdir()
    (carpeta / "a.txt").write_text("a")
    (carpeta / "sub").mkdir()
    (carpeta / "sub" / "b.txt").write_text("b")

    copias.copiar_local_a_nube(nube, archivo, nube.raiz)
    hijos = nube.listar_hijos(nube.raiz)
    assert {h.name for h in hijos} == {"hola.txt"}

    copias.copiar_local_a_nube(nube, carpeta, nube.raiz)
    raiz_docs = next(h for h in nube.listar_hijos(nube.raiz) if h.name == "docs")
    assert raiz_docs.es_carpeta
    sub = nube.listar_hijos(raiz_docs.id)
    assert {h.name for h in sub} == {"a.txt", "sub"}
    sub_dir = next(h for h in sub if h.name == "sub")
    assert {h.name for h in nube.listar_hijos(sub_dir.id)} == {"b.txt"}


def test_pc_a_nube_ignora_patrones_y_resuelve_conflicto(tmp: Path) -> None:
    nube = NubeFalsa()
    (tmp / "~$lock.tmp").write_text("temp")
    (tmp / "ok.txt").write_text("ok")
    copias.copiar_local_a_nube(nube, tmp, nube.raiz, patrones=["~$*", "*.tmp"])
    carpeta = next(h for h in nube.listar_hijos(nube.raiz) if h.es_carpeta)
    nombres = {h.name for h in nube.listar_hijos(carpeta.id)}
    assert "~$lock.tmp" not in nombres
    assert "ok.txt" in nombres

    # Conflicto: ya existe «ok.txt» dentro de esa carpeta → se renombra.
    (tmp / "ok.txt").write_text("otro")
    copias.copiar_local_a_nube(
        nube,
        tmp / "ok.txt",
        carpeta.id,
        patrones=["~$*", "*.tmp"],
        resolver=lambda n, c: "renombrar",
    )
    nombres = {h.name for h in nube.listar_hijos(carpeta.id)}
    assert "ok.txt" in nombres and "ok (1).txt" in nombres


def test_pc_a_nube_omite_si_el_resolver_lo_pide(tmp: Path) -> None:
    nube = NubeFalsa()
    (tmp / "x.txt").write_text("x")
    nube.crear("x.txt", nube.raiz, datos=b"viejo")
    ids = copias.copiar_local_a_nube(
        nube, tmp / "x.txt", nube.raiz, resolver=lambda n, c: "omitir"
    )
    assert ids == []
    assert len(nube.listar_hijos(nube.raiz)) == 1


# ----------------------------------------------------------------------
# Nube -> PC
# ----------------------------------------------------------------------
def test_nube_a_pc_descarga_arbol_y_exporta_nativo(tmp: Path) -> None:
    nube = NubeFalsa()
    docs = nube.crear("informe", nube.raiz, mime=GOOGLE_DOCS_MIME, datos=b"")
    carpeta = nube.crear_carpeta("carp", nube.raiz)
    nube.crear("f.txt", carpeta, datos=b"datos")

    destino = tmp / "salida"
    copias.copiar_nube_a_local(nube, carpeta, destino)
    assert (destino / "carp" / "f.txt").read_bytes() == b"datos"

    copias.copiar_nube_a_local(nube, docs, destino)
    assert (destino / "informe.docx").read_bytes() == b"exportado"


def test_nube_a_pc_conflicto_y_cancelacion(tmp: Path) -> None:
    nube = NubeFalsa()
    f1 = nube.crear("a.txt", nube.raiz, datos=b"1")
    nube.crear("b.txt", nube.raiz, datos=b"2")

    destino = tmp / "salida"
    destino.mkdir()
    (destino / "a.txt").write_text("existente")

    copias.copiar_nube_a_local(nube, f1, destino, resolver=lambda n, c: "renombrar")
    assert (destino / "a (1).txt").read_bytes() == b"1"

    # Cancelación a mitad: descarga el primer elemento y aborta en el segundo.
    with pytest.raises(copias.CopiaCancelada):
        copias.copiar_nube_a_local(
            nube,
            nube.raiz,
            destino,
            resolver=lambda n, c: "renombrar",
            cancelado=_cancela_despues(1),
        )


# ----------------------------------------------------------------------
# Nube -> nube
# ----------------------------------------------------------------------
def test_nube_a_nube_copia_entre_cuentas_y_limpia_staging(tmp: Path) -> None:
    origen = NubeFalsa()
    destino = NubeFalsa()
    carp = origen.crear_carpeta("carp", origen.raiz)
    origen.crear("x.txt", carp, datos=b"contenido x")
    origen.crear("doc", carp, mime=GOOGLE_DOCS_MIME, datos=b"")

    copias.copiar_nube_a_nube(origen, carp, destino, destino.raiz)
    raiz_dest = next(h for h in destino.listar_hijos(destino.raiz) if h.name == "carp")
    hijos = destino.listar_hijos(raiz_dest.id)
    nombres = {h.name for h in hijos}
    assert "x.txt" in nombres
    assert "doc.docx" in nombres  # el nativo se exportó antes de subir
    # El staging no deja rastro en /tmp.
    assert not list(Path(tmp).glob("gonduo-staging-*"))


def test_nube_a_nube_cancelacion_no_deja_staging(tmp: Path) -> None:
    origen = NubeFalsa()
    destino = NubeFalsa()
    origen.crear("a.txt", origen.raiz, datos=b"a")
    origen.crear("b.txt", origen.raiz, datos=b"b")

    with pytest.raises(copias.CopiaCancelada):
        copias.copiar_nube_a_nube(
            origen,
            origen.raiz,
            destino,
            destino.raiz,
            staging_base=tmp,
            cancelado=_cancela_despues(4),
        )
    assert not list(Path(tmp).glob("gonduo-staging-*"))


def test_huella_igual_compara_hash_y_tamano(tmp: Path) -> None:
    ruta = tmp / "x.bin"
    ruta.write_bytes(b"123456")
    remoto = ArchivoRemoto(
        id="x", name="x.bin", mime_type="application/octet-stream",
        md5=sha1(b"123456"), size=6,
    )
    assert copias.huella_igual(ruta, remoto, "sha1") is True
    remoto.md5 = sha1(b"otro")
    assert copias.huella_igual(ruta, remoto, "sha1") is False
