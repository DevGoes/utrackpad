"""Widgets desenhados à mão: fundo aurora, ilustrações de gestos, anel de bateria."""

import math

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import draw as D  # noqa: E402

# Ilustração de cada gesto: (tipo, dedos, parâmetro)
GLYPHS = {
    "swipe3_left": ("swipe", 3, "left"), "swipe3_right": ("swipe", 3, "right"),
    "swipe3_up": ("swipe", 3, "up"), "swipe3_down": ("swipe", 3, "down"),
    "swipe4_left": ("swipe", 4, "left"), "swipe4_right": ("swipe", 4, "right"),
    "swipe4_up": ("swipe", 4, "up"), "swipe4_down": ("swipe", 4, "down"),
    "pinch4_in": ("pinch", 4, "in"), "pinch4_out": ("pinch", 4, "out"),
    "pinch3_in": ("pinch", 3, "in"), "pinch3_out": ("pinch", 3, "out"),
    "pinch2_zoom": ("pinch", 2, "out"),
    "rotate_left": ("rotate", 2, -1), "rotate_right": ("rotate", 2, 1),
    "twofinger_left": ("swipe", 2, "left"), "twofinger_right": ("swipe", 2, "right"),
    "edge_right": ("edge", 2, "left"),
    "force_click": ("force", 1, None),
    "three_finger_drag": ("drag", 3, None),
    "tap": ("tap", 1, None),
}

DIRS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}


class Aurora(Gtk.Widget):
    """Fundo grafite com um brilho azul bem discreto no canto."""

    def __init__(self):
        super().__init__()
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_can_target(False)

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        snap.append_color(D.rgba((0.078, 0.082, 0.094)), D.rect(0, 0, w, h))
        for cx, cy, rx, ry, color, a in (
            (w * 0.85, h * 0.0, w * 0.55, h * 0.50, D.ACCENT, 0.06),
        ):
            snap.append_radial_gradient(D.rect(0, 0, w, h), D.point(cx, cy), rx, ry, 0.0, 1.0,
                                        D.stops((0.0, D.rgba(color, a)), (1.0, D.rgba(color, 0.0))))


