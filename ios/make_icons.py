#!/usr/bin/env python3
"""Make the iOS app icon and the crest shown on its screens from the team crest.

Run with the project's Python (it needs OpenCV): .venv/bin/python ios/make_icons.py
"""

import json
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
CREST = HERE.parent / "web/assets/img/brand/crest-640.webp"
ASSETS = HERE / "Workshop/Resources/Assets.xcassets"
BG = (0x16, 0x13, 0x12)  # #121316 in BGR, the apps' background
INFO = {"author": "xcode", "version": 1}
COLORS = {"AccentColor": (0x2A, 0x6D, 0xF4), "LaunchBackground": (0x12, 0x13, 0x16)}


def write(folder: Path, contents: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "Contents.json").write_text(json.dumps(contents, indent=2) + "\n", encoding="utf-8")


def icon(crest: np.ndarray) -> np.ndarray:
    """1024 px, opaque (iOS refuses transparent icons): the crest on the background colour."""
    canvas = np.zeros((1024, 1024, 3), dtype=np.uint8)
    canvas[:] = BG
    size = 720
    small = cv2.resize(crest, (size, size), interpolation=cv2.INTER_AREA).astype(np.float32)
    alpha = small[:, :, 3:4] / 255.0
    offset = (1024 - size) // 2
    area = canvas[offset : offset + size, offset : offset + size].astype(np.float32)
    canvas[offset : offset + size, offset : offset + size] = (
        small[:, :, :3] * alpha + area * (1 - alpha)
    ).astype(np.uint8)
    return canvas


def main() -> None:
    crest = cv2.imread(str(CREST), cv2.IMREAD_UNCHANGED)
    write(ASSETS, {"info": INFO})
    folder = ASSETS / "AppIcon.appiconset"
    image = {"filename": "icon-1024.png", "idiom": "universal", "platform": "ios"}
    write(folder, {"images": [{**image, "size": "1024x1024"}], "info": INFO})
    cv2.imwrite(str(folder / "icon-1024.png"), icon(crest))
    folder = ASSETS / "Crest.imageset"
    folder.mkdir(parents=True, exist_ok=True)
    images = []
    for scale in (1, 2, 3):
        name = f"crest@{scale}x.png"
        size = (64 * scale, 64 * scale)
        cv2.imwrite(str(folder / name), cv2.resize(crest, size, interpolation=cv2.INTER_AREA))
        images.append({"filename": name, "idiom": "universal", "scale": f"{scale}x"})
    write(folder, {"images": images, "info": INFO})
    for name, rgb in COLORS.items():
        components = {k: f"0x{v:02X}" for k, v in zip(("red", "green", "blue"), rgb, strict=True)}
        color = {"color-space": "srgb", "components": {**components, "alpha": "1.000"}}
        write(
            ASSETS / f"{name}.colorset",
            {"colors": [{"color": color, "idiom": "universal"}], "info": INFO},
        )


if __name__ == "__main__":
    main()
