"""Testes do núcleo com eventos sintéticos (não precisam do trackpad)."""

import copy
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp()

from utrackpad import config, keys, touch, gestures, actions  # noqa: E402
from utrackpad import device as dev  # noqa: E402
from utrackpad import libinput as li  # noqa: E402


class FakeInput:
    def __init__(self):
        self.log = []
        self.held = set()

    def tap(self, combo):
        self.log.append(("tap", combo))

    def tap_codes(self, codes):
        self.log.append(("tap_codes", tuple(codes)))

    def key_down(self, c):
        self.held.add(c)
        self.log.append(("down", c))

    def key_up(self, c):
        self.held.discard(c)
        self.log.append(("up", c))

    def button(self, c, p):
        self.log.append(("button", c, p))

    def click(self, c):
        self.log.append(("click", c))

    def move(self, dx, dy):
        self.log.append(("move", round(dx, 2), round(dy, 2)))

    def scroll(self, v, h=0.0):
        self.log.append(("scroll", v, h))

    def wheel_notch(self, d):
        self.log.append(("notch", d))


class FakeExecutor(actions.Executor):
    def __init__(self, vinput):
        super().__init__(vinput)

    def overview_active(self):
        return False


def gev(etype, fingers, udx=0.0, udy=0.0, scale=1.0, angle=0.0):
    e = li.GestureEvent()
    e.type, e.fingers, e.udx, e.udy, e.dx, e.dy = etype, fingers, udx, udy, udx, udy
    e.scale, e.angle, e.cancelled, e.time = scale, angle, False, 0.0
    return e


def make_engine(**features):
    cfg = copy.deepcopy(config.DEFAULTS)
    cfg["features"].update(features)
    vin = FakeInput()
    eng = gestures.GestureEngine(vin, FakeExecutor(vin))
    eng.configure(cfg)
    return eng, vin, cfg


def swipe(eng, fingers, dx, dy, steps=10, duration=None, cancelled=False):
    """Sem `duration` os eventos não têm horário (o peteleco fica desligado)."""
    t0 = 100.0 if duration else 0.0
    e = gev(li.GESTURE_SWIPE_BEGIN, fingers)
    e.time = t0
    eng.handle(e)
    for i in range(steps):
        e = gev(li.GESTURE_SWIPE_UPDATE, fingers, dx / steps, dy / steps)
        e.time = t0 + (duration or 0.0) * (i + 1) / steps
        eng.handle(e)
    e = gev(li.GESTURE_SWIPE_END, fingers)
    e.time, e.cancelled = t0 + (duration or 0.0), cancelled
    eng.handle(e)


UNITS_PER_MM = 1000 / 25.4


class KeysTest(unittest.TestCase):
    def test_combos(self):
        self.assertEqual(keys.parse_combo("ctrl+alt+Right"), [29, 56, 106])
        self.assertEqual(keys.parse_combo("<Super><Alt>Right"), [125, 56, 106])
        self.assertEqual(keys.parse_combo("Right+ctrl"), [29, 106])
        self.assertEqual(keys.parse_combo("ctrl++"), [29, 78])
        with self.assertRaises(keys.KeyParseError):
            keys.parse_combo("ctrl+nada")

    def test_all_builtin_actions_parse(self):
        for a in actions.ACTIONS:
            if a.kind == "keys":
                keys.parse_combo(a.data)
            elif a.kind == "gnome":
                keys.parse_combo(a.data[2])


