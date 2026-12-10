"""Motor de gestos: transforma eventos da libinput e dos toques brutos em ações."""

import logging
import math
import time

from . import actions
from . import keys
from . import libinput as li

log = logging.getLogger("utrackpad.gestures")

MM_PER_UNIT = 25.4 / 1000.0   # deltas "unaccelerated" da libinput são normalizados a 1000 dpi
KEY_ALT = keys.KEY_CODES["alt"]
KEY_CTRL = keys.KEY_CODES["ctrl"]
KEY_SHIFT = keys.KEY_CODES["shift"]
KEY_TAB = keys.KEY_CODES["tab"]
ZOOM_STEP = math.log(1.12)       # ~12% de pinça por "dente" de zoom
INERTIA_NOTCH_PER_MM = 0.30
INERTIA_HZ = 120.0
DRAG_LAND_GRACE = 0.12           # s para os 3 dedos terminarem de encostar


class GestureEngine:
    def __init__(self, vinput, executor, notify=None, natural_scroll=None):
        self.vinput = vinput
        self.executor = executor
        self.notify = notify or (lambda name, label: None)
        self.natural_scroll = natural_scroll or (lambda: True)
        self.cfg = None
        self._reset_swipe()
        self._reset_pinch()
        self.dragging = False
        self.drag_release_at = None
        self.inertia = None          # [vx, vy] em mm/s
        self.inertia_last = 0.0

    def configure(self, cfg):
        self.cfg = cfg
        if not cfg["features"].get("three_finger_drag") and self.dragging:
            self._drag_release()

    # --- utilidades --------------------------------------------------------
    @property
    def _features(self):
        return self.cfg["features"]

    @property
    def _tuning(self):
        return self.cfg["tuning"]

    def trigger(self, name):
        """Executa a ação configurada para o gesto `name`. Retorna a Action."""
        entry = self.cfg["gestures"].get(name) or {"action": "none", "arg": ""}
        action = actions.get(entry.get("action", "none"))
        if action.id == "none":
            return action
        try:
            label = self.executor.run(action.id, entry.get("arg", ""))
        except (OSError, ValueError) as exc:
            log.warning("falha ao executar %s (%s): %s", action.id, name, exc)
            return action
        if label:
            log.info("gesto %s -> %s", name, label)
            self.notify(name, label)
        return action

    # --- entrada da libinput ----------------------------------------------
    def handle(self, ev):
        t = ev.type
        if t == li.GESTURE_SWIPE_BEGIN:
            self._swipe_begin(ev)
        elif t == li.GESTURE_SWIPE_UPDATE:
            self._swipe_update(ev)
        elif t == li.GESTURE_SWIPE_END:
            self._swipe_end(ev)
        elif t == li.GESTURE_PINCH_BEGIN:
            self._pinch_begin(ev)
        elif t == li.GESTURE_PINCH_UPDATE:
            self._pinch_update(ev)
        elif t == li.GESTURE_PINCH_END:
            self._pinch_end(ev)

    # --- deslizar ----------------------------------------------------------
    def _reset_swipe(self):
        self.swipe_prefix = None
        self.ax = self.ay = 0.0
        self.swipe_locked = False
        self.switcher = None   # eixo ("x"/"y") quando o Alt+Tab contínuo está ativo
        self.swipe_drag = False
        self.swipe_fired = False
        self.swipe_t0 = None

    def _swipe_begin(self, ev):
        self._reset_swipe()
        self.stop_inertia()
        self.swipe_t0 = getattr(ev, "time", None)
        f = ev.fingers
        tfd = self._features.get("three_finger_drag")
        if tfd and f == 3:
            self.swipe_drag = True
            self.drag_release_at = None
            if not self.dragging:
                self.vinput.button(keys.BTN_LEFT, True)
                self.dragging = True
            return
        if f == 3 or (tfd and f == 4):
            self.swipe_prefix = "swipe3"
        elif f >= 4:
            self.swipe_prefix = "swipe4"

    def _swipe_update(self, ev):
        if self.swipe_drag:
            speed = float(self._tuning.get("drag_speed", 1.0))
            self.vinput.move(ev.udx * speed, ev.udy * speed)
            return
        if self.swipe_prefix is None:
            return
        self.ax += ev.udx * MM_PER_UNIT
        self.ay += ev.udy * MM_PER_UNIT
        threshold = float(self._tuning.get("swipe_threshold_mm", 18.0))

        if self.switcher:
            along = self.ax if self.switcher == "x" else self.ay
            if abs(along) >= threshold * 0.6:
                if along > 0:
                    self.vinput.tap_codes([KEY_TAB])
                else:
                    self.vinput.tap_codes([KEY_SHIFT, KEY_TAB])
                self.ax = self.ay = 0.0
            return

        if self.swipe_locked or max(abs(self.ax), abs(self.ay)) < threshold:
            return
        self._fire_swipe()

    def _swipe_direction(self):
        if abs(self.ax) >= abs(self.ay):
            return ("right" if self.ax > 0 else "left"), "x", self.ax
        return ("down" if self.ay > 0 else "up"), "y", self.ay

    def _fire_swipe(self):
        direction, axis, sign = self._swipe_direction()
        name = f"{self.swipe_prefix}_{direction}"
        self.swipe_fired = True
        entry = self.cfg["gestures"].get(name, {})
        if entry.get("action") == "window_switcher":
            self.switcher = axis
            self.vinput.key_down(KEY_ALT)
            if sign > 0:
                self.vinput.tap_codes([KEY_TAB])
            else:
                self.vinput.tap_codes([KEY_SHIFT, KEY_TAB])
            self.notify(name, actions.get("window_switcher").label)
            self.ax = self.ay = 0.0
            return
        action = self.trigger(name)
        if action.repeatable:
            self.ax = self.ay = 0.0
        else:
            self.swipe_locked = True

    def _swipe_end(self, ev):
        if self.swipe_drag:
            # Normalmente finger_count() já decidiu; isto é só uma rede de segurança.
            if self.drag_release_at is None:
                delay = float(self._tuning.get("drag_release_delay_ms", 400)) / 1000.0
                self.drag_release_at = time.monotonic() + delay
        elif self._is_flick(ev):
            self._fire_swipe()
            if self.switcher:   # um peteleco não segura o Alt+Tab: escolhe a janela e solta
                self.vinput.key_up(KEY_ALT)
                self.switcher = None
        if self.switcher:
            self.vinput.key_up(KEY_ALT)
        self._reset_swipe()

    def _is_flick(self, ev):
        """Deslize curto e rápido (como no macOS): dispara ao soltar os dedos.

        O limite de distância vale para gestos lentos; um peteleco rápido costuma
        percorrer só 5–10 mm e nunca chegaria lá.
        """
        if self.swipe_prefix is None or self.swipe_fired or getattr(ev, "cancelled", False):
            return False
        t0, t1 = self.swipe_t0, getattr(ev, "time", None)
        if not t0 or not t1 or t1 <= t0:
            return False
        along, across = sorted((abs(self.ax), abs(self.ay)), reverse=True)
        if along < float(self._tuning.get("flick_min_mm", 4.0)) or along < 1.5 * across:
            return False
        return along / (t1 - t0) >= float(self._tuning.get("flick_speed_mm_s", 20.0))

    def _drag_release(self):
        if self.dragging:
            self.vinput.button(keys.BTN_LEFT, False)
        self.dragging = False
        self.drag_release_at = None

    def touch_down(self):
        """Chamado quando um dedo encosta no trackpad (vindo dos toques brutos)."""
        self.stop_inertia()

    def finger_count(self, count, now=None):
        """Número de dedos mudou (toques brutos). Decide se o arrasto continua.

        Só três (ou mais) dedos mantêm o item preso. Ao levantar todos, há um prazo
        curto para reposicionar a mão; se voltarem só um ou dois dedos (para mexer o
        cursor ou rolar), o arrasto termina logo em vez de continuar "preso".
        """
        if not self.dragging:
            return
        now = time.monotonic() if now is None else now
        if count >= 3:
            self.drag_release_at = None
        elif count == 0:
            delay = float(self._tuning.get("drag_release_delay_ms", 400)) / 1000.0
            self.drag_release_at = now + delay
        else:
            # Os dedos não encostam todos no mesmo instante: espera um pouquinho
            # para ver se chegam ao terceiro antes de soltar.
            soon = now + DRAG_LAND_GRACE
            if self.drag_release_at is None or self.drag_release_at > soon:
                self.drag_release_at = soon

    # --- pinça / rotação ---------------------------------------------------
    def _reset_pinch(self):
        self.pinch_fingers = 0
        self.zoom_ref = 1.0
        self.angle = 0.0
        self.pinch_locked = False
        self.ctrl_held = False

    def _pinch_begin(self, ev):
        self._reset_pinch()
        self.stop_inertia()
        self.pinch_fingers = ev.fingers

    def _pinch_update(self, ev):
        scale = max(ev.scale, 1e-3)
        if self.pinch_fingers == 2:
            if self._features.get("pinch_zoom"):
                sens = max(0.2, float(self._tuning.get("zoom_sensitivity", 1.0)))
                step = ZOOM_STEP / sens
                ratio = math.log(scale / self.zoom_ref)
                while abs(ratio) >= step:
                    direction = 1 if ratio > 0 else -1
                    if not self.ctrl_held:
                        self.vinput.key_down(KEY_CTRL)
                        self.ctrl_held = True
                    self.vinput.wheel_notch(direction)
                    self.zoom_ref *= math.exp(step * direction)
                    ratio = math.log(scale / self.zoom_ref)
            self.angle += ev.angle
            limit = float(self._tuning.get("rotate_threshold_deg", 40.0))
            if abs(self.angle) >= limit:
                self.trigger("rotate_right" if self.angle > 0 else "rotate_left")
                self.angle = 0.0
            return
        if self.pinch_locked:
            return
        prefix = "pinch3" if self.pinch_fingers == 3 else "pinch4"
        threshold = float(self._tuning.get("pinch_threshold", 0.22))
        if scale <= 1.0 - threshold:
            self.trigger(prefix + "_in")
            self.pinch_locked = True
        elif scale >= 1.0 + threshold:
            self.trigger(prefix + "_out")
            self.pinch_locked = True

    def _pinch_end(self, ev):
        if self.ctrl_held:
            self.vinput.key_up(KEY_CTRL)
            self.notify("pinch2_zoom", "Zoom")
        self._reset_pinch()

    # --- inércia -----------------------------------------------------------
    def start_inertia(self, vx, vy):
        self.inertia = [vx, vy]
        self.inertia_last = time.monotonic()

    def stop_inertia(self):
        self.inertia = None

    # --- relógio -----------------------------------------------------------
    def next_deadline(self):
        deadlines = []
        if self.drag_release_at is not None:
            deadlines.append(self.drag_release_at)
        if self.inertia is not None:
            deadlines.append(self.inertia_last + 1.0 / INERTIA_HZ)
        return min(deadlines) if deadlines else None

    def tick(self, now=None):
        now = time.monotonic() if now is None else now
        if self.drag_release_at is not None and now >= self.drag_release_at:
            self._drag_release()
        if self.inertia is not None and now - self.inertia_last >= 1.0 / INERTIA_HZ:
            dt = min(0.05, now - self.inertia_last)
            self.inertia_last = now
            friction = max(0.5, float(self._tuning.get("inertia_friction", 3.5)))
            strength = float(self._tuning.get("inertia_strength", 1.0))
            decay = math.exp(-friction * dt)
            vx, vy = self.inertia[0] * decay, self.inertia[1] * decay
            self.inertia = [vx, vy]
            if math.hypot(vx, vy) < 8.0:
                self.inertia = None
                return
            natural = 1.0 if self.natural_scroll() else -1.0
            k = INERTIA_NOTCH_PER_MM * strength * dt
            self.vinput.scroll(vy * k * natural, -vx * k * natural)

    def release_all(self):
        self.stop_inertia()
        if self.switcher:
            self.vinput.key_up(KEY_ALT)
        if self.ctrl_held:
            self.vinput.key_up(KEY_CTRL)
        self._drag_release()
        self._reset_swipe()
        self._reset_pinch()
