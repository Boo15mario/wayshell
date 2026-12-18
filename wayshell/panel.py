#!/usr/bin/env python3
"""wayshell-panel — accessible GTK top panel for MiracleWM (prototype).

Contents:
  - an "Applications" button that opens wayshell-launcher
  - one button per workspace, read live from MiracleWM's i3 IPC socket
    (get_workspaces); the focused workspace is marked "(current)" in its
    label and ", current" in its accessible name. Activating a button
    switches workspace through the IPC RUN_COMMAND message.
  - a clock label (HH:MM, updated every second)

Positioning: if the GTK layer-shell bindings are importable
(Gtk4LayerShell for GTK 4, GtkLayerShell for GTK 3) the panel is a
layer-shell TOP-layer surface anchored to the top edge with an
exclusive zone. Otherwise it runs as a plain window (which MiracleWM
will tile) — the mode actually used is printed at startup and written
to ~/.cache/wayshell-panel.mode.

NOTE (link order): when run from Python, libwayland is already loaded
by GTK before gtk4-layer-shell, which then refuses to initialise the
layer surface ("Failed to initialize layer surface ... linked after
libwayland"). The fix used by the session config is to start the
panel with LD_PRELOAD=/usr/lib64/libgtk4-layer-shell.so.0 — verified
in the VM: without it the panel falls back to a tiled window, with it
the layer surface initialises with no warnings.

Workspace refresh: subscribes to IPC workspace events on a thread;
if subscribing fails it polls get_workspaces every 2 seconds.
"""
import json
import os
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import gi  # noqa: E402
from gi.repository import Gio, GLib  # noqa: E402

import miracle_ipc  # noqa: E402

FORCE = os.environ.get("WAYSHELL_GTK", os.environ.get("ACCESSOS_GTK", ""))
GTK4 = False
LayerShell = None
LAYER_MODE = "plain-window"
if FORCE != "3":
    try:
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # noqa: E402

        GTK4 = True
        try:
            gi.require_version("Gtk4LayerShell", "1.0")
            from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

            LAYER_MODE = "gtk4-layer-shell"
        except (ValueError, ImportError, AttributeError):
            LayerShell = None
    except (ValueError, ImportError):
        GTK4 = False
if not GTK4:
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk  # noqa: E402

    try:
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell as LayerShell  # noqa: E402

        LAYER_MODE = "gtk-layer-shell"
    except (ValueError, ImportError, AttributeError):
        LayerShell = None


def write_mode_file():
    try:
        cache = os.path.join(GLib.get_user_cache_dir(), "wayshell-panel.mode")
        with open(cache, "w") as fh:
            fh.write("gtk=%s layer=%s\n" % ("4" if GTK4 else "3", LAYER_MODE))
    except Exception:
        pass


