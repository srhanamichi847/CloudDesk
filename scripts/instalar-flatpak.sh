#!/usr/bin/env bash
# =====================================================================
# Gonduo — Instalador Flatpak (Linux)
# Gonduo — Flatpak installer (Linux)
#
# Español
#   Compila e instala Gonduo como Flatpak de usuario con flatpak-builder
#   (no es un instalador binario de un clic desde Flathub):
#     1. Comprueba flatpak / flatpak-builder.
#     2. Instala el runtime y el SDK de Freedesktop 25.08 si faltan.
#     3. Genera `flatpak/python3-requirements.json` (solo si no existe) con
#        flatpak-pip-generator, usando un venv temporal (no toca el Python
#        del sistema).
#     4. Compila e instala la app con flatpak-builder.
#   Uso:
#     ./scripts/instalar-flatpak.sh              # instala/actualiza
#     ./scripts/instalar-flatpak.sh --requisitos # regenera el JSON de deps
#     ./scripts/instalar-flatpak.sh --limpiar    # borra build-dir al terminar
#     ./scripts/instalar-flatpak.sh --ayuda
#   Variables opcionales:
#     FLATPAK_INSTALL_FLAGS="--system"   instalar runtime/sdk para todo el sistema
#                                         (por defecto: --user, sin permisos extra)
#
# English
#   Builds and installs Gonduo as a user Flatpak with flatpak-builder
#   (it is not a one-click binary installer from Flathub):
#     1. Checks flatpak / flatpak-builder.
#     2. Installs the Freedesktop 25.08 runtime and SDK if missing.
#     3. Generates `flatpak/python3-requirements.json` (only if missing) with
#        flatpak-pip-generator inside a temporary venv (the system Python
#        is never touched).
#     4. Builds and installs the app with flatpak-builder.
#   Usage:
#     ./scripts/instalar-flatpak.sh              # install/update
#     ./scripts/instalar-flatpak.sh --requisitos # regenerate deps JSON
#     ./scripts/instalar-flatpak.sh --limpiar    # remove build-dir afterwards
#     ./scripts/instalar-flatpak.sh --ayuda
#   Optional variables:
#     FLATPAK_INSTALL_FLAGS="--system"   install runtime/sdk system-wide
#                                         (default: --user, no extra permissions)
# =====================================================================

set -euo pipefail

APP_ID="io.github.cmaz112.Gonduo"
RUNTIME_VERSION="25.08"
SDK_REF="org.freedesktop.Sdk//${RUNTIME_VERSION}"
PLATFORM_REF="org.freedesktop.Platform//${RUNTIME_VERSION}"
#: ES: Paquetes Python que necesita la app (deben coincidir con pyproject.toml).
#: ES: Se usa PySide6-Essentials (QtCore/QtGui/QtWidgets/QtTest) en lugar del
#: ES: metapaquete PySide6 para no arrastrar QtWebEngine/QtPdf (~350 MB de más).
#: EN: Python packages required by the app (must match pyproject.toml).
#: EN: PySide6-Essentials (QtCore/QtGui/QtWidgets/QtTest) is used instead of
#: EN: the PySide6 metapackage to avoid pulling QtWebEngine/QtPdf (~350 MB more).
PIP_PACKAGES=(
  PySide6-Essentials
  watchdog
  requests
  google-api-python-client
  google-auth
  google-auth-oauthlib
)
#: ES: Paquetes cuyo único artefacto publicado son wheels específicos de plataforma.
#: ES: cryptography/cffi necesitan Rust (maturin) si se compilan desde sdist.
#: EN: Packages whose only published artifact is a platform-specific wheel.
#: EN: cryptography/cffi need Rust (maturin) if built from sdist.
PIP_PREFER_WHEELS="PySide6-Essentials,shiboken6,cryptography,cffi,watchdog"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MANIFIESTO="flatpak/${APP_ID}.yml"
REQUISITOS="flatpak/python3-requirements.json"
BUILD_DIR="build-dir"

REGENERAR=0
LIMPIAR=0

# --- salida con color (si es terminal) ---------------------------------
# --- colored output (only when stdout is a terminal) -------------------
if [ -t 1 ]; then
  AZUL=$'\033[1;34m'; VERDE=$'\033[1;32m'; ROJO=$'\033[1;31m'; AMAR=$'\033[1;33m'; FIN=$'\033[0m'
else
  AZUL=""; VERDE=""; ROJO=""; AMAR=""; FIN=""
fi
paso() {
  printf '%s==>%s [ES] %s\n' "$AZUL" "$FIN" "$1"
  printf '%s==>%s [EN] %s\n' "$AZUL" "$FIN" "$2"
}
ok() {
  printf '%s  ✓%s [ES] %s\n' "$VERDE" "$FIN" "$1"
  printf '%s  ✓%s [EN] %s\n' "$VERDE" "$FIN" "$2"
}
aviso() {
  printf '%s  !%s [ES] %s\n' "$AMAR" "$FIN" "$1"
  printf '%s  !%s [EN] %s\n' "$AMAR" "$FIN" "$2"
}
error() {
  printf '%s  ✗%s [ES] %s\n' "$ROJO" "$FIN" "$1" >&2
  printf '%s  ✗%s [EN] %s\n' "$ROJO" "$FIN" "$2" >&2
}