class EngineTest(unittest.TestCase):
    def test_swipe3_left_goes_to_right_workspace(self):
        eng, vin, _ = make_engine()
        swipe(eng, 3, -30 * UNITS_PER_MM, 0)
        taps = [x for x in vin.log if x[0] == "tap"]
        self.assertEqual(len(taps), 1)
        self.assertIn("Page_Down", taps[0][1])

    def test_small_swipe_does_nothing(self):
        eng, vin, _ = make_engine()
        swipe(eng, 3, -5 * UNITS_PER_MM, 0)
        self.assertEqual(vin.log, [])

    def test_quick_short_swipe_up_opens_overview(self):
        # Medido no Magic Trackpad: ~8 mm em 0,2 s (antes não disparava nada).
        eng, vin, _ = make_engine()
        swipe(eng, 3, 0.5 * UNITS_PER_MM, -8 * UNITS_PER_MM, duration=0.2)
        self.assertEqual(len([x for x in vin.log if x[0] == "tap"]), 1)

    def test_slow_short_swipe_does_nothing(self):
        eng, vin, _ = make_engine()
        swipe(eng, 3, 0, -8 * UNITS_PER_MM, duration=1.0)
        self.assertEqual(vin.log, [])

    def test_cancelled_or_diagonal_flick_does_nothing(self):
        eng, vin, _ = make_engine()
        swipe(eng, 3, 0, -8 * UNITS_PER_MM, duration=0.2, cancelled=True)
        swipe(eng, 3, 7 * UNITS_PER_MM, -8 * UNITS_PER_MM, duration=0.2)
        self.assertEqual(vin.log, [])

    def test_long_swipe_does_not_fire_twice_on_release(self):
        eng, vin, _ = make_engine()
        swipe(eng, 4, 0, -30 * UNITS_PER_MM, duration=0.2)  # grade de apps
        self.assertEqual(len([x for x in vin.log if x[0] == "tap"]), 1)

    def test_flick_window_switcher_releases_alt(self):
        eng, vin, _ = make_engine()
        swipe(eng, 4, 8 * UNITS_PER_MM, 0, duration=0.2)
        self.assertEqual(vin.log[0], ("down", keys.KEY_CODES["alt"]))
        self.assertEqual(vin.held, set())

    def test_three_finger_drag_does_not_flick(self):
        eng, vin, _ = make_engine(three_finger_drag=True)
        swipe(eng, 3, 0, -8 * UNITS_PER_MM, duration=0.2)
        self.assertFalse(any(x[0] == "tap" for x in vin.log))

    def test_non_repeatable_fires_once(self):
        eng, vin, _ = make_engine()
        swipe(eng, 4, 0, -80 * UNITS_PER_MM)  # grade de apps
        self.assertEqual(len([x for x in vin.log if x[0] == "tap"]), 1)

    def test_repeatable_workspace_fires_per_step(self):
        eng, vin, _ = make_engine()
        swipe(eng, 3, -40 * UNITS_PER_MM, 0, steps=40)
        self.assertEqual(len([x for x in vin.log if x[0] == "tap"]), 2)

    def test_window_switcher_holds_alt(self):
        eng, vin, _ = make_engine()
        swipe(eng, 4, 60 * UNITS_PER_MM, 0, steps=60)
        self.assertEqual(vin.log[0], ("down", keys.KEY_CODES["alt"]))
        tabs = [x for x in vin.log if x[0] == "tap_codes"]
        self.assertGreaterEqual(len(tabs), 3)
        self.assertEqual(vin.log[-1], ("up", keys.KEY_CODES["alt"]))
        self.assertEqual(vin.held, set())

    def test_three_finger_drag(self):
        eng, vin, _ = make_engine(three_finger_drag=True)
        swipe(eng, 3, 100, 50)
        self.assertEqual(vin.log[0], ("button", keys.BTN_LEFT, True))
        self.assertTrue(any(x[0] == "move" for x in vin.log))
        self.assertIsNotNone(eng.drag_release_at)
        eng.tick(eng.drag_release_at + 0.01)
        self.assertEqual(vin.log[-1], ("button", keys.BTN_LEFT, False))

    def _drag_then_lift(self):
        eng, vin, _ = make_engine(three_finger_drag=True)
        eng.finger_count(3, now=10.0)
        swipe(eng, 3, 100, 50)
        eng.finger_count(0, now=10.5)
        return eng, vin

    def test_drag_released_when_one_finger_comes_back(self):
        # Bug: depois de soltar os 3 dedos, mexer o cursor com 1 dedo continuava arrastando.
        eng, vin = self._drag_then_lift()
        eng.finger_count(1, now=10.6)
        self.assertLessEqual(eng.drag_release_at, 10.6 + gestures.DRAG_LAND_GRACE)
        eng.tick(10.6 + gestures.DRAG_LAND_GRACE + 0.01)
        self.assertEqual(vin.log[-1], ("button", keys.BTN_LEFT, False))
        self.assertFalse(eng.dragging)

    def test_drag_continues_when_three_fingers_come_back(self):
        eng, vin = self._drag_then_lift()
        eng.finger_count(1, now=10.6)    # dedos encostando um a um
        eng.finger_count(3, now=10.65)
        self.assertIsNone(eng.drag_release_at)
        eng.tick(12.0)
        self.assertTrue(eng.dragging)

    def test_drag_released_after_delay_when_hand_lifted(self):
        eng, vin = self._drag_then_lift()
        eng.tick(10.5 + 0.3)
        self.assertTrue(eng.dragging)     # ainda dentro do prazo (600 ms)
        eng.tick(10.5 + 0.61)
        self.assertFalse(eng.dragging)

    def test_three_finger_drag_moves_gestures_to_four(self):
        eng, vin, _ = make_engine(three_finger_drag=True)
        swipe(eng, 4, -30 * UNITS_PER_MM, 0)
        self.assertIn("Page_Down", [x for x in vin.log if x[0] == "tap"][0][1])

    def test_pinch_zoom(self):
        eng, vin, _ = make_engine()
        eng.handle(gev(li.GESTURE_PINCH_BEGIN, 2))
        for s in (1.05, 1.15, 1.3, 1.5):
            eng.handle(gev(li.GESTURE_PINCH_UPDATE, 2, scale=s))
        eng.handle(gev(li.GESTURE_PINCH_END, 2, scale=1.5))
        notches = [x for x in vin.log if x[0] == "notch"]
        self.assertEqual(len(notches), 3)
        self.assertTrue(all(n[1] == 1 for n in notches))
        self.assertEqual(vin.held, set())

    def test_pinch4_in_opens_app_grid(self):
        eng, vin, _ = make_engine()
        eng.handle(gev(li.GESTURE_PINCH_BEGIN, 4))
        for s in (0.9, 0.7, 0.5):
            eng.handle(gev(li.GESTURE_PINCH_UPDATE, 4, scale=s))
        eng.handle(gev(li.GESTURE_PINCH_END, 4))
        taps = [x for x in vin.log if x[0] == "tap"]
        self.assertEqual(len(taps), 1)
        self.assertIn(taps[0][1].lower(), ("<super>a", "super+a"))

    def test_inertia_decays_and_stops(self):
        eng, vin, _ = make_engine(inertia=True)
        eng.start_inertia(0, 300)
        t = eng.inertia_last
        for _ in range(400):
            t += 1 / 120
            eng.tick(t)
        scrolls = [x for x in vin.log if x[0] == "scroll"]
        self.assertGreater(len(scrolls), 10)
        self.assertIsNone(eng.inertia)
        self.assertGreater(scrolls[0][1], 0)  # rolagem natural, dedos para baixo = sobe


