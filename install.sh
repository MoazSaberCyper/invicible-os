#!/usr/bin/env bash
# Install Invincible following the Linux directory layout (FHS + XDG).
#
#   ./install.sh                  per-user install into ~/.local         (no root needed, except for apt packages)
#   sudo ./install.sh --system    system-wide install into /usr/local
#   ./install.sh --uninstall [--system] [--purge]     remove it  (--purge also deletes your settings, models and venv data)
#   Options: --prefix DIR   --no-apt (skip apt)   --no-python (skip the pip packages)   --download-llm (fetch the default model)
#
# Where things go (PREFIX = ~/.local or /usr/local):
#   PREFIX/bin/invincible                         the window            PREFIX/bin/invincible-cli   terminal version
#   PREFIX/share/invincible/                      program files (gui.py, wizard.py, ui_models.py, models.py, anim.py, invincible.sh, intent.py, think.py, stt.py, style.css, prompts, LICENSE)
#   PREFIX/share/applications/org.invincible.Assistant.desktop      PREFIX/share/icons/hicolor/scalable/apps/*.svg
#   PREFIX/share/doc/invincible/README.md
#   PREFIX/lib/invincible/venv/                   Python packages (faster-whisper, llama-cpp-python, optional piper)
#   ~/.config/invincible/settings.json            your settings (+ your editable copy of the system prompt)
#   ~/.local/share/invincible/models/{stt,llm,tts}  your models -- none are installed by default; the first-run setup window gets them
#   ~/.local/state/invincible/invincible.log      log
#   ~/Invincible                                  the work folder for file commands
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ID="org.invincible.Assistant"
SYSTEM=0; UNINSTALL=0; PURGE=0; APT=1; PYPKGS=1; DL_LLM=0; PREFIX=""
while (($#)); do
    case "$1" in
        --system) SYSTEM=1 ;;  --uninstall) UNINSTALL=1 ;;  --purge) PURGE=1 ;;
        --no-apt) APT=0 ;;     --no-python) PYPKGS=0 ;;     --download-llm) DL_LLM=1 ;;
        --prefix) shift; PREFIX="${1:?--prefix needs a folder}" ;;
        -h|--help) sed -n '2,19p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Unknown option: $1 (see --help)" >&2; exit 2 ;;
    esac; shift
done
if [[ -z "$PREFIX" ]]; then ((SYSTEM)) && PREFIX=/usr/local || PREFIX="$HOME/.local"; fi
if ((SYSTEM)) && ((EUID != 0)); then echo "❌ --system needs root:  sudo $0 --system" >&2; exit 1; fi
if ((!SYSTEM)) && ((EUID == 0)) && [[ -z "${SUDO_USER:-}" || "$PREFIX" == "$HOME/.local" ]]; then
    echo "⚠️  Running as root without --system: installing into $PREFIX. Use --system for /usr/local." >&2
fi

BIN="$PREFIX/bin"; APPDIR="$PREFIX/share/invincible"; APPS="$PREFIX/share/applications"
ICONS="$PREFIX/share/icons/hicolor/scalable/apps"; DOCS="$PREFIX/share/doc/invincible"; VENV="$PREFIX/lib/invincible/venv"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/invincible"
CONF_HOME="${XDG_CONFIG_HOME:-$HOME/.config}/invincible"
STATE_HOME="${XDG_STATE_HOME:-$HOME/.local/state}/invincible"

refresh_caches() {
    gtk-update-icon-cache -q -f -t "$PREFIX/share/icons/hicolor" 2>/dev/null || true
    update-desktop-database "$APPS" 2>/dev/null || true
}

if ((UNINSTALL)); then
    echo "Removing Invincible from $PREFIX ..."
    rm -f "$BIN/invincible" "$BIN/invincible-cli" "$APPS/$APP_ID.desktop" "$ICONS/$APP_ID.svg"
    # remove only our own files: in a per-user install $APPDIR is also the parent of your models folder
    for f in gui.py intent.py think.py stt.py models.py anim.py ui_models.py wizard.py invincible.sh style.css sys_pro.txt sys_pro_unrestricted.txt LICENSE; do rm -f "$APPDIR/$f"; done
    rm -rf "$APPDIR/__pycache__" "$DOCS" "$PREFIX/lib/invincible"
    rmdir "$APPDIR" 2>/dev/null || true
    rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/$APP_ID.desktop"
    refresh_caches
    if ((PURGE)); then
        echo "Purging your settings, models and logs ..."
        rm -rf "$CONF_HOME" "$DATA_HOME" "$STATE_HOME"
    else
        echo "Kept your settings ($CONF_HOME), models ($DATA_HOME) and log ($STATE_HOME). Add --purge to delete them too."
    fi
    echo "Done."; exit 0
fi

