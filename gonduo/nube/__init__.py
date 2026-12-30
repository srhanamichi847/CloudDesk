"""Capa de proveedores de nube con una interfaz común.

``ClienteNube`` define lo que el motor de sincronización y la interfaz
necesitan de cualquier proveedor (Google Drive, OneDrive...). Cada proveedor
vive en su propio módulo (``google.py``, ``onedrive.py``) y traduce su API a
los tipos neutros de ``base.py``.
"""

from __future__ import annotations

from .base import ArchivoRemoto, CambioRemoto, ClienteNube, ErrorNube, LoteCambios

__all__ = [
    "ArchivoRemoto",
    "CambioRemoto",
    "ClienteNube",
    "ErrorNube",
    "LoteCambios",
]
