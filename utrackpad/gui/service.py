"""Controle do serviço systemd do usuário (utrackpad.service)."""

import subprocess

UNIT = "utrackpad.service"


def _systemctl(*args):
    try:
        res = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=5)
        return res.returncode, res.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def installed():
    _, out = _systemctl("show", UNIT, "-p", "LoadState", "--value")
    return out == "loaded"


def active():
    return _systemctl("is-active", UNIT)[1] == "active"


def enabled():
    return _systemctl("is-enabled", UNIT)[1] == "enabled"


def set_active(on):
    return _systemctl("start" if on else "stop", UNIT)[0] == 0


def set_enabled(on):
    return _systemctl("enable" if on else "disable", UNIT)[0] == 0


def restart():
    return _systemctl("restart", UNIT)[0] == 0


def logs(lines=200):
    try:
        res = subprocess.run(["journalctl", "--user", "-u", UNIT, "-n", str(lines), "--no-pager",
                              "-o", "short-iso"], capture_output=True, text=True, timeout=5)
        return res.stdout or res.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
