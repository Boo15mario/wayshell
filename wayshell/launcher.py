#!/usr/bin/env python3
"""wayshell-launcher — accessible GTK application launcher (prototype).

Lists installed applications (via Gio.AppInfo, i.e. the standard
.desktop files in /usr/share/applications, /usr/local/share/applications
and ~/.local/share/applications), filters them as you type in the
search entry, and launches the selected app with Enter.

Keyboard model:
  - focus starts in the search entry
  - typing filters the list live
  - Down arrow moves focus into the result list (first row selected)
  - Up/Down move within the list; Up on the first row returns to entry
  - Enter in the entry launches the selected (or first) match
  - Enter on a list row launches it
  - Escape closes

Every list row carries the application's display name as its
accessible label so Orca announces it while navigating.

GTK 4 is used when available; a GTK 3 fallback implementation is
included in this same file. Set ACCESSOS_GTK=3 to force GTK 3.
"""
import os
import sys

import gi

from gi.repository import Gio, GLib  # noqa: E402

FORCE = os.environ.get("WAYSHELL_GTK", os.environ.get("ACCESSOS_GTK", ""))
GTK4 = False
if FORCE != "3":
    try:
        gi.require_version("Gtk", "4.0")
        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk, Gtk  # noqa: E402

        GTK4 = True
    except (ValueError, ImportError):
        GTK4 = False
if not GTK4:
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gtk  # noqa: E402


def load_apps():
    """Return a name-sorted list of Gio.AppInfo that should be shown."""
    apps = []
    seen = set()
    for info in Gio.AppInfo.get_all():
        try:
            if not info.should_show():
                continue
            name = info.get_display_name()
            if not name or name in seen:
                continue
            seen.add(name)
            apps.append(info)
        except Exception:
            continue
    apps.sort(key=lambda a: a.get_display_name().casefold())
    return apps


def app_matches(info, query):
    if not query:
        return True
    q = query.casefold()
    hay = [info.get_display_name() or ""]
    try:
        hay.append(info.get_generic_name() or "")
    except Exception:
        pass
    try:
        hay.append(info.get_description() or "")
    except Exception:
        pass
    return any(q in h.casefold() for h in hay)


def launch(info):
    try:
        info.launch([], None)
        return True
    except Exception as exc:  # fall back to the raw Exec line
        print("launch failed for %r: %s" % (info.get_display_name(), exc),
              file=sys.stderr)
        try:
            cmd = info.get_commandline()
            if cmd:
                GLib.spawn_command_line_async(cmd)
                return True
        except Exception as exc2:
            print("fallback launch failed: %s" % exc2, file=sys.stderr)
    return False


# ---------------------------------------------------------------- GTK 4
if GTK4:

    class LauncherApp(Gtk.Application):
        def __init__(self):
            super().__init__(application_id="org.wayshell.Launcher",
                             flags=Gio.ApplicationFlags.FLAGS_NONE)
            self.all_apps = load_apps()
            self.visible = []

        def _set_a11y_label(self, widget, text):
            try:
                widget.update_property([Gtk.AccessibleProperty.LABEL],
                                       [text])
            except Exception:
                pass

        def do_activate(self):
            win = Gtk.ApplicationWindow(application=self)
            win.set_title("Application Launcher")
            win.set_default_size(540, 440)

            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            for m in ("top", "bottom", "start", "end"):
                getattr(box, "set_margin_" + m)(10)

            self.entry = Gtk.Entry()
            self.entry.set_placeholder_text("Type to filter applications")
            self._set_a11y_label(self.entry, "Search applications")
            self.entry.connect("changed", self._on_filter_changed)
            self.entry.connect("activate", self._on_entry_activate)
            ekey = Gtk.EventControllerKey()
            ekey.connect("key-pressed", self._on_entry_key)
            self.entry.add_controller(ekey)

            self.listbox = Gtk.ListBox()
            self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
            self._set_a11y_label(self.listbox, "Applications")
            self.listbox.connect("row-activated", self._on_row_activated)
            lkey = Gtk.EventControllerKey()
            lkey.connect("key-pressed", self._on_list_key)
            self.listbox.add_controller(lkey)

            scrolled = Gtk.ScrolledWindow()
            scrolled.set_child(self.listbox)
            scrolled.set_vexpand(True)

            box.append(self.entry)
            box.append(scrolled)
            win.set_child(box)
            self.win = win

            self._populate("")
            win.present()
            self.entry.grab_focus()

        def _clear_list(self):
            child = self.listbox.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                self.listbox.remove(child)
                child = nxt

        def _populate(self, query):
            self._clear_list()
            self.visible = [a for a in self.all_apps
                            if app_matches(a, query)]
            for info in self.visible:
                name = info.get_display_name()
                label = Gtk.Label(label=name)
                label.set_xalign(0.0)
                label.set_margin_top(4)
                label.set_margin_bottom(4)
                label.set_margin_start(8)
                row = Gtk.ListBoxRow()
                row.set_child(label)
                row.appinfo = info
                self._set_a11y_label(row, name)
                self.listbox.append(row)
            first = self.listbox.get_row_at_index(0)
            if first is not None:
                self.listbox.select_row(first)

        def _on_filter_changed(self, entry):
            self._populate(entry.get_text().strip())

        def _selected_info(self):
            row = self.listbox.get_selected_row()
            if row is not None:
                return getattr(row, "appinfo", None)
            if self.visible:
                return self.visible[0]
            return None

        def _launch_and_close(self, info):
            if info is not None and launch(info):
                self.win.close()

        def _on_entry_activate(self, entry):
            self._launch_and_close(self._selected_info())

        def _on_row_activated(self, _listbox, row):
            self._launch_and_close(getattr(row, "appinfo", None))

        def _on_entry_key(self, _ctrl, keyval, _code, _state):
            if keyval == Gdk.KEY_Down:
                row = self.listbox.get_selected_row() \
                    or self.listbox.get_row_at_index(0)
                if row is not None:
                    self.listbox.select_row(row)
                    row.grab_focus()
                return True
            if keyval == Gdk.KEY_Escape:
                self.win.close()
                return True
            return False

        def _on_list_key(self, _ctrl, keyval, _code, _state):
            if keyval == Gdk.KEY_Escape:
                self.win.close()
                return True
            if keyval == Gdk.KEY_Up:
                row = self.listbox.get_selected_row()
                if row is not None and row.get_index() == 0:
                    self.entry.grab_focus()
                    return True
            return False

    def main():
        return LauncherApp().run(sys.argv)

