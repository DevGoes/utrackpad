"""Serviço em segundo plano do utrackpad.

Roda como serviço systemd do usuário (utrackpad.service). Detecta o Magic
Trackpad (inclusive quando ele conecta/desconecta pelo Bluetooth), reconhece
os gestos e executa as ações configuradas.
"""

import argparse
import logging
import os
import selectors
import signal
import sys
import time

from . import __version__
from . import actions
from . import config
from . import device as dev
from . import gestures
from . import libinput as li
from . import touch
from .uinput import VirtualInput, UInputError

log = logging.getLogger("utrackpad")

SCAN_INTERVAL = 2.0
CONFIG_INTERVAL = 1.0
BATTERY_INTERVAL = 60.0


class Daemon:
    def __init__(self, debug=False):
        self.debug = debug
        self.running = True
        self.cfg = config.load()
        self.cfg_mtime = config.mtime()
        self.sel = selectors.DefaultSelector()
        self.vinput = None
        self.executor = None
        self.engine = None
        self.device = None
        self.raw = None
        self.source = None
        self.probe = []            # [(dispositivo, RawReader)] enquanto não se sabe qual nó usar
        self.tracker = touch.TouchTracker()
        self.raw_gestures = None
        self.status = {
            "running": True, "pid": os.getpid(), "version": __version__,
            "started": time.time(), "connected": False, "device": None, "path": None,
            "battery": None, "error": None, "last_gesture": None, "last_action": None,
            "last_time": None,
        }
        self._touchpad_settings = None
        self._last_scan = self._last_cfg = self._last_battery = 0.0

    # --- status ------------------------------------------------------------
    def _write_status(self):
        try:
            config.write_status(self.status)
        except OSError as exc:
            log.debug("não foi possível gravar status: %s", exc)

    def _set_error(self, message):
        if self.status["error"] != message:
            if message:
                log.error(message)
            self.status["error"] = message
            self._write_status()

    def _notify(self, gesture, label):
        self.status.update(last_gesture=gesture, last_action=label, last_time=time.time())
        self._write_status()

    def _natural_scroll(self):
        if self._touchpad_settings is None:
            try:
                import gi
                gi.require_version("Gio", "2.0")
                from gi.repository import Gio
                self._touchpad_settings = Gio.Settings.new("org.gnome.desktop.peripherals.touchpad")
            except Exception:
                self._touchpad_settings = False
        if self._touchpad_settings is False:
            return True
        return self._touchpad_settings.get_boolean("natural-scroll")

    # --- dispositivos ------------------------------------------------------
    def _ensure_vinput(self):
        if self.vinput is not None:
            return True
        try:
            self.vinput = VirtualInput()
        except (UInputError, OSError) as exc:
            self._set_error(f"Sem acesso a /dev/uinput ({exc.strerror or exc}). "
                            "Rode o install.sh para instalar as regras de permissão.")
            return False
        self.executor = actions.Executor(self.vinput)
        self.engine = gestures.GestureEngine(self.vinput, self.executor, self._notify,
                                             self._natural_scroll)
        self.engine.configure(self.cfg)
        return True

    def _connect(self):
        candidates = dev.find_trackpads(self.cfg["device"].get("any_touchpad", False))
        if not candidates:
            if self.status["connected"] or self.status["error"]:
                self.status.update(connected=False, device=None, path=None, battery=None)
                self._set_error(None)
                self._write_status()
            return
        opened, error = [], None
        for cand in candidates:
            try:
                opened.append((cand, dev.RawReader(cand.path)))
            except PermissionError:
                error = error or (f"Sem permissão para ler {cand.path}. "
                                  "Rode o install.sh (regra udev) e faça login novamente se necessário.")
            except OSError as exc:
                error = error or f"Falha ao abrir {cand.path}: {exc.strerror}"
        if not opened:
            self._set_error(error)
            return
        if len(opened) == 1:
            self._attach(*opened[0])
            return
        # O mesmo trackpad em vários nós: escuta todos e fica com o que receber o primeiro toque.
        self.probe = opened
        for cand, raw in opened:
            self.sel.register(raw, selectors.EVENT_READ, ("probe", raw))
        first = opened[0][0]
        self.status.update(connected=True, device=first.name, path=None, battery=dev.battery_level(first))
        self._set_error(None)
        self._write_status()
        log.info("%s aparece em %d nós (%s); o primeiro toque escolhe qual usar", first.name,
                 len(opened), ", ".join(c.path for c, _ in opened))

    def _close_probe(self, keep=None):
        for _cand, raw in self.probe:
            if raw is keep:
                continue
            try:
                self.sel.unregister(raw)
            except (KeyError, ValueError):
                pass
            raw.close()
        self.probe = []

    def _on_probe(self, raw):
        entry = next((e for e in self.probe if e[1] is raw), None)
        if entry is None:
            return
        try:
            events = raw.read()
        except OSError:
            # Esse nó sumiu; os outros continuam em observação.
            self.sel.unregister(raw)
            raw.close()
            self.probe.remove(entry)
            if not self.probe:
                self.status.update(connected=False, device=None, path=None, battery=None)
                self._write_status()
            return
        if not any(dev.is_touch_event(etype, code) for _t, etype, code, _v in events):
            return
        self._close_probe(keep=raw)
        self.sel.unregister(raw)
        self._attach(entry[0], raw, events)

    def _attach(self, found, raw, replay=()):
        try:
            source = li.GestureSource(found.path)
        except (OSError, li.LibinputError) as exc:
            raw.close()
            self._set_error(f"libinput: {exc}")
            return
        self.device, self.raw, self.source = found, raw, source
        self.tracker.reset()
        self.raw_gestures = touch.RawGestures(
            raw.x, raw.y, raw.pressure,
            on_gesture=self.engine.trigger,
            on_inertia=self.engine.start_inertia,
            on_touch_down=self.engine.touch_down,
            on_count=self.engine.finger_count)
        self.raw_gestures.configure(self.cfg)
        self.sel.register(raw, selectors.EVENT_READ, "raw")
        self.sel.register(source.fileno(), selectors.EVENT_READ, "libinput")
        self.status.update(connected=True, device=found.name, path=found.path,
                           battery=dev.battery_level(found))
        self._set_error(None)
        self._write_status()
        log.info("conectado: %s (%s) — área %.0f×%.0f mm", found.name, found.path,
                 raw.x.span / raw.x.resolution, raw.y.span / raw.y.resolution)
        # Eventos lidos enquanto o nó era escolhido: entram no rastreador para não perder o toque.
        self._feed_raw(replay)

    def _disconnect(self, reason=""):
        if self.probe:
            self._close_probe()
            self.status.update(connected=False, device=None, path=None, battery=None)
            self._write_status()
        if self.device is None:
            return
        log.info("desconectado: %s %s", self.device.name, reason)
        if self.engine:
            self.engine.release_all()
        for obj in (self.raw, self.source.fileno() if self.source else None):
            if obj is not None:
                try:
                    self.sel.unregister(obj)
                except (KeyError, ValueError):
                    pass
        if self.raw:
            self.raw.close()
        if self.source:
            self.source.close()
        self.device = self.raw = self.source = self.raw_gestures = None
        self.status.update(connected=False, device=None, path=None, battery=None)
        self._write_status()

    # --- leitura -----------------------------------------------------------
    def _on_raw(self):
        try:
            events = self.raw.read()
        except OSError:
            self._disconnect("(dispositivo removido)")
            return
        self._feed_raw(events)

    def _feed_raw(self, events):
        for t, etype, code, value in events:
            frame = self.tracker.feed(t, etype, code, value)
            if frame is not None:
                self.raw_gestures.frame(t, frame, self.tracker.button)

    def _on_libinput(self):
        for ev in self.source.read():
            if self.debug:
                log.debug("%r", ev)
            self.engine.handle(ev)
        if self.source.removed:
            self._disconnect("(libinput)")

    # --- manutenção periódica ---------------------------------------------
    def _periodic(self, now):
        if now - self._last_cfg >= CONFIG_INTERVAL:
            self._last_cfg = now
            m = config.mtime()
            if m != self.cfg_mtime:
                self.cfg_mtime = m
                self.reload()
        if now - self._last_scan >= SCAN_INTERVAL:
            self._last_scan = now
            if self._ensure_vinput():
                if self.probe:
                    if not all(os.path.exists(c.path) for c, _ in self.probe):
                        self._disconnect("(nó sumiu)")
                elif self.device is None:
                    self._connect()
                elif not os.path.exists(self.device.path):
                    self._disconnect("(nó sumiu)")
        if self.device is not None and now - self._last_battery >= BATTERY_INTERVAL:
            self._last_battery = now
            battery = dev.battery_level(self.device)
            if battery != self.status["battery"]:
                self.status["battery"] = battery
                self._write_status()

    def reload(self):
        self.cfg = config.load()
        if self.engine:
            self.engine.configure(self.cfg)
        if self.raw_gestures:
            self.raw_gestures.configure(self.cfg)
        log.info("configuração recarregada")

    def stop(self, *_):
        self.running = False

    def run(self):
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        signal.signal(signal.SIGHUP, lambda *_: self.reload())
        self._write_status()
        log.info("utrackpad %s iniciado", __version__)
        try:
            while self.running:
                now = time.monotonic()
                self._periodic(now)
                timeout = 0.5
                if self.engine is not None:
                    deadline = self.engine.next_deadline()
                    if deadline is not None:
                        timeout = max(0.0, min(timeout, deadline - now))
                if self.sel.get_map():
                    ready = self.sel.select(timeout)
                else:
                    time.sleep(timeout)
                    ready = []
                for key, _ in ready:
                    if isinstance(key.data, tuple):
                        self._on_probe(key.data[1])
                        continue
                    if self.device is None:
                        break
                    if key.data == "raw":
                        self._on_raw()
                    elif key.data == "libinput":
                        self._on_libinput()
                if self.engine is not None:
                    self.engine.tick()
        finally:
            self._disconnect("(encerrando)")
            if self.vinput:
                self.vinput.close()
            self.status.update(running=False, connected=False)
            self._write_status()
            log.info("utrackpad encerrado")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="utrackpad-daemon", description="Serviço de gestos do utrackpad")
    parser.add_argument("--debug", action="store_true", help="mostra os eventos de gesto")
    parser.add_argument("--list-devices", action="store_true", help="lista os dispositivos de entrada")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    if args.list_devices:
        for d in dev.list_devices():
            flags = []
            if d.is_magic_trackpad:
                flags.append("MAGIC TRACKPAD")
            elif d.is_touchpad:
                flags.append("touchpad")
            print(f"{d.path:22} {d.vendor:04x}:{d.product:04x}  {d.name}  {' '.join(flags)}")
        return 0
    Daemon(debug=args.debug).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