class PanelCore:
    """Toolkit-independent panel logic: IPC + state."""

    def __init__(self, on_workspaces_changed):
        self.on_workspaces_changed = on_workspaces_changed
        self.sock_path = None
        self.ipc = None
        self.workspaces = []
        self._connect()

    def _connect(self):
        for _ in range(30):
            self.sock_path = miracle_ipc.find_socket()
            if self.sock_path:
                break
            time.sleep(1)
        if not self.sock_path:
            print("panel: miracle IPC socket not found", file=sys.stderr)
            return
        self.ipc = miracle_ipc.IPC(self.sock_path)
        try:
            ver = self.ipc.get_version()
            print("panel: IPC %s version %s" % (self.sock_path,
                                                json.dumps(ver)))
        except Exception as exc:
            print("panel: IPC get_version failed: %s" % exc, file=sys.stderr)

    def refresh(self):
        if not self.ipc:
            return
        try:
            ws = self.ipc.get_workspaces()
        except Exception as exc:
            print("panel: get_workspaces failed: %s" % exc, file=sys.stderr)
            return
        self.workspaces = ws
        self.on_workspaces_changed(ws)

    def switch_to(self, ws):
        if not self.ipc:
            return
        name = ws.get("name", "")
        # NOTE: MiracleWM's IPC command parser does NOT implement i3's
        # "workspace number N" form — verified in the VM: it created a
        # workspace literally named "number". Plain "workspace <name>"
        # is the form that works (also for numeric names like "1").
        # Hermes finding #16: the name is therefore strictly
        # validated by miracle_ipc.build_workspace_command (single
        # safe token; whitespace/';'/','/quotes rejected) and an
        # unsafe name is never sent to the compositor.
        try:
            cmd = miracle_ipc.build_workspace_command(name)
        except Exception as exc:
            print("panel: refusing workspace switch: %s" % exc,
                  file=sys.stderr)
            return
        try:
            reply = self.ipc.switch_workspace(name)
            print("panel: command %r -> %s" % (cmd, json.dumps(reply)))
        except Exception as exc:
            print("panel: command %r failed: %s" % (cmd, exc),
                  file=sys.stderr)
        # refresh soon after; the event subscription also triggers this
        GLib.timeout_add(300, lambda: (self.refresh(), False)[1])

    def start_events(self):
        """Subscribe to workspace events; fall back to polling."""
        def _event_thread():
            try:
                sock = self.ipc.subscribe_workspace_events()
                while True:
                    try:
                        mtype, _payload = miracle_ipc.IPC.read_event(sock)
                    except TimeoutError:
                        # Bounded event wait expired (Hermes #15):
                        # no event is not a dead endpoint — keep
                        # listening instead of falling back to polling.
                        continue
                    if mtype == miracle_ipc.EVENT_WORKSPACE:
                        GLib.idle_add(self.refresh)
            except Exception as exc:
                print("panel: subscribe failed (%s); polling instead"
                      % exc, file=sys.stderr)
                GLib.timeout_add_seconds(2, self._poll)

        if self.ipc:
            threading.Thread(target=_event_thread, daemon=True).start()

    def _poll(self):
        self.refresh()
        return True


def open_launcher():
    launcher = os.path.join(HERE, "launcher.py")
    try:
        subprocess.Popen([sys.executable, launcher])
    except Exception as exc:
        print("panel: could not start launcher: %s" % exc, file=sys.stderr)


# ---------------------------------------------------------------- GTK 4
if GTK4:

    class PanelApp(Gtk.Application):
        def __init__(self):
            super().__init__(application_id="org.wayshell.Panel",
                             flags=Gio.ApplicationFlags.FLAGS_NONE)
            self.core = None
            self.ws_box = None
            self.clock = None

        def _a11y(self, widget, text):
            try:
                widget.update_property([Gtk.AccessibleProperty.LABEL],
                                       [text])
            except Exception:
                pass

        def do_activate(self):
            win = Gtk.ApplicationWindow(application=self)
            win.set_title("Wayshell Panel")
            win.set_decorated(False)
            if LayerShell is not None:
                LayerShell.init_for_window(win)
                LayerShell.set_namespace(win, "wayshell-panel")
                LayerShell.set_layer(win, LayerShell.Layer.TOP)
                for edge in (LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT,
                             LayerShell.Edge.TOP):
                    LayerShell.set_anchor(win, edge, True)
                try:
                    LayerShell.set_keyboard_mode(
                        win, LayerShell.KeyboardMode.NONE)
                except Exception:
                    pass
                LayerShell.auto_exclusive_zone_enable(win)

            bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            for m in ("top", "bottom"):
                getattr(bar, "set_margin_" + m)(2)
            bar.set_margin_start(6)
            bar.set_margin_end(6)

            apps_btn = Gtk.Button(label="Applications")
            self._a11y(apps_btn, "Applications")
            apps_btn.connect("clicked", lambda _b: open_launcher())
            bar.append(apps_btn)

            self.ws_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                                  spacing=4)
            self._a11y(self.ws_box, "Workspaces")
            bar.append(self.ws_box)

            spacer = Gtk.Box()
            spacer.set_hexpand(True)
            bar.append(spacer)

            self.clock = Gtk.Label(label="--:--")
            self._a11y(self.clock, "Clock")
            bar.append(self.clock)

            win.set_child(bar)
            self.win = win
            win.present()

            self.core = PanelCore(self._render_workspaces)
            self.core.refresh()
            self.core.start_events()
            self._tick()
            GLib.timeout_add_seconds(1, self._tick)

        def _tick(self):
            if self.clock is not None:
                self.clock.set_text(time.strftime("%H:%M"))
            return True

        def _render_workspaces(self, workspaces):
            if self.ws_box is None:
                return
            child = self.ws_box.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                self.ws_box.remove(child)
                child = nxt
            for ws in workspaces:
                name = ws.get("name", "?")
                focused = bool(ws.get("focused"))
                label = "Workspace %s%s" % (name,
                                            " (current)" if focused else "")
                btn = Gtk.Button(label=label)
                self._a11y(btn, label)
                btn.connect("clicked",
                            lambda _b, w=ws: self.core.switch_to(w))
                self.ws_box.append(btn)

    def main():
        write_mode_file()
        print("panel: gtk=4 layer=%s" % LAYER_MODE)
        return PanelApp().run(sys.argv)

