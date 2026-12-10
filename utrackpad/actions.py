"""Catálogo de ações que um gesto pode disparar e o executor delas.

Ações do GNOME leem o atalho configurado no próprio sistema (gsettings), então
continuam funcionando mesmo que você tenha mudado os atalhos padrão.
"""

import logging
import shlex
import subprocess

from . import keys

log = logging.getLogger("utrackpad.actions")

WM = "org.gnome.desktop.wm.keybindings"
SHELL = "org.gnome.shell.keybindings"
MEDIA = "org.gnome.settings-daemon.plugins.media-keys"


class Action:
    def __init__(self, aid, label, category, kind, data=None, repeatable=False, needs_arg=None):
        self.id = aid
        self.label = label
        self.category = category
        self.kind = kind            # none | gnome | keys | button | overview | special | custom
        self.data = data
        self.repeatable = repeatable
        self.needs_arg = needs_arg  # None | "keys" | "command"


ACTIONS = [
    Action("none", "Nenhuma", "", "none"),
    # Sistema / área de trabalho
    Action("overview_open", "Abrir visão geral (Mission Control)", "Sistema", "overview", "open"),
    Action("overview_close", "Fechar visão geral", "Sistema", "overview", "close"),
    Action("overview_toggle", "Alternar visão geral", "Sistema", "overview", "toggle"),
    Action("app_grid", "Grade de aplicativos (Launchpad)", "Sistema", "gnome",
           (SHELL, "toggle-application-view", "super+a")),
    Action("show_desktop", "Mostrar a área de trabalho", "Sistema", "gnome",
           (WM, "show-desktop", "ctrl+super+d")),
    Action("notifications", "Central de notificações", "Sistema", "gnome",
           (SHELL, "toggle-message-tray", "super+v")),
    Action("quick_settings", "Configurações rápidas", "Sistema", "gnome",
           (SHELL, "toggle-quick-settings", "super+s")),
    Action("workspace_left", "Área de trabalho à esquerda", "Sistema", "gnome",
           (WM, "switch-to-workspace-left", "super+Page_Up"), repeatable=True),
    Action("workspace_right", "Área de trabalho à direita", "Sistema", "gnome",
           (WM, "switch-to-workspace-right", "super+Page_Down"), repeatable=True),
    Action("workspace_up", "Área de trabalho acima", "Sistema", "gnome",
           (WM, "switch-to-workspace-up", "ctrl+alt+Up"), repeatable=True),
    Action("workspace_down", "Área de trabalho abaixo", "Sistema", "gnome",
           (WM, "switch-to-workspace-down", "ctrl+alt+Down"), repeatable=True),
    Action("screenshot", "Captura de tela", "Sistema", "gnome",
           (SHELL, "show-screenshot-ui", "Print")),
    Action("lock_screen", "Bloquear a tela", "Sistema", "gnome", (MEDIA, "screensaver", "super+l")),
    Action("run_dialog", "Executar comando (Alt+F2)", "Sistema", "gnome",
           (WM, "panel-run-dialog", "alt+F2")),
    # Janelas
    Action("window_switcher", "Alternar janelas (Alt+Tab contínuo)", "Janelas", "special"),
    Action("close_window", "Fechar janela", "Janelas", "gnome", (WM, "close", "alt+F4")),
    Action("minimize", "Minimizar janela", "Janelas", "gnome", (WM, "minimize", "super+h")),
    Action("maximize", "Maximizar / restaurar janela", "Janelas", "gnome",
           (WM, "toggle-maximized", "alt+F10")),
    Action("fullscreen", "Tela cheia", "Janelas", "gnome", (WM, "toggle-fullscreen", "F11")),
    Action("tile_left", "Encaixar janela à esquerda", "Janelas", "keys", "super+Left"),
    Action("tile_right", "Encaixar janela à direita", "Janelas", "keys", "super+Right"),
    # Navegador / abas
    Action("browser_back", "Voltar (página anterior)", "Navegador e abas", "keys", "alt+Left"),
    Action("browser_forward", "Avançar (próxima página)", "Navegador e abas", "keys", "alt+Right"),
    Action("tab_next", "Próxima aba", "Navegador e abas", "keys", "ctrl+Page_Down", True),
    Action("tab_prev", "Aba anterior", "Navegador e abas", "keys", "ctrl+Page_Up", True),
    Action("tab_new", "Nova aba", "Navegador e abas", "keys", "ctrl+t"),
    Action("tab_close", "Fechar aba", "Navegador e abas", "keys", "ctrl+w"),
    Action("tab_reopen", "Reabrir aba fechada", "Navegador e abas", "keys", "ctrl+shift+t"),
    Action("refresh", "Recarregar", "Navegador e abas", "keys", "F5"),
    Action("zoom_in", "Aumentar zoom", "Navegador e abas", "keys", "ctrl+plus", True),
    Action("zoom_out", "Diminuir zoom", "Navegador e abas", "keys", "ctrl+kp_subtract", True),
    Action("zoom_reset", "Zoom normal (100%)", "Navegador e abas", "keys", "ctrl+0"),
    # Mídia
    Action("volume_up", "Aumentar volume", "Mídia", "keys", "XF86AudioRaiseVolume", True),
    Action("volume_down", "Diminuir volume", "Mídia", "keys", "XF86AudioLowerVolume", True),
    Action("mute", "Silenciar", "Mídia", "keys", "XF86AudioMute"),
    Action("play_pause", "Tocar / pausar", "Mídia", "keys", "XF86AudioPlay"),
    Action("next_track", "Próxima faixa", "Mídia", "keys", "XF86AudioNext"),
    Action("prev_track", "Faixa anterior", "Mídia", "keys", "XF86AudioPrev"),
    Action("brightness_up", "Aumentar brilho", "Mídia", "keys", "XF86MonBrightnessUp", True),
    Action("brightness_down", "Diminuir brilho", "Mídia", "keys", "XF86MonBrightnessDown", True),
    # Edição
    Action("copy", "Copiar", "Edição", "keys", "ctrl+c"),
    Action("paste", "Colar", "Edição", "keys", "ctrl+v"),
    Action("undo", "Desfazer", "Edição", "keys", "ctrl+z"),
    Action("redo", "Refazer", "Edição", "keys", "ctrl+shift+z"),
    # Mouse
    Action("middle_click", "Clique do meio", "Mouse", "button", keys.BTN_MIDDLE),
    Action("right_click", "Clique secundário", "Mouse", "button", keys.BTN_RIGHT),
    # Personalizado
    Action("custom_keys", "Atalho de teclado personalizado…", "Personalizado", "custom",
           needs_arg="keys"),
    Action("command", "Executar comando…", "Personalizado", "custom", needs_arg="command"),
]

