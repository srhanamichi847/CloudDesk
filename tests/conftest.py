"""Fixtures compartidas por las pruebas."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def tmp(tmp_path: Path) -> Path:
    """Alias corto de ``tmp_path`` (las pruebas usan ``tmp``)."""
    return tmp_path


@pytest.fixture(scope="module")
def app():
    """QApplication única para las pruebas de interfaz (offscreen)."""
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])
