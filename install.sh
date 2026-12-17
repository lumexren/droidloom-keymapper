#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$REPO_DIR/.venv"
BIN_DIR="$HOME/.local/bin"
LAUNCHER="$BIN_DIR/droidloom-keymapper"
APPS_DIR="$HOME/.local/share/applications"
ICONS_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

echo "==> Checking system dependencies..."
for cmd in python3 adb scrcpy; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo "[WARN] '$cmd' was not found in PATH. Please install it before running."
    fi
done

if ! id -nG "$USER" | tr ' ' '\n' | grep -qx "input"; then
    echo "[WARN] User '$USER' is not in the 'input' group."
    echo "       evdev keyboard/mouse access requires: sudo usermod -aG input $USER (then re-login)"
fi

echo "==> Setting up Python virtual environment (.venv)..."
python3 -m venv --system-site-packages "$VENV_DIR"
"$VENV_DIR/bin/pip" install --quiet --upgrade pip
"$VENV_DIR/bin/pip" install --quiet -r "$REPO_DIR/requirements.txt"

echo "==> Installing launcher and desktop entry..."
mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICONS_DIR"
rm -f "$LAUNCHER"
cat > "$LAUNCHER" <<EOF
#!/usr/bin/env bash
exec "$VENV_DIR/bin/python3" "$REPO_DIR/droidloom_keymapper.py" "\$@"
EOF
chmod +x "$LAUNCHER" "$REPO_DIR/droidloom_keymapper.py"

install -Dm644 "$REPO_DIR/assets/droidloom-keymapper.svg" "$ICONS_DIR/droidloom-keymapper.svg"
sed "s|^Exec=.*|Exec=$LAUNCHER|" "$REPO_DIR/assets/droidloom-keymapper.desktop" > "$APPS_DIR/droidloom-keymapper.desktop"
chmod 644 "$APPS_DIR/droidloom-keymapper.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" 2>/dev/null || true
fi

echo "==> Done! Launch from your application menu or run 'droidloom-keymapper'."
