#!/usr/bin/env bash
# Instalación de Gonduo como Flatpak (Linux).
#
# Hace los 4 pasos de una vez:
#   1. Comprueba flatpak / flatpak-builder.
#   2. Instala el runtime y el SDK de Freedesktop 25.08 si faltan.
#   3. Genera `flatpak/python3-requirements.json` (solo si no existe) con
#      flatpak-pip-generator, usando un venv temporal (no toca el Python del
#      sistema).
#   4. Compila e instala la app con flatpak-builder.
#
# Uso:
#   ./scripts/instalar-flatpak.sh              # instala/actualiza
#   ./scripts/instalar-flatpak.sh --requisitos # regenera el JSON de deps
#   ./scripts/instalar-flatpak.sh --limpiar    # borra build-dir al terminar
#   ./scripts/instalar-flatpak.sh --ayuda
#
# Variables opcionales:
#   FLATPAK_INSTALL_FLAGS="--system"   instalar runtime/sdk para todo el sistema
#                                       (por defecto: --user, sin permisos extra)

set -euo pipefail

APP_ID="io.github.cmaz112.Gonduo"
RUNTIME_VERSION="25.08"
SDK_REF="org.freedesktop.Sdk//${RUNTIME_VERSION}"
PLATFORM_REF="org.freedesktop.Platform//${RUNTIME_VERSION}"
#: Paquetes Python que necesita la app (deben coincidir con pyproject.toml).
#: Se usa PySide6-Essentials (QtCore/QtGui/QtWidgets/QtTest) en lugar del
#: metapaquete PySide6 para no arrastrar QtWebEngine/QtPdf (~350 MB de más).
PIP_PACKAGES=(
  PySide6-Essentials
  watchdog
  requests
  google-api-python-client
  google-auth
  google-auth-oauthlib
)
#: Paquetes cuyo único artefacto publicado son wheels específicos de plataforma.
#: cryptography/cffi necesitan Rust (maturin) si se compilan desde sdist.
PIP_PREFER_WHEELS="PySide6-Essentials,shiboken6,cryptography,cffi,watchdog"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MANIFIESTO="flatpak/${APP_ID}.yml"
REQUISITOS="flatpak/python3-requirements.json"
BUILD_DIR="build-dir"

REGENERAR=0
LIMPIAR=0

# --- salida con color (si es terminal) ---------------------------------
if [ -t 1 ]; then
  AZUL=$'\033[1;34m'; VERDE=$'\033[1;32m'; ROJO=$'\033[1;31m'; AMAR=$'\033[1;33m'; FIN=$'\033[0m'
else
  AZUL=""; VERDE=""; ROJO=""; AMAR=""; FIN=""
fi
paso() { printf '%s==>%s %s\n' "$AZUL" "$FIN" "$*"; }
ok() { printf '%s  ✓%s %s\n' "$VERDE" "$FIN" "$*"; }
aviso() { printf '%s  !%s %s\n' "$AMAR" "$FIN" "$*"; }
error() { printf '%s  ✗%s %s\n' "$ROJO" "$FIN" "$*" >&2; }

ayuda() {
  sed -n '2,24p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
  exit 0
}

for arg in "$@"; do
  case "$arg" in
    --requisitos|--regenerar) REGENERAR=1 ;;
    --limpiar|--clean) LIMPIAR=1 ;;
    -h|--help|--ayuda) ayuda ;;
    *)
      error "Opción desconocida: $arg"
      printf 'Usa --ayuda para ver las opciones.\n' >&2
      exit 2
      ;;
  esac
done

# ======================================================================
# 1. Herramientas
# ======================================================================
paso "Comprobando herramientas de Flatpak"
for herramienta in flatpak flatpak-builder; do
  if ! command -v "$herramienta" >/dev/null 2>&1; then
    error "Falta '$herramienta'."
    printf '\nInstálalo primero (Debian/Ubuntu):\n\n  sudo apt install flatpak flatpak-builder\n\n' >&2
    exit 1
  fi
  ok "$herramienta: $(command -v "$herramienta")"
done

if ! flatpak remotes --columns=name 2>/dev/null | grep -qx flathub; then
  error "No está configurado el remoto 'flathub'."
  printf '\nAñádelo con:\n\n  flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo\n\n' >&2
  exit 1
fi

INSTALL_FLAGS=(--user)
if [ "${FLATPAK_INSTALL_FLAGS:-}" = "--system" ]; then
  INSTALL_FLAGS=(--system)
fi

