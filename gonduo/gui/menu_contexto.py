"""Menú contextual estilo Explorer/OneDrive.

Se construye a partir de un ``ContextoMenu`` (dataclass con banderas y
callbacks), lo que permite probarlo en modo ``offscreen`` sin ventana real ni
diálogos modales.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMenu, QWidget

from ..i18n import t as _t


@dataclass
class ContextoMenu:
    """Estado de la selección que decide qué entradas se muestran."""

    hay_seleccion: bool = False
    es_carpeta: bool = False
    es_documento_oficina: bool = False
    es_google_app: bool = False
    en_nube: bool = False
    es_local: bool = False
    es_solo_nube: bool = False
    es_fijado: bool = False
    puede_liberar: bool = False
    vista: str = "detalles"
    nombre: str = ""
    icono_proveedor: object | None = None
    #: Hay selección (habilita Copiar/Mover a…).
    puede_copiar: bool = False
    #: El portapapeles interno tiene algo (habilita Pegar).
    hay_portapapeles: bool = False
    #: Cuentas de destino para copiar/mover: ``[(perfil_id, título), …]``.
    cuentas_destino: list[tuple[str, str]] = field(default_factory=list)
    #: Suites ofimáticas detectadas: ``[(id, nombre), …]``.
    suites: list[tuple[str, str]] = field(default_factory=list)
    #: Texto del botón principal de apertura (p. ej. ``Open with LibreOffice``).
    etiqueta_apertura: str = ""
    acciones: dict[str, Callable[[], None]] = field(default_factory=dict)


def _accion(menu: QMenu, texto: str, callback: Callable[[], None] | None, *, atajo=None,
            habilitado: bool = True, checkable: bool = False, marcado: bool = False) -> QAction:
    accion = QAction(texto, menu)
    if atajo is not None:
        accion.setShortcut(QKeySequence(atajo))
    accion.setEnabled(habilitado)
    if checkable:
        accion.setCheckable(True)
        accion.setChecked(marcado)
    if callback is not None:
        accion.triggered.connect(callback)
    return accion


def construir_menu_contexto(
    parent: QWidget | None,
    ctx: ContextoMenu,
) -> QMenu:
    """Devuelve el menú contextual completo para la selección actual."""
    menu = QMenu(parent)
    acciones = ctx.acciones
    hay = ctx.hay_seleccion

    # --- View / Sort by / Refresh ---------------------------------------
    vista_menu = menu.addMenu(_t("menu.view"))
    for texto, clave, item in (
        (_t("menu.icons_xl"), "vista_iconos_grandes", "grandes"),
        (_t("menu.icons_l"), "vista_iconos_medianos", "medianos"),
        (_t("menu.icons_m"), "vista_iconos_pequenos", "pequenos"),
        (_t("menu.details"), "vista_detalles", "detalles"),
    ):
        vista_menu.addAction(
            _accion(
                vista_menu,
                texto,
                acciones.get(clave),
                checkable=True,
                marcado=ctx.vista == item,
            )
        )

    orden_menu = menu.addMenu(_t("menu.sort_by"))
    for texto, clave in (
        (_t("menu.name"), "orden_nombre"),
        (_t("menu.date"), "orden_fecha"),
        (_t("menu.type"), "orden_tipo"),
        (_t("menu.size"), "orden_tamano"),
    ):
        orden_menu.addAction(_accion(orden_menu, texto, acciones.get(clave)))
    orden_menu.addSeparator()
    orden_menu.addAction(_accion(orden_menu, _t("menu.asc"), acciones.get("orden_asc")))
    orden_menu.addAction(_accion(orden_menu, _t("menu.desc"), acciones.get("orden_desc")))

    menu.addAction(_accion(menu, _t("menu.refresh"), acciones.get("refrescar"), atajo="F5"))
    menu.addSeparator()

    # --- Abrir / editar -------------------------------------------------
    menu.addAction(_accion(menu, _t("menu.open"), acciones.get("abrir"), habilitado=hay))
    if hay and not ctx.es_carpeta and (ctx.es_documento_oficina or ctx.es_google_app):
        menu.addAction(
            _accion(
                menu,
                ctx.etiqueta_apertura or _t("menu.open_with", suite="ONLYOFFICE"),
                acciones.get("onlyoffice"),
                habilitado=True,
            )
        )
        # Si hay varias suites instaladas, deja elegir cuál usar.
        if len(ctx.suites) > 1:
            elegir = menu.addMenu(_t("menu.open_with_ellipsis"))
            for suite_id, nombre in ctx.suites:
                elegir.addAction(
                    _accion(
                        elegir,
                        nombre,
                        acciones.get(f"suite:{suite_id}"),
                        habilitado=True,
                    )
                )
    if hay and ctx.en_nube:
        ver_online = _accion(menu, _t("menu.view_online"), acciones.get("ver_online"), habilitado=True)
        if ctx.icono_proveedor is not None:
            ver_online.setIcon(ctx.icono_proveedor)
        menu.addAction(ver_online)
    menu.addSeparator()

    # --- Acciones de nube -------------------------------------------------
    if hay and ctx.en_nube:
        fijar = _accion(
            menu,
            _t("menu.keep_device"),
            acciones.get("alternar_fijado") or acciones.get("fijar"),
            checkable=True,
            marcado=ctx.es_fijado,
            habilitado=not ctx.es_fijado or "alternar_fijado" in acciones,
        )
        menu.addAction(fijar)
        liberar = _accion(
            menu,
            _t("menu.free_space"),
            acciones.get("liberar"),
            habilitado=bool(ctx.puede_liberar and not ctx.es_fijado and not ctx.es_carpeta),
        )
        menu.addAction(liberar)
        menu.addSeparator()

    # --- Copiar a… / Mover a… / Pegar ---------------------------------
    if hay:
        copiar_menu = menu.addMenu(_t("menu.copy_to"))
        copiar_menu.addAction(
            _accion(copiar_menu, _t("menu.copy_local"), acciones.get("copiar_a_local"), habilitado=True)
        )
        for perfil_id, titulo in ctx.cuentas_destino:
            copiar_menu.addAction(
                _accion(copiar_menu, titulo, acciones.get(f"copiar_a:{perfil_id}"), habilitado=True)
            )
        mover_menu = menu.addMenu(_t("menu.move_to"))
        mover_menu.addAction(
            _accion(mover_menu, _t("menu.move_local"), acciones.get("mover_a_local"), habilitado=True)
        )
        for perfil_id, titulo in ctx.cuentas_destino:
            mover_menu.addAction(
                _accion(mover_menu, titulo, acciones.get(f"mover_a:{perfil_id}"), habilitado=True)
            )
        menu.addAction(
            _accion(menu, _t("menu.paste"), acciones.get("pegar"), habilitado=ctx.hay_portapapeles)
        )
        menu.addSeparator()

    # --- Operaciones de archivo/carpeta ---------------------------------
    nuevo_menu = menu.addMenu(_t("menu.new"))
    nuevo_menu.addAction(
        _accion(nuevo_menu, _t("menu.folder"), acciones.get("nueva_carpeta"), habilitado=True)
    )
    menu.addAction(_accion(menu, _t("menu.rename"), acciones.get("renombrar"), atajo="F2",
                           habilitado=hay))
    menu.addAction(_accion(menu, _t("menu.trash"), acciones.get("papelera"), atajo="Delete",
                           habilitado=hay))
    menu.addSeparator()

    menu.addAction(
        _accion(menu, _t("menu.properties"), acciones.get("propiedades"), habilitado=hay)
    )
    menu.addSeparator()
    menu.addAction(_accion(menu, _t("menu.settings"), acciones.get("ajustes")))
    return menu
