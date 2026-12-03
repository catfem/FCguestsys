#!/usr/bin/env python3
"""Make the app's launcher icons and setup-screen crest from the team crest.

Run with the project's Python (it needs OpenCV): .venv/bin/python android/make_icons.py
"""

from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
CREST = HERE.parent / "web/assets/img/brand/crest-640.webp"
# Adaptive icons are 108dp; the launcher may crop to the central 72dp, so keep the crest inside
# about 60% of the canvas.
DENSITIES = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}


def place(crest: np.ndarray, canvas: int, share: float) -> np.ndarray:
    size = round(canvas * share)
    small = cv2.resize(crest, (size, size), interpolation=cv2.INTER_AREA)
    out = np.zeros((canvas, canvas, 4), dtype=np.uint8)
    offset = (canvas - size) // 2
    out[offset : offset + size, offset : offset + size] = small
    return out


def main() -> None:
    crest = cv2.imread(str(CREST), cv2.IMREAD_UNCHANGED)
    for name, scale in DENSITIES.items():
        folder = HERE / "res" / f"mipmap-{name}"
        folder.mkdir(parents=True, exist_ok=True)
        icon = place(crest, round(108 * scale), 0.6)
        cv2.imwrite(str(folder / "ic_launcher_foreground.png"), icon)
    nodpi = HERE / "res" / "drawable-nodpi"
    nodpi.mkdir(parents=True, exist_ok=True)
    small = cv2.resize(crest, (256, 256), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(nodpi / "crest.png"), small)
    print("icons written")


if __name__ == "__main__":
    main()
