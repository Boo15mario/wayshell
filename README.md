# wayshell

An accessible GTK4 shell for [MiracleWM](https://github.com/miracle-wm/miracle-wm)
— a top panel, an application launcher, and a MiracleWM i3-IPC client —
built for the Access OS WM edition.

## Why

MiracleWM's stock shell (QuickShell / DankMaterialShell) exposes zero
AT-SPI, so a screen reader sees none of it. Wayshell replaces that
shell with plain GTK components that Orca can read: every control is
a named, navigable widget.

## Components

| installed name | what |
|---|---|
| `wayshell-panel` | GTK top panel: an Applications button, one button per workspace (read live from MiracleWM's IPC socket), and a clock. A layer-shell surface (top layer, top-anchored, exclusive zone) when gtk4-layer-shell is available; falls back to a plain window otherwise and records the mode in `~/.cache/wayshell-panel.mode`. |
| `wayshell-launcher` | Application launcher: apps from the standard `.desktop` locations via Gio.AppInfo, live type-to-filter, Down/Up between the search entry and the result list, Enter launches and closes, Escape closes. Every row is a named list item, so Orca announces the narrowing list as you type. |
| `wayshell.miracle_ipc` | Dependency-free Python client for MiracleWM's i3 IPC socket (wire protocol implemented directly: RUN_COMMAND, GET_WORKSPACES, GET_VERSION, workspace-event subscription). |

The Python modules install under `/usr/lib/wayshell/wayshell/`; the
two `/usr/bin` commands are thin wrappers that run them.

## Session integration

MiracleWM's shell is entirely config-driven: DankMaterialShell
starts only from `startup_apps` in `~/.config/miracle-wm/config.yaml`.
`data/miracle-wm-config.yaml` in this repo is a complete session
config that starts the Wayshell panel instead of
`miracle-wm-dms-session`, drops the DMS keybinds, and binds Super+A
to the launcher. The Access OS image seeds the same configuration
(via the access-os-config package, extended with the other session
components) so DMS's first-run config copy never happens.

### The LD_PRELOAD gotcha

From Python, GTK loads libwayland before gtk4-layer-shell, which
then refuses to initialise ("Failed to initialize layer surface ...
linked after libwayland") and the panel silently degrades to a
tiled window. Fix, verified in the VM: start the panel with
`LD_PRELOAD=/usr/lib64/libgtk4-layer-shell.so.0`. The session config
carries that form, and the `wayshell-panel` wrapper sets it too when
it is unset.

### Compositor quirks found (prototype testing, 2026-12-17)

- MiracleWM's IPC parser does **not** implement i3's
  `workspace number N` form — it created a workspace literally named
  "number". The panel sends `workspace <name>`.
- `miraclemsg` cannot find the IPC socket from a bare environment;
  the native client globs `$XDG_RUNTIME_DIR/miracle-wm-ipc.<uid>.<pid>.sock`
  (the pid varies).
- Empty workspaces vanish when unfocused (i3-like), so the panel's
  button list shrinks accordingly.

## Status

The launcher, panel, and IPC client were prototyped and tested with
Orca end to end in a KVM VM running the Fedora 45 MiracleWM live spin
(miracle-wm 0.11.0, GTK 4.24.1) on December 17, 2026: AT-SPI walks
showed full named trees for both components (the QuickShell shell
showed zero children in the same walks), Orca spoke the launcher's
live filtering and launched Text Editor by keyboard, focus tracking
followed every workspace switch, and the panel autostarted from the
session config after a restart.

Known open items:

- The Super+A custom action is staged from the spin's own schema,
  but under QEMU synthetic input the chord did not fire — and
  neither did the stock Super+D — so a bare-metal keybind check is
  still owed. The panel's Applications button is the verified
  in-session launch path.
- When the launcher closes in the same instant the launched app
  appears, Orca missed the new app's frame-title announcement (a
  close-race; focus tracking itself was correct). A hide-then-quit
  in the launcher is the likely fix.
- The GTK 3 fallback code paths are included but untested; GTK 4 is
  the primary target. Set `WAYSHELL_GTK=3` to force GTK 3.
- Remaining shell pieces live in their own Access OS component
  repos: waylock (session lock), waynotify (notifications),
  wayosd (volume/brightness OSD), waytray (tray/status).

## Packaging

`wayshell.spec` + `.copr/Makefile` in this repo build the Fedora
package in the `boo15mario/access-os` COPR (the access-os-branding
pattern: the Makefile tars the repo as the spec's Source0).

## License

MIT — see [LICENSE](LICENSE).