class RawGestureTest(unittest.TestCase):
    def setUp(self):
        self.fired = []
        self.inertia = []
        x = dev.AbsInfo(0, -3678, 3934, 0, 0, 47)   # valores reais do Magic Trackpad 2
        y = dev.AbsInfo(0, -2478, 2587, 0, 0, 45)
        p = dev.AbsInfo(0, 0, 253, 0, 0, 0)
        self.cfg = copy.deepcopy(config.DEFAULTS)
        self.cfg["features"]["inertia"] = True
        self.rg = touch.RawGestures(x, y, p, self.fired.append,
                                    lambda vx, vy: self.inertia.append((vx, vy)), lambda: None)
        self.rg.configure(self.cfg)
        self.tracker = touch.TouchTracker()

    def feed(self, t, events):
        frame = None
        for etype, code, value in events:
            frame = self.tracker.feed(t, etype, code, value)
        frame = self.tracker.feed(t, dev.EV_SYN, dev.SYN_REPORT, 0)
        self.rg.frame(t, frame, self.tracker.button)

    def two_fingers(self, x1, x2, y, t, first=False, pressure=30):
        ev = []
        for slot, x in ((0, x1), (1, x2)):
            ev.append((dev.EV_ABS, dev.ABS_MT_SLOT, slot))
            if first:
                ev.append((dev.EV_ABS, dev.ABS_MT_TRACKING_ID, 10 + slot))
            ev += [(dev.EV_ABS, dev.ABS_MT_POSITION_X, int(x)), (dev.EV_ABS, dev.ABS_MT_POSITION_Y, int(y)),
                   (dev.EV_ABS, dev.ABS_MT_PRESSURE, pressure)]
        self.feed(t, ev)

    def lift(self, t):
        self.feed(t, [(dev.EV_ABS, dev.ABS_MT_SLOT, 0), (dev.EV_ABS, dev.ABS_MT_TRACKING_ID, -1),
                      (dev.EV_ABS, dev.ABS_MT_SLOT, 1), (dev.EV_ABS, dev.ABS_MT_TRACKING_ID, -1)])

    def test_page_swipe_right_is_back(self):
        self.two_fingers(-1000, -500, 0, 0.0, first=True)
        for i in range(1, 11):
            self.two_fingers(-1000 + i * 180, -500 + i * 180, 0, i * 0.02)
        self.lift(0.25)
        self.assertEqual(self.fired, ["twofinger_right"])
        self.assertEqual(self.inertia, [])  # gesto disparado não gera inércia

    def test_touch_jump_does_not_trigger_page_swipe(self):
        # O driver às vezes "teleporta" os dedos ~35 mm em um quadro.
        self.two_fingers(-1000, -500, 0, 0.0, first=True)
        for i in range(1, 4):
            self.two_fingers(-1000 + i * 10, -500 + i * 10, 0, i * 0.011)
        self.two_fingers(-1000 + 1650, -500 + 1650, 0, 0.044)   # salto
        for i in range(5, 12):
            self.two_fingers(-1000 + 1650 + i * 10, -500 + 1650 + i * 10, 0, i * 0.011)
        self.lift(0.15)
        self.assertEqual(self.fired, [])
        self.assertEqual(self.inertia, [])
        self.assertEqual(self.rg.jumps, 1)

    def test_jump_during_real_swipe_keeps_real_distance(self):
        # Movimento real de 40 mm com um salto no meio continua sendo reconhecido.
        self.two_fingers(-2000, -1500, 0, 0.0, first=True)
        x = 0
        for i in range(1, 21):
            x += 94          # ~2 mm por quadro
            jump = 1650 if i >= 8 else 0
            self.two_fingers(-2000 + x + jump, -1500 + x + jump, 0, i * 0.011)
        self.assertEqual(self.fired, ["twofinger_right"])

    def test_slow_horizontal_scroll_is_not_page_swipe(self):
        self.two_fingers(-1000, -500, 0, 0.0, first=True)
        for i in range(1, 11):
            self.two_fingers(-1000 + i * 180, -500 + i * 180, 0, i * 0.15)
        self.assertEqual(self.fired, [])

    def test_edge_swipe(self):
        self.two_fingers(3880, 3850, 0, 0.0, first=True)
        for i in range(1, 8):
            self.two_fingers(3880 - i * 120, 3850 - i * 120, 0, i * 0.02)
        self.assertEqual(self.fired, ["edge_right"])

    def test_vertical_flick_starts_inertia(self):
        self.two_fingers(0, 500, -1000, 0.0, first=True)
        for i in range(1, 8):
            self.two_fingers(0, 500, -1000 + i * 150, i * 0.012)
        self.lift(0.1)
        self.assertEqual(self.fired, [])
        self.assertEqual(len(self.inertia), 1)
        self.assertGreater(self.inertia[0][1], 100)

    def test_force_click(self):
        self.cfg["features"]["force_click"] = True
        self.two_fingers(0, 500, 0, 0.0, first=True, pressure=50)
        self.feed(0.05, [(dev.EV_KEY, dev.BTN_LEFT, 1)])
        self.assertEqual(self.fired, [])
        self.two_fingers(0, 500, 0, 0.1, pressure=240)
        self.two_fingers(0, 500, 0, 0.15, pressure=250)
        self.assertEqual(self.fired, ["force_click"])


