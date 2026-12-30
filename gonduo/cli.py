"""Interfaz de línea de comandos de Gonduo (Google Drive + OneDrive)."""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
from pathlib import Path

from . import auth
from .config import Config
from .estado import BloqueoInstancia, EstadoDB
from .nube import auth_onedrive as auth_ms
from .nube.google import ClienteDrive
from .perfiles import GestorPerfiles, Perfil
from .servicio import crear_cliente
from .sync import MotorSync
from .utils import setup_logging, tamano_legible

log = logging.getLogger("gonduo.cli")


# ----------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------
def _resolver(args) -> tuple[Perfil | None, Config]:
    """Devuelve ``(perfil, config)`` según ``--perfil``/``--proveedor``/registro."""
    gestor = GestorPerfiles()
    perfil: Perfil | None = None
    if getattr(args, "perfil", None):
        perfil = gestor.obtener(args.perfil)
        if perfil is None:
            raise SystemExit(f"No existe el perfil {args.perfil!r}")
    elif getattr(args, "proveedor", None):
        for candidato in gestor.perfiles_sincronizados():
            if candidato.proveedor == args.proveedor:
                perfil = candidato
                break
    else:
        perfil = gestor.perfil_inicial()

    if perfil is not None:
        config = gestor.config_de(perfil)
    else:
        config = Config.load(getattr(args, "config", None))

    if getattr(args, "folder", None):
        config.sync_folder = Path(args.folder).expanduser().resolve()
    if getattr(args, "verbose", False):
        config.verbose = True
    if getattr(args, "tray", None) is not None:
        config.tray = bool(args.tray)
    return perfil, config


def _cliente_o_error(perfil: Perfil | None, config: Config):
    if perfil is not None:
        cliente = crear_cliente(perfil, config)
        if cliente is None:
            print(
                "No hay credenciales válidas para este perfil. "
                "Ejecuta `gonduo login` o reconecta desde la GUI.",
                file=sys.stderr,
            )
        return cliente
    # Modo legado (sin perfiles): Google Drive con --config/--folder.
    try:
        service = auth.autenticar(config)
    except auth.AutenticacionError as exc:
        print(f"Error de autenticación: {exc}", file=sys.stderr)
        return None
    return ClienteDrive(service, config)


def _imprimir_tabla(regs, limite: int = 200) -> None:
    if not regs:
        print("(sin archivos registrados)")
        return
    print(f"{'TIPO':7} {'TAMAÑO':>10}  {'RUTA LOCAL':50} ID")
    for reg in regs[:limite]:
        tipo = "DIR " if reg.es_carpeta else "FILE"
        tam = "" if reg.es_carpeta or reg.size is None else tamano_legible(reg.size)
        print(f"{tipo:7} {tam:>10}  {reg.local_path[:50]:50} {reg.file_id[:12]}")
    if len(regs) > limite:
        print(f"... y {len(regs) - limite} más")


# ----------------------------------------------------------------------
# Comandos
# ----------------------------------------------------------------------
def cmd_login(args) -> int:
    proveedor = getattr(args, "proveedor", None) or "google"
    gestor = GestorPerfiles()
    if getattr(args, "perfil", None):
        perfil = gestor.obtener(args.perfil)
        if perfil is None:
            perfil = gestor.crear(proveedor, etiqueta="Nueva cuenta", perfil_id=args.perfil)
    else:
        perfil, _ = _resolver(args)
        if perfil is None:
            etiquetas = {"google": "Google account", "onedrive": "Microsoft account"}
            perfil = gestor.crear(proveedor, etiqueta=etiquetas.get(proveedor, proveedor))

    config = gestor.config_de(perfil)
    config.ensure_dirs()
    if proveedor == "onedrive":
        try:
            auth_ms.autenticar_interactivo(
                config, al_obtener_url=lambda url: print(f"Autoriza en: {url}")
            )
            cliente = crear_cliente(perfil, config)
            info = cliente.info_usuario() if cliente is not None else {}
        except Exception as exc:  # noqa: BLE001
            print(f"Error: {exc}", file=sys.stderr)
            return 2
    else:
        try:
            service = auth.autenticar(config)
            info = ClienteDrive(service, config).info_usuario()
        except auth.AutenticacionError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2

    gestor.actualizar(
        perfil.id,
        etiqueta=info.get("nombre") or perfil.etiqueta,
        cuenta=info.get("email") or perfil.cuenta,
    )
    print("Autenticación correcta.")
    print(f"  Perfil  : {perfil.id} ({perfil.nombre_proveedor})")
    print(f"  Usuario : {info.get('nombre')} <{info.get('email')}>")
    print(f"  Token   : {config.token_file}")
    return 0


