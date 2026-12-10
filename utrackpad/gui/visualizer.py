"""Visualizador ao vivo dos dedos sobre o trackpad (lê o dispositivo diretamente)."""

import collections

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from .. import device as dev  # noqa: E402
from .. import touch  # noqa: E402
from . import draw as D  # noqa: E402

FINGER_PAIRS = [
    (D.ACCENT_DEEP, D.ACCENT), (D.ACCENT, D.ACCENT_HI), (D.ACCENT_HI, D.ACCENT_DEEP),
    (D.ACCENT_DEEP, D.ACCENT_HI), (D.ACCENT, D.ACCENT_DEEP), (D.ACCENT_HI, D.ACCENT),
]
TRAIL = 18


class TouchVisualizer(Gtk.Widget):
    def __init__(self, any_touchpad_getter, on_pressure=None):
        super().__init__()
        self.any_touchpad = any_touchpad_getter
        self.on_pressure = on_pressure
        self.set_size_request(360, 300)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.reader = None
        self.device = None
        self.watch_id = None
        self.probe = []            # [(dispositivo, RawReader, watch)] até o primeiro toque
        self.tracker = touch.TouchTracker()
        self.touches = []          # (tid, x, y, pressure)
        self.trails = {}           # tid -> deque[(x, y)]
        self.colors = {}           # tid -> índice de cor
        self._next_color = 0
        self.button = False
        self.message = "Procurando o Magic Trackpad…"
        self.pressure_ratio = 0.0
        self._fade_id = None
        self._scan()
        GLib.timeout_add_seconds(2, self._scan)

    # --- dispositivo -------------------------------------------------------
    _WATCH = GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR

    def _scan(self):
        if self.reader is not None or self.probe:
            return True
        candidates = dev.find_trackpads(self.any_touchpad())
        if not candidates:
            self.device = None
            self.message = "Conecte o Magic Trackpad pelo Bluetooth ou cabo"
            self.queue_draw()
            return True
        opened, denied = [], False
        for cand in candidates:
            try:
                opened.append((cand, dev.RawReader(cand.path)))
            except PermissionError:
                denied = True
            except OSError:
                pass
        if not opened:
            if denied:
                self.message = "Sem permissão para ler o trackpad — rode o install.sh"
                self.queue_draw()
            return True
        if len(opened) == 1:
            self._attach(*opened[0])
            return True
        # O mesmo trackpad em vários nós (ex.: USB-C no kernel 6.8): o primeiro toque escolhe.
        self.device = opened[0][0]
        self.message = "Toque aqui no seu trackpad"
        for cand, reader in opened:
            watch = GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, reader.fileno(), self._WATCH,
                                          self._on_probe, reader)
            self.probe.append((cand, reader, watch))
        self.queue_draw()
        return True

    def _close_probe(self, keep=None):
        for _cand, reader, watch in self.probe:
            if reader is keep:
                continue
            GLib.source_remove(watch)
            reader.close()
        self.probe = []

    def _on_probe(self, _fd, condition, reader):
        entry = next((e for e in self.probe if e[1] is reader), None)
        if entry is None:
            return False
        events = []
        if not condition & (GLib.IOCondition.HUP | GLib.IOCondition.ERR):
            try:
                events = reader.read()
            except OSError:
                condition = GLib.IOCondition.ERR
        if condition & (GLib.IOCondition.HUP | GLib.IOCondition.ERR):
            reader.close()
            self.probe.remove(entry)
            if not self.probe:
                self._close()
            return False
        if not any(dev.is_touch_event(etype, code) for _t, etype, code, _v in events):
            return True
        self._close_probe(keep=reader)
        self._attach(entry[0], reader, events)
        return False   # _attach cria a vigilância definitiva do nó escolhido

    def _attach(self, found, reader, replay=()):
        self.reader = reader
        self.device = found
        self.message = ""
        self.tracker.reset()
        self.watch_id = GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, reader.fileno(), self._WATCH,
                                              self._on_input)
        if replay:
            self._process(replay)
        self.queue_draw()

    def _close(self):
        self._close_probe()
        if self.watch_id:
            GLib.source_remove(self.watch_id)
            self.watch_id = None
        if self.reader:
            self.reader.close()
            self.reader = None
        self.device = None
        self.touches = []
        self.trails.clear()
        self.message = "Trackpad desconectado"
        self.queue_draw()

    def _on_input(self, _fd, condition):
        if condition & (GLib.IOCondition.HUP | GLib.IOCondition.ERR):
            self.watch_id = None
            self._close()
            return False
        try:
            events = self.reader.read()
        except OSError:
            self.watch_id = None
            self._close()
            return False
        self._process(events)
        return True

    def _process(self, events):
        changed = False
        for t, etype, code, value in events:
            frame = self.tracker.feed(t, etype, code, value)
            if frame is not None:
                self.touches = [(f.tid, f.x, f.y, f.pressure) for f in frame]
                self.button = self.tracker.button
                for tid, x, y, _p in self.touches:
                    if tid not in self.trails:
                        self.trails[tid] = collections.deque(maxlen=TRAIL)
                        self.colors[tid] = self._next_color
                        self._next_color += 1
                    self.trails[tid].append((x, y))
                changed = True
        if changed:
            p = self.reader.pressure
            if p is not None and self.touches:
                top = max(tp for *_, tp in self.touches)
                self.pressure_ratio = max(0.0, min(1.0, (top - p.minimum) / max(1, p.span)))
            else:
                self.pressure_ratio = 0.0
            if self.on_pressure:
                self.on_pressure(self.pressure_ratio)
            if self._fade_id is None:
                self._fade_id = GLib.timeout_add(30, self._fade)
            self.queue_draw()

    def _fade(self):
        """Encurta os rastros de dedos que saíram do trackpad."""
        active = {t[0] for t in self.touches}
        for tid in [t for t in self.trails if t not in active]:
            trail = self.trails[tid]
            for _ in range(2):
                if trail:
                    trail.popleft()
            if not trail:
                del self.trails[tid]
                self.colors.pop(tid, None)
        self.queue_draw()
        if all(tid in active for tid in self.trails):
            self._fade_id = None
            return False
        return True

    @property
    def device_name(self):
        return self.device.name if self.device else None

    # --- desenho -----------------------------------------------------------
    def do_snapshot(self, snap):
        width, height = self.get_width(), self.get_height()
        aspect = 160.0 / 115.0
        if self.reader is not None:
            aspect = (self.reader.x.span / self.reader.x.resolution) / \
                max(1e-3, self.reader.y.span / self.reader.y.resolution)
        pad = 18
        w = min(width - 2 * pad, (height - 2 * pad) * aspect)
        h = w / aspect
        x0, y0 = (width - w) / 2, (height - h) / 2
        radius = min(w, h) * 0.08
        surface = D.rrect(x0, y0, w, h, radius)

        if self.button:
            # Brilho só durante o clique (em repouso o visual fica neutro).
            snap.append_outset_shadow(surface, D.rgba(D.ACCENT_HI, 0.40), 0, 0, 2, 30)
        snap.push_rounded_clip(surface)
        snap.append_linear_gradient(D.rect(x0, y0, w, h), D.point(x0, y0), D.point(x0 + w * 0.5, y0 + h),
                                    D.stops((0.0, D.rgba((0.135, 0.14, 0.155))), (1.0, D.rgba((0.085, 0.09, 0.10)))))
        # grade de pontos
        step = w / 24
        for i in range(1, 24):
            for j in range(1, int(h / step) + 1):
                snap.append_color(D.rgba((1, 1, 1), 0.05), D.rect(x0 + i * step - 0.75, y0 + j * step - 0.75, 1.5, 1.5))
        snap.append_linear_gradient(D.rect(x0, y0, w, h * 0.4), D.point(0, y0), D.point(0, y0 + h * 0.4),
                                    D.stops((0.0, D.rgba((1, 1, 1), 0.06)), (1.0, D.rgba((1, 1, 1), 0.0))))
        snap.pop()
        border = D.rgba(D.ACCENT_HI, 0.9) if self.button else D.rgba((1, 1, 1), 0.10)
        snap.append_border(surface, [2.0 if self.button else 1.0] * 4, [border] * 4)

        if self.reader is None:
            D.text(self, snap, self.message, width / 2, height / 2, 12, D.rgba(D.MUTED))
            return

        xi, yi = self.reader.x, self.reader.y

        def to_px(tx, ty):
            return x0 + (tx - xi.minimum) / xi.span * w, y0 + (ty - yi.minimum) / yi.span * h

        snap.push_rounded_clip(surface)
        for tid, trail in self.trails.items():
            c1, c2 = FINGER_PAIRS[self.colors.get(tid, 0) % len(FINGER_PAIRS)]
            pts = list(trail)
            for k, (tx, ty) in enumerate(pts[:-1]):
                fx, fy = to_px(tx, ty)
                f = (k + 1) / len(pts)
                D.circle(snap, fx, fy, w * 0.012 * (0.4 + f), D.rgba(D.mix(c1, c2, f), 0.35 * f))
        snap.pop()

        for tid, tx, ty, tp in self.touches:
            fx, fy = to_px(tx, ty)
            p = 0.4
            if self.reader.pressure is not None:
                p = max(0.0, min(1.0, (tp - self.reader.pressure.minimum) / max(1, self.reader.pressure.span)))
            c1, c2 = FINGER_PAIRS[self.colors.get(tid, 0) % len(FINGER_PAIRS)]
            D.glow_dot(snap, fx, fy, w * (0.032 + 0.03 * p), c1, c2)

        n = len(self.touches)
        if n == 0 and not self.trails:
            D.text(self, snap, "Toque aqui no seu trackpad", width / 2, height / 2, 12, D.rgba(D.MUTED))
        elif n:
            label = "1 dedo" if n == 1 else f"{n} dedos"
            if self.button:
                label += "  ·  clique"
            D.text(self, snap, label, width / 2, y0 + h - 22, 10, D.rgba(D.TEXT, 0.75), "Bold")
