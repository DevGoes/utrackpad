"""Ligação mínima com a libinput via ctypes, só para eventos de gesto.

Usamos um contexto "path" próprio, aberto no mesmo dispositivo que o servidor
gráfico usa. Assim o reconhecimento de pinça x rolagem é idêntico ao do
sistema: quando a libinput decide que é pinça, ela não rola, e vice-versa.
"""

import ctypes
import ctypes.util
import os

GESTURE_SWIPE_BEGIN = 800
GESTURE_SWIPE_UPDATE = 801
GESTURE_SWIPE_END = 802
GESTURE_PINCH_BEGIN = 803
GESTURE_PINCH_UPDATE = 804
GESTURE_PINCH_END = 805
GESTURE_HOLD_BEGIN = 806
GESTURE_HOLD_END = 807
DEVICE_REMOVED = 2

_OPEN_CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
_CLOSE_CB = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_void_p)


class _Interface(ctypes.Structure):
    _fields_ = [("open_restricted", _OPEN_CB), ("close_restricted", _CLOSE_CB)]


class LibinputError(OSError):
    pass


def _load():
    name = ctypes.util.find_library("input") or "libinput.so.10"
    lib = ctypes.CDLL(name, use_errno=True)
    vp, cp, d, i = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_double, ctypes.c_int

    def sig(fn, res, *args):
        f = getattr(lib, fn)
        f.restype = res
        f.argtypes = list(args)

    sig("libinput_path_create_context", vp, ctypes.POINTER(_Interface), vp)
    sig("libinput_path_add_device", vp, vp, cp)
    sig("libinput_unref", vp, vp)
    sig("libinput_get_fd", i, vp)
    sig("libinput_dispatch", i, vp)
    sig("libinput_get_event", vp, vp)
    sig("libinput_event_get_type", i, vp)
    sig("libinput_event_destroy", None, vp)
    sig("libinput_event_get_gesture_event", vp, vp)
    sig("libinput_event_gesture_get_finger_count", i, vp)
    sig("libinput_event_gesture_get_cancelled", i, vp)
    sig("libinput_event_gesture_get_time_usec", ctypes.c_uint64, vp)
    for fn in ("dx", "dy", "dx_unaccelerated", "dy_unaccelerated", "scale", "angle_delta"):
        sig(f"libinput_event_gesture_get_{fn}", d, vp)
    return lib


_lib = None


def lib():
    global _lib
    if _lib is None:
        _lib = _load()
    return _lib


class GestureEvent:
    __slots__ = ("type", "fingers", "cancelled", "time", "dx", "dy", "udx", "udy", "scale", "angle")

    def __repr__(self):
        return (f"<GestureEvent {self.type} f={self.fingers} d=({self.udx:.1f},{self.udy:.1f}) "
                f"scale={self.scale:.2f} angle={self.angle:.1f}>")


class GestureSource:
    """Contexto libinput ligado a um único dispositivo."""

    def __init__(self, path):
        self._lib = lib()

        def _open(p, flags, _data):
            try:
                return os.open(p.decode(), flags)
            except OSError as exc:
                return -exc.errno

        def _close(fd, _data):
            try:
                os.close(fd)
            except OSError:
                pass

        # As callbacks precisam continuar referenciadas enquanto o contexto existir.
        self._iface = _Interface(_OPEN_CB(_open), _CLOSE_CB(_close))
        self._ctx = self._lib.libinput_path_create_context(ctypes.byref(self._iface), None)
        if not self._ctx:
            raise LibinputError(0, "libinput_path_create_context falhou")
        device = self._lib.libinput_path_add_device(self._ctx, path.encode())
        if not device:
            self._lib.libinput_unref(self._ctx)
            self._ctx = None
            raise LibinputError(13, f"a libinput não conseguiu abrir {path} (permissão?)")
        self.removed = False

    def fileno(self):
        return self._lib.libinput_get_fd(self._ctx)

    def read(self):
        L = self._lib
        L.libinput_dispatch(self._ctx)
        out = []
        while True:
            ev = L.libinput_get_event(self._ctx)
            if not ev:
                break
            etype = L.libinput_event_get_type(ev)
            if etype == DEVICE_REMOVED:
                self.removed = True
            elif GESTURE_SWIPE_BEGIN <= etype <= GESTURE_HOLD_END:
                g = L.libinput_event_get_gesture_event(ev)
                ge = GestureEvent()
                ge.type = etype
                ge.fingers = L.libinput_event_gesture_get_finger_count(g)
                ge.time = L.libinput_event_gesture_get_time_usec(g) / 1e6
                ge.cancelled = False
                ge.dx = ge.dy = ge.udx = ge.udy = ge.angle = 0.0
                ge.scale = 1.0
                if etype in (GESTURE_SWIPE_END, GESTURE_PINCH_END, GESTURE_HOLD_END):
                    ge.cancelled = bool(L.libinput_event_gesture_get_cancelled(g))
                if etype in (GESTURE_SWIPE_UPDATE, GESTURE_PINCH_UPDATE):
                    ge.dx = L.libinput_event_gesture_get_dx(g)
                    ge.dy = L.libinput_event_gesture_get_dy(g)
                    ge.udx = L.libinput_event_gesture_get_dx_unaccelerated(g)
                    ge.udy = L.libinput_event_gesture_get_dy_unaccelerated(g)
                if etype in (GESTURE_PINCH_BEGIN, GESTURE_PINCH_UPDATE, GESTURE_PINCH_END):
                    ge.scale = L.libinput_event_gesture_get_scale(g)
                if etype == GESTURE_PINCH_UPDATE:
                    ge.angle = L.libinput_event_gesture_get_angle_delta(g)
                out.append(ge)
            L.libinput_event_destroy(ev)
        return out

    def close(self):
        if self._ctx:
            self._lib.libinput_unref(self._ctx)
            self._ctx = None
