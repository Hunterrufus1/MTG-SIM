"""Assemble the downloadable app folder and archive it.

    python packaging/build.py --python <standalone python dir> --java <JRE dir> \
        --jar engine-bridge.jar --forge-res .forge/forge-gui/res --web web/out --version 0.1.0

The standalone Python comes from python-build-standalone (``uv python install``), so it runs from any
folder. This script installs the backend into it, copies the other pieces next to it, writes the launchers
and makes ``dist/mtg-sim-<version>-<platform>.zip`` (Windows) or ``.tar.gz`` (Linux).
"""

from __future__ import annotations

import argparse
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = Path(__file__).resolve().parent / "templates"
# Parts of Forge's res folder that simulated games never read: adventure and quest modes, music, sound,
# skins, draft and cube data, and translations other than English. Trims ~480 MB to ~170 MB. (deckgendecks
# stays: Forge reads it while starting and logs an error for every engine without it.)
FORGE_SKIP = {
    "adventure",
    "conquest",
    "cube",
    "draft",
    "geneticaidecks",
    "music",
    "puzzle",
    "quest",
    "rogue",
    "skins",
    "sound",
}


def forge_ignore(folder: str, names: list[str]) -> set[str]:
    p = Path(folder)
    if p.name == "res":
        return {n for n in names if n in FORGE_SKIP}
    if p.name == "languages":
        return {n for n in names if n != "en-US.properties"}
    return set()


def python_exe(py_dir: Path) -> Path:
    return (
        py_dir / "python.exe" if sys.platform == "win32" else py_dir / "bin" / "python3"
    )


def platform_tag() -> str:
    return {"win32": "windows-x64", "darwin": "macos"}.get(sys.platform, "linux-x64")


def set_version(text: str, version: str) -> str:
    return re.sub(r'__version__ = "[^"]*"', f'__version__ = "{version}"', text)


def copytree(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, symlinks=True)


def install_backend(py: Path, out: Path, version: str) -> None:
    # install from a copy, so the version written in doesn't touch the source tree
    src = out / "backend-src"
    if src.exists():
        shutil.rmtree(src)
    shutil.copytree(
        ROOT / "backend",
        src,
        ignore=shutil.ignore_patterns(
            ".venv",
            "__pycache__",
            "*.egg-info",
            "build",
            ".mypy_cache",
            ".ruff_cache",
            ".pytest_cache",
            "tests",
        ),
    )
    init = src / "app" / "__init__.py"
    init.write_text(
        set_version(init.read_text(encoding="utf-8"), version), encoding="utf-8"
    )
    extra = "[window]" if sys.platform == "win32" else ""
    subprocess.run(
        [
            str(py),
            "-m",
            "pip",
            "install",
            "--no-cache-dir",
            "--no-warn-script-location",
            f"{src}{extra}",
        ],
        check=True,
    )
    shutil.rmtree(src)


def trim_python(py_dir: Path) -> None:
    """Test suites, the Tk GUI toolkit, headers and pip, none of which the app needs to run."""
    patterns = (
        "**/site-packages/numpy/**/tests",
        "**/site-packages/scipy/**/tests",
        "**/site-packages/pip",
        "**/site-packages/pip-*.dist-info",
        "**/__pycache__",
        "**/idlelib",
        "**/tkinter",
        "**/turtledemo",
        "**/ensurepip",
        "**/lib/python3*/test",
        "include",
        "share",
        "tcl",
        "lib/tcl*",
        "lib/tk*",
        "lib/libtcl*",
        "lib/libtk*",
        "DLLs/tcl*",
        "DLLs/tk*",
        "DLLs/_tkinter*",
    )
    for pattern in patterns:
        for p in list(py_dir.glob(pattern)):
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            elif p.exists():
                p.unlink()


def write_launchers(app_dir: Path) -> None:
    if sys.platform == "win32":
        for name in ("MTG Sim.cmd", "MTG Sim (with log window).cmd"):
            text = (TEMPLATES / name).read_text(encoding="utf-8")
            (app_dir / name).write_text(text, encoding="utf-8", newline="\r\n")
        return
    for name in ("mtg-sim", "make-shortcut.sh"):
        p = app_dir / name
        shutil.copy2(TEMPLATES / name, p)
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def archive(app_dir: Path, out: Path, name: str) -> Path:
    if sys.platform == "win32":
        dest = out / f"{name}.zip"
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for p in sorted(app_dir.rglob("*")):
                z.write(p, Path("mtg-sim") / p.relative_to(app_dir))
    else:
        dest = out / f"{name}.tar.gz"
        with tarfile.open(dest, "w:gz") as t:
            t.add(app_dir, arcname="mtg-sim")
    return dest


def build(args: argparse.Namespace) -> Path:
    out = Path(args.out).resolve()
    app_dir = out / "mtg-sim"
    if app_dir.exists():
        shutil.rmtree(app_dir)
    app_dir.mkdir(parents=True)

    print("python", flush=True)
    copytree(Path(args.python), app_dir / "python")
    for marker in (app_dir / "python").rglob("EXTERNALLY-MANAGED"):
        marker.unlink()  # uv marks its Pythons; this copy is ours to install into
    install_backend(python_exe(app_dir / "python"), out, args.version)
    trim_python(app_dir / "python")
    print("java, engine, forge, web", flush=True)
    copytree(Path(args.java), app_dir / "java")
    (app_dir / "engine").mkdir()
    shutil.copy2(args.jar, app_dir / "engine" / "engine-bridge.jar")
    shutil.copytree(
        Path(args.forge_res), app_dir / "forge" / "res", ignore=forge_ignore
    )
    copytree(Path(args.web), app_dir / "web")
    copytree(ROOT / "data" / "decks", app_dir / "decks")
    shutil.copy2(ROOT / "LICENSE", app_dir / "LICENSE")
    (app_dir / "VERSION").write_text(args.version + "\n", encoding="utf-8")
    readme = (
        (TEMPLATES / "README.txt")
        .read_text(encoding="utf-8")
        .replace("{version}", args.version)
    )
    (app_dir / "README.txt").write_text(readme, encoding="utf-8")
    write_launchers(app_dir)
    try:
        from make_icon import write_icons
    except ImportError:  # Pillow isn't installed: the installer and AppImage need the icons, the folder doesn't
        print("Pillow not installed, so no icons")
    else:
        write_icons(app_dir)
    if args.no_archive:
        return app_dir
    print("archive", flush=True)
    dest = archive(app_dir, out, f"mtg-sim-{args.version}-{platform_tag()}")
    print(f"{dest} ({dest.stat().st_size / 2**20:.0f} MB)")
    return dest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--python", required=True, help="a python-build-standalone install folder"
    )
    ap.add_argument(
        "--java", required=True, help="a Java 17 runtime folder (JAVA_HOME)"
    )
    ap.add_argument("--jar", required=True, help="engine-bridge.jar")
    ap.add_argument("--forge-res", required=True, help="Forge's forge-gui/res folder")
    ap.add_argument("--web", required=True, help="the static web build (web/out)")
    ap.add_argument("--version", required=True)
    ap.add_argument("--out", default="dist")
    ap.add_argument(
        "--no-archive", action="store_true", help="leave the folder, don't zip it"
    )
    build(ap.parse_args())
    return 0


if __name__ == "__main__":
    sys.exit(main())
