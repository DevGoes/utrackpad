"""Interface gráfica do utrackpad — design próprio (GTK 4 + tema customizado)."""

import copy
import os
import re
import sys
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from .. import APP_ID, __version__  # noqa: E402
from .. import actions, config, keys, labels  # noqa: E402
from .. import device as dev  # noqa: E402
from . import service  # noqa: E402
from .visualizer import TouchVisualizer  # noqa: E402
from .widgets import Aurora, BatteryRing, GestureGlyph, PressureMeter  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TOUCHPAD_SCHEMA = "org.gnome.desktop.peripherals.touchpad"

NAV = [("home", "Dispositivo", "input-touchpad-symbolic"),
       ("gestures", "Gestos", "view-app-grid-symbolic"),
       ("pointer", "Apontar e rolar", "input-mouse-symbolic"),
       ("touch", "Toque e clique", "edit-select-all-symbolic"),
       ("settings", "Ajustes", "emblem-system-symbolic")]

# Grupos do palco de gestos, pelo número de dedos que você usa de fato.
GROUPS = [("3", "Três dedos"), ("4", "Quatro dedos"), ("pinch", "Pinça e giro"),
          ("two", "Dois dedos"), ("special", "Especiais")]

# Posição de cada gesto em volta do trackpad (grade 3×3; o centro é o trackpad).
SLOTS = {"tl": (0, 0), "top": (1, 0), "tr": (2, 0), "left": (0, 1), "right": (2, 1),
         "bl": (0, 2), "bottom": (1, 2), "br": (2, 2)}
STAGE = {
    "pinch": {"top": "pinch2_zoom", "left": "pinch4_in", "right": "pinch4_out",
              "tl": "pinch3_in", "tr": "pinch3_out", "bl": "rotate_left", "br": "rotate_right"},
    "two": {"left": "twofinger_left", "right": "twofinger_right", "tr": "edge_right"},
    "special": {"left": "three_finger_drag", "right": "force_click"},
}

FEATURE_GATE = {
    "edge_right": "edge_swipe", "twofinger_left": "page_swipe", "twofinger_right": "page_swipe",
    "force_click": "force_click", "pinch2_zoom": "pinch_zoom", "three_finger_drag": "three_finger_drag",
}
SPECIAL = {"pinch2_zoom": "Zoom", "three_finger_drag": "Arrastar"}
EXTRA_TITLES = {"three_finger_drag": ("Arrastar com três dedos", "Mover janelas e selecionar texto")}


# --------------------------------------------------------------------------
# Peças de interface
# --------------------------------------------------------------------------
def lbl(text, *classes, xalign=0.0, wrap=False, **kw):
    w = Gtk.Label(label=text, xalign=xalign, **kw)
    if wrap:
        w.set_wrap(True)
        w.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    for c in classes:
        w.add_css_class(c)
    return w


def vbox(spacing=0, *classes, **kw):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, **kw)
    for c in classes:
        b.add_css_class(c)
    return b


def hbox(spacing=0, *classes, **kw):
    b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing, **kw)
    for c in classes:
        b.add_css_class(c)
    return b


def card(*extra, spacing=14, title=None, subtitle=None, **kw):
    c = vbox(spacing, "card", *extra, **kw)
    if title or subtitle:
        head = vbox(2)
        if title:
            head.append(lbl(title, "card-title"))
        if subtitle:
            head.append(lbl(subtitle, "muted", "small", wrap=True))
        c.append(head)
    return c


def section(text):
    return lbl(text.upper(), "section-title", margin_top=10)


def switch_line(title, desc, active, on_change):
    row = hbox(14)
    txt = vbox(2, hexpand=True)
    txt.append(lbl(title, "bold"))
    if desc:
        txt.append(lbl(desc, "muted", "small", wrap=True))
    row.append(txt)
    sw = Gtk.Switch(active=active, valign=Gtk.Align.CENTER)
    if on_change:
        sw.connect("notify::active", lambda s, _p: on_change(s.get_active()))
    row.append(sw)
    return row, sw


def slider(title, desc, lo, hi, step, value, on_change, fmt=lambda v: f"{v:.1f}", marks=None):
    box = vbox(6, "slider-block")
    top = hbox(10)
    t = vbox(1, hexpand=True)
    t.append(lbl(title, "bold"))
    if desc:
        t.append(lbl(desc, "muted", "small", wrap=True))
    top.append(t)
    pill = lbl(fmt(value), "value-pill", valign=Gtk.Align.START)
    top.append(pill)
    box.append(top)
    adj = Gtk.Adjustment(value=value, lower=lo, upper=hi, step_increment=step, page_increment=step * 5)
    sc = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=adj, draw_value=False, hexpand=True)
    for mv, ml in (marks or []):
        sc.add_mark(mv, Gtk.PositionType.BOTTOM, ml)

    def changed(a):
        v = round(a.get_value(), 3)
        pill.set_label(fmt(v))
        if on_change:
            on_change(v)
    adj.connect("value-changed", changed)
    box.append(sc)
    box.adjustment = adj
    return box


def segmented(options, current, on_change):
    box = hbox(2, "segmented", halign=Gtk.Align.START)
    first = None
    for value, text in options:
        b = Gtk.ToggleButton(label=text)
        if first is None:
            first = b
        else:
            b.set_group(first)
        b.set_active(value == current)
        b.connect("toggled", lambda btn, v=value: btn.get_active() and on_change(v))
        box.append(b)
    return box


def option_line(title, desc, widget):
    row = hbox(16)
    t = vbox(2, hexpand=True, valign=Gtk.Align.CENTER)
    t.append(lbl(title, "bold"))
    if desc:
        t.append(lbl(desc, "muted", "small", wrap=True))
    row.append(t)
    widget.set_valign(Gtk.Align.CENTER)
    row.append(widget)
    return row


class Tile(Gtk.ToggleButton):
    """Bloco grande de liga/desliga."""

    def __init__(self, title, desc, icon, active):
        super().__init__(active=active)
        self.add_css_class("tile")
        box = vbox(8)
        top = hbox(8)
        img = Gtk.Image.new_from_icon_name(icon)
        img.set_pixel_size(18)
        img.add_css_class("tile-icon")
        top.append(img)
        top.append(Gtk.Box(hexpand=True))
        self.state_lbl = lbl("", "tile-state", valign=Gtk.Align.START)
        top.append(self.state_lbl)
        box.append(top)
        box.append(lbl(title, "tile-title", margin_top=6))
        box.append(lbl(desc, "muted", "small", wrap=True))
        self.set_child(box)
        self.connect("notify::active", lambda *_: self._sync())
        self._sync()

    def _sync(self):
        self.state_lbl.set_label("LIGADO" if self.get_active() else "DESLIGADO")


def page_scaffold(title, subtitle):
    content = vbox(18, margin_top=8, margin_bottom=40, margin_start=34, margin_end=34)
    head = vbox(4, margin_bottom=6)
    head.append(lbl(title, "page-title"))
    head.append(lbl(subtitle, "page-sub", wrap=True))
    content.append(head)
    clamp = Adw.Clamp(maximum_size=1200, tightening_threshold=1000, child=content)
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=clamp, vexpand=True)
    return scroller, content


def tile_grid(*tiles):
    flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, column_spacing=14,
                       row_spacing=14, min_children_per_line=2, max_children_per_line=3)
    for t in tiles:
        flow.append(t)
    return flow


