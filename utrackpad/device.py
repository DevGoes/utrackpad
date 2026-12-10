"""Descoberta do Magic Trackpad e leitura bruta dos eventos evdev.

Não depende de python-evdev: lê /proc/bus/input/devices e as structs
input_event diretamente.
"""

import fcntl
import glob
import os
import struct

APPLE_VENDORS = {0x05AC, 0x004C}          # USB e Bluetooth
MAGIC_TRACKPADS = {0x030E, 0x0265, 0x0324}  # Magic Trackpad 1, 2 e 2 (USB-C)

# Códigos evdev
EV_SYN, EV_KEY, EV_ABS = 0x00, 0x01, 0x03
SYN_REPORT, SYN_DROPPED = 0, 3
BTN_LEFT = 0x110
BTN_TOUCH = 0x14A
ABS_MT_SLOT = 0x2F
ABS_MT_TOUCH_MAJOR = 0x30
ABS_MT_POSITION_X = 0x35
ABS_MT_POSITION_Y = 0x36
ABS_MT_TRACKING_ID = 0x39
ABS_MT_PRESSURE = 0x3A
INPUT_PROP_POINTER = 0
INPUT_PROP_DIRECT = 1

_EVENT = struct.Struct("llHHi")
_ABSINFO = struct.Struct("6i")


class InputDevice:
    def __init__(self, path, name, bus, vendor, product, props, abs_bits, key_bits, sysfs,
                 uniq="", phys=""):
        self.path = path
        self.name = name
        self.bus = bus
        self.vendor = vendor
        self.product = product
        self.props = props
        self.abs_bits = abs_bits
        self.key_bits = key_bits
        self.sysfs = sysfs
        self.uniq = uniq
        self.phys = phys

    @property
    def is_touchpad(self):
        has_mt = bool(self.abs_bits >> ABS_MT_POSITION_X & 1)
        pointer = bool(self.props >> INPUT_PROP_POINTER & 1)
        direct = bool(self.props >> INPUT_PROP_DIRECT & 1)
        return has_mt and pointer and not direct

    @property
    def is_magic_trackpad(self):
        if self.vendor in APPLE_VENDORS and self.product in MAGIC_TRACKPADS:
            return True
        return "magic trackpad" in self.name.lower() and self.is_touchpad

    @property
    def hardware_id(self):
        """Identifica o aparelho físico (o mesmo trackpad pode expor vários nós)."""
        if self.uniq:
            return ("uniq", self.vendor, self.product, self.uniq)
        if self.phys:
            # "usb-0000:00:14.0-1/input0" e ".../input1" são o mesmo aparelho.
            return ("phys", self.vendor, self.product, self.phys.rsplit("/input", 1)[0])
        return ("path", self.path)

    @property
    def is_virtual(self):
        return self.name.startswith("utrackpad ")

    def __repr__(self):
        return f"<InputDevice {self.path} {self.name!r} {self.vendor:04x}:{self.product:04x}>"


def _bitmask(text):
    words = text.split()
    value = 0
    for word in words:
        value = (value << 64) | int(word, 16)
    return value


def list_devices(proc_path="/proc/bus/input/devices"):
    try:
        with open(proc_path, encoding="utf-8", errors="replace") as fh:
            blocks = fh.read().split("\n\n")
    except OSError:
        return []
    devices = []
    for block in blocks:
        info = {"name": "", "bus": 0, "vendor": 0, "product": 0, "props": 0,
                "abs": 0, "key": 0, "event": None, "sysfs": "",
                "uniq": "", "phys": ""}
        for line in block.splitlines():
            if line.startswith("I:"):
                for part in line[2:].split():
                    k, _, v = part.partition("=")
                    if k in ("Bus", "Vendor", "Product"):
                        info[k.lower()] = int(v, 16)
            elif line.startswith("N: Name="):
                info["name"] = line[len("N: Name="):].strip().strip('"')
            elif line.startswith("U: Uniq="):
                info["uniq"] = line[len("U: Uniq="):].strip()
            elif line.startswith("P: Phys="):
                info["phys"] = line[len("P: Phys="):].strip()
            elif line.startswith("S: Sysfs="):
                info["sysfs"] = "/sys" + line[len("S: Sysfs="):].strip()
            elif line.startswith("H: Handlers="):
                for h in line.split("=", 1)[1].split():
                    if h.startswith("event"):
                        info["event"] = "/dev/input/" + h
            elif line.startswith("B: PROP="):
                info["props"] = _bitmask(line.split("=", 1)[1])
            elif line.startswith("B: ABS="):
                info["abs"] = _bitmask(line.split("=", 1)[1])
            elif line.startswith("B: KEY="):
                info["key"] = _bitmask(line.split("=", 1)[1])
        if info["event"]:
            devices.append(InputDevice(info["event"], info["name"], info["bus"], info["vendor"],
                                       info["product"], info["props"], info["abs"], info["key"],
                                       info["sysfs"], info["uniq"], info["phys"]))
    return devices