class ConfigTest(unittest.TestCase):
    def test_roundtrip_and_merge(self):
        cfg = config.load()
        cfg["gestures"]["swipe3_up"] = {"action": "command", "arg": "echo oi"}
        cfg["tuning"]["swipe_threshold_mm"] = 25
        config.save(cfg)
        again = config.load()
        self.assertEqual(again["gestures"]["swipe3_up"]["arg"], "echo oi")
        self.assertEqual(again["tuning"]["swipe_threshold_mm"], 25)
        self.assertIn("inertia", again["features"])


class DeviceTest(unittest.TestCase):
    def test_parse_proc(self):
        sample = """I: Bus=0005 Vendor=004c Product=0265 Version=0001
N: Name="Magic Trackpad de Lucas"
S: Sysfs=/devices/virtual/misc/uhid/0005:004C:0265.0004/input/input30
H: Handlers=event21 mouse3
B: PROP=5
B: EV=b
B: KEY=e520 10000 0 0 0 0
B: ABS=2e0800000000003

"""
        with tempfile.NamedTemporaryFile("w", delete=False) as fh:
            fh.write(sample)
        devs = dev.list_devices(fh.name)
        self.assertEqual(len(devs), 1)
        d = devs[0]
        self.assertTrue(d.is_touchpad)
        self.assertTrue(d.is_magic_trackpad)
        self.assertEqual(d.path, "/dev/input/event21")

    def test_usbc_two_nodes_grouped(self):
        # Magic Trackpad USB-C no cabo, kernel 6.8: um nó por interface USB, só um recebe toques.
        block = """I: Bus=0003 Vendor=05ac Product=0324 Version=0110
N: Name="Apple Inc. Magic Trackpad"
P: Phys=usb-0000:00:14.0-1/input{i}
S: Sysfs=/devices/pci0000:00/0000:00:14.0/usb3/3-1/3-1:1.{i}/input/input3{i}
U: Uniq=J84HT00014C0000ZGR
H: Handlers=mouse{m} event{e}
B: PROP=5
B: EV=b
B: KEY=e520 10000 0 0 0 0
B: ABS=673810001000003

"""
        other = """I: Bus=0011 Vendor=0002 Product=0007 Version=01b1
N: Name="SynPS/2 Synaptics TouchPad"
P: Phys=isa0060/serio1/input0
H: Handlers=mouse0 event4
B: PROP=5
B: EV=b
B: KEY=e520 10000 0 0 0 0
B: ABS=673810001000003

"""
        with tempfile.NamedTemporaryFile("w", delete=False) as fh:
            fh.write(other + block.format(i=0, m=5, e=19) + block.format(i=1, m=6, e=20))
        found = dev.find_trackpads(devices=dev.list_devices(fh.name))
        self.assertEqual([d.path for d in found], ["/dev/input/event19", "/dev/input/event20"])
        # Sem Uniq, o Phys sem o "/inputN" identifica o mesmo aparelho.
        with tempfile.NamedTemporaryFile("w", delete=False) as fh:
            fh.write((block.format(i=0, m=5, e=19) + block.format(i=1, m=6, e=20)).replace(
                "U: Uniq=J84HT00014C0000ZGR\n", ""))
        found = dev.find_trackpads(devices=dev.list_devices(fh.name))
        self.assertEqual(len(found), 2)

    def test_touch_event_filter(self):
        self.assertTrue(dev.is_touch_event(dev.EV_ABS, dev.ABS_MT_POSITION_X))
        self.assertTrue(dev.is_touch_event(dev.EV_KEY, dev.BTN_TOUCH))
        self.assertFalse(dev.is_touch_event(dev.EV_SYN, dev.SYN_REPORT))
        self.assertFalse(dev.is_touch_event(dev.EV_ABS, 0x28))   # ABS_MISC

    def test_libinput_loads(self):
        self.assertIsNotNone(li.lib())


