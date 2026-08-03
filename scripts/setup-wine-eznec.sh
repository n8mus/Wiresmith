#!/bin/bash
# Install EZNEC Pro/2+ v7 into a dedicated Wine prefix (no sudo needed).
# The GUI is a 32-bit VB6 app; wine 11+ runs it via wow64 in a 64-bit prefix
# (WINEARCH=win32 is no longer supported). vb6run provides the MSVBVM60 runtime.
set -e
export WINEPREFIX="$HOME/.wine-eznec"
export WINEDLLOVERRIDES="mscoree,mshtml="
REPO="$(cd "$(dirname "$0")/.." && pwd)"

wineboot -u
winetricks -q vb6run
wine "$REPO/reference/EZNEC_Pro2plus_v7_setup.exe" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART

echo
echo "Installed. Launch EZNEC with:"
echo "  WINEPREFIX=\$HOME/.wine-eznec wine \"\$(find \$HOME/.wine-eznec/drive_c -name 'EZWpro2+.exe' | head -1)\""
