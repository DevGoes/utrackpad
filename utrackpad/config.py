"""Configuração do utrackpad: valores padrão, leitura e gravação em JSON.

O arquivo fica em ~/.config/utrackpad/config.json. O daemon observa a data de
modificação do arquivo e recarrega sozinho quando a interface salva.
"""

import copy
import json
import os
import tempfile

CONFIG_DIR = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "utrackpad")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

RUNTIME_DIR = os.path.join(
    os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/utrackpad-{os.getuid()}", "utrackpad")
STATUS_FILE = os.path.join(RUNTIME_DIR, "status.json")


def _g(action, arg=""):
    return {"action": action, "arg": arg}


# Padrões inspirados no macOS (o conteúdo "segue os dedos").
DEFAULTS = {
    "version": 1,
    "device": {
        # Se True, também usa trackpads que não são da Apple (ex.: o do notebook).
        "any_touchpad": False,
    },
    "features": {
        "pinch_zoom": True,          # pinça com 2 dedos = zoom (Ctrl + roda)
        "three_finger_drag": False,  # arrastar janelas/itens com 3 dedos
        "page_swipe": True,          # 2 dedos para os lados = voltar/avançar
        "edge_swipe": True,          # 2 dedos a partir da borda direita
        "force_click": False,        # clique com força = ação
        "inertia": False,            # rolagem com inércia
    },
    "gestures": {
        "swipe3_left": _g("workspace_right"),
        "swipe3_right": _g("workspace_left"),
        "swipe3_up": _g("overview_open"),
        "swipe3_down": _g("overview_close"),
        "swipe4_left": _g("window_switcher"),
        "swipe4_right": _g("window_switcher"),
        "swipe4_up": _g("app_grid"),
        "swipe4_down": _g("show_desktop"),
        "pinch3_in": _g("none"),
        "pinch3_out": _g("none"),
        "pinch4_in": _g("app_grid"),
        "pinch4_out": _g("show_desktop"),
        "rotate_left": _g("none"),
        "rotate_right": _g("none"),
        "twofinger_left": _g("browser_forward"),
        "twofinger_right": _g("browser_back"),
        "edge_right": _g("notifications"),
        "force_click": _g("none"),
    },
    "tuning": {
        "swipe_threshold_mm": 18.0,
        "flick_min_mm": 4.0,          # deslize rápido: distância mínima...
        "flick_speed_mm_s": 20.0,     # ...e velocidade média mínima para disparar ao soltar
        "pinch_threshold": 0.22,
        "rotate_threshold_deg": 40.0,
        "zoom_sensitivity": 1.0,
        "drag_speed": 1.0,
        "drag_release_delay_ms": 600,
        "page_swipe_threshold_mm": 32.0,
        "edge_size_pct": 8.0,
        "force_threshold": 0.45,
        "inertia_strength": 1.0,
        "inertia_friction": 3.5,
    },
}


def _merge(base, override):
    """Mescla recursivamente, mantendo chaves novas dos padrões."""
    out = copy.deepcopy(base)
    if not isinstance(override, dict):
        return out
    for key, value in override.items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            if key == "gestures":
                for gk, gv in value.items():
                    if isinstance(gv, dict) and "action" in gv:
                        out[key][gk] = {"action": str(gv["action"]), "arg": str(gv.get("arg", ""))}
            else:
                out[key] = _merge(out[key], value)
        elif key in out:
            out[key] = value
    return out


def load():
    try:
        with open(CONFIG_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    return _merge(DEFAULTS, data)


def save(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=CONFIG_DIR, prefix=".config-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG_FILE)


def mtime():
    try:
        return os.stat(CONFIG_FILE).st_mtime_ns
    except OSError:
        return 0


def write_status(status):
    os.makedirs(RUNTIME_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=RUNTIME_DIR, prefix=".status-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(status, fh, ensure_ascii=False)
    os.replace(tmp, STATUS_FILE)


def read_status():
    try:
        with open(STATUS_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None
