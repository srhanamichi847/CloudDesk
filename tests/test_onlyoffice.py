"""Pruebas del lanzador de ONLYOFFICE y del mapeo de rutas Flatpak/host."""

from __future__ import annotations

from pathlib import Path

from gonduo import onlyoffice, ooxml, rutas
from gonduo.config import Config


def _config(tmp: Path, **kwargs) -> Config:
    return Config(sync_folder=tmp / "sync", config_dir=tmp / "cfg", **kwargs)


def test_comando_configurado_con_y_sin_marcador(tmp: Path) -> None:
    doc = tmp / "acta.docx"
    doc.write_text("x")
    cfg = _config(tmp, onlyoffice_cmd=["mi-editor", "--open", "{archivo}"])
    detectado = onlyoffice.detectar_comando(doc, cfg, ejecutar=lambda *_: None)
    assert detectado == (["mi-editor", "--open", str(doc)], "config")

    cfg2 = _config(tmp, onlyoffice_cmd=["mi-editor"])
    detectado2 = onlyoffice.detectar_comando(doc, cfg2, ejecutar=lambda *_: None)
    assert detectado2 == (["mi-editor", str(doc)], "config")


def test_deteccion_en_host(tmp: Path, monkeypatch) -> None:
    doc = tmp / "acta.docx"
    doc.write_text("x")
    cfg = _config(tmp)
    monkeypatch.setattr(rutas, "es_flatpak", lambda: False)

    # 1) Flatpak de ONLYOFFICE instalado.
    monkeypatch.setattr(onlyoffice, "_comando_disponible", lambda nombre: nombre == "flatpak")
    monkeypatch.setattr(onlyoffice, "_ok", lambda cmd, ejecutar=None: True)
    comando, metodo = onlyoffice.detectar_comando(doc, cfg)
    assert metodo == "flatpak"
    assert comando[:3] == ["flatpak", "run", onlyoffice.ONLYOFFICE_FLATPAK_ID]
    assert comando[-1] == str(doc)

    # 2) Flatpak no instalado, binario nativo presente.
    monkeypatch.setattr(onlyoffice, "_ok", lambda cmd, ejecutar=None: False)
    monkeypatch.setattr(
        onlyoffice,
        "_comando_disponible",
        lambda nombre: nombre in ("flatpak", "onlyoffice-desktopeditors"),
    )
    comando, metodo = onlyoffice.detectar_comando(doc, cfg)
    assert metodo == "binario"
    assert comando == ["onlyoffice-desktopeditors", str(doc)]

    # 3) Solo xdg-open.
    monkeypatch.setattr(onlyoffice, "_comando_disponible", lambda nombre: nombre == "xdg-open")
    comando, metodo = onlyoffice.detectar_comando(doc, cfg)
    assert metodo == "xdg-open"
    assert comando == ["xdg-open", str(doc)]

    # 4) Nada disponible.
    monkeypatch.setattr(onlyoffice, "_comando_disponible", lambda nombre: False)
    assert onlyoffice.detectar_comando(doc, cfg) is None