if ((APT)); then
    echo "1/5  System packages (needs sudo)..."
    SUDO=""; ((EUID != 0)) && SUDO=sudo
    $SUDO apt update
    $SUDO apt install -y python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-4.0 gir1.2-adw-1 alsa-utils espeak-ng python3-venv python3-pip \
        libglib2.0-bin procps build-essential cmake curl xdg-utils
else
    echo "1/5  System packages: skipped (--no-apt)"
fi

echo "2/5  Program files -> $APPDIR"
install -d "$APPDIR" "$BIN" "$APPS" "$ICONS" "$DOCS"
for f in gui.py intent.py think.py stt.py models.py anim.py ui_models.py wizard.py; do install -m 644 "$SRC/$f" "$APPDIR/$f"; done
install -m 755 "$SRC/invincible.sh" "$APPDIR/invincible.sh"
install -m 755 "$SRC/gui.py" "$APPDIR/gui.py"
install -m 644 "$SRC/style.css" "$SRC/sys_pro.txt" "$SRC/sys_pro_unrestricted.txt" "$SRC/LICENSE" "$APPDIR/"
install -m 644 "$SRC/icons/hicolor/scalable/apps/$APP_ID.svg" "$ICONS/$APP_ID.svg"
install -m 644 "$SRC/README.md" "$SRC/LICENSE" "$DOCS/"

echo "3/5  Launchers -> $BIN"
cat > "$BIN/invincible" <<LAUNCH
#!/usr/bin/env bash
# Opens the Invincible window.
export INVINCIBLE_LAUNCHER="$BIN/invincible"
[[ -x "$VENV/bin/python" ]] && export INVINCIBLE_PY="\${INVINCIBLE_PY:-$VENV/bin/python}"
PYBIN=/usr/bin/python3; [[ -x "\$PYBIN" ]] || PYBIN="\$(command -v python3)"
if ! "\$PYBIN" -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1")' 2>/dev/null; then
    echo "❌ GTK 4 / libadwaita for Python are missing:  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1" >&2; exit 1
fi
exec "\$PYBIN" "$APPDIR/gui.py" "\$@"
LAUNCH
cat > "$BIN/invincible-cli" <<LAUNCH
#!/usr/bin/env bash
# Terminal version:  invincible-cli  (voice)   invincible-cli --text  (typing)
[[ -x "$VENV/bin/python" ]] && export INVINCIBLE_PY="\${INVINCIBLE_PY:-$VENV/bin/python}"
exec bash "$APPDIR/invincible.sh" "\$@"
LAUNCH
chmod 755 "$BIN/invincible" "$BIN/invincible-cli"
cat > "$APPS/$APP_ID.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Invincible
Name[ar]=إنفنسبل
Comment=Offline voice and text assistant for Ubuntu
Comment[ar]=مساعد صوتي ونصي يعمل بدون إنترنت
Exec=$BIN/invincible
Icon=$APP_ID
Terminal=false
StartupNotify=true
Categories=Utility;
DESKTOP
refresh_caches

echo "4/5  Python packages -> $VENV"
if ((PYPKGS)); then
    [[ -d "$VENV" ]] || { install -d "$(dirname "$VENV")"; python3 -m venv "$VENV"; }
    "$VENV/bin/pip" install --upgrade pip faster-whisper
    "$VENV/bin/pip" install llama-cpp-python \
        || echo "  ⚠️  llama-cpp-python failed to install. Invincible still works with its built-in rules."
    "$VENV/bin/pip" install piper-tts >/dev/null 2>&1 \
        && echo "  ✅ Piper (optional neural voices) installed" || echo "  ℹ️  Piper not installed (optional; eSpeak is used)"
else
    echo "  skipped (--no-python)"
fi

echo "5/5  Your folders"
if ((SYSTEM)); then
    echo "  System install: each user gets their own folders on first run (~/.local/share/invincible/models, ~/.config/invincible)."
else
    mkdir -p "$DATA_HOME/models/stt" "$DATA_HOME/models/llm" "$DATA_HOME/models/tts" "${INVINCIBLE_DIR:-$HOME/Invincible}"
    echo "  Models folders: $DATA_HOME/models/{stt,llm,tts}"
    if ((DL_LLM)); then
        LLM_FILE="qwen2.5-1.5b-instruct-q4_k_m.gguf"
        curl -L --fail -C - -o "$DATA_HOME/models/llm/$LLM_FILE" \
            "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/$LLM_FILE" \
            && echo "  ✅ Downloaded $LLM_FILE" || echo "  ⚠️  Download failed; put any .gguf in $DATA_HOME/models/llm"
    fi
fi
echo
echo "Installed. No models are included: the first time you open Invincible, a setup window shows the license and lets you"
echo "download Qwen (thinking), Whisper (STT) and Piper (TTS) models, copy ones you already have, or choose none."
echo "(Later: menu → Setup wizard, or Settings.  Typing works without any model.)"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: $BIN is not in your PATH; use the app menu entry or add it to PATH." ;; esac
echo "Run:  invincible        Terminal:  invincible-cli --text        Remove:  $0 --uninstall"
