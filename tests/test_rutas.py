"""Pruebas de rutas de Gonduo y de la migración de estado legado."""

from __future__ import annotations

import json
from pathlib import Path

from gonduo import rutas


def test_identidad_gonduo() -> None:
    assert rutas.APP_ID == "io.github.cmaz112.Gonduo"
    assert rutas.APP_DIR == "gonduo"
    assert rutas.APP_NOMBRE == "Gonduo"


def test_dirs_por_defecto_siguen_xdg(tmp: Path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp / "cache"))
    assert rutas.data_dir() == tmp / "data" / "gonduo"
    assert rutas.config_dir() == tmp / "config" / "gonduo"
    assert rutas.cache_dir() == tmp / "cache" / "gonduo"
    assert rutas.perfiles_dir() == tmp / "data" / "gonduo" / "perfiles"
    assert rutas.ajustes_file() == tmp / "config" / "gonduo" / "ajustes.json"


def test_carpeta_espejo_raiz_evita_colision_con_codigo(tmp: Path, monkeypatch) -> None:
    """Si ~/Gonduo es el código fuente, el espejo pasa a ~/GonduoSync."""
    home = tmp / "home"
    home.mkdir()
    monkeypatch.setattr(rutas, "home_del_usuario", lambda: home)

    # Sin código fuente presente: se usa la ruta por defecto.
    assert rutas.carpeta_espejo_raiz() == home / "Gonduo"

    # Con el repositorio en ~/Gonduo: se evita mezclar datos con el código.
    repo = home / "Gonduo"
    repo.mkdir()
    (repo / "Gonduo.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    assert rutas.es_directorio_del_codigo(repo)
    assert rutas.carpeta_espejo_raiz() == home / "GonduoSync"


def test_migrar_estado_legado(tmp: Path, monkeypatch) -> None:
    data = tmp / "data"
    config = tmp / "config"
    cache = tmp / "cache"
    home = tmp / "home"
    home.mkdir()
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    monkeypatch.setattr(rutas, "home_del_usuario", lambda: home)

    # Estado de versiones anteriores («cloud-workspace» y «gdrive-sync»).
    legado_data = data / "cloud-workspace"
    perfil_dir = legado_data / "perfiles" / "onedrive-ana"
    perfil_dir.mkdir(parents=True)
    (perfil_dir / "estado.db").write_text("db", encoding="utf-8")

    espejo_viejo = home / "CloudWorkspace" / "OneDrive" / "onedrive-ana"
    espejo_viejo.mkdir(parents=True)
    (espejo_viejo / "nota.txt").write_text("hola", encoding="utf-8")
    (legado_data / "perfiles" / "perfiles.json").write_text(
        json.dumps(
            {
                "version": 1,
                "perfiles": [
                    {
                        "id": "onedrive-ana",
                        "proveedor": "onedrive",
                        "etiqueta": "Ana",
                        "cuenta": "ana@example.com",
                        "sync_folder": str(espejo_viejo),
                        "creado": 1.0,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    legado_cfg = config / "gdrive-sync"
    legado_cfg.mkdir(parents=True)
    (legado_cfg / "ajustes.json").write_text("{}", encoding="utf-8")
    legado_cache = cache / "cloud-workspace"
    legado_cache.mkdir(parents=True)
    (legado_cache / "sync.log").write_text("log", encoding="utf-8")

    movidos = rutas.migrar_estado_legado()
    assert len(movidos) == 3

    assert (data / "gonduo" / "perfiles" / "onedrive-ana" / "estado.db").exists()
    assert (config / "gonduo" / "ajustes.json").exists()
    assert (cache / "gonduo" / "sync.log").exists()
    assert not legado_data.exists()
    assert not legado_cfg.exists()

    # El espejo y la ruta del perfil se ajustan a ~/Gonduo.
    assert (home / "Gonduo" / "OneDrive" / "onedrive-ana" / "nota.txt").exists()
    assert not (home / "CloudWorkspace").exists()
    registro = json.loads(
        (data / "gonduo" / "perfiles" / "perfiles.json").read_text(encoding="utf-8")
    )
    assert registro["perfiles"][0]["sync_folder"] == str(
        home / "Gonduo" / "OneDrive" / "onedrive-ana"
    )

    # Idempotente: una segunda llamada no hace nada.
    assert rutas.migrar_estado_legado() == []


def test_migracion_no_pisa_datos_nuevos(tmp: Path, monkeypatch) -> None:
    data = tmp / "data"
    home = tmp / "home"
    home.mkdir()
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp / "cache"))
    monkeypatch.setattr(rutas, "home_del_usuario", lambda: home)

    nuevo = data / "gonduo"
    nuevo.mkdir(parents=True)
    (nuevo / "marca").write_text("nuevo", encoding="utf-8")
    legado = data / "cloud-workspace"
    legado.mkdir(parents=True)
    (legado / "viejo").write_text("viejo", encoding="utf-8")

    rutas.migrar_estado_legado()
    assert (nuevo / "marca").read_text(encoding="utf-8") == "nuevo"
    assert not (nuevo / "viejo").exists()
    assert legado.exists()


def test_home_del_host_usa_flatpak_spawn(tmp: Path, monkeypatch) -> None:
    """Dentro de Flatpak, el home del host se pregunta una vez a flatpak-spawn."""
    from subprocess import CompletedProcess

    monkeypatch.setattr(rutas, "es_flatpak", lambda: True)
    monkeypatch.setattr(rutas, "_HOME_HOST", None)
    monkeypatch.setattr(rutas, "_home_host_consultado", False)
    llamadas: list[list[str]] = []

    def falso_run(cmd, **kwargs):
        llamadas.append(list(cmd))
        return CompletedProcess(cmd, 0, stdout="/home/ana\n", stderr="")

    monkeypatch.setattr(rutas.shutil, "which", lambda nombre: "/usr/bin/flatpak-spawn")
    monkeypatch.setattr(rutas.subprocess, "run", falso_run)

    host = rutas.home_del_host()
    assert host == Path("/home/ana")
    # Solo se consulta una vez (resultado cacheado).
    assert rutas.home_del_host() == Path("/home/ana")
    assert len(llamadas) == 1
    assert llamadas[0][1:] == ["--host", "printenv", "HOME"]


def test_ruta_host_remapa_el_home_del_sandbox(tmp: Path, monkeypatch) -> None:
    """`/home/user/Gonduo/...` → `/home/ana/Gonduo/...` para el host."""
    monkeypatch.setattr(rutas, "es_flatpak", lambda: True)
    monkeypatch.setattr(rutas, "_HOME_HOST", Path("/home/ana"))
    monkeypatch.setattr(rutas, "_home_host_consultado", True)
    monkeypatch.setenv("HOME", "/home/user")

    sandbox = Path("/home/user/Gonduo/OneDrive/ana/acta.docx")
    assert rutas.ruta_host(sandbox) == Path("/home/ana/Gonduo/OneDrive/ana/acta.docx")

    # Una ruta fuera del home del sandbox se deja tal cual.
    assert rutas.ruta_host("/tmp/x.docx") == Path("/tmp/x.docx")

    # Fuera de Flatpak no se remapea nada.
    monkeypatch.setattr(rutas, "es_flatpak", lambda: False)
    monkeypatch.setenv("HOME", str(tmp))
    assert rutas.ruta_host(tmp / "a.docx") == tmp / "a.docx"


def test_ruta_host_sin_flatpak_spawn_no_traduce(tmp: Path, monkeypatch) -> None:
    """Si no hay permiso para flatpak-spawn, devuelve la ruta del sandbox."""
    monkeypatch.setattr(rutas, "es_flatpak", lambda: True)
    monkeypatch.setattr(rutas, "_HOME_HOST", None)
    monkeypatch.setattr(rutas, "_home_host_consultado", False)
    monkeypatch.setattr(rutas.shutil, "which", lambda nombre: None)
    monkeypatch.setattr(rutas, "home_del_usuario", lambda: Path("/home/user"))
    monkeypatch.setenv("HOME", "/home/user")

    assert rutas.home_del_host() == Path("/home/user")
    assert rutas.ruta_host("/home/user/Gonduo/x") == Path("/home/user/Gonduo/x")
