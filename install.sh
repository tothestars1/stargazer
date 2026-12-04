#!/bin/sh
# Install Stargazer for the current user: a `stargazer` launcher, the app grid entry and its
# icon. No root and no system files: everything Stargazer reads, a normal user may read.
# Undo everything with ./uninstall.sh (your Recent history is kept).
set -eu

DIR=$(cd "$(dirname "$0")" && pwd)
APP_ID=local.stargazer.Stargazer
BIN="$HOME/.local/bin/stargazer"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"

case "$DIR$HOME" in *[\'\"\\\$\`]*) echo "Stargazer can't be installed from a path with quotes, \$, \` or backslashes."; exit 1 ;; esac

python3 - <<'EOF' || { echo "Stargazer needs Python 3.10+ with GTK 4.12+ and libadwaita 1.8 or newer (python3-gi, python3-gi-cairo, gir1.2-adw-1)."; exit 1; }
import sys
assert sys.version_info >= (3, 10)
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
gi.require_foreign("cairo")
from gi.repository import Adw, Gtk
assert (Gtk.get_major_version(), Gtk.get_minor_version()) >= (4, 12)
assert (Adw.get_major_version(), Adw.get_minor_version()) >= (1, 8)
EOF

command -v ss >/dev/null || { echo "Stargazer needs the ss command (package iproute2)."; exit 1; }

mkdir -p "$(dirname "$BIN")" "$APPS" "$ICONS"
ln -sfn "$DIR/bin/stargazer" "$BIN"
cp "$DIR/stargazer/icons/$APP_ID.svg" "$ICONS/$APP_ID.svg"
# GNOME Shell rescans icons only when the theme's top folder changes, not a subfolder.
touch "$HOME/.local/share/icons/hicolor"
cat > "$APPS/$APP_ID.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Stargazer
Comment=See which apps on this PC connect where, live
Exec="$BIN"
Icon=$APP_ID
Terminal=false
Categories=Network;Monitor;
Keywords=network;connections;traffic;monitor;ports;firewall;country;netstat;
StartupNotify=true
SingleMainWindow=true
EOF
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true

echo "Stargazer is installed. Open it from the app grid, or run: stargazer"
