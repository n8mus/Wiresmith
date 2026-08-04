#!/bin/bash
# Install (or remove with --uninstall) the wiresmith desktop launcher, icon and
# .ez file association into the current user's XDG directories. No root needed.
set -e
REPO="$(cd "$(dirname "$0")/.." && pwd)"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"
MIME="$HOME/.local/share/mime"

if [ "$1" = "--uninstall" ]; then
    rm -f "$APPS/wiresmith.desktop" "$ICONS/wiresmith.svg" \
          "$MIME/packages/wiresmith-mime.xml"
    update-desktop-database "$APPS" 2>/dev/null || true
    update-mime-database "$MIME" 2>/dev/null || true
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
    echo "wiresmith launcher removed."
    exit 0
fi

# Prefer the venv entry point, fall back to `python -m wiresmith.app`
if [ -x "$REPO/.venv/bin/wiresmith" ]; then
    EXEC="$REPO/.venv/bin/wiresmith"
elif [ -x "$REPO/.venv/bin/python" ]; then
    EXEC="$REPO/.venv/bin/python -m wiresmith.app"
else
    EXEC="python3 -m wiresmith.app"
fi

mkdir -p "$APPS" "$ICONS" "$MIME/packages"
install -m 644 "$REPO/packaging/wiresmith.svg" "$ICONS/wiresmith.svg"
sed "s|EZENEC_EXEC|$EXEC|" "$REPO/packaging/wiresmith.desktop" > "$APPS/wiresmith.desktop"
chmod 644 "$APPS/wiresmith.desktop"
install -m 644 "$REPO/packaging/wiresmith-mime.xml" "$MIME/packages/wiresmith-mime.xml"

desktop-file-validate "$APPS/wiresmith.desktop" && echo "desktop entry valid"
update-desktop-database "$APPS" 2>/dev/null || true
update-mime-database "$MIME" 2>/dev/null || true
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
xdg-mime default wiresmith.desktop application/x-wiresmith-model 2>/dev/null || true

echo
echo "Installed:"
echo "  launcher : $APPS/wiresmith.desktop   (Exec: $EXEC)"
echo "  icon     : $ICONS/wiresmith.svg"
echo "  file type: .ez -> wiresmith"
echo "Find it in the menu under Science / Education (search: wiresmith)."
