"""Generadores y validadores mínimos de documentos Office/PDF reales.

Se usan en:

* ``onlyoffice.py``: al validar un archivo antes de abrirlo (detecta un
  ``.docx`` de texto plano que ONLYOFFICE rechazaría con «El formato del
  archivo no es compatible») y al convertir una copia de texto plano/CSV a
  ``.docx``/``.xlsx`` cuando el conversor ``x2t`` no está disponible.
* Las pruebas: generan documentos reales sin depender de binarios externos.

Todos los generadores producen OOXML (ZIP con ``[Content_Types].xml``,
relaciones e XML de contenido) y un PDF 1.4 válido, comprobables con
``zipfile``/``file``.
"""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

XML_DECL = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'

NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS_OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

#: Firma mágica de los contenedores OOXML/ODF (ZIP).
ZIP_MAGICA = b"PK\x03\x04"
#: Firma mágica de un PDF.
PDF_MAGICA = b"%PDF-"


def _empaquetar(entradas: list[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for nombre, datos in entradas:
            zf.writestr(nombre, datos)
    return buffer.getvalue()


def _relaciones(items: list[tuple[str, str, str]]) -> bytes:
    relaciones = "".join(
        f'<Relationship Id="{rid}" Type="{tipo}" Target="{destino}"/>'
        for rid, tipo, destino in items
    )
    return XML_DECL + (
        f'<Relationships xmlns="{NS_REL}">{relaciones}</Relationships>'
    ).encode()


def _contenidos(defaults: list[tuple[str, str]], overrides: list[tuple[str, str]]) -> bytes:
    partes = [
        f'<Default Extension="{ext}" ContentType="{ct}"/>' for ext, ct in defaults
    ] + [f'<Override PartName="{parte}" ContentType="{ct}"/>' for parte, ct in overrides]
    return XML_DECL + (
        f'<Types xmlns="{NS_CT}">{"".join(partes)}</Types>'
    ).encode()


# ----------------------------------------------------------------------
# DOCX
# ----------------------------------------------------------------------
def _parrafo(texto: str) -> str:
    return f"<w:p><w:r><w:t xml:space=\"preserve\">{escape(texto)}</w:t></w:r></w:p>"


def docx_minimo(texto: str, *, titulo: str | None = None) -> bytes:
    """Genera un ``.docx`` válido con un párrafo por línea de ``texto``."""
    lineas = [linea for linea in texto.splitlines()] or [""]
    cuerpo = "".join(_parrafo(linea) for linea in lineas)
    documento = XML_DECL + (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{cuerpo}"
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>'
        "</w:body></w:document>"
    ).encode()
    contenido = _contenidos(
        [("rels", "application/vnd.openxmlformats-package.relationships+xml"),
         ("xml", "application/xml")],
        [
            (
                "/word/document.xml",
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document.main+xml",
            )
        ],
    )
    rels = _relaciones(
        [
            (
                "rId1",
                f"{NS_OFFICE_REL}/officeDocument",
                "word/document.xml",
            )
        ]
    )
    entradas = [
        ("[Content_Types].xml", contenido),
        ("_rels/.rels", rels),
        ("word/document.xml", documento),
    ]
    if titulo:
        entradas.append(
            (
                "docProps/core.xml",
                XML_DECL
                + (
                    '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/'
                    'package/2006/metadata/core-properties" '
                    'xmlns:dc="http://purl.org/dc/elements/1.1/">'
                    f"<dc:title>{escape(titulo)}</dc:title>"
                    "</cp:coreProperties>"
                ).encode(),
            )
        )
    return _empaquetar(entradas)


# ----------------------------------------------------------------------
# XLSX
# ----------------------------------------------------------------------
def _columna(indice: int) -> str:
    letras = ""
    indice += 1
    while indice:
        indice, resto = divmod(indice - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


def xlsx_minimo(filas: list[list[str]], *, hoja: str = "Hoja1") -> bytes:
    """Genera un ``.xlsx`` válido con celdas de texto en línea."""
    xml_filas: list[str] = []
    for numero, fila in enumerate(filas, start=1):
        celdas = "".join(
            f'<c r="{_columna(col)}{numero}" t="inlineStr">'
            f"<is><t>{escape(str(valor))}</t></is></c>"
            for col, valor in enumerate(fila)
        )
        xml_filas.append(f'<row r="{numero}">{celdas}</row>')
    hoja_xml = XML_DECL + (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(xml_filas)}</sheetData></worksheet>"
    ).encode()
    libro = XML_DECL + (
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'xmlns:r="{NS_OFFICE_REL}">'
        f'<sheets><sheet name="{escape(hoja)}" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    ).encode()
    rels_libro = _relaciones(
        [
            (
                "rId1",
                f"{NS_OFFICE_REL}/worksheet",
                "worksheets/sheet1.xml",
            )
        ]
    )
    contenido = _contenidos(
        [("rels", "application/vnd.openxmlformats-package.relationships+xml"),
         ("xml", "application/xml")],
        [
            (
                "/xl/workbook.xml",
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet.main+xml",
            ),
            (
                "/xl/worksheets/sheet1.xml",
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.worksheet+xml",
            ),
        ],
    )
    rels = _relaciones(
        [("rId1", f"{NS_OFFICE_REL}/officeDocument", "xl/workbook.xml")]
    )
    return _empaquetar(
        [
            ("[Content_Types].xml", contenido),
            ("_rels/.rels", rels),
            ("xl/workbook.xml", libro),
            ("xl/_rels/workbook.xml.rels", rels_libro),
            ("xl/worksheets/sheet1.xml", hoja_xml),
        ]
    )


# ----------------------------------------------------------------------
# PPTX
# ----------------------------------------------------------------------
_NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_NS_R = NS_OFFICE_REL

_ARBOL_VACIO = (
    "<p:spTree>"
    '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
    '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
    '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
    "</p:spTree>"
)


def _caja_texto(shape_id: int, nombre: str, texto: str, x: int, y: int, cx: int, cy: int) -> str:
    parrafos = "".join(
        f'<a:p><a:r><a:rPr lang="es-ES"/><a:t>{escape(linea)}</a:t></a:r></a:p>'
        for linea in (texto.splitlines() or [""])
    )
    return (
        "<p:sp>"
        f'<p:nvSpPr><p:cNvPr id="{shape_id}" name="{escape(nombre)}"/>'
        "<p:cNvSpPr txBox=\"1\"/><p:nvPr/></p:nvSpPr>"
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
        f"<p:txBody><a:bodyPr/><a:lstStyle/>{parrafos}</p:txBody>"
        "</p:sp>"
    )


def pptx_minimo(titulo: str, lineas: list[str] | None = None) -> bytes:
    """Genera un ``.pptx`` válido de una diapositiva con título y viñetas."""
    lineas = lineas or []
    cuerpo = "".join(
        f'<a:p><a:r><a:rPr lang="es-ES"/><a:t>{escape(linea)}</a:t></a:r></a:p>'
        for linea in (lineas or [""])
    )
    presentacion = XML_DECL + (
        f'<p:presentation xmlns:a="{_NS_A}" xmlns:r="{_NS_R}" xmlns:p="{_NS_P}">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
        '<p:sldSz cx="12192000" cy="6858000"/>'
        '<p:notesSz cx="6858000" cy="9144000"/>'
        "</p:presentation>"
    ).encode()
    rels_presentacion = _relaciones(
        [
            ("rId1", f"{NS_OFFICE_REL}/slideMaster", "slideMasters/slideMaster1.xml"),
            ("rId2", f"{NS_OFFICE_REL}/slide", "slides/slide1.xml"),
        ]
    )
    patron = XML_DECL + (
        f'<p:sldMaster xmlns:a="{_NS_A}" xmlns:r="{_NS_R}" xmlns:p="{_NS_P}">'
        f"<p:cSld>{_ARBOL_VACIO}</p:cSld>"
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" '
        'accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" '
        'accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        "</p:sldMaster>"
    ).encode()
    rels_patron = _relaciones(
        [
            ("rId1", f"{NS_OFFICE_REL}/slideLayout", "../slideLayouts/slideLayout1.xml"),
            ("rId2", f"{NS_OFFICE_REL}/theme", "../theme/theme1.xml"),
        ]
    )
    diseno = XML_DECL + (
        f'<p:sldLayout xmlns:a="{_NS_A}" xmlns:r="{_NS_R}" xmlns:p="{_NS_P}" '
        'type="blank" preserve="1">'
        f'<p:cSld name="En blanco">{_ARBOL_VACIO}</p:cSld>'
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>"
        "</p:sldLayout>"
    ).encode()
    rels_diseno = _relaciones(
        [("rId1", f"{NS_OFFICE_REL}/slideMaster", "../slideMasters/slideMaster1.xml")]
    )
    diapositiva = XML_DECL + (
        f'<p:sld xmlns:a="{_NS_A}" xmlns:r="{_NS_R}" xmlns:p="{_NS_P}">'
        "<p:cSld><p:spTree>"
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        + _caja_texto(2, "Title", titulo, 685800, 762000, 10668000, 1219200)
        + (
            "<p:sp>"
            '<p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            '<p:spPr><a:xfrm><a:off x="685800" y="2286000"/>'
            '<a:ext cx="10668000" cy="3810000"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
            f"<p:txBody><a:bodyPr/><a:lstStyle/>{cuerpo}</p:txBody>"
            "</p:sp>"
            if lineas
            else ""
        )
        + "</p:spTree></p:cSld>"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>"
        "</p:sld>"
    ).encode("utf-8")
    rels_diapositiva = _relaciones(
        [("rId1", f"{NS_OFFICE_REL}/slideLayout", "../slideLayouts/slideLayout1.xml")]
    )
    tema = XML_DECL + (
        f'<a:theme xmlns:a="{_NS_A}" name="Oficina">'
        '<a:themeElements>'
        '<a:clrScheme name="Oficina">'
        '<a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
        '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>'
        '<a:dk2><a:srgbClr val="1F497D"/></a:dk2>'
        '<a:lt2><a:srgbClr val="EEECE1"/></a:lt2>'
        '<a:accent1><a:srgbClr val="4F81BD"/></a:accent1>'
        '<a:accent2><a:srgbClr val="C0504D"/></a:accent2>'
        '<a:accent3><a:srgbClr val="9BBB59"/></a:accent3>'
        '<a:accent4><a:srgbClr val="8064A2"/></a:accent4>'
        '<a:accent5><a:srgbClr val="4BACC6"/></a:accent5>'
        '<a:accent6><a:srgbClr val="F79646"/></a:accent6>'
        '<a:hlink><a:srgbClr val="0000FF"/></a:hlink>'
        '<a:folHlink><a:srgbClr val="800080"/></a:folHlink>'
        "</a:clrScheme>"
        "<a:fontScheme name=\"Oficina\">"
        '<a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
        '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>'
        "</a:fontScheme>"
        "<a:fmtScheme name=\"Oficina\">"
        "<a:fillStyleLst><a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill>"
        "<a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill>"
        "<a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill></a:fillStyleLst>"
        "<a:lnStyleLst><a:ln w=\"9525\"><a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill></a:ln>"
        "<a:ln w=\"25400\"><a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill></a:ln>"
        "<a:ln w=\"38100\"><a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill></a:ln></a:lnStyleLst>"
        "<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle>"
        "<a:effectStyle><a:effectLst/></a:effectStyle>"
        "<a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>"
        "<a:bgFillStyleLst><a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill>"
        "<a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill>"
        "<a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill></a:bgFillStyleLst>"
        "</a:fmtScheme>"
        "</a:themeElements>"
        "</a:theme>"
    ).encode()
    contenido = _contenidos(
        [("rels", "application/vnd.openxmlformats-package.relationships+xml"),
         ("xml", "application/xml")],
        [
            ("/ppt/presentation.xml", "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"),
            ("/ppt/slides/slide1.xml", "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"),
            ("/ppt/slideLayouts/slideLayout1.xml", "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"),
            ("/ppt/slideMasters/slideMaster1.xml", "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"),
            ("/ppt/theme/theme1.xml", "application/vnd.openxmlformats-officedocument.theme+xml"),
        ],
    )
    rels = _relaciones(
        [("rId1", f"{NS_OFFICE_REL}/officeDocument", "ppt/presentation.xml")]
    )
    return _empaquetar(
        [
            ("[Content_Types].xml", contenido),
            ("_rels/.rels", rels),
            ("ppt/presentation.xml", presentacion),
            ("ppt/_rels/presentation.xml.rels", rels_presentacion),
            ("ppt/slideMasters/slideMaster1.xml", patron),
            ("ppt/slideMasters/_rels/slideMaster1.xml.rels", rels_patron),
            ("ppt/slideLayouts/slideLayout1.xml", diseno),
            ("ppt/slideLayouts/_rels/slideLayout1.xml.rels", rels_diseno),
            ("ppt/slides/slide1.xml", diapositiva),
            ("ppt/slides/_rels/slide1.xml.rels", rels_diapositiva),
            ("ppt/theme/theme1.xml", tema),
        ]
    )


# ----------------------------------------------------------------------
# PDF
# ----------------------------------------------------------------------
def _pdf_escape(texto: str) -> str:
    return (
        texto.replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
        .replace("\n", " ")
    )


def pdf_minimo(lineas: list[str] | None = None) -> bytes:
    """Genera un PDF 1.4 válido de una página con texto Helvetica."""
    lineas = lineas or ["Documento de ejemplo"]
    y = 780
    operadores: list[str] = ["BT", "/F1 12 Tf"]
    for linea in lineas[:40]:
        operadores.append(f"1 0 0 1 72 {y} Tm ({_pdf_escape(str(linea))}) Tj")
        y -= 18
    operadores.append("ET")
    flujo = "\n".join(operadores).encode("latin-1", "replace")

    objetos: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        b"<< /Length " + str(len(flujo)).encode() + b" >>\nstream\n" + flujo + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    salida = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for numero, cuerpo in enumerate(objetos, start=1):
        offsets.append(len(salida))
        salida += f"{numero} 0 obj\n".encode() + cuerpo + b"\nendobj\n"
    inicio_xref = len(salida)
    salida += f"xref\n0 {len(objetos) + 1}\n".encode()
    salida += b"0000000000 65535 f \n"
    for offset in offsets:
        salida += f"{offset:010d} 00000 n \n".encode()
    salida += (
        f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\n"
        f"startxref\n{inicio_xref}\n%%EOF\n"
    ).encode()
    return bytes(salida)


# ----------------------------------------------------------------------
# Validación de contenido
# ----------------------------------------------------------------------
#: Extensiones que deben ser contenedores ZIP con partes OOXML/ODF concretas.
EXT_ZIP_OFFICE = {
    ".docx": ("word/document.xml",),
    ".docm": ("word/document.xml",),
    ".dotx": ("word/document.xml",),
    ".xlsx": ("xl/workbook.xml",),
    ".xlsm": ("xl/workbook.xml",),
    ".xltx": ("xl/workbook.xml",),
    ".pptx": ("ppt/presentation.xml",),
    ".pptm": ("ppt/presentation.xml",),
    ".potx": ("ppt/presentation.xml",),
    ".odt": ("content.xml", "mimetype"),
    ".ods": ("content.xml", "mimetype"),
    ".odp": ("content.xml", "mimetype"),
}

#: Extensiones de texto plano que ONLYOFFICE abre convirtiendo.
EXT_TEXTO = {".txt", ".csv", ".tsv", ".md"}


def validar_contenido(ruta, extension: str) -> tuple[bool, str]:
    """Valida un archivo en disco sin cargarlo entero en memoria.

    Lee solo la cabecera (firma/contenido textual) y, para formatos ZIP, abre
    el contenedor para comprobar sus partes. Devuelve ``(ok, motivo)``.
    """
    from pathlib import Path

    ruta = Path(ruta)
    extension = (extension or ruta.suffix).lower()
    try:
        with ruta.open("rb") as fh:
            cabecera = fh.read(4096)
            fh.seek(0, 2)
            total = fh.tell()
            fh.seek(max(0, total - 2048))
            cola = fh.read(2048)
    except OSError as exc:
        return False, f"No se pudo leer el archivo: {exc}"

    if total == 0:
        return False, "El archivo está vacío (0 bytes)."

    inicio = cabecera.lstrip()
    minusculas = inicio[:256].lower()
    if minusculas.startswith((b"<html", b"<!doctype html", b"<head")):
        return False, "El contenido es una página HTML de error, no un documento."
    if inicio[:1] == b"{" and extension != ".json":
        try:
            import json

            json.loads(cabecera.decode("utf-8", "strict"))
        except Exception:  # noqa: BLE001 - no era JSON válido
            pass
        else:
            return False, "El contenido es un JSON de error, no un documento."

    if extension in EXT_ZIP_OFFICE:
        if not cabecera.startswith(ZIP_MAGICA):
            return False, (
                f"El archivo tiene extensión {extension} pero no es un contenedor "
                f"ZIP/OOXML (firma: {cabecera[:8]!r})."
            )
        try:
            with zipfile.ZipFile(ruta) as zf:
                nombres = set(zf.namelist())
        except zipfile.BadZipFile:
            return False, f"El archivo {extension} está corrupto (ZIP inválido)."
        except OSError as exc:
            return False, f"No se pudo abrir el contenedor {extension}: {exc}"
        for requerido in EXT_ZIP_OFFICE[extension]:
            if requerido not in nombres:
                return False, f"Al contenedor {extension} le falta la parte «{requerido}»."
        return True, ""

    if extension == ".pdf":
        if not cabecera.startswith(PDF_MAGICA):
            return False, "El archivo .pdf no empieza por la firma %PDF-."
        if b"%%EOF" not in cola:
            return False, "El PDF está truncado (falta %%EOF)."
        return True, ""

    if extension == ".rtf":
        if not inicio.startswith(b"{\\rtf"):
            return False, "El archivo .rtf no empieza por {\\rtf."
        return True, ""

    if extension in (".doc", ".xls", ".ppt"):
        if not cabecera.startswith(b"\xd0\xcf\x11\xe0"):
            return False, (
                f"El archivo {extension} antiguo no tiene la firma OLE2; "
                "puede estar corrupto o ser otro formato."
            )
        return True, ""

    if extension in EXT_TEXTO:
        if b"\x00" in cabecera:
            return False, "El archivo de texto contiene bytes binarios (no es texto plano)."
        try:
            cabecera.decode("utf-8")
        except UnicodeDecodeError:
            try:
                cabecera.decode("latin-1")
            except UnicodeDecodeError:  # pragma: no cover - latin-1 no falla
                return False, "El archivo de texto no se puede decodificar."
        return True, ""

    return True, ""


def parece_documento_valido(datos: bytes, extension: str) -> tuple[bool, str]:
    """Comprueba que ``datos`` corresponde a un documento real de ``extension``.

    Devuelve ``(ok, motivo)``. Detecta específicamente páginas HTML/JSON de
    error (típicas de sincronizaciones fallidas) disfrazadas de documento.
    """
    extension = extension.lower()
    if not datos:
        return False, "El archivo está vacío (0 bytes)."

    inicio = datos[:512].lstrip()
    minusculas = inicio[:256].lower()
    if minusculas.startswith((b"<html", b"<!doctype html", b"<head")):
        return False, "El contenido es una página HTML de error, no un documento."
    if inicio[:1] == b"{" and extension not in (".json",):
        try:
            import json

            json.loads(datos.decode("utf-8", "strict")[:4096])
        except Exception:  # noqa: BLE001 - no era JSON
            pass
        else:
            return False, "El contenido es un JSON de error, no un documento."

    if extension in EXT_ZIP_OFFICE:
        if not datos.startswith(ZIP_MAGICA):
            return False, (
                f"El archivo tiene extensión {extension} pero no es un contenedor ZIP/OOXML "
                f"(firma: {datos[:8]!r})."
            )
        try:
            with zipfile.ZipFile(io.BytesIO(datos)) as zf:
                nombres = set(zf.namelist())
        except zipfile.BadZipFile:
            return False, f"El archivo {extension} está corrupto (ZIP inválido)."
        for requerido in EXT_ZIP_OFFICE[extension]:
            if requerido not in nombres:
                return False, f"Al contenedor {extension} le falta la parte «{requerido}»."
        return True, ""

    if extension == ".pdf":
        if not datos.startswith(PDF_MAGICA):
            return False, "El archivo .pdf no empieza por la firma %PDF-."
        if b"%%EOF" not in datos[-2048:]:
            return False, "El PDF está truncado (falta %%EOF)."
        return True, ""

    if extension == ".rtf":
        if not inicio.startswith(b"{\\rtf"):
            return False, "El archivo .rtf no empieza por {\\rtf."
        return True, ""

    if extension in (".doc", ".xls", ".ppt"):
        if not datos.startswith(b"\xd0\xcf\x11\xe0"):
            return False, (
                f"El archivo {extension} antiguo no tiene la firma OLE2; "
                "puede estar corrupto o ser otro formato."
            )
        return True, ""

    if extension in EXT_TEXTO:
        if b"\x00" in datos[:4096]:
            return False, "El archivo de texto contiene bytes binarios (no es texto plano)."
        try:
            datos[:4096].decode("utf-8")
        except UnicodeDecodeError:
            try:
                datos[:4096].decode("latin-1")
            except UnicodeDecodeError:  # pragma: no cover - latin-1 no falla
                return False, "El archivo de texto no se puede decodificar."
        return True, ""

    return True, ""


__all__ = [
    "EXT_TEXTO",
    "EXT_ZIP_OFFICE",
    "PDF_MAGICA",
    "ZIP_MAGICA",
    "docx_minimo",
    "parece_documento_valido",
    "pdf_minimo",
    "pptx_minimo",
    "validar_contenido",
    "xlsx_minimo",
]
