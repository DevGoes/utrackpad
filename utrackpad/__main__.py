"""Ponto de entrada: `python3 -m utrackpad` abre a interface; `--daemon` roda o serviço."""

import sys


def main():
    args = sys.argv[1:]
    if args and args[0] in ("--daemon", "daemon"):
        from .daemon import main as daemon_main
        return daemon_main(args[1:])
    if args and args[0] in ("--list-devices",):
        from .daemon import main as daemon_main
        return daemon_main(["--list-devices"])
    from .gui.app import main as gui_main
    return gui_main([sys.argv[0]] + args)


if __name__ == "__main__":
    sys.exit(main())
