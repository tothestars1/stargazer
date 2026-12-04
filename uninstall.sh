#!/bin/sh
# Remove what install.sh added. Your Recent history and settings stay where they are.
set -eu

APP_ID=local.stargazer.Stargazer
BIN="$HOME/.local/bin/stargazer"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/stargazer"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}/stargazer"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/stargazer"

# Quit a running Stargazer first, so it finishes writing its history.
PID=$(gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
      --method org.freedesktop.DBus.GetConnectionUnixProcessID "$APP_ID" 2>/dev/null \
      | sed -n 's/.*uint32 \([0-9]*\).*/\1/p') || PID=""
if [ -n "$PID" ]; then
  kill -TERM "$PID" 2>/dev/null || true
  n=0
  while kill -0 "$PID" 2>/dev/null && [ "$n" -lt 50 ]; do sleep 0.2; n=$((n + 1)); done
  echo "Stargazer was running and has quit."
fi

[ -L "$BIN" ] && rm -f "$BIN"
rm -f "$HOME/.local/share/applications/$APP_ID.desktop" \
      "$HOME/.local/share/icons/hicolor/scalable/apps/$APP_ID.svg"
[ -d "$HOME/.local/share/icons/hicolor" ] && touch "$HOME/.local/share/icons/hicolor"
command -v update-desktop-database >/dev/null && update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
rm -rf "$CACHE"     # only the country index, rebuilt on the next start

echo "Stargazer is uninstalled. Your Recent history ($DATA) and settings ($CONFIG) were kept;"
echo "delete those folders to remove them too."
