#!/usr/bin/env bash
# =====================================================================
# Gonduo — Desinstalador Flatpak
# Gonduo — Flatpak uninstaller
#
# Español
#   Desinstala Gonduo (io.github.cmaz112.Gonduo) y, bajo confirmación,
#   ofrece limpiar:
#     - los datos de la app en ~/.var/app/io.github.cmaz112.Gonduo/
#     - el remoto/origen local "gonduo-origin" si está registrado
#     - los restos de build/caché de flatpak-builder del repositorio
#       (build-dir, .flatpak-builder y ~/.cache/flatpak-builder)
#   Uso:
#     ./scripts/desinstalar-flatpak.sh
#     ./scripts/desinstalar-flatpak.sh [opciones]
#   Opciones:
#     --purgar-datos      Borra ~/.var/app/io.github.cmaz112.Gonduo/
#     --conservar-datos   Conserva los datos sin preguntar
#     --limpiar-build     Borra build-dir, .flatpak-builder y caché de build
#     --limpiar-runtime   Desinstala runtimes/SDK no usados (flatpak --unused)
#     --retirar-origen    Retira el remoto local "gonduo-origin" si existe
#     --solo-desinstalar  Solo desinstala la app (no ofrece limpiezas)
#     --si                Responde sí a las confirmaciones de acciones pedidas
#     -h, --ayuda         Muestra esta ayuda
#
#   La carpeta espejo ~/Gonduo/ (archivos del usuario) NO se borra nunca.
#   El repositorio clonado y los runtimes compartidos no se borran salvo
#   que se pida explícitamente. Sin opciones, el script pregunta por CADA
#   limpieza (por defecto: no).
#
# English
#   Uninstalls Gonduo (io.github.cmaz112.Gonduo) and, with confirmation,
#   offers to clean:
#     - app data in ~/.var/app/io.github.cmaz112.Gonduo/
#     - the local remote/origin "gonduo-origin" if registered
#     - flatpak-builder build/cache leftovers in the repository
#       (build-dir, .flatpak-builder and ~/.cache/flatpak-builder)
#   Usage:
#     ./scripts/desinstalar-flatpak.sh
#     ./scripts/desinstalar-flatpak.sh [options]
#   Options:
#     --purgar-datos      Remove ~/.var/app/io.github.cmaz112.Gonduo/
#     --conservar-datos   Keep data without asking
#     --limpiar-build     Remove build-dir, .flatpak-builder and build cache
#     --limpiar-runtime   Remove unused runtimes/SDK (flatpak --unused)
#     --retirar-origen    Remove the local "gonduo-origin" remote if present
#     --solo-desinstalar  Only uninstall the app (no cleanup offers)
#     --si                Answer yes to confirmations of requested actions
#     -h, --ayuda         Show this help
#
#   The mirror folder ~/Gonduo/ (user files) is NEVER removed.
#   The cloned repository and shared runtimes are not removed unless
#   explicitly requested. With no options, the script asks about EACH
#   cleanup (default: no).
# =====================================================================

set -euo pipefail

APP_ID="io.github.cmaz112.Gonduo"
ORIGEN="gonduo-origin"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ -z "${HOME:-}" ]; then
  printf '  ✗ [ES] HOME no está definido; no se puede continuar.\n' >&2
  printf '  ✗ [EN] HOME is not set; cannot continue.\n' >&2
  exit 1
fi

DATA_DIR="${HOME}/.var/app/${APP_ID}"

PURGAR_DATOS=0
CONSERVAR_DATOS=0
LIMPIAR_BUILD=0
LIMPIAR_RUNTIME=0
RETIRAR_ORIGEN=0
SOLO_DESINSTALAR=0
RESPUESTA_SI=0
ACCION_EXPLICITA=0
FALLOS=0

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
decir() {
  printf '[ES] %s\n' "$1"
  printf '[EN] %s\n' "$2"
}

