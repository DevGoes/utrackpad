#!/usr/bin/env bash
# Instalador do utrackpad.
# Uso: ./install.sh            (instala tudo; pede a senha do sudo uma vez)
#      ./install.sh --no-sudo  (pula a parte que exige administrador)
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/utrackpad"
APPDIR="$DEST/app"
BINLINK="$HOME/.local/bin/utrackpad"
UNITDIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
NO_SUDO=0
[[ "${1:-}" == "--no-sudo" ]] && NO_SUDO=1

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✔\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
fail() { printf '  \033[31m✘\033[0m %s\n' "$*"; exit 1; }

if [[ $EUID -eq 0 ]]; then
    fail "Rode como usuário normal (sem sudo). O script pede a senha quando precisar."
fi

bold "1/5  Verificando dependências"
command -v python3 >/dev/null || fail "python3 não encontrado"
python3 - <<'EOF' || fail "Faltam GTK 4/libadwaita para Python: sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1"
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw
EOF
ok "Python, GTK 4 e libadwaita"
python3 -c "import ctypes, ctypes.util; ctypes.CDLL(ctypes.util.find_library('input') or 'libinput.so.10')" \
    || fail "libinput não encontrada: sudo apt install libinput10"
ok "libinput"

# O Magic Trackpad USB-C (2024, ID 0x0324) só tem multitoque com o driver hid-magicmouse
# de kernels recentes (6.1.120+, 6.6.66+, 6.12.5+, 6.13+ e o 6.8 do Ubuntu 24.04 atualizado).
# Em kernels mais antigos ele vira um mouse comum e nenhum gesto funciona.
usbc=0
for d in /sys/bus/hid/devices/*:05AC:0324.* /sys/bus/hid/devices/*:004C:0324.*; do
    [[ -e $d ]] && usbc=1
done
if [[ $usbc -eq 1 ]]; then
    if modinfo hid_magicmouse 2>/dev/null | grep -qi 'p00000324'; then
        ok "kernel $(uname -r) reconhece o Magic Trackpad USB-C"
    else
        warn "o kernel $(uname -r) NÃO tem suporte multitoque ao Magic Trackpad USB-C."
        warn "Atualize o kernel (Ubuntu 22.04: sudo apt install linux-generic-hwe-22.04; 24.04: sudo apt full-upgrade) e reinicie."
    fi
fi

bold "2/5  Copiando arquivos para $APPDIR"
rm -rf "$APPDIR"
mkdir -p "$APPDIR" "$(dirname "$BINLINK")" "$UNITDIR" "$APPS" "$ICONS"
cp -r "$SRC/utrackpad" "$SRC/bin" "$SRC/data" "$APPDIR/"
cp "$SRC/README.md" "$APPDIR/" 2>/dev/null || true
find "$APPDIR" -name '__pycache__' -type d -prune -exec rm -rf {} +
chmod +x "$APPDIR/bin/utrackpad"
ln -sf "$APPDIR/bin/utrackpad" "$BINLINK"
ok "programa em $APPDIR"

bold "3/5  Integrando com o sistema"
sed "s|@BIN@|$APPDIR/bin/utrackpad|g" "$SRC/data/utrackpad.desktop" > "$APPS/io.github.utrackpad.desktop"
cp "$SRC/data/icons/hicolor/scalable/apps/io.github.utrackpad.svg" "$ICONS/"
gtk-update-icon-cache -q -t "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" 2>/dev/null || true
update-desktop-database -q "$APPS" 2>/dev/null || true
sed -e "s|@BIN@|$APPDIR/bin/utrackpad|g" -e "s|@ROOT@|$APPDIR|g" \
    "$SRC/data/utrackpad.service" > "$UNITDIR/utrackpad.service"
ok "atalho no menu de aplicativos e serviço do usuário"

bold "4/5  Permissões de acesso ao trackpad (precisa de administrador)"
if [[ $NO_SUDO -eq 1 ]]; then
    warn "pulado (--no-sudo). Sem isso o serviço não consegue ler o trackpad."
else
    echo "     Vou instalar uma regra udev que libera, só para o usuário logado,"
    echo "     a leitura de trackpads e o teclado/mouse virtual (/dev/uinput)."
    sudo install -m 0644 "$SRC/data/70-utrackpad.rules" /etc/udev/rules.d/70-utrackpad.rules
    echo uinput | sudo tee /etc/modules-load.d/utrackpad.conf >/dev/null
    sudo modprobe uinput || true
    sudo udevadm control --reload-rules
    sudo udevadm trigger --action=change --subsystem-match=input
    sudo udevadm trigger --action=change --sysname-match=uinput
    sudo udevadm settle || true
    ok "regra udev instalada"

    # Calibração da libinput para o Magic Trackpad USB-C (palma, polegar, toques).
    sudo mkdir -p /etc/libinput
    QUIRKS=/etc/libinput/local-overrides.quirks
    TMPQ="$(mktemp)"
    if [[ -f $QUIRKS ]]; then
        sed '/^# >>> utrackpad/,/^# <<< utrackpad/d' "$QUIRKS" > "$TMPQ"
        [[ -s $TMPQ ]] && echo >> "$TMPQ"
    fi
    cat "$SRC/data/utrackpad.quirks" >> "$TMPQ"
    sudo install -m 0644 "$TMPQ" "$QUIRKS"
    rm -f "$TMPQ"
    ok "calibração do trackpad instalada em $QUIRKS"

    # Bluetooth estável: sem economia de energia no adaptador USB.
    sudo install -m 0644 "$SRC/data/utrackpad-btusb.conf" /etc/modprobe.d/utrackpad-btusb.conf
    for dev in /sys/bus/usb/drivers/btusb/*:*; do
        [[ -e $dev ]] || continue
        usbdev="$(dirname "$(readlink -f "$dev")")"
        if [[ -e $usbdev/power/control ]]; then
            echo on | sudo tee "$usbdev/power/control" >/dev/null
        fi
    done
    ok "economia de energia do Bluetooth desligada"
fi

bold "5/5  Ativando o serviço de gestos"
systemctl --user daemon-reload
systemctl --user enable utrackpad.service >/dev/null 2>&1 || true
systemctl --user restart utrackpad.service
sleep 1.5
if systemctl --user is-active --quiet utrackpad.service; then
    ok "serviço ativo"
else
    warn "o serviço não iniciou; veja: journalctl --user -u utrackpad -n 50"
fi
if [[ -w /dev/uinput ]]; then
    ok "acesso ao /dev/uinput confirmado"
else
    warn "ainda sem acesso ao /dev/uinput. Saia da sessão e entre de novo (ou reinicie)."
fi

echo
if [[ $NO_SUDO -eq 0 ]]; then
    echo "  Para a calibração valer, desligue e ligue o Magic Trackpad (ou saia e entre na sessão)."
fi
bold "Pronto! Abra o \"utrackpad\" pelo menu de aplicativos ou rode: utrackpad"