def cmd_gui(args) -> int:
    """Abre la interfaz gráfica Qt."""
    try:
        from .gui import ejecutar_gui
    except ImportError as exc:  # pragma: no cover - depende del entorno
        print(
            "La interfaz gráfica necesita PySide6:\n"
            "    pip install 'PySide6>=6.6'\n"
            f"Detalle: {exc}",
            file=sys.stderr,
        )
        return 2
    return ejecutar_gui()


def cmd_info(args) -> int:
    perfil, config = _resolver(args)
    cliente = _cliente_o_error(perfil, config)
    if cliente is None:
        return 2
    info = cliente.info_usuario()
    print(f"Proveedor      : {cliente.etiqueta}")
    print(f"Usuario        : {info.get('nombre')} <{info.get('email')}>")
    print(f"Perfil         : {perfil.id if perfil else '(legado)'}")
    print(f"Carpeta local  : {config.sync_folder}")
    print(f"Configuración  : {config.config_dir}")
    usado = int(info.get("usado") or 0)
    total = int(info.get("limite") or 0)
    print(
        f"Almacenamiento : {tamano_legible(usado)} usados"
        + (f" de {tamano_legible(total)}" if total else "")
    )
    if config.db_file and config.db_file.exists():
        db = EstadoDB(config.db_file)
        print(f"Archivos en DB : {db.contar()}")
        db.close()
        print(f"Tamaño DB      : {tamano_legible(config.db_file.stat().st_size)}")
    return 0


def cmd_sync(args) -> int:
    perfil, config = _resolver(args)
    setup_logging(config.verbose, config.log_file)
    config.ensure_dirs()

    bloqueo = BloqueoInstancia(config.lock_file)
    if not bloqueo.adquirir():
        print(f"Ya hay un sincronizador activo ({config.lock_file}).", file=sys.stderr)
        return 3

    db = EstadoDB(config.db_file)
    cliente = _cliente_o_error(perfil, config)
    if cliente is None:
        db.close()
        bloqueo.liberar()
        return 2
    motor = MotorSync(config, db, cliente)
    motor.arrancar()

    if config.tray:
        from .tray import lanzar_bandeja

        lanzar_bandeja(motor, config)

    parada = threading.Event()

    def _senal(signum, _frame):
        log.info("Señal %s recibida; deteniendo...", signum)
        parada.set()

    signal.signal(signal.SIGINT, _senal)
    signal.signal(signal.SIGTERM, _senal)

    print(f"Sincronizando {cliente.etiqueta}: {config.sync_folder} (Ctrl+C para salir)")
    try:
        while not parada.is_set():
            parada.wait(1.0)
    finally:
        motor.detener()
        db.close()
        bloqueo.liberar()
    return 0


def cmd_once(args) -> int:
    """Un único ciclo: escanear, reconciliar, aplicar cambios y salir."""
    perfil, config = _resolver(args)
    setup_logging(config.verbose, config.log_file)
    config.ensure_dirs()

    bloqueo = BloqueoInstancia(config.lock_file)
    if not bloqueo.adquirir():
        print(f"Ya hay un sincronizador activo ({config.lock_file}).", file=sys.stderr)
        return 3

    db = EstadoDB(config.db_file)
    try:
        cliente = _cliente_o_error(perfil, config)
        if cliente is None:
            return 2
        motor = MotorSync(config, db, cliente)
        motor.raiz_remota = cliente.raiz_id()
        motor._escanear_remoto_completo()      # noqa: SLF001
        motor._reconciliar_inicial()           # noqa: SLF001
        motor._procesar_cambios_remotos()      # noqa: SLF001
        motor._reintentar_pendientes()         # noqa: SLF001
        resumen = motor.resumen()
        print(json.dumps(resumen, indent=2, ensure_ascii=False))
    finally:
        db.close()
        bloqueo.liberar()
    return 0


