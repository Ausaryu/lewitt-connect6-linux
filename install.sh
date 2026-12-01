#!/bin/sh
# Installs CONNECT 6 for Linux:
#  1. udev rule (USB access without root) — sudo only if the rule changed
#  2. launchers in ~/.local/bin + application menu entry
#  3. audio side: named PipeWire devices (connect6-loopbacks) and restart on replug
#     (connect6-watch), as systemd user services
# Replaced files are backed up to ~/.config/connect6-linux/backup-<date>/.
set -e
D=$(cd "$(dirname "$0")" && pwd)
BIN="$HOME/.local/bin"
UNITS="$HOME/.config/systemd/user"
BACKUP="$HOME/.config/connect6-linux/backup-$(date +%Y%m%d-%H%M%S)"

backup() {  # back up a regular file (not a link into this repo) before replacing it
  if [ -f "$1" ] && [ ! -L "$1" ]; then
    mkdir -p "$BACKUP"
    cp -p "$1" "$BACKUP/"
    echo "  backup: $1 -> $BACKUP/"
  fi
}

echo "== udev rule"
if cmp -s "$D/udev/70-lewitt-connect.rules" /etc/udev/rules.d/70-lewitt-connect.rules; then
  echo "  already installed"
else
  sudo cp "$D/udev/70-lewitt-connect.rules" /etc/udev/rules.d/
  sudo udevadm control --reload
  sudo udevadm trigger --subsystem-match=usb --attr-match=idVendor=29c2
fi

echo "== Launchers"
mkdir -p "$BIN" "$HOME/.local/share/applications" "$HOME/.config/connect6-linux/presets"
for f in connect6-control-center connect6-ctl connect6-audio; do
  ln -sf "$D/bin/$f" "$BIN/$f"
done
backup "$BIN/connect6-watch"
ln -sf "$D/audio/connect6-watch" "$BIN/connect6-watch"
cp "$D/connect6-control-center.desktop" "$HOME/.local/share/applications/"

echo "== Audio (PipeWire)"
CONF="$HOME/.config/pipewire/connect6.conf"
before=$(cat "$CONF" 2>/dev/null | grep -v '^#' | md5sum)
backup "$CONF"
"$BIN/connect6-audio" generate || echo "  (interface not plugged in: the config will be generated when it is)"
after=$(cat "$CONF" 2>/dev/null | grep -v '^#' | md5sum)
mkdir -p "$UNITS"
for u in connect6-loopbacks.service connect6-watch.service; do
  cmp -s "$D/audio/$u" "$UNITS/$u" || { backup "$UNITS/$u"; cp "$D/audio/$u" "$UNITS/$u"; }
done
systemctl --user daemon-reload
systemctl --user enable connect6-loopbacks.service connect6-watch.service >/dev/null 2>&1
systemctl --user restart connect6-watch.service
if [ "$before" != "$after" ] || ! systemctl --user is-active -q connect6-loopbacks.service; then
  echo "  (re)starting the named devices"
  systemctl --user restart connect6-loopbacks.service
else
  echo "  config unchanged: named devices left running (no audio dropout)"
fi
"$BIN/connect6-audio" status | tail -1

echo "Done. Run \"connect6-control-center\" (or use the app menu), \"connect6-ctl info\", \"connect6-audio status\"."