ayuda() {
  cat <<'EOF'
Español
  Uso:
    ./scripts/desinstalar-flatpak.sh
    ./scripts/desinstalar-flatpak.sh [opciones]

  Opciones:
    --purgar-datos      Borra ~/.var/app/io.github.cmaz112.Gonduo/
                        (pide confirmación; con --si no pregunta)
    --conservar-datos   Conserva los datos sin preguntar
    --limpiar-build     Borra build-dir, .flatpak-builder y caché de build
                        (pide confirmación; con --si no pregunta)
    --limpiar-runtime   Desinstala runtimes/SDK no usados con
                        flatpak uninstall --unused --user
    --retirar-origen    Retira el remoto local "gonduo-origin" si existe
                        y ninguna otra app lo usa
    --solo-desinstalar  Solo desinstala la app; no ofrece limpiezas
    --si, --yes, -y     Responde sí a las confirmaciones de las acciones
                        pedidas con opciones (no activa limpiezas por sí solo)
    -h, --help, --ayuda Muestra esta ayuda

  Qué se borra y qué queda:
    - flatpak uninstall quita la app instalada (usuario y/o sistema).
    - El script solo borra datos con --purgar-datos (o si respondes sí).
    - "gonduo-origin" solo se retira si existe y no lo usa otra app.
    - build-dir y .flatpak-builder solo se borran con --limpiar-build (o si
      respondes sí).
    - ~/Gonduo/ (carpetas espejo) NO se toca nunca.
    - El repositorio clonado NO se borra desde este script.
    - Los runtimes compartidos solo se tocan con --limpiar-runtime.

English
  Usage:
    ./scripts/desinstalar-flatpak.sh
    ./scripts/desinstalar-flatpak.sh [options]

  Options:
    --purgar-datos      Remove ~/.var/app/io.github.cmaz112.Gonduo/
                        (asks for confirmation; --si skips the prompt)
    --conservar-datos   Keep data without asking
    --limpiar-build     Remove build-dir, .flatpak-builder and build cache
                        (asks for confirmation; --si skips the prompt)
    --limpiar-runtime   Remove unused runtimes/SDK with
                        flatpak uninstall --unused --user
    --retirar-origen    Remove the local "gonduo-origin" remote if present
                        and no other app uses it
    --solo-desinstalar  Only uninstall the app; no cleanup offers
    --si, --yes, -y     Answer yes to confirmations of actions requested
                        through options (does not enable cleanups by itself)
    -h, --help, --ayuda Show this help

  What is removed and what remains:
    - flatpak uninstall removes the installed app (user and/or system).
    - The script only removes data with --purgar-datos (or if you answer yes).
    - "gonduo-origin" is removed only if it exists and no other app uses it.
    - build-dir and .flatpak-builder are removed only with --limpiar-build
      (or if you answer yes).
    - ~/Gonduo/ (mirror folders) is NEVER touched.
    - The cloned repository is NOT removed by this script.
    - Shared runtimes are touched only with --limpiar-runtime.
EOF
  exit 0
}

for arg in "$@"; do
  case "$arg" in
    --purgar-datos|--purge-data) PURGAR_DATOS=1; ACCION_EXPLICITA=1 ;;
    --conservar-datos|--keep-data) CONSERVAR_DATOS=1; ACCION_EXPLICITA=1 ;;
    --limpiar-build|--clean-build) LIMPIAR_BUILD=1; ACCION_EXPLICITA=1 ;;
    --limpiar-runtime|--clean-runtime) LIMPIAR_RUNTIME=1; ACCION_EXPLICITA=1 ;;
    --retirar-origen|--remove-origin) RETIRAR_ORIGEN=1; ACCION_EXPLICITA=1 ;;
    --solo-desinstalar|--only-uninstall) SOLO_DESINSTALAR=1; ACCION_EXPLICITA=1 ;;
    --si|--yes|-y) RESPUESTA_SI=1 ;;
    -h|--help|--ayuda) ayuda ;;
    *)
      error "Opción desconocida: $arg (usa --ayuda)" "Unknown option: $arg (use --help)"
      exit 2
      ;;
  esac
done

if [ "$PURGAR_DATOS" = 1 ] && [ "$CONSERVAR_DATOS" = 1 ]; then
  error "--purgar-datos y --conservar-datos son incompatibles" "--purgar-datos and --conservar-datos are mutually exclusive"
  exit 2
fi

