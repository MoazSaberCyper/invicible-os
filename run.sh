#!/usr/bin/env bash
# Opens the Invincible window.  (The terminal versions are:  ./invincible.sh   and   ./invincible.sh --text)
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# The window needs the system Python (python3-gi). The speech model uses its own venv, started by the backend.
PYBIN=/usr/bin/python3; [[ -x "$PYBIN" ]] || PYBIN="$(command -v python3)"
if ! "$PYBIN" -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1")' 2>/dev/null; then
    echo "❌ GTK 4 / libadwaita for Python are missing."
    echo "   Run ./install.sh   or:   sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1"
    exit 1
fi
exec "$PYBIN" "$DIR/gui.py" "$@"
