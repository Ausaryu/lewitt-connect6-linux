#!/bin/sh
# Installe CONNECT 6 pour Linux :
#  1. règle udev (accès USB sans root) — sudo seulement si elle a changé
#  2. lanceurs dans ~/.local/bin + entrée de menu
#  3. côté audio : périphériques PipeWire nommés (connect6-loopbacks) et relance au
#     rebranchement (connect6-watch), en services systemd utilisateur
# Les anciens fichiers remplacés sont sauvegardés dans ~/.config/connect6-linux/backup-<date>/.
set -e
D=$(cd "$(dirname "$0")" && pwd)
BIN="$HOME/.local/bin"
UNITS="$HOME/.config/systemd/user"
BACKUP="$HOME/.config/connect6-linux/backup-$(date +%Y%m%d-%H%M%S)"

backup() {  # sauvegarde un fichier ordinaire (pas un lien vers ce dépôt) avant remplacement
  if [ -f "$1" ] && [ ! -L "$1" ]; then
    mkdir -p "$BACKUP"
    cp -p "$1" "$BACKUP/"
    echo "  sauvegarde : $1 -> $BACKUP/"
  fi
}

echo "== Règle udev"
if cmp -s "$D/udev/70-lewitt-connect.rules" /etc/udev/rules.d/70-lewitt-connect.rules; then
  echo "  déjà installée"
else
  sudo cp "$D/udev/70-lewitt-connect.rules" /etc/udev/rules.d/
  sudo udevadm control --reload
  sudo udevadm trigger --subsystem-match=usb --attr-match=idVendor=29c2
fi

echo "== Lanceurs"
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
"$BIN/connect6-audio" generate || echo "  (carte absente : la config sera générée au branchement)"
after=$(cat "$CONF" 2>/dev/null | grep -v '^#' | md5sum)
mkdir -p "$UNITS"
for u in connect6-loopbacks.service connect6-watch.service; do
  cmp -s "$D/audio/$u" "$UNITS/$u" || { backup "$UNITS/$u"; cp "$D/audio/$u" "$UNITS/$u"; }
done
systemctl --user daemon-reload
systemctl --user enable connect6-loopbacks.service connect6-watch.service >/dev/null 2>&1
systemctl --user restart connect6-watch.service
if [ "$before" != "$after" ] || ! systemctl --user is-active -q connect6-loopbacks.service; then
  echo "  (re)démarrage des périphériques nommés"
  systemctl --user restart connect6-loopbacks.service
else
  echo "  config inchangée : périphériques nommés laissés tels quels (pas de coupure du son)"
fi
"$BIN/connect6-audio" status | tail -1

echo "OK. Lancez « connect6-control-center » (ou depuis le menu), « connect6-ctl info », « connect6-audio status »."