if [ "$SOLO_DESINSTALAR" = 1 ] && [ "$ACCION_EXPLICITA" = 1 ] && {
  [ "$PURGAR_DATOS" = 1 ] || [ "$CONSERVAR_DATOS" = 1 ] || [ "$LIMPIAR_BUILD" = 1 ] ||
  [ "$LIMPIAR_RUNTIME" = 1 ] || [ "$RETIRAR_ORIGEN" = 1 ];
}; then
  error "--solo-desinstalar no se combina con otras limpiezas" "--solo-desinstalar cannot be combined with other cleanups"
  exit 2
fi

confirmar() {
  # $1 = pregunta en español | $2 = question in English
  if [ "$RESPUESTA_SI" = 1 ]; then
    return 0
  fi
  if [ ! -t 0 ]; then
    decir "Sin terminal interactiva: no se borra nada (usa la opción explícita y --si)." \
          "Non-interactive terminal: nothing is deleted (use the explicit option and --si)."
    return 1
  fi
  printf '[ES] %s\n[EN] %s\n[s/N]: ' "$1" "$2"
  local resp=""
  read -r resp || resp=""
  case "$resp" in
    s|S|si|sí|Si|Sí|y|Y|yes|YES) return 0 ;;
    *) return 1 ;;
  esac
}

desinstalar_app() {
  if ! command -v flatpak >/dev/null 2>&1; then
    aviso "flatpak no está instalado; se omite desinstalar la app y solo se limpia disco." \
          "flatpak is not installed; skipping app uninstall and only cleaning filesystem."
    return 0
  fi

  if flatpak ps --columns=application 2>/dev/null | grep -qx "$APP_ID"; then
    aviso "Gonduo está en ejecución; ciérralo desde la bandeja (Salir por completo) o: flatpak kill $APP_ID" \
          "Gonduo is running; quit it from the tray (Quit completely) or run: flatpak kill $APP_ID"
  fi

  local encontrado=0
  local fallo=0

  if flatpak list --user --app --columns=application 2>/dev/null | grep -qx "$APP_ID"; then
    encontrado=1
    if flatpak uninstall -y --user "$APP_ID"; then
      ok "Desinstalado (usuario): $APP_ID" "Uninstalled (user): $APP_ID"
    else
      error "No se pudo desinstalar (usuario): $APP_ID" "Could not uninstall (user): $APP_ID"
      fallo=1
    fi
  fi

  if flatpak list --system --app --columns=application 2>/dev/null | grep -qx "$APP_ID"; then
    encontrado=1
    if flatpak uninstall -y --system "$APP_ID"; then
      ok "Desinstalado (sistema): $APP_ID" "Uninstalled (system): $APP_ID"
    else
      error "No se pudo desinstalar la copia del sistema; prueba: sudo flatpak uninstall --system $APP_ID" \
            "Could not uninstall the system copy; try: sudo flatpak uninstall --system $APP_ID"
      fallo=1
    fi
  fi

  if [ "$encontrado" = 0 ]; then
    ok "La app $APP_ID no estaba instalada." "App $APP_ID was not installed."
  fi
  return "$fallo"
}

borrar_datos() {
  if [ ! -e "$DATA_DIR" ]; then
    ok "No existe el directorio de datos: $DATA_DIR" "Data directory does not exist: $DATA_DIR"
    return 0
  fi
  if [ ! -d "$DATA_DIR" ]; then
    error "No es un directorio (no se borra): $DATA_DIR" "Not a directory (not removed): $DATA_DIR"
    return 1
  fi
  case "$DATA_DIR" in
    "$HOME"/.var/app/"$APP_ID") ;;
    *)
      error "Ruta inesperada; no se borra: $DATA_DIR" "Unexpected path; not removed: $DATA_DIR"
      return 1
      ;;
  esac

  local tam
  tam="$(du -sh -- "$DATA_DIR" 2>/dev/null | awk '{print $1}')"
  if confirmar "¿Borrar los datos de la app en $DATA_DIR (tamaño ${tam:-?})? Es irreversible." \
               "Delete app data in $DATA_DIR (size ${tam:-?})? This is irreversible."; then
    if rm -rf -- "$DATA_DIR"; then
      ok "Datos eliminados: $DATA_DIR" "Data removed: $DATA_DIR"
    else
      error "No se pudo borrar: $DATA_DIR" "Could not remove: $DATA_DIR"
      return 1
    fi
  else
    aviso "Datos conservados: $DATA_DIR" "Data kept: $DATA_DIR"
  fi
  return 0
}