# ---------------------------------------------------------------- GTK 3
else:

    class PanelGtk3:
        def __init__(self):
            self.win = Gtk.Window(title="Wayshell Panel")
            self.win.set_decorated(False)
            self.win.connect("destroy", Gtk.main_quit)
            if LayerShell is not None:
                LayerShell.init_for_window(self.win)
                LayerShell.set_namespace(self.win, "wayshell-panel")
                LayerShell.set_layer(self.win, LayerShell.Layer.TOP)
                for edge in (LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT,
                             LayerShell.Edge.TOP):
                    LayerShell.set_anchor(self.win, edge, True)
                try:
                    LayerShell.set_keyboard_mode(
                        self.win, LayerShell.KeyboardMode.NONE)
                except Exception:
                    pass
                LayerShell.auto_exclusive_zone_enable(self.win)

            bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            bar.set_border_width(2)

            apps_btn = Gtk.Button(label="Applications")
            apps_btn.get_accessible().set_name("Applications")
            apps_btn.connect("clicked", lambda _b: open_launcher())
            bar.pack_start(apps_btn, False, False, 0)

            self.ws_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                                  spacing=4)
            self.ws_box.get_accessible().set_name("Workspaces")
            bar.pack_start(self.ws_box, False, False, 0)

            spacer = Gtk.Box()
            bar.pack_start(spacer, True, True, 0)

            self.clock = Gtk.Label(label="--:--")
            self.clock.get_accessible().set_name("Clock")
            bar.pack_start(self.clock, False, False, 0)

            self.win.add(bar)
            self.win.show_all()

            self.core = PanelCore(self._render_workspaces)
            self.core.refresh()
            self.core.start_events()
            self._tick()
            GLib.timeout_add_seconds(1, self._tick)

        def _tick(self):
            self.clock.set_text(time.strftime("%H:%M"))
            return True

        def _render_workspaces(self, workspaces):
            for child in self.ws_box.get_children():
                self.ws_box.remove(child)
            for ws in workspaces:
                name = ws.get("name", "?")
                focused = bool(ws.get("focused"))
                label = "Workspace %s%s" % (name,
                                            " (current)" if focused else "")
                btn = Gtk.Button(label=label)
                btn.get_accessible().set_name(label)
                btn.connect("clicked",
                            lambda _b, w=ws: self.core.switch_to(w))
                self.ws_box.pack_start(btn, False, False, 0)
            self.ws_box.show_all()

    def main():
        write_mode_file()
        print("panel: gtk=3 layer=%s" % LAYER_MODE)
        PanelGtk3()
        Gtk.main()
        return 0


if __name__ == "__main__":
    sys.exit(main())
