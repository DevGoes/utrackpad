"""Rastreamento multitoque (protocolo MT tipo B) e gestos baseados em toques brutos.

Gestos tratados aqui (a libinput não os oferece):
  * edge_right       – 2 dedos começando na borda direita e indo para a esquerda
  * twofinger_left/right – "deslizar entre páginas" com 2 dedos (rápido)
  * force_click      – clicar com força
  * inércia          – rolagem que continua depois de soltar os dedos
"""

import collections
import math

from . import device as dev


class Touch:
    __slots__ = ("tid", "x", "y", "pressure", "x0", "y0", "t0")

    def __init__(self, tid, t):
        self.tid = tid
        self.x = self.y = None
        self.pressure = 0
        self.x0 = self.y0 = None
        self.t0 = t


class TouchTracker:
    """Converte eventos evdev em "quadros" (listas de toques ativos)."""

    def __init__(self):
        self.slots = {}
        self.slot = 0
        self.button = False

    def reset(self):
        self.slots.clear()
        self.slot = 0
        self.button = False

    def feed(self, t, etype, code, value):
        """Retorna a lista de toques a cada SYN_REPORT, senão None."""
        if etype == dev.EV_ABS:
            if code == dev.ABS_MT_SLOT:
                self.slot = value
            elif code == dev.ABS_MT_TRACKING_ID:
                if value < 0:
                    self.slots.pop(self.slot, None)
                else:
                    self.slots[self.slot] = Touch(value, t)
            else:
                touch = self.slots.get(self.slot)
                if touch is None:
                    return None
                if code == dev.ABS_MT_POSITION_X:
                    touch.x = value
                elif code == dev.ABS_MT_POSITION_Y:
                    touch.y = value
                elif code == dev.ABS_MT_PRESSURE:
                    touch.pressure = value
        elif etype == dev.EV_KEY and code == dev.BTN_LEFT:
            self.button = value != 0
        elif etype == dev.EV_SYN:
            if code == dev.SYN_DROPPED:
                self.reset()
                return None
            if code == dev.SYN_REPORT:
                active = []
                for touch in self.slots.values():
                    if touch.x is None or touch.y is None:
                        continue
                    if touch.x0 is None:
                        touch.x0, touch.y0 = touch.x, touch.y
                    active.append(touch)
                return active
        return None


