#!/usr/bin/env python3
"""Download the face models.

* YuNet          — face detection   (face_detection_yunet_2023mar.onnx, ~230 KB; OpenCV Model Zoo)
* SFace          — face recognition (face_recognition_sface_2021dec.onnx, ~37 MB; OpenCV Model Zoo)
* MobileFaceNet  — face recognition (w600k_mbf.onnx, ~13 MB; InsightFace "buffalo_sc" pack),
                   weighed together with SFace (FC_FACE_MODELS). InsightFace's pretrained models
                   are licensed for non-commercial research only. Without it (a failed download,
                   or --no-mobilefacenet), faces are recognised with SFace alone.
* MiniFASNet     — anti-spoofing: a real face, or a photo or screen held up to the camera?
                   (minifasnet_v2.onnx and minifasnet_v1se.onnx, ~1.7 MB each; Minivision's
                   Silent-Face-Anti-Spoofing, Apache-2.0). Published as PyTorch weights, turned
                   into ONNX here by minifasnet.py. Without them (a failed download, or
                   --no-liveness), the kiosk cannot tell photos from faces.

Usage:  python scripts/download_models.py [--dest models] [--no-mobilefacenet] [--no-liveness]
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Next to this script: HTTPS with fallbacks for computers where Python cannot check certificates.
import fetch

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

# InsightFace's smallest model pack: a detector we do not use and MobileFaceNet.
MOBILEFACENET = "w600k_mbf.onnx"
MOBILEFACENET_SHA256 = "9cc6e4a75f0e2bf0b1aed94578f144d15175f357bdc05e815e5c4a02b319eb4f"
BUFFALO_SC = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_sc.zip"
BUFFALO_SC_SHA256 = "57d31b56b6ffa911c8a73cfc1707c73cab76efe7f13b675a05223bf42de47c72"
# Anti-spoofing: (ONNX file, weights file in the repository, its checksum, the ONNX's checksum).
SILENT_FACE = (
    "https://raw.githubusercontent.com/minivision-ai/Silent-Face-Anti-Spoofing/master/"
    "resources/anti_spoof_models/"
)
LIVENESS = (
    (
        "minifasnet_v2.onnx",
        "2.7_80x80_MiniFASNetV2.pth",
        "a5eb02e1843f19b5386b953cc4c9f011c3f985d0ee2bb9819eea9a142099bec0",
        "eea96f33b92a3c1a3507759da215b17e7cf5c86ab82c0438167471d5b3c7689e",
    ),
    (
        "minifasnet_v1se.onnx",
        "4_0_0_80x80_MiniFASNetV1SE.pth",
        "84ee1d37d96894d5e82de5a57df044ef80a58be2b218b5ed7cdfd875ec2f5990",
        "1530a839b0248eb696ce292c832da0e9922ebc4080e07bc8b28e531d4bf9ed24",
    ),
)
LICENCE_NOTE = (
    "  MobileFaceNet is InsightFace's (https://github.com/deepinsight/insightface): its\n"
    "  pretrained models are licensed for non-commercial research only."
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_into(name: str, url: str, target: Path) -> bool:
    """Download `url` as `target`. False, after saying why, if it could not be downloaded."""
    print(f"↓ {name} from {url}")
    try:
        fetch.download(url, target)
    except fetch.DownloadError:
        return False  # each way that failed has been printed
    return True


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
        if not fetch_into(name, url, tmp):
            continue
        if sha256(tmp) != expected:
            print("  checksum mismatch, discarding")
            tmp.unlink(missing_ok=True)
            continue
        tmp.replace(target)
        print(f"✓ {name}")
        return
    raise SystemExit(f"Could not download {name}. Download it manually into {dest}/.")


def download_mobilefacenet(dest: Path) -> bool:
    """MobileFaceNet, taken out of InsightFace's buffalo_sc.zip. False if it could not be."""
    target = dest / MOBILEFACENET
    if target.exists() and sha256(target) == MOBILEFACENET_SHA256:
        print(f"✓ {MOBILEFACENET} (already present)")
        return True
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        pack = Path(tmp) / "buffalo_sc.zip"
        if not fetch_into(MOBILEFACENET, BUFFALO_SC, pack):
            return False
        if sha256(pack) != BUFFALO_SC_SHA256:
            print("  checksum mismatch, discarding")
            return False
        part = target.with_suffix(".part")
        with zipfile.ZipFile(pack) as archive, part.open("wb") as out:
            out.write(archive.read(MOBILEFACENET))
        if sha256(part) != MOBILEFACENET_SHA256:
            print("  checksum mismatch, discarding")
            part.unlink(missing_ok=True)
            return False
        part.replace(target)
    print(f"✓ {MOBILEFACENET}")
    return True


def download_liveness(dest: Path) -> bool:
    """The two MiniFASNet anti-spoofing models, as ONNX. False if they could not be made."""
    from minifasnet import convert  # next to this script

    ok = True
    for onnx, weights, weights_sha256, onnx_sha256 in LIVENESS:
        target = dest / onnx
        if target.exists() and sha256(target) == onnx_sha256:
            print(f"✓ {onnx} (already present)")
            continue
        with tempfile.TemporaryDirectory(dir=dest) as tmp:
            pth = Path(tmp) / weights
            if not fetch_into(onnx, SILENT_FACE + weights, pth):
                ok = False
                continue
            if sha256(pth) != weights_sha256:
                print("  checksum mismatch, discarding")
                ok = False
                continue
            part = target.with_suffix(".part")
            try:
                convert(pth, part)
            except Exception as exc:  # a weights file this converter cannot read
                print(f"  could not convert it: {exc}")
                part.unlink(missing_ok=True)
                ok = False
                continue
            part.replace(target)
        print(f"✓ {onnx}")
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    default_dest = Path(__file__).resolve().parent.parent / "models"
    parser.add_argument("--dest", type=Path, default=default_dest, help="target directory")
    parser.add_argument(
        "--no-mobilefacenet",
        action="store_true",
        help="skip MobileFaceNet (non-commercial research licence); recognise with SFace alone",
    )
    parser.add_argument(
        "--no-liveness",
        action="store_true",
        help="skip the anti-spoofing models; the kiosk then cannot tell photos from faces",
    )
    args = parser.parse_args()
    # Each line as it is printed, also through a pipe (install.sh), so the progress shows.
    sys.stdout.reconfigure(line_buffering=True)

    args.dest.mkdir(parents=True, exist_ok=True)
    for name, (path, checksum) in MODELS.items():
        download(name, path, checksum, args.dest)
    if not args.no_mobilefacenet:
        if download_mobilefacenet(args.dest):
            print(LICENCE_NOTE)
        else:
            print(
                f"! {MOBILEFACENET} could not be downloaded: faces will be recognised with SFace\n"
                "  alone. Run this script again later to add it."
            )
    if not args.no_liveness and not download_liveness(args.dest):
        print(
            "! The anti-spoofing models could not all be made: the kiosk cannot tell photos and\n"
            "  screens from faces without them. Run this script again later to add them."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