ayuda() {
  cat <<'EOF'
Español
  Uso:
    ./scripts/instalar-flatpak.sh              instala/actualiza
    ./scripts/instalar-flatpak.sh --requisitos regenera el JSON de deps
    ./scripts/instalar-flatpak.sh --limpiar    borra build-dir al terminar
    ./scripts/instalar-flatpak.sh --ayuda      muestra esta ayuda
  Variable opcional:
    FLATPAK_INSTALL_FLAGS="--system" instala runtime/sdk para todo el sistema

English
  Usage:
    ./scripts/instalar-flatpak.sh              install/update
    ./scripts/instalar-flatpak.sh --requisitos regenerate deps JSON
    ./scripts/instalar-flatpak.sh --limpiar    remove build-dir afterwards
    ./scripts/instalar-flatpak.sh --ayuda      show this help
  Optional variable:
    FLATPAK_INSTALL_FLAGS="--system" install runtime/sdk system-wide
EOF
  exit 0
}

for arg in "$@"; do
  case "$arg" in
    --requisitos|--regenerar) REGENERAR=1 ;;
    --limpiar|--clean) LIMPIAR=1 ;;
    -h|--help|--ayuda) ayuda ;;
    *)
      error "Opción desconocida: $arg (usa --ayuda)" "Unknown option: $arg (use --ayuda)"
      exit 2
      ;;
  esac
done

# ======================================================================
# 1. Herramientas / Tools
# ======================================================================
paso "Comprobando herramientas de Flatpak" "Checking Flatpak tools"
for herramienta in flatpak flatpak-builder; do
  if ! command -v "$herramienta" >/dev/null 2>&1; then
    error "Falta '$herramienta'." "Missing '$herramienta'."
    printf '\nInstálalo primero (Debian/Ubuntu/PikaOS):\n\n  sudo apt install flatpak flatpak-builder git\n\n' >&2
    printf 'Install it first (Debian/Ubuntu/PikaOS):\n\n  sudo apt install flatpak flatpak-builder git\n\n' >&2
    exit 1
  fi
  ok "$herramienta: $(command -v "$herramienta")" "$herramienta: $(command -v "$herramienta")"
done

if ! flatpak remotes --columns=name 2>/dev/null | grep -qx flathub; then
  error "No está configurado el remoto 'flathub'." "The 'flathub' remote is not configured."
  printf '\nAñádelo con:\n\n  flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo\n\n' >&2
  printf 'Add it with:\n\n  flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo\n\n' >&2
  exit 1
fi

INSTALL_FLAGS=(--user)
if [ "${FLATPAK_INSTALL_FLAGS:-}" = "--system" ]; then
  INSTALL_FLAGS=(--system)
fi

# ======================================================================
# 2. Runtime + SDK
# ======================================================================
paso "Comprobando runtime y SDK (${RUNTIME_VERSION})" "Checking runtime and SDK (${RUNTIME_VERSION})"
for ref in "$PLATFORM_REF" "$SDK_REF"; do
  if flatpak info "$ref" >/dev/null 2>&1; then
    ok "$ref ya instalado" "$ref already installed"
  else
    aviso "Instalando $ref (puede tardar; ~1,5 GB la primera vez)…" \
          "Installing $ref (may take a while; ~1.5 GB the first time)…"
    flatpak install -y "${INSTALL_FLAGS[@]}" flathub "$ref"
    ok "$ref instalado" "$ref installed"
  fi
done

