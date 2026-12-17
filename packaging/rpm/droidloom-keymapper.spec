Name:           droidloom-keymapper
Version:        1.1.0
Release:        1%{?dist}
Summary:        Host-side keyboard-to-touch keymapper for Droidloom on Linux
License:        GPL-3.0-only
URL:            https://github.com/lumexren/droidloom-keymapper
BuildArch:      noarch

Requires:       python3
Requires:       python3-pyqt6
Requires:       python3-evdev
Requires:       python3-pillow
Requires:       android-tools
Requires:       scrcpy

%description
Host-side keyboard-to-touch keymapper for Droidloom on Linux.
Reads evdev input events and injects multi-touch events via scrcpy-server.

%install
install -d %{buildroot}%{_datadir}/droidloom-keymapper
install -m 0644 *.py %{buildroot}%{_datadir}/droidloom-keymapper/
chmod 0755 %{buildroot}%{_datadir}/droidloom-keymapper/droidloom_keymapper.py
install -Dm 0755 packaging/droidloom-keymapper.sh %{buildroot}%{_bindir}/droidloom-keymapper
install -Dm 0644 assets/droidloom-keymapper.desktop %{buildroot}%{_datadir}/applications/droidloom-keymapper.desktop
install -Dm 0644 assets/droidloom-keymapper.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/droidloom-keymapper.svg
install -Dm 0644 LICENSE %{buildroot}%{_licensedir}/%{name}/LICENSE

%files
%license LICENSE
%{_bindir}/droidloom-keymapper
%{_datadir}/droidloom-keymapper/
%{_datadir}/applications/droidloom-keymapper.desktop
%{_datadir}/icons/hicolor/scalable/apps/droidloom-keymapper.svg
