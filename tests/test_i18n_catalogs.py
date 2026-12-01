"""The web interface's translations stay complete and match what the server can say."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.services import errors

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "web" / "assets" / "js" / "i18n" / "en.js"
GENERIC_CODES = {"error", "not_found", "conflict", "invalid_input"}  # fall back to the message


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_catalogs_are_complete_and_every_used_key_exists():
    result = subprocess.run(
        ["node", str(ROOT / "scripts" / "check_i18n.mjs")], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr or result.stdout


def _error_codes_in_catalog() -> set[str]:
    text = CATALOG.read_text(encoding="utf-8")
    block = re.search(r"\n  errors: \{(.*?)\n  \},", text, re.S).group(1)
    return set(re.findall(r"^\s+(\w+):", block, re.M))


def _error_codes_raised_by_the_api() -> set[str]:
    codes = set()
    for path in (ROOT / "app").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        # raise SomeError("English message", "code", ...)  and  "code": "invalid_image"
        codes |= set(re.findall(r"Error\(\s*f?\"[^\"]*\",\s*\"([a-z_]+)\"", source))
        codes |= set(re.findall(r"\"code\": \"([a-z_]+)\"", source))
    subclasses = errors.ServiceError.__subclasses__()
    return codes | {cls.default_code for cls in subclasses} - GENERIC_CODES


def test_every_api_error_code_has_a_translation():
    raised = _error_codes_raised_by_the_api()
    assert {"face_registered", "no_face", "invalid_credentials", "invalid_image"} <= raised
    missing = raised - _error_codes_in_catalog()
    assert not missing, f"Add these to errors in en.js and zh-Hant.js: {sorted(missing)}"