def test_deteccion_en_flatpak(tmp: Path, monkeypatch) -> None:
    doc = tmp / "acta.docx"
    doc.write_text("x")
    cfg = _config(tmp)
    host = Path("/home/ana")
    monkeypatch.setattr(rutas, "es_flatpak", lambda: True)
    monkeypatch.setattr(rutas, "ruta_host", lambda ruta: host / Path(ruta).name)
    monkeypatch.setattr(onlyoffice, "_ok", lambda cmd, ejecutar=None: True)

    # Con flatpak-spawn y ONLYOFFICE Flatpak instalado en el host.
    monkeypatch.setattr(
        onlyoffice.shutil, "which", lambda nombre: "/usr/bin/flatpak-spawn"
        if nombre == "flatpak-spawn" else None
    )
    comando, metodo = onlyoffice.detectar_comando(doc, cfg)
    assert metodo == "flatpak-spawn"
    assert comando == [
        "/usr/bin/flatpak-spawn",
        "--host",
        "flatpak",
        "run",
        onlyoffice.ONLYOFFICE_FLATPAK_ID,
        "/home/ana/acta.docx",
    ]

    # Sin ONLYOFFICE en el host: se respeta xdg-open del host.
    monkeypatch.setattr(onlyoffice, "_ok", lambda cmd, ejecutar=None: False)
    comando, metodo = onlyoffice.detectar_comando(doc, cfg)
    assert metodo == "host-xdg-open"
    assert comando == ["/usr/bin/flatpak-spawn", "--host", "xdg-open", "/home/ana/acta.docx"]

    # Sin flatpak-spawn: portal OpenURI vía xdg-open del sandbox.
    monkeypatch.setattr(onlyoffice.shutil, "which", lambda nombre: None)
    comando, metodo = onlyoffice.detectar_comando(doc, cfg)
    assert metodo == "portal"
    assert comando == ["xdg-open", str(doc)]


def _docx_valido(ruta: Path, texto: str = "Contenido de prueba") -> Path:
    ruta.write_bytes(ooxml.docx_minimo(texto))
    return ruta


def test_abrir_con_onlyoffice(tmp: Path, monkeypatch) -> None:
    doc = _docx_valido(tmp / "acta.docx")
    cfg = _config(tmp, onlyoffice_cmd=["mi-editor", "{archivo}"])
    lanzados: list[list[str]] = []

    resultado = onlyoffice.abrir_con_onlyoffice(
        doc, cfg, lanzar=lambda cmd: lanzados.append(cmd), ejecutar=lambda *_: None
    )
    assert resultado.ok is True
    assert resultado.metodo == "config"
    assert lanzados == [["mi-editor", str(doc)]]
    assert resultado.diagnostico is not None
    assert resultado.diagnostico.ok is True

    # Archivo inexistente.
    resultado = onlyoffice.abrir_con_onlyoffice(
        tmp / "no-existe.docx", cfg, lanzar=lambda cmd: None, ejecutar=lambda *_: None
    )
    assert resultado.ok is False
    assert "No existe" in (resultado.error or "")
    assert resultado.metodo == "validacion"

    # El lanzador falla.
    def falla(cmd):
        raise OSError("boom")

    resultado = onlyoffice.abrir_con_onlyoffice(
        doc, cfg, lanzar=falla, ejecutar=lambda *_: None
    )
    assert resultado.ok is False
    assert resultado.error == "boom"


def test_abrir_rechaza_archivo_invalido_antes_de_lanzar(tmp: Path) -> None:
    """Un .docx de texto plano ya no llega a lanzarse (causa del error real)."""
    falso = tmp / "acta.docx"
    falso.write_text("esto no es un docx")
    cfg = _config(tmp, onlyoffice_cmd=["mi-editor", "{archivo}"])
    lanzados: list[list[str]] = []
    resultado = onlyoffice.abrir_con_onlyoffice(
        falso, cfg, lanzar=lanzados.append, ejecutar=lambda *_: None
    )
    assert resultado.ok is False
    assert resultado.metodo == "validacion"
    assert lanzados == []
    assert resultado.diagnostico is not None
    assert "ZIP/OOXML" in resultado.diagnostico.motivo
    assert "Ruta:" in (resultado.error or "")
    assert resultado.opciones[-1] == "cancelar"


