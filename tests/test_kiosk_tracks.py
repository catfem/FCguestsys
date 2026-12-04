"""The kiosk's face tracks: walk-by naming and when a face counts as a stranger (Node)."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_walk_by_and_stranger_rules():
    result = subprocess.run(
        ["node", str(ROOT / "scripts" / "check_tracks.mjs")], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr or result.stdout
