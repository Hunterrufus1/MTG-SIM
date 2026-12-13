#!/usr/bin/env bash
# Turn the built app folder into one AppImage file.
#   packaging/linux/build-appimage.sh dist/mtg-sim dist/MTG-Sim-<version>-x86_64.AppImage
# Needs appimagetool (https://github.com/AppImage/appimagetool) on PATH or in $APPIMAGETOOL.
set -euo pipefail
src="$1"
out="$2"
here="$(cd "$(dirname "$0")" && pwd)"
tool="${APPIMAGETOOL:-appimagetool}"
appdir="$(dirname "$out")/AppDir"
rm -rf "$appdir"
cp -a "$src" "$appdir"
# the folder's own launchers are for the tar.gz; the AppImage starts through AppRun
rm -f "$appdir/mtg-sim" "$appdir/make-shortcut.sh"
cp "$here/AppRun" "$appdir/AppRun"
cp "$here/mtg-sim.desktop" "$appdir/mtg-sim.desktop"
cp "$appdir/mtg-sim.png" "$appdir/.DirIcon"
ARCH=x86_64 "$tool" --no-appstream "$appdir" "$out"
rm -rf "$appdir"
