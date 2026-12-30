"""Gestor de perfiles/cuentas con estado aislado por proveedor.

Cada cuenta conectada (Google Drive u OneDrive) es un ``Perfil`` con su propio
subdirectorio dentro de ``<XDG_DATA_HOME>/gonduo/perfiles/<id>/``:

```
perfiles/<id>/
  config/       config.json, credentials.json, token.json (0600)
  cache/        logs, exportaciones temporales para ONLYOFFICE
  sync/         (opcional) carpeta espejo si se deja la predeterminada
  estado.db     SQLite del motor (una por perfil: nunca se mezclan estados)
```

El registro de perfiles vive en ``perfiles.json`` dentro de ese mismo
directorio de datos, que bajo Flatpak queda confinado en ``~/.var/app/<id>``.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import rutas
from .config import Config

log = logging.getLogger("gonduo.perfiles")

PROVEEDORES = {
    "google": {"etiqueta": "Google Drive", "carpeta": "GoogleDrive"},
    "onedrive": {"etiqueta": "OneDrive", "carpeta": "OneDrive"},
}


class AliasEnUso(ValueError):
    """El alias ya lo usa otra cuenta (o su carpeta espejo ya existe)."""


@dataclass
class Perfil:
    """Una cuenta/proveedor configurado."""

    id: str
    proveedor: str
    etiqueta: str
    cuenta: str | None = None
    sync_folder: str | None = None
    alias: str | None = None
    creado: float = field(default_factory=time.time)

    @property
    def nombre_proveedor(self) -> str:
        return PROVEEDORES.get(self.proveedor, {}).get("etiqueta", self.proveedor)

    @property
    def titulo(self) -> str:
        if self.cuenta and self.cuenta not in self.etiqueta:
            return f"{self.nombre_proveedor} — {self.etiqueta}"
        return f"{self.nombre_proveedor} — {self.etiqueta}"


class GestorPerfiles:
    """CRUD de perfiles y decisiones de arranque (0, 1 o varias cuentas)."""

    def __init__(
        self,
        base: Path | None = None,
        espejo_base: Path | None = None,
    ) -> None:
        self.base = Path(base) if base is not None else rutas.perfiles_dir()
        self.registro = self.base / "perfiles.json"
        #: Raíz de las carpetas espejo (``~/Gonduo`` en uso real).
        self.espejo_base = (
            Path(espejo_base)
            if espejo_base is not None
            else rutas.home_del_usuario() / "Gonduo"
        )

    # ------------------------------------------------------------------
    # Alias y carpeta espejo
    # ------------------------------------------------------------------
    def carpeta_espejo(self, proveedor: str, alias_o_id: str) -> Path:
        """Carpeta espejo de una cuenta: ``~/Gonduo/<Proveedor>/<alias>``."""
        proveedor_info = PROVEEDORES.get(proveedor, {})
        nombre = proveedor_info.get("carpeta", proveedor)
        return self.espejo_base / nombre / rutas.slugificar(alias_o_id)

    def id_para_alias(self, proveedor: str, alias: str) -> str:
        """Identificador interno estable a partir del alias (sin sufijos)."""
        return f"{proveedor}-{rutas.slugificar(alias)}"

    def alias_en_uso(
        self, proveedor: str, alias: str, *, excluir: str | None = None
    ) -> str | None:
        """Motivo por el que ``alias`` no está libre, o ``None`` si lo está.

        Se compara con el alias de las demás cuentas del mismo proveedor, con
        sus identificadores y con la carpeta espejo que existiría en disco.
        """
        slug = rutas.slugificar(alias)
        for perfil in self._leer_registro():
            if perfil.id == excluir or perfil.proveedor != proveedor:
                continue
            usados = {perfil.id, rutas.slugificar(perfil.etiqueta or "")}
            if perfil.alias:
                usados.add(rutas.slugificar(perfil.alias))
            if perfil.sync_folder:
                usados.add(Path(perfil.sync_folder).name)
            if slug in usados:
                return f"ya la usa la cuenta «{perfil.etiqueta}» ({perfil.id})"
        carpeta = self.carpeta_espejo(proveedor, alias)
        if carpeta.exists():
            return f"ya existe la carpeta {carpeta}"
        return None

    def perfil_por_alias(self, proveedor: str, alias: str) -> Perfil | None:
        """Perfil del proveedor cuyo alias (o id) coincide con ``alias``."""
        slug = rutas.slugificar(alias)
        for perfil in self._leer_registro():
            if perfil.proveedor != proveedor:
                continue
            if perfil.alias and rutas.slugificar(perfil.alias) == slug:
                return perfil
            if perfil.id == self.id_para_alias(proveedor, alias):
                return perfil
        return None

    # ------------------------------------------------------------------
    # Persistencia del registro
    # ------------------------------------------------------------------
    def _leer_registro(self) -> list[Perfil]:
        if not self.registro.exists():
            return []
        try:
            datos = json.loads(self.registro.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("No se pudo leer %s; se ignora.", self.registro)
            return []
        lista = datos.get("perfiles", []) if isinstance(datos, dict) else []
        perfiles: list[Perfil] = []
        for item in lista:
            try:
                perfiles.append(Perfil(**item))
            except TypeError:
                log.warning("Perfil con formato desconocido en %s", self.registro)
        return perfiles

    def _escribir_registro(self, perfiles: list[Perfil]) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        tmp = self.registro.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(
                {"version": 1, "perfiles": [asdict(p) for p in perfiles]},
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, self.registro)

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------
    def listar(self) -> list[Perfil]:
        return self._leer_registro()

    def obtener(self, perfil_id: str) -> Perfil | None:
        for perfil in self._leer_registro():
            if perfil.id == perfil_id:
                return perfil
        return None

    def guardar(self, perfil: Perfil) -> Perfil:
        perfiles = [p for p in self._leer_registro() if p.id != perfil.id]
        perfiles.append(perfil)
        perfiles.sort(key=lambda p: (p.creado, p.id))
        self._escribir_registro(perfiles)
        return perfil

    def crear(
        self,
        proveedor: str,
        etiqueta: str,
        cuenta: str | None = None,
        sync_folder: str | Path | None = None,
        perfil_id: str | None = None,
        alias: str | None = None,
    ) -> Perfil:
        """Crea un perfil.

        Con ``alias`` el identificador y la carpeta espejo salen del alias
        saneado (sin sufijos numéricos silenciosos); si el alias ya está en
        uso se lanza :class:`AliasEnUso` para que la interfaz pida otro.
        Sin alias se conserva el comportamiento anterior (compatibilidad).
        """
        if proveedor not in PROVEEDORES:
            raise ValueError(f"Proveedor desconocido: {proveedor}")
        existentes = {p.id for p in self._leer_registro()}
        alias_limpio: str | None = None
        if perfil_id:
            identificador = rutas.slugificar(perfil_id)
        elif alias:
            motivo = self.alias_en_uso(proveedor, alias)
            if motivo:
                raise AliasEnUso(
                    f"El alias «{alias.strip()}» no está disponible: {motivo}. "
                    "Elige otro nombre para la cuenta."
                )
            alias_limpio = alias.strip()
            identificador = self.id_para_alias(proveedor, alias_limpio)
            if identificador in existentes:
                raise AliasEnUso(
                    f"El alias «{alias.strip()}» ya lo usa otra cuenta. "
                    "Elige otro nombre."
                )
        else:
            base_slug = f"{proveedor}-{rutas.slugificar(cuenta or etiqueta)}"
            identificador = base_slug
            n = 2
            while identificador in existentes:
                identificador = f"{base_slug}-{n}"
                n += 1
        perfil = Perfil(
            id=identificador,
            proveedor=proveedor,
            etiqueta=etiqueta,
            cuenta=cuenta,
            sync_folder=str(sync_folder) if sync_folder else None,
            alias=alias_limpio,
        )
        return self.guardar(perfil)

    def actualizar(
        self,
        perfil_id: str,
        *,
        etiqueta: str | None = None,
        cuenta: str | None = None,
        sync_folder: str | Path | None = None,
        alias: str | None = None,
    ) -> Perfil | None:
        perfil = self.obtener(perfil_id)
        if perfil is None:
            return None
        if etiqueta:
            perfil.etiqueta = etiqueta
        if cuenta is not None:
            perfil.cuenta = cuenta
        if sync_folder is not None:
            perfil.sync_folder = str(sync_folder)
        if alias is not None and alias != perfil.alias:
            motivo = self.alias_en_uso(perfil.proveedor, alias, excluir=perfil.id)
            if motivo:
                raise AliasEnUso(
                    f"El alias «{alias.strip()}» no está disponible: {motivo}."
                )
            perfil.alias = alias.strip() or None
        return self.guardar(perfil)

    def eliminar(self, perfil_id: str, *, borrar_datos: bool = False) -> bool:
        perfiles = self._leer_registro()
        restantes = [p for p in perfiles if p.id != perfil_id]
        if len(restantes) == len(perfiles):
            return False
        self._escribir_registro(restantes)
        if borrar_datos:
            shutil.rmtree(self.ruta_perfil(perfil_id), ignore_errors=True)
            log.info("Datos del perfil %s eliminados", perfil_id)
        return True

    def eliminar_cuenta(
        self, perfil_id: str, *, borrar_espejo: bool = False
    ) -> list[str]:
        """Elimina una cuenta por completo (registro + datos + espejo opcional).

        Devuelve las rutas borradas. Si no existía el perfil, lista vacía. Con
        ``borrar_espejo`` también se elimina la carpeta espejo asociada, lo
        que libera el alias para volver a conectar la cuenta desde cero.
        """
        perfil = self.obtener(perfil_id)
        if perfil is None:
            return []
        espejo = Path(self.config_de(perfil).sync_folder)
        borrados: list[str] = []
        raiz = self.ruta_perfil(perfil_id)
        if self.eliminar(perfil_id, borrar_datos=True):
            borrados.append(str(raiz))
        if borrar_espejo and espejo.exists() and espejo.is_dir():
            try:
                shutil.rmtree(espejo)
                borrados.append(str(espejo))
            except OSError as exc:
                log.warning("No se pudo borrar la carpeta espejo %s: %s", espejo, exc)
        log.info("Cuenta %s eliminada (%s)", perfil.id, ", ".join(borrados) or "sin datos")
        return borrados

    # ------------------------------------------------------------------
    # Rutas y configuración por perfil
    # ------------------------------------------------------------------
    def ruta_perfil(self, perfil_o_id: Perfil | str) -> Path:
        perfil_id = perfil_o_id.id if isinstance(perfil_o_id, Perfil) else perfil_o_id
        return self.base / perfil_id

    def config_de(self, perfil: Perfil) -> Config:
        raiz = self.ruta_perfil(perfil)
        if perfil.sync_folder:
            carpeta = Path(perfil.sync_folder)
        else:
            # La carpeta espejo lleva el alias saneado de la cuenta (nunca un
            # sufijo numérico ni un id opaco). Bajo Flatpak se usa el home real
            # del host: el permiso ``--filesystem=~/Gonduo:create`` expone
            # esa misma ruta dentro del sandbox.
            carpeta = self.carpeta_espejo(
                perfil.proveedor, perfil.alias or perfil.id
            )
        base = Config(
            proveedor=perfil.proveedor,
            perfil_id=perfil.id,
            cuenta=perfil.cuenta,
            etiqueta=perfil.etiqueta,
            config_dir=raiz / "config",
            cache_dir=raiz / "cache",
            db_file=raiz / "estado.db",
            sync_folder=carpeta,
        )
        return Config.load(base.config_file, base=base)

    def token_presente(self, perfil: Perfil) -> bool:
        return self.config_de(perfil).token_file.exists()

    def perfiles_sincronizados(self) -> list[Perfil]:
        """Perfiles con credenciales guardadas (listos para abrir sin login)."""
        return [p for p in self._leer_registro() if self.token_presente(p)]

    # ------------------------------------------------------------------
    # Decisión de arranque
    # ------------------------------------------------------------------
    def estado_inicio(self) -> tuple[str, list[Perfil]]:
        """``("ninguno", [])``, ``("unico", [p])`` o ``("multiple", [...])``."""
        listos = self.perfiles_sincronizados()
        if not listos:
            return "ninguno", []
        if len(listos) == 1:
            return "unico", listos
        return "multiple", listos

    def perfil_inicial(self, ultimo: str | None = None) -> Perfil | None:
        """Perfil a abrir cuando hay varios: el último usado o el primero."""
        _, listos = self.estado_inicio()
        if not listos:
            return None
        if ultimo:
            for perfil in listos:
                if perfil.id == ultimo:
                    return perfil
        return listos[0]
