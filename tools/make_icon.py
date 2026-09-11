"""Convert the generated PNG into a multi-size Windows .ico.

Run from the project root:  python tools/make_icon.py <source.png>
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def main(src: Path, dst: Path) -> None:
    with Image.open(src) as img:
        img = img.convert("RGBA")
        # ICO entries are square; the source is already square, but be safe.
        side = min(img.size)
        if img.size != (side, side):
            left = (img.width - side) // 2
            top = (img.height - side) // 2
            img = img.crop((left, top, left + side, top + side))

        # Pillow derives every requested size from the one source image.
        # Passing append_images alongside sizes conflicts and yields one frame.
        img.save(dst, format="ICO", sizes=SIZES)
    print(f"wrote {dst} ({dst.stat().st_size} bytes) at {len(SIZES)} sizes")


if __name__ == "__main__":
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("assets/app-source.png")
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("assets/app.ico")
    main(source, target)