class GestureGlyph(Gtk.Widget):
    """Mini trackpad com dedos animados mostrando o gesto."""

    def __init__(self, gesture, width=136, height=92, fingers_override=None):
        super().__init__()
        self.gesture = gesture
        self.fingers_override = fingers_override
        self.set_size_request(width, height)
        self.set_can_target(False)
        self._tick = None
        self._t0 = 0
        self._hover = False
        self._until = 0
        self.phase = None

    def set_gesture(self, gesture, fingers_override=None):
        self.gesture = gesture
        self.fingers_override = fingers_override
        self.queue_draw()

    def set_hover(self, hover):
        self._hover = hover
        if hover:
            self._start()

    def pulse(self, seconds=2.4):
        self._until = GLib.get_monotonic_time() + int(seconds * 1e6)
        self._start()

    def _start(self):
        if self._tick is None:
            self._t0 = GLib.get_monotonic_time()
            self._tick = self.add_tick_callback(self._on_tick)

    def _on_tick(self, _w, clock):
        now = GLib.get_monotonic_time()
        if not self._hover and now > self._until:
            self._tick = None
            self.phase = None
            self.queue_draw()
            return False
        self.phase = ((now - self._t0) / 1e6 / 1.5) % 1.0
        self.queue_draw()
        return True

    # --- desenho -----------------------------------------------------------
    def do_snapshot(self, snap):
        W, H = self.get_width(), self.get_height()
        spec = GLYPHS.get(self.gesture, ("tap", 1, None))
        kind, n, arg = spec
        if self.fingers_override:
            n = self.fingers_override
        pw, ph = W * 0.9, H * 0.9
        px, py = (W - pw) / 2, (H - ph) / 2
        rad = min(pw, ph) * 0.14
        pad = D.rrect(px, py, pw, ph, rad)
        snap.push_rounded_clip(pad)
        snap.append_linear_gradient(D.rect(px, py, pw, ph), D.point(px, py), D.point(px + pw, py + ph),
                                    D.stops((0.0, D.rgba((1, 1, 1), 0.07)), (1.0, D.rgba((1, 1, 1), 0.02))))
        snap.pop()
        snap.append_border(pad, [1.0] * 4, [D.rgba((1, 1, 1), 0.12)] * 4)

        cx, cy = px + pw / 2, py + ph / 2
        r = min(pw, ph) * 0.075
        animated = self.phase is not None
        ph_ = self.phase if animated else 0.5
        e = D.ease(min(1.0, ph_ / 0.8))
        alpha = math.sin(math.pi * min(1.0, ph_ / 0.8)) if animated else 1.0
        alpha = max(0.0, min(1.0, alpha * 1.4)) if animated else 1.0
        track = D.rgba(D.ACCENT, 0.55)

        if kind == "swipe":
            dx, dy = DIRS[arg]
            travel = (pw if dx else ph) * (0.42 if dx else 0.46)
            spacing = r * 2.7
            offs = [(i - (n - 1) / 2) * spacing for i in range(n)]
            # seta ao lado dos dedos
            if dx:
                ay = cy + r * 3.2
                D.arrow(snap, cx - dx * travel * 0.45, ay, cx + dx * travel * 0.45, ay, track, 2.0, 6)
            else:
                ax = cx + (offs[-1] + r * 3.0)
                D.arrow(snap, ax, cy - dy * travel * 0.4, ax, cy + dy * travel * 0.4, track, 2.0, 6)
            for i, o in enumerate(offs):
                lift = r * 0.6 if (n >= 3 and 0 < i < n - 1) else 0.0
                if dx:
                    x, y = cx + o + dx * (e - 0.5) * travel, cy - r * 0.8 - lift
                else:
                    x, y = cx + o - r * 1.2, cy + dy * (e - 0.5) * travel - lift
                D.glow_dot(snap, x, y, r, alpha=alpha)

        elif kind == "pinch":
            R1 = min(pw, ph) * 0.34
            R0 = R1 * 0.38
            if n == 4:
                angles = [-140, -95, -50, 90]
            elif n == 3:
                angles = [-90, 30, 150]
            else:
                angles = [-135, 45]
            start, end = (R1, R0) if arg == "in" else (R0, R1)
            R = start + (end - start) * e
            for a in angles:
                ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
                D.arrow(snap, cx + ca * start * 1.0, cy + sa * start * 0.8,
                        cx + ca * end * 1.0, cy + sa * end * 0.8, D.rgba(D.ACCENT, 0.35), 1.6, 5)
            for idx, a in enumerate(angles):
                ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
                rr = r * (1.25 if n == 4 and idx == 3 else 1.0)
                D.glow_dot(snap, cx + ca * R, cy + sa * R * 0.8, rr, alpha=alpha)

        elif kind == "rotate":
            R = min(pw, ph) * 0.3
            sweep = 70 * arg
            D.arc(snap, cx, cy, R * 1.25, -90 - sweep / 2, sweep, D.rgba(D.ACCENT, 0.45), 2.0)
            a_end = math.radians(-90 + sweep / 2)
            ex, ey = cx + R * 1.25 * math.cos(a_end), cy + R * 1.25 * math.sin(a_end)
            tx, ty = -math.sin(a_end) * arg, math.cos(a_end) * arg
            D.arrow(snap, ex - tx * 6, ey - ty * 6, ex, ey, D.rgba(D.ACCENT, 0.45), 2.0, 6)
            rot = math.radians(-45 + (e - 0.5) * sweep)
            for k in (0, math.pi):
                D.glow_dot(snap, cx + R * math.cos(rot + k), cy + R * math.sin(rot + k), r, alpha=alpha)

        elif kind == "edge":
            snap.append_linear_gradient(D.rect(px + pw - 8, py + 6, 6, ph - 12), D.point(0, py),
                                        D.point(0, py + ph),
                                        D.stops((0, D.rgba(D.ACCENT_HI, 0.0)), (0.5, D.rgba(D.ACCENT_HI, 0.9)),
                                                (1, D.rgba(D.ACCENT_HI, 0.0))))
            travel = pw * 0.45
            x = px + pw - r * 1.8 - e * travel
            D.arrow(snap, px + pw - r * 2, cy + r * 3.6, px + pw - r * 2 - travel, cy + r * 3.6, track, 2.0, 6)
            for o in (-1.4, 1.4):
                D.glow_dot(snap, x, cy + o * r - r * 0.8, r, alpha=alpha)

        elif kind == "force":
            rings = [ph_] if animated else [0.35, 0.7]
            for rp in rings:
                D.arc(snap, cx, cy, r * (1.4 + rp * 2.6), 0, 360, D.rgba(D.ACCENT_DEEP, 0.8 * (1 - rp)), 2.0)
            D.glow_dot(snap, cx, cy, r * 1.3, alpha=1.0)

        elif kind == "drag":
            travel = pw * 0.35
            win_w, win_h = pw * 0.26, ph * 0.3
            ox = (e - 0.5) * travel
            wx, wy = cx - win_w / 2 + ox, cy - ph * 0.28
            box = D.rrect(wx, wy, win_w, win_h, 4)
            snap.append_border(box, [1.5] * 4, [D.rgba(D.ACCENT, 0.7)] * 4)
            for i in range(3):
                D.glow_dot(snap, cx + (i - 1) * r * 2.6 + ox, cy + r * 1.8, r, alpha=1.0)

        else:  # tap
            D.glow_dot(snap, cx, cy, r * 1.2)


