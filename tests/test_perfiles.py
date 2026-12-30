"""Pruebas del gestor de perfiles: aislamiento, arranque y ajustes globales."""

from __future__ import annotations

from pathlib import Path

from gonduo.config import AjustesGlobales
from gonduo.perfiles import GestorPerfiles


def test_perfiles_aislados_por_proveedor(tmp: Path) -> None:
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    p1 = gestor.crear("google", etiqueta="Ana", cuenta="ana@gmail.com")
    p2 = gestor.crear("onedrive", etiqueta="Ana MS", cuenta="ana@outlook.com")

    assert p1.id != p2.id
    assert p1.id == "google-ana-gmail-com"
    assert p2.proveedor == "onedrive"

    c1 = gestor.config_de(p1)
    c2 = gestor.config_de(p2)
    assert c1.db_file != c2.db_file
    assert c1.token_file != c2.token_file
    assert c1.config_dir != c2.config_dir
    assert c1.db_file == gestor.ruta_perfil(p1) / "estado.db"
    assert p1.id in str(c1.sync_folder)
    assert p2.id in str(c2.sync_folder)
    assert c1.proveedor == "google"
    assert c2.proveedor == "onedrive"

    # Misma cuenta dos veces → identificador único.
    p3 = gestor.crear("google", etiqueta="Ana", cuenta="ana@gmail.com")
    assert p3.id == "google-ana-gmail-com-2"


def test_estado_de_inicio(tmp: Path) -> None:
    gestor = GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")
    assert gestor.estado_inicio() == ("ninguno", [])

    p1 = gestor.crear("onedrive", etiqueta="Ana")
    assert gestor.estado_inicio() == ("ninguno", [])  # aún sin token

    cfg1 = gestor.config_de(p1)
    cfg1.ensure_dirs()
    cfg1.token_file.write_text("{}", encoding="utf-8")
    assert gestor.estado_inicio() == ("unico", [p1])

    p2 = gestor.crear("google", etiqueta="Bob")
    cfg2 = gestor.config_de(p2)
    cfg2.ensure_dirs()
    cfg2.token_file.write_text("{}", encoding="utf-8")
    estado, listos = gestor.estado_inicio()
    assert estado == "multiple"
    assert {p.id for p in listos} == {p1.id, p2.id}
    assert gestor.perfil_inicial(ultimo=p2.id).id == p2.id
    assert gestor.perfil_inicial().id in {p1.id, p2.id}

    assert gestor.eliminar(p1.id) is True
    assert gestor.obtener(p1.id) is None
    assert gestor.estado_inicio()[0] == "unico"

    assert gestor.eliminar(p2.id, borrar_datos=True) is True
    assert not gestor.ruta_perfil(p2).exists()


def test_ajustes_globales_ida_y_vuelta(tmp: Path) -> None:
    ruta = tmp / "ajustes.json"
    ajustes = AjustesGlobales(
        ultimo_perfil="onedrive-ana",
        pines=["/tmp/uno", "/tmp/dos"],
        vista_iconos="grandes",
    )
    ajustes.guardar(ruta)
    cargados = AjustesGlobales.load(ruta)
    assert cargados.ultimo_perfil == "onedrive-ana"
    assert cargados.pines == ["/tmp/uno", "/tmp/dos"]
    assert cargados.vista_iconos == "grandes"
