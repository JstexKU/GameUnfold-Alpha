%global debug_package %{nil}
%global __os_install_post %{nil}
Name: gameunfold
Version: %{gu_version}
Release: 1%{?dist}%{?gu_ci_suffix}
Summary: Linux gaming launcher (development build)
License: LicenseRef-GameUnfold-Development-Only
ExclusiveArch: x86_64
AutoReqProv: no
Requires: python3 >= 3.14
Requires: python3 < 3.15
Requires: libglvnd-glx, libglvnd-egl, libxkbcommon, libxkbcommon-x11
Requires: xcb-util-cursor, xcb-util-image, xcb-util-keysyms, xcb-util-renderutil, xcb-util-wm
Requires: libxcb, dbus-libs, fontconfig, glib2, libX11, libXext, libXi, libXrender

%description
Unsigned development package with private Python dependencies for Fedora 44.
Redistribution is not authorized.

%install
mkdir -p %{buildroot}
cp -a %{gu_stage}/. %{buildroot}/

%files
%dir /opt/gameunfold
/opt/gameunfold/python
%license /usr/share/licenses/gameunfold/LICENSE
/opt/gameunfold/source-revision
/opt/gameunfold/qt-pruning-manifest.json
/usr/bin/gameunfold
/usr/share/applications/gameunfold.desktop
/usr/share/icons/hicolor/scalable/apps/gameunfold.svg

%if 0%{?gu_ci_upgrade}
/opt/gameunfold/ci-upgrade-marker
%endif
