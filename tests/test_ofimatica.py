"""Pruebas del detector de las 4 suites ofimáticas principales de Linux."""

from __future__ import annotations

from pathlib import Path

from gonduo import ofimatica
from gonduo.config import Config


class _Resultado:
    def __init__(self, returncode: int) -> None:
        self.returncode = returncode


def _simular(monkeypatch, *, binarios=(), flatpaks=()):
    disponibles = set(binarios)

    def which(nombre: str):
        return f"/usr/bin/{nombre}" if nombre in disponibles else None

    monkeypatch.setattr(ofimatica.shutil, "which", which)

    def ejecutar(comando):
        if len(comando) >= 3 and comando[0] == "flatpak" and comando[1] == "info":
            return _Resultado(0 if comando[2] in flatpaks else 1)
        return _Resultado(1)

    return ejecutar


def test_detecta_las_cuatro_suites_en_el_host(monkeypatch) -> None:
    ejecutar = _simular(
        monkeypatch,
        binarios=("libreoffice", "wps", "flatpak"),
        flatpaks=("org.kde.calligra", "org.onlyoffice.desktopeditors"),
    )
    detectadas = ofimatica.detectar_suites(ejecutar=ejecutar, en_flatpak=False)
    ids = [suite.id for suite in detectadas]
    assert ids == ["onlyoffice", "libreoffice", "wps", "calligra"]
    metodos = {suite.id: suite.metodo for suite in detectadas}
    assert metodos["libreoffice"] == "binario"
    assert metodos["onlyoffice"] == "flatpak"
    assert metodos["wps"] == "binario"
    assert metodos["calligra"] == "flatpak"
    # El comando incluye el archivo a abrir.
    assert detectadas[0].comando("/tmp/a.docx")[-1] == "/tmp/a.docx"


def test_sin_suites_devuelve_error_claro(tmp: Path, monkeypatch) -> None:
    ejecutar = _simular(monkeypatch)
    monkeypatch.setattr(ofimatica.shutil, "which", lambda _n: None)
    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    resultado = ofimatica.abrir_documento(
        tmp / "documento.docx", cfg, ejecutar=ejecutar, validar=False
    )
    assert resultado.ok is False
    assert resultado.metodo == "ninguno"
    assert "4 suites ofimáticas" in (resultado.error or "")
    assert "ONLYOFFICE" in (resultado.error or "")


def test_abre_con_la_suite_detectada(tmp: Path, monkeypatch) -> None:
    ejecutar = _simular(monkeypatch, binarios=("libreoffice",))
    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    lanzados: list[list[str]] = []
    resultado = ofimatica.abrir_documento(
        tmp / "documento.docx",
        cfg,
        ejecutar=ejecutar,
        lanzar=lanzados.append,
        validar=False,
    )
    assert resultado.ok is True
    assert resultado.metodo.startswith("libreoffice")
    assert lanzados and lanzados[0][0].endswith("libreoffice")


def test_preferencia_de_suite_en_config(tmp: Path, monkeypatch) -> None:
    ejecutar = _simular(monkeypatch, binarios=("libreoffice", "wps", "et"))
    cfg = Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")
    cfg.suite_ofimatica = "wps"
    elegida = ofimatica.suite_preferida(cfg, ejecutar=ejecutar)
    assert elegida is not None and elegida.id == "wps"
    lanzados: list[list[str]] = []
    resultado = ofimatica.abrir_documento(
        tmp / "tabla.xlsx",
        cfg,
        ejecutar=ejecutar,
        lanzar=lanzados.append,
        validar=False,
    )
    assert resultado.ok
    assert lanzados[0][0].endswith("et")  # WPS usa "et" para hojas de cálculo