def test_validar_archivo_casos(tmp: Path) -> None:
    # 1) No existe / carpeta / vacío.
    assert onlyoffice.validar_archivo(tmp / "nada.docx").ok is False
    assert "No existe" in onlyoffice.validar_archivo(tmp / "nada.docx").motivo
    assert onlyoffice.validar_archivo(tmp).ok is False
    vacio = tmp / "vacio.docx"
    vacio.write_bytes(b"")
    d = onlyoffice.validar_archivo(vacio)
    assert d.ok is False and "vacío" in d.motivo

    # 2) Sin extensión (caso «Acta de reunión» no exportada).
    sin_ext = tmp / "Acta de reunión"
    sin_ext.write_bytes(b"datos")
    d = onlyoffice.validar_archivo(sin_ext)
    assert d.ok is False
    assert "no tiene extensión" in d.motivo
    assert d.corregible is True and d.destino_conversion == ".docx"

    # 3) Extensión no soportada.
    otro = tmp / "cosas.xyz"
    otro.write_bytes(b"datos")
    d = onlyoffice.validar_archivo(otro)
    assert d.ok is False and ".xyz" in d.motivo

    # 4) Página HTML de error disfrazada de documento.
    html = tmp / "error.docx"
    html.write_text("<!DOCTYPE html><html><body>404 Not Found</body></html>")
    d = onlyoffice.validar_archivo(html)
    assert d.ok is False and "HTML" in d.motivo

    # 5) JSON de error.
    json_err = tmp / "error.txt"
    json_err.write_text('{"error": "quota exceeded"}')
    d = onlyoffice.validar_archivo(json_err)
    assert d.ok is False and "JSON" in d.motivo
    assert d.corregible is True

    # 6) PDF falso y PDF truncado.
    falso_pdf = tmp / "falso.pdf"
    falso_pdf.write_text("%PDF-1.4 no completo")
    d = onlyoffice.validar_archivo(falso_pdf)
    assert d.ok is False
    assert "%PDF-" in d.motivo or "truncado" in d.motivo

    # 7) Documentos reales generados.
    for nombre, contenido in (
        ("ok.docx", ooxml.docx_minimo("Hola")),
        ("ok.xlsx", ooxml.xlsx_minimo([["A", "B"]])),
        ("ok.pptx", ooxml.pptx_minimo("Título")),
        ("ok.pdf", ooxml.pdf_minimo(["Hola"])),
    ):
        ruta = tmp / nombre
        ruta.write_bytes(contenido)
        d = onlyoffice.validar_archivo(ruta)
        assert d.ok is True, (nombre, d.motivo)
        assert d.tamano > 0
        assert d.tipo == nombre.split(".")[1]

    # 8) Texto plano real.
    txt = tmp / "notas.txt"
    txt.write_text("Hola mundo")
    assert onlyoffice.validar_archivo(txt).ok is True


def test_es_soportado_y_opciones() -> None:
    assert onlyoffice.es_soportado("acta.docx") is True
    assert onlyoffice.es_soportado("manual.pdf") is True
    assert onlyoffice.es_soportado("plan.md") is False  # se abre con el editor del sistema
    assert onlyoffice.es_soportado("logo.png") is False

    diag = onlyoffice.Diagnostico(
        ruta=Path("/tmp/x.txt"),
        ok=False,
        motivo="problema",
        corregible=True,
        destino_conversion=".docx",
    )
    assert onlyoffice.opciones_para(diag) == ["convertir", "cancelar"]
    assert onlyoffice.opciones_para(diag, puede_reintentar=True) == [
        "reintentar",
        "convertir",
        "cancelar",
    ]
    sin_arreglo = onlyoffice.Diagnostico(ruta=Path("/tmp/x.pdf"), ok=False, motivo="x")
    assert onlyoffice.opciones_para(sin_arreglo) == ["cancelar"]


