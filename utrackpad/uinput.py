"""Teclado e mouse virtuais via /dev/uinput (Python puro, sem dependências).

Funciona tanto em X11 quanto em Wayland, pois os eventos entram no kernel
como se viessem de um dispositivo físico.
"""

import fcntl
import os
import struct
import time

from . import keys

EV_SYN, EV_KEY, EV_REL = 0x00, 0x01, 0x02
SYN_REPORT = 0
REL_X, REL_Y = 0x00, 0x01
REL_HWHEEL, REL_WHEEL = 0x06, 0x08
REL_WHEEL_HI_RES, REL_HWHEEL_HI_RES = 0x0B, 0x0C

UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_SET_RELBIT = 0x40045566
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502

BUS_VIRTUAL = 0x06
_EVENT = struct.Struct("llHHi")


class UInputError(OSError):
    pass


class _Device:
    def __init__(self, name, product, evbits, keybits=(), relbits=()):
        try:
            self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        except OSError as exc:
            raise UInputError(exc.errno, f"não foi possível abrir /dev/uinput: {exc.strerror}") from exc
        try:
            for ev in evbits:
                fcntl.ioctl(self.fd, UI_SET_EVBIT, ev)
            for code in keybits:
                fcntl.ioctl(self.fd, UI_SET_KEYBIT, code)
            for code in relbits:
                fcntl.ioctl(self.fd, UI_SET_RELBIT, code)
            # struct uinput_user_dev (interface legada, suportada por todos os kernels)
            user_dev = struct.pack("80sHHHHI256i", name.encode()[:79], BUS_VIRTUAL,
                                   0x7574, product, 1, 0, *([0] * 256))
            os.write(self.fd, user_dev)
            fcntl.ioctl(self.fd, UI_DEV_CREATE)
        except OSError:
            os.close(self.fd)
            raise

    def emit(self, etype, code, value):
        os.write(self.fd, _EVENT.pack(0, 0, etype, code, value))

    def syn(self):
        self.emit(EV_SYN, SYN_REPORT, 0)

    def close(self):
        if self.fd is not None:
            try:
                fcntl.ioctl(self.fd, UI_DEV_DESTROY)
            except OSError:
                pass
            os.close(self.fd)
            self.fd = None


class VirtualInput:
    """Par teclado + ponteiro virtuais."""

    def __init__(self):
        key_codes = [c for c in range(1, 249)]
        self.kbd = _Device("utrackpad virtual keyboard", 1, [EV_SYN, EV_KEY], key_codes)
        try:
            self.ptr = _Device(
                "utrackpad virtual pointer", 2, [EV_SYN, EV_KEY, EV_REL],
                [keys.BTN_LEFT, keys.BTN_RIGHT, keys.BTN_MIDDLE],
                [REL_X, REL_Y, REL_WHEEL, REL_HWHEEL, REL_WHEEL_HI_RES, REL_HWHEEL_HI_RES])
        except OSError:
            self.kbd.close()
            raise
        self.held_keys = set()
        self.held_buttons = set()
        self._frac = [0.0, 0.0, 0.0, 0.0]  # x, y, wheel, hwheel (resto fracionário)
        self._legacy = [0, 0]
        time.sleep(0.15)  # dá tempo para o servidor gráfico registrar os dispositivos

    # --- teclado -----------------------------------------------------------
    def key_down(self, code):
        self.kbd.emit(EV_KEY, code, 1)
        self.kbd.syn()
        self.held_keys.add(code)

    def key_up(self, code):
        self.kbd.emit(EV_KEY, code, 0)
        self.kbd.syn()
        self.held_keys.discard(code)

    def tap_codes(self, codes):
        for c in codes:
            self.kbd.emit(EV_KEY, c, 1)
            self.kbd.syn()
        time.sleep(0.012)
        for c in reversed(codes):
            self.kbd.emit(EV_KEY, c, 0)
            self.kbd.syn()

    def tap(self, combo):
        self.tap_codes(keys.parse_combo(combo))

    # --- ponteiro ----------------------------------------------------------
    def button(self, code, pressed):
        self.ptr.emit(EV_KEY, code, 1 if pressed else 0)
        self.ptr.syn()
        if pressed:
            self.held_buttons.add(code)
        else:
            self.held_buttons.discard(code)

    def click(self, code):
        self.button(code, True)
        time.sleep(0.01)
        self.button(code, False)

    def move(self, dx, dy):
        fx = self._frac[0] + dx
        fy = self._frac[1] + dy
        ix, iy = int(fx), int(fy)
        self._frac[0], self._frac[1] = fx - ix, fy - iy
        if ix:
            self.ptr.emit(EV_REL, REL_X, ix)
        if iy:
            self.ptr.emit(EV_REL, REL_Y, iy)
        if ix or iy:
            self.ptr.syn()

    def scroll(self, notches_v, notches_h=0.0):
        """Rolagem suave em "dentes" de roda (fracionário). Positivo = cima/direita."""
        v = self._frac[2] + notches_v * 120.0
        h = self._frac[3] + notches_h * 120.0
        iv, ih = int(v), int(h)
        self._frac[2], self._frac[3] = v - iv, h - ih
        sent = False
        if iv:
            self.ptr.emit(EV_REL, REL_WHEEL_HI_RES, iv)
            sent = True
        if ih:
            self.ptr.emit(EV_REL, REL_HWHEEL_HI_RES, ih)
            sent = True
        # Dentes inteiros também no eixo legado, para apps antigos.
        self._wheel_legacy(iv, ih)
        if sent:
            self.ptr.syn()

    def _wheel_legacy(self, iv, ih):
        self._legacy[0] += iv
        self._legacy[1] += ih
        nv = int(self._legacy[0] / 120)
        nh = int(self._legacy[1] / 120)
        if nv:
            self.ptr.emit(EV_REL, REL_WHEEL, nv)
            self._legacy[0] -= nv * 120
        if nh:
            self.ptr.emit(EV_REL, REL_HWHEEL, nh)
            self._legacy[1] -= nh * 120

    def wheel_notch(self, direction):
        """Um dente inteiro de roda (para zoom com Ctrl)."""
        self.ptr.emit(EV_REL, REL_WHEEL, direction)
        self.ptr.emit(EV_REL, REL_WHEEL_HI_RES, 120 * direction)
        self.ptr.syn()

    # --- limpeza -----------------------------------------------------------
    def release_all(self):
        for code in list(self.held_buttons):
            self.button(code, False)
        for code in list(self.held_keys):
            self.key_up(code)

    def close(self):
        try:
            self.release_all()
        except OSError:
            pass
        self.ptr.close()
        self.kbd.close()
