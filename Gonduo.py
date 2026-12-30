#!/usr/bin/env python3
"""Punto de entrada de Gonduo.

Uso rápido
----------
    python Gonduo.py gui                       # interfaz gráfica (selector + Explorer)
    python Gonduo.py login --proveedor google  # autoriza Google Drive
    python Gonduo.py login --proveedor onedrive
    python Gonduo.py perfiles                  # cuentas configuradas
    python Gonduo.py sync                      # sincronización continua del perfil
    python Gonduo.py status -a                 # estado + archivos sincronizados
    python Gonduo.py --help                    # ayuda completa

Para generar los comandos ``gonduo`` / ``gonduo-gui``:

    pip install -e .
"""

from __future__ import annotations

import sys
from pathlib import Path

# Permite ejecutar el script desde cualquier directorio.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gonduo.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
