"""install.ps1 is Authenticode-signed, and the signature covers its exact bytes: any change to it,
line endings included, breaks the signature and Windows refuses to run it. The Windows CI job
checks that too; these tests say so earlier, and on Linux."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "install.ps1"


def test_install_ps1_is_ascii_with_crlf_line_endings():
    data = SCRIPT.read_bytes()
    data.decode("ascii")
    lone_newlines = data.replace(b"\r\n", b"").count(b"\n")
    assert lone_newlines == 0, "install.ps1 must keep CRLF line endings (CONTRIBUTING.md)"
    assert data.count(b"# SIG # Begin signature block") == 1


@pytest.mark.skipif(shutil.which("osslsigncode") is None, reason="needs osslsigncode")
def test_install_ps1_is_signed_as_it_is():
    certificate = ROOT / "install-signing.cer"
    result = subprocess.run(
        ["osslsigncode", "verify", "-in", str(SCRIPT), "-CAfile", str(certificate)],
        capture_output=True,
        text=True,
        check=False,
    )
    why = "install.ps1 changed after it was signed: sign it again (CONTRIBUTING.md)"
    assert result.returncode == 0, f"{why}\n{result.stdout}{result.stderr}"
