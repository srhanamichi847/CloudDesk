"""GUI de escritorio de Gonduo (Qt / PySide6).

La ventana principal replica un explorador tipo OneDrive/Windows: barra
lateral con *Quick access* y pines, *Cloud Accounts* con el proveedor activo,
*This PC* y *Network*, tabla ``Name / Status / Date modified / Type / Size``,
menú contextual con ONLYOFFICE y cola de actividad oculta bajo demanda.

``app.ejecutar_gui()`` es el único punto de entrada público.
"""

from __future__ import annotations

__all__ = ["ejecutar_gui"]


def ejecutar_gui(argv: list[str] | None = None) -> int:
    """Lanza la aplicación Qt y devuelve el código de salida."""
    from .app import ejecutar

    return ejecutar(argv)
