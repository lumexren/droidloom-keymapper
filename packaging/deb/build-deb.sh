#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VERSION="${1:-1.1.0}"
OUT_DIR="$REPO_DIR/dist"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$OUT_DIR" \
    "$STAGE/DEBIAN" \
    "$STAGE/usr/share/droidloom-keymapper" \
    "$STAGE/usr/bin" \
    "$STAGE/usr/share/applications" \
    "$STAGE/usr/share/icons/hicolor/scalable/apps" \
    "$STAGE/usr/share/doc/droidloom-keymapper"

install -m644 "$REPO_DIR"/*.py "$STAGE/usr/share/droidloom-keymapper/"
chmod 755 "$STAGE/usr/share/droidloom-keymapper/droidloom_keymapper.py"
install -m755 "$REPO_DIR/packaging/droidloom-keymapper.sh" "$STAGE/usr/bin/droidloom-keymapper"
install -m644 "$REPO_DIR/assets/droidloom-keymapper.desktop" "$STAGE/usr/share/applications/droidloom-keymapper.desktop"
install -m644 "$REPO_DIR/assets/droidloom-keymapper.svg" "$STAGE/usr/share/icons/hicolor/scalable/apps/droidloom-keymapper.svg"
install -m644 "$REPO_DIR/LICENSE" "$STAGE/usr/share/doc/droidloom-keymapper/copyright"

cat > "$STAGE/DEBIAN/control" <<EOF
Package: droidloom-keymapper
Version: $VERSION
Section: games
Priority: optional
Architecture: all
Depends: python3, python3-pyqt6, python3-evdev, python3-pil, adb, scrcpy
Maintainer: lumexren <https://github.com/lumexren>
Description: Host-side keyboard-to-touch keymapper for Droidloom on Linux
 Reads host evdev input events and injects multi-touch events via scrcpy-server.
EOF

dpkg-deb --build --root-owner-group "$STAGE" "$OUT_DIR/droidloom-keymapper_${VERSION}_all.deb"
echo "Built: $OUT_DIR/droidloom-keymapper_${VERSION}_all.deb"
