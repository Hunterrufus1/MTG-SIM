"""Draw the app icon (the same design as web/public/icon.svg) as .ico for Windows and .png for Linux.

python packaging/make_icon.py OUT_DIR      # needs Pillow; writes mtg-sim.ico and mtg-sim.png
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

BLUE = "#2a78d6"
WHITE = "#ffffff"


def draw(size: int = 1024) -> Image.Image:
    s = size / 64  # the SVG's viewBox is 64 x 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=14 * s, fill=BLUE)
    w = round(4 * s)
    d.rounded_rectangle(
        (18 * s, 12 * s, 46 * s, 52 * s), radius=4 * s, outline=WHITE, width=w
    )
    points = [(24 * s, 40 * s), (30 * s, 32 * s), (35 * s, 37 * s), (41 * s, 26 * s)]
    d.line(points, fill=WHITE, width=w, joint="curve")
    r = w / 2
    for x, y in (points[0], points[-1]):  # round line caps
        d.ellipse((x - r, y - r, x + r, y + r), fill=WHITE)
    return img


def write_icons(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    big = draw()
    big.resize((256, 256), Image.LANCZOS).save(out / "mtg-sim.png")
    big.save(
        out / "mtg-sim.ico",
        sizes=[
            (16, 16),
            (24, 24),
            (32, 32),
            (48, 48),
            (64, 64),
            (128, 128),
            (256, 256),
        ],
    )


def main() -> int:
    write_icons(Path(sys.argv[1] if len(sys.argv) > 1 else "."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