def test_comando_x2t_host_y_flatpak(tmp: Path, monkeypatch) -> None:
    origen = tmp / "falso.docx"
    destino = tmp / "conv.docx"
    monkeypatch.setattr(onlyoffice, "_comando_disponible", lambda nombre: nombre == "flatpak")
    monkeypatch.setattr(onlyoffice, "_ok", lambda cmd, ejecutar=None: True)
    comando = onlyoffice.comando_x2t(origen, destino, en_flatpak=False)
    assert comando == [
        "flatpak",
        "run",
        f"--command={onlyoffice.X2T_FLATPAK_CMD}",
        onlyoffice.ONLYOFFICE_FLATPAK_ID,
        str(origen),
        str(destino),
    ]

    monkeypatch.setattr(
        onlyoffice.shutil,
        "which",
        lambda nombre: "/usr/bin/flatpak-spawn" if nombre == "flatpak-spawn" else None,
    )
    monkeypatch.setattr(rutas, "ruta_host", lambda ruta: Path("/home/ana") / Path(ruta).name)
    comando = onlyoffice.comando_x2t(origen, destino, en_flatpak=True)
    assert comando is not None
    assert comando[:4] == ["/usr/bin/flatpak-spawn", "--host", "flatpak", "run"]
    assert comando[-2:] == ["/home/ana/falso.docx", "/home/ana/conv.docx"]

    monkeypatch.setattr(onlyoffice, "_ok", lambda cmd, ejecutar=None: False)
    assert onlyoffice.comando_x2t(origen, destino, en_flatpak=False) is None


def test_convertir_copia_texto_a_docx(tmp: Path, monkeypatch) -> None:
    """Sin x2t disponible usa el generador OOXML y el resultado es válido."""
    origen = tmp / "notas.txt"
    origen.write_text("Hola mundo\nSegunda línea")
    monkeypatch.setattr(onlyoffice, "_comando_disponible", lambda nombre: False)

    resultado = onlyoffice.convertir_copia(origen, en_flatpak=False)
    assert resultado.ok is True
    assert resultado.metodo == "ooxml"
    assert resultado.ruta is not None
    assert resultado.ruta.name == "notas (convertido).docx"
    assert onlyoffice.validar_archivo(resultado.ruta).ok is True

    # CSV -> XLSX
    csv = tmp / "datos.csv"
    csv.write_text("Nombre,Importe\nAna,10")
    convertir = onlyoffice.convertir_copia(csv, en_flatpak=False)
    assert convertir.ok is True
    assert convertir.ruta is not None
    assert convertir.ruta.suffix == ".xlsx"
    assert onlyoffice.validar_archivo(convertir.ruta).ok is True


def test_convertir_copia_con_x2t(tmp: Path, monkeypatch) -> None:
    origen = tmp / "datos.txt"
    origen.write_text("contenido")
    destino = tmp / "destino.docx"
    llamadas: list[list[str]] = []

    def ejecutar(cmd):
        llamadas.append(cmd)
        destino.write_bytes(ooxml.docx_minimo("convertido por x2t"))
        return 0

    monkeypatch.setattr(onlyoffice, "comando_x2t", lambda *a, **k: ["x2t", "in", "out"])
    resultado = onlyoffice.convertir_copia(
        origen, destino=destino, ejecutar=ejecutar, en_flatpak=False
    )
    assert resultado.ok is True
    assert resultado.metodo == "x2t"
    assert llamadas == [["x2t", "in", "out"]]
    assert onlyoffice.validar_archivo(destino).ok is True


def test_convertir_copia_sin_formato(tmp: Path) -> None:
    origen = tmp / "logo.png"
    origen.write_bytes(b"\x89PNG\r\n\x1a\n")
    resultado = onlyoffice.convertir_copia(origen, en_flatpak=False)
    assert resultado.ok is False
    assert "conversión" in (resultado.error or "")


def test_mapeo_ruta_host() -> None:
    assert rutas.mapear_ruta_host(
        Path("/home/user/.var/app/io.github.x/data"), Path("/home/user"), Path("/home/ana")
    ) == Path("/home/ana/.var/app/io.github.x/data")
    # Las rutas montadas del host conservan su ruta original.
    assert rutas.mapear_ruta_host(
        Path("/home/ana/Gonduo/OneDrive"), Path("/home/user"), Path("/home/ana")
    ) == Path("/home/ana/Gonduo/OneDrive")