class RawGestures:
    """Reconhece gestos a partir dos quadros do TouchTracker."""

    INERTIA_MIN_SPEED = 60.0    # mm/s
    INERTIA_WINDOW = 0.10       # s de histórico usados para medir a velocidade
    LIFT_GRACE = 0.09           # s entre o 1º e o 2º dedo saírem
    PAGE_SWIPE_MAX_TIME = 0.60  # s – precisa ser um movimento rápido
    PAGE_SWIPE_MIN_FRAMES = 5   # quadros seguidos com os dois dedos se movendo
    EDGE_TRAVEL_MM = 12.0
    JUMP_MM = 22.0              # deslocamento impossível em um único quadro (~11 ms)

    def __init__(self, xinfo, yinfo, pinfo, on_gesture, on_inertia, on_touch_down, on_count=None):
        self.xinfo, self.yinfo, self.pinfo = xinfo, yinfo, pinfo
        self.on_gesture = on_gesture
        self.on_inertia = on_inertia
        self.on_touch_down = on_touch_down
        self.on_count = on_count or (lambda n: None)
        self.features = {}
        self.tuning = {}
        self.prev_count = 0
        self._new_session(0.0)
        self.history = collections.deque()
        self.history_ids = None
        self.pending_velocity = None
        self.force_fired = False
        self.last_pressure = 0.0
        self.last_pos = {}      # tid -> (x, y) do quadro anterior
        self.jumps = 0

    def configure(self, cfg):
        self.features = cfg["features"]
        self.tuning = cfg["tuning"]

    def _new_session(self, t):
        self.session_t0 = t
        self.max_count = 0
        self.session_fired = False
        self.session_clicked = False
        self.two_since = None
        self.two_frames = 0

    # --- conversões --------------------------------------------------------
    def _mm(self, touch):
        dx = (touch.x - touch.x0) / self.xinfo.resolution
        dy = (touch.y - touch.y0) / self.yinfo.resolution
        return dx, dy

    def _in_right_edge(self, touch):
        pct = float(self.tuning.get("edge_size_pct", 8.0)) / 100.0
        return touch.x0 >= self.xinfo.maximum - pct * self.xinfo.span

    def pressure_ratio(self, touches):
        if not touches or self.pinfo is None or self.pinfo.span <= 1:
            return 0.0
        top = max(t.pressure for t in touches)
        return max(0.0, min(1.0, (top - self.pinfo.minimum) / self.pinfo.span))

    # --- quadro ------------------------------------------------------------
    def _filter_jumps(self, touches):
        """Descarta "saltos" de posição que o driver do kernel às vezes envia.

        O salto é somado à origem do toque, então a distância percorrida pelo
        dedo não muda e nenhum gesto falso é disparado. Retorna True se houve salto.
        """
        jumped = False
        seen = {}
        for tt in touches:
            prev = self.last_pos.get(tt.tid)
            if prev is not None:
                dx = (tt.x - prev[0]) / self.xinfo.resolution
                dy = (tt.y - prev[1]) / self.yinfo.resolution
                if math.hypot(dx, dy) > self.JUMP_MM:
                    tt.x0 += tt.x - prev[0]
                    tt.y0 += tt.y - prev[1]
                    jumped = True
            seen[tt.tid] = (tt.x, tt.y)
        self.last_pos = seen
        if jumped:
            self.jumps += 1
        return jumped

    def frame(self, t, touches, button):
        count = len(touches)
        if self._filter_jumps(touches):
            # Velocidade e cronômetro do gesto ficam inválidos após um salto.
            self.history.clear()
            self.history_ids = None
            if self.two_since is not None:
                self.two_since = t
                self.two_frames = 0

        if count > 0 and self.prev_count == 0:
            self._new_session(t)
            self.on_touch_down()
        self.max_count = max(self.max_count, count)
        if button:
            self.session_clicked = True

        self._force_click(touches, button)

        if count == 2:
            if self.two_since is None:
                self.two_since = t
                self.two_frames = 0
            self.two_frames += 1
            if not self.session_fired and not button and self.max_count == 2:
                self._two_finger_swipes(t, touches)
        else:
            self.two_since = None
            self.two_frames = 0

        self._track_velocity(t, touches, count)
        if count != self.prev_count:
            self.on_count(count)
        self.prev_count = count

    def _force_click(self, touches, button):
        self.last_pressure = self.pressure_ratio(touches)
        if not button:
            self.force_fired = False
            return
        if self.force_fired or not self.features.get("force_click"):
            return
        threshold = float(self.tuning.get("force_threshold", 0.45))
        if self.last_pressure >= threshold:
            self.force_fired = True
            self.on_gesture("force_click")

    def _two_finger_swipes(self, t, touches):
        a, b = touches
        (adx, ady), (bdx, bdy) = self._mm(a), self._mm(b)
        mdx, mdy = (adx + bdx) / 2.0, (ady + bdy) / 2.0
        same_dir = adx * bdx > 0

        edge = self._in_right_edge(a) and self._in_right_edge(b)
        if edge:
            if (self.features.get("edge_swipe") and same_dir
                    and mdx <= -self.EDGE_TRAVEL_MM and abs(mdx) > 1.5 * abs(mdy)):
                self.session_fired = True
                self.on_gesture("edge_right")
            return

        if not self.features.get("page_swipe"):
            return
        threshold = float(self.tuning.get("page_swipe_threshold_mm", 32.0))
        if t - self.two_since > self.PAGE_SWIPE_MAX_TIME or self.two_frames < self.PAGE_SWIPE_MIN_FRAMES:
            return
        if (same_dir and abs(mdx) >= threshold and min(abs(adx), abs(bdx)) >= 0.7 * threshold
                and abs(mdx) >= 3.0 * abs(mdy)):
            self.session_fired = True
            self.on_gesture("twofinger_left" if mdx < 0 else "twofinger_right")

    def _track_velocity(self, t, touches, count):
        if count == 2:
            ids = frozenset(tt.tid for tt in touches)
            if ids != self.history_ids:
                self.history.clear()
                self.history_ids = ids
            mx = sum(tt.x for tt in touches) / 2.0 / self.xinfo.resolution
            my = sum(tt.y for tt in touches) / 2.0 / self.yinfo.resolution
            self.history.append((t, mx, my))
            while self.history and t - self.history[0][0] > 0.25:
                self.history.popleft()
            self.pending_velocity = None
            return

        if self.prev_count == 2 and count < 2:
            self.pending_velocity = (t, self._velocity())
            self.history.clear()
            self.history_ids = None

        if count == 0 and self.pending_velocity is not None:
            t_lift, vel = self.pending_velocity
            self.pending_velocity = None
            if (vel is not None and t - t_lift <= self.LIFT_GRACE and self.features.get("inertia")
                    and not self.session_fired and not self.session_clicked
                    and self.max_count == 2):
                vx, vy = vel
                if math.hypot(vx, vy) >= self.INERTIA_MIN_SPEED:
                    self.on_inertia(vx, vy)
        elif count == 1 and self.pending_velocity is not None:
            if t - self.pending_velocity[0] > self.LIFT_GRACE:
                self.pending_velocity = None

    def _velocity(self):
        if len(self.history) < 3:
            return None
        t_end = self.history[-1][0]
        window = [h for h in self.history if t_end - h[0] <= self.INERTIA_WINDOW]
        if len(window) < 3:
            return None
        dt = window[-1][0] - window[0][0]
        if dt < 0.02:
            return None
        return ((window[-1][1] - window[0][1]) / dt, (window[-1][2] - window[0][2]) / dt)
