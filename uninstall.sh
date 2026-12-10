#!/usr/bin/env bash
# Remove o utrackpad. Suas configurações (~/.config/utrackpad) são mantidas,
# a menos que você passe --purge.
set -uo pipefail

DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"

systemctl --user disable --now utrackpad.service 2>/dev/null
rm -f "$CONF/systemd/user/utrackpad.service"
systemctl --user daemon-reload
rm -rf "$DATA/utrackpad"
rm -f "$HOME/.local/bin/utrackpad" "$DATA/applications/io.github.utrackpad.desktop" \
      "$DATA/icons/hicolor/scalable/apps/io.github.utrackpad.svg"
update-desktop-database -q "$DATA/applications" 2>/dev/null

if [[ -f /etc/udev/rules.d/70-utrackpad.rules ]]; then
    sudo rm -f /etc/udev/rules.d/70-utrackpad.rules /etc/modules-load.d/utrackpad.conf \
               /etc/modprobe.d/utrackpad-btusb.conf
    sudo udevadm control --reload-rules
fi
if [[ -f /etc/libinput/local-overrides.quirks ]]; then
    sudo sed -i '/^# >>> utrackpad/,/^# <<< utrackpad/d' /etc/libinput/local-overrides.quirks
fi
[[ "${1:-}" == "--purge" ]] && rm -rf "$CONF/utrackpad"
echo "utrackpad removido."
