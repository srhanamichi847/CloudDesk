"""Icono en la bandeja del sistema (opcional).

Se activa con ``--tray`` o ``"tray": true`` en la configuración. Si
``pystray``/``Pillow`` no están instalados o no hay servidor gráfico, el
sincronizador sigue funcionando sin bandeja.
"""

from __future__ import annotations

import logging
import threading
import webbrowser

log = logging.getLogger("gonduo.tray")

COLORES = {
    "idle": (61, 133, 198),
    "syncing": (46, 204, 113),
    "paused": (241, 196, 15),
    "error": (231, 76, 60),
}


def _crear_imagen(color: tuple[int, int, int], tam: int = 64):
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (tam, tam), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Forma de carpeta
    d.rounded_rectangle([4, 14, tam - 4, tam - 8], radius=10, fill=(*color, 255))
    d.rounded_rectangle([8, 8, 30, 22], radius=5, fill=(*color, 255))
    # Marca de verificación
    d.line([(20, tam // 2 + 4), (29, tam // 2 + 13), (45, tam // 2 - 6)],
           fill=(255, 255, 255, 255), width=5)
    return img


def lanzar_bandeja(motor, config) -> threading.Thread | None:
    """Arranca el icono de bandeja en un hilo aparte."""
    try:
        import pystray
        from PIL import Image  # noqa: F401  (validación temprana)
    except Exception as exc:  # noqa: BLE001
        log.warning("Bandeja no disponible (%s). Instala pystray y pillow.", exc)
        return None

    if not (config.sync_folder.exists()):
        config.sync_folder.mkdir(parents=True, exist_ok=True)

    icono: pystray.Icon | None = None
    estado_actual = {"nombre": "idle"}

    def _refrescar(estado: str) -> None:
        estado_actual["nombre"] = estado
        if icono is not None:
            try:
                icono.icon = _crear_imagen(COLORES.get(estado, COLORES["idle"]))
                icono.title = f"Gonduo · {estado}"
                icono.update_menu()
            except Exception:  # noqa: BLE001
                pass

    def _abrir_carpeta(icon, item):
        webbrowser.open(config.sync_folder.as_uri())

    def _abrir_log(icon, item):
        if config.log_file and config.log_file.exists():
            webbrowser.open(config.log_file.as_uri())

    def _alternar(icon, item):
        if motor.estado.estado == "paused":
            motor.reanudar()
        else:
            motor.pausar()

    def _salir(icon, item):
        try:
            motor.detener()
        finally:
            icon.stop()

    def _etiqueta(_):
        r = motor.resumen()
        e = r["estado"]
        if e == "paused":
            return "Reanudar sincronización"
        return "Pausar sincronización"

    menu = pystray.Menu(
        pystray.MenuItem("Abrir carpeta", _abrir_carpeta, default=True),
        pystray.MenuItem(lambda item: _etiqueta(item), _alternar),
        pystray.MenuItem("Ver registro", _abrir_log),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Salir", _salir),
    )

    icono = pystray.Icon(
        "gonduo",
        _crear_imagen(COLORES["idle"]),
        "Gonduo · idle",
        menu,
    )
    motor.estado.observar(_refrescar)

    hilo = threading.Thread(target=icono.run, name="bandeja", daemon=True)
    hilo.start()
    log.info("Icono de bandeja iniciado.")
    return hilo