# ======================================================================
# 3. Dependencias Python / Python dependencies (python3-requirements.json)
# ======================================================================
generar_requisitos() {
  # ES: El paquete de PyPI (flatpak-pip-generator) se ejecuta como módulo: su
  # ES: script de consola no expone main() y devuelve código de error aunque haya
  # ES: generado el JSON. Se instala en un venv temporal para no tocar el sistema.
  # EN: The PyPI package (flatpak-pip-generator) is run as a module: its console
  # EN: script does not expose main() and returns an error code even after
  # EN: generating the JSON. It is installed in a temporary venv (system untouched).
  local venv
  venv="$(mktemp -d -t gonduo-pipgen-XXXXXX)"
  if ! python3 -m venv "$venv/env" >/dev/null 2>&1; then
    error "No se pudo crear un venv de Python (¿falta python3-venv?)." \
          "Could not create a Python venv (missing python3-venv?)."
    printf 'Instálalo (sudo apt install python3-venv) o instala el generador a mano:\n  pip install --user flatpak-pip-generator\n' >&2
    printf 'Install it (sudo apt install python3-venv) or install the generator manually:\n  pip install --user flatpak-pip-generator\n' >&2
    rm -rf "$venv"
    return 1
  fi
  if ! "$venv/env/bin/pip" install --quiet --upgrade pip >/dev/null 2>&1 ||
     ! "$venv/env/bin/pip" install --quiet flatpak-pip-generator >/dev/null 2>&1; then
    error "No se pudo instalar flatpak-pip-generator (¿hay red?)." \
          "Could not install flatpak-pip-generator (network issue?)."
    rm -rf "$venv"
    return 1
  fi

  paso "Generando $REQUISITOS (descarga ruedas de PySide6 y compañía; puede tardar)" \
       "Generating $REQUISITOS (downloads PySide6 and other wheels; may take a while)"
  local codigo=0
  (
    cd "$ROOT/flatpak"
    # ES: Sin esta variable el generador rechaza PySide6 y pide una BaseApp.
    # EN: Without this variable the generator rejects PySide6 and asks for a BaseApp.
    FLATPAK_PIP_GENERATOR_ALLOW_RESTRICTED_MODULES=1 \
      "$venv/env/bin/python" -m flatpak_pip_generator \
        --runtime="$SDK_REF" \
        --prefer-wheels="$PIP_PREFER_WHEELS" \
        --output python3-requirements \
        "${PIP_PACKAGES[@]}"
  ) || codigo=$?
  rm -rf "$venv"
  if [ "$codigo" != "0" ]; then
    error "El generador falló (código $codigo)." "The generator failed (code $codigo)."
    return 1
  fi
  if [ ! -f "$ROOT/$REQUISITOS" ]; then
    error "El generador no creó $REQUISITOS" "The generator did not create $REQUISITOS"
    return 1
  fi
  ok "$REQUISITOS creado" "$REQUISITOS created"
}

if [ "$REGENERAR" = "1" ] || [ ! -f "$ROOT/$REQUISITOS" ]; then
  paso "Dependencias Python del sandbox" "Sandbox Python dependencies"
  if [ -f "$ROOT/$REQUISITOS" ]; then
    aviso "$REQUISITOS existe; se regenera (--requisitos)" \
          "$REQUISITOS exists; regenerating it (--requisitos)"
  fi
  generar_requisitos
else
  ok "$REQUISITOS ya existe (usa --requisitos para regenerarlo)" \
     "$REQUISITOS already exists (use --requisitos to regenerate it)"
fi

# ======================================================================
# 4. Compilar e instalar / Build and install
# ======================================================================
paso "Compilando e instalando $APP_ID (la primera vez descarga y empaqueta PySide6)" \
     "Building and installing $APP_ID (the first time downloads and packages PySide6)"
BUILDER_FLAGS=(--user --install --force-clean)
if ! command -v rofiles-fuse >/dev/null 2>&1; then
  aviso "rofiles-fuse no está instalado; compilo sin staging RO (más lento)." \
        "rofiles-fuse is not installed; building without RO staging (slower)."
  BUILDER_FLAGS+=(--disable-rofiles-fuse)
fi
cd "$ROOT"
flatpak-builder "${BUILDER_FLAGS[@]}" "$BUILD_DIR" "$MANIFIESTO"
ok "Instalado: $APP_ID" "Installed: $APP_ID"

if [ "$LIMPIAR" = "1" ]; then
  rm -rf "$ROOT/$BUILD_DIR"
  ok "borrado $BUILD_DIR" "removed $BUILD_DIR"
else
  aviso "Puedes borrar $BUILD_DIR cuando quieras: rm -rf '$ROOT/$BUILD_DIR'" \
        "You can remove $BUILD_DIR whenever you want: rm -rf '$ROOT/$BUILD_DIR'"
fi

# ======================================================================
# Resumen / Summary
# ======================================================================
printf '\n%s[ES] Instalación completada.%s\n' "$VERDE" "$FIN"
printf '  Abrir la app:    flatpak run %s\n' "$APP_ID"
printf '  Consola (CLI):   flatpak run --command=gonduo %s --help\n' "$APP_ID"
printf '  Desinstalar:     ./scripts/desinstalar-flatpak.sh\n'
printf '  Sin datos:       flatpak uninstall --user --delete-data %s\n' "$APP_ID"
printf '  Aparece como "Gonduo" en el menú de aplicaciones.\n'
printf '  Datos aislados en ~/.var/app/%s/ ; carpeta espejo en ~/Gonduo/.\n' "$APP_ID"
printf '  Para abrir documentos con ONLYOFFICE, instálalo en el host:\n'
printf '    flatpak install flathub org.onlyoffice.desktopeditors\n'
printf '\n%s[EN] Installation completed.%s\n' "$VERDE" "$FIN"
printf '  Open the app:    flatpak run %s\n' "$APP_ID"
printf '  CLI:             flatpak run --command=gonduo %s --help\n' "$APP_ID"
printf '  Uninstall:       ./scripts/desinstalar-flatpak.sh\n'
printf '  Delete data:     flatpak uninstall --user --delete-data %s\n' "$APP_ID"
printf '  It appears as "Gonduo" in the applications menu.\n'
printf '  App data lives in ~/.var/app/%s/ ; mirror folder stays in ~/Gonduo/.\n' "$APP_ID"
printf '  To open documents with ONLYOFFICE, install it on the host:\n'
printf '    flatpak install flathub org.onlyoffice.desktopeditors\n'