retirar_origen() {
  if ! command -v flatpak >/dev/null 2>&1; then
    aviso "flatpak no está instalado; no se comprueba '$ORIGEN'." \
          "flatpak is not installed; '$ORIGEN' is not checked."
    return 0
  fi

  local en_usuario=0 en_sistema=0
  if flatpak remotes --user --columns=name 2>/dev/null | grep -qx "$ORIGEN"; then
    en_usuario=1
  fi
  if flatpak remotes --system --columns=name 2>/dev/null | grep -qx "$ORIGEN"; then
    en_sistema=1
  fi
  if [ "$en_usuario" = 0 ] && [ "$en_sistema" = 0 ]; then
    ok "No está registrado el remoto local '$ORIGEN'." "Local remote '$ORIGEN' is not registered."
    return 0
  fi

  local otros=""
  otros="$(flatpak list --app --columns=application,origin 2>/dev/null |
    awk -v app="$APP_ID" -v org="$ORIGEN" '$NF == org && $1 != app { print $1 }' | sort -u)"
  if [ -n "$otros" ]; then
    aviso "El origen '$ORIGEN' lo usan otras apps ($otros); no se retira." \
          "Origin '$ORIGEN' is used by other apps ($otros); it is not removed."
    return 0
  fi

  if ! confirmar "¿Retirar el remoto local '$ORIGEN'? (solo afecta a Gonduo)" \
                 "Remove the local '$ORIGEN' remote? (only affects Gonduo)"; then
    aviso "Remoto '$ORIGEN' conservado." "Remote '$ORIGEN' kept."
    return 0
  fi

  local fallo=0
  if [ "$en_usuario" = 1 ]; then
    if flatpak remote-delete --user "$ORIGEN"; then
      ok "Remoto retirado (usuario): $ORIGEN" "Remote removed (user): $ORIGEN"
    else
      error "No se pudo retirar el remoto (usuario): $ORIGEN" "Could not remove remote (user): $ORIGEN"
      fallo=1
    fi
  fi
  if [ "$en_sistema" = 1 ]; then
    if flatpak remote-delete --system "$ORIGEN"; then
      ok "Remoto retirado (sistema): $ORIGEN" "Remote removed (system): $ORIGEN"
    else
      error "No se pudo retirar el remoto del sistema; prueba: sudo flatpak remote-delete --system $ORIGEN" \
            "Could not remove system remote; try: sudo flatpak remote-delete --system $ORIGEN"
      fallo=1
    fi
  fi
  return "$fallo"
}

limpiar_build() {
  local rutas=(
    "$ROOT/build-dir"
    "$ROOT/.flatpak-builder"
    "$ROOT/flatpak/.flatpak-builder"
    "$HOME/.cache/flatpak-builder"
  )
  local existentes=()
  local ruta
  for ruta in "${rutas[@]}"; do
    if [ -e "$ruta" ]; then
      existentes+=("$ruta")
    fi
  done

  if [ "${#existentes[@]}" = 0 ]; then
    ok "No hay restos de build/caché de flatpak-builder." "No flatpak-builder build/cache leftovers found."
    return 0
  fi

  printf '[ES] Se encontraron:\n'
  printf '[EN] Found:\n'
  for ruta in "${existentes[@]}"; do
    printf '  - %s\n' "$ruta"
  done

  if ! confirmar "¿Borrar estos directorios de build/caché de flatpak-builder?" \
                 "Remove these flatpak-builder build/cache directories?"; then
    aviso "Directorios de build/caché conservados." "Build/cache directories kept."
    return 0
  fi

  local fallo=0
  for ruta in "${existentes[@]}"; do
    if rm -rf -- "$ruta"; then
      ok "Borrado (build/caché): $ruta" "Removed (build/cache): $ruta"
    else
      error "No se pudo borrar: $ruta" "Could not remove: $ruta"
      fallo=1
    fi
  done
  return "$fallo"
}

