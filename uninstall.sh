#!/bin/sh
# Désinstalle CONNECT 6 pour Linux (services audio, lanceurs, règle udev).
# Conserve ~/.config/connect6-linux (presets, sauvegardes) et ~/.config/pipewire/connect6.conf.
D=$(cd "$(dirname "$0")" && pwd)
UNITS="$HOME/.config/systemd/user"
systemctl --user disable --now connect6-watch.service connect6-loopbacks.service 2>/dev/null
rm -f "$UNITS/connect6-watch.service" "$UNITS/connect6-loopbacks.service"
systemctl --user daemon-reload
for f in connect6-control-center connect6-ctl connect6-audio connect6-watch; do
  [ "$(readlink "$HOME/.local/bin/$f")" = "$D/bin/$f" ] || [ "$(readlink "$HOME/.local/bin/$f")" = "$D/audio/$f" ] \
    && rm -f "$HOME/.local/bin/$f"
done
rm -f "$HOME/.local/share/applications/connect6-control-center.desktop"
if [ -f /etc/udev/rules.d/70-lewitt-connect.rules ]; then
  sudo rm -f /etc/udev/rules.d/70-lewitt-connect.rules && sudo udevadm control --reload
fi
echo "Désinstallé. Conservés : ~/.config/connect6-linux/ et ~/.config/pipewire/connect6.conf"