def find_trackpads(any_touchpad=False, devices=None):
    """Todos os nós do primeiro trackpad encontrado.

    Em alguns kernels (ex.: 6.8 do Ubuntu 24.04) o Magic Trackpad USB-C ligado por
    cabo aparece em dois nós quase idênticos, e só um deles recebe os toques. Quem
    chama decide qual usar pelo primeiro toque (veja is_touch_event).
    """
    if devices is None:
        devices = list_devices()
    devices = [d for d in devices if not d.is_virtual]
    first = next((d for d in devices if d.is_magic_trackpad), None)
    if first is None and any_touchpad:
        first = next((d for d in devices if d.is_touchpad), None)
    if first is None:
        return []
    hw = first.hardware_id
    return [first] + [d for d in devices if d is not first and d.hardware_id == hw]


def find_trackpad(any_touchpad=False):
    found = find_trackpads(any_touchpad)
    return found[0] if found else None


def is_touch_event(etype, code):
    """Evento que só um nó "vivo" do trackpad envia (dedo encostando ou se movendo)."""
    if etype == EV_ABS:
        return code in (ABS_MT_SLOT, ABS_MT_TRACKING_ID, ABS_MT_POSITION_X, ABS_MT_POSITION_Y)
    return etype == EV_KEY and code in (BTN_TOUCH, BTN_LEFT)


def battery_level(device):
    """Retorna (porcentagem, carregando) do trackpad, ou None se não houver."""
    if device is None:
        return None
    candidates = []
    if device.sysfs:
        # .../input/inputN -> o dispositivo HID pai expõe power_supply/
        parent = os.path.dirname(os.path.dirname(device.sysfs))
        candidates += glob.glob(os.path.join(parent, "power_supply", "*"))
    for ps in glob.glob("/sys/class/power_supply/*"):
        try:
            with open(os.path.join(ps, "model_name"), encoding="utf-8") as fh:
                model = fh.read().strip()
        except OSError:
            continue
        if model and (model == device.name or "trackpad" in model.lower()):
            candidates.append(ps)
    for ps in candidates:
        try:
            with open(os.path.join(ps, "capacity"), encoding="utf-8") as fh:
                cap = int(fh.read().strip())
        except (OSError, ValueError):
            continue
        status = ""
        try:
            with open(os.path.join(ps, "status"), encoding="utf-8") as fh:
                status = fh.read().strip()
        except OSError:
            pass
        return cap, status.lower() == "charging"
    return None


class AbsInfo:
    __slots__ = ("value", "minimum", "maximum", "fuzz", "flat", "resolution")

    def __init__(self, value=0, minimum=0, maximum=0, fuzz=0, flat=0, resolution=0):
        self.value, self.minimum, self.maximum = value, minimum, maximum
        self.fuzz, self.flat, self.resolution = fuzz, flat, resolution

    @property
    def span(self):
        return max(1, self.maximum - self.minimum)


def get_absinfo(fd, code):
    buf = bytearray(_ABSINFO.size)
    request = 0x80184540 + code  # EVIOCGABS(code)
    try:
        fcntl.ioctl(fd, request, buf)
    except OSError:
        return None
    return AbsInfo(*_ABSINFO.unpack(buf))


class RawReader:
    """Abre o nó /dev/input/eventN e entrega eventos (sec, type, code, value)."""

    def __init__(self, path):
        self.path = path
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        self.x = get_absinfo(self.fd, ABS_MT_POSITION_X) or AbsInfo(0, 0, 1000, 0, 0, 0)
        self.y = get_absinfo(self.fd, ABS_MT_POSITION_Y) or AbsInfo(0, 0, 700, 0, 0, 0)
        self.pressure = get_absinfo(self.fd, ABS_MT_PRESSURE)
        if not self.x.resolution:
            self.x.resolution = max(1, round(self.x.span / 160.0))  # ~160 mm de largura
        if not self.y.resolution:
            self.y.resolution = max(1, round(self.y.span / 115.0))

    def fileno(self):
        return self.fd

    def read(self):
        """Lê todos os eventos disponíveis. Levanta OSError se o dispositivo sumir."""
        events = []
        while True:
            try:
                data = os.read(self.fd, _EVENT.size * 64)
            except BlockingIOError:
                break
            if not data:
                break
            for off in range(0, len(data) - _EVENT.size + 1, _EVENT.size):
                sec, usec, etype, code, value = _EVENT.unpack_from(data, off)
                events.append((sec + usec / 1e6, etype, code, value))
        return events

    def close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
