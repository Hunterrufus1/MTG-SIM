"""Entry point of the downloaded app: ``python -m app.bundle``.

The download is one folder::

    mtg-sim/
      MTG Sim.cmd | mtg-sim     the launcher (Windows | Linux)
      python/                   a self-contained Python with this package installed
      java/                     a Java 17 runtime
      engine/engine-bridge.jar  the Forge engine bridge
      forge/res/                Forge's card scripts and data
      web/                      the web pages (static build)
      decks/                    sample decks
      VERSION

This finds that folder from the running Python, points the app at the pieces in it (unless the
environment already does), and starts it in its own window.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path


def bundle_root(start: Path | None = None) -> Path | None:
    here = (start or Path(sys.executable)).resolve()
    for folder in [here, *here.parents][:5]:
        if (folder / "engine" / "engine-bridge.jar").is_file():
            return folder
    return None


def bundle_env(root: Path) -> dict[str, str]:
    java = root / "java" / "bin" / ("java.exe" if sys.platform == "win32" else "java")
    return {
        "MTGSIM_BRIDGE_JAR": str(root / "engine" / "engine-bridge.jar"),
        "MTGSIM_FORGE_ASSETS": str(root / "forge"),
        "MTGSIM_JAVA": str(java),
        "MTGSIM_WEB_DIR": str(root / "web"),
    }


def main(argv: Sequence[str] | None = None) -> int:
    root = bundle_root()
    if root is not None:
        for key, value in bundle_env(root).items():
            os.environ.setdefault(key, value)
    from app.cli import main as cli

    args = list(sys.argv[1:] if argv is None else argv)
    return cli(["app", *args])


if __name__ == "__main__":
    sys.exit(main())
