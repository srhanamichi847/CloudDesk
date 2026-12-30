"""Sesiones de sincronización por perfil.

Una ``SesionMotor`` agrupa lo que necesita una cuenta en marcha: su
``Config`` aislada, su base SQLite, su cliente de nube y su ``MotorSync``.
El motor corre en su propio hilo y cada sesión tiene su propia cola y su
propia base, de modo que cambiar de proveedor en caliente no mezcla estados
ni cancela lo que ya estaba en curso.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from . import auth
from .config import Config
from .estado import EstadoDB
from .nube.auth_onedrive import obtener_access_token
from .nube.base import ClienteNube
from .nube.google import ClienteDrive
from .nube.onedrive import ClienteOneDrive
from .perfiles import Perfil
from .sync import MotorSync

log = logging.getLogger("gonduo.servicio")


@dataclass
class SesionMotor:
    perfil: Perfil
    config: Config
    cliente: ClienteNube
    db: EstadoDB
    motor: MotorSync

    def detener(self) -> None:
        try:
            self.motor.detener()
        finally:
            self.db.close()


def crear_cliente(perfil: Perfil, config: Config, *, sesion_http=None) -> ClienteNube | None:
    """Crea el cliente del proveedor si hay credenciales válidas (sin navegador)."""
    if perfil.proveedor == "google":
        creds = auth.credenciales_validas(config)
        if creds is None:
            return None
        return ClienteDrive(auth.crear_servicio(creds), config)
    if perfil.proveedor == "onedrive":
        try:
            obtener_access_token(config, sesion=sesion_http)
        except Exception as exc:  # noqa: BLE001 - sin token => hay que reconectar
            log.debug("OneDrive sin token válido: %s", exc)
            return None

        def _token(recargar: bool = False) -> str:
            return obtener_access_token(
                config, forzar_refresco=recargar, sesion=sesion_http
            )

        return ClienteOneDrive(_token, sesion=sesion_http)
    raise ValueError(f"Proveedor desconocido: {perfil.proveedor}")


def abrir_sesion(perfil: Perfil, config: Config, cliente: ClienteNube) -> SesionMotor:
    """Abre base + motor de un perfil (sin arrancar todavía el hilo)."""
    config.ensure_dirs()
    db = EstadoDB(Path(config.db_file))
    motor = MotorSync(config, db, cliente)
    return SesionMotor(perfil=perfil, config=config, cliente=cliente, db=db, motor=motor)
