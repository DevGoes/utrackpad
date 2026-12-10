#!/usr/bin/env bash
# Coleta informações para diagnosticar o utrackpad nesta máquina.
# Uso: ./diagnostico.sh   -> grava diagnostico.txt nesta pasta (não precisa de sudo)
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1
OUT="$PWD/diagnostico.txt"

sec() { printf '\n===== %s =====\n' "$*"; }
run() { printf '$ %s\n' "$*"; timeout 10 bash -c "$*" 2>&1; }

{
sec "Sistema"
run 'grep -E "^(PRETTY_NAME|VERSION_ID)=" /etc/os-release'
run 'uname -r'
run 'echo "sessão: $XDG_SESSION_TYPE  desktop: $XDG_CURRENT_DESKTOP"'
run 'gnome-shell --version'

sec "Python e bibliotecas"
run 'python3 --version'
run 'python3 -c "import gi; gi.require_version(\"Gtk\",\"4.0\"); gi.require_version(\"Adw\",\"1\"); from gi.repository import Gtk, Adw, GLib; print(\"GTK\", Gtk.get_major_version(), Gtk.get_minor_version(), Gtk.get_micro_version()); print(\"Adw\", Adw.get_major_version(), Adw.get_minor_version()); print(\"GLib\", GLib.MAJOR_VERSION, GLib.MINOR_VERSION)"'
run 'dpkg-query -W -f "\${Package} \${Version}\n" libinput10 libinput-bin python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 2>/dev/null'

sec "Driver do kernel"
run 'lsmod | grep -E "hid_magicmouse|uinput|btusb"'
run 'modinfo hid_magicmouse | grep -iE "^(filename|alias)"'
run 'ls -d /sys/bus/hid/devices/*:05AC:* /sys/bus/hid/devices/*:004C:* 2>/dev/null | while read d; do echo "$d -> $(basename "$(readlink -f "$d/driver" 2>/dev/null)")"; done'

sec "Dispositivos de entrada"
run 'grep -B1 -A9 -iE "magic|apple|touchpad|utrackpad" /proc/bus/input/devices'
run 'python3 -m utrackpad --list-devices'

sec "Permissões"
run 'ls -l /dev/uinput; getfacl -p /dev/uinput 2>/dev/null | grep user'
run 'for e in $(python3 -c "from utrackpad import device as d; t=d.find_trackpad(True); print(t.path if t else \"\")"); do ls -l $e; getfacl -p $e 2>/dev/null | grep user; done'
run 'test -w /dev/uinput && echo "uinput: gravável" || echo "uinput: SEM acesso"'
run 'cat /etc/udev/rules.d/70-utrackpad.rules'
run 'cat /etc/modules-load.d/utrackpad.conf /etc/modprobe.d/utrackpad-btusb.conf'
run 'sed -n "/# >>> utrackpad/,/# <<< utrackpad/p" /etc/libinput/local-overrides.quirks'
run 'command -v libinput && libinput quirks validate && echo "quirks válidos"'

sec "Instalação e serviço"
run 'ls -la ~/.local/share/utrackpad/app ~/.local/bin/utrackpad'
run 'diff -rq --exclude=__pycache__ "$PWD/utrackpad" ~/.local/share/utrackpad/app/utrackpad && echo "cópia instalada igual a esta pasta"'
run 'systemctl --user status utrackpad.service --no-pager -n 0'
run 'journalctl --user -u utrackpad -n 60 --no-pager -o short-iso'
run 'cat "${XDG_RUNTIME_DIR:-/tmp}/utrackpad/status.json"'

sec "Preferências do touchpad (GNOME)"
run 'gsettings list-recursively org.gnome.desktop.peripherals.touchpad'
run 'for k in toggle-overview toggle-application-view toggle-message-tray toggle-quick-settings show-screenshot-ui; do echo "$k = $(gsettings get org.gnome.shell.keybindings $k 2>&1)"; done'
run 'for k in switch-to-workspace-left switch-to-workspace-right show-desktop; do echo "$k = $(gsettings get org.gnome.desktop.wm.keybindings $k 2>&1)"; done'

sec "Testes"
run 'python3 -m unittest discover tests 2>&1 | tail -4'

sec "Interface (abre e fecha sozinha)"
run 'timeout 6 python3 -c "
import sys; sys.argv=[\"utrackpad\"]
from gi.repository import GLib
from utrackpad.gui import app as A
a = A.UTrackpadApp()
def tour():
    w = a.window
    for p in (\"home\", \"gestures\", \"pointer\", \"touch\", \"settings\"):
        w.go(p)
        while GLib.MainContext.default().iteration(False): pass
    print(\"interface OK: todas as páginas abriram\")
    a.quit()
a.connect_after(\"activate\", lambda *_: GLib.timeout_add(1500, tour))
a.run([sys.argv[0]])
"'
} > "$OUT" 2>&1

echo "Pronto: $OUT"
