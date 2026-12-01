#!/usr/bin/env python3
"""Download the open-source face models (OpenCV Model Zoo, Apache-2.0 / MIT licensed).

* YuNet  — face detection   (face_detection_yunet_2023mar.onnx, ~230 KB)
* SFace  — face recognition (face_recognition_sface_2021dec.onnx, ~37 MB)

Usage:  python scripts/download_models.py [--dest models]
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

ZOO = "opencv/opencv_zoo/main/models"
MODELS = {
    "face_detection_yunet_2023mar.onnx": (
        f"{ZOO}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    "face_recognition_sface_2021dec.onnx": (
        f"{ZOO}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
}
# The files are stored with Git LFS; try the LFS media host first, then the regular redirect.
MIRRORS = ("https://media.githubusercontent.com/media/", "https://github.com/{}?raw=true")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def candidate_urls(path: str) -> list[str]:
    owner_repo, rest = path.split("/main/", 1)
    return [
        MIRRORS[0] + path,
        MIRRORS[1].format(f"{owner_repo}/blob/main/{rest}"),
    ]


def download(name: str, path: str, expected: str, dest: Path) -> None:
    target = dest / name
    if target.exists() and sha256(target) == expected:
        print(f"✓ {name} (already present)")
        return

    for url in candidate_urls(path):
        tmp = target.with_suffix(".part")
        try:
            print(f"↓ {name} from {url}")
            urllib.request.urlretrieve(url, tmp)
        except OSError as exc:
            print(f"  failed: {exc}")
            continue
        if sha256(tmp) != expected:
            print("  checksum mismatch, discarding")
            tmp.unlink(missing_ok=True)
            continue
        tmp.replace(target)
        print(f"✓ {name}")
        return
    raise SystemExit(f"Could not download {name}. Download it manually into {dest}/.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    default_dest = Path(__file__).resolve().parent.parent / "models"
    parser.add_argument("--dest", type=Path, default=default_dest, help="target directory")
    args = parser.parse_args()

    args.dest.mkdir(parents=True, exist_ok=True)
    for name, (path, checksum) in MODELS.items():
        download(name, path, checksum, args.dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