def cmd_status(args) -> int:
    perfil, config = _resolver(args)
    if not config.db_file.exists():
        print("Todavía no hay estado local. Ejecuta `sync` primero.")
        return 1
    db = EstadoDB(config.db_file)
    try:
        ocupado = not BloqueoInstancia(config.lock_file).adquirir()
        print(f"Proveedor      : {config.proveedor}")
        print(f"Perfil         : {perfil.id if perfil else '(legado)'}")
        print(f"Demonio        : {'ACTIVO' if ocupado else 'detenido'}")
        print(f"Carpeta local  : {config.sync_folder}")
        print(f"Archivos en DB : {db.contar()}")
        print(f"Token de sync  : {db.obtener_meta('startPageToken', '(ninguno)')}")
        pendientes = db.pendientes()
        print(f"Pendientes     : {len(pendientes)}")
        for tipo, rel in pendientes[:20]:
            print(f"   - {tipo}: {rel}")
        if args.archivos:
            print()
            _imprimir_tabla(db.listar(), limite=args.limite)
    finally:
        db.close()
    return 0


def cmd_list(args) -> int:
    perfil, config = _resolver(args)
    if not config.db_file.exists():
        print("Todavía no hay estado local. Ejecuta `sync` primero.")
        return 1
    db = EstadoDB(config.db_file)
    try:
        _imprimir_tabla(db.listar(), limite=args.limite)
    finally:
        db.close()
    return 0


def cmd_reset(args) -> int:
    if getattr(args, "fabrica", False):
        return _reset_de_fabrica(args)
    perfil, config = _resolver(args)
    if not args.yes:
        respuesta = input(
            f"Se borrará el estado local en {config.db_file}.\n"
            "Los archivos locales NO se tocan. ¿Continuar? [s/N] "
        )
        if respuesta.strip().lower() not in ("s", "si", "sí", "y", "yes"):
            print("Cancelado.")
            return 1
    for sufijo in ("", "-wal", "-shm"):
        Path(str(config.db_file) + sufijo).unlink(missing_ok=True)
    print("Estado local eliminado. La próxima ejecución hará un escaneo completo.")
    return 0


def _reset_de_fabrica(args) -> int:
    """Borra cuentas, tokens, bases, cachés y carpetas espejo de Gonduo."""
    from . import reset as reset_mod

    gestor = GestorPerfiles()
    pendientes = reset_mod.listar_limpieza(gestor)
    print("Se eliminará (dejando Gonduo como en la primera ejecución):")
    for ruta in pendientes:
        print(f"  • {ruta}")
    if not getattr(args, "yes", False):
        respuesta = input(
            "\nIncluye tokens, credenciales, estado.db, ajustes y carpetas "
            "espejo. ¿Continuar? [s/N] "
        )
        if respuesta.strip().lower() not in ("s", "si", "sí", "y", "yes"):
            print("Cancelado.")
            return 1
    resultado = reset_mod.restablecer(gestor)
    for ruta in resultado.eliminados:
        print(f"eliminado: {ruta}")
    for error in resultado.errores:
        print(f"no se pudo borrar: {error}", file=sys.stderr)
    print(
        f"Gonduo restablecido: {resultado.total} elemento(s) eliminados. "
        "La próxima vez se pedirá conectar la cuenta desde cero."
    )
    return 0 if not resultado.errores else 1