# ======================================================================
# 2. Runtime + SDK
# ======================================================================
paso "Comprobando runtime y SDK (${RUNTIME_VERSION})"
for ref in "$PLATFORM_REF" "$SDK_REF"; do
  if flatpak info "$ref" >/dev/null 2>&1; then
    ok "$ref ya instalado"
  else
    aviso "Instalando $ref (puede tardar; ~1,5 GB la primera vez)…"
    flatpak install -y "${INSTALL_FLAGS[@]}" flathub "$ref"
    ok "$ref instalado"
  fi
done

# ======================================================================
# 3. Dependencias Python (python3-requirements.json)
# ======================================================================
generar_requisitos() {
  # El paquete de PyPI (flatpak-pip-generator) se ejecuta como módulo: su
  # script de consola no expone main() y devuelve código de error aunque haya
  # generado el JSON. Se instala en un venv temporal para no tocar el sistema.
  local venv
  venv="$(mktemp -d -t gonduo-pipgen-XXXXXX)"
  if ! python3 -m venv "$venv/env" >/dev/null 2>&1; then
    error "No se pudo crear un venv de Python (¿falta python3-venv?)."
    printf 'Instálalo (sudo apt install python3-venv) o instala el generador a mano:\n  pip install --user flatpak-pip-generator\n' >&2
    rm -rf "$venv"
    return 1
  fi
  if ! "$venv/env/bin/pip" install --quiet --upgrade pip >/dev/null 2>&1 ||
     ! "$venv/env/bin/pip" install --quiet flatpak-pip-generator >/dev/null 2>&1; then
    error "No se pudo instalar flatpak-pip-generator (¿hay red?)."
    rm -rf "$venv"
    return 1
  fi

  paso "Generando $REQUISITOS (descarga ruedas de PySide6 y compañía; puede tardar)"
  local codigo=0
  (
    cd "$ROOT/flatpak"
    # Sin esta variable el generador rechaza PySide6 y pide una BaseApp.
    FLATPAK_PIP_GENERATOR_ALLOW_RESTRICTED_MODULES=1 \
      "$venv/env/bin/python" -m flatpak_pip_generator \
        --runtime="$SDK_REF" \
        --prefer-wheels="$PIP_PREFER_WHEELS" \
        --output python3-requirements \
        "${PIP_PACKAGES[@]}"
  ) || codigo=$?
  rm -rf "$venv"
  if [ "$codigo" != "0" ]; then
    error "El generador falló (código $codigo)."
    return 1
  fi
  if [ ! -f "$ROOT/$REQUISITOS" ]; then
    error "El generador no creó $REQUISITOS"
    return 1
  fi
  ok "$REQUISITOS creado"
}

if [ "$REGENERAR" = "1" ] || [ ! -f "$ROOT/$REQUISITOS" ]; then
  paso "Dependencias Python del sandbox"
  if [ -f "$ROOT/$REQUISITOS" ]; then
    aviso "$REQUISITOS existe; se regenera (--requisitos)"
  fi
  generar_requisitos
else
  ok "$REQUISITOS ya existe (usa --requisitos para regenerarlo)"
fi

# ======================================================================
# 4. Compilar e instalar
# ======================================================================
paso "Compilando e instalando $APP_ID (la primera vez descarga y empaqueta PySide6)"
BUILDER_FLAGS=(--user --install --force-clean)
if ! command -v rofiles-fuse >/dev/null 2>&1; then
  aviso "rofiles-fuse no está instalado; compilo sin staging RO (más lento)."
  BUILDER_FLAGS+=(--disable-rofiles-fuse)
fi
cd "$ROOT"
flatpak-builder "${BUILDER_FLAGS[@]}" "$BUILD_DIR" "$MANIFIESTO"
ok "Instalado: $APP_ID"

if [ "$LIMPIAR" = "1" ]; then
  rm -rf "$ROOT/$BUILD_DIR"
  ok "borrado $BUILD_DIR"
else
  aviso "Puedes borrar $BUILD_DIR cuando quieras: rm -rf '$ROOT/$BUILD_DIR'"
fi

# ======================================================================
# Resumen
# ======================================================================
printf '\n%sInstalación completada.%s\n' "$VERDE" "$FIN"
printf '  Abrir la app:   flatpak run %s\n' "$APP_ID"
printf '  Consola (CLI):  flatpak run --command=gonduo %s --help\n' "$APP_ID"
printf '  Desinstalar:    flatpak uninstall %s\n' "$APP_ID"
printf '\nAparece como "Gonduo" en el menú de aplicaciones.\n'
printf 'Datos aislados en ~/.var/app/%s/ ; la carpeta espejo sigue en ~/Gonduo/.\n' "$APP_ID"
printf 'Para abrir documentos con ONLYOFFICE, instálalo en el host:\n'
printf '  flatpak install flathub org.onlyoffice.desktopeditors\n'