def friendly_accel(accel):
    mods = [m.lower() for m in re.findall(r"<([^>]+)>", accel)]
    mods = ["ctrl" if m in ("control", "primary") else m for m in mods]
    key = re.sub(r"<[^>]+>", "", accel)
    return "+".join(mods + [key])


class ShortcutRecorder(Gtk.Window):
    """Janelinha que captura a próxima combinação de teclas."""

    def __init__(self, parent, on_done):
        super().__init__(transient_for=parent, modal=True, default_width=420, default_height=220,
                         resizable=False, title="Gravar atalho")
        self.add_css_class("ut-dialog")
        self.on_done = on_done
        box = vbox(12, margin_top=34, margin_bottom=34, margin_start=34, margin_end=34,
                   valign=Gtk.Align.CENTER)
        icon = Gtk.Image.new_from_icon_name("input-keyboard-symbolic")
        icon.set_pixel_size(42)
        icon.add_css_class("gradient-text")
        box.append(icon)
        box.append(lbl("Pressione a combinação de teclas", "card-title", xalign=0.5))
        self.hint = lbl("Esc cancela  ·  Backspace limpa", "muted", "small", xalign=0.5)
        box.append(self.hint)
        self.set_child(Gtk.WindowHandle(child=box))
        ctl = Gtk.EventControllerKey()
        ctl.connect("key-pressed", self._on_key)
        self.add_controller(ctl)

    def _on_key(self, _ctl, keyval, _code, state):
        state &= Gtk.accelerator_get_default_mod_mask()
        name = Gdk.keyval_name(keyval) or ""
        if name in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
                    "Super_L", "Super_R", "Meta_L", "Meta_R", "ISO_Level3_Shift"):
            return True
        if not state and name == "Escape":
            self.close()
            return True
        if not state and name == "BackSpace":
            self.on_done("")
            self.close()
            return True
        combo = friendly_accel(Gtk.accelerator_name(Gdk.keyval_to_lower(keyval), state))
        if keys.is_valid_combo(combo):
            self.on_done(combo)
            self.close()
        else:
            self.hint.set_label(f"A tecla “{name}” não é suportada, tente outra")
        return True


