#!/bin/sh
# Adds mtg-sim to your applications menu. Run it again if you move the mtg-sim folder.
here="$(cd "$(dirname "$0")" && pwd)"
dir="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$dir"
{
  echo "[Desktop Entry]"
  echo "Type=Application"
  echo "Name=MTG Sim"
  echo "Comment=Simulate Commander pods with the Forge engine"
  echo "Exec=\"$here/mtg-sim\""
  echo "Icon=$here/web/icon.svg"
  echo "Terminal=false"
  echo "Categories=Game;"
} > "$dir/mtg-sim.desktop"
echo "Added MTG Sim to your applications menu ($dir/mtg-sim.desktop)."
