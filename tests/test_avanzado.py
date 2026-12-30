"""Pruebas adicionales: movimientos, exportación y cambios remotos."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_offline import crear_motor  # noqa: E402

from gonduo.nube.base import ArchivoRemoto  # noqa: E402
from gonduo.sync import EventoLocal  # noqa: E402
from gonduo.utils import (  # noqa: E402
    GOOGLE_DOCS_MIME,
    extension_export,
    nombre_seguro,
)


def test_mover_archivo_local(tmp: Path) -> None:
    motor = crear_motor(tmp)
    origen = motor.config.sync_folder / "a.txt"
    origen.write_text("contenido")
    motor._aplicar_local(EventoLocal(accion="crear", rel_path="a.txt"))
    fid = motor.db.obtener_por_ruta("a.txt").file_id

    (motor.config.sync_folder / "sub").mkdir()
    destino = motor.config.sync_folder / "sub" / "b.txt"
    origen.rename(destino)

    motor._aplicar_local(
        EventoLocal(accion="mover", rel_path="sub/b.txt", src_rel="a.txt")
    )

    assert motor.db.obtener_por_ruta("sub/b.txt") is not None
    assert motor.db.obtener_por_ruta("a.txt") is None
    remoto = motor.drive.ficheros[fid]
    assert remoto.name == "b.txt"
    assert remoto.parents[0] != motor.raiz_remota
    print("OK  mover archivo local -> nube")


def test_mover_carpeta_local(tmp: Path) -> None:
    motor = crear_motor(tmp)
    (motor.config.sync_folder / "docs").mkdir()
    (motor.config.sync_folder / "docs" / "x.txt").write_text("x")
    motor._aplicar_local(EventoLocal(accion="crear", rel_path="docs/x.txt"))

    (motor.config.sync_folder / "docs").rename(motor.config.sync_folder / "papers")
    motor._aplicar_local(
        EventoLocal(accion="mover", rel_path="papers", src_rel="docs", es_carpeta=True)
    )

    assert motor.db.obtener_por_ruta("papers/x.txt") is not None
    assert motor.db.obtener_por_ruta("docs/x.txt") is None
    assert motor.db.obtener_por_ruta("papers") is not None
    print("OK  mover carpeta local -> nube (hijos reubicados)")


def test_export_google_docs(tmp: Path) -> None:
    motor = crear_motor(tmp)
    fid = motor.drive._id("GDOC")
    motor.drive.contenido[fid] = b""
    motor.drive.ficheros[fid] = ArchivoRemoto(
        id=fid,
        name="Mi documento",
        mime_type=GOOGLE_DOCS_MIME,
        md5=None,
        parents=[motor.raiz_remota],
    )
    motor.remoto[fid] = motor.drive.ficheros[fid]
    motor._aplicar_remoto_id(fid)

    destino = motor.config.sync_folder / "Mi documento.docx"
    assert destino.exists(), list(motor.config.sync_folder.iterdir())
    assert destino.read_bytes() == b"exportado"
    print("OK  exportación de Google Docs a .docx")


def test_google_docs_desactivado(tmp: Path) -> None:
    motor = crear_motor(tmp)
    motor.config.sync_google_docs = False
    fid = motor.drive._id("GDOC")
    motor.drive.ficheros[fid] = ArchivoRemoto(
        id=fid,
        name="Doc",
        mime_type=GOOGLE_DOCS_MIME,
        parents=[motor.raiz_remota],
    )
    motor.remoto[fid] = motor.drive.ficheros[fid]
    motor._aplicar_remoto_id(fid)
    assert list(motor.config.sync_folder.rglob("*")) == []
    print("OK  sync_google_docs=false no descarga nativos")


def test_salida_de_carpeta(tmp: Path) -> None:
    motor = crear_motor(tmp)
    archivo = motor.config.sync_folder / "fuera.txt"
    archivo.write_text("x")
    motor._aplicar_local(EventoLocal(accion="crear", rel_path="fuera.txt"))
    fid = motor.db.obtener_por_ruta("fuera.txt").file_id

    # La nube lo mueve a una carpeta que no conocemos -> deja de colgar de la raíz
    motor.drive.ficheros[fid].parents = ["OTRA-CARPETA"]
    motor.remoto[fid] = motor.drive.ficheros[fid]
    motor._aplicar_remoto_id(fid)

    assert not archivo.exists(), "no se eliminó el archivo que salió de la carpeta"
    print("OK  archivo movido fuera de la carpeta sincronizada")


def test_utilidades() -> None:
    assert extension_export(GOOGLE_DOCS_MIME) == ".docx"
    assert extension_export("text/plain") is None
    assert nombre_seguro("a/b") == "a_b"
    assert nombre_seguro("") == "sin-nombre"
    print("OK  utilidades")


if __name__ == "__main__":
    import tempfile

    test_utilidades()
    for fn in (
        test_mover_archivo_local,
        test_mover_carpeta_local,
        test_export_google_docs,
        test_google_docs_desactivado,
        test_salida_de_carpeta,
    ):
        with tempfile.TemporaryDirectory() as t:
            fn(Path(t))
    print("\nTodas las pruebas adicionales pasaron.")
