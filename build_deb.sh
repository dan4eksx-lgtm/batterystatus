#!/usr/bin/env bash
set -euo pipefail
VER="2.2.0"; PKG="battwatch"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP="$(mktemp -d)"; PDIR="$TMP/${PKG}_${VER}_all"; OUT="$APP_DIR/${PKG}_${VER}_all.deb"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$PDIR/DEBIAN" "$PDIR/usr/share/battwatch" "$PDIR/usr/bin" \
         "$PDIR/usr/share/applications" "$PDIR/usr/share/icons/hicolor/scalable/apps" \
         "$PDIR/usr/lib/systemd/user"
cp "$APP_DIR/common.py" "$APP_DIR/collector.py" "$APP_DIR/app.py" "$PDIR/usr/share/battwatch/"
chmod 644 "$PDIR/usr/share/battwatch/common.py"
chmod 755 "$PDIR/usr/share/battwatch/collector.py" "$PDIR/usr/share/battwatch/app.py"
printf '#!/usr/bin/env bash\nexec python3 /usr/share/battwatch/app.py "$@"\n' > "$PDIR/usr/bin/battwatch"
chmod 755 "$PDIR/usr/bin/battwatch"
cat <<'SVG' > "$PDIR/usr/share/icons/hicolor/scalable/apps/battwatch.svg"
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><rect x="6" y="6" width="116" height="116" rx="28" fill="#1C1C1E"/><rect x="20" y="38" width="80" height="52" rx="12" fill="none" stroke="#8E8E93" stroke-width="5"/><rect x="103" y="54" width="8" height="20" rx="3" fill="#8E8E93"/><rect x="27" y="45" width="56" height="38" rx="7" fill="#30D158"/><polygon points="62,48 50,66 59,66 56,80 70,62 61,62" fill="#FFF"/></svg>
SVG
cat <<'DSK' > "$PDIR/usr/share/applications/battwatch.desktop"
[Desktop Entry]
Type=Application
Name=BattWatch
Comment=iOS-style battery, screen time and sensor monitor
Exec=/usr/bin/battwatch
Icon=battwatch
Terminal=false
Categories=System;Utility;Monitor;
StartupWMClass=battwatch
DSK
cat <<'SVC' > "$PDIR/usr/lib/systemd/user/battwatch-collector.service"
[Unit]
Description=BattWatch Collector
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /usr/share/battwatch/collector.py
Nice=15
IOSchedulingClass=idle
SVC
cat <<'TMR' > "$PDIR/usr/lib/systemd/user/battwatch-collector.timer"
[Unit]
Description=Run BattWatch collector every minute
[Timer]
OnBootSec=15s
OnUnitActiveSec=60s
AccuracySec=10s
Persistent=true
[Install]
WantedBy=timers.target
TMR
cat <<CTRL > "$PDIR/DEBIAN/control"
Package: ${PKG}
Version: ${VER}
Section: utils
Priority: optional
Architecture: all
Depends: python3, python3-gi, python3-gi-cairo, python3-cairo, gir1.2-gtk-3.0
Recommends: gir1.2-ayatanaappindicator3-0.1 | gir1.2-appindicator3-0.1, power-profiles-daemon, libnotify-bin, brightnessctl
Maintainer: Dan Bucataru <local@localhost>
Description: BattWatch - iOS-style battery, screen time, per-app usage and sensor monitor
CTRL
chmod 755 "$PDIR/DEBIAN"; chmod 644 "$PDIR/DEBIAN/control"
dpkg-deb --build --root-owner-group "$PDIR" "$OUT"
echo "Собран: $OUT"
