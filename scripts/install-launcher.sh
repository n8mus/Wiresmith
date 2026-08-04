#!/bin/bash
# Install (or remove with --uninstall) the ezenec desktop launcher, icon and
# .ez file association into the current user's XDG directories. No root needed.
set -e
REPO="$(cd "$(dirname "$0")/.." && pwd)"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"
MIME="$HOME/.local/share/mime"

if [ "$1" = "--uninstall" ]; then
    rm -f "$APPS/ezenec.desktop" "$ICONS/ezenec.svg" \
          "$MIME/packages/ezenec-mime.xml"
    update-desktop-database "$APPS" 2>/dev/null || true
    update-mime-database "$MIME" 2>/dev/null || true
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
    echo "ezenec launcher removed."
    exit 0
fi

# Prefer the venv entry point, fall back to `python -m ezenec.app`
if [ -x "$REPO/.venv/bin/ezenec" ]; then
    EXEC="$REPO/.venv/bin/ezenec"
elif [ -x "$REPO/.venv/bin/python" ]; then
    EXEC="$REPO/.venv/bin/python -m ezenec.app"
else
    EXEC="python3 -m ezenec.app"
fi

mkdir -p "$APPS" "$ICONS" "$MIME/packages"
install -m 644 "$REPO/packaging/ezenec.svg" "$ICONS/ezenec.svg"
sed "s|EZENEC_EXEC|$EXEC|" "$REPO/packaging/ezenec.desktop" > "$APPS/ezenec.desktop"
chmod 644 "$APPS/ezenec.desktop"
install -m 644 "$REPO/packaging/ezenec-mime.xml" "$MIME/packages/ezenec-mime.xml"

desktop-file-validate "$APPS/ezenec.desktop" && echo "desktop entry valid"
update-desktop-database "$APPS" 2>/dev/null || true
update-mime-database "$MIME" 2>/dev/null || true
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
xdg-mime default ezenec.desktop application/x-eznec-model 2>/dev/null || true

echo
echo "Installed:"
echo "  launcher : $APPS/ezenec.desktop   (Exec: $EXEC)"
echo "  icon     : $ICONS/ezenec.svg"
echo "  file type: .ez -> ezenec"
echo "Find it in the menu under Science / Education (search: ezenec)."
