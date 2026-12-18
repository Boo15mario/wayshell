# wayshell

An accessible GTK4 shell for [MiracleWM](https://github.com/miracle-wm/miracle-wm) — launcher, panel, and a MiracleWM i3-IPC client — built for the Access OS WM edition.

## Why

MiracleWM's stock shell (QuickShell / DankMaterialShell) exposes zero AT-SPI, so a screen reader sees none of it. wayshell replaces that shell with plain GTK4 components that Orca can read: an application launcher, a top panel with workspace buttons and a clock, and a small dependency-free client for MiracleWM's i3 IPC socket.

## Design notes

- The panel is a layer-shell surface (Gtk4LayerShell, top layer, top-anchored, exclusive zone). From Python, gtk4-layer-shell only initialises with `LD_PRELOAD=/usr/lib64/libgtk4-layer-shell.so.0` — without it the panel silently degrades to a tiled window. The staged session config carries the LD_PRELOAD form.
- Workspace switching goes over MiracleWM's i3 IPC socket (found by glob, e.g. `/run/user/$UID/miracle-wm-ipc.$UID.<pid>.sock`; the pid varies). MiracleWM's IPC parser does not support i3's `workspace number N` syntax — it creates a workspace literally named "number" — so the panel sends `workspace <name>`.
- MiracleWM's shell is entirely config-driven: DankMaterialShell starts only from `startup_apps` in the session config. A wayshell session ships a MiracleWM config that lists the panel in `startup_apps` instead of `miracle-wm-dms-session`, drops the DMS custom actions, and pre-seeds the config so DMS's first-run copy never happens.

## Status

Initial scaffold — no code yet.

A working prototype (launcher, panel, IPC client) was built and Orca-tested end to end in a MiracleWM VM on December 17, 2026: Orca spoke the launcher's live filtering and launched Text Editor by keyboard, and announced panel workspace switches. The prototype code lives on the test host for now and lands here when it is moved over.

## License

MIT — see [LICENSE](LICENSE).
