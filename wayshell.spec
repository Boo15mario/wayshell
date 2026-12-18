Name:           wayshell
Version:        0.1.0
Release:        2%{?dist}
Summary:        Accessible GTK shell (panel and launcher) for MiracleWM

License:        MIT
URL:            https://github.com/Boo15mario/wayshell
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch
Requires:       python3
Requires:       python3-gobject
Requires:       gtk4
Requires:       gtk4-layer-shell

%description
Wayshell is an accessible GTK shell for MiracleWM, the Mir-based
tiling Wayland compositor: a top panel with workspace buttons and a
clock, an application launcher with live filtering, and a
dependency-free Python client for MiracleWM's i3 IPC socket.

It exists because MiracleWM's stock shell (QuickShell /
DankMaterialShell) exposes zero AT-SPI, so a screen reader sees none
of it. Wayshell's components are plain GTK widgets with full, named
accessibility trees, tested end to end with Orca: the launcher
announces its narrowing result list as you type, and the panel
announces workspace switches.

The Python modules install into the private directory
/usr/lib/wayshell, with /usr/bin/wayshell-panel and
/usr/bin/wayshell-launcher as the entry points, and a reference
MiracleWM session configuration under /usr/share/wayshell that
starts the panel in place of the stock shell.

This package is built for Access OS, a Fedora Remix. It is not
provided or supported by the Fedora Project.

%prep
%autosetup -n %{name}-%{version}

%build
# Nothing to build - pure Python, installed as source modules.

%install
install -d %{buildroot}%{_prefix}/lib/wayshell/wayshell
install -p -m 0644 wayshell/__init__.py wayshell/miracle_ipc.py \
    wayshell/panel.py wayshell/launcher.py \
    %{buildroot}%{_prefix}/lib/wayshell/wayshell/
install -d %{buildroot}%{_bindir}
install -p -m 0755 bin/wayshell-panel bin/wayshell-launcher \
    %{buildroot}%{_bindir}/
install -d %{buildroot}%{_datadir}/wayshell
install -p -m 0644 data/miracle-wm-config.yaml \
    %{buildroot}%{_datadir}/wayshell/

%files
%license LICENSE
%doc README.md
%{_bindir}/wayshell-panel
%{_bindir}/wayshell-launcher
%{_prefix}/lib/wayshell/
%{_datadir}/wayshell/miracle-wm-config.yaml

%changelog
* Fri Dec 18 2026 Alek Don Balaberda <alek@boo15mario.com> - 0.1.0-2
- Fix Hermes review findings: bound all MiracleWM IPC socket
  operations with connect/read timeouts (and a payload-size cap)
  so a hung compositor endpoint fails the call instead of freezing
  the panel, with panel call sites tolerating the failure; and
  strictly validate workspace names before interpolating them
  into IPC command strings (MiracleWM does not support i3's
  "workspace number N" form, so names are validated instead of
  switched by number).

* Fri Dec 18 2026 Alek Don Balaberda <alek@boo15mario.com> - 0.1.0-1
- Initial package of Wayshell 0.1.0 for the Access OS COPR: the
  Orca-tested GTK panel, launcher and MiracleWM IPC client from the
  December 2026 prototype, installed under /usr/lib/wayshell with
  /usr/bin/wayshell-panel and /usr/bin/wayshell-launcher entry
  points, plus the reference MiracleWM session configuration.
