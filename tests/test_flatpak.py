"""Pruebas del empaquetado Flatpak (manifiesto, .desktop, metainfo y script)."""

from __future__ import annotations

import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FLATPAK = RAIZ / "flatpak"
APP_ID = "io.github.cmaz112.Gonduo"
MANIFIESTO = FLATPAK / f"{APP_ID}.yml"


def _manifiesto() -> str:
    return MANIFIESTO.read_text(encoding="utf-8")


def test_manifiesto_flatpak_valido() -> None:
    texto = _manifiesto()
    assert f"app-id: {APP_ID}" in texto
    assert "runtime: org.freedesktop.Platform" in texto
    assert 'runtime-version: "25.08"' in texto
    # El script y el comando del manifiesto deben coincidir con pyproject.
    assert "command: gonduo-gui" in texto
    assert "sdk: org.freedesktop.Sdk" in texto

    # Permisos mínimos necesarios para sincronizar y abrir ONLYOFFICE.
    for permiso in (
        "--share=network",
        "--socket=wayland",
        "--socket=fallback-x11",
        "--filesystem=~/Gonduo:create",
        "--filesystem=xdg-download",
        "--talk-name=org.freedesktop.Flatpak",
    ):
        assert permiso in texto, permiso

    # Módulos: dependencias generadas y el propio proyecto.
    assert "python3-requirements.json" in texto
    assert "name: gonduo" in texto

    # El build no debe arrastrar el repo git ni artefactos locales.
    for excluido in (".git", "build-dir", ".flatpak-builder", "venv", "*.pyc"):
        assert f"- {excluido}" in texto or f'- "{excluido}"' in texto, excluido


def test_manifiesto_no_fija_qt_qpa_platform() -> None:
    """`QT_QPA_PLATFORM=wayland;xcb` es inválido y rompería el arranque."""
    lineas = [
        linea.strip()
        for linea in _manifiesto().splitlines()
        if not linea.lstrip().startswith("#")
    ]
    assert not [linea for linea in lineas if "QT_QPA_PLATFORM" in linea]


def test_escritorio_y_metainfo_del_paquete() -> None:
    desktop = (FLATPAK / f"{APP_ID}.desktop").read_text(encoding="utf-8")
    assert "Exec=gonduo-gui" in desktop
    assert f"Icon={APP_ID}" in desktop
    assert "Type=Application" in desktop

    metainfo = (FLATPAK / f"{APP_ID}.metainfo.xml").read_text(encoding="utf-8")
    assert f"<id>{APP_ID}</id>" in metainfo
    assert f"{APP_ID}.desktop" in metainfo
    assert "<releases>" in metainfo

    svg = (FLATPAK / f"{APP_ID}.svg").read_text(encoding="utf-8")
    assert svg.lstrip().startswith("<?xml") or svg.lstrip().startswith("<svg")
    assert "<svg" in svg


def test_script_de_instalacion_presente_y_ejecutable() -> None:
    script = RAIZ / "scripts" / "instalar-flatpak.sh"
    assert script.is_file()
    assert os.access(script, os.X_OK), "el script debe ser ejecutable"
    texto = script.read_text(encoding="utf-8")
    for pieza in (
        "set -euo pipefail",
        "flatpak-builder",
        "python3-requirements.json",
        "APP_ID}.yml",
        "org.freedesktop.Sdk//",
    ):
        assert pieza in texto, pieza


def test_pyproject_expone_la_entrada_de_la_gui() -> None:
    texto = (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
    assert 'gonduo-gui = "gonduo.gui:ejecutar_gui"' in texto
