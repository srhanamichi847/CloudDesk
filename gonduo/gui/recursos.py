"""Iconos vectoriales, hoja de estilos y helpers de presentación.

La estética replica el explorador de Windows/OneDrive descrito en la
especificación: fondo blanco, barra lateral clara con secciones, tabla de
detalles con columnas ``Name / Status / Date modified / Type / Size`` y
acento azul de OneDrive (``#0078d4``). Todos los iconos se dibujan con
``QPainter`` para no depender de assets externos.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

from ..utils import color_por_extension

AZUL = "#0078d4"
AZUL_GOOGLE = "#1a73e8"
VERDE = "#107c10"
AMBAR = "#c77700"
ROJO = "#d93025"
GRIS = "#5f6368"
GRIS_CLARO = "#8a8886"
FONDO_LATERAL = "#f7f7f7"
CARPETA = "#f6b93b"


# ----------------------------------------------------------------------
# Iconos dibujados a mano (sin dependencias externas ni assets)
# ----------------------------------------------------------------------
def _pixmap(px: int = 64) -> QPixmap:
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    return pm


def icono_gonduo(px: int = 64) -> QIcon:
    """Logotipo de Gonduo: nube sobre un escritorio en degradado azul."""
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    fondo = QLinearGradient(0, 0, px, px)
    fondo.setColorAt(0.0, QColor("#2563eb"))
    fondo.setColorAt(1.0, QColor("#38bdf8"))
    p.setBrush(fondo)
    p.drawRoundedRect(
        QRectF(px * 0.04, px * 0.04, px * 0.92, px * 0.92), px * 0.20, px * 0.20
    )

    p.setBrush(QColor("#ffffff"))
    # Nube
    p.drawEllipse(QRectF(px * 0.16, px * 0.30, px * 0.30, px * 0.24))
    p.drawEllipse(QRectF(px * 0.32, px * 0.20, px * 0.34, px * 0.34))
    p.drawEllipse(QRectF(px * 0.54, px * 0.30, px * 0.28, px * 0.24))
    p.drawRoundedRect(
        QRectF(px * 0.16, px * 0.40, px * 0.68, px * 0.14), px * 0.07, px * 0.07
    )
    # Escritorio
    p.drawRoundedRect(
        QRectF(px * 0.20, px * 0.60, px * 0.60, px * 0.075), px * 0.035, px * 0.035
    )
    p.drawRoundedRect(
        QRectF(px * 0.26, px * 0.665, px * 0.075, px * 0.17), px * 0.03, px * 0.03
    )
    p.drawRoundedRect(
        QRectF(px * 0.665, px * 0.665, px * 0.075, px * 0.17), px * 0.03, px * 0.03
    )
    p.end()
    return QIcon(pm)


def icono_carpeta(color: str = AZUL, px: int = 64) -> QIcon:
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = QColor(color)
    ancho = px * 0.84
    alto = px * 0.62
    x = (px - ancho) / 2
    y = px * 0.24

    cuerpo = QPainterPath()
    cuerpo.addRoundedRect(QRectF(x, y, ancho, alto), px * 0.07, px * 0.07)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPath(cuerpo)

    lengueta = QPainterPath()
    lengueta.addRoundedRect(
        QRectF(x, y - px * 0.12, ancho * 0.45, px * 0.17), px * 0.05, px * 0.05
    )
    p.setBrush(c.lighter(112))
    p.drawPath(lengueta)

    p.setBrush(QColor(255, 255, 255, 46))
    p.drawRoundedRect(
        QRectF(x + ancho * 0.06, y + alto * 0.18, ancho * 0.88, alto * 0.30),
        px * 0.04,
        px * 0.04,
    )
    p.end()
    return QIcon(pm)


def icono_archivo(color: str = GRIS, px: int = 64, doblar: bool = True) -> QIcon:
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    ancho, alto = px * 0.58, px * 0.78
    x, y = (px - ancho) / 2, (px - alto) / 2
    doblez = px * 0.18 if doblar else 0.0

    hoja = QPainterPath()
    hoja.moveTo(x, y)
    hoja.lineTo(x + ancho - doblez, y)
    hoja.lineTo(x + ancho, y + doblez)
    hoja.lineTo(x + ancho, y + alto)
    hoja.lineTo(x, y + alto)
    hoja.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ffffff"))
    p.drawPath(hoja)
    p.setBrush(QColor(color))
    p.drawPath(hoja)

    p.setPen(QPen(QColor("#ffffff"), px * 0.045))
    for i in range(3):
        yy = y + alto * (0.44 + i * 0.15)
        p.drawLine(QPointF(x + ancho * 0.20, yy), QPointF(x + ancho * 0.80, yy))
    p.end()
    return QIcon(pm)


def icono_archivo_tipo(nombre: str, px: int = 64) -> QIcon:
    """Icono de archivo coloreado según la extensión (Word, Excel, PDF...)."""
    return icono_archivo(color_por_extension(nombre), px)


def icono_google(color: str = AZUL_GOOGLE, px: int = 64) -> QIcon:
    """Triángulo tipo Drive con los tres colores de la marca."""
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    centro = px / 2
    r = px * 0.40
    tri = QPainterPath()
    tri.moveTo(centro, centro - r)
    tri.lineTo(centro + r * 0.92, centro + r * 0.72)
    tri.lineTo(centro - r * 0.92, centro + r * 0.72)
    tri.closeSubpath()
    p.setBrush(QColor("#4285f4"))
    p.drawPath(tri)

    izq = QPainterPath()
    izq.moveTo(centro, centro - r)
    izq.lineTo(centro - r * 0.46, centro + r * 0.04)
    izq.lineTo(centro - r * 0.92, centro + r * 0.72)
    izq.closeSubpath()
    p.setBrush(QColor("#0f9d58"))
    p.drawPath(izq)

    der = QPainterPath()
    der.moveTo(centro, centro - r)
    der.lineTo(centro + r * 0.46, centro + r * 0.04)
    der.lineTo(centro + r * 0.92, centro + r * 0.72)
    der.closeSubpath()
    p.setBrush(QColor("#f4b400"))
    p.drawPath(der)
    p.end()
    return QIcon(pm)


def icono_nube(px: int = 64) -> QIcon:
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(AZUL))
    p.drawEllipse(QRectF(px * 0.10, px * 0.44, px * 0.36, px * 0.32))
    p.drawEllipse(QRectF(px * 0.30, px * 0.26, px * 0.42, px * 0.50))
    p.drawEllipse(QRectF(px * 0.56, px * 0.44, px * 0.34, px * 0.32))
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(
        QRectF(px * 0.20, px * 0.62, px * 0.60, px * 0.10), px * 0.05, px * 0.05
    )
    p.end()
    return QIcon(pm)


def icono_onedrive(px: int = 64) -> QIcon:
    """Nube azul al estilo del logotipo de OneDrive."""
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    azul = QColor("#0078d4")
    azul_oscuro = QColor("#0364b8")
    claro = QColor("#50d9ff")

    # nube principal
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(azul_oscuro)
    p.drawEllipse(QRectF(px * 0.06, px * 0.46, px * 0.40, px * 0.34))
    p.setBrush(azul)
    p.drawEllipse(QRectF(px * 0.26, px * 0.24, px * 0.46, px * 0.54))
    p.setBrush(azul)
    p.drawEllipse(QRectF(px * 0.54, px * 0.42, px * 0.40, px * 0.36))
    p.setBrush(claro)
    p.drawEllipse(QRectF(px * 0.30, px * 0.26, px * 0.30, px * 0.30))
    # base plana
    p.setBrush(azul)
    p.drawRoundedRect(
        QRectF(px * 0.08, px * 0.66, px * 0.84, px * 0.16), px * 0.08, px * 0.08
    )
    p.end()
    return QIcon(pm)


def icono_proveedor(proveedor: str, px: int = 64) -> QIcon:
    if proveedor == "onedrive":
        return icono_onedrive(px)
    return icono_google(px=px)


def icono_pin(activo: bool = True, px: int = 48) -> QIcon:
    """Chincheta (pin) para la sección *Quick access*."""
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = QColor(AZUL if activo else GRIS_CLARO)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    # cabeza
    p.drawRoundedRect(
        QRectF(px * 0.22, px * 0.10, px * 0.56, px * 0.26), px * 0.08, px * 0.08
    )
    # cuerpo/aguja
    aguja = QPainterPath()
    aguja.moveTo(px * 0.34, px * 0.36)
    aguja.lineTo(px * 0.66, px * 0.36)
    aguja.lineTo(px * 0.56, px * 0.62)
    aguja.lineTo(px * 0.50, px * 0.90)
    aguja.lineTo(px * 0.44, px * 0.62)
    aguja.closeSubpath()
    p.drawPath(aguja)
    p.end()
    return QIcon(pm)


def icono_pc(px: int = 64) -> QIcon:
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(GRIS), px * 0.055))
    p.setBrush(QColor("#e8eaed"))
    p.drawRoundedRect(
        QRectF(px * 0.12, px * 0.20, px * 0.76, px * 0.50), px * 0.06, px * 0.06
    )
    p.setBrush(QColor(AZUL))
    p.drawRoundedRect(
        QRectF(px * 0.18, px * 0.26, px * 0.64, px * 0.38), px * 0.03, px * 0.03
    )
    p.setBrush(QColor(GRIS))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(
        QRectF(px * 0.42, px * 0.72, px * 0.16, px * 0.10), px * 0.02, px * 0.02
    )
    p.drawRoundedRect(
        QRectF(px * 0.24, px * 0.82, px * 0.52, px * 0.07), px * 0.03, px * 0.03
    )
    p.end()
    return QIcon(pm)


def icono_red(px: int = 64) -> QIcon:
    """Globo terráqueo para el nodo *Network*."""
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = QColor(GRIS)
    p.setPen(QPen(color, px * 0.055))
    p.setBrush(QColor("#e9f2fb"))
    p.drawEllipse(QRectF(px * 0.14, px * 0.14, px * 0.72, px * 0.72))
    p.drawEllipse(QRectF(px * 0.34, px * 0.14, px * 0.32, px * 0.72))
    p.drawLine(QPointF(px * 0.14, px * 0.50), QPointF(px * 0.86, px * 0.50))
    p.drawLine(QPointF(px * 0.22, px * 0.30), QPointF(px * 0.78, px * 0.30))
    p.drawLine(QPointF(px * 0.22, px * 0.70), QPointF(px * 0.78, px * 0.70))
    p.end()
    return QIcon(pm)


def _icono_check(px: int, color: str = VERDE) -> QIcon:
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(px * 0.06, px * 0.06, px * 0.88, px * 0.88))
    p.setPen(QPen(QColor("#ffffff"), px * 0.11, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(px * 0.26, px * 0.52), QPointF(px * 0.43, px * 0.68))
    p.drawLine(QPointF(px * 0.43, px * 0.68), QPointF(px * 0.74, px * 0.34))
    p.end()
    return QIcon(pm)


def _icono_nube_estado(px: int, color: str, relleno: bool, check: bool = False) -> QIcon:
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = QColor(color)
    p.setPen(QPen(c, px * 0.075))
    p.setBrush(c if relleno else QColor(255, 255, 255, 0))
    p.drawEllipse(QRectF(px * 0.08, px * 0.46, px * 0.34, px * 0.30))
    p.drawEllipse(QRectF(px * 0.28, px * 0.26, px * 0.42, px * 0.48))
    p.drawEllipse(QRectF(px * 0.56, px * 0.44, px * 0.36, px * 0.32))
    if check:
        p.setPen(
            QPen(QColor("#ffffff"), px * 0.10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        p.drawLine(QPointF(px * 0.34, px * 0.56), QPointF(px * 0.45, px * 0.67))
        p.drawLine(QPointF(px * 0.45, px * 0.67), QPointF(px * 0.66, px * 0.45))
    p.end()
    return QIcon(pm)


def icono_estado(estado: str, px: int = 48) -> QIcon | None:
    """Icono de la columna *Status* según el estado del motor."""
    if estado in ("", "local"):
        return None
    if estado == "sincronizado":
        return _icono_nube_estado(px, AZUL, relleno=True, check=True)
    if estado == "fijado":
        return _icono_check(px, VERDE)
    if estado == "solo_nube":
        return _icono_nube_estado(px, AZUL, relleno=False)
    if estado == "pendiente":
        pm = _pixmap(px)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QColor(AMBAR)
        p.setPen(QPen(c, px * 0.10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(px * 0.18, px * 0.18, px * 0.64, px * 0.64), 30 * 16, 150 * 16)
        p.drawArc(QRectF(px * 0.18, px * 0.18, px * 0.64, px * 0.64), 210 * 16, 150 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPolygon(
            [
                QPointF(px * 0.68, px * 0.16),
                QPointF(px * 0.86, px * 0.42),
                QPointF(px * 0.58, px * 0.40),
            ]
        )
        p.drawPolygon(
            [
                QPointF(px * 0.32, px * 0.84),
                QPointF(px * 0.14, px * 0.58),
                QPointF(px * 0.42, px * 0.60),
            ]
        )
        p.end()
        return QIcon(pm)
    if estado == "conflicto":
        pm = _pixmap(px)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ROJO))
        p.drawPolygon(
            [
                QPointF(px * 0.50, px * 0.10),
                QPointF(px * 0.92, px * 0.86),
                QPointF(px * 0.08, px * 0.86),
            ]
        )
        p.setPen(QPen(QColor("#ffffff"), px * 0.10))
        p.drawLine(QPointF(px * 0.50, px * 0.34), QPointF(px * 0.50, px * 0.60))
        p.drawPoint(QPointF(px * 0.50, px * 0.74))
        p.end()
        return QIcon(pm)
    return None


def icono_flecha_arriba(px: int = 64) -> QIcon:
    return _icono_flecha(px, arriba=True)


def icono_flecha_abajo(px: int = 64) -> QIcon:
    return _icono_flecha(px, arriba=False)


def _icono_flecha(px: int, arriba: bool) -> QIcon:
    pm = _pixmap(px)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = QColor(AZUL)
    p.setBrush(color)
    p.setPen(Qt.PenStyle.NoPen)
    if arriba:
        p.drawPolygon(
            [
                QPointF(px * 0.50, px * 0.16),
                QPointF(px * 0.84, px * 0.54),
                QPointF(px * 0.62, px * 0.54),
                QPointF(px * 0.62, px * 0.86),
                QPointF(px * 0.38, px * 0.86),
                QPointF(px * 0.38, px * 0.54),
                QPointF(px * 0.16, px * 0.54),
            ]
        )
    else:
        p.drawPolygon(
            [
                QPointF(px * 0.50, px * 0.84),
                QPointF(px * 0.84, px * 0.46),
                QPointF(px * 0.62, px * 0.46),
                QPointF(px * 0.62, px * 0.14),
                QPointF(px * 0.38, px * 0.14),
                QPointF(px * 0.38, px * 0.46),
                QPointF(px * 0.16, px * 0.46),
            ]
        )
    p.end()
    return QIcon(pm)


# ----------------------------------------------------------------------
# Etiquetas de estado
# ----------------------------------------------------------------------
#: Clave i18n de cada estado de sincronización.
CLAVES_ESTADO: dict[str, str] = {
    "sincronizado": "estado.sincronizado",
    "fijado": "estado.fijado",
    "solo_nube": "estado.solo_nube",
    "pendiente": "estado.pendiente",
    "conflicto": "estado.conflicto",
    "local": "estado.local",
}


def texto_estado(estado: str) -> str:
    """Etiqueta visible del estado, en el idioma activo."""
    from ..i18n import t

    clave = CLAVES_ESTADO.get(estado)
    if clave is None:
        return ""
    return t(clave)


# ----------------------------------------------------------------------
# Hoja de estilos (delegada al tema coherente claro/oscuro)
# ----------------------------------------------------------------------
from .tema import HOJA_ESTILOS  # noqa: E402,F401 - compatibilidad


def fuente(px: int, peso: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont()
    f.setPixelSize(px)
    f.setWeight(peso)
    return f


def color_estado(estado: str) -> tuple[str, str]:
    """(color, texto) del estado del motor, usando tokens del tema activo."""
    from ..i18n import t as _t
    from .tema import paleta_actual

    tokens = paleta_actual()
    return {
        "idle": (tokens.texto_suave, _t("estado.motor_idle")),
        "syncing": (tokens.acento, _t("estado.motor_syncing")),
        "paused": (tokens.aviso, _t("estado.motor_paused")),
        "error": (tokens.peligro, _t("estado.motor_error")),
    }.get(estado, (tokens.texto_suave, estado.capitalize()))
