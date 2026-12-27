#!/usr/bin/env bash
set -euo pipefail

VERSION="2.0.0"
PKG_NAME="battwatch"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_ROOT="$(mktemp -d)"
PKG_DIR="$BUILD_ROOT/${PKG_NAME}_${VERSION}_all"
OUT_DEB="$APP_DIR/${PKG_NAME}_${VERSION}_all.deb"

trap 'rm -rf "$BUILD_ROOT"' EXIT

mkdir -p "$PKG_DIR/DEBIAN"
mkdir -p "$PKG_DIR/usr/share/battwatch"
mkdir -p "$PKG_DIR/usr/bin"
mkdir -p "$PKG_DIR/usr/share/applications"
mkdir -p "$PKG_DIR/usr/share/icons/hicolor/scalable/apps"
mkdir -p "$PKG_DIR/usr/lib/systemd/user"

cp "$APP_DIR/common.py" "$PKG_DIR/usr/share/battwatch/common.py"
cp "$APP_DIR/collector.py" "$PKG_DIR/usr/share/battwatch/collector.py"
cp "$APP_DIR/app.py" "$PKG_DIR/usr/share/battwatch/app.py"
chmod 755 "$PKG_DIR/usr/share/battwatch/collector.py" "$PKG_DIR/usr/share/battwatch/app.py"
chmod 644 "$PKG_DIR/usr/share/battwatch/common.py"

cat <<'BIN_EOF' > "$PKG_DIR/usr/bin/battwatch"
#!/usr/bin/env bash
exec python3 /usr/share/battwatch/app.py "$@"
BIN_EOF
chmod 755 "$PKG_DIR/usr/bin/battwatch"

cat <<'SVG_EOF' > "$PKG_DIR/usr/share/icons/hicolor/scalable/apps/battwatch.svg"
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <rect x="6" y="6" width="116" height="116" rx="28" fill="#1C1C1E"/>
  <rect x="20" y="38" width="80" height="52" rx="12" fill="none" stroke="#8E8E93" stroke-width="5"/>
  <rect x="103" y="54" width="8" height="20" rx="3" fill="#8E8E93"/>
  <rect x="27" y="45" width="56" height="38" rx="7" fill="#30D158"/>
  <polygon points="62,48 50,66 59,66 56,80 70,62 61,62" fill="#FFFFFF"/>
</svg>
SVG_EOF
chmod 644 "$PKG_DIR/usr/share/icons/hicolor/scalable/apps/battwatch.svg"

cat <<'DESKTOP_EOF' > "$PKG_DIR/usr/share/applications/battwatch.desktop"
[Desktop Entry]
Type=Application
Name=BattWatch
Comment=iOS-стиль монитор батареи, процессов и датчиков
Exec=/usr/bin/battwatch
Icon=battwatch
Terminal=false
Categories=System;Utility;Monitor;
StartupWMClass=battwatch
DESKTOP_EOF
chmod 644 "$PKG_DIR/usr/share/applications/battwatch.desktop"

cat <<'SVC_EOF' > "$PKG_DIR/usr/lib/systemd/user/battwatch-collector.service"
[Unit]
Description=BattWatch Battery & Process Collector

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /usr/share/battwatch/collector.py
Nice=15
IOSchedulingClass=idle
SVC_EOF
chmod 644 "$PKG_DIR/usr/lib/systemd/user/battwatch-collector.service"

cat <<'TMR_EOF' > "$PKG_DIR/usr/lib/systemd/user/battwatch-collector.timer"
[Unit]
Description=Run BattWatch collector every minute

[Timer]
OnBootSec=15s
OnUnitActiveSec=60s
AccuracySec=10s
Persistent=true

[Install]
WantedBy=timers.target
TMR_EOF
chmod 644 "$PKG_DIR/usr/lib/systemd/user/battwatch-collector.timer"

cat <<CONTROL_EOF > "$PKG_DIR/DEBIAN/control"
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: all
Depends: python3, python3-gi, python3-cairo, gir1.2-gtk-3.0
Recommends: gir1.2-ayatanaappindicator3-0.1 | gir1.2-appindicator3-0.1, power-profiles-daemon
Maintainer: Dan Bucataru <local@localhost>
Description: BattWatch - iOS-style battery, per-app usage and sensor monitor for Linux
 Tracks battery percentage, power draw, health degradation, hardware sensors,
 and estimated per-application battery consumption via systemd user timer.
CONTROL_EOF

chmod 755 "$PKG_DIR/DEBIAN"
chmod 644 "$PKG_DIR/DEBIAN/control"

dpkg-deb --build --root-owner-group "$PKG_DIR" "$OUT_DEB"
echo "Собран пакет: $OUT_DEB"