limpiar_runtime() {
  if ! command -v flatpak >/dev/null 2>&1; then
    aviso "flatpak no está instalado; no se revisan runtimes." "flatpak is not installed; runtimes are not checked."
    return 0
  fi
  if ! confirmar "¿Desinstalar runtimes/SDK no usados con 'flatpak uninstall --unused --user'?" \
                 "Remove unused runtimes/SDK with 'flatpak uninstall --unused --user'?"; then
    aviso "Runtimes/SDK no usados conservados." "Unused runtimes/SDK kept."
    return 0
  fi
  if flatpak uninstall --unused -y --user; then
    ok "Runtimes/SDK no usados revisados." "Unused runtimes/SDK checked."
  else
    aviso "No se pudo ejecutar o no había runtimes no usados que retirar." \
          "Could not run or there were no unused runtimes to remove."
  fi
  return 0
}

# ======================================================================
# Desinstalación de la app / App uninstall
# ======================================================================
paso "Desinstalando Gonduo (${APP_ID})" "Uninstalling Gonduo (${APP_ID})"
desinstalar_app || FALLOS=1

# ======================================================================
# Limpiezas opcionales / Optional cleanup
# ======================================================================
if [ "$SOLO_DESINSTALAR" = 1 ]; then
  aviso "Modo --solo-desinstalar: no se toca ningún dato ni directorio de build." \
        "--solo-desinstalar mode: no data or build directory is touched."
elif [ "$ACCION_EXPLICITA" = 1 ]; then
  if [ "$PURGAR_DATOS" = 1 ]; then
    borrar_datos || FALLOS=1
  elif [ "$CONSERVAR_DATOS" = 1 ]; then
    aviso "Datos conservados (--conservar-datos): $DATA_DIR" \
          "Data kept (--conservar-datos): $DATA_DIR"
  fi
  if [ "$LIMPIAR_BUILD" = 1 ]; then
    limpiar_build || FALLOS=1
  fi
  if [ "$LIMPIAR_RUNTIME" = 1 ]; then
    limpiar_runtime || FALLOS=1
  fi
  if [ "$RETIRAR_ORIGEN" = 1 ]; then
    retirar_origen || FALLOS=1
  fi
elif [ "$RESPUESTA_SI" = 0 ]; then
  # ES: Modo interactivo por defecto: se pregunta por cada limpieza (no por defecto).
# EN: Default interactive mode: asks about each cleanup (default answer: no).
  paso "Limpieza opcional" "Optional cleanup"
  borrar_datos || FALLOS=1
  limpiar_build || FALLOS=1
  retirar_origen || FALLOS=1
  aviso "Para revisar runtimes/SDK no usados ejecuta: ./scripts/desinstalar-flatpak.sh --limpiar-runtime" \
        "To review unused runtimes/SDK run: ./scripts/desinstalar-flatpak.sh --limpiar-runtime"
else
  # ES: --si sin opciones explícitas: conservador, solo desinstala la app.
# EN: --si with no explicit options: conservative, uninstalls the app only.
  aviso "Solo se ha desinstalado la app; los datos y el build se conservan." \
        "Only the app was uninstalled; data and build files are kept."
fi

# ======================================================================
# Resumen y verificación / Summary and verification
# ======================================================================
printf '\n'
paso "Resumen" "Summary"
decir "La carpeta espejo ~/Gonduo/ NO se borra nunca (contiene tus archivos)." \
      "The mirror folder ~/Gonduo/ is NEVER removed (it contains your files)."
decir "El repositorio clonado ($ROOT) no se borra desde este script." \
      "The cloned repository ($ROOT) is not removed by this script."
if [ -e "$DATA_DIR" ]; then
  decir "Datos de la app: CONSERVADOS en $DATA_DIR" "App data: KEPT at $DATA_DIR"
else
  decir "Datos de la app: no existen en $DATA_DIR" "App data: absent at $DATA_DIR"
fi

printf '\nComandos de verificación:\n'
printf '  flatpak list --app --columns=application,origin | grep -i gonduo || true\n'
printf '  test -d "%s" && echo "data exists" || echo "data absent"\n' "$DATA_DIR"
printf '  flatpak remotes --columns=name | grep -x "%s" || true\n' "$ORIGEN"

if [ "$FALLOS" != 0 ]; then
  error "Terminado con errores; revisa los mensajes anteriores." "Finished with errors; review the messages above."
  exit 1
fi
ok "Desinstalación completada." "Uninstall completed."
exit 0
