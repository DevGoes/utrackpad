"""Nomes de teclas -> códigos do kernel Linux (linux/input-event-codes.h).

Aceita combinações como "ctrl+shift+t", "super+Page_Down" e aceleradores GTK
como "<Super><Alt>Right" (formato usado pelo gsettings do GNOME).
"""

import re

KEY_CODES = {
    "esc": 1, "escape": 1,
    "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10, "0": 11,
    "minus": 12, "-": 12, "equal": 13, "=": 13,
    "backspace": 14, "tab": 15,
    "q": 16, "w": 17, "e": 18, "r": 19, "t": 20, "y": 21, "u": 22, "i": 23, "o": 24, "p": 25,
    "bracketleft": 26, "[": 26, "bracketright": 27, "]": 27,
    "return": 28, "enter": 28,
    "ctrl": 29, "control": 29, "primary": 29, "control_l": 29,
    "a": 30, "s": 31, "d": 32, "f": 33, "g": 34, "h": 35, "j": 36, "k": 37, "l": 38,
    "semicolon": 39, ";": 39, "apostrophe": 40, "'": 40, "grave": 41, "`": 41,
    "shift": 42, "shift_l": 42, "backslash": 43, "\\": 43,
    "z": 44, "x": 45, "c": 46, "v": 47, "b": 48, "n": 49, "m": 50,
    "comma": 51, ",": 51, "period": 52, "dot": 52, ".": 52, "slash": 53, "/": 53,
    "shift_r": 54, "kp_multiply": 55,
    "alt": 56, "alt_l": 56, "space": 57, "capslock": 58, "caps_lock": 58,
    "f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64, "f7": 65, "f8": 66,
    "f9": 67, "f10": 68, "num_lock": 69, "scroll_lock": 70,
    "kp_subtract": 74, "kp_minus": 74, "kp_add": 78, "kp_plus": 78, "plus": 78,
    "f11": 87, "f12": 88, "kp_enter": 96, "ctrl_r": 97, "control_r": 97,
    "kp_divide": 98, "print": 99, "sysrq": 99, "alt_r": 100, "altgr": 100,
    "home": 102, "up": 103, "page_up": 104, "pageup": 104, "prior": 104,
    "left": 105, "right": 106, "end": 107, "down": 108,
    "page_down": 109, "pagedown": 109, "next": 109,
    "insert": 110, "delete": 111,
    "xf86audiomute": 113, "mute": 113,
    "xf86audiolowervolume": 114, "volumedown": 114,
    "xf86audioraisevolume": 115, "volumeup": 115,
    "pause": 119,
    "super": 125, "super_l": 125, "meta": 125, "win": 125, "logo": 125, "cmd": 125,
    "super_r": 126, "menu": 127,
    "xf86back": 158, "back": 158, "xf86forward": 159, "forward": 159,
    "xf86audionext": 163, "nextsong": 163,
    "xf86audioplay": 164, "playpause": 164,
    "xf86audioprev": 165, "previoussong": 165,
    "xf86monbrightnessdown": 224, "brightnessdown": 224,
    "xf86monbrightnessup": 225, "brightnessup": 225,
}

MODIFIER_CODES = {29, 42, 54, 56, 97, 100, 125, 126}

BTN_LEFT = 0x110
BTN_RIGHT = 0x111
BTN_MIDDLE = 0x112

_ACCEL_RE = re.compile(r"<([^>]+)>")


class KeyParseError(ValueError):
    pass


def parse_combo(text):
    """Converte "ctrl+alt+Right" ou "<Control><Alt>Right" em lista de códigos.

    Modificadores vêm primeiro, na ordem em que aparecem.
    """
    text = (text or "").strip()
    if not text:
        raise KeyParseError("atalho vazio")
    names = []
    if "<" in text:
        names.extend(m.lower() for m in _ACCEL_RE.findall(text))
        rest = _ACCEL_RE.sub("", text).strip()
        if rest:
            names.append(rest)
    else:
        # "ctrl++" -> ["ctrl", "+"]
        parts = text.split("+")
        names = [p for p in parts if p != ""]
        if text.endswith("++") or text == "+":
            names.append("plus")
    codes = []
    for name in names:
        key = name.strip().lower()
        if key not in KEY_CODES:
            raise KeyParseError(f"tecla desconhecida: {name!r}")
        codes.append(KEY_CODES[key])
    if not codes:
        raise KeyParseError("atalho vazio")
    mods = [c for c in codes if c in MODIFIER_CODES]
    others = [c for c in codes if c not in MODIFIER_CODES]
    return mods + others


def is_valid_combo(text):
    try:
        parse_combo(text)
        return True
    except KeyParseError:
        return False
