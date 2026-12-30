"""Pruebas del cliente de Google Drive sin red (servicio simulado).

Cubre el fallo real: ``about().get(fields="rootId")`` es un campo de Drive API
v2 y la v3 responde ``400 Invalid field selection rootId``, dejando la cuenta
«Sin conexión». La raíz debe resolverse con ``files().get(fileId="root")`` (o
el alias ``root``).
"""

from __future__ import annotations

from pathlib import Path

from googleapiclient.errors import HttpError

from gonduo.config import Config
from gonduo.nube.google import ClienteDrive


class _Http:
    def __init__(self, status: int = 400) -> None:
        self.status = status
        self.reason = "Bad Request"


class _About:
    """``about()`` que se comporta como la API v3: rechaza ``rootId``."""

    def __init__(self, usado: list[str]) -> None:
        self._usado = usado

    def get(self, *, fields: str):
        self._usado.append(fields)
        if "rootId" in fields:
            raise HttpError(_Http(400), b"Invalid field selection rootId")

        class _Req:
            def execute(_self):
                return {"user": {"emailAddress": "c@gmail.com"}}

        return _Req()


class _Files:
    def __init__(self, *, falla: bool = False) -> None:
        self._falla = falla
        self.llamadas: list[tuple[str, str, bool]] = []

    def get(self, *, fileId: str, fields: str, supportsAllDrives: bool = False):
        self.llamadas.append((fileId, fields, supportsAllDrives))
        if self._falla:
            raise HttpError(_Http(500), b"boom")

        class _Req:
            def execute(_self):
                return {"id": "RAIZ123"}

        return _Req()


class _Servicio:
    def __init__(self, *, falla: bool = False) -> None:
        self.usado: list[str] = []
        self._files = _Files(falla=falla)

    def about(self):
        return _About(self.usado)

    def files(self):
        return self._files


def _config(tmp: Path) -> Config:
    return Config(config_dir=tmp / "cfg", sync_folder=tmp / "sync")


def test_raiz_id_no_pide_rootid_de_la_api_v2(tmp: Path) -> None:
    servicio = _Servicio()
    cliente = ClienteDrive(servicio, _config(tmp))

    assert cliente.raiz_id() == "RAIZ123"
    # Nunca debe consultar about(fields="rootId") (no existe en la v3).
    assert servicio.usado == []
    # La raíz se pide con el alias "root" que sí admite la v3.
    assert servicio._files.llamadas == [("root", "id", True)]


def test_raiz_id_cae_al_alias_root_si_falla(tmp: Path) -> None:
    servicio = _Servicio(falla=True)
    cliente = ClienteDrive(servicio, _config(tmp))

    assert cliente.raiz_id() == "root"


def test_http_serializado_no_permite_peticiones_concurrentes() -> None:
    """Dos hilos no pueden usar a la vez la conexión TLS de httplib2."""
    import threading
    import time

    from gonduo.auth import _HttpSerializado

    estado = {"en_curso": 0, "max": 0}
    candado = threading.Lock()

    class _Interno:
        def request(self, *_args, **_kwargs):
            with candado:
                estado["en_curso"] += 1
                estado["max"] = max(estado["max"], estado["en_curso"])
            time.sleep(0.02)
            with candado:
                estado["en_curso"] -= 1
            return {}, b"ok"

    http = _HttpSerializado(_Interno())
    hilos = [
        threading.Thread(target=lambda: http.request("GET", "https://x"))
        for _ in range(4)
    ]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    assert estado["max"] == 1, "las peticiones se solaparon"
    # Atributos del transporte interno siguen accesibles.
    assert (http.request("GET", "https://x")[1]) == b"ok"