class BatteryRing(Gtk.Widget):
    def __init__(self, size=132):
        super().__init__()
        self.set_size_request(size, size)
        self.level = None
        self.charging = False
        self.cable = False

    def set_level(self, level, charging=False, cable=False):
        if (level, charging, cable) != (self.level, self.charging, self.cable):
            self.level, self.charging, self.cable = level, charging, cable
            self.queue_draw()

    def do_snapshot(self, snap):
        W, H = self.get_width(), self.get_height()
        s = min(W, H)
        cx, cy = W / 2, H / 2
        R = s / 2 - 10
        D.arc(snap, cx, cy, R, 0, 360, D.rgba((1, 1, 1), 0.07), 10)
        if self.level is None:
            if self.cable:
                D.arc(snap, cx, cy, R, 0, 360, D.rgba(D.ACCENT, 0.55), 10)
                D.text(self, snap, "⚡", cx, cy - 8, 20, D.rgba(D.ACCENT), "Bold")
                D.text(self, snap, "no cabo", cx, cy + 18, 8, D.rgba(D.MUTED))
            else:
                D.text(self, snap, "—", cx, cy - 6, 20, D.rgba(D.TEXT, 0.6), "Bold")
                D.text(self, snap, "bateria", cx, cy + 18, 8, D.rgba(D.MUTED))
            return
        lvl = max(0, min(100, self.level))
        color = D.GREEN if lvl > 40 else D.AMBER if lvl > 15 else D.RED
        if lvl > 0:
            snap.push_opacity(0.35)
            D.arc(snap, cx, cy, R, -90, 3.6 * lvl, D.rgba(color), 16)
            snap.pop()
            D.arc(snap, cx, cy, R, -90, 3.6 * lvl, D.rgba(color), 10)
        D.text(self, snap, f"{lvl}%", cx, cy - 6, 22, D.rgba(D.TEXT), "ExtraBold")
        D.text(self, snap, "carregando" if self.charging else "bateria", cx, cy + 20, 8, D.rgba(D.MUTED))


class PressureMeter(Gtk.Widget):
    """Barra de pressão com marcador do limite do Force Click."""

    def __init__(self):
        super().__init__()
        self.set_size_request(-1, 26)
        self.set_hexpand(True)
        self.value = 0.0
        self.threshold = 0.7

    def set_value(self, v):
        self.value = v
        self.queue_draw()

    def set_threshold(self, t):
        self.threshold = t
        self.queue_draw()

    def do_snapshot(self, snap):
        W, H = self.get_width(), self.get_height()
        y, h = H / 2 - 5, 10
        bar = D.rrect(0, y, W, h, 5)
        snap.push_rounded_clip(bar)
        snap.append_color(D.rgba((1, 1, 1), 0.07), D.rect(0, y, W, h))
        fill = W * max(0.0, min(1.0, self.value))
        if fill > 0:
            hit = self.value >= self.threshold
            c2 = D.ACCENT_HI if hit else D.ACCENT
            snap.append_linear_gradient(D.rect(0, y, fill, h), D.point(0, 0), D.point(W, 0),
                                        D.stops((0, D.rgba(D.ACCENT_DEEP)), (1, D.rgba(c2))))
        snap.pop()
        tx = W * self.threshold
        snap.append_color(D.rgba((1, 1, 1), 0.85), D.rect(tx - 1, 1, 2, H - 2))
