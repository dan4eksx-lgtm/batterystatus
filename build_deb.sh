#!/usr/bin/env bash
set -euo pipefail

PKG_NAME="battwatch"
VERSION="1.0.0"
ARCH="all"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_DIR="$ROOT_DIR/build/${PKG_NAME}_${VERSION}_${ARCH}"
OUT_DEB="$ROOT_DIR/dist/${PKG_NAME}_${VERSION}_${ARCH}.deb"

rm -rf "$ROOT_DIR/build"
mkdir -p "$ROOT_DIR/dist" "$PKG_DIR/DEBIAN"

install -D -m 0644 "$ROOT_DIR/src/common.py" "$PKG_DIR/usr/share/battwatch/common.py"
install -D -m 0755 "$ROOT_DIR/src/collector.py" "$PKG_DIR/usr/share/battwatch/collector.py"
install -D -m 0755 "$ROOT_DIR/src/app.py" "$PKG_DIR/usr/share/battwatch/app.py"

install -D -m 0755 "$ROOT_DIR/packaging/battwatch" "$PKG_DIR/usr/bin/battwatch"
install -D -m 0755 "$ROOT_DIR/packaging/battwatch-collector" "$PKG_DIR/usr/bin/battwatch-collector"

install -D -m 0644 "$ROOT_DIR/packaging/battwatch-collector.service" "$PKG_DIR/usr/lib/systemd/user/battwatch-collector.service"
install -D -m 0644 "$ROOT_DIR/packaging/battwatch-collector.timer" "$PKG_DIR/usr/lib/systemd/user/battwatch-collector.timer"

install -D -m 0644 "$ROOT_DIR/packaging/battwatch.desktop" "$PKG_DIR/usr/share/applications/battwatch.desktop"
install -D -m 0644 "$ROOT_DIR/packaging/battwatch-autostart.desktop" "$PKG_DIR/etc/xdg/autostart/battwatch.desktop"

INSTALLED_SIZE="$(du -sk "$PKG_DIR/usr" "$PKG_DIR/etc" | awk '{sum+=$1} END {print sum}')"

cat << EOF > "$PKG_DIR/DEBIAN/control"
Package: $PKG_NAME
Version: $VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Installed-Size: $INSTALLED_SIZE
Depends: python3, python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-ayatanaappindicator3-0.1 | gir1.2-appindicator3-0.1
Recommends: gnome-shell-extension-appindicator
Maintainer: Dan <dan@users.noreply.github.com>
Description: Lightweight battery monitor and health tracker for the system tray
 Shows charge level, ETA, power rate, 24h/7-day charts, screen-on time
 estimates, and battery health/wear metrics in a GTK3 tray app.
EOF

cat << 'EOF' > "$PKG_DIR/DEBIAN/postinst"
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
    python3 -m compileall -q /usr/share/battwatch >/dev/null 2>&1 || true
    systemctl --global enable battwatch-collector.timer >/dev/null 2>&1 || true
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q /usr/share/applications >/dev/null 2>&1 || true
    fi
fi
exit 0
EOF
chmod 0755 "$PKG_DIR/DEBIAN/postinst"

cat << 'EOF' > "$PKG_DIR/DEBIAN/prerm"
#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
    systemctl --global disable battwatch-collector.timer >/dev/null 2>&1 || true
    rm -rf /usr/share/battwatch/__pycache__
fi
exit 0
EOF
chmod 0755 "$PKG_DIR/DEBIAN/prerm"

dpkg-deb --build --root-owner-group "$PKG_DIR" "$OUT_DEB"
echo "Готово: $OUT_DEB"
ls -lh "$OUT_DEB"