BY_ID = {a.id: a for a in ACTIONS}


def get(aid):
    return BY_ID.get(aid, BY_ID["none"])


class Executor:
    def __init__(self, vinput):
        self.vinput = vinput
        self._gio = None
        self._schemas = {}
        self._overview_guess = False
        try:
            import gi
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio
            self._gio = Gio
        except (ImportError, ValueError):
            log.warning("PyGObject indisponível: usando atalhos padrão do GNOME")

    # --- gsettings ---------------------------------------------------------
    def _settings(self, schema):
        if self._gio is None:
            return None
        if schema not in self._schemas:
            source = self._gio.SettingsSchemaSource.get_default()
            found = source.lookup(schema, True) if source else None
            self._schemas[schema] = self._gio.Settings.new(schema) if found else None
        return self._schemas[schema]

    def gnome_binding(self, schema, key, fallback):
        settings = self._settings(schema)
        if settings is not None and settings.props.settings_schema.has_key(key):
            value = settings.get_value(key).unpack()
            if isinstance(value, str):
                value = [value] if value else []
            for accel in value or []:
                if keys.is_valid_combo(accel):
                    return accel
        return fallback

    # --- visão geral (consulta o estado real via D-Bus) -------------------
    def overview_active(self):
        if self._gio is None:
            return None
        try:
            GLib = __import__("gi.repository.GLib", fromlist=["GLib"])
            bus = self._gio.bus_get_sync(self._gio.BusType.SESSION, None)
            reply = bus.call_sync(
                "org.gnome.Shell", "/org/gnome/Shell", "org.freedesktop.DBus.Properties", "Get",
                GLib.Variant("(ss)", ("org.gnome.Shell", "OverviewActive")),
                GLib.VariantType.new("(v)"), self._gio.DBusCallFlags.NONE, 300, None)
            return bool(reply.unpack()[0])
        except Exception:
            return None

    def _toggle_overview(self):
        accel = self.gnome_binding(SHELL, "toggle-overview", "")
        if accel:
            self.vinput.tap(accel)
            return
        overlay = "Super_L"
        settings = self._settings("org.gnome.mutter")
        if settings is not None:
            overlay = settings.get_string("overlay-key") or "Super_L"
        self.vinput.tap(overlay)

    # --- execução ----------------------------------------------------------
    def run(self, action_id, arg=""):
        action = get(action_id)
        kind = action.kind
        if kind == "none":
            return None
        if kind == "keys":
            self.vinput.tap(action.data)
        elif kind == "gnome":
            schema, key, fallback = action.data
            self.vinput.tap(self.gnome_binding(schema, key, fallback))
        elif kind == "button":
            self.vinput.click(action.data)
        elif kind == "overview":
            active = self.overview_active()
            if active is None:
                # O Shell às vezes demora a responder durante a animação: usa o último
                # estado que nós mesmos deixamos.
                active = self._overview_guess
            mode = action.data
            if (mode == "toggle" or (mode == "open" and active is not True)
                    or (mode == "close" and active is True)):
                self._toggle_overview()
                self._overview_guess = not active
            elif mode == "close":
                return None
        elif kind == "custom":
            if action.needs_arg == "keys":
                if arg.strip():
                    self.vinput.tap(arg)
            elif action.needs_arg == "command" and arg.strip():
                subprocess.Popen(["/bin/sh", "-c", arg], start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
                log.info("comando executado: %s", shlex.quote(arg))
        return action.label