# --------------------------------------------------------------------------
# Janela principal
# --------------------------------------------------------------------------
class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="utrackpad", default_width=1260, default_height=860)
        self.add_css_class("ut")
        self.set_size_request(1000, 680)
        self.cfg = config.load()
        self._save_source = None
        self._updating = False
        self._last_seen = None
        self._toast_id = None
        self._alert_kind = None
        self.history = []
        self.feature_widgets = {}      # função -> [widgets com propriedade "active"]
        self.cards = {}                # gesto -> (botão, None, subtítulo, etiqueta)
        self.pressure_meters = []
        self.drawer_meter = None
        self.current_group = "3"
        self.drawer_gesture = None
        self.touchpad = self._touchpad_settings()

        self.set_titlebar(self._build_topbar())

        overlay = Gtk.Overlay()
        overlay.set_child(Aurora())
        body = hbox(0, hexpand=True, vexpand=True)
        body.append(self._build_sidebar())
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE,
                               transition_duration=200, hexpand=True, vexpand=True)
        body.append(self.stack)
        overlay.add_overlay(body)
        overlay.set_measure_overlay(body, True)
        self._build_drawer(overlay)
        self._build_toast(overlay)
        self.set_child(overlay)

        self.visualizer = TouchVisualizer(lambda: self.cfg["device"].get("any_touchpad", False),
                                          self._on_pressure)
        self.stack.add_named(self._page_home(), "home")
        self.stack.add_named(self._page_gestures(), "gestures")
        self.stack.add_named(self._page_pointer(), "pointer")
        self.stack.add_named(self._page_touch(), "touch")
        self.stack.add_named(self._page_settings(), "settings")
        self._refresh_cards()
        self._refresh_status()
        GLib.timeout_add(1200, self._refresh_status)

    # --- infraestrutura ----------------------------------------------------
    @staticmethod
    def _touchpad_settings():
        source = Gio.SettingsSchemaSource.get_default()
        if source and source.lookup(TOUCHPAD_SCHEMA, True):
            return Gio.Settings.new(TOUCHPAD_SCHEMA)
        return None

    def _set(self, section_, key, value):
        if self._updating:
            return
        self.cfg[section_][key] = value
        self._save_soon()

    def _save_soon(self):
        if self._save_source:
            GLib.source_remove(self._save_source)
        self._save_source = GLib.timeout_add(300, self._save_now)

    def _save_now(self):
        self._save_source = None
        try:
            config.save(self.cfg)
        except OSError as exc:
            self.toast(f"Erro ao salvar: {exc}")
        return False

    def _feature_toggle(self, feature, widget):
        """Liga um widget (Switch/Tile) a uma função do utrackpad, sincronizando todos."""
        self.feature_widgets.setdefault(feature, []).append(widget)
        self._updating = True
        widget.set_active(bool(self.cfg["features"].get(feature)))
        self._updating = False
        widget.connect("notify::active", lambda w, _p: self._set_feature(feature, w.get_active()))
        return widget

    def _set_feature(self, feature, value):
        if self._updating or self.cfg["features"].get(feature) == value:
            return
        self.cfg["features"][feature] = value
        self._save_soon()
        self._updating = True
        try:
            for w in self.feature_widgets.get(feature, []):
                if w.get_active() != value:
                    w.set_active(value)
        finally:
            self._updating = False
        if feature == "three_finger_drag" and hasattr(self, "stage"):
            self._build_stage()   # muda quais gestos ficam em 3 e em 4 dedos
        else:
            self._refresh_cards()

    def _has_key(self, key):
        return bool(self.touchpad) and self.touchpad.props.settings_schema.has_key(key)

    def _gsettings_tile(self, key, title, desc, icon):
        # Uma chave ausente faria o GLib derrubar o programa; versões antigas do GNOME
        # não têm todas.
        if not self._has_key(key):
            return None
        tile = Tile(title, desc, icon, self.touchpad.get_boolean(key))
        self.touchpad.bind(key, tile, "active", Gio.SettingsBindFlags.DEFAULT)
        return tile

    # --- barra superior ----------------------------------------------------
    def _build_topbar(self):
        bar = Gtk.CenterBox()
        bar.add_css_class("topbar")
        brand = hbox(10, valign=Gtk.Align.CENTER)
        icon = Gtk.Image.new_from_icon_name(APP_ID)
        icon.set_pixel_size(30)
        brand.append(icon)
        word = hbox(0)
        word.append(lbl("u", "wordmark-u"))
        word.append(lbl("trackpad", "wordmark"))
        brand.append(word)
        bar.set_start_widget(brand)

        # Chip do dispositivo no centro: nome, estado e bateria.
        chip = hbox(10, "device-chip", valign=Gtk.Align.CENTER)
        img = Gtk.Image.new_from_icon_name("input-touchpad-symbolic")
        img.set_pixel_size(16)
        chip.append(img)
        self.top_name = lbl("Magic Trackpad", "bold")
        chip.append(self.top_name)
        self.status_dot = Gtk.Box(valign=Gtk.Align.CENTER)
        self.status_dot.add_css_class("status-dot")
        chip.append(self.status_dot)
        self.status_text = lbl("…", "muted")
        chip.append(self.status_text)
        self.top_battery = lbl("", "battery-pill")
        self.top_battery.set_visible(False)
        chip.append(self.top_battery)
        bar.set_center_widget(chip)

        bar.set_end_widget(Gtk.WindowControls(side=Gtk.PackType.END, valign=Gtk.Align.CENTER))
        return Gtk.WindowHandle(child=bar)

    def _build_sidebar(self):
        side = vbox(4, "sidebar")
        side.set_size_request(232, -1)
        side.set_hexpand(False)   # os interruptores do rodapé não podem esticar o menu
        self.nav_buttons = {}
        first = None
        for name, text, icon in NAV:
            b = Gtk.ToggleButton(css_classes=["navitem"])
            row = hbox(12)
            img = Gtk.Image.new_from_icon_name(icon)
            img.set_pixel_size(18)
            row.append(img)
            row.append(lbl(text))
            b.set_child(row)
            if first is None:
                first = b
                b.set_active(True)
            else:
                b.set_group(first)
            b.connect("toggled", lambda btn, n=name: btn.get_active() and self.go(n))
            self.nav_buttons[name] = b
            side.append(b)
        side.append(Gtk.Box(vexpand=True))

        foot = vbox(10, "sidebar-foot")
        line, self.sw_active = switch_line("Gestos ativos", None, False, self._on_service_toggle)
        foot.append(line)
        line, self.sw_boot = switch_line("Iniciar com o sistema", None, False, self._on_autostart_toggle)
        foot.append(line)
        foot.append(lbl(f"utrackpad {__version__}", "muted", "small"))
        side.append(foot)
        return side

    def go(self, name):
        self.close_drawer()
        self.stack.set_visible_child_name(name)
        btn = self.nav_buttons.get(name)
        if btn and not btn.get_active():
            btn.set_active(True)

    # --- notificação flutuante --------------------------------------------
    def _build_toast(self, overlay):
        self.toast_label = lbl("", "toast")
        self.toast_rev = Gtk.Revealer(child=self.toast_label, halign=Gtk.Align.CENTER, valign=Gtk.Align.END,
                                      margin_bottom=26, transition_type=Gtk.RevealerTransitionType.SLIDE_UP,
                                      can_target=False)
        overlay.add_overlay(self.toast_rev)

    def toast(self, text, seconds=2.2):
        self.toast_label.set_label(text)
        self.toast_rev.set_reveal_child(True)
        if self._toast_id:
            GLib.source_remove(self._toast_id)

        def hide():
            self._toast_id = None
            self.toast_rev.set_reveal_child(False)
            return False
        self._toast_id = GLib.timeout_add(int(seconds * 1000), hide)

    # --- página: início ----------------------------------------------------
    def _page_home(self):
        scroller, content = page_scaffold("Seu Magic Trackpad", "Toque no trackpad para ver seus dedos em tempo real.")

        self.alert = hbox(12, "alert")
        self.alert_text = lbl("", hexpand=True, wrap=True)
        self.alert.append(self.alert_text)
        self.alert_btn = Gtk.Button(label="", css_classes=["ghost"])
        self.alert_btn.connect("clicked", lambda *_: self._alert_action())
        self.alert.append(self.alert_btn)
        self.alert.set_visible(False)
        content.append(self.alert)

        # Vitrine: o trackpad ao vivo em destaque, com nome e bateria logo abaixo.
        showcase = vbox(14, "showcase", halign=Gtk.Align.CENTER)
        self.visualizer.set_size_request(560, 400)
        showcase.append(self.visualizer)
        info = hbox(18, halign=Gtk.Align.CENTER)
        self.battery = BatteryRing(92)
        info.append(self.battery)
        dinfo = vbox(3, valign=Gtk.Align.CENTER)
        self.dev_name = lbl("Magic Trackpad", "device-title")
        dinfo.append(self.dev_name)
        self.dev_state = lbl("Procurando…", "muted")
        dinfo.append(self.dev_state)
        self.dev_size = lbl("", "muted", "small")
        dinfo.append(self.dev_size)
        info.append(dinfo)
        showcase.append(info)
        content.append(showcase)

        # Atalhos para as outras áreas, como "cartões de recurso".
        shortcuts = hbox(14, homogeneous=True)
        for page, title, desc, icon in (
            ("gestures", "Gestos", "Escolha o que cada movimento faz", "view-app-grid-symbolic"),
            ("pointer", "Apontar e rolar", "Velocidade do cursor, rolagem e zoom", "input-mouse-symbolic"),
            ("touch", "Toque e clique", "Tocar para clicar, arrastar e Force Click", "edit-select-all-symbolic"),
        ):
            b = Gtk.Button(css_classes=["shortcut"])
            row = hbox(14)
            img = Gtk.Image.new_from_icon_name(icon)
            img.set_pixel_size(20)
            img.add_css_class("shortcut-icon")
            row.append(img)
            t = vbox(2, hexpand=True, valign=Gtk.Align.CENTER)
            t.append(lbl(title, "bold"))
            t.append(lbl(desc, "muted", "small", wrap=True))
            row.append(t)
            row.append(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            b.set_child(row)
            b.connect("clicked", lambda _b, p=page: self.go(p))
            shortcuts.append(b)
        content.append(shortcuts)

        row = hbox(14, homogeneous=True)
        lcard = card(spacing=8)
        lcard.append(lbl("ÚLTIMO GESTO", "section-title"))
        lrow = hbox(14)
        self.last_glyph = GestureGlyph("swipe3_left", 128, 86)
        lrow.append(self.last_glyph)
        linfo = vbox(3, valign=Gtk.Align.CENTER, hexpand=True)
        self.last_title = lbl("Nenhum ainda", "bold", wrap=True)
        self.last_action = lbl("Experimente deslizar três dedos", "muted", "small", wrap=True)
        linfo.append(self.last_title)
        linfo.append(self.last_action)
        lrow.append(linfo)
        lcard.append(lrow)
        row.append(lcard)

        hist = card(spacing=8)
        hist.append(lbl("ATIVIDADE RECENTE", "section-title"))
        self.history_box = vbox(0)
        self.history_box.append(lbl("Os gestos aparecem aqui enquanto esta janela está aberta.", "muted", "small",
                                    wrap=True))
        hist.append(self.history_box)
        row.append(hist)
        content.append(row)
        return scroller

    def _on_pressure(self, ratio):
        for meter in self.pressure_meters:
            meter.set_value(ratio)

    def _on_service_toggle(self, value):
        if self._updating:
            return
        if not service.installed():
            self.toast("O serviço não está instalado — rode ./install.sh")
            return
        service.set_active(value)
        GLib.timeout_add(700, self._refresh_status)

    def _on_autostart_toggle(self, value):
        if self._updating or not service.installed():
            return
        service.set_enabled(value)

    def _alert_action(self):
        if self._alert_kind == "start":
            service.set_active(True)
            GLib.timeout_add(700, self._refresh_status)
        elif self._alert_kind == "error":
            self.get_application().activate_action("logs", None)
        elif self._alert_kind == "install":
            self.toast(f"Abra um terminal e rode: cd {ROOT} && ./install.sh", 6)

    def _refresh_status(self):
        st = config.read_status() or {}
        installed = service.installed()
        running = installed and service.active()
        self._updating = True
        try:
            self.sw_active.set_active(running)
            self.sw_boot.set_active(installed and service.enabled())
            self.sw_boot.set_sensitive(installed)
        finally:
            self._updating = False

        daemon_conn = bool(running and st.get("connected"))
        connected = daemon_conn or self.visualizer.device is not None
        name = (st.get("device") if daemon_conn else None) or self.visualizer.device_name
        self.dev_name.set_label(name or "Magic Trackpad")
        self.dev_state.set_label("● Conectado" if connected else "○ Desconectado")
        reader = self.visualizer.reader
        if reader is not None:
            self.dev_size.set_label(f"Área de {reader.x.span / reader.x.resolution:.0f} × "
                                    f"{reader.y.span / reader.y.resolution:.0f} mm")
        else:
            self.dev_size.set_label("" if connected else "Ligue-o pelo Bluetooth ou cabo")
        battery = st.get("battery") if daemon_conn else None
        if battery is None and self.visualizer.device is not None:
            battery = dev.battery_level(self.visualizer.device)
        cable = bool(self.visualizer.device is not None and self.visualizer.device.bus == 0x03)
        self.battery.set_level(*(battery if battery else (None, False)), cable=cable and not battery)
        short_name = (name or "Magic Trackpad").replace("Apple Inc. ", "")
        self.top_name.set_label(short_name)
        if battery:
            self.top_battery.set_label(f"{battery[0]}%")
        elif cable and connected:
            self.top_battery.set_label("⚡ cabo")
        self.top_battery.set_visible(bool(connected and (battery or cable)))

        for k in ("on", "warn"):
            self.status_dot.remove_css_class(k)
        if running and connected:
            self.status_dot.add_css_class("on")
            self.status_text.set_label("Gestos ativos")
        elif running:
            self.status_dot.add_css_class("warn")
            self.status_text.set_label("Aguardando trackpad")
        else:
            self.status_text.set_label("Gestos desligados")

        error = st.get("error") if running else None
        if not installed:
            self._show_alert("install", "O serviço de gestos ainda não foi instalado.", "Como instalar")
        elif error:
            self._show_alert("error", error, "Ver registros")
        elif not running:
            self._show_alert("start", "Os gestos estão desligados.", "Ligar agora")
        else:
            self.alert.set_visible(False)

        stamp = st.get("last_time")
        if running and st.get("last_gesture") and stamp:
            if self._last_seen is None:
                self._last_seen = stamp
                self._show_last(st["last_gesture"], st.get("last_action"), stamp, announce=False)
            elif stamp > self._last_seen:
                self._last_seen = stamp
                self._show_last(st["last_gesture"], st.get("last_action"), stamp, announce=True)
        return True

    def _show_alert(self, kind, text, button):
        self._alert_kind = kind
        self.alert_text.set_label(text)
        self.alert_btn.set_label(button)
        self.alert.set_visible(True)

    def _show_last(self, gesture, action, stamp, announce):
        self.last_glyph.set_gesture(gesture, self._glyph_fingers(gesture))
        self.last_title.set_label(labels.short(gesture))
        self.last_action.set_label(f"→ {action}")
        if not announce:
            return
        self.last_glyph.pulse()
        self.toast(f"✦  {labels.title(gesture)}  →  {action}")
        entry = self.cards.get(gesture)
        if entry:
            button = entry[0]
            button.add_css_class("pulse")
            self._stage_show(gesture)
            GLib.timeout_add(1400, lambda: button.remove_css_class("pulse") or False)
        self.history.insert(0, (gesture, action, stamp))
        del self.history[6:]
        child = self.history_box.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            self.history_box.remove(child)
            child = nxt
        for g, a, ts in self.history:
            r = hbox(12, "history-row")
            r.append(lbl(time.strftime("%H:%M:%S", time.localtime(ts)), "muted", "small"))
            r.append(lbl(labels.short(g), "bold", hexpand=True))
            r.append(lbl(a or "", "action-chip"))
            self.history_box.append(r)

    # --- página: gestos ----------------------------------------------------
    def _page_gestures(self):
        content = vbox(18, margin_top=8, margin_bottom=28, margin_start=34, margin_end=34)
        head = hbox(16)
        titles = vbox(4, hexpand=True)
        titles.append(lbl("Gestos", "page-title"))
        titles.append(lbl("Passe o mouse sobre um gesto para vê-lo no trackpad; clique para escolher a ação.",
                          "page-sub", wrap=True))
        head.append(titles)
        content.append(head)

        self.group_bar = hbox(2, "segmented", "group-bar", halign=Gtk.Align.CENTER)
        self.group_buttons = {}
        first = None
        for key, text in GROUPS:
            b = Gtk.ToggleButton(label=text)
            if first is None:
                first = b
                b.set_active(True)
            else:
                b.set_group(first)
            b.connect("toggled", lambda btn, k=key: btn.get_active() and self._set_group(k))
            self.group_buttons[key] = b
            self.group_bar.append(b)
        content.append(self.group_bar)

        # Palco: trackpad grande no centro e os gestos em volta, na direção do movimento.
        self.stage = Gtk.Grid(column_spacing=0, row_spacing=0, halign=Gtk.Align.CENTER,
                              valign=Gtk.Align.CENTER, vexpand=True)
        self.stage.add_css_class("stage")
        pad = vbox(0, "stage-pad")
        self.stage_glyph = GestureGlyph("swipe3_up", 380, 250)
        self.stage_glyph.set_hover(True)
        pad.append(self.stage_glyph)
        self.stage_caption = lbl("", "stage-caption", xalign=0.5)
        pad.append(self.stage_caption)
        self.stage.attach(pad, 1, 1, 1, 1)
        self.stage_note = lbl("", "muted", "small", xalign=0.5, wrap=True, max_width_chars=60)
        content.append(self.stage)
        content.append(self.stage_note)
        self._build_stage()
        return Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=content, vexpand=True)

    def _stage_map(self, group):
        """Gestos de cada grupo, já considerando o arrasto com 3 dedos (que os empurra para 4)."""
        if group in ("3", "4"):
            tfd = self.cfg["features"].get("three_finger_drag")
            if group == "3":
                prefix = None if tfd else "swipe3"
            else:
                prefix = "swipe3" if tfd else "swipe4"
            if prefix is None:
                return {"bottom": "three_finger_drag"}
            return {"top": f"{prefix}_up", "bottom": f"{prefix}_down",
                    "left": f"{prefix}_left", "right": f"{prefix}_right"}
        return STAGE[group]

    def _set_group(self, group):
        self.current_group = group
        btn = self.group_buttons.get(group)
        if btn and not btn.get_active():
            btn.set_active(True)
        self._build_stage()

    def _build_stage(self):
        for name in list(self.cards):
            button = self.cards.pop(name)[0]
            holder = button.get_parent()
            if holder is not None and holder.get_parent() is self.stage:
                self.stage.remove(holder)
        mapping = self._stage_map(self.current_group)
        for slot, name in mapping.items():
            col, row = SLOTS[slot]
            self.stage.attach(self._callout(name, slot), col, row, 1, 1)
        notes = {
            "3": "Com o arrasto de três dedos ligado, três dedos arrastam e os deslizes passam para quatro."
                 if self.cfg["features"].get("three_finger_drag") else
                 "Deslizes curtos e rápidos também contam: disparam quando você solta os dedos.",
            "4": "Com o arrasto de três dedos ligado, estes são os gestos que no macOS seriam de três dedos."
                 if self.cfg["features"].get("three_finger_drag") else "",
            "pinch": "No centro, a pinça de zoom com dois dedos; nos cantos, pinças de três dedos e giro.",
            "two": "Movimentos rápidos para os lados navegam entre páginas; da borda direita abre as notificações.",
            "special": "Recursos que mudam como o trackpad funciona.",
        }
        self.stage_note.set_label(notes.get(self.current_group, ""))
        self.stage_note.set_visible(bool(self.stage_note.get_label()))
        self._stage_default = next(iter(mapping.values()))
        self._stage_show(self._stage_default)
        self._refresh_cards()

    def _stage_show(self, name):
        self.stage_glyph.set_gesture(name, self._glyph_fingers(name))
        self.stage_caption.set_label(self._gesture_titles(name)[0])

    def _gesture_titles(self, name):
        title, sub = EXTRA_TITLES.get(name, labels.GESTURES.get(name, (name, "")))
        if name.startswith("swipe3") and self.cfg["features"].get("three_finger_drag"):
            sub = sub.replace("Três", "Quatro")
        return title, sub

    def _callout(self, name, slot):
        """Etiqueta de um gesto ligada ao trackpad por um fio, como um ponto de destaque."""
        button = Gtk.Button(css_classes=["callout"])
        box = vbox(4)
        top = hbox(8)
        dot = Gtk.Box(valign=Gtk.Align.CENTER, css_classes=["callout-dot"])
        top.append(dot)
        top.append(lbl(self._gesture_titles(name)[0], "callout-title", wrap=True, max_width_chars=18,
                       hexpand=True))
        box.append(top)
        sub = lbl("", "muted", "small")
        box.append(sub)
        chip = lbl("", "action-chip", halign=Gtk.Align.START, margin_top=2,
                   ellipsize=Pango.EllipsizeMode.END, max_width_chars=20)
        box.append(chip)
        button.set_child(box)
        button.set_size_request(196, -1)
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda *_: self._stage_show(name))
        motion.connect("leave", lambda *_: self._stage_show(self.drawer_gesture or self._stage_default))
        button.add_controller(motion)
        button.connect("clicked", lambda *_: (self._stage_show(name), self.open_drawer(name)))
        self.cards[name] = (button, None, sub, chip)

        # O fio aponta para o trackpad (centro da grade).
        horizontal = slot in ("left", "right")
        holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if horizontal else Gtk.Orientation.VERTICAL,
                         spacing=0)
        if slot in ("left", "right", "top", "bottom"):
            wire = Gtk.Box(css_classes=["wire", "wire-h" if horizontal else "wire-v"])
            wire.set_halign(Gtk.Align.CENTER if not horizontal else Gtk.Align.FILL)
            wire.set_valign(Gtk.Align.CENTER if horizontal else Gtk.Align.FILL)
            first, second = (button, wire) if slot in ("left", "top") else (wire, button)
            holder.append(first)
            holder.append(second)
        else:
            holder.append(button)
        aligns = {
            "left": (Gtk.Align.END, Gtk.Align.CENTER), "right": (Gtk.Align.START, Gtk.Align.CENTER),
            "top": (Gtk.Align.CENTER, Gtk.Align.END), "bottom": (Gtk.Align.CENTER, Gtk.Align.START),
            "tl": (Gtk.Align.END, Gtk.Align.END), "tr": (Gtk.Align.START, Gtk.Align.END),
            "bl": (Gtk.Align.END, Gtk.Align.START), "br": (Gtk.Align.START, Gtk.Align.START),
        }
        holder.set_halign(aligns[slot][0])
        holder.set_valign(aligns[slot][1])
        holder.set_margin_top(6)
        holder.set_margin_bottom(6)
        return holder

    def _glyph_fingers(self, name):
        if name.startswith("swipe3") and self.cfg["features"].get("three_finger_drag"):
            return 4
        return None

    def _refresh_cards(self):
        for name, (button, _glyph, sub, chip) in self.cards.items():
            sub.set_label(self._gesture_titles(name)[1])
            for c in ("none", "off"):
                chip.remove_css_class(c)
            button.remove_css_class("disabled-card")
            gate = FEATURE_GATE.get(name)
            if gate and not self.cfg["features"].get(gate):
                chip.set_label("Desligado")
                chip.add_css_class("off")
            elif name in SPECIAL:
                chip.set_label(SPECIAL[name])
            else:
                entry = self.cfg["gestures"].get(name, {"action": "none"})
                action = actions.get(entry.get("action"))
                if action.id == "none":
                    chip.set_label("Sem ação")
                    chip.add_css_class("none")
                elif action.needs_arg and entry.get("arg"):
                    chip.set_label(f"{'⌨' if action.needs_arg == 'keys' else '›_'} {entry['arg']}")
                else:
                    chip.set_label(action.label)
            (button.add_css_class if name == self.drawer_gesture else button.remove_css_class)("selected")

    # --- gaveta lateral ----------------------------------------------------
    def _build_drawer(self, overlay):
        scrim = Gtk.Box(hexpand=True, vexpand=True)
        scrim.add_css_class("scrim")
        click = Gtk.GestureClick()
        click.connect("released", lambda *_: self.close_drawer())
        scrim.add_controller(click)
        self.scrim_rev = Gtk.Revealer(child=scrim, transition_type=Gtk.RevealerTransitionType.CROSSFADE,
                                      transition_duration=220, can_target=False)
        overlay.add_overlay(self.scrim_rev)

        self.drawer = vbox(14, "drawer")
        self.drawer.set_size_request(420, -1)
        self.drawer_rev = Gtk.Revealer(child=self.drawer, halign=Gtk.Align.END, vexpand=True,
                                       transition_type=Gtk.RevealerTransitionType.SLIDE_LEFT,
                                       transition_duration=260)
        overlay.add_overlay(self.drawer_rev)
        esc = Gtk.EventControllerKey()
        esc.connect("key-pressed", lambda _c, kv, *_: kv == Gdk.KEY_Escape and self.close_drawer())
        self.add_controller(esc)

    def close_drawer(self):
        if self.drawer_gesture is None:
            return False
        self.drawer_gesture = None
        self.drawer_rev.set_reveal_child(False)
        self.scrim_rev.set_reveal_child(False)
        self.scrim_rev.set_can_target(False)
        if self.drawer_meter in self.pressure_meters:
            self.pressure_meters.remove(self.drawer_meter)
        self.drawer_meter = None
        self._refresh_cards()
        return True

    def open_drawer(self, name):
        if self.drawer_meter in self.pressure_meters:
            self.pressure_meters.remove(self.drawer_meter)
        self.drawer_meter = None
        self.drawer_gesture = name
        child = self.drawer.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            self.drawer.remove(child)
            child = nxt
        # Gaveta reconstruída: descarta toggles de funções que pertenciam a ela.
        for feature, widgets in self.feature_widgets.items():
            self.feature_widgets[feature] = [w for w in widgets if w.get_root() is not None]

        top = hbox(10)
        glyph = GestureGlyph(name, 190, 124, self._glyph_fingers(name))
        glyph.set_hover(True)
        top.append(glyph)
        top.append(Gtk.Box(hexpand=True))
        close = Gtk.Button(icon_name="window-close-symbolic", css_classes=["circle-btn"], valign=Gtk.Align.START)
        close.connect("clicked", lambda *_: self.close_drawer())
        top.append(close)
        self.drawer.append(top)
        title, sub = EXTRA_TITLES.get(name, labels.GESTURES.get(name, (name, "")))
        if name.startswith("swipe3") and self.cfg["features"].get("three_finger_drag"):
            sub = sub.replace("Três", "Quatro")
        self.drawer.append(lbl(title, "drawer-title", wrap=True))
        self.drawer.append(lbl(sub, "muted"))

        gate = FEATURE_GATE.get(name)
        if gate:
            line, sw = switch_line("Gesto ativado", None, False, None)
            self._feature_toggle(gate, sw)
            self.drawer.append(line)

        t = self.cfg["tuning"]
        if name == "pinch2_zoom":
            self.drawer.append(lbl("Afaste os dedos para aumentar e junte para diminuir. Funciona em navegadores, "
                                   "imagens, PDFs e na maioria dos apps (equivale a Ctrl + roda do mouse).",
                                   "muted", "small", wrap=True))
            self.drawer.append(slider("Sensibilidade", None, 0.3, 3.0, 0.1, t["zoom_sensitivity"],
                                      lambda v: self._set("tuning", "zoom_sensitivity", v), lambda v: f"{v:.1f}×"))
        elif name == "three_finger_drag":
            self.drawer.append(lbl("Recurso de acessibilidade do macOS: arraste janelas e selecione texto com "
                                   "três dedos, sem clicar. Os gestos de três dedos passam a usar quatro.",
                                   "muted", "small", wrap=True))
            self.drawer.append(slider("Velocidade do arrasto", None, 0.3, 3.0, 0.1, t["drag_speed"],
                                      lambda v: self._set("tuning", "drag_speed", v), lambda v: f"{v:.1f}×"))
            self.drawer.append(slider("Tempo para soltar", "O item continua “preso” um instante após levantar os dedos",
                                      0, 1500, 50, t["drag_release_delay_ms"],
                                      lambda v: self._set("tuning", "drag_release_delay_ms", int(v)),
                                      lambda v: f"{int(v)} ms"))
        else:
            if name == "force_click":
                self.drawer.append(slider("Força necessária", None, 0.15, 1.0, 0.01, t["force_threshold"],
                                          self._on_force_threshold, lambda v: f"{int(v * 100)}%"))
                meter = PressureMeter()
                meter.set_threshold(t["force_threshold"])
                self.drawer_meter = meter
                self.pressure_meters.append(meter)
                self.drawer.append(meter)
                self.drawer.append(lbl("Pressione o trackpad: a linha branca é o limite.", "muted", "small"))
            self.drawer.append(self._action_picker(name))

        self.drawer_rev.set_reveal_child(True)
        self.scrim_rev.set_reveal_child(True)
        self.scrim_rev.set_can_target(True)
        self._refresh_cards()

    def _on_force_threshold(self, v):
        self._set("tuning", "force_threshold", v)
        for m in self.pressure_meters:
            m.set_threshold(v)

    def _action_picker(self, name):
        box = vbox(8, vexpand=True)
        box.append(lbl("AÇÃO", "section-title"))
        search = Gtk.SearchEntry(placeholder_text="Buscar ação…", css_classes=["ut-entry"])
        box.append(search)

        entry = self.cfg["gestures"].setdefault(name, {"action": "none", "arg": ""})
        arg_box = vbox(6)
        arg_entry = Gtk.Entry(css_classes=["ut-entry"], hexpand=True)
        arg_entry.set_text(entry.get("arg", ""))
        rec = Gtk.Button(icon_name="media-record-symbolic", css_classes=["circle-btn"],
                         tooltip_text="Gravar atalho")
        arg_row = hbox(8)
        arg_row.append(arg_entry)
        arg_row.append(rec)
        arg_title = lbl("", "bold", "small")
        arg_box.append(arg_title)
        arg_box.append(arg_row)

        list_box = vbox(2)
        buttons = {}
        headers = []
        last_cat = None
        for a in actions.ACTIONS:
            if a.category != last_cat:
                last_cat = a.category
                h = lbl((a.category or "Geral").upper(), "category-label")
                h.cat = a.category
                headers.append(h)
                list_box.append(h)
            b = Gtk.Button(css_classes=["action-item"])
            row = hbox(8)
            row.append(lbl(a.label, hexpand=True))
            check = Gtk.Image.new_from_icon_name("object-select-symbolic")
            row.append(check)
            b.set_child(row)
            b.check = check
            b.cat = a.category
            b.connect("clicked", lambda _b, aid=a.id: choose(aid))
            buttons[a.id] = b
            list_box.append(b)

        def refresh():
            cur = self.cfg["gestures"][name]["action"]
            for aid, b in buttons.items():
                on = aid == cur
                (b.add_css_class if on else b.remove_css_class)("current")
                b.check.set_visible(on)
            action = actions.get(cur)
            arg_box.set_visible(action.needs_arg is not None)
            rec.set_visible(action.needs_arg == "keys")
            arg_title.set_label("Atalho de teclado (ex.: ctrl+alt+t)" if action.needs_arg == "keys"
                                else "Comando (ex.: gnome-terminal)")
            text = arg_entry.get_text().strip()
            bad = action.needs_arg == "keys" and text and not keys.is_valid_combo(text)
            (arg_entry.add_css_class if bad else arg_entry.remove_css_class)("error")

        def choose(aid):
            self.cfg["gestures"][name] = {"action": aid, "arg": arg_entry.get_text()}
            self._save_soon()
            refresh()
            self._refresh_cards()
            if actions.get(aid).needs_arg:
                arg_entry.grab_focus()

        def on_arg(*_):
            self.cfg["gestures"][name]["arg"] = arg_entry.get_text()
            self._save_soon()
            refresh()
            self._refresh_cards()

        def on_search(*_):
            q = search.get_text().strip().lower()
            visible_cats = set()
            for aid, b in buttons.items():
                show = not q or q in actions.get(aid).label.lower() or q in (b.cat or "").lower()
                b.set_visible(show)
                if show:
                    visible_cats.add(b.cat)
            for h in headers:
                h.set_visible(h.cat in visible_cats)

        arg_entry.connect("changed", on_arg)
        rec.connect("clicked", lambda *_: ShortcutRecorder(self, arg_entry.set_text).present())
        search.connect("search-changed", on_search)
        refresh()
        box.append(arg_box)
        box.append(Gtk.ScrolledWindow(child=list_box, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        return box

    # --- página: apontar e rolar -------------------------------------------
    def _speed_hero(self, title, desc, value, lo, hi, on_change, fmt, marks):
        """Bloco grande de velocidade: número em destaque e régua larga."""
        box = card("card-hero", spacing=10)
        top = hbox(12)
        t = vbox(2, hexpand=True)
        t.append(lbl(title, "card-title"))
        t.append(lbl(desc, "muted", "small", wrap=True))
        top.append(t)
        big = lbl(fmt(value), "big-number", valign=Gtk.Align.CENTER)
        top.append(big)
        box.append(top)
        adj = Gtk.Adjustment(value=value, lower=lo, upper=hi, step_increment=(hi - lo) / 40,
                             page_increment=(hi - lo) / 8)
        sc = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=adj, draw_value=False, hexpand=True)
        sc.add_css_class("hero-scale")
        for mv, ml in marks:
            sc.add_mark(mv, Gtk.PositionType.BOTTOM, ml)

        def changed(a):
            v = round(a.get_value(), 3)
            big.set_label(fmt(v))
            on_change(v)
        adj.connect("value-changed", changed)
        box.append(sc)
        box.adjustment = adj
        return box

    def _page_pointer(self):
        scroller, content = page_scaffold("Apontar e rolar", "Velocidade do cursor, rolagem e zoom.")
        t = self.cfg["tuning"]
        ts = self.touchpad
        if ts:
            pct = lambda v: f"{int(round((v + 1) * 50))}%"  # noqa: E731
            hero = None if not self._has_key("speed") else self._speed_hero(
                "Velocidade do ponteiro", "Quanto o cursor anda para cada movimento do dedo no trackpad.",
                ts.get_double("speed"), -1.0, 1.0, lambda v: ts.set_double("speed", v), pct,
                [(-1, "Lenta"), (0, "Padrão"), (1, "Rápida")])
            if hero is not None:
                content.append(hero)
            pc = card(spacing=16)
            if ts.props.settings_schema.has_key("accel-profile"):
                pc.append(option_line("Aceleração", "“Adaptativa”: movimentos rápidos levam o cursor mais longe, "
                                                    "como no macOS. “Linear”: sempre a mesma velocidade.",
                                      segmented([("default", "Padrão"), ("adaptive", "Adaptativa"),
                                                 ("flat", "Linear")],
                                                ts.get_string("accel-profile"),
                                                lambda v: ts.set_string("accel-profile", v))))
            pc.append(Gtk.Separator(css_classes=["divider"]))
            pc.append(slider("Velocidade do arrasto com três dedos",
                             "Multiplica o movimento enquanto você arrasta algo com três dedos",
                             0.3, 3.0, 0.1, t["drag_speed"],
                             lambda v: self._set("tuning", "drag_speed", v), lambda v: f"{v:.1f}×"))
            content.append(pc)
        else:
            content.append(card(title="Velocidade do ponteiro",
                                subtitle="As preferências de touchpad do GNOME não foram encontradas neste sistema."))

        content.append(section("Rolagem"))
        tiles = [
            self._gsettings_tile("natural-scroll", "Rolagem natural", "O conteúdo segue os dedos, como no macOS",
                                 "view-continuous-symbolic"),
            self._gsettings_tile("two-finger-scrolling-enabled", "Rolar com dois dedos", "O jeito padrão de rolar",
                                 "input-touchpad-symbolic"),
            self._gsettings_tile("edge-scrolling-enabled", "Rolar pela borda", "Um dedo na borda direita rola",
                                 "format-justify-right-symbolic"),
            self._feature_toggle("inertia", Tile("Inércia", "A página continua rolando e desacelera",
                                                 "media-playlist-repeat-symbolic", False)),
            self._feature_toggle("pinch_zoom", Tile("Pinça para zoom", "Afaste ou junte dois dedos",
                                                    "zoom-in-symbolic", False)),
            self._feature_toggle("page_swipe", Tile("Voltar e avançar", "Dois dedos rápidos para os lados",
                                                    "go-previous-symbolic", False)),
        ]
        content.append(tile_grid(*[x for x in tiles if x]))

        row = hbox(14, homogeneous=True)
        ic = card(spacing=12, title="Inércia",
                  subtitle="Experimental: alguns apps, como o Firefox, já têm inércia própria.")
        ic.append(slider("Intensidade", None, 0.2, 3.0, 0.1, t["inertia_strength"],
                         lambda v: self._set("tuning", "inertia_strength", v), lambda v: f"{v:.1f}×"))
        ic.append(slider("Duração", "Quanto tempo a rolagem continua", 1.0, 8.0, 0.25, 9.0 - t["inertia_friction"],
                         lambda v: self._set("tuning", "inertia_friction", round(9.0 - v, 2)),
                         lambda v: f"{v:.1f}", marks=[(1.0, "Curta"), (8.0, "Longa")]))
        row.append(ic)
        zc = card(spacing=12, title="Zoom", subtitle="Equivale a Ctrl + roda do mouse.")
        zc.append(slider("Sensibilidade da pinça", "Quanto zoom cada movimento de pinça faz", 0.3, 3.0, 0.1,
                         t["zoom_sensitivity"], lambda v: self._set("tuning", "zoom_sensitivity", v),
                         lambda v: f"{v:.1f}×"))
        row.append(zc)
        content.append(row)
        return scroller

    # --- página: toque e clique --------------------------------------------
    def _page_touch(self):
        scroller, content = page_scaffold("Toque e clique", "Como o trackpad responde aos seus toques e cliques.")
        content.append(section("Toque"))
        tiles = [
            self._gsettings_tile("tap-to-click", "Tocar para clicar", "Um toque leve conta como clique",
                                 "input-touchpad-symbolic"),
            self._gsettings_tile("tap-and-drag", "Tocar e arrastar", "Toque duas vezes e segure para arrastar",
                                 "object-move-symbolic"),
            self._gsettings_tile("tap-and-drag-lock", "Trava de arrasto", "O arrasto continua se levantar o dedo",
                                 "changes-prevent-symbolic"),
            self._gsettings_tile("disable-while-typing", "Pausar ao digitar", "Evita toques acidentais",
                                 "input-keyboard-symbolic"),
            self._feature_toggle("three_finger_drag", Tile("Arrastar com três dedos", "Mover janelas sem clicar",
                                                           "view-paged-symbolic", False)),
            self._feature_toggle("force_click", Tile("Force Click", "Clique firme dispara uma ação",
                                                     "input-mouse-symbolic", False)),
        ]
        content.append(tile_grid(*[x for x in tiles if x]))

        t = self.cfg["tuning"]
        if self.touchpad:
            ts = self.touchpad
            content.append(section("Clique"))
            pc = card(spacing=18)
            if self._has_key("click-method"):
                pc.append(option_line("Clique secundário", None,
                                  segmented([("fingers", "Dois dedos"), ("areas", "Canto inferior"),
                                             ("default", "Padrão")],
                                            ts.get_string("click-method"), lambda v: ts.set_string("click-method", v))))
            if self._has_key("left-handed"):
                pc.append(option_line("Mão dominante", None,
                                  segmented([("mouse", "Igual ao mouse"), ("right", "Direita"), ("left", "Esquerda")],
                                            ts.get_string("left-handed"), lambda v: ts.set_string("left-handed", v))))
            content.append(pc)

        row = hbox(14, homogeneous=True)
        dc = card(spacing=12, title="Arrastar com três dedos",
                  subtitle="Levante os três dedos e recoloque-os a tempo para continuar o mesmo arrasto. "
                           "Se voltar com um ou dois dedos, o item é solto na hora.")
        dc.append(slider("Tempo para reposicionar", "Quanto o item espera depois que você levanta a mão",
                         0, 1500, 50, t["drag_release_delay_ms"],
                         lambda v: self._set("tuning", "drag_release_delay_ms", int(v)), lambda v: f"{int(v)} ms"))
        row.append(dc)
        fc = card(spacing=12, title="Force Click",
                  subtitle="Pressione o trackpad para calibrar: a linha branca é o limite.")
        fc.append(slider("Força necessária", None, 0.15, 1.0, 0.01, t["force_threshold"], self._on_force_threshold,
                         lambda v: f"{int(v * 100)}%"))
        meter = PressureMeter()
        meter.set_threshold(t["force_threshold"])
        self.pressure_meters.append(meter)
        fc.append(meter)
        row.append(fc)
        content.append(row)
        return scroller

    # --- página: ajustes ---------------------------------------------------
    def _page_settings(self):
        scroller, content = page_scaffold("Ajustes", "Sensibilidade fina, dispositivo e manutenção.")
        t = self.cfg["tuning"]
        content.append(section("Sensibilidade dos gestos"))
        sc = card(spacing=14, subtitle="Valores menores deixam os gestos mais fáceis de disparar.")
        for title, desc, lo, hi, step, key, fmt, scale in [
            ("Distância para deslizar", "Com três ou quatro dedos", 5, 60, 1, "swipe_threshold_mm",
             lambda v: f"{int(v)} mm", 1),
            ("Velocidade do deslize rápido", "Um deslize curto dispara ao soltar se for mais rápido que isso",
             10, 80, 5, "flick_speed_mm_s", lambda v: f"{int(v)} mm/s", 1),
            ("Distância para voltar/avançar", "Com dois dedos", 10, 80, 1, "page_swipe_threshold_mm",
             lambda v: f"{int(v)} mm", 1),
            ("Intensidade da pinça", "Quanto os dedos precisam se aproximar ou afastar", 5, 60, 1,
             "pinch_threshold", lambda v: f"{int(v)}%", 100),
            ("Ângulo para girar", None, 10, 120, 5, "rotate_threshold_deg", lambda v: f"{int(v)}°", 1),
            ("Largura da borda direita", "Faixa onde começa o gesto de borda", 3, 25, 1, "edge_size_pct",
             lambda v: f"{int(v)}%", 1),
        ]:
            sc.append(slider(title, desc, lo, hi, step, t[key] * scale,
                             lambda v, k=key, s=scale: self._set("tuning", k, round(v / s, 3)), fmt))
        content.append(sc)

        content.append(section("Dispositivo"))
        dc = card()
        line, _sw = switch_line("Usar também outros trackpads",
                                "Aplica os gestos ao touchpad do notebook quando o Magic Trackpad não estiver conectado",
                                self.cfg["device"]["any_touchpad"],
                                lambda v: self._set("device", "any_touchpad", v))
        dc.append(line)
        content.append(dc)

        content.append(section("Manutenção"))
        mc = card(spacing=12)
        row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=10, row_spacing=10,
                          max_children_per_line=4)
        for text, icon, cls, cb in [
            ("Abrir pasta de configuração", "folder-open-symbolic", "ghost", self._open_config_dir),
            ("Reiniciar o serviço", "view-refresh-symbolic", "ghost",
             lambda *_: (service.restart(), self.toast("Serviço reiniciado"))),
            ("Ver registros", "utilities-terminal-symbolic", "ghost",
             lambda *_: self.get_application().activate_action("logs", None)),
            ("Restaurar padrões", "edit-undo-symbolic", "danger", self._reset_defaults),
        ]:
            b = Gtk.Button(css_classes=[cls])
            bc = hbox(8)
            bc.append(Gtk.Image.new_from_icon_name(icon))
            bc.append(lbl(text))
            b.set_child(bc)
            b.connect("clicked", cb)
            row.append(b)
        mc.append(row)
        content.append(mc)

        about = card(spacing=10)
        ar = hbox(16)
        icon = Gtk.Image.new_from_icon_name(APP_ID)
        icon.set_pixel_size(64)
        ar.append(icon)
        info = vbox(2, valign=Gtk.Align.CENTER)
        info.append(lbl(f"utrackpad {__version__}", "card-title"))
        info.append(lbl("Gestos do Apple Magic Trackpad no Linux, no estilo do macOS.", "muted", "small"))
        info.append(lbl(f"Configuração: {config.CONFIG_FILE}", "muted", "small", selectable=True))
        ar.append(info)
        about.append(ar)
        content.append(about)
        return scroller

    def _open_config_dir(self, *_):
        os.makedirs(config.CONFIG_DIR, exist_ok=True)
        if not os.path.exists(config.CONFIG_FILE):
            config.save(self.cfg)
        Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(config.CONFIG_DIR), None)

    def _reset_defaults(self, *_):
        heading = "Restaurar padrões?"
        body = ("Todos os gestos e ajustes do utrackpad voltarão ao original. "
                "As preferências de ponteiro do sistema não mudam.")

        def on_response(_d, response):
            if response in ("reset", Gtk.ResponseType.OK):
                config.save(copy.deepcopy(config.DEFAULTS))
                self.get_application().rebuild_window()
            if not hasattr(Adw, "MessageDialog"):
                _d.destroy()

        if hasattr(Adw, "MessageDialog"):
            dialog = Adw.MessageDialog(transient_for=self, heading=heading, body=body)
            dialog.add_response("cancel", "Cancelar")
            dialog.add_response("reset", "Restaurar")
            dialog.set_response_appearance("reset", Adw.ResponseAppearance.DESTRUCTIVE)
        else:
            # libadwaita < 1.2 (Ubuntu 22.04): usa o diálogo do próprio GTK.
            dialog = Gtk.MessageDialog(transient_for=self, modal=True, text=heading, secondary_text=body,
                                       message_type=Gtk.MessageType.QUESTION,
                                       buttons=Gtk.ButtonsType.NONE)
            dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
            dialog.add_button("Restaurar", Gtk.ResponseType.OK).add_css_class("destructive-action")
        dialog.connect("response", on_response)
        dialog.present()


