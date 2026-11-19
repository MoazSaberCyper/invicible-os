#!/usr/bin/env bash
# Build the Debian / Ubuntu package:   ./build_deb.sh      ->   dist/invincible_<version>_all.deb
# Install it:                           sudo apt install ./dist/invincible_*_all.deb      (apt pulls in the GTK / audio dependencies)
# Then open "Invincible" from the Activities overview: the first launch shows the license and the model setup window.
# Needs only dpkg-deb (package "dpkg-dev" is not required).
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ID="org.invincible.Assistant"
VERSION="$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$SRC/gui.py" | head -n1)"
[[ -n "$VERSION" ]] || { echo "Could not read VERSION from gui.py" >&2; exit 1; }
PKG="invincible"
OUT="$SRC/dist"
ROOT="$(mktemp -d)"; chmod 755 "$ROOT"; trap 'rm -rf "$ROOT"' EXIT
APPDIR="$ROOT/usr/share/invincible"; DOCDIR="$ROOT/usr/share/doc/$PKG"

install -d "$APPDIR" "$DOCDIR" "$ROOT/usr/bin" "$ROOT/usr/share/applications" \
           "$ROOT/usr/share/icons/hicolor/scalable/apps" "$ROOT/DEBIAN"

# ---- program files (keep this list in step with install.sh)
for f in gui.py intent.py think.py stt.py models.py anim.py ui_models.py wizard.py; do install -m 644 "$SRC/$f" "$APPDIR/$f"; done
install -m 755 "$SRC/invincible.sh" "$APPDIR/invincible.sh"
install -m 644 "$SRC/style.css" "$SRC/sys_pro.txt" "$SRC/sys_pro_unrestricted.txt" "$SRC/LICENSE" "$APPDIR/"
install -m 644 "$SRC/icons/hicolor/scalable/apps/$APP_ID.svg" "$ROOT/usr/share/icons/hicolor/scalable/apps/$APP_ID.svg"
install -m 644 "$SRC/README.md" "$SRC/LICENSE" "$DOCDIR/"

# ---- launchers
cat > "$ROOT/usr/bin/invincible" <<'LAUNCH'
#!/usr/bin/env bash
# Opens the Invincible window.   invincible --setup   opens the setup wizard (license + models) again.
export INVINCIBLE_LAUNCHER="/usr/bin/invincible"
PYBIN=/usr/bin/python3; [[ -x "$PYBIN" ]] || PYBIN="$(command -v python3)"
if ! "$PYBIN" -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1")' 2>/dev/null; then
    echo "GTK 4 / libadwaita for Python are missing:  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1" >&2; exit 1
fi
exec "$PYBIN" /usr/share/invincible/gui.py "$@"
LAUNCH
cat > "$ROOT/usr/bin/invincible-cli" <<'LAUNCH'
#!/usr/bin/env bash
# Terminal version:  invincible-cli  (voice)   invincible-cli --text  (typing)
exec bash /usr/share/invincible/invincible.sh "$@"
LAUNCH
chmod 755 "$ROOT/usr/bin/invincible" "$ROOT/usr/bin/invincible-cli"

cat > "$ROOT/usr/share/applications/$APP_ID.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Invincible
Name[ar]=إنفنسبل
Comment=Offline voice and text assistant for Ubuntu
Comment[ar]=مساعد صوتي ونصي يعمل بدون إنترنت
Exec=invincible
Icon=$APP_ID
Terminal=false
StartupNotify=true
StartupWMClass=$APP_ID
Categories=Utility;
Keywords=assistant;voice;speech;offline;llm;
Actions=Setup;

[Desktop Action Setup]
Name=Setup wizard (license and models)
Name[ar]=معالج الإعداد (الرخصة والنماذج)
Exec=invincible --setup
DESKTOP

# ---- Debian metadata
INSTALLED_KB="$(du -sk "$ROOT/usr" | cut -f1)"
cat > "$ROOT/DEBIAN/control" <<CONTROL
Package: $PKG
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Installed-Size: $INSTALLED_KB
Maintainer: Team Invincible <team@invincible.invalid>
Depends: python3 (>= 3.10), python3-gi, python3-gi-cairo, python3-cairo, gir1.2-gtk-4.0, gir1.2-adw-1, alsa-utils, espeak-ng, python3-venv, python3-pip, libglib2.0-bin, procps, xdg-utils
Recommends: build-essential, cmake
Description: Offline Arabic/English voice and text assistant
 Invincible is a window (GTK 4 + libadwaita) on top of a small bash backend.
 Type or speak a command, in Arabic (Egyptian) or English, and it runs on your
 computer and answers in text and, optionally, by voice.
 .
 No models are bundled. The first launch shows the MIT license and a setup
 window where you can download Qwen 2.5 Instruct (thinking), Whisper (speech
 to text) and Piper (text to speech) models, copy ones you already have, or
 choose none. Everything then runs offline.
CONTROL

cat > "$ROOT/DEBIAN/postinst" <<'POSTINST'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor 2>/dev/null || true; fi
    if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database -q /usr/share/applications 2>/dev/null || true; fi
    echo "Invincible is installed. Open it from the Activities overview (or run: invincible) to start the setup."
fi
exit 0
POSTINST
cat > "$ROOT/DEBIAN/postrm" <<'POSTRM'
#!/bin/sh
set -e
case "$1" in
    remove|purge)
        if command -v gtk-update-icon-cache >/dev/null 2>&1; then gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor 2>/dev/null || true; fi
        if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database -q /usr/share/applications 2>/dev/null || true; fi
        # your models, settings and venv live in your home folder (~/.local/share/invincible, ~/.config/invincible): never touched here
        ;;
esac
exit 0
POSTRM
chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/postrm"

cat > "$DOCDIR/copyright" <<COPYRIGHT
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: Invincible

Files: *
Copyright: 2026 Team Invincible
License: MIT

License: MIT
$(sed -e '1,2d' -e 's/^$/./' -e 's/^/ /' "$SRC/LICENSE")
COPYRIGHT
printf '%s\n' "invincible ($VERSION) unstable; urgency=low" "" "  * Setup wizard: MIT license + disclaimer, model download / copy / none," \
    "    playful progress scene; the same download controls in Settings." "  * Debian package." "" \
    " -- Team Invincible <team@invincible.invalid>  $(date -R)" | gzip -9n > "$DOCDIR/changelog.gz"
chmod 644 "$DOCDIR/changelog.gz" "$DOCDIR/copyright" "$ROOT/DEBIAN/control"

mkdir -p "$OUT"
DEB="$OUT/${PKG}_${VERSION}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$ROOT" "$DEB" >/dev/null
echo "Built $DEB"
dpkg-deb -I "$DEB" | sed -n '1,/^ Description/p' | sed 's/^/  /'