class DaemonProbeTest(unittest.TestCase):
    """Dois nós do mesmo trackpad: o serviço fica com o que recebe o primeiro toque."""

    def test_first_touch_picks_node(self):
        import selectors
        import struct
        from utrackpad import daemon

        tmp = tempfile.mkdtemp()
        paths = [os.path.join(tmp, f"event{n}") for n in (19, 20)]
        writers = {}
        for p in paths:
            os.mkfifo(p)
            r = os.open(p, os.O_RDONLY | os.O_NONBLOCK)   # mantém a FIFO aberta para o writer
            writers[p] = (r, os.open(p, os.O_WRONLY))
        devs = [dev.InputDevice(p, "Apple Inc. Magic Trackpad", 3, 0x05AC, 0x0324, 5, 0, 0, "",
                                uniq="X") for p in paths]

        class FakeSource:
            def __init__(self, path):
                self.path = path
                self.removed = False
            def fileno(self):
                return writers[self.path][0]
            def read(self):
                return []
            def close(self):
                pass

        old = (dev.find_trackpads, li.GestureSource, dev.battery_level)
        dev.find_trackpads = lambda *_a, **_k: devs
        li.GestureSource = FakeSource
        dev.battery_level = lambda _d: None
        try:
            d = daemon.Daemon()
            d.engine = gestures.GestureEngine(FakeInput(), actions.Executor(FakeInput()),
                                              lambda *_: None, lambda: True)
            d._connect()
            self.assertEqual(len(d.probe), 2)
            self.assertIsNone(d.device)
            self.assertTrue(d.status["connected"])
            ev = struct.Struct("llHHi")
            os.write(writers[paths[1]][1], ev.pack(1, 0, dev.EV_ABS, dev.ABS_MT_TRACKING_ID, 7)
                     + ev.pack(1, 0, dev.EV_ABS, dev.ABS_MT_POSITION_X, 100)
                     + ev.pack(1, 0, dev.EV_SYN, dev.SYN_REPORT, 0))
            for key, _ in d.sel.select(0.5):
                if isinstance(key.data, tuple):
                    d._on_probe(key.data[1])
            self.assertEqual(d.device.path, paths[1])
            self.assertEqual(d.probe, [])
            self.assertEqual(d.status["path"], paths[1])
            d._disconnect("(teste)")
            self.assertEqual(d.sel.get_map(), {})
        finally:
            dev.find_trackpads, li.GestureSource, dev.battery_level = old


if __name__ == "__main__":
    unittest.main()