def cmd_config(args) -> int:
    perfil, config = _resolver(args)
    config.ensure_dirs()
    if config.config_file.exists() and not args.force:
        print(f"Ya existe {config.config_file} (usa --force para sobrescribir).")
        print(config.config_file.read_text(encoding="utf-8"))
        return 1
    config.config_file.write_text(
        json.dumps(config.as_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Configuración escrita en {config.config_file}")
    return 0


def cmd_perfiles(args) -> int:
    gestor = GestorPerfiles()
    perfiles = gestor.listar()
    if not perfiles:
        print("(sin perfiles configurados)")
        return 0
    print(f"{'ID':34} {'PROVEEDOR':10} {'TOKEN':5} ETIQUETA")
    for perfil in perfiles:
        token = "sí" if gestor.token_presente(perfil) else "no"
        print(f"{perfil.id:34} {perfil.proveedor:10} {token:5} {perfil.etiqueta}")
    return 0


# ----------------------------------------------------------------------
# Parser
# ----------------------------------------------------------------------
def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gonduo",
        description="Sincroniza Google Drive y OneDrive con carpetas locales (modo espejo).",
    )
    parser.add_argument("--config", help="Ruta a config.json alternativo (modo legado)")
    parser.add_argument("--folder", help="Carpeta local de sincronización")
    parser.add_argument("--perfil", help="ID de perfil (ver subcomando `perfiles`)")
    parser.add_argument("--proveedor", choices=("google", "onedrive"), help="Proveedor")
    parser.add_argument("-v", "--verbose", action="store_true", help="Log detallado")
    sub = parser.add_subparsers(dest="comando", required=True)

    p_login = sub.add_parser("login", help="Autenticarse con un proveedor")
    p_login.set_defaults(func=cmd_login)

    p_gui = sub.add_parser("gui", help="Abrir la interfaz gráfica (Qt)")
    p_gui.set_defaults(func=cmd_gui)

    p_info = sub.add_parser("info", help="Mostrar usuario, cuota y estado")
    p_info.set_defaults(func=cmd_info)

    p_sync = sub.add_parser("sync", help="Ejecutar la sincronización continua")
    p_sync.add_argument("--tray", dest="tray", action="store_true", default=None,
                        help="Mostrar icono en la bandeja")
    p_sync.add_argument("--no-tray", dest="tray", action="store_false",
                        help="No mostrar icono en la bandeja")
    p_sync.set_defaults(func=cmd_sync)

    p_once = sub.add_parser("once", help="Ejecutar un único ciclo y salir")
    p_once.set_defaults(func=cmd_once)

    p_status = sub.add_parser("status", help="Estado del demonio y de la base local")
    p_status.add_argument("-a", "--archivos", action="store_true", help="Listar archivos")
    p_status.add_argument("--limite", type=int, default=200)
    p_status.set_defaults(func=cmd_status)

    p_list = sub.add_parser("list", help="Listar archivos sincronizados")
    p_list.add_argument("--limite", type=int, default=200)
    p_list.set_defaults(func=cmd_list)

    p_reset = sub.add_parser("reset", help="Borrar el estado local (fuerza escaneo completo)")
    p_reset.add_argument("-y", "--yes", action="store_true", help="No preguntar")
    p_reset.add_argument(
        "--fabrica",
        "--todo",
        dest="fabrica",
        action="store_true",
        help=(
            "Reset de fábrica: borra cuentas, tokens, credenciales, estado.db, "
            "cachés, ajustes y carpetas espejo (incluidas las huérfanas)"
        ),
    )
    p_reset.set_defaults(func=cmd_reset)

    p_cfg = sub.add_parser("config", help="Crear/mostrar config.json")
    p_cfg.add_argument("--force", action="store_true", help="Sobrescribir si existe")
    p_cfg.set_defaults(func=cmd_config)

    p_perfiles = sub.add_parser("perfiles", help="Listar perfiles/cuentas configurados")
    p_perfiles.set_defaults(func=cmd_perfiles)

    return parser


def main(argv: list[str] | None = None) -> int:
    from .rutas import migrar_estado_legado

    for movimiento in migrar_estado_legado():
        logging.getLogger("gonduo.cli").info("Estado migrado: %s", movimiento)
    parser = construir_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