# ---------------------------------------------------------------- GTK 3
else:

    class LauncherGtk3:
        def __init__(self):
            self.all_apps = load_apps()
            self.win = Gtk.Window(title="Application Launcher")
            self.win.set_default_size(540, 440)
            self.win.connect("destroy", Gtk.main_quit)

            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            box.set_border_width(10)

            self.entry = Gtk.Entry()
            self.entry.set_placeholder_text("Type to filter applications")
            self.entry.get_accessible().set_name("Search applications")
            self.entry.connect("changed", self._on_filter_changed)
            self.entry.connect("activate", self._on_entry_activate)
            self.entry.connect("key-press-event", self._on_entry_key)

            self.store = Gtk.ListStore(str, object)
            self.tree = Gtk.TreeView(model=self.store)
            renderer = Gtk.CellRendererText()
            column = Gtk.TreeViewColumn("Application", renderer, text=0)
            self.tree.append_column(column)
            self.tree.set_headers_visible(False)
            self.tree.get_accessible().set_name("Applications")
            self.tree.connect("row-activated", self._on_row_activated)
            self.tree.connect("key-press-event", self._on_tree_key)

            scrolled = Gtk.ScrolledWindow()
            scrolled.add(self.tree)
            box.pack_start(self.entry, False, False, 0)
            box.pack_start(scrolled, True, True, 0)
            self.win.add(box)
            self._populate("")
            self.win.show_all()
            self.entry.grab_focus()

        def _populate(self, query):
            self.store.clear()
            for info in self.all_apps:
                if app_matches(info, query):
                    self.store.append([info.get_display_name(), info])
            if len(self.store) > 0:
                self.tree.get_selection().select_path(Gtk.TreePath.new_first())

        def _on_filter_changed(self, entry):
            self._populate(entry.get_text().strip())

        def _selected_info(self):
            _model, it = self.tree.get_selection().get_selected()
            if it is not None:
                return self.store.get_value(it, 1)
            if len(self.store) > 0:
                return self.store.get_value(self.store.get_iter_first(), 1)
            return None

        def _launch_and_close(self, info):
            if info is not None and launch(info):
                self.win.destroy()
                Gtk.main_quit()

        def _on_entry_activate(self, _entry):
            self._launch_and_close(self._selected_info())

        def _on_row_activated(self, _tree, path, _col):
            self._launch_and_close(self.store.get_value(
                self.store.get_iter(path), 1))

        def _on_entry_key(self, _w, event):
            if event.keyval == Gdk.KEY_Down:
                self.tree.grab_focus()
                return True
            if event.keyval == Gdk.KEY_Escape:
                self.win.destroy()
                Gtk.main_quit()
                return True
            return False

        def _on_tree_key(self, _w, event):
            if event.keyval == Gdk.KEY_Escape:
                self.win.destroy()
                Gtk.main_quit()
                return True
            return False

    def main():
        LauncherGtk3()
        Gtk.main()
        return 0


if __name__ == "__main__":
    sys.exit(main())