# --------------------------------------------------------------------------
# Aplicação
# --------------------------------------------------------------------------
# GLib < 2.74 (Ubuntu 22.04) não tem DEFAULT_FLAGS; o valor equivalente é FLAGS_NONE.
_DEFAULT_APP_FLAGS = getattr(Gio.ApplicationFlags, "DEFAULT_FLAGS", None) or Gio.ApplicationFlags.FLAGS_NONE


class UTrackpadApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=_DEFAULT_APP_FLAGS)
        self.window = None
        for name, cb in (("logs", self._logs), ("quit", lambda *_: self.quit())):
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", cb)
            self.add_action(act)
        self.set_accels_for_action("app.quit", ["<Control>q"])

    def do_startup(self):
        Adw.Application.do_startup(self)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        display = Gdk.Display.get_default()
        css = Gtk.CssProvider()
        css.load_from_path(os.path.join(HERE, "style.css"))
        Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        Gtk.IconTheme.get_for_display(display).add_search_path(os.path.join(ROOT, "data", "icons"))
        Gtk.Window.set_default_icon_name(APP_ID)

    def do_activate(self):
        if self.window is None:
            self.window = MainWindow(self)
        self.window.present()

    def rebuild_window(self):
        old = self.window
        if old and old._save_source:
            GLib.source_remove(old._save_source)
            old._save_source = None
        self.window = MainWindow(self)
        self.window.present()
        if old:
            old.destroy()
        self.window.toast("Padrões restaurados")

    def _logs(self, *_):
        win = Gtk.Window(transient_for=self.window, modal=True, default_width=860, default_height=540,
                         title="Registros do serviço")
        win.add_css_class("ut-dialog")
        view = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                            top_margin=16, bottom_margin=16, left_margin=16, right_margin=16)
        view.add_css_class("logview")
        view.get_buffer().set_text(service.logs() or "Sem registros.")
        win.set_child(Gtk.ScrolledWindow(child=view, vexpand=True))
        win.present()
        GLib.idle_add(lambda: view.scroll_to_iter(view.get_buffer().get_end_iter(), 0, False, 0, 1) and False)


def main(argv=None):
    app = UTrackpadApp()
    return app.run(argv if argv is not None else sys.argv)


if __name__ == "__main__":
    sys.exit(main())
