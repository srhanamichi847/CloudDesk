"""Pruebas del reset de fábrica y de carpetas espejo por alias."""

from __future__ import annotations

from pathlib import Path

import pytest

from gonduo import reset as reset_mod
from gonduo.perfiles import AliasEnUso, GestorPerfiles


def _gestor(tmp: Path) -> GestorPerfiles:
    return GestorPerfiles(tmp / "perfiles", espejo_base=tmp / "Gonduo")


def test_carpeta_espejo_por_alias_sin_colisiones(tmp: Path) -> None:
    gestor = _gestor(tmp)
    p1 = gestor.crear("onedrive", etiqueta="ana-personal", alias="ana-personal")
    assert p1.id == "onedrive-ana-personal"
    assert p1.alias == "ana-personal"
    assert gestor.config_de(p1).sync_folder == tmp / "Gonduo" / "OneDrive" / "ana-personal"

    p2 = gestor.crear("onedrive", etiqueta="ana-trabajo", alias="ana-trabajo")
    assert p2.id == "onedrive-ana-trabajo"
    assert p2.id != p1.id

    # El mismo alias (o su versión saneada) se bloquea, sin sufijos "-2".
    with pytest.raises(AliasEnUso):
        gestor.crear("onedrive", etiqueta="otra", alias="ana personal")
    with pytest.raises(AliasEnUso):
        gestor.crear("onedrive", etiqueta="otra", alias="ANA-Trabajo")
    assert len(gestor.listar()) == 2


def test_alias_bloquea_carpeta_existente(tmp: Path) -> None:
    gestor = _gestor(tmp)
    (tmp / "Gonduo" / "OneDrive" / "edeq-docs").mkdir(parents=True)
    with pytest.raises(AliasEnUso):
        gestor.crear("onedrive", etiqueta="edeq-docs", alias="edeq-docs")


def test_reset_de_fabrica_limpia_todo(tmp: Path) -> None:
    gestor = _gestor(tmp)
    p1 = gestor.crear("onedrive", etiqueta="ana-personal", alias="ana-personal")
    p2 = gestor.crear("onedrive", etiqueta="ana-trabajo", alias="ana-trabajo")
    for perfil in (p1, p2):
        cfg = gestor.config_de(perfil)
        cfg.ensure_dirs()
        cfg.token_file.write_text("{}", encoding="utf-8")
        cfg.credentials_file.write_text('{"client_id": "x"}', encoding="utf-8")
        (cfg.cache_dir / "sync.log").write_text("log", encoding="utf-8")

    # Carpetas espejo huérfanas de pruebas anteriores.
    huerfana = tmp / "Gonduo" / "OneDrive" / "onedrive-microsoft-account-2"
    huerfana.mkdir(parents=True)
    (huerfana / "resto.txt").write_text("x", encoding="utf-8")
    huerfana_google = tmp / "Gonduo" / "GoogleDrive" / "onedrive-ana-example-com"
    huerfana_google.mkdir(parents=True)

    pendientes = reset_mod.listar_limpieza(gestor)
    assert any("ana-personal" in r for r in pendientes)
    assert any("onedrive-microsoft-account-2" in r for r in pendientes)

    resultado = reset_mod.restablecer(gestor)
    assert not resultado.errores
    assert resultado.total > 0
    assert gestor.listar() == []
    assert not gestor.registro.exists()
    assert not (tmp / "perfiles" / "onedrive-ana-personal").exists()
    assert not (tmp / "Gonduo" / "OneDrive" / "ana-personal").exists()
    assert not huerfana.exists()
    assert not huerfana_google.exists()
    # La app vuelve a pedir la cuenta desde cero.
    assert gestor.estado_inicio() == ("ninguno", [])


def test_reset_conserva_espejos_si_se_pide(tmp: Path) -> None:
    gestor = _gestor(tmp)
    perfil = gestor.crear("onedrive", etiqueta="principal", alias="principal")
    cfg = gestor.config_de(perfil)
    cfg.ensure_dirs()
    (cfg.sync_folder / "archivo.docx").write_bytes(b"contenido")
    resultado = reset_mod.restablecer(gestor, borrar_espejos=False)
    assert not resultado.errores
    assert (cfg.sync_folder / "archivo.docx").exists()
    assert gestor.listar() == []


def test_reset_limpia_restos_de_staging_y_carpeta_provisional(
    tmp: Path, monkeypatch
) -> None:
    """No deben sobrevivir `_nueva`, `gonduo-staging-*` ni `config/cache`."""
    config_dir = tmp / "config" / "gonduo"
    monkeypatch.setattr(reset_mod.rutas, "config_dir", lambda: config_dir)
    monkeypatch.setattr(
        reset_mod.rutas, "ajustes_file", lambda: config_dir / "ajustes.json"
    )
    monkeypatch.setattr(reset_mod.rutas, "cache_dir", lambda: tmp / "cache" / "gonduo")
    gestor = _gestor(tmp)
    p1 = gestor.crear("google", etiqueta="ana", alias="ana")
    provisional = tmp / "Gonduo" / "_nueva"
    provisional.mkdir(parents=True)
    (provisional / "resto.txt").write_text("x", encoding="utf-8")
    staging = tmp / "perfiles" / "google-ana" / "cache" / "gonduo-staging-abc123"
    staging.mkdir(parents=True)
    (staging / "staging.txt").write_text("y", encoding="utf-8")
    config_cache = config_dir / "cache"
    config_cache.mkdir(parents=True)

    pendientes = reset_mod.listar_limpieza(gestor)
    assert str(provisional) in pendientes
    assert str(config_cache) in pendientes

    resultado = reset_mod.restablecer(gestor)
    assert not resultado.errores
    assert not provisional.exists()
    assert not staging.exists()
    assert not (tmp / "perfiles" / "google-ana").exists()
    assert gestor.listar() == []
    assert p1.id == "google-ana"


def test_reset_limpia_restos_del_modo_cuenta_unica(tmp: Path, monkeypatch) -> None:
    """Los archivos heredados de config/ (credentials, token, estado.db) se van."""
    config_dir = tmp / "config" / "gonduo"
    monkeypatch.setattr(reset_mod.rutas, "config_dir", lambda: config_dir)
    monkeypatch.setattr(
        reset_mod.rutas, "ajustes_file", lambda: config_dir / "ajustes.json"
    )
    monkeypatch.setattr(
        reset_mod.rutas, "cache_dir", lambda: tmp / "cache" / "gonduo"
    )
    config_dir.mkdir(parents=True)
    heredados = {
        "credentials.json": '{"installed": {"client_id": "x"}}',
        "token.json": '{"token": "y"}',
        "estado.db": "sqlite",
        "sync.log": "log",
    }
    for nombre, contenido in heredados.items():
        (config_dir / nombre).write_text(contenido, encoding="utf-8")

    gestor = _gestor(tmp)
    pendientes = reset_mod.listar_limpieza(gestor)
    assert str(config_dir / "credentials.json") in pendientes
    assert str(config_dir / "token.json") in pendientes

    resultado = reset_mod.restablecer(gestor)
    assert not resultado.errores
    for nombre in heredados:
        assert not (config_dir / nombre).exists(), nombre
    assert not config_dir.exists() or not any(config_dir.iterdir())
