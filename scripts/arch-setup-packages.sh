#!/bin/bash
# One-time system package install for the wiresmith project. Needs sudo (will prompt).
# Multilib is already enabled in /etc/pacman.conf on this machine (checked 2026-08-03).
#   wine/winetricks + cabextract : run real EZNEC for golden-data validation (vb6run needs cabextract)
#   innoextract                  : unpack Inno Setup installers properly
#   openblas + lapacke           : Phase 1 engine LU solve
set -e
sudo pacman -Syu --needed wine winetricks cabextract innoextract openblas lapacke
echo "Done. Now run: bash scripts/setup-wine-eznec.sh"
